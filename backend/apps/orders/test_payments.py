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

from apps.accounts.models import User
from apps.accounts.services import sync_role_groups_and_permissions
from apps.audit.models import AuditEvent

from .models import (
    ItemStatus,
    OperatorPinAttempt,
    OrderPayment,
    OrderStatus,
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
from .security import PIN_ATTEMPT_LIMIT, PIN_WINDOW
from .services import add_order_item, cancel_sent_order_item, mark_item_delivered, open_order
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

    def test_settled_void_requires_manager_and_retains_historical_occupancy(self):
        payment = self.direct(amount=Decimal("50.20"))
        newer = open_order(actor=self.waiter, table_id=self.table.pk)
        admin = operator_with_pin("admin_cobros", User.Role.ADMIN)
        args = {"order_id": self.order.pk, "payment_id": payment.pk, "raw_pin": PIN, "reason_code": REASON}
        for actor in (admin, self.waiter):
            with self.assertRaises(PermissionDenied):
                cancel_payment(actor=actor, settled=True, **args)
        with self.assertRaises(ValidationError):
            cancel_payment(actor=self.waiter, settled=False, **args)
        with self.assertRaises(ValidationError):
            cancel_order(actor=self.manager, order_id=self.order.pk, raw_pin=PIN, reason_code=REASON)
        for _ in range(2):
            cancel_payment(actor=self.manager, settled=True, **args)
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
