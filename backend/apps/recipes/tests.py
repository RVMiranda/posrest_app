from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from queue import Queue
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, connections, transaction
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.services import ROLE_GROUP_NAMES, sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.menu.services import (
    create_category,
    create_product,
    set_category_active,
    set_product_active,
    set_product_availability,
)

from .models import Recipe, RecipeIngredient
from .selectors import recipe_detail, visible_recipes
from .services import create_recipe, set_recipe_active, update_recipe

INGREDIENTS = [
    {"name": "Tomate", "quantity_text": "200 g", "notes": "Picado"},
    {"name": "Sal", "quantity_text": "Al gusto"},
]
CONTENT = {
    "servings": Decimal("4.00"), "servings_unit": "porciones", "prep_time_minutes": 15,
    "preparation": "Mezclar.\nServir.", "ingredients": INGREDIENTS,
}


def operator(name, role):
    actor = User.objects.create_user(name, role=role, is_staff=role == User.Role.ADMIN)
    actor.groups.add(Group.objects.get(name=ROLE_GROUP_NAMES[role]))
    return actor


def product_for(manager, name, category=None):
    if category is None:
        category = create_category(actor=manager, name="Preparaciones", display_order=1)
    return create_product(actor=manager, category_id=category.pk, name=name, sku="", price=Decimal("20"))


def draft_data(**overrides):
    data = {
        "kind": "internal", "internal_title": "Salsa de la casa", "servings": "4",
        "servings_unit": "porciones", "prep_time_minutes": "15", "preparation": "Mezclar.", "intent": "save",
        "ingredients-TOTAL_FORMS": "2", "ingredients-INITIAL_FORMS": "0",
        "ingredients-0-name": "Tomate", "ingredients-0-quantity_text": "200 g", "ingredients-0-ORDER": "2",
        "ingredients-1-name": "Sal", "ingredients-1-quantity_text": "Al gusto", "ingredients-1-ORDER": "1",
    }
    return data | overrides


class RecipeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.manager = operator("gerente_recetas", User.Role.MANAGER)
        cls.admin = operator("admin_recetas", User.Role.ADMIN)
        cls.waiter = operator("mesero_recetas", User.Role.WAITER)
        cls.product = product_for(cls.manager, "Sopa en Menú")

    def internal(self, **changes):
        return create_recipe(actor=self.manager, **({"internal_title": "Base interna", **CONTENT} | changes))

    def linked(self):
        return create_recipe(actor=self.manager, menu_product_id=self.product.pk, **CONTENT)

    def test_database_identity_text_ranges_and_protected_product(self):
        first = self.internal()
        second = self.internal(internal_title="Otra ficha")
        linked = self.linked()
        self.assertNotEqual(first.pk, second.pk)
        with self.assertRaises(ProtectedError):
            self.product.delete()
        for change in ({"internal_title": "\t\n"}, {"preparation": " \t\n "}, {"servings_unit": " piezas"},
                       {"servings": 0}, {"prep_time_minutes": 10081}, {"menu_product_id": self.product.pk}):
            with self.subTest(change=change), self.assertRaises(IntegrityError), transaction.atomic():
                Recipe.objects.filter(pk=first.pk).update(**change)
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE recipes_recipe SET servings='NaN' WHERE id=%s", [first.pk])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Recipe.objects.filter(pk=linked.pk).update(internal_title="Registro duplicado")
        for change in ({"display_order": 1}, {"display_order": 101}, {"name": "harina\ntrigo"}, {"notes": " nota"}):
            with self.subTest(change=change), self.assertRaises(IntegrityError), transaction.atomic():
                RecipeIngredient.objects.filter(recipe=first, display_order=2).update(**change)

    def test_service_rejects_empty_ingredients_nulls_and_bad_scale(self):
        for change in ({"ingredients": []}, {"ingredients": INGREDIENTS * 51}, {"servings": Decimal("1.001")},
                       {"servings": Decimal("Infinity")}, {"comments": "a\x00b"}, {"preparation": " \t\n"},
                       {"ingredients": [{"name": "Harina", "quantity_text": "\t\n"}]}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.internal(**change)
        self.assertFalse(Recipe.objects.exists())

    def test_eligibility_uses_activity_not_sales_availability_and_archiving_reserves_link(self):
        set_product_availability(actor=self.manager, product_id=self.product.pk, is_available=False)
        recipe = self.linked()
        set_recipe_active(actor=self.manager, recipe_id=recipe.pk, is_active=False, expected_updated_at=recipe.updated_at)
        with self.assertRaisesMessage(ValidationError, "ya tiene una ficha"):
            self.linked()
        other = product_for(self.manager, "Otro", self.product.category)
        set_product_active(actor=self.manager, product_id=other.pk, is_active=False)
        with self.assertRaisesMessage(ValidationError, "están inactivos"):
            create_recipe(actor=self.manager, menu_product_id=other.pk, **CONTENT)

    def test_all_audit_actions_have_shared_time_and_closed_metadata(self):
        for recipe in (self.internal(), self.linked()):
            original = recipe.updated_at
            common = {"internal_title": recipe.internal_title, **CONTENT}
            self.assertEqual(update_recipe(actor=self.manager, recipe_id=recipe.pk, expected_updated_at=original,
                                           **common).updated_at, original)
            recipe = update_recipe(actor=self.manager, recipe_id=recipe.pk, expected_updated_at=original,
                                   **(common | {"comments": "Nota privada", "ingredients": INGREDIENTS[::-1]}))
            self.assertEqual(list(recipe.ingredients.values_list("name", flat=True)), ["Sal", "Tomate"])
            with self.assertRaisesMessage(ValidationError, "La ficha cambió"):
                update_recipe(actor=self.manager, recipe_id=recipe.pk, expected_updated_at=original, **common)
            recipe = set_recipe_active(actor=self.manager, recipe_id=recipe.pk, is_active=False, expected_updated_at=recipe.updated_at)
            set_recipe_active(actor=self.manager, recipe_id=recipe.pk, is_active=False, expected_updated_at=recipe.updated_at)
            recipe = set_recipe_active(actor=self.manager, recipe_id=recipe.pk, is_active=True, expected_updated_at=recipe.updated_at)
            events = list(AuditEvent.objects.filter(entity_type="recipe", entity_id=recipe.pk).order_by("id"))
            self.assertEqual([event.action for event in events], [
                "recipe_created", "recipe_updated", "recipe_deactivated", "recipe_reactivated",
            ])
            self.assertEqual(events[0].occurred_at, original)
            self.assertEqual(events[-1].occurred_at, recipe.updated_at)
            for position, event in enumerate(events):
                expected = {"recipe_type": "internal"}
                if recipe.menu_product_id:
                    expected = {"recipe_type": "menu", "product_id": recipe.menu_product_id}
                if position < 2:
                    expected["ingredient_count"] = 2
                self.assertEqual(event.metadata, expected)
                self.assertIsNone(event.order_id)

    def test_audit_failure_rolls_back_create_edit_and_state(self):
        recipe = self.internal()
        with patch("apps.recipes.services.record_audit_event", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.linked()
            with self.assertRaises(RuntimeError):
                update_recipe(actor=self.manager, recipe_id=recipe.pk, expected_updated_at=recipe.updated_at,
                              **(CONTENT | {"internal_title": "Cambio", "ingredients": INGREDIENTS[::-1]}))
            with self.assertRaises(RuntimeError):
                set_recipe_active(actor=self.manager, recipe_id=recipe.pk, is_active=False, expected_updated_at=recipe.updated_at)
        recipe.refresh_from_db()
        self.assertTrue(recipe.is_active)
        self.assertEqual(recipe.internal_title, "Base interna")
        self.assertEqual(list(recipe.ingredients.values_list("name", flat=True)), ["Tomate", "Sal"])
        self.assertEqual(Recipe.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(entity_type="recipe").count(), 1)

    def test_waiter_session_is_denied_before_and_after_role_sync(self):
        linked = self.linked()
        permissions = Permission.objects.filter(content_type__app_label="recipes")
        self.waiter.groups.get(name="Mesero").permissions.add(permissions.get(codename="view_recipe"))
        self.waiter.user_permissions.add(*permissions.filter(codename__in=["view_recipe", "manage_recipes"]))
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.waiter)
        for synced in (False, True):
            if synced:
                call_command("sync_roles")
            with self.subTest(synced=synced):
                board = client.get(reverse("orders:board"))
                self.assertNotContains(board, 'href="/recipes/"')
                self.assertNotContains(board, "Recetario")
                for name in ("index", "create", "detail", "edit", "print"):
                    args = [] if name in ("index", "create") else [linked.pk]
                    self.assertEqual(client.get(reverse(f"recipes:{name}", args=args)).status_code, 403)
                state = client.post(reverse("recipes:state", args=[linked.pk]), {
                    "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
                    "expected_updated_at": linked.updated_at.isoformat(), "is_active": "0",
                })
                self.assertEqual(state.status_code, 403)
                with self.assertRaises(PermissionDenied):
                    visible_recipes(self.waiter)
                with self.assertRaises(PermissionDenied):
                    recipe_detail(self.waiter, linked.pk)
                with self.assertRaises(PermissionDenied):
                    create_recipe(actor=self.waiter, internal_title="No permitido", **CONTENT)

    def test_authorized_roles_can_browse_and_print_both_recipe_types(self):
        recipes = (self.internal(), self.linked())
        for actor in (self.admin, self.manager):
            self.client.force_login(actor)
            self.assertContains(self.client.get(reverse("orders:board")), 'href="/recipes/"')
            for recipe in recipes:
                self.assertContains(self.client.get(reverse("recipes:index"), {"q": "tomate"}), recipe.title)
                self.assertContains(self.client.get(reverse("recipes:print", args=[recipe.pk])), recipe.title)
                self.assertEqual(self.client.get(reverse("recipes:edit", args=[recipe.pk])).status_code, 200)
                for active in (False, True):
                    response = self.client.post(reverse("recipes:state", args=[recipe.pk]), {
                        "expected_updated_at": recipe.updated_at.isoformat(), "is_active": str(int(active)),
                    })
                    self.assertRedirects(response, reverse("recipes:detail", args=[recipe.pk]))
                    recipe.refresh_from_db()
                    self.assertEqual(recipe.is_active, active)

    def test_admin_views_are_read_only_and_use_operational_role(self):
        recipe = self.linked()
        detail = reverse("admin:recipes_recipe_change", args=[recipe.pk])
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(detail).status_code, 302)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("admin:recipes_recipe_changelist")).status_code, 200)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.post(detail, {}).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:recipes_recipe_add")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:recipes_recipe_delete", args=[recipe.pk])).status_code, 403)

    def test_interface_intents_preserve_bound_data_and_use_csrf(self):
        url = reverse("recipes:create")
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.manager)
        self.assertEqual(secure.post(url, draft_data()).status_code, 403)
        self.client.force_login(self.manager)
        draft = draft_data(kind="menu", menu_product_id=self.product.pk, product_query="Sopa",
                           **{"ingredients-0-DELETE": "on", "intent": "search_product"})
        searched = self.client.post(url, draft)
        self.assertEqual(searched.context["form"]["menu_product_id"].value(), str(self.product.pk))
        self.assertTrue(searched.context["formset"].forms[0]["DELETE"].value())
        added = self.client.post(url, draft | {"intent": "add_row"})
        self.assertEqual(added.context["formset"].total_form_count(), 3)
        self.assertEqual(added.context["formset"].forms[0]["name"].value(), "Tomate")
        self.assertFalse(Recipe.objects.exists())
        saved = self.client.post(url, draft_data())
        recipe = Recipe.objects.get()
        self.assertRedirects(saved, reverse("recipes:detail", args=[recipe.pk]))
        self.assertEqual(list(recipe.ingredients.values_list("name", flat=True)), ["Sal", "Tomate"])
        edit = reverse("recipes:edit", args=[recipe.pk])
        draft = draft_data(expected_updated_at=recipe.updated_at.isoformat(), intent="add_row",
                           **{"ingredients-INITIAL_FORMS": "2"})
        added = self.client.post(edit, draft)
        self.assertEqual(added.context["form"]["expected_updated_at"].value(), recipe.updated_at.isoformat())
        self.assertEqual(added.context["formset"].total_form_count(), 3)
        self.assertEqual(recipe.ingredients.count(), 2)

    def test_stale_selection_and_recipe_version_return_409_with_draft(self):
        self.client.force_login(self.manager)
        start = self.client.get(reverse("recipes:create"))
        self.assertContains(start, self.product.name)
        linked = self.linked()
        response = self.client.post(reverse("recipes:create"), draft_data(kind="menu", internal_title="", menu_product_id=self.product.pk))
        self.assertContains(response, "ya tiene una ficha", status_code=409)
        self.assertEqual(response.context["formset"].forms[0]["name"].value(), "Tomate")
        set_recipe_active(actor=self.manager, recipe_id=linked.pk, expected_updated_at=linked.updated_at, is_active=False)
        response = self.client.post(reverse("recipes:edit", args=[linked.pk]), draft_data(
            expected_updated_at=linked.updated_at.isoformat(), preparation="Preparación enviada",
        ))
        self.assertContains(response, "Preparación enviada", status_code=409)

    def test_formset_orders_valid_rows_and_bounds_submitted_count(self):
        self.client.force_login(self.manager)
        url = reverse("recipes:create")
        duplicate = self.client.post(url, draft_data(**{"ingredients-1-ORDER": "2"}))
        self.assertContains(duplicate, "Usa una posición distinta")
        both_invalid = self.client.post(url, draft_data(preparation="", **{"ingredients-1-ORDER": "2"}))
        self.assertIn("preparation", both_invalid.context["form"].errors)
        self.assertContains(both_invalid, "Usa una posición distinta")
        self.assertContains(self.client.post(url, draft_data(**{"ingredients-TOTAL_FORMS": "201"})), "100")
        self.assertFalse(Recipe.objects.exists())

    def test_cursor_search_and_query_count_do_not_grow_per_recipe_or_ingredient(self):
        self.client.force_login(self.manager)
        first = self.internal()
        index = reverse("recipes:index")
        detail = reverse("recipes:detail", args=[first.pk])
        with CaptureQueriesContext(connection) as list_one:
            self.assertContains(self.client.get(index, {"q": "tomate"}), "Base interna")
        with CaptureQueriesContext(connection) as detail_one:
            self.assertContains(self.client.get(detail), "Base interna")
        detail_query_count = len(detail_one)
        for number in range(29):
            self.internal(internal_title=f"Ficha {number}", ingredients=INGREDIENTS + [{"name": "Tomate extra", "quantity_text": "1"}])
        with CaptureQueriesContext(connection) as list_many:
            page = self.client.get(index, {"q": "tomate"})
        self.assertEqual(len(list_one), len(list_many))
        self.assertEqual(len(page.context["recipes"]), 25)
        original_ids = [recipe.pk for recipe in page.context["recipes"]]
        newest = self.internal(internal_title="Ficha nueva")
        second = self.client.get(index + "?" + page.context["next_query"])
        second_ids = [recipe.pk for recipe in second.context["recipes"]]
        self.assertEqual(len(second_ids), 5)
        self.assertFalse(set(original_ids) & set(second_ids))
        self.assertNotIn(newest.pk, second_ids)
        self.assertEqual(self.client.get(index + "?" + page.context["next_query"].replace("tomate", "sal")).status_code, 400)
        self.assertEqual(self.client.get(index, {"cursor": "inválido"}).status_code, 400)
        update_recipe(actor=self.manager, recipe_id=first.pk, expected_updated_at=first.updated_at,
                      **(CONTENT | {"internal_title": first.internal_title, "ingredients": INGREDIENTS * 20}))
        with CaptureQueriesContext(connection) as detail_many:
            self.assertContains(self.client.get(detail), "Base interna")
        self.assertEqual(detail_query_count, len(detail_many))
        self.client.force_login(self.admin)
        admin_page = self.client.get(index, {"q": "tomate"})
        admin_next = self.client.get(index + "?" + admin_page.context["next_query"])
        self.assertContains(admin_next, first.title)


class RecipeConcurrencyTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.manager = operator("gerente_concurrente", User.Role.MANAGER)
        self.other = operator("otro_gerente", User.Role.MANAGER)
        self.product = product_for(self.manager, "Sopa")

    def on_connection(self, work, ready=None):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '10s'")
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            if ready:
                ready(pid)
            return pid, work()
        finally:
            connections.close_all()

    def test_independent_connections_compete_for_same_product_through_http(self):
        clients = [Client(), Client()]
        for client, actor in zip(clients, (self.manager, self.other), strict=False):
            client.force_login(actor)
            self.assertContains(client.get(reverse("recipes:create")), self.product.name)
        url = reverse("recipes:create")
        barrier = Barrier(2)
        data = draft_data(kind="menu", internal_title="", menu_product_id=self.product.pk)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(self.on_connection, lambda client=client: client.post(url, data),
                                lambda _: barrier.wait(timeout=5)) for client in clients]
            (first_pid, first), (second_pid, second) = [job.result(timeout=15) for job in jobs]
        self.assertNotEqual(first_pid, second_pid)
        self.assertCountEqual([first.status_code, second.status_code], [302, 409])
        rejected = first if first.status_code == 409 else second
        self.assertContains(rejected, "Tomate", status_code=409)
        self.assertEqual(Recipe.objects.filter(menu_product=self.product).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="recipe_created").count(), 1)

    def test_category_deactivation_before_recipe_save_returns_conflict(self):
        def save():
            with self.assertRaises(ValidationError) as rejected:
                create_recipe(actor=self.other, menu_product_id=self.product.pk, **CONTENT)
            return rejected.exception.code

        ready = Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                set_category_active(actor=self.manager, category_id=self.product.category_id, is_active=False)
                job = pool.submit(self.on_connection, save, ready.put)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    self.assertNotEqual(cursor.fetchone()[0], ready.get(timeout=5))
            self.assertEqual(job.result(timeout=15)[1], "conflict")
        self.assertFalse(Recipe.objects.exists())

    def test_reader_reloads_if_writer_replaces_ingredients_between_reads(self):
        recipe = create_recipe(actor=self.manager, internal_title="Antes", **CONTENT)
        related = Recipe.ingredients.related_manager_cls
        original = related.all
        started = False

        def edit():
            return update_recipe(actor=self.other, recipe_id=recipe.pk, expected_updated_at=recipe.updated_at,
                                 **(CONTENT | {"internal_title": "Después", "ingredients": INGREDIENTS[::-1]}))

        def load_ingredients(manager):
            nonlocal started
            if not started:
                started = True
                with ThreadPoolExecutor(max_workers=1) as pool:
                    writer_pid, _ = pool.submit(self.on_connection, edit).result(timeout=12)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    self.assertNotEqual(cursor.fetchone()[0], writer_pid)
            return original(manager)

        with patch.object(related, "all", load_ingredients):
            coherent, ingredients = recipe_detail(self.manager, recipe.pk)
        self.assertEqual((coherent.title, [row.name for row in ingredients]), ("Después", ["Sal", "Tomate"]))
