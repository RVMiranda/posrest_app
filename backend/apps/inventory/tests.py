from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import OperatorPinAttempt, User
from apps.accounts.services import ROLE_GROUP_NAMES, sync_role_groups_and_permissions
from apps.audit.models import AuditEvent
from apps.audit.services import record_audit_event

from . import services
from .models import InventoryBalance, InventoryItem, InventoryMovement, MovementType
from .services import record_movement, save_item, save_supplier, set_catalog_active

PIN = "4715"
HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


def make_actor(username, role=User.Role.MANAGER):
    actor = User.objects.create_user(username, role=role)
    actor.set_pin(PIN)
    actor.save(update_fields=["pin_hash"])
    actor.groups.add(Group.objects.get(name=ROLE_GROUP_NAMES[role]))
    return actor


def make_item(actor, code="CAF-01", **fields):
    return save_item(actor=actor, **({
        "code": code, "name": "Café molido", "item_type": "ingredient", "unit": "kg",
        "unit_cost": Decimal("100.00"), "min_stock_threshold": Decimal("1.000"),
    } | fields))


def post(actor, item, kind=MovementType.ENTRY, quantity="1.000", **fields):
    return record_movement(actor=actor, item_id=item.pk, kind=kind, quantity=Decimal(quantity),
                           **({"idempotency_key": uuid4()} | fields))


