from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from queue import Queue
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OperatorPinAttempt, User
from apps.accounts.security import PIN_ATTEMPT_LIMIT, PIN_WINDOW
from apps.accounts.services import sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.inventory.services import record_movement, save_item

from .models import (
    ItemStatus,
    KitchenTicket,
    OrderPayment,
    OrderStatus,
    PaymentMethod,
    PaymentRecordStatus,
    PaymentStatus,
)
from .payments import (
    cancel_order,
    cancel_payment,
    close_order,
    payment_balance,
    prepare_payment,
    record_direct_payment,
    reopen_order,
    settle_payment,
)
from .services import (
    add_order_item,
    cancel_sent_order_item,
    emit_kitchen_ticket,
    mark_item_delivered,
    open_order,
    record_ticket_print,
)
from .test_exceptions import prepare_item
from .tests import make_catalog, make_operator

PIN = "721906"
REASON = "late_food"
TEST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


def operator_with_pin(name, role):
    actor = make_operator(name, role)
    actor.set_pin(PIN)
    actor.save(update_fields=["pin_hash"])
    return actor


@override_settings(PASSWORD_HASHERS=TEST_HASHERS)
class PaymentIntegrityTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.manager = operator_with_pin("gerente_cobros", User.Role.MANAGER)
        self.waiter = operator_with_pin("mesero_cobros", User.Role.WAITER)
        self.table, _, self.product = make_catalog(self.manager)
        self.order = open_order(actor=self.waiter, table_id=self.table.pk)
        self.item, self.ticket = prepare_item(self.waiter, self.order, self.product)

    def reserve(self, **changes):
        self.order.refresh_from_db()
        defaults = {"idempotency_key": uuid4(), "expected_updated_at": self.order.updated_at}
        return prepare_payment(actor=self.waiter, order_id=self.order.pk, **(defaults | changes))

    def direct(self, **changes):
        return record_direct_payment(
            actor=self.waiter, order_id=self.order.pk,
            **({"idempotency_key": uuid4(), "method": "cash", "raw_pin": PIN} | changes),
        )

    def test_orders_and_inventory_share_the_operator_pin_limit(self):
        item = save_item(
            actor=self.manager, code="IC-1", name="Insumo de prueba", item_type="ingredient", unit="kg",
            unit_cost=Decimal("1.00"), min_stock_threshold=Decimal("0"),
        )
        close_order(actor=self.waiter, order_id=self.order.pk)
        reason = "additional_request"

        def reopen(pin):
            return reopen_order(actor=self.manager, order_id=self.order.pk, raw_pin=pin, reason_code=reason)

        def waste():
            return record_movement(actor=self.manager, item_id=item.pk, kind="waste", quantity=Decimal("1"),
                                   idempotency_key=uuid4(), reason_code="spill", raw_pin="1111")

        for index in range(PIN_ATTEMPT_LIMIT):
            with self.assertRaises(ValidationError), self.assertLogs("posrest.audit", "WARNING"):
                if index % 2:
                    waste()
                else:
                    reopen("1111")
        self.assertEqual(OperatorPinAttempt.objects.get(actor=self.manager).failures, PIN_ATTEMPT_LIMIT)
        with self.assertRaisesMessage(ValidationError, "No se pudo validar el PIN"), self.assertLogs("posrest.audit", "WARNING"):
            reopen(PIN)

    def test_close_then_reopen_and_pay_with_pin(self):
        closed = close_order(actor=self.waiter, order_id=self.order.pk)
        self.assertEqual(closed.status, OrderStatus.CLOSED)
        self.assertEqual(close_order(actor=self.waiter, order_id=self.order.pk).closed_at, closed.closed_at)
        with self.assertRaises(ValidationError):
            reopen_order(actor=self.manager, order_id=self.order.pk, raw_pin="0000", reason_code="correction")
        self.assertEqual(open_order(actor=self.waiter, table_id=self.table.pk), self.order)
        opened = reopen_order(actor=self.manager, order_id=self.order.pk, raw_pin=PIN, reason_code="correction")
        self.assertIsNone(opened.closed_at)
        self.assertEqual(opened.status, OrderStatus.OPEN)
        self.direct(amount=Decimal("50.20"))
        self.order.refresh_from_db()
        self.assertEqual((self.order.status, self.order.payment_status), (OrderStatus.CLOSED, PaymentStatus.PAID))
        self.assertEqual(self.order.closed_at, self.order.paid_at)
        self.assertEqual(AuditEvent.objects.filter(action="order_closed", order_id=self.order.pk).count(), 2)
        self.assertNotEqual(open_order(actor=self.waiter, table_id=self.table.pk), self.order)

    def test_mixed_split_freezes_changes_and_preserves_manual_close_date(self):
        closed = close_order(actor=self.waiter, order_id=self.order.pk)
        by_item, = self.reserve(item_quantities={self.item.pk: 1})
        self.assertEqual(by_item.allocations.get().unit_price_snapshot, Decimal("25.10"))
        with self.assertRaises(ValidationError):
            self.reserve(item_quantities={self.item.pk: 2})
        by_amount, = self.reserve(amount=Decimal("25.10"))
        self.assertEqual(payment_balance(self.order)["available"], 0)
        with self.assertRaises(ValidationError):
            self.direct(amount=Decimal("0.01"))
        with self.assertRaises(ValidationError):
            cancel_sent_order_item(
                actor=self.waiter, order_id=self.order.pk, item_id=self.item.pk, reason_code=REASON, raw_pin=PIN,
            )
        for record, expected in [(by_item, PaymentStatus.PARTIAL), (by_amount, PaymentStatus.PAID)]:
            for _ in range(2):
                settle_payment(
                    actor=self.waiter, order_id=self.order.pk, payment_id=record.pk, method="cash", raw_pin=PIN,
                )
            self.order.refresh_from_db()
            self.assertEqual(self.order.payment_status, expected)
        self.assertEqual(self.order.closed_at, closed.closed_at)
        self.assertEqual(AuditEvent.objects.filter(action="payment_settled", order_id=self.order.pk).count(), 2)

    def test_equal_split_replays_all_parts_and_pending_cancellation_releases_reservation(self):
        key = uuid4()
        with self.assertRaises(ValidationError):
            self.reserve(parts=3, idempotency_key=key, expected_updated_at=None)
        records = self.reserve(parts=3, idempotency_key=key)
        self.assertEqual([record.amount for record in records], [Decimal("16.74"), Decimal("16.73"), Decimal("16.73")])
        self.assertEqual(records, self.reserve(parts=3, idempotency_key=key))
        with self.assertRaises(ValidationError):
            self.reserve(parts=2, idempotency_key=key)
        original = records[0]
        for _ in range(2):
            cancel_payment(actor=self.waiter, order_id=self.order.pk, payment_id=original.pk, raw_pin=PIN, reason_code=REASON)
        original.refresh_from_db()
        self.assertEqual(original.status, PaymentRecordStatus.VOIDED)
        self.assertIsNone(original.settled_at)
        self.assertEqual(payment_balance(self.order)["available"], original.amount)
        self.assertEqual(AuditEvent.objects.filter(action="payment_cancelled", order_id=self.order.pk).count(), 1)

    def test_waiter_can_cancel_order_with_active_entries_and_reserves_with_own_pin(self):
        reserved, = self.reserve(amount=Decimal("20.00"))
        for value in ("0000", PIN, PIN):
            kwargs = {"actor": self.waiter, "order_id": self.order.pk, "raw_pin": value, "reason_code": REASON}
            if value != PIN:
                with self.assertRaises(ValidationError):
                    cancel_order(**kwargs)
            else:
                cancel_order(**kwargs)
        self.order.refresh_from_db()
        reserved.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.CANCELLED)
        self.assertEqual(self.item.status, ItemStatus.IN_PREPARATION)
        self.assertEqual(reserved.cancelled_at, self.order.cancelled_at)
        self.assertEqual(reserved.status, PaymentRecordStatus.VOIDED)
        self.assertEqual(self.order.tickets.get(), self.ticket)
        self.assertEqual(AuditEvent.objects.filter(action="order_cancelled", order_id=self.order.pk).count(), 1)
        with self.assertRaises(ValidationError):
            mark_item_delivered(actor=self.waiter, order_id=self.order.pk, item_id=self.item.pk)
        self.assertNotEqual(open_order(actor=self.waiter, table_id=self.table.pk), self.order)

    def test_settled_void_requires_authorized_role_and_retains_historical_occupancy(self):
        payment = self.direct(amount=Decimal("50.20"))
        newer = open_order(actor=self.waiter, table_id=self.table.pk)
        admin = operator_with_pin("admin_cobros", User.Role.ADMIN)
        admin_without_perm = User.objects.create_user("admin_sin_perm_cobros", role=User.Role.ADMIN, is_staff=True)
        admin_without_perm.set_pin(PIN)
        admin_without_perm.save(update_fields=["pin_hash"])
        args = {"order_id": self.order.pk, "payment_id": payment.pk, "raw_pin": PIN, "reason_code": REASON}
        for actor in (admin_without_perm, self.waiter):
            with self.assertRaises(PermissionDenied):
                cancel_payment(actor=actor, settled=True, **args)
        with self.assertRaises(ValidationError):
            cancel_payment(actor=self.waiter, settled=False, **args)
        with self.assertRaises(ValidationError):
            cancel_order(actor=self.manager, order_id=self.order.pk, raw_pin=PIN, reason_code=REASON)
        for _ in range(2):
            cancel_payment(actor=admin, settled=True, **args)
        payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(payment.status, PaymentRecordStatus.VOIDED)
        self.assertIsNotNone(payment.settled_at)
        self.assertEqual(payment.method, "cash")
        self.assertEqual(self.order.payment_status, PaymentStatus.REVIEW)
        self.assertIsNotNone(self.order.paid_at)
        self.assertEqual(payment_balance(self.order)["reconciliation"], payment.amount)
        self.assertEqual(open_order(actor=self.waiter, table_id=self.table.pk), newer)
        with self.assertRaises(ValidationError):
            self.direct(amount=Decimal("10"))
        self.assertEqual(AuditEvent.objects.filter(action="payment_cancelled", order_id=self.order.pk).count(), 1)

    def test_partial_void_blocks_new_money_and_never_releases_current_table(self):
        payment = self.direct(amount=Decimal("25.10"))
        cancel_payment(
            actor=self.manager, order_id=self.order.pk, payment_id=payment.pk,
            settled=True, raw_pin=PIN, reason_code=REASON,
        )
        self.assertEqual(open_order(actor=self.waiter, table_id=self.table.pk), self.order)
        with self.assertRaises(ValidationError):
            self.reserve(amount=Decimal("1"))
        with self.assertRaises(ValidationError):
            add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=self.product.pk, quantity=1)

    def test_cancel_order_and_charge_serialize_on_the_same_order(self):
        barrier = Barrier(2)

        def attempt(operation):
            try:
                actor = User.objects.get(pk=self.waiter.pk)
                barrier.wait(timeout=8)
                operation(actor)
                return "saved"
            except ValidationError as error:
                return error.code
            finally:
                connections.close_all()

        def charge(actor):
            return record_direct_payment(
                actor=actor, order_id=self.order.pk, amount=Decimal("50.20"),
                idempotency_key=uuid4(), raw_pin=PIN, method="cash",
            )

        def cancel(actor):
            return cancel_order(actor=actor, order_id=self.order.pk, raw_pin=PIN, reason_code=REASON)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt, [charge, cancel])), ["saved", "conflict"])
        self.order.refresh_from_db()
        self.assertIn(self.order.status, {OrderStatus.CANCELLED, OrderStatus.CLOSED})
        self.assertEqual(self.order.payments.exists(), self.order.payment_status == PaymentStatus.PAID)
        self.assertEqual(AuditEvent.objects.filter(
            order_id=self.order.pk, action__in=["payment_settled", "order_cancelled"],
        ).count(), 1)

    def test_invalid_money_and_audit_failure_revert_settlement(self):
        for amount in (Decimal("NaN"), Decimal("1.001"), Decimal("-1")):
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                self.direct(amount=amount)
        with patch("apps.orders.services.record_audit_event", side_effect=IntegrityError("Fallo de prueba")):
            with self.assertRaises(IntegrityError):
                self.direct(amount=Decimal("50.20"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, PaymentStatus.UNPAID)
        self.assertFalse(self.order.payments.exists())
        self.assertEqual(open_order(actor=self.waiter, table_id=self.table.pk), self.order)

    def test_concurrent_requests_never_duplicate_or_overcharge(self):
        for keys in [(uuid4(),) * 2, (uuid4(), uuid4())]:
            if self.order.payments.exists():
                table = self.table
                self.order = open_order(actor=self.waiter, table_id=table.pk)
                prepare_item(self.waiter, self.order, self.product)
            barrier = Barrier(2)
            pids = Queue()

            def charge(key, *, pids=pids, barrier=barrier):
                try:
                    with connection.cursor() as cursor:
                        cursor.execute("SET statement_timeout = '15s'")
                        cursor.execute("SELECT pg_backend_pid()")
                        pids.put(cursor.fetchone()[0])
                    actor = User.objects.get(pk=self.waiter.pk)
                    barrier.wait(timeout=8)
                    return record_direct_payment(
                        actor=actor, order_id=self.order.pk, amount=Decimal("50.20"),
                        idempotency_key=key, raw_pin=PIN, method="cash",
                    ).pk
                except ValidationError as exc:
                    return exc.code
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(charge, keys))
            self.assertNotEqual(pids.get_nowait(), pids.get_nowait())
            self.assertEqual(self.order.payments.count(), 1)
            self.assertEqual(AuditEvent.objects.filter(order_id=self.order.pk, action="payment_settled").count(), 1)
            if keys[0] == keys[1]:
                self.assertEqual(results[0], results[1])
            else:
                self.assertIn("conflict", results)

    def test_postgresql_enforces_finite_amount_and_settlement_metadata(self):
        record, = self.reserve(amount=Decimal("10.00"))
        for values, constraint in (
            ({"status": "settled"}, "orders_payment_settlement_fields"),
            ({"status": "voided"}, "orders_payment_cancellation_fields"),
        ):
            with self.subTest(constraint=constraint):
                with self.assertRaises(IntegrityError) as error, transaction.atomic():
                    self.order.payments.filter(pk=record.pk).update(**values)
                self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)
        with self.assertRaises(IntegrityError) as error, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE orders_orderpayment SET amount = 'NaN'::numeric WHERE id = %s", [record.pk])
        self.assertEqual(error.exception.__cause__.diag.constraint_name, "orders_payment_positive_finite")

    def test_pin_attempt_limit_and_recovery_without_exposing_pin(self):
        with self.assertLogs("posrest.audit", level="WARNING") as log:
            for _ in range(PIN_ATTEMPT_LIMIT):
                with self.assertRaises(ValidationError):
                    self.direct(amount=Decimal("1.00"), raw_pin="0000")
            with self.assertRaises(ValidationError):
                self.direct(amount=Decimal("1.00"))
        self.assertNotIn(PIN, "\n".join(log.output))
        self.assertNotIn("0000", "\n".join(log.output))
        attempt = OperatorPinAttempt.objects.get(actor=self.waiter)
        self.assertEqual(attempt.failures, PIN_ATTEMPT_LIMIT)
        OperatorPinAttempt.objects.filter(pk=attempt.pk).update(window_started_at=timezone.now() - PIN_WINDOW - timedelta(seconds=1))
        self.direct(amount=Decimal("1.00"))


