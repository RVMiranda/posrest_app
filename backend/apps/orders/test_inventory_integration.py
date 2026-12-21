from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from queue import Queue
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OperatorPinAttempt, User
from apps.accounts.services import sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.inventory.forms import MenuLinkForm
from apps.inventory.models import (
    InventoryBalance,
    InventoryItem,
    InventoryMovement,
    InventoryWasteReview,
    ReviewStatus,
)
from apps.inventory.sales import resolve_waste_review
from apps.inventory.services import save_item, set_catalog_active, set_menu_product_link
from apps.inventory.tests import PIN, make_actor, make_item, post
from apps.menu.services import create_category, create_product, set_category_active
from apps.tables.services import create_table

from .models import ItemStatus, OrderStatus
from .payments import cancel_order
from .services import (
    add_order_item,
    cancel_sent_order_item,
    emit_kitchen_ticket,
    open_order,
    record_ticket_print,
    update_pending_item,
)
from .tests import make_catalog


def inventory_fixture(test):
    sync_role_groups_and_permissions()
    test.manager = make_actor("gerente_integra")
    test.waiter = make_actor("mesero_integra", User.Role.WAITER)
    test.table, test.category, test.product = make_catalog(test.manager)
    test.order = open_order(actor=test.waiter, table_id=test.table.pk)
    test.item = make_item(test.manager, item_type="countable", unit="piece")


def link(actor, item, product_id):
    item.refresh_from_db()
    return set_menu_product_link(actor=actor, item_id=item.pk, menu_product_id=product_id, expected_updated_at=item.updated_at)


def stock_of(item):
    return InventoryBalance.objects.get(pk=item.pk).stock_quantity


def issue(actor, order, *lines, key=None):
    return emit_kitchen_ticket(actor=actor, order_id=order.pk, item_ids=[line.pk for line in lines],
                               idempotency_key=key or uuid4(), expected_versions={line.pk: line.updated_at for line in lines})


def add(actor, order, product, quantity=1, notes=""):
    return add_order_item(actor=actor, order_id=order.pk, product_id=product.pk, quantity=quantity, notes=notes)


def cancel(actor, order, reason_code="wrong_order"):
    return cancel_order(actor=actor, order_id=order.pk, reason_code=reason_code, raw_pin=PIN)


def resolve(actor, review, status=ReviewStatus.RESTOCKED, notes=""):
    return resolve_waste_review(actor=actor, review_id=review.pk, status=status, notes=notes, raw_pin=PIN)


class InventoryOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        inventory_fixture(cls)

    def linked_stock(self, quantity):
        link(self.manager, self.item, self.product.pk)
        post(self.manager, self.item, quantity=quantity)

    def create_review(self):
        self.linked_stock("1")
        issue(self.waiter, self.order, add(self.waiter, self.order, self.product))
        cancel(self.waiter, self.order)
        return InventoryWasteReview.objects.get()

    def test_link_audit_records_only_present_references_and_protects_sales(self):
        link(self.manager, self.item, self.product.pk)
        link(self.manager, self.item, None)
        metadata = list(AuditEvent.objects.filter(action="inventory_item_updated").order_by("pk").values_list("metadata", flat=True))
        self.assertEqual(metadata[0]["new_menu_product_id"], self.product.pk)
        self.assertNotIn("previous_menu_product_id", metadata[0])
        self.assertEqual(metadata[1]["previous_menu_product_id"], self.product.pk)
        self.assertNotIn("new_menu_product_id", metadata[1])
        self.linked_stock("1")
        issue(self.waiter, self.order, add(self.waiter, self.order, self.product))
        with self.assertRaisesMessage(ValidationError, "ventas históricas"):
            link(self.manager, self.item, None)

    def test_linked_item_rejects_type_or_unit_change_and_hides_taken_products_in_form(self):
        link(self.manager, self.item, self.product.pk)
        self.item.refresh_from_db()
        other_item = make_item(self.manager, "libre", item_type="countable", unit="piece")
        other_product = create_product(actor=self.manager, category_id=self.category.pk, name="Libre", sku="", price=Decimal("12"))
        self.assertEqual(list(MenuLinkForm(item=other_item).fields["menu_product"].queryset), [other_product])
        self.assertEqual(list(MenuLinkForm(item=self.item).fields["menu_product"].queryset), [other_product, self.product])
        with self.assertRaises(ValidationError) as ctx:
            save_item(
                actor=self.manager, item_id=self.item.pk, code=self.item.code, name=self.item.name,
                item_type="ingredient", unit="piece", unit_cost=self.item.unit_cost,
                min_stock_threshold=self.item.min_stock_threshold, expected_updated_at=self.item.updated_at,
            )
        self.assertEqual(ctx.exception.code, "conflict")
        self.client.force_login(self.manager)
        response = self.client.post(reverse("inventory:item_edit", args=[self.item.pk]), {
            "code": self.item.code, "name": self.item.name, "item_type": "countable", "unit": "kg",
            "unit_cost": f"{self.item.unit_cost:.2f}", "min_stock_threshold": "1",
            "expected_updated_at": self.item.updated_at.isoformat(),
        })
        self.assertContains(response, "Quita el vínculo con el menú", status_code=409)
        self.item.refresh_from_db()
        self.assertEqual((self.item.item_type, self.item.unit), ("countable", "piece"))

    def test_drafts_and_emission_validate_combined_lines_under_the_same_link(self):
        plain = add(self.waiter, self.order, self.product, quantity=2)
        flavored = add(self.waiter, self.order, self.product, quantity=2, notes="Sin hielo")
        self.linked_stock("3")
        key = uuid4()
        with self.assertRaisesMessage(ValidationError, "quedan 3 unidades"):
            issue(self.waiter, self.order, flavored, plain, key=key)
        with self.assertRaises(ValidationError):
            add_order_item(actor=self.waiter, order_id=self.order.pk, product_id=self.product.pk, quantity=1, merge_draft=True)
        with self.assertRaises(ValidationError):
            update_pending_item(actor=self.waiter, order_id=self.order.pk, item_id=plain.pk,
                                expected_updated_at=plain.updated_at, product_id=self.product.pk, quantity=2,
                                notes="Separada", split_note=True)
        self.assertEqual(stock_of(self.item), 3)
        self.assertFalse(self.order.tickets.exists())
        post(self.manager, self.item)
        ticket = issue(self.waiter, self.order, plain, flavored, key=key)
        self.assertEqual(ticket, issue(self.waiter, self.order, flavored, plain, key=key))
        movements = list(InventoryMovement.objects.filter(movement_type="sale").order_by("pk"))
        self.assertEqual([entry.reference_order_item_id for entry in movements], [plain.pk, flavored.pk])
        self.assertEqual([entry.stock_after for entry in movements], [2, 0])
        self.assertEqual(len({entry.idempotency_key for entry in movements}), 2)
        self.assertEqual(AuditEvent.objects.filter(action="inventory_sale_deducted", order_id=self.order.pk,
                                                  occurred_at=ticket.emitted_at).count(), 2)

    def test_link_inactive_and_commercial_deactivation_are_revalidated(self):
        self.linked_stock("1")
        line = add(self.waiter, self.order, self.product)
        self.item.refresh_from_db()
        set_catalog_active(actor=self.manager, model=InventoryItem, pk=self.item.pk, is_active=False,
                           expected_updated_at=self.item.updated_at)
        with self.assertRaisesMessage(ValidationError, "está inactivo"):
            issue(self.waiter, self.order, line)
        set_category_active(actor=self.manager, category_id=self.category.pk, is_active=False)
        with self.assertRaisesMessage(ValidationError, "ya no está disponible en el menú"):
            issue(self.waiter, self.order, line)
        self.assertEqual(stock_of(self.item), 1)
        self.assertFalse(self.order.tickets.exists())

    def test_individual_then_total_cancellation_reuses_review_and_ignores_old_ticket(self):
        issue(self.waiter, self.order, add(self.waiter, self.order, self.product))
        self.linked_stock("2")
        item = add(self.waiter, self.order, self.product)
        another = add(self.waiter, self.order, self.product, notes="Sin hielo")
        ticket = issue(self.waiter, self.order, item, another)
        record_ticket_print(actor=self.waiter, order_id=self.order.pk, ticket_id=ticket.pk,
                            idempotency_key=uuid4(), outcome="printed", is_reprint=False)
        for _ in range(2):
            cancel_sent_order_item(actor=self.waiter, order_id=self.order.pk, item_id=item.pk, reason_code="late_food", raw_pin=PIN)
        cancel(self.waiter, self.order)
        cancel(self.waiter, self.order)
        reviews = InventoryWasteReview.objects.select_related("source_sale").order_by("source_sale__reference_order_item_id")
        self.assertEqual([(r.source_sale.reference_order_item_id, r.reason_code) for r in reviews],
                         [(item.pk, "late_food"), (another.pk, "wrong_order")])
        self.assertEqual(stock_of(self.item), 0)
        self.assertEqual(AuditEvent.objects.filter(action="inventory_waste_review_created", order_id=self.order.pk).count(), 2)

    def test_resolution_preserves_cost_and_note_for_inactive_article(self):
        review = self.create_review()
        original = review.source_sale
        post(self.manager, self.item, unit_cost=Decimal("31.50"))
        self.item.refresh_from_db()
        set_catalog_active(actor=self.manager, model=InventoryItem, pk=self.item.pk, is_active=False,
                           expected_updated_at=self.item.updated_at)
        resolved = resolve(self.manager, review, notes="Se devolvió al almacén")
        replay = resolve(self.manager, review, notes="Nota del reintento")
        self.assertEqual(resolved.resolution_note, replay.resolution_note)
        with self.assertRaisesMessage(ValidationError, "decisión distinta"):
            resolve(self.manager, review, ReviewStatus.WASTE)
        reversal = original.reversals.get()
        self.assertEqual((reversal.unit_cost_snapshot, reversal.quantity_delta), (original.unit_cost_snapshot, 1))
        self.assertEqual(stock_of(self.item), 2)
        self.assertFalse(InventoryItem.objects.get(pk=self.item.pk).is_active)
        self.assertEqual(AuditEvent.objects.get(action="inventory_sale_reversed").occurred_at, reversal.occurred_at)

    def test_review_overflow_and_postgres_deferred_invariant(self):
        review = self.create_review()
        post(self.manager, self.item, quantity="999999999")
        with self.assertRaisesMessage(ValidationError, "existencia máxima"):
            resolve(self.manager, review)
        review.refresh_from_db()
        self.assertEqual(review.status, ReviewStatus.PENDING)
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            InventoryWasteReview.objects.filter(pk=review.pk).update(
                status=ReviewStatus.RESTOCKED, resolved_by=self.manager, resolved_at=timezone.now(),
            )
            cursor.execute("SET CONSTRAINTS inventory_check_review IMMEDIATE")
        resolve(self.manager, review, ReviewStatus.WASTE)
        self.assertEqual(stock_of(self.item), 999999999)

    def test_audit_failure_rolls_back_emission_cancellation_and_resolution(self):
        self.linked_stock("1")
        line = add(self.waiter, self.order, self.product)
        with patch("apps.inventory.sales.record_audit_event", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            issue(self.waiter, self.order, line)
        line.refresh_from_db()
        self.assertIsNone(line.kitchen_ticket_id)
        self.assertEqual(stock_of(self.item), 1)
        self.assertFalse(self.order.tickets.exists())
        issue(self.waiter, self.order, line)
        with patch("apps.inventory.sales.record_audit_event", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            cancel(self.waiter, self.order)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.OPEN)
        self.assertFalse(InventoryWasteReview.objects.exists())
        cancel(self.waiter, self.order)
        review = InventoryWasteReview.objects.get()
        with patch("apps.inventory.sales.record_audit_event", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            resolve(self.manager, review)
        review.refresh_from_db()
        self.assertEqual(review.status, ReviewStatus.PENDING)
        self.assertFalse(review.source_sale.reversals.exists())
        self.assertEqual(stock_of(self.item), 0)

    def test_review_permission_and_invalid_pin(self):
        review = self.create_review()
        admin = make_actor("admin_revision", User.Role.ADMIN)
        admin_without_perm = User.objects.create_user("admin_sin_permiso", role=User.Role.ADMIN, is_staff=True)
        admin_without_perm.set_pin(PIN)
        admin_without_perm.save(update_fields=["pin_hash"])
        self.waiter.user_permissions.add(Permission.objects.get(content_type__app_label="inventory", codename="review_waste"))
        detail = reverse("inventory:review_detail", args=[review.pk])
        payload = {"status": ReviewStatus.RESTOCKED, "raw_pin": PIN}
        for actor in (admin_without_perm, self.waiter):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(reverse("inventory:reviews")).status_code, 403)
            self.assertEqual(self.client.post(detail, payload).status_code, 403)
            with self.assertRaises(PermissionDenied):
                resolve(actor, review)
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("inventory:index")), reverse("inventory:reviews"))
        self.assertContains(self.client.get(reverse("inventory:reviews")), self.item.name)
        self.assertContains(self.client.get(detail), self.item.name)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("inventory:reviews")), self.item.name)
        invalid = "123456"
        response = self.client.post(detail, payload | {"raw_pin": invalid})
        self.assertContains(response, "No se pudo validar el PIN")
        self.assertNotContains(response, invalid)
        self.assertEqual(OperatorPinAttempt.objects.get(actor=self.manager).failures, 1)
        self.client.force_login(admin)
        self.assertRedirects(self.client.post(detail, payload), detail)
        review.refresh_from_db()
        self.assertEqual((review.status, review.resolved_by_id), (ReviewStatus.RESTOCKED, admin.pk))

    def test_board_stock_and_reviews_queries_do_not_grow_per_row(self):
        self.linked_stock("1")
        board = reverse("orders:board") + f"?tab=products&order={self.order.pk}"
        self.client.force_login(self.waiter)
        with CaptureQueriesContext(connection) as board_before:
            self.assertContains(self.client.get(board), "Stock bajo · Quedan 1")
        extra = create_product(actor=self.manager, category_id=self.category.pk, name="Otro", sku="", price=Decimal("5"))
        extra_item = make_item(self.manager, "extra", item_type="countable", unit="piece")
        link(self.manager, extra_item, extra.pk)
        with CaptureQueriesContext(connection) as board_after:
            self.assertContains(self.client.get(board), "Agotado")
        self.assertEqual(len(board_before), len(board_after))
        self.assertContains(self.client.get(board + "&refresh=1"), "workspace-product-statuses")
        for headers in ({}, {"HX-Request": "true"}):
            response = self.client.post(reverse("orders:workspace_add", args=[self.order.pk, "add"]) + "?workspace=products",
                                        {"product": extra.pk}, headers=headers)
            self.assertContains(response, "quedan 0 unidades", status_code=409)
        self.client.force_login(self.manager)
        url = reverse("inventory:reviews")
        with CaptureQueriesContext(connection) as empty:
            self.assertContains(self.client.get(url), "No hay mermas")
        issue(self.waiter, self.order, add(self.waiter, self.order, self.product))
        cancel(self.waiter, self.order)
        with CaptureQueriesContext(connection) as one:
            self.assertContains(self.client.get(url), self.item.name)
        self.assertLessEqual(len(one), len(empty) + 1)
        post(self.manager, self.item, quantity="27")
        next_order = open_order(actor=self.waiter, table_id=self.table.pk)
        lines = [add(self.waiter, next_order, self.product, notes=f"Línea {number}") for number in range(27)]
        issue(self.waiter, next_order, *lines)
        cancel(self.waiter, next_order)
        with CaptureQueriesContext(connection) as many:
            self.assertContains(self.client.get(url + "?page=2"), "Página 2")
        self.assertEqual(len(many), len(one))


