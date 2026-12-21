from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from queue import Queue
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.menu.services import create_product

from .models import ItemStatus, Order, OrderItem, PaymentStatus
from .services import (
    add_order_item,
    cancel_sent_order_item,
    emit_kitchen_ticket,
    mark_item_delivered,
    open_order,
    record_ticket_print,
)
from .tests import make_catalog, make_operator

TEST_PIN = "734901"


def prepare_item(actor, order, product, *, quantity=2, confirm=True):
    item = add_order_item(actor=actor, order_id=order.pk, product_id=product.pk, quantity=quantity)
    ticket = emit_kitchen_ticket(actor=actor, order_id=order.pk, item_ids=[item.pk], idempotency_key=uuid4())
    if confirm:
        record_ticket_print(
            actor=actor, order_id=order.pk, ticket_id=ticket.pk,
            idempotency_key=uuid4(), outcome="printed", is_reprint=False,
        )
    item.refresh_from_db()
    return item, ticket


@override_settings(ORDER_SENT_ITEM_CANCELLATION_ENABLED=True)
class CancellationIntegrityTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.manager = make_operator("gerente_retiros", User.Role.MANAGER)
        self.manager.set_pin(TEST_PIN)
        self.manager.save(update_fields=["pin_hash"])
        self.waiter = make_operator("mesero_retiros", User.Role.WAITER)
        self.table, self.category, self.product = make_catalog(self.manager)
        self.order = open_order(actor=self.waiter, table_id=self.table.pk)

    def cancel(self, item_id, *, reason_code="wrong_order"):
        return cancel_sent_order_item(
            actor=self.manager, order_id=self.order.pk, item_id=item_id, reason_code=reason_code, raw_pin=TEST_PIN,
        )

    def test_delivery_history_and_ticket_are_preserved_with_exact_audit_amount(self):
        item, ticket = prepare_item(self.waiter, self.order, self.product)
        delivered = mark_item_delivered(actor=self.waiter, order_id=self.order.pk, item_id=item.pk)
        midnight = datetime(2026, 12, 10, 23, 59, 59, tzinfo=ZoneInfo(settings.TIME_ZONE))
        with patch("apps.orders.services.timezone.now", return_value=midnight), self.assertLogs("posrest.audit") as log:
            updated = self.cancel(item.pk)
        self.assertEqual(updated.cancelled_at, midnight)
        self.assertEqual(updated.updated_at, midnight)
        self.assertEqual(updated.delivered_by_id, self.waiter.pk)
        self.assertEqual(updated.delivered_at, delivered.delivered_at)
        self.assertEqual(updated.kitchen_ticket_id, ticket.pk)
        self.assertEqual(updated.subtotal, Decimal("50.20"))
        event = AuditEvent.objects.get(order_id=self.order.pk, action="item_cancelled")
        self.assertEqual(event.occurred_at, updated.cancelled_at)
        self.assertEqual(event.actor_id, self.manager.pk)
        self.assertEqual(event.entity_id, item.pk)
        self.assertEqual((event.previous_state, event.new_state, event.reason_code), ("delivered", "cancelled", "wrong_order"))
        self.assertEqual(event.metadata, {"product_id": self.product.pk, "quantity": 2, "amount": "50.20"})
        self.assertEqual(sum("action=item_cancelled" in line for line in log.output), 1)
        self.assertEqual(self.cancel(item.pk).updated_at, midnight)
        with self.assertRaises(ValidationError):
            self.cancel(item.pk, reason_code="wrong_preparation")
        with self.assertRaises(ValidationError):
            mark_item_delivered(actor=self.waiter, order_id=self.order.pk, item_id=item.pk)
        with self.assertRaises(ValidationError):
            record_ticket_print(
                actor=self.waiter, order_id=self.order.pk, ticket_id=ticket.pk,
                idempotency_key=uuid4(), outcome="printed", is_reprint=True,
            )
        self.assertEqual(ticket.items.get().status, ItemStatus.CANCELLED)
        self.assertEqual(ticket.print_attempts.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="item_cancelled").count(), 1)

    def test_postgresql_requires_actor_instant_approved_reason_and_consistent_delivery(self):
        item, _ = prepare_item(self.waiter, self.order, self.product)
        entry = OrderItem.objects.filter(pk=item.pk)
        stamp = timezone.now()
        valid = {"status": ItemStatus.CANCELLED, "cancelled_at": stamp, "cancelled_by": self.manager, "cancellation_reason_code": "wrong_order"}
        failures = (
            (valid | {"cancelled_at": None}, "orders_item_cancellation_fields"),
            (valid | {"cancelled_by": None}, "orders_item_cancellation_fields"),
            (valid | {"cancellation_reason_code": "otro-inventado"}, "orders_item_cancellation_fields"),
            (valid | {"cancellation_reason_code": ""}, "orders_item_cancellation_fields"),
            (valid | {"delivered_at": stamp}, "orders_item_delivery_fields"),
            (valid | {"kitchen_ticket": None}, "orders_item_delivery_fields"),
            ({"cancelled_at": stamp}, "orders_item_cancellation_fields"),
        )
        for values, constraint in failures:
            with self.subTest(constraint=constraint, values=values):
                with self.assertRaises(IntegrityError) as error, transaction.atomic():
                    entry.update(**values)
                self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)

    def test_pending_print_invalid_reasons_and_orders_with_money_are_rejected(self):
        sealed, _ = prepare_item(self.waiter, self.order, self.product, confirm=False)
        draft = add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=self.product.pk, quantity=1)
        active, _ = prepare_item(self.waiter, self.order, self.product)
        for pk in (sealed.pk, draft.pk):
            with self.assertRaises(ValidationError):
                self.cancel(pk)
        for reason in ("", "desconocido"):
            with self.assertRaises(ValidationError):
                self.cancel(active.pk, reason_code=reason)
        Order.objects.filter(pk=self.order.pk).update(payment_status=PaymentStatus.PARTIAL)
        with self.assertRaises(ValidationError):
            self.cancel(active.pk)
        now = timezone.now()
        Order.objects.filter(pk=self.order.pk).update(
            status="closed", closed_at=now, payment_status=PaymentStatus.PAID, paid_at=now,
        )
        with self.assertRaises(ValidationError):
            self.cancel(active.pk)
        self.assertFalse(AuditEvent.objects.filter(action="item_cancelled").exists())
        active.refresh_from_db()
        self.assertEqual(active.status, ItemStatus.IN_PREPARATION)

    def test_equivalent_concurrent_requests_record_one_transition_and_one_event(self):
        item, _ = prepare_item(self.waiter, self.order, self.product)
        barrier = Barrier(2)
        pids = Queue()

        def cancel():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '10s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                barrier.wait(timeout=5)
                actor = User.objects.get(pk=self.manager.pk)
                return cancel_sent_order_item(
                    actor=actor, order_id=self.order.pk, item_id=item.pk, reason_code="wrong_order", raw_pin=TEST_PIN,
                ).cancelled_at
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(cancel) for _ in range(2)]
            instants = [job.result(timeout=15) for job in jobs]
        self.assertNotEqual(pids.get_nowait(), pids.get_nowait())
        self.assertEqual(instants[0], instants[1])
        self.assertEqual(AuditEvent.objects.filter(order_id=self.order.pk, action="item_cancelled").count(), 1)

    def test_audit_failure_reverts_cancellation_and_order_timestamp(self):
        item, _ = prepare_item(self.waiter, self.order, self.product)
        self.order.refresh_from_db()
        before = self.order.updated_at
        with (
            patch("apps.orders.services.record_audit_event", side_effect=IntegrityError("Fallo simulado")),
            patch("apps.audit.services.audit_logger.info") as log,
        ):
            with self.assertRaises(IntegrityError):
                self.cancel(item.pk)
            log.assert_not_called()
        item.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(item.status, ItemStatus.IN_PREPARATION)
        self.assertIsNone(item.cancelled_at)
        self.assertIsNone(item.cancelled_by)
        self.assertEqual(self.order.updated_at, before)
        self.assertFalse(AuditEvent.objects.filter(action="item_cancelled").exists())

    def test_cancelled_amount_no_longer_counts_toward_capture_limit(self):
        product = create_product(
            actor=self.manager, category_id=self.category.pk, name="Precio máximo", sku="",
            price=Decimal("99999999.99"),
        )
        costly, _ = prepare_item(self.waiter, self.order, product, quantity=1_000_000)
        with self.assertRaises(ValidationError):
            add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=product.pk, quantity=1)
        self.cancel(costly.pk)
        self.assertEqual(
            add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=product.pk, quantity=1).subtotal,
            Decimal("99999999.99"),
        )