@override_settings(PASSWORD_HASHERS=HASHERS)
class InventoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.manager = make_actor("gerente_inventario")
        cls.waiter = make_actor("mesero_inventario", User.Role.WAITER)
        cls.item = make_item(cls.manager)

    def test_catalog_normalizes_and_rejects_duplicate_identities(self):
        supplier = save_supplier(actor=self.manager, name="  Proveedor  ", contact_info=" contacto de prueba ")
        self.assertEqual(supplier.name, "Proveedor")
        with self.assertRaises(ValidationError):
            save_supplier(actor=self.manager, name="proveedor")
        with self.assertRaises(ValidationError):
            make_item(self.manager, "  caf-01  ")
        event = AuditEvent.objects.get(action="supplier_created", entity_id=supplier.pk)
        self.assertEqual(event.metadata, {"name": "Proveedor"})
        self.assertEqual(event.occurred_at, supplier.created_at)
        self.assertEqual(InventoryBalance.objects.get(pk=self.item.pk).revision, 0)

    def test_entry_and_replay_keep_a_single_movement_and_audit_event(self):
        key = uuid4()
        movement = post(self.manager, self.item, idempotency_key=key, unit_cost=Decimal("110"))
        replay = post(self.manager, self.item, quantity="1", idempotency_key=key, unit_cost=Decimal("110.00"))
        self.assertEqual(movement.pk, replay.pk)
        with self.assertRaisesMessage(ValidationError, "La clave corresponde a otra operación"):
            post(self.manager, self.item, quantity="2", idempotency_key=key, unit_cost=Decimal("110"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.unit_cost, Decimal("110.00"))
        self.assertEqual(self.item.balance.stock_quantity, Decimal("1.000"))
        event = AuditEvent.objects.get(action="inventory_entry_recorded", entity_id=movement.pk)
        self.assertEqual(event.occurred_at, movement.occurred_at)
        self.assertEqual(event.metadata["unit_cost"], "110.00")
        self.assertIsNone(event.order_id)

    def test_negative_adjustment_requires_pin_even_on_zero_delta_replay(self):
        post(self.manager, self.item, quantity="3")
        fields = {"idempotency_key": uuid4(), "expected_revision": 1, "reason_code": "physical_count"}
        movement = post(self.manager, self.item, MovementType.ADJUSTMENT, "2", raw_pin=PIN, **fields)
        with self.assertRaises(ValidationError), self.assertLogs("posrest.audit", "WARNING"):
            post(self.manager, self.item, MovementType.ADJUSTMENT, "2", raw_pin="1111", **fields)
        self.assertEqual(OperatorPinAttempt.objects.get(actor=self.manager).failures, 1)
        self.assertEqual(post(self.manager, self.item, MovementType.ADJUSTMENT, "2", raw_pin=PIN, **fields), movement)
        with self.assertRaisesMessage(ValidationError, "debe cambiar la existencia"):
            post(self.manager, self.item, MovementType.ADJUSTMENT, "2", expected_revision=2, reason_code="physical_count")
        self.assertEqual(InventoryBalance.objects.get(pk=self.item.pk).revision, 2)

    def test_stale_adjustment_and_catalog_version_are_conflicts(self):
        post(self.manager, self.item)
        with self.assertRaises(ValidationError) as conflict:
            post(self.manager, self.item, MovementType.ADJUSTMENT, "0", expected_revision=0, reason_code="physical_count")
        self.assertEqual(conflict.exception.code, "conflict")
        set_catalog_active(actor=self.manager, model=InventoryItem, pk=self.item.pk,
                           is_active=False, expected_updated_at=self.item.updated_at)
        with self.assertRaises(ValidationError) as conflict:
            set_catalog_active(actor=self.manager, model=InventoryItem, pk=self.item.pk,
                               is_active=True, expected_updated_at=self.item.updated_at)
        self.assertEqual(conflict.exception.code, "conflict")
        with self.assertRaisesMessage(ValidationError, "El artículo está inactivo"):
            post(self.manager, self.item)

    def test_precision_limits_and_append_only_protection(self):
        piece = make_item(self.manager, "P-1", item_type="countable", unit="piece")
        for quantity in ("NaN", "Infinity", "0.0001", "1000000000", "1.5", "0"):
            with self.subTest(quantity=quantity), self.assertRaises(ValidationError):
                post(self.manager, piece, quantity=quantity)
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE inventory_inventoryitem SET min_stock_threshold = 'NaN' WHERE id = %s", [self.item.pk])
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE inventory_inventorybalance SET stock_quantity = 'NaN' WHERE item_id = %s", [self.item.pk])
        movement = post(self.manager, self.item)
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO inventory_inventorymovement (item_id, movement_type, quantity_delta, stock_before,
                    stock_after, unit, unit_cost_snapshot, actor_id, occurred_at, reason_code, notes, idempotency_key,
                    intent_fingerprint, reference_order_id, reference_order_item_id)
                SELECT item_id, %s, 1, 1, 2, unit, unit_cost_snapshot, actor_id, occurred_at, '', '', %s,
                    intent_fingerprint, NULL, 1 FROM inventory_inventorymovement WHERE id = %s""",
                ["sale", uuid4(), movement.pk],
            )
        for query in ("UPDATE public.inventory_inventorymovement SET notes = 'edit'", "DELETE FROM public.inventory_inventorymovement"):
            with self.assertRaises(DatabaseError) as error, transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(query)
            self.assertEqual(error.exception.__cause__.sqlstate, "55000")
        self.assertTrue(InventoryMovement.objects.filter(pk=movement.pk).exists())
        with self.assertRaises(ValidationError):
            make_item(self.manager, item_id=self.item.pk, unit="l", expected_updated_at=self.item.updated_at)

    def test_audit_failure_rolls_back_movement_balance_and_cost(self):
        with patch("apps.inventory.services.record_audit_event", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            post(self.manager, self.item, unit_cost=Decimal("110.00"))
        self.assertFalse(InventoryMovement.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.balance.stock_quantity, 0)
        self.assertEqual(self.item.balance.revision, 0)
        self.assertEqual(self.item.unit_cost, Decimal("100.00"))

    def test_inventory_audit_contract_rejects_forbidden_details(self):
        movement = post(self.manager, self.item)
        args = {
            "actor_id": self.manager.pk, "action": "inventory_waste_recorded", "entity_type": "inventory_movement",
            "entity_id": movement.pk, "occurred_at": movement.occurred_at, "reason_code": "spill",
            "metadata": {"item_id": self.item.pk, "quantity_delta": "-1.000", "stock_after": "0.000", "unit_cost": "100.00"},
        }
        for invalid in ({"reason_code": "wrong_order"}, {"order_id": 1}, {"metadata": {"raw_pin": PIN}},
                        {"metadata": args["metadata"] | {"quantity_delta": 1}}, {"metadata": {}}):
            with self.subTest(field=next(iter(invalid))), self.assertRaises(ValidationError), transaction.atomic():
                record_audit_event(**(args | invalid))

    def test_invalid_pin_stays_out_of_html_audit_and_logs(self):
        post(self.manager, self.item)
        self.client.force_login(self.manager)
        invalid_pin = "982136"
        with self.assertLogs("posrest.audit", "WARNING") as logs:
            response = self.client.post(reverse("inventory:movement", args=[self.item.pk, "waste"]), {
                "quantity": "1", "reason_code": "spill", "raw_pin": invalid_pin, "idempotency_key": uuid4(),
            })
        self.assertContains(response, "No se pudo validar el PIN")
        self.assertNotContains(response, invalid_pin)
        self.assertNotIn(invalid_pin, " ".join(logs.output))
        self.assertEqual(OperatorPinAttempt.objects.get(actor=self.manager).failures, 1)
        self.assertFalse(AuditEvent.objects.filter(action="inventory_waste_recorded").exists())

    def test_residual_permissions_do_not_expose_inventory_to_waiter(self):
        self.waiter.user_permissions.set(Permission.objects.filter(content_type__app_label="inventory"))
        self.client.force_login(self.waiter)
        for name, args in (("index", ()), ("suppliers", ()), ("kardex", (self.item.pk,)),
                           ("movement", (self.item.pk, "entry")), ("item_edit", (self.item.pk,))):
            with self.subTest(route=name):
                self.assertEqual(self.client.get(reverse(f"inventory:{name}", args=args)).status_code, 403)

    def test_inventory_and_kardex_query_counts_are_constant(self):
        self.client.force_login(self.manager)
        listing = reverse("inventory:index")
        kardex = reverse("inventory:kardex", args=[self.item.pk])
        post(self.manager, self.item)
        with CaptureQueriesContext(connection) as before:
            self.assertContains(self.client.get(listing), "Stock bajo")
            self.assertContains(self.client.get(kardex), "Entrada")
        for index in range(27):
            make_item(self.manager, f"extra-{index:02}")
            post(self.manager, self.item)
        with CaptureQueriesContext(connection) as after:
            self.assertContains(self.client.get(listing, {"stock": "", "page": 2}), "Página 2")
            self.assertContains(self.client.get(kardex, {"page": 2}), "Página 2")
        self.assertEqual(len(before), len(after))


@override_settings(PASSWORD_HASHERS=HASHERS)
class InventoryConcurrencyTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.first = make_actor("gerente_primero")
        self.second = make_actor("gerente_segundo")
        self.item = make_item(self.first)

    def race(self, operation):
        barrier = Barrier(2)

        def worker(actor_pk, argument):
            try:
                actor = User.objects.get(pk=actor_pk)
                barrier.wait(timeout=10)
                operation(actor, argument)
                return "saved"
            except ValidationError:
                return "rejected"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(worker, self.first.pk, "STOCK-01")
            second = pool.submit(worker, self.second.pk, "stock-01")
            self.assertCountEqual([first.result(timeout=20), second.result(timeout=20)], ["saved", "rejected"])

    def test_concurrent_duplicate_code(self):
        self.race(make_item)
        self.assertEqual(InventoryItem.objects.filter(code__iexact="stock-01").count(), 1)

    def test_concurrent_waste_cannot_overdraw_balance(self):
        post(self.first, self.item)
        self.race(lambda actor, _: post(actor, self.item, MovementType.WASTE, reason_code="spill", raw_pin=PIN))
        balance = InventoryBalance.objects.get(pk=self.item.pk)
        self.assertEqual((balance.stock_quantity, balance.revision), (Decimal("0.000"), 2))
        self.assertEqual(InventoryMovement.objects.filter(movement_type=MovementType.WASTE).count(), 1)

    def test_adjustment_checks_revision_again_after_another_connection_posts_entry(self):
        def add_stock():
            try:
                post(User.objects.get(pk=self.second.pk), self.item)
            finally:
                connections.close_all()

        original = services._post_movement

        def after_precheck(**fields):
            if fields["kind"] == MovementType.ADJUSTMENT:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(add_stock).result(timeout=10)
            return original(**fields)

        with patch("apps.inventory.services._post_movement", side_effect=after_precheck), self.assertRaises(ValidationError) as error:
            post(self.first, self.item, MovementType.ADJUSTMENT, "2", expected_revision=0, reason_code="physical_count")
        self.assertEqual(error.exception.code, "conflict")
        balance = InventoryBalance.objects.get(pk=self.item.pk)
        self.assertEqual((balance.stock_quantity, balance.revision), (Decimal("1.000"), 1))
