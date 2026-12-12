from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from queue import Queue
from threading import Barrier, Event
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import ROLE_GROUP_NAMES, sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.audit.services import record_audit_event
from apps.menu.services import create_category, create_product, set_category_active, update_product
from apps.tables.services import create_table, deactivate_table

from .models import (
    ItemStatus,
    KitchenPrintAttempt,
    KitchenTicket,
    Order,
    OrderItem,
    OrderStatus,
    PaymentStatus,
    PrintStatus,
)
from .services import (
    add_order_item,
    emit_kitchen_ticket,
    mark_item_delivered,
    open_order,
    record_ticket_print,
    remove_pending_item,
    update_pending_item,
)


def make_operator(username, role):
    user = User.objects.create_user(username=username, role=role, is_staff=(role == User.Role.ADMIN))
    user.groups.add(Group.objects.get(name=ROLE_GROUP_NAMES[role]))
    return user


def make_catalog(actor):
    table = create_table(actor=actor, code="M01", name="Mesa uno", zone="", capacity=4, display_order=0)
    category = create_category(actor=actor, name="Bebidas", display_order=0)
    product = create_product(actor=actor, category_id=category.pk, name="Limonada", sku="", price=Decimal("25.10"))
    return table, category, product


class OrderIntegrityTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.manager = make_operator("gerente_prueba", User.Role.MANAGER)
        self.waiter = make_operator("mesero_prueba", User.Role.WAITER)
        self.table, self.category, self.product = make_catalog(self.manager)

    def _draft(self, order, actor=None, **changes):
        fields = {"product_id": self.product.pk, "quantity": 1, "notes": "Sin hielo"}
        return add_order_item(actor=actor or self.waiter, order_id=order.pk, **(fields | changes))

    def _on_connection(self, operation, ready):
        try:
            actor = User.objects.get(pk=self.waiter.pk)
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '10s'")
                cursor.execute("SELECT pg_backend_pid()")
                ready(cursor.fetchone()[0])
            return operation(actor)
        finally:
            connections.close_all()

    def _race(self, first, second):
        barrier = Barrier(2)
        pids = Queue()

        def ready(pid):
            pids.put(pid)
            barrier.wait(timeout=5)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(self._on_connection, operation, ready) for operation in (first, second)]
            results = [job.result(timeout=15) for job in jobs]
        self.assertNotEqual(pids.get_nowait(), pids.get_nowait())
        return results

    def test_concurrent_open_and_closed_unpaid_or_partial_keep_table(self):
        def open_same(actor):
            return open_order(actor=actor, table_id=self.table.pk).pk

        keys = self._race(open_same, open_same)
        self.assertEqual(keys[0], keys[1])
        self.assertEqual(AuditEvent.objects.filter(action="order_opened").count(), 1)
        old = Order.objects.get(pk=keys[0])
        now = timezone.now()
        for payment_status in (PaymentStatus.UNPAID, PaymentStatus.PARTIAL):
            Order.objects.filter(pk=old.pk).update(status=OrderStatus.CLOSED, closed_at=now, payment_status=payment_status)
            self.assertEqual(open_same(self.waiter), old.pk)
            with self.assertRaises(IntegrityError) as error, transaction.atomic():
                Order.objects.create(table=self.table, opened_by=self.waiter, opened_at=now, updated_at=now)
            self.assertEqual(error.exception.__cause__.diag.constraint_name, "orders_order_one_current_per_table")

        Order.objects.filter(pk=old.pk).update(payment_status=PaymentStatus.PAID, paid_at=now)
        self.assertNotEqual(open_same(self.waiter), old.pk)
        self.assertEqual(Order.objects.count(), 2)

    def test_postgres_rejects_invalid_order_item_and_print_state(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        item = self._draft(order)
        ticket = emit_kitchen_ticket(actor=self.waiter, order_id=order.pk, item_ids=[item.pk], idempotency_key=uuid4())
        for queryset, fields, constraint in (
            (Order.objects.filter(pk=order.pk), {"status": "closed"}, "orders_order_closed_timestamp"),
            (Order.objects.filter(pk=order.pk), {"payment_status": "paid", "paid_at": timezone.now()}, "orders_order_paid_timestamp"),
            (OrderItem.objects.filter(pk=item.pk), {"quantity": 0}, "orders_item_positive_quantity"),
            (OrderItem.objects.filter(pk=item.pk), {"status": "delivered"}, "orders_item_delivery_fields"),
            (KitchenTicket.objects.filter(pk=ticket.pk), {"print_status": "printed"}, "orders_ticket_print_timestamp"),
        ):
            with self.subTest(constraint=constraint):
                with self.assertRaises(IntegrityError) as error, transaction.atomic():
                    queryset.update(**fields)
                self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)
        with self.assertRaises(IntegrityError) as error, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE orders_orderitem SET unit_price_snapshot = 'NaN'::numeric WHERE id = %s", [item.pk])
        self.assertEqual(error.exception.__cause__.diag.constraint_name, "orders_item_finite_price")

    def test_parallel_workspace_capture_merges_and_audits_without_lost_units(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)

        def tap(actor):
            return add_order_item(
                actor=actor, order_id=order.pk, product_id=self.product.pk, quantity=1, merge_draft=True,
            ).pk

        self.assertEqual(len(set(self._race(tap, tap))), 1)
        item = order.items.get()
        self.assertEqual(item.quantity, 2)
        self.assertEqual(AuditEvent.objects.filter(action="item_added").count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="item_updated").count(), 1)

    def test_parallel_capture_and_catalog_changes_preserve_price_and_existing_entries(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)

        def capture(actor):
            return self._draft(order, actor=actor).pk

        keys = self._race(capture, capture)
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual(OrderItem.objects.filter(order=order).count(), 2)
        update_product(
            actor=self.manager, product_id=self.product.pk, expected_updated_at=self.product.updated_at,
            category_id=self.category.pk, name="Limonada nueva", sku="", price=Decimal("30.05"),
        )
        latest = self._draft(order)
        self.assertEqual(latest.unit_price_snapshot, Decimal("30.05"))
        first = OrderItem.objects.get(pk=keys[0])
        self.assertEqual((first.product_name_snapshot, first.unit_price_snapshot), ("Limonada", Decimal("25.10")))
        amended = update_pending_item(
            actor=self.waiter, order_id=order.pk, item_id=first.pk, expected_updated_at=first.updated_at,
            product_id=self.product.pk, quantity=2, notes="Una sin hielo",
        )
        self.assertEqual(amended.subtotal, Decimal("50.20"))
        with self.assertRaises(ValidationError) as conflict:
            remove_pending_item(actor=self.waiter, order_id=order.pk, item_id=first.pk, expected_updated_at=first.updated_at)
        self.assertEqual(conflict.exception.code, "conflict")
        set_category_active(actor=self.manager, category_id=self.category.pk, is_active=False)
        with self.assertRaises(ValidationError):
            self._draft(order)
        amended.refresh_from_db()
        self.assertEqual(amended.subtotal, Decimal("50.20"))

    def test_category_deactivation_linearizes_against_capture(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        ready = Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                set_category_active(actor=self.manager, category_id=self.category.pk, is_active=False)
                job = pool.submit(self._on_connection, lambda actor: self._draft(order, actor), ready.put)
                pid = ready.get(timeout=5)
                waiting = Event()
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_stat_clear_snapshot()")
                        cursor.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", [pid])
                        if cursor.fetchone() == ("Lock",):
                            waiting.set()
                            break
                    sleep(0.02)
                self.assertTrue(waiting.is_set())
            with self.assertRaises(ValidationError):
                job.result(timeout=10)
        self.assertFalse(order.items.exists())
        self.assertFalse(AuditEvent.objects.filter(action="item_added").exists())

    def test_concurrent_emission_exact_replay_and_cross_order_conflicts(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        first = self._draft(order)
        later = self._draft(order)
        key = uuid4()

        def emit(actor):
            return emit_kitchen_ticket(actor=actor, order_id=order.pk, item_ids=[first.pk], idempotency_key=key).pk

        results = self._race(emit, emit)
        self.assertEqual(results[0], results[1])
        self.assertEqual(AuditEvent.objects.filter(action="ticket_emitted", order_id=order.pk).count(), 1)
        self.assertEqual(KitchenTicket.objects.get(pk=results[0]).items.get(), first)
        with self.assertRaises(ValidationError):
            emit_kitchen_ticket(actor=self.waiter, order_id=order.pk, item_ids=[later.pk], idempotency_key=key)
        with self.assertRaises(ValidationError):
            emit_kitchen_ticket(actor=self.waiter, order_id=order.pk, item_ids=[first.pk], idempotency_key=uuid4())
        self.assertTrue(OrderItem.objects.get(pk=later.pk).is_unissued)
        with self.assertRaises(ValidationError):
            remove_pending_item(actor=self.waiter, order_id=order.pk, item_id=first.pk, expected_updated_at=first.updated_at)

        second_table = create_table(actor=self.manager, code="M02", name="Mesa dos", zone="", capacity=4, display_order=0)
        different_order = open_order(actor=self.waiter, table_id=second_table.pk)
        with self.assertRaises(ValidationError):
            emit_kitchen_ticket(actor=self.waiter, order_id=different_order.pk, item_ids=[later.pk], idempotency_key=uuid4())
        with self.assertRaises(KitchenTicket.DoesNotExist):
            record_ticket_print(
                actor=self.waiter, order_id=different_order.pk, ticket_id=results[0], idempotency_key=uuid4(),
                outcome="printed", is_reprint=False,
            )

    def test_print_outcomes_prepare_only_selected_entries_and_never_reverse_delivery(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        first = self._draft(order)
        second = self._draft(order)
        ticket = emit_kitchen_ticket(actor=self.waiter, order_id=order.pk, item_ids=[first.pk], idempotency_key=uuid4())

        def record(outcome, *, key=None, reprint=False):
            return record_ticket_print(
                actor=self.waiter, order_id=order.pk, ticket_id=ticket.pk, outcome=outcome,
                idempotency_key=key or uuid4(), is_reprint=reprint,
            )

        failed_key = uuid4()
        attempt = record("uncertain", key=failed_key)
        self.assertEqual(record("uncertain", key=failed_key), attempt)
        self.assertEqual(ticket.print_attempts.count(), 1)
        with self.assertRaises(ValidationError):
            record("printed", key=failed_key)
        first.refresh_from_db()
        self.assertEqual(first.status, ItemStatus.PENDING)
        with self.assertRaises(ValidationError):
            mark_item_delivered(actor=self.waiter, order_id=order.pk, item_id=first.pk)

        confirmation = record("printed")
        ticket.refresh_from_db()
        self.assertEqual(ticket.printed_at, confirmation.occurred_at)
        first.refresh_from_db()
        self.assertEqual(first.status, ItemStatus.IN_PREPARATION)
        second.refresh_from_db()
        self.assertTrue(second.is_unissued)
        self.assertEqual(
            AuditEvent.objects.get(action="item_preparation_started", order_id=order.pk).occurred_at,
            ticket.printed_at,
        )

        now = timezone.now()
        Order.objects.filter(pk=order.pk).update(status=OrderStatus.CLOSED, closed_at=now)
        delivered = mark_item_delivered(actor=self.waiter, order_id=order.pk, item_id=first.pk)
        self.assertEqual(mark_item_delivered(actor=self.waiter, order_id=order.pk, item_id=first.pk).delivered_at, delivered.delivered_at)
        record("failed", reprint=True)
        ticket.refresh_from_db()
        order.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(ticket.print_status, PrintStatus.PRINTED)
        self.assertEqual(ticket.printed_at, confirmation.occurred_at)
        self.assertEqual(order.status, OrderStatus.CLOSED)
        self.assertEqual(first.status, ItemStatus.DELIVERED)
        self.assertEqual(AuditEvent.objects.filter(action="item_delivered").count(), 1)
        self.assertEqual(list(ticket.print_attempts.values_list("number", "is_reprint")), [(1, False), (2, False), (3, True)])

    def test_audit_failure_reverts_print_attempt_preparation_and_logging(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        item = self._draft(order)
        ticket = emit_kitchen_ticket(actor=self.waiter, order_id=order.pk, item_ids=[item.pk], idempotency_key=uuid4())
        baseline = AuditEvent.objects.filter(order_id=order.pk).count()

        def fail_preparation(**event):
            if event["action"] == "item_preparation_started":
                raise IntegrityError("Fallo simulado")
            return record_audit_event(**event)

        with (
            patch("apps.orders.services.record_audit_event", side_effect=fail_preparation),
            patch("apps.audit.services.audit_logger.info") as log,
        ):
            with self.assertRaises(IntegrityError):
                record_ticket_print(
                    actor=self.waiter, order_id=order.pk, ticket_id=ticket.pk, idempotency_key=uuid4(),
                    outcome="printed", is_reprint=False,
                )
            log.assert_not_called()
        ticket.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual((ticket.print_status, item.status), (PrintStatus.PENDING, ItemStatus.PENDING))
        self.assertFalse(KitchenPrintAttempt.objects.filter(ticket=ticket).exists())
        self.assertEqual(AuditEvent.objects.filter(order_id=order.pk).count(), baseline)

    def test_new_comanda_after_delivery_excludes_previously_sent_and_removed_entries(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        first = self._draft(order)
        previous = emit_kitchen_ticket(
            actor=self.waiter, order_id=order.pk, item_ids=[first.pk], idempotency_key=uuid4(),
        )
        record_ticket_print(
            actor=self.waiter, order_id=order.pk, ticket_id=previous.pk,
            idempotency_key=uuid4(), outcome="printed", is_reprint=False,
        )
        mark_item_delivered(actor=self.waiter, order_id=order.pk, item_id=first.pk)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.OPEN)

        obsolete = self._draft(order)
        extra = self._draft(order, quantity=2)
        obsolete_id = obsolete.pk
        remove_pending_item(
            actor=self.waiter, order_id=order.pk, item_id=obsolete_id, expected_updated_at=obsolete.updated_at,
        )
        event = AuditEvent.objects.get(order_id=order.pk, action="item_removed")
        self.assertEqual(event.entity_id, obsolete_id)
        self.assertEqual(event.metadata, {"product_id": self.product.pk, "quantity": 1, "unit_price": "25.10"})
        self.assertFalse(OrderItem.objects.filter(pk=obsolete_id).exists())

        following = emit_kitchen_ticket(
            actor=self.waiter, order_id=order.pk, item_ids=[extra.pk], idempotency_key=uuid4(),
        )
        self.assertEqual((previous.number, following.number), (1, 2))
        self.assertEqual(list(previous.items.values_list("pk", "status")), [(first.pk, ItemStatus.DELIVERED)])
        self.assertEqual(list(following.items.values_list("pk", "status")), [(extra.pk, ItemStatus.PENDING)])

    def test_quantity_total_bounds_and_order_access_after_table_deactivation(self):
        order = open_order(actor=self.waiter, table_id=self.table.pk)
        with self.assertRaises(ValidationError):
            self._draft(order, quantity=0)
        expensive = create_product(
            actor=self.manager, category_id=self.category.pk, name="Precio máximo", sku="",
            price=Decimal("99999999.99"),
        )
        with self.assertRaises(ValidationError):
            self._draft(order, product_id=expensive.pk, quantity=2_147_483_647)
        self.assertFalse(order.items.exists())
        deactivate_table(actor=self.manager, table_id=self.table.pk)
        self.assertEqual(open_order(actor=self.waiter, table_id=self.table.pk), order)
        with self.assertRaises(ValidationError):
            self._draft(order)

    def test_audit_uses_operation_time_across_local_midnight_and_filters_by_order(self):
        zone = ZoneInfo(settings.TIME_ZONE)
        before = datetime(2026, 12, 10, 23, 59, 59, 123456, tzinfo=zone)
        after = datetime(2026, 12, 11, 0, 0, 0, 123456, tzinfo=zone)
        with patch("apps.orders.services.timezone.now", side_effect=[before, after]):
            order = open_order(actor=self.waiter, table_id=self.table.pk)
            item = self._draft(order)
        self.client.force_login(self.manager)
        for instant, action in ((before, "order_opened"), (after, "item_added")):
            response = self.client.get(reverse("audit:event_list"), {"date": instant.date(), "order_id": order.pk})
            self.assertEqual([(event.action, event.occurred_at) for event in response.context["events"]], [(action, instant)])
        self.assertEqual(item.created_at, after)


class OrderWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.admin = make_operator("admin_prueba", User.Role.ADMIN)
        cls.manager = make_operator("gerente_prueba", User.Role.MANAGER)
        cls.waiter = make_operator("mesero_prueba", User.Role.WAITER)
        cls.other = make_operator("otro_mesero_prueba", User.Role.WAITER)
        cls.table, _, cls.product = make_catalog(cls.manager)
        cls.order = open_order(actor=cls.waiter, table_id=cls.table.pk)

    def test_workspace_note_split_and_versioned_emission(self):
        self.client.force_login(self.waiter)
        add = reverse("orders:workspace_add", args=[self.order.pk, "add"]) + "?workspace=products"
        for _ in range(2):
            self.assertEqual(self.client.post(add, {"product": self.product.pk}).status_code, 302)
        draft = self.order.items.get()
        note_url = reverse("orders:workspace_item", args=[self.order.pk, draft.pk, "note"]) + "?workspace=products"
        stale_version = draft.updated_at.isoformat()
        note = {"expected_updated_at": stale_version, "notes": "Sin hielo"}
        self.assertEqual(self.client.post(note_url, note, HTTP_HX_REQUEST="true").status_code, 200)
        self.assertEqual(self.client.post(note_url, note).status_code, 409)
        draft.refresh_from_db()
        self.assertEqual((draft.quantity, draft.notes), (1, ""))
        special = self.order.items.exclude(pk=draft.pk).get()
        self.assertEqual((special.quantity, special.notes, special.unit_price_snapshot), (1, "Sin hielo", draft.unit_price_snapshot))
        emission = reverse("orders:ticket_emit", args=[self.order.pk]) + "?workspace=products"
        payload = {"item_ids": [draft.pk], "idempotency_key": str(uuid4()), f"version_{draft.pk}": stale_version}
        self.assertContains(self.client.post(emission, payload), "La selección ya cambió", status_code=409)
        payload[f"version_{draft.pk}"] = draft.updated_at.isoformat()
        result = self.client.post(emission, payload, follow=True)
        self.assertContains(result, "Confirmar que salió el ticket")
        self.assertEqual(self.client.post(emission, payload).status_code, 302)
        self.assertEqual(self.order.tickets.count(), 1)
        self.assertFalse(self.order.tickets.get().print_attempts.exists())

    def test_workspace_checks_authorization_on_deep_links_and_posts(self):
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("orders:board"), {"table": self.table.pk}), "fuera de tu alcance")
        self.assertEqual(self.client.get(reverse("orders:board"), {"order": self.order.pk}).status_code, 403)
        url = reverse("orders:workspace_add", args=[self.order.pk, "add"])
        self.assertEqual(self.client.post(url, {"product": self.product.pk}).status_code, 403)
        self.assertFalse(self.order.items.exists())

    def test_htmx_capture_html_edit_and_print_flow_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.waiter)
        detail = reverse("orders:detail", args=[self.order.pk])
        page = client.get(detail)
        self.assertContains(page, "Agregar entrada")
        csrf = client.cookies[settings.CSRF_COOKIE_NAME].value
        data = {"product": self.product.pk, "quantity": 2, "notes": "<b>Sin hielo</b>"}
        add = reverse("orders:item_add", args=[self.order.pk])
        self.assertEqual(client.post(add, data, HTTP_HX_REQUEST="true").status_code, 403)
        fragment = client.post(add, data, HTTP_HX_REQUEST="true", HTTP_X_CSRFTOKEN=csrf)
        self.assertContains(fragment, "Limonada")
        self.assertContains(fragment, "&lt;b&gt;Sin hielo&lt;/b&gt;")
        self.assertNotContains(fragment, "<html")
        entry = self.order.items.get()
        edit = reverse("orders:item_edit", args=[self.order.pk, entry.pk])
        version = client.get(edit).context["form"]["expected_updated_at"].value()
        update = data | {"expected_updated_at": version, "quantity": 3, "csrfmiddlewaretoken": csrf}
        self.assertRedirects(client.post(edit, update), detail)
        self.assertContains(client.post(edit, update), "La entrada cambió", status_code=409)

        payload = {"item_ids": [entry.pk], "idempotency_key": str(uuid4()), "csrfmiddlewaretoken": csrf}
        emit = reverse("orders:ticket_emit", args=[self.order.pk])
        self.assertEqual(client.post(emit, payload).status_code, 302)
        ticket = self.order.tickets.get()
        self.assertEqual(client.post(emit, payload).url, reverse("orders:ticket_print", args=[ticket.pk]))
        self.assertEqual(client.get(edit).status_code, 409)
        paper = client.get(reverse("orders:ticket_print", args=[ticket.pk]), {"width": "58"})
        self.assertContains(paper, "ticket-width-58")
        self.assertContains(paper, "3 × Limonada")
        self.assertFalse(ticket.print_attempts.exists())
        result = reverse("orders:ticket_result", args=[ticket.pk])
        request = {"outcome": "printed", "is_reprint": "0", "idempotency_key": str(paper.context["attempt_key"])}
        self.assertEqual(client.get(result).status_code, 405)
        self.assertEqual(client.post(result, request).status_code, 403)
        self.assertEqual(client.post(result, request | {"csrfmiddlewaretoken": csrf}).status_code, 302)
        delivery_url = reverse("orders:item_deliver", args=[self.order.pk, entry.pk])
        self.assertRedirects(client.post(delivery_url, {"csrfmiddlewaretoken": csrf}), detail)
        self.assertContains(client.get(detail), "Entregada")

    def test_waiter_scope_applies_to_polling_and_direct_mutations_and_admin_is_read_only(self):
        item = add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=self.product.pk, quantity=1)
        ticket = emit_kitchen_ticket(actor=self.waiter, order_id=self.order.pk, item_ids=[item.pk], idempotency_key=uuid4())
        self.client.force_login(self.other)
        rows = self.client.get(reverse("orders:board_rows"))
        self.assertContains(rows, "Ocupada")
        self.assertNotContains(rows, reverse("orders:detail", args=[self.order.pk]))
        for url in (reverse("orders:detail", args=[self.order.pk]), reverse("orders:ticket_print", args=[ticket.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(reverse("orders:open", args=[self.table.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("orders:item_deliver", args=[self.order.pk, item.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("orders:ticket_result", args=[ticket.pk])).status_code, 403)
        with self.assertRaises(PermissionDenied):
            mark_item_delivered(actor=self.other, order_id=self.order.pk, item_id=item.pk)

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("orders:board")), "Ver orden")
        detail = reverse("admin:orders_order_change", args=[self.order.pk])
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.post(detail, {}).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:orders_order_add")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:orders_kitchenticket_delete", args=[ticket.pk])).status_code, 403)

    def test_print_and_reprint_require_distinct_permissions(self):
        item = add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=self.product.pk, quantity=1)
        ticket = emit_kitchen_ticket(actor=self.waiter, order_id=self.order.pk, item_ids=[item.pk], idempotency_key=uuid4())
        record_ticket_print(
            actor=self.waiter, order_id=self.order.pk, ticket_id=ticket.pk, idempotency_key=uuid4(),
            outcome="printed", is_reprint=False,
        )
        self.manager.groups.clear()
        self.manager.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="orders", codename__in=["view_order", "record_ticket_print"],
            ),
        )
        self.client.force_login(self.manager)
        paper = reverse("orders:ticket_print", args=[ticket.pk])
        self.assertNotContains(self.client.get(paper), "Preparar reimpresión")
        self.assertEqual(self.client.get(paper, {"reprint": "1"}).status_code, 403)
        result = self.client.post(reverse("orders:ticket_result", args=[ticket.pk]), {
            "idempotency_key": str(uuid4()), "is_reprint": "1", "outcome": "printed",
        })
        self.assertEqual(result.status_code, 403)
        self.assertEqual(ticket.print_attempts.count(), 1)