@override_settings(ORDER_SENT_ITEM_CANCELLATION_ENABLED=True)
class CancellationWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.manager = make_operator("gerente_web_retiros", User.Role.MANAGER)
        cls.manager.set_pin(TEST_PIN)
        cls.manager.save(update_fields=["pin_hash"])
        cls.waiter = make_operator("mesero_web_retiros", User.Role.WAITER)
        table, _, cls.product = make_catalog(cls.manager)
        cls.order = open_order(actor=cls.waiter, table_id=table.pk)
        cls.entry, cls.ticket = prepare_item(cls.waiter, cls.order, cls.product)
        cls.url = reverse("orders:item_cancel", args=[cls.order.pk, cls.entry.pk])
        cls.detail = reverse("orders:detail", args=[cls.order.pk])

    def test_csrf_confirmation_total_history_and_audit_visibility(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        self.assertContains(client.get(self.detail), "Retirar entrada")
        self.assertContains(client.get(self.url), "Confirmar retiro")
        self.assertEqual(client.post(self.url, {"reason_code": "wrong_order"}).status_code, 403)
        cookie = client.cookies[settings.CSRF_COOKIE_NAME].value
        invalid = client.post(self.url, {"csrfmiddlewaretoken": cookie, "reason_code": "inventado"})
        self.assertEqual(invalid.status_code, 200)
        self.assertTrue(invalid.context["form"].errors)
        result = client.post(self.url, {"csrfmiddlewaretoken": cookie, "reason_code": "wrong_order", "raw_pin": TEST_PIN}, follow=True)
        self.assertRedirects(result, self.detail)
        self.assertContains(result, "La entrada está cancelada.")
        self.assertContains(result, "excluido")
        self.assertEqual(result.context["total"], Decimal("0"))
        self.assertEqual(result.context["order"].status, "open")

        paper = client.get(reverse("orders:ticket_print", args=[self.ticket.pk]), {"reprint": "1"})
        self.assertContains(paper, "Limonada")
        self.assertContains(paper, "Comanda histórica")
        self.assertNotContains(paper, "data-print-ticket")
        audit = reverse("audit:event_list")
        response = client.get(audit, {"order_id": self.order.pk, "action": "item_cancelled"})
        self.assertEqual(response.context["events"][0].reason_code, "wrong_order")

        client.force_login(self.waiter)
        self.assertContains(client.get(self.detail), "Cancelada")
        self.assertNotContains(client.get(self.detail), "Orden incorrecta")
        self.assertEqual(client.get(audit).status_code, 403)

    @override_settings(ORDER_SENT_ITEM_CANCELLATION_ENABLED=False)
    def test_disabled_feature_hides_action_and_rejects_direct_requests(self):
        self.client.force_login(self.manager)
        self.assertNotContains(self.client.get(self.detail), "Retirar entrada")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"reason_code": "wrong_order"}).status_code, 403)
        self.assertFalse(AuditEvent.objects.filter(action="item_cancelled").exists())

    def test_waiter_cannot_cancel_another_waiters_entry(self):
        another = make_operator("otro_mesero_retiros", User.Role.WAITER)
        another.user_permissions.add(Permission.objects.get(
            content_type__app_label="orders", codename="cancel_sent_item",
        ))
        self.client.force_login(another)
        self.assertEqual(self.client.get(self.detail).status_code, 403)
        with self.assertLogs("posrest.audit", level="WARNING") as log:
            self.assertEqual(self.client.post(self.url, {"reason_code": "wrong_order"}).status_code, 403)
        self.assertIn("order_access_denied", log.output[0])
        self.assertFalse(AuditEvent.objects.filter(action="item_cancelled").exists())
