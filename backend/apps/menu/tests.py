from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import ROLE_GROUP_NAMES, sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.audit.services import record_audit_event

from .models import Category, Product
from .selectors import available_products
from .services import (
    create_category,
    create_product,
    set_category_active,
    set_product_active,
    set_product_availability,
    update_product,
)


def make_operator(role):
    actor = User.objects.create_user(username=role, role=role, is_staff=(role == User.Role.ADMIN))
    actor.groups.add(Group.objects.get(name=ROLE_GROUP_NAMES[role]))
    return actor


def make_product(actor, category, **changes):
    values = {"name": "Ensalada", "sku": "", "price": Decimal("12.30")}
    return create_product(actor=actor, category_id=category.pk, **(values | changes))


def change_product(actor, product, **changes):
    values = {
        "product_id": product.pk, "expected_updated_at": product.updated_at, "category_id": product.category_id,
        "name": product.name, "sku": product.sku, "price": product.price,
    }
    return update_product(actor=actor, **(values | changes))


class MenuIntegrityTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.manager = make_operator(User.Role.MANAGER)
        self.category = create_category(actor=self.manager, name="Entradas", display_order=1)

    def test_postgres_constraints_and_inactive_identifiers(self):
        instant = timezone.now()
        dates = {"created_at": instant, "updated_at": instant}
        defaults = {"category": self.category, "name": "Producto", "price": Decimal("0"), **dates}
        Product.objects.create(**defaults)
        Product.objects.create(**defaults)
        first = Product.objects.create(**defaults, sku="ab")
        set_product_active(actor=self.manager, product_id=first.pk, is_active=False)
        set_category_active(actor=self.manager, category_id=self.category.pk, is_active=False)
        for model, values, constraint in (
            (Product, defaults | {"name": " \t "}, "menu_product_non_empty_name"),
            (Product, defaults | {"price": Decimal("-0.01")}, "menu_product_non_negative_price"),
            (Product, defaults | {"sku": "AB"}, "menu_product_unique_lower_sku"),
            (Category, dates | {"name": "ENTRADAS"}, "menu_category_unique_lower_name"),
            (Category, dates | {"name": " "}, "menu_category_non_empty_name"),
        ):
            with self.subTest(constraint=constraint, values=values):
                with self.assertRaises(IntegrityError) as error, transaction.atomic():
                    model.objects.create(**values)
                self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)

        # Django rejects NaN before sending it; exercise the PostgreSQL constraint directly.
        with self.assertRaises(IntegrityError) as error, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE menu_product SET price = 'NaN'::numeric WHERE id = %s", [first.pk])
        self.assertEqual(error.exception.__cause__.diag.constraint_name, "menu_product_non_negative_price")

    def test_prices_and_audit_for_price_details_and_combined_edits(self):
        for price in (Decimal("NaN"), Decimal("-0.01"), Decimal("12.301"), Decimal("1E8"), 12.3):
            with self.subTest(price=price), self.assertRaises(ValidationError) as error:
                make_product(self.manager, self.category, price=price)
            self.assertIn("price", error.exception.message_dict)
        product = make_product(self.manager, self.category, price=Decimal("-0.00"))
        created = AuditEvent.objects.get(action="product_created")
        self.assertEqual(created.metadata["price"], "0.00")
        self.assertEqual(created.occurred_at, product.created_at)
        self.assertEqual(product.created_at, product.updated_at)

        for fields, actions in (
            ({"price": Decimal("99.10")}, ["product_price_changed"]),
            ({"name": "Ensalada chica"}, ["product_updated"]),
            ({"name": "Ensalada grande", "price": Decimal("70.05")}, ["product_updated", "product_price_changed"]),
        ):
            product = change_product(self.manager, product, **fields)
            events = AuditEvent.objects.filter(occurred_at=product.updated_at)
            self.assertCountEqual(events.values_list("action", flat=True), actions)
        price_events = AuditEvent.objects.filter(action="product_price_changed").order_by("id")
        self.assertEqual(list(price_events.values_list("metadata", flat=True)), [
            {"previous_price": "0.00", "new_price": "99.10"},
            {"previous_price": "99.10", "new_price": "70.05"},
        ])
        product.refresh_from_db()
        self.assertEqual(product.price, Decimal("70.05"))

    def test_second_event_failure_reverts_product_first_event_and_log(self):
        product = make_product(self.manager, self.category)

        def fail_price_event(**event):
            if event["action"] == "product_price_changed":
                raise IntegrityError("Escritura simulada")
            return record_audit_event(**event)

        with (
            patch("apps.menu.services.record_audit_event", side_effect=fail_price_event),
            patch("apps.audit.services.audit_logger.info") as log,
        ):
            with self.assertRaises(IntegrityError):
                change_product(self.manager, product, name="Actualizado", price=Decimal("15.01"))
            log.assert_not_called()
        product.refresh_from_db()
        self.assertEqual((product.name, product.price), ("Ensalada", Decimal("12.30")))
        self.assertEqual(AuditEvent.objects.filter(entity_type="product").count(), 1)

    def test_category_hides_products_and_reactivation_preserves_flags_prices_and_dates(self):
        available = make_product(self.manager, self.category)
        sold_out = make_product(self.manager, self.category, name="Agotado")
        inactive = make_product(self.manager, self.category, name="Inactivo")
        set_product_availability(actor=self.manager, product_id=sold_out.pk, is_available=False)
        set_product_active(actor=self.manager, product_id=inactive.pk, is_active=False)
        products = Product.objects.order_by("pk").values_list("is_active", "is_available", "price", "updated_at")
        before = list(products)
        with self.assertRaises(ValidationError):
            set_category_active(actor=self.manager, category_id=self.category.pk, is_active="False")
        with self.assertRaises(ValidationError):
            set_product_active(actor=self.manager, product_id=available.pk, is_active="False")

        set_category_active(actor=self.manager, category_id=self.category.pk, is_active=False)
        self.assertFalse(available_products().exists())
        self.assertEqual(list(products.all()), before)
        with self.assertRaises(ValidationError):
            set_product_active(actor=self.manager, product_id=inactive.pk, is_active=True)
        with self.assertRaises(ValidationError):
            set_product_availability(actor=self.manager, product_id=available.pk, is_available=False)

        set_category_active(actor=self.manager, category_id=self.category.pk, is_active=True)
        self.assertEqual(list(available_products()), [available])

    def _on_connection(self, operation, ready):
        try:
            actor = User.objects.get(pk=self.manager.pk)
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '10s'")
                cursor.execute("SELECT pg_backend_pid()")
                ready(cursor.fetchone()[0])
            return operation(actor)
        finally:
            connections.close_all()

    def _wait_for_lock(self, pid):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", [pid])
                if cursor.fetchone() == ("Lock",):
                    return
            sleep(0.02)
        self.fail("La conexión de prueba no esperó el bloqueo.")

    def test_category_deactivation_serializes_creation_transfer_and_reactivation(self):
        other = create_category(actor=self.manager, name="Platos", display_order=2)
        transfer = make_product(self.manager, other)
        inactive = make_product(self.manager, self.category)
        inactive = set_product_active(actor=self.manager, product_id=inactive.pk, is_active=False)
        for operation in (
            lambda actor: make_product(actor, self.category, name="Alta concurrente"),
            lambda actor: change_product(actor, transfer, category_id=self.category.pk),
            lambda actor: set_product_active(actor=actor, product_id=inactive.pk, is_active=True),
        ):
            ready = Queue()
            with ThreadPoolExecutor(max_workers=1) as pool:
                with transaction.atomic():
                    set_category_active(actor=self.manager, category_id=self.category.pk, is_active=False)
                    future = pool.submit(self._on_connection, operation, ready.put)
                    self._wait_for_lock(ready.get(timeout=5))
                with self.assertRaises(ValidationError) as error:
                    future.result(timeout=10)
                self.assertIn("category", error.exception.message_dict)
                set_category_active(actor=self.manager, category_id=self.category.pk, is_active=True)

        transfer.refresh_from_db()
        inactive.refresh_from_db()
        self.assertEqual(transfer.category_id, other.pk)
        self.assertFalse(inactive.is_active)
        self.assertEqual(Product.objects.count(), 2)
        self.assertFalse(AuditEvent.objects.filter(action__in=["product_updated", "product_reactivated"]).exists())

    def test_product_creation_can_win_and_later_category_deactivation_hides_it(self):
        ready = Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                product = make_product(self.manager, self.category)

                def deactivate(actor):
                    return set_category_active(actor=actor, category_id=self.category.pk, is_active=False)

                future = pool.submit(self._on_connection, deactivate, ready.put)
                self._wait_for_lock(ready.get(timeout=5))
            future.result(timeout=10)
        self.assertTrue(Product.objects.filter(pk=product.pk, is_active=True, is_available=True).exists())
        self.assertFalse(available_products().exists())

    def _race(self, *operations):
        barrier = Barrier(2)
        pids = Queue()

        def ready(pid):
            pids.put(pid)
            barrier.wait(timeout=5)

        def attempt(operation):
            try:
                self._on_connection(operation, ready)
            except ValidationError as exc:
                return exc.message_dict
            return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt, operation) for operation in operations]
            results = [future.result(timeout=15) for future in futures]
        self.assertNotEqual(pids.get_nowait(), pids.get_nowait())
        return results

    def test_duplicate_category_and_sku_races_return_controlled_conflicts(self):
        names = self._race(
            lambda actor: create_category(actor=actor, name="Postres", display_order=3),
            lambda actor: create_category(actor=actor, name="POSTRES", display_order=3),
        )
        self.assertCountEqual(names, [None, {"name": ["Ya existe una categoría con ese nombre."]}])
        another = Category.objects.get(name__iexact="postres")
        skus = self._race(
            lambda actor: make_product(actor, self.category, sku="bx-1"),
            lambda actor: make_product(actor, another, sku=" BX-1 "),
        )
        self.assertCountEqual(skus, [None, {"sku": ["Ya existe un producto con ese SKU."]}])
        self.assertEqual(Product.objects.filter(sku="BX-1").count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="product_created").count(), 1)

    def test_concurrent_identical_availability_change_records_one_event(self):
        product = make_product(self.manager, self.category)

        def mark_unavailable(actor):
            return set_product_availability(actor=actor, product_id=product.pk, is_available=False)

        self.assertEqual(self._race(mark_unavailable, mark_unavailable), [None, None])
        product.refresh_from_db()
        self.assertFalse(product.is_available)
        timestamp = product.updated_at
        mark_unavailable(self.manager)
        product.refresh_from_db()
        self.assertEqual(product.updated_at, timestamp)
        event = AuditEvent.objects.get(action="product_availability_changed")
        self.assertEqual((event.previous_state, event.new_state), ("available", "unavailable"))
        self.assertEqual(event.occurred_at, timestamp)


class MenuWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.admin = make_operator(User.Role.ADMIN)
        cls.manager = make_operator(User.Role.MANAGER)
        cls.waiter = make_operator(User.Role.WAITER)
        cls.category = create_category(actor=cls.manager, name="Entradas", display_order=0)
        cls.product = make_product(cls.manager, cls.category)
        cls.hidden = make_product(cls.manager, cls.category, name="Producto oculto", sku="OC-1")
        set_product_active(actor=cls.manager, product_id=cls.hidden.pk, is_active=False)

    def test_waiter_sees_only_eligible_products_and_cannot_mutate_with_residual_permissions(self):
        self.waiter.user_permissions.add(
            *Permission.objects.filter(content_type__app_label="menu", codename__in=["manage_menu", "toggle_availability"]),
        )
        self.client.force_login(self.waiter)
        dashboard = self.client.get(reverse("accounts:dashboard"), follow=True)
        self.assertNotContains(dashboard, reverse("menu:list"))
        self.assertNotContains(dashboard, "Administrar menú")
        listing = self.client.get(reverse("menu:list"))
        self.assertContains(listing, "Ensalada")
        self.assertNotContains(listing, "Producto oculto")
        self.assertEqual(self.client.get(reverse("menu:product_edit", args=[self.hidden.pk])).status_code, 403)
        for action, args in (
            ("category_create", []), ("category_edit", [self.category.pk]),
            ("category_deactivate", [self.category.pk]), ("category_reactivate", [self.category.pk]),
            ("product_create", []), ("product_edit", [self.product.pk]),
            ("product_deactivate", [self.product.pk]), ("product_reactivate", [self.product.pk]),
            ("product_availability", [self.product.pk]),
        ):
            with self.subTest(action=action):
                self.assertEqual(
                    self.client.post(reverse(f"menu:{action}", args=args), {"is_available": "false"}).status_code,
                    403,
                )
        self.assertFalse(AuditEvent.objects.filter(action="product_availability_changed").exists())

    def test_htmx_and_html_availability_enforce_csrf_and_validate_intent(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        manage = reverse("menu:manage")
        url = reverse("menu:product_availability", args=[self.product.pk])
        page = client.get(manage)
        self.assertContains(page, f'hx-post="{url}"')
        cookie = client.cookies[settings.CSRF_COOKIE_NAME].value
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url, {"is_available": "false"}, HTTP_HX_REQUEST="true").status_code, 403)
        self.assertEqual(client.post(url, {"is_available": "false"}, HTTP_X_CSRFTOKEN="inválido").status_code, 403)
        for data in ({}, {"is_available": "unknown"}):
            self.assertEqual(client.post(url, data, HTTP_X_CSRFTOKEN=cookie).status_code, 400)
        self.assertFalse(AuditEvent.objects.filter(action="product_availability_changed").exists())

        for _ in range(2):
            fragment = client.post(url, {"is_available": "false"}, HTTP_X_CSRFTOKEN=cookie, HTTP_HX_REQUEST="true")
            self.assertContains(fragment, f'id="product-availability-{self.product.pk}"')
            self.assertContains(fragment, "Marcar disponible")
            self.assertNotContains(fragment, "<html")
        self.assertEqual(AuditEvent.objects.filter(action="product_availability_changed").count(), 1)
        self.assertNotContains(client.get(reverse("menu:list")), "Ensalada")
        fallback = client.post(url, {"is_available": "true", "csrfmiddlewaretoken": cookie}, follow=True)
        self.assertRedirects(fallback, manage)
        self.assertContains(fallback, "Disponibilidad guardada.")
        self.assertContains(client.get(reverse("menu:list")), "Ensalada")

    def test_html_management_lifecycle_and_stale_product_form(self):
        self.client.force_login(self.manager)
        manage = reverse("menu:manage")
        self.assertRedirects(self.client.post(
            reverse("menu:category_create"), {"name": " Bebidas ", "display_order": 1},
        ), manage)
        category = Category.objects.get(name="Bebidas")
        self.assertRedirects(self.client.post(reverse("menu:category_edit", args=[category.pk]), {
            "name": "Bebidas frías", "display_order": 2, "expected_updated_at": category.updated_at.isoformat(),
        }), manage)
        category.refresh_from_db()
        event = AuditEvent.objects.get(action="category_updated")
        self.assertEqual(category.updated_at, event.occurred_at)
        self.assertEqual(event.metadata, {"name": "Bebidas frías"})

        data = {"name": "Limonada", "category": category.pk, "sku": " LIM ", "price": "19.90"}
        self.assertRedirects(self.client.post(reverse("menu:product_create"), data), manage)
        product = Product.objects.get(sku="LIM")
        edit = reverse("menu:product_edit", args=[product.pk])
        data["expected_updated_at"] = self.client.get(edit).context["form"]["expected_updated_at"].value()
        self.assertRedirects(self.client.post(edit, data | {"price": "21.10"}), manage)
        stale = self.client.post(edit, data | {"price": "22.10"})
        self.assertContains(stale, "Otra operación modificó este registro", status_code=409)
        product.refresh_from_db()
        self.assertEqual(product.price, Decimal("21.10"))

        for action, pk in (("product_deactivate", product.pk), ("category_deactivate", category.pk)):
            self.assertRedirects(self.client.post(reverse(f"menu:{action}", args=[pk])), manage)
        blocked = self.client.post(reverse("menu:product_reactivate", args=[product.pk]), follow=True)
        self.assertContains(blocked, "Selecciona una categoría activa.")
        self.assertNotContains(self.client.get(reverse("menu:list")), "Limonada")
        for action, pk in (("category_reactivate", category.pk), ("product_reactivate", product.pk)):
            self.assertRedirects(self.client.post(reverse(f"menu:{action}", args=[pk])), manage)
        self.assertContains(self.client.get(reverse("menu:list")), "Limonada")

    def test_both_admin_models_are_read_only(self):
        self.client.force_login(self.admin)
        for model, pk in (("category", self.category.pk), ("product", self.product.pk)):
            with self.subTest(model=model):
                listing = reverse(f"admin:menu_{model}_changelist")
                detail = reverse(f"admin:menu_{model}_change", args=[pk])
                delete = reverse(f"admin:menu_{model}_delete", args=[pk])
                add = reverse(f"admin:menu_{model}_add")
                self.assertEqual(self.client.get(listing).status_code, 200)
                self.assertEqual(self.client.get(detail).status_code, 200)
                for url in (add, delete):
                    self.assertEqual(self.client.get(url).status_code, 403)
                for url in (add, delete, detail):
                    self.assertEqual(self.client.post(url, {}).status_code, 403)
                self.client.post(listing, {"action": "delete_selected", "_selected_action": pk})
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())