class InventoryOrderConcurrencyTests(TransactionTestCase):
    def setUp(self):
        inventory_fixture(self)
        self.second_waiter = make_actor("mesero_dos", User.Role.WAITER)
        self.second_manager = make_actor("gerente_dos")
        table = create_table(actor=self.manager, code="M02", name="Mesa dos", zone="", capacity=4, display_order=0)
        self.second_order = open_order(actor=self.second_waiter, table_id=table.pk)

    def on_connection(self, operation, ready):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '10s'")
                cursor.execute("SELECT pg_backend_pid()")
                ready(cursor.fetchone()[0])
            return operation()
        except ValidationError as exc:
            return getattr(exc, "code", None)
        finally:
            connections.close_all()

    def race(self, first, second):
        barrier = Barrier(2)
        pids = Queue()

        def ready(pid):
            pids.put(pid)
            barrier.wait(timeout=5)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.on_connection, operation, ready) for operation in (first, second)]
            results = [future.result(timeout=15) for future in futures]
        self.assertNotEqual(pids.get_nowait(), pids.get_nowait())
        return results

    def issue_after_change(self, line, mutation):
        pids = Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                mutation()
                future = pool.submit(self.on_connection, lambda: issue(self.waiter, self.order, line), pids.put)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    self.assertNotEqual(cursor.fetchone()[0], pids.get(timeout=5))
            return future.result(timeout=12)

    def test_two_waiters_cannot_take_the_last_unit(self):
        link(self.manager, self.item, self.product.pk)
        post(self.manager, self.item)
        first = add(self.waiter, self.order, self.product)
        second = add(self.second_waiter, self.second_order, self.product)
        results = self.race(lambda: issue(self.waiter, self.order, first),
                            lambda: issue(self.second_waiter, self.second_order, second))
        self.assertEqual(results.count("conflict"), 1)
        self.assertEqual(stock_of(self.item), 0)
        self.assertEqual(InventoryMovement.objects.filter(movement_type="sale").count(), 1)

    def test_crossed_categories_lock_in_primary_key_order(self):
        lower_category = self.category
        higher_category = create_category(actor=self.manager, name="Alimentos", display_order=0)
        products = [create_product(actor=self.manager, category_id=category.pk, name=f"P-{index}", sku="", price=Decimal("10"))
                    for index, category in enumerate((higher_category, lower_category))]
        items = [self.item, make_item(self.manager, "otra", item_type="countable", unit="piece")]
        for item, product in zip(reversed(items), products, strict=False):
            link(self.manager, item, product.pk)
            post(self.manager, item, quantity="2")
        first_lines = [add(self.waiter, self.order, product) for product in products]
        second_lines = [add(self.second_waiter, self.second_order, product) for product in reversed(products)]
        self.race(lambda: issue(self.waiter, self.order, *first_lines),
                  lambda: issue(self.second_waiter, self.second_order, *second_lines))
        self.assertEqual(InventoryMovement.objects.filter(movement_type="sale").count(), 4)
        self.assertEqual([stock_of(item) for item in items], [0, 0])

    def test_concurrent_link_and_unlink_change_emission_availability(self):
        line = add(self.waiter, self.order, self.product)
        result = self.issue_after_change(line, lambda: link(self.manager, self.item, self.product.pk))
        self.assertEqual(result, "conflict")
        ticket = self.issue_after_change(line, lambda: link(self.manager, self.item, None))
        self.assertEqual(ticket.items.get().pk, line.pk)
        self.assertFalse(InventoryMovement.objects.filter(movement_type="sale").exists())

    def test_concurrent_draft_version_change_blocks_old_emission(self):
        line = add(self.waiter, self.order, self.product)
        result = self.issue_after_change(line, lambda: update_pending_item(
            actor=self.waiter, order_id=self.order.pk, item_id=line.pk, expected_updated_at=line.updated_at,
            product_id=self.product.pk, quantity=2,
        ))
        self.assertEqual(result, "conflict")
        line.refresh_from_db()
        self.assertEqual((line.quantity, line.status, line.kitchen_ticket_id), (2, ItemStatus.PENDING, None))

    def test_identical_and_contradictory_review_resolutions_serialize(self):
        link(self.manager, self.item, self.product.pk)
        post(self.manager, self.item, quantity="2")
        issue(self.waiter, self.order, add(self.waiter, self.order, self.product),
              add(self.waiter, self.order, self.product, notes="Otra línea"))
        cancel(self.waiter, self.order)
        first, second = InventoryWasteReview.objects.order_by("pk")
        same = self.race(lambda: resolve(self.manager, first, notes="Una"), lambda: resolve(self.second_manager, first, notes="Dos"))
        self.assertEqual([result.status for result in same], [ReviewStatus.RESTOCKED] * 2)
        self.assertEqual(same[0].resolution_note, same[1].resolution_note)
        different = self.race(lambda: resolve(self.manager, second), lambda: resolve(self.second_manager, second, ReviewStatus.WASTE))
        self.assertEqual(different.count("conflict"), 1)
        self.assertEqual(AuditEvent.objects.filter(action__in=["inventory_sale_reversed", "inventory_waste_confirmed"]).count(), 2)
        self.assertEqual(stock_of(self.item), InventoryMovement.objects.filter(movement_type="sale_reversal").count())
