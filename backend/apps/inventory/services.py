from decimal import Decimal
from hashlib import sha256
from json import dumps
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import User
from apps.accounts.security import verify_operator_pin
from apps.audit.contracts import INVENTORY_WASTE_REASONS
from apps.audit.services import record_audit_event

from .models import (
    MAX_COST,
    MAX_STOCK,
    InventoryBalance,
    InventoryItem,
    InventoryMovement,
    ItemType,
    MeasurementUnit,
    MovementType,
    Supplier,
)
from .selectors import lock_menu_products

CATALOG = {
    Supplier: ("supplier", "name", "inventory_supplier_unique_name"),
    InventoryItem: ("inventory_item", "code", "inventory_item_unique_code"),
}
STOCK_ACTIONS = {
    MovementType.ENTRY: "inventory_entry_recorded",
    MovementType.WASTE: "inventory_waste_recorded",
    MovementType.ADJUSTMENT: "inventory_adjustment_recorded",
}


def can_access(actor, permission):
    return (
        actor.is_authenticated and actor.is_active and actor.role in {User.Role.ADMIN, User.Role.MANAGER}
        and actor.has_perm(f"inventory.{permission}")
    )


def require_access(actor, permission):
    if not can_access(actor, permission):
        raise PermissionDenied("No tienes permiso para realizar esta operación de inventario.")


def _version(instance, expected):
    if instance.updated_at != expected:
        raise ValidationError("El registro cambió. Recarga los datos antes de continuar.", code="conflict")


def _audit_catalog(actor, instance, action, previous=None, *, extra_metadata=None):
    entity, _, _ = CATALOG[type(instance)]
    metadata = {"name": instance.name} if isinstance(instance, Supplier) else {
        "code": instance.code, "item_type": instance.item_type, "unit": instance.unit,
    }
    record_audit_event(
        actor_id=actor.pk, action=f"{entity}_{action}", entity_type=entity, entity_id=instance.pk,
        occurred_at=instance.updated_at, previous_state=previous,
        new_state="active" if instance.is_active else "inactive", metadata=metadata | (extra_metadata or {}),
    )


def _persist_catalog(instance, actor, *, changed_fields):
    _, identifier, constraint = CATALOG[type(instance)]
    creating = instance.pk is None
    state = "active" if instance.is_active else "inactive"
    instant = timezone.now()
    instance.updated_at = instant
    if creating:
        instance.created_at = instant
    instance.clean_fields()
    try:
        with transaction.atomic():
            if creating:
                instance.save(force_insert=True)
            else:
                instance.save(update_fields=[*changed_fields, "updated_at"])
    except IntegrityError as exc:
        if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != constraint:
            raise
        raise ValidationError({identifier: "Ya existe un registro con este identificador."}) from exc
    except DatabaseError as exc:
        if getattr(exc.__cause__, "sqlstate", None) != "PI004":
            raise
        raise ValidationError("El artículo tiene historial. Su tipo y unidad deben conservarse.", code="conflict") from exc
    _audit_catalog(actor, instance, "created" if creating else "updated", None if creating else state)
    return instance


@transaction.atomic
def save_supplier(*, actor, name, contact_info="", supplier_id=None, expected_updated_at=None):
    require_access(actor, "manage_inventory")
    values = {"name": name.strip(), "contact_info": contact_info.strip()}
    return _save_catalog(Supplier, actor, supplier_id, expected_updated_at, values)


