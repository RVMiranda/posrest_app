from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import User
from apps.accounts.security import verify_operator_pin
from apps.audit.services import record_audit_event

from .models import InventoryMovement, InventoryWasteReview, MovementType, ReviewStatus

MOVEMENT_NAMESPACE = uuid5(NAMESPACE_URL, "posrest/inventory/order-movements/v1")
POST_SALE_SQL = "SELECT * FROM public.inventory_post_sale(%s,%s,%s,%s,%s,%s,%s,%s,%s)"
OPEN_REVIEW_SQL = "SELECT public.inventory_open_waste_review(%s,%s,%s,%s)"
RESOLVE_REVIEW_SQL = "SELECT * FROM public.inventory_resolve_waste_review(%s,%s,%s,%s,%s,%s,%s)"


def check_stock(product, quantity, stock):
    if stock is None:
        return
    if not stock.active:
        raise ValidationError(f"{product.name}: el artículo de almacén está inactivo.", code="conflict")
    if quantity > stock.quantity:
        raise ValidationError(
            f"{product.name}: quedan {stock.quantity:.0f} unidades en almacén. Revisa las cantidades.", code="conflict",
        )


def _stock_operation(sql, params):
    if not connection.in_atomic_block:
        raise transaction.TransactionManagementError("Los movimientos de Órdenes requieren una transacción activa.")
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchone()
    except DatabaseError as exc:
        state = getattr(exc.__cause__, "sqlstate", None)
        if state not in {"PI001", "PI002"}:
            raise
        raise ValidationError(exc.__cause__.diag.message_primary, code="conflict" if state == "PI001" else "invalid") from exc


def deduct_sales(*, actor, order_id, ticket_key, lines, stock, instant):
    # Both the article set and per-article total are stabilized by the caller before emitting.
    linked = sorted(
        (stock[product_id].item_id, line_id, product_id, quantity)
        for line_id, product_id, quantity in lines if product_id in stock
    )
    created_ids = []
    for item_id, line_id, product_id, quantity in linked:
        token = f"sale:{order_id}:{ticket_key}:{line_id}"
        key = uuid5(MOVEMENT_NAMESPACE, token)
        intent = sha256(f"{token}:{item_id}:{product_id}:{actor.pk}:{quantity}".encode()).hexdigest()
        movement_id, created = _stock_operation(
            POST_SALE_SQL, [item_id, product_id, order_id, line_id, actor.pk, quantity, key, intent, instant],
        )
        if created:
            created_ids.append(movement_id)
    movements = InventoryMovement.objects.in_bulk(created_ids)
    for movement_id in created_ids:
        movement = movements[movement_id]
        record_audit_event(
            actor_id=actor.pk, action="inventory_sale_deducted", entity_type="inventory_movement",
            entity_id=movement_id, order_id=order_id, occurred_at=instant,
            metadata={"item_id": movement.item_id, "order_item_id": movement.reference_order_item_id,
                      "quantity_delta": f"{movement.quantity_delta:.3f}", "stock_after": f"{movement.stock_after:.3f}"},
        )


def review_cancelled_sales(*, actor, order_id, line_ids, reason_code, instant):
    sales = InventoryMovement.objects.filter(
        movement_type=MovementType.SALE, reference_order_id=order_id, reference_order_item_id__in=line_ids,
    ).order_by("pk")
    for sale in sales:
        review_id, = _stock_operation(OPEN_REVIEW_SQL, [sale.pk, actor.pk, reason_code, instant])
        if review_id is not None:
            record_audit_event(
                actor_id=actor.pk, action="inventory_waste_review_created", entity_type="inventory_waste_review",
                entity_id=review_id, order_id=order_id, occurred_at=instant, reason_code=reason_code,
                new_state=ReviewStatus.PENDING, metadata={"source_sale_id": sale.pk, "quantity": f"{-sale.quantity_delta:.3f}"},
            )


def can_review_waste(actor):
    return (
        actor.is_authenticated and actor.is_active and actor.role in {User.Role.ADMIN, User.Role.MANAGER}
        and actor.has_perm("inventory.review_waste")
    )


def require_waste_reviewer(actor):
    if not can_review_waste(actor):
        raise PermissionDenied("Solo un administrador o gerente autorizado puede consultar o resolver mermas por cancelación.")


@sensitive_variables()
def resolve_waste_review(*, actor, review_id, status, notes, raw_pin):
    require_waste_reviewer(actor)
    if status not in {ReviewStatus.WASTE, ReviewStatus.RESTOCKED} or not isinstance(notes, str):
        raise ValidationError("Selecciona una resolución válida.")
    notes = notes.strip()
    if len(notes) > 255 or "\x00" in notes:
        raise ValidationError({"notes": "Introduce una nota válida de hasta 255 caracteres."})
    verify_operator_pin(actor, raw_pin)
    return _resolve_waste_review(actor, review_id, status, notes)


@transaction.atomic
def _resolve_waste_review(actor, review_id, status, notes):
    require_waste_reviewer(User.objects.get(pk=actor.pk))
    review = InventoryWasteReview.objects.select_related("source_sale").get(pk=review_id)
    sale = review.source_sale
    instant = timezone.now()
    token = f"sale_reversal:{sale.pk}"
    movement_id, changed = _stock_operation(RESOLVE_REVIEW_SQL, [
        review_id, actor.pk, status, notes, uuid5(MOVEMENT_NAMESPACE, token), sha256(token.encode()).hexdigest(), instant,
    ])
    if changed:
        if movement_id is None:
            action = "inventory_waste_confirmed"
            metadata = {"quantity": f"{-sale.quantity_delta:.3f}"}
        else:
            action = "inventory_sale_reversed"
            movement = InventoryMovement.objects.get(pk=movement_id)
            metadata = {"movement_id": movement_id, "quantity_delta": f"{movement.quantity_delta:.3f}",
                        "stock_after": f"{movement.stock_after:.3f}"}
        record_audit_event(
            actor_id=actor.pk, action=action, entity_type="inventory_waste_review", entity_id=review_id,
            order_id=sale.reference_order_id, occurred_at=instant, previous_state=ReviewStatus.PENDING, new_state=status,
            metadata={"source_sale_id": sale.pk, **metadata},
        )
    review.refresh_from_db()
    return review