@override_settings(PASSWORD_HASHERS=TEST_HASHERS)
class PaymentWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.manager = operator_with_pin("gerente_web_cobros", User.Role.MANAGER)
        cls.waiter = operator_with_pin("mesero_web_cobros", User.Role.WAITER)
        table, _, product = make_catalog(cls.manager)
        cls.order = open_order(actor=cls.waiter, table_id=table.pk)
        cls.item, _ = prepare_item(cls.waiter, cls.order, product)

    def test_workspace_shows_amounts_and_returns_to_fresh_tables_on_settlement(self):
        self.client.force_login(self.waiter)
        direct = reverse("orders:payment_action", args=[self.order.pk, "direct"]) + "?workspace=products"
        self.assertContains(self.client.get(direct), 'value="50.20"')
        for action in ("items", "amount", "equal", "direct-items"):
            url = reverse("orders:payment_action", args=[self.order.pk, action])
            self.assertContains(self.client.get(url), "Disponible para cobrar o apartar")
        result = self.client.post(direct, {"idempotency_key": uuid4(), "amount": "50.20", "method": "cash", "raw_pin": PIN}, follow=True)
        self.assertContains(result, "Imprimir ticket de cuenta")
        self.assertContains(result, "Libre")
        self.assertEqual(result.request["PATH_INFO"], reverse("orders:board"))
        receipt = self.client.get(reverse("orders:account_receipt", args=[self.order.pk]))
        self.assertContains(receipt, "Volver a mesas")

    def test_daily_ticket_history_survives_settlement_respects_midnight_and_waiter_scope(self):
        ticket = self.item.kitchen_ticket
        zone = timezone.get_default_timezone()
        start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=zone)
        earlier = emit_kitchen_ticket(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(),
            item_ids=[add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=self.item.product_id, quantity=1).pk],
        )
        KitchenTicket.objects.filter(pk=earlier.pk).update(emitted_at=start - timedelta(microseconds=1))
        KitchenTicket.objects.filter(pk=ticket.pk).update(emitted_at=start)
        record_ticket_print(actor=self.waiter, order_id=self.order.pk, ticket_id=earlier.pk,
                            idempotency_key=uuid4(), outcome="printed", is_reprint=False)
        record_direct_payment(actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(),
                              method="cash", raw_pin=PIN, amount=Decimal("75.30"))
        board = reverse("orders:board")
        filters = {"tab": "tickets", "table": self.order.table_id}
        self.client.force_login(self.waiter)
        with patch("apps.orders.selectors.timezone.now", return_value=start + timedelta(minutes=1)):
            result = self.client.get(board, filters)
            self.assertContains(result, f"workspace-ticket-{ticket.pk}")
            self.assertNotContains(result, f"workspace-ticket-{earlier.pk}")
            self.assertContains(self.client.get(board, filters | {"ticket": ticket.pk}), "2 × Limonada")
            self.client.force_login(make_operator("mesero_sin_comandas", User.Role.WAITER))
            self.assertNotContains(self.client.get(board, filters), f"workspace-ticket-{ticket.pk}")
            self.assertEqual(self.client.get(board, filters | {"ticket": ticket.pk}).status_code, 403)

    def test_prints_mixed_receipts_only_for_valid_payments_in_the_order(self):
        self.client.force_login(self.waiter)
        account = reverse("orders:account_receipt", args=[self.order.pk])
        pending = prepare_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(), amount=Decimal("25.10"),
        )[0]
        pending_url = reverse("orders:payment_receipt", args=[self.order.pk, pending.pk])
        self.assertEqual(self.client.get(account).status_code, 404)
        self.assertEqual(self.client.get(pending_url).status_code, 404)
        payment = record_direct_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(),
            method="card", raw_pin=PIN, item_quantities={self.item.pk: 1},
        )
        part = reverse("orders:payment_receipt", args=[self.order.pk, payment.pk])
        page = self.client.get(part, {"width": "58", "workspace": "products", "q": "Limonada"})
        self.assertContains(page, "ticket-width-58")
        self.assertContains(page, "Subpago #" + str(payment.pk))
        self.assertContains(page, "Limonada")
        self.assertContains(page, "$25.10")
        self.assertContains(page, "q=Limonada")
        self.assertContains(self.client.get(reverse("orders:detail", args=[self.order.pk])), part)
        self.assertEqual(self.client.get(account).status_code, 404)
        self.assertEqual(self.client.post(part).status_code, 405)

        settle_payment(actor=self.waiter, order_id=self.order.pk, payment_id=pending.pk, method="cash", raw_pin=PIN)
        amount_only = self.client.get(pending_url)
        self.assertContains(amount_only, "Sin productos asignados")
        self.assertNotContains(amount_only, "Limonada")
        receipt = self.client.get(account)
        for printed in (receipt, page, amount_only):
            self.assertContains(printed, "<h1>Comprobante de pago</h1>", html=True)
            self.assertContains(printed, f"<title>Comprobante de pago — Orden #{self.order.pk}")
            self.assertContains(printed, "ticket-paper ticket-receipt")
            self.assertContains(printed, 'class="ticket-meta-row"')
            self.assertNotContains(printed, "Cuenta pagada")
        for expected in ("$50.20", "Efectivo", "Tarjeta", "ticket-width-80"):
            self.assertContains(receipt, expected)
        self.assertNotContains(receipt, "Subpago #")
        second_order = open_order(actor=self.waiter, table_id=self.order.table_id)
        self.assertEqual(self.client.get(reverse("orders:payment_receipt", args=[second_order.pk, payment.pk])).status_code, 404)
        other = make_operator("otro_mesero_ticket", User.Role.WAITER)
        self.client.force_login(other)
        self.assertEqual(self.client.get(part).status_code, 403)
        self.assertEqual(self.client.get(account).status_code, 403)
        self.client.force_login(self.manager)
        cancel_payment(actor=self.manager, order_id=self.order.pk, payment_id=payment.pk, raw_pin=PIN, reason_code=REASON, settled=True)
        self.assertEqual(self.client.get(account).status_code, 404)
        self.assertEqual(self.client.get(part).status_code, 404)
        self.assertContains(self.client.get(pending_url), f"Subpago #{pending.pk}")
        self.assertEqual(self.order.payments.count(), 2)

    def test_prints_amount_parts_with_their_original_rounding(self):
        self.client.force_login(self.waiter)
        self.order.refresh_from_db()
        parts = prepare_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(),
            parts=3, expected_updated_at=self.order.updated_at,
        )
        for payment, expected in zip(parts, ("$16.74", "$16.73", "$16.73"), strict=True):
            settle_payment(actor=self.waiter, order_id=self.order.pk, payment_id=payment.pk, method="cash", raw_pin=PIN)
            url = reverse("orders:payment_receipt", args=[self.order.pk, payment.pk])
            self.assertContains(self.client.get(url), expected)

    def test_items_payment_form_tracks_remaining_units_and_hides_fully_assigned_items(self):
        self.client.force_login(self.waiter)
        direct_items_url = reverse("orders:payment_action", args=[self.order.pk, "direct-items"])
        reserve_items_url = reverse("orders:payment_action", args=[self.order.pk, "items"])

        # Initially 2 units available.
        initial = self.client.get(direct_items_url)
        self.assertContains(initial, "2 disponibles")
        self.assertContains(initial, 'max="2"')

        # Pay 1 of 2 units.
        record_direct_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(),
            method="cash", raw_pin=PIN, item_quantities={self.item.pk: 1},
        )
        after_one = self.client.get(direct_items_url)
        self.assertContains(after_one, "1 de 2 disponible")
        self.assertContains(after_one, 'max="1"')
        # Submitting 2 units is rejected by form validation.
        over = self.client.post(
            direct_items_url,
            {"idempotency_key": uuid4(), f"item_{self.item.pk}": "2", "method": "cash", "raw_pin": PIN},
        )
        self.assertEqual(over.status_code, 200)
        self.assertContains(over, "menor o igual a 1")

        # Apartar the remaining 1 unit leaves 0 units available.
        prepare_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(),
            item_quantities={self.item.pk: 1},
        )
        exhausted = self.client.get(reserve_items_url)
        self.assertNotContains(exhausted, f'name="item_{self.item.pk}"')
        self.assertContains(exhausted, "Todas las unidades ya están asignadas a otros subpagos.")

    def test_cash_tendered_and_change_persist_audit_print_and_enforce_constraints(self):
        self.client.force_login(self.waiter)
        direct_url = reverse("orders:payment_action", args=[self.order.pk, "direct"])
        # Insufficient cash rejected at form/service level.
        short = self.client.post(
            direct_url,
            {
                "idempotency_key": uuid4(),
                "amount": "25.10",
                "method": "cash",
                "tendered_amount": "20.00",
                "raw_pin": PIN,
            },
        )
        self.assertEqual(short.status_code, 200)
        self.assertContains(short, "El efectivo recibido no alcanza para cubrir el importe.")

        # Tendered amount rejected for card.
        non_cash = self.client.post(
            direct_url,
            {
                "idempotency_key": uuid4(),
                "amount": "25.10",
                "method": "card",
                "tendered_amount": "50.00",
                "raw_pin": PIN,
            },
        )
        self.assertEqual(non_cash.status_code, 200)
        self.assertContains(non_cash, "El efectivo recibido solo aplica para pagos en efectivo.")

        # Valid direct cash payment stores tendered & change, audits them, and prints on receipt.
        key = uuid4()
        p1 = record_direct_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=key,
            method="cash", raw_pin=PIN, amount=Decimal("25.10"), tendered_amount=Decimal("50.00"),
        )
        self.assertEqual(p1.tendered_amount, Decimal("50.00"))
        self.assertEqual(p1.change_amount, Decimal("24.90"))
        event = AuditEvent.objects.filter(action="payment_settled", entity_id=p1.pk).get()
        self.assertEqual(event.metadata["tendered_amount"], "50.00")
        self.assertEqual(event.metadata["change_amount"], "24.90")

        # Replaying same idempotency_key with different tendered_amount raises conflict.
        with self.assertRaises(ValidationError) as ctx:
            record_direct_payment(
                actor=self.waiter, order_id=self.order.pk, idempotency_key=key,
                method="cash", raw_pin=PIN, amount=Decimal("25.10"), tendered_amount=Decimal("60.00"),
            )
        self.assertEqual(ctx.exception.code, "conflict")

        part_receipt = self.client.get(reverse("orders:payment_receipt", args=[self.order.pk, p1.pk]))
        self.assertContains(part_receipt, "Efectivo recibido")
        self.assertContains(part_receipt, "$50.00")
        self.assertContains(part_receipt, "Cambio")
        self.assertContains(part_receipt, "$24.90")

        # Settle remaining half as apartado in cash with tendered_amount.
        pending = prepare_payment(
            actor=self.waiter, order_id=self.order.pk, idempotency_key=uuid4(), amount=Decimal("25.10"),
        )[0]
        p2 = settle_payment(
            actor=self.waiter, order_id=self.order.pk, payment_id=pending.pk,
            method="cash", raw_pin=PIN, tendered_amount=Decimal("30.00"),
        )
        self.assertEqual(p2.change_amount, Decimal("4.90"))

        # Full account receipt sums cash tendered ($80.00) and change ($29.80).
        full_receipt = self.client.get(reverse("orders:account_receipt", args=[self.order.pk]))
        self.assertContains(full_receipt, "Efectivo recibido")
        self.assertContains(full_receipt, "$80.00")
        self.assertContains(full_receipt, "Cambio")
        self.assertContains(full_receipt, "$29.80")

        # PostgreSQL CheckConstraint blocks inconsistent cash change math directly in DB.
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderPayment.objects.filter(pk=p1.pk).update(change_amount=Decimal("1.00"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderPayment.objects.filter(pk=p1.pk).update(method=PaymentMethod.CARD)

    def test_reason_appears_before_pin_and_apartar_labels_are_shown(self):
        self.client.force_login(self.waiter)
        cancel_html = self.client.get(reverse("orders:payment_action", args=[self.order.pk, "cancel"])).content.decode()
        self.assertLess(cancel_html.index('name="reason_code"'), cancel_html.index('name="raw_pin"'))

        direct_html = self.client.get(reverse("orders:payment_action", args=[self.order.pk, "direct"])).content.decode()
        self.assertLess(direct_html.index('name="method"'), direct_html.index('name="tendered_amount"'))
        self.assertLess(direct_html.index('name="tendered_amount"'), direct_html.index('name="raw_pin"'))

        detail = self.client.get(reverse("orders:detail", args=[self.order.pk]))
        self.assertContains(detail, "Apartar por importe")
        self.assertContains(detail, "Apartar por productos")

    def test_kitchen_paper_is_shared_without_other_ticket_lines_or_prices(self):
        self.client.force_login(self.waiter)
        item = add_order_item(
            actor=self.waiter, order_id=self.order.pk, product_id=self.item.product_id, quantity=1, notes="Sin hielo",
        )
        ticket = emit_kitchen_ticket(actor=self.waiter, order_id=self.order.pk, item_ids=[item.pk], idempotency_key=uuid4())
        plain = self.client.get(reverse("orders:ticket_print", args=[ticket.pk]), {"width": 58})
        panel = self.client.get(reverse("orders:board"), {"tab": "tickets", "order": self.order.pk, "ticket": ticket.pk, "width": 58})
        for page in (plain, panel):
            self.assertTemplateUsed(page, "orders/kitchen_ticket_paper.html")
            for expected in ("Nota: Sin hielo", self.waiter.username, "1 × Limonada", "ticket-width-58"):
                self.assertContains(page, expected)
            self.assertNotContains(page, "2 × Limonada")
            self.assertNotContains(page, "$25.10")
        self.assertFalse(ticket.print_attempts.exists())

    def test_item_checkout_html_requires_csrf_and_does_not_render_pin(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.waiter)
        direct = reverse("orders:payment_action", args=[self.order.pk, "direct-items"])
        form = client.get(direct)
        csrf = client.cookies[settings.CSRF_COOKIE_NAME].value
        data = {"idempotency_key": uuid4(), "method": "cash", "raw_pin": "001231", f"item_{self.item.pk}": 2}
        self.assertContains(form, "Cobrar productos")
        self.assertEqual(client.post(direct, data).status_code, 403)
        data["csrfmiddlewaretoken"] = csrf
        response = client.post(direct, data)
        self.assertContains(response, "No se pudo validar el PIN")
        self.assertNotContains(response, "001231")
        data["raw_pin"] = PIN
        detail = reverse("orders:detail", args=[self.order.pk])
        self.assertRedirects(client.post(direct, data), detail)
        self.assertContains(client.get(detail), "Liquidada")
        record = OrderPayment.objects.get(order=self.order)
        self.assertEqual(record.amount, Decimal("50.20"))
        self.assertEqual(record.allocations.get().quantity, 2)
        void = reverse("orders:subpayment_action", args=[self.order.pk, record.pk, "void"])
        self.assertEqual(client.get(void).status_code, 403)
        history = reverse("orders:payment_history")
        self.assertEqual(client.get(history).status_code, 403)
        client.force_login(self.manager)
        self.assertContains(client.get(history), detail)
        self.assertContains(client.get(void), "pasará a conciliación")
        admin = operator_with_pin("admin_web_cobros", User.Role.ADMIN)
        client.force_login(admin)
        self.assertContains(client.get(reverse("orders:board")), history)
        self.assertContains(client.get(history), detail)
        self.assertContains(client.get(void), "pasará a conciliación")
        self.assertEqual(client.get(reverse("admin:orders_orderpayment_changelist")).status_code, 200)
        self.assertEqual(client.get(reverse("admin:orders_orderpayment_add")).status_code, 403)
        self.assertEqual(client.get(reverse("admin:orders_orderpaymentitem_changelist")).status_code, 200)
        self.assertEqual(client.get(reverse("admin:orders_orderpaymentitem_add")).status_code, 403)