@transaction.atomic
def save_item(
    *, actor, code, name, item_type, unit, unit_cost, min_stock_threshold, supplier_id=None, item_id=None,
    expected_updated_at=None,
):
    require_access(actor, "manage_inventory")
    cost = _decimal(unit_cost, MAX_COST, 2, "unit_cost")
    threshold = _decimal(min_stock_threshold, MAX_STOCK, 3, "min_stock_threshold")
    item = _catalog_instance(InventoryItem, item_id, expected_updated_at)
    if supplier_id and supplier_id != item.supplier_id:
        if not Supplier.objects.select_for_update(no_key=True).filter(pk=supplier_id, is_active=True).exists():
            raise ValidationError({"supplier": "Selecciona un proveedor activo."})
    if item.menu_product_id is not None and (item_type != ItemType.COUNTABLE or unit != MeasurementUnit.PIECE):
        raise ValidationError("Quita el vínculo con el menú antes de cambiar el tipo o la unidad.", code="conflict")
    if unit == "piece" and threshold != threshold.to_integral_value():
        raise ValidationError({"min_stock_threshold": "Las piezas requieren un umbral entero."})
    values = {
        "code": code.strip(), "name": name.strip(), "item_type": item_type, "unit": unit,
        "unit_cost": cost, "min_stock_threshold": threshold, "supplier_id": supplier_id,
    }
    return _apply_catalog_values(item, actor, values)


@transaction.atomic
def set_menu_product_link(*, actor, item_id, menu_product_id, expected_updated_at):
    require_access(actor, "manage_inventory")
    observed = InventoryItem.objects.only("menu_product_id").get(pk=item_id).menu_product_id
    products, categories = lock_menu_products({pk for pk in (observed, menu_product_id) if pk is not None})
    item = _catalog_instance(InventoryItem, item_id, expected_updated_at)
    previous_id = item.menu_product_id
    if previous_id == menu_product_id:
        return item
    if previous_id != observed:
        raise ValidationError("El vínculo cambió. Recarga el artículo antes de editarlo.", code="conflict")
    if menu_product_id is not None:
        product = products.get(menu_product_id)
        if item.item_type != ItemType.COUNTABLE or item.unit != MeasurementUnit.PIECE:
            raise ValidationError({"menu_product": "El artículo debe ser contable y medirse en piezas."})
        if product is None or not product.is_active or not categories[product.category_id]:
            raise ValidationError({"menu_product": "Selecciona un producto de una categoría activa."})
        if InventoryItem.objects.filter(menu_product_id=menu_product_id).exists():
            raise ValidationError("El producto ya está vinculado a otro artículo.", code="conflict")
    item.menu_product_id = menu_product_id
    item.updated_at = timezone.now()
    try:
        with transaction.atomic():
            item.save(update_fields=["menu_product", "updated_at"])
    except DatabaseError as exc:
        if getattr(exc.__cause__, "sqlstate", None) != "PI001":
            raise
        raise ValidationError("El vínculo tiene ventas históricas y se debe conservar.", code="conflict") from exc
    state = "active" if item.is_active else "inactive"
    metadata = {key: pk for key, pk in (
        ("previous_menu_product_id", previous_id), ("new_menu_product_id", menu_product_id),
    ) if pk is not None}
    _audit_catalog(actor, item, "updated", state, extra_metadata=metadata)
    return item


def _catalog_instance(model, pk, expected):
    if pk is None:
        return model()
    instance = model.objects.select_for_update(no_key=True).get(pk=pk)
    _version(instance, expected)
    return instance


def _save_catalog(model, actor, pk, expected, values):
    return _apply_catalog_values(_catalog_instance(model, pk, expected), actor, values)


def _apply_catalog_values(instance, actor, values):
    changes = {field: value for field, value in values.items() if getattr(instance, field) != value}
    if instance.pk is not None and not changes:
        return instance
    for field, value in values.items():
        setattr(instance, field, value)
    return _persist_catalog(instance, actor, changed_fields=changes)


@transaction.atomic
def set_catalog_active(*, actor, model, pk, is_active, expected_updated_at):
    require_access(actor, "manage_inventory")
    if model not in CATALOG or type(is_active) is not bool:
        raise ValidationError("La transición de catálogo no es válida.")
    instance = _catalog_instance(model, pk, expected_updated_at)
    if instance.is_active == is_active:
        return instance
    instance.is_active = is_active
    instance.updated_at = timezone.now()
    instance.save(update_fields=["is_active", "updated_at"])
    _audit_catalog(actor, instance, "reactivated" if is_active else "deactivated", "inactive" if is_active else "active")
    return instance


def _decimal(value, maximum, scale, field):
    if (
        not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value <= maximum
        or value.as_tuple().exponent < -scale
    ):
        raise ValidationError({field: f"Introduce un valor entre 0 y {maximum} con hasta {scale} decimales."})
    return value.copy_abs() if value.is_zero() else value


@sensitive_variables()
def record_movement(
    *, actor, item_id, kind, quantity, idempotency_key, reason_code="", notes="", unit_cost=None,
    expected_revision=None, raw_pin=None,
):
    if kind not in STOCK_ACTIONS or not isinstance(idempotency_key, UUID):
        raise ValidationError("El movimiento no es válido.")
    require_access(actor, "manage_inventory" if kind == MovementType.ENTRY else "record_waste")
    quantity = _decimal(quantity, MAX_STOCK, 3, "quantity")
    if unit_cost is not None:
        if kind != MovementType.ENTRY:
            raise ValidationError({"unit_cost": "El costo se puede actualizar al registrar una entrada."})
        unit_cost = _decimal(unit_cost, MAX_COST, 2, "unit_cost")
    if (kind == MovementType.ENTRY and reason_code != "") or (
        kind != MovementType.ENTRY and reason_code not in INVENTORY_WASTE_REASONS
    ):
        raise ValidationError({"reason_code": "Selecciona un motivo válido."})
    if not isinstance(notes, str) or len(notes.strip()) > 255:
        raise ValidationError({"notes": "La nota debe contener como máximo 255 caracteres."})
    if kind == MovementType.ADJUSTMENT and (
        type(expected_revision) is not int or not 0 <= expected_revision <= (1 << 63) - 1
    ):
        raise ValidationError("La revisión del saldo no es válida.", code="conflict")
    notes = notes.strip()
    intent = sha256(dumps([
        1, actor.pk, kind, f"{quantity:.3f}", reason_code, notes,
        None if unit_cost is None else f"{unit_cost:.2f}", expected_revision,
    ], ensure_ascii=False).encode()).hexdigest()
    needs_pin = kind == MovementType.WASTE
    if kind == MovementType.ADJUSTMENT:
        prior_delta = InventoryMovement.objects.filter(item_id=item_id, idempotency_key=idempotency_key).values_list(
            "quantity_delta", flat=True,
        ).first()
        if prior_delta is not None:
            needs_pin = prior_delta < 0
        else:
            balance = InventoryBalance.objects.get(pk=item_id)
            if balance.revision != expected_revision:
                raise ValidationError("La existencia cambió. Revisa el saldo antes de ajustar.", code="conflict")
            needs_pin = quantity < balance.stock_quantity
    if needs_pin:
        verify_operator_pin(actor, raw_pin)
    return _post_movement(
        actor=actor, item_id=item_id, kind=kind, quantity=quantity, key=idempotency_key, intent=intent,
        revision=expected_revision, pin_verified=needs_pin, reason=reason_code, notes=notes, cost=unit_cost,
    )


@transaction.atomic
def _post_movement(*, actor, item_id, kind, quantity, key, intent, revision, pin_verified, reason, notes, cost):
    InventoryItem.objects.select_for_update(no_key=True).get(pk=item_id)
    instant = timezone.now()
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM public.inventory_post_movement(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [item_id, actor.pk, kind, quantity, key, intent, revision, pin_verified, reason, notes, cost, instant],
            )
            movement_id, created = cursor.fetchone()
    except DatabaseError as exc:
        state = getattr(exc.__cause__, "sqlstate", None)
        if state not in {"PI001", "PI002"}:
            raise
        raise ValidationError(exc.__cause__.diag.message_primary, code="conflict" if state == "PI001" else "invalid") from exc
    movement = InventoryMovement.objects.get(pk=movement_id)
    if created:
        record_audit_event(
            actor_id=actor.pk, action=STOCK_ACTIONS[kind], entity_type="inventory_movement", entity_id=movement.pk,
            occurred_at=instant, reason_code=reason or None, metadata={
                "item_id": item_id, "quantity_delta": f"{movement.quantity_delta:.3f}",
                "stock_after": f"{movement.stock_after:.3f}", "unit_cost": f"{movement.unit_cost_snapshot:.2f}",
            },
        )
    return movement
