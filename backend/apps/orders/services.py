from collections import Counter
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import F, Max, Sum
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from psycopg.errors import UniqueViolation

from apps.accounts.models import User
from apps.accounts.security import verify_operator_pin
from apps.audit.contracts import ITEM_CANCELLATION_REASONS
from apps.audit.services import record_audit_event
from apps.inventory.sales import check_stock, deduct_sales, review_cancelled_sales
from apps.inventory.selectors import lock_menu_products, stock_by_product
from apps.menu.models import Product
from apps.tables.models import Table

from .models import (
    CURRENT_ORDER,
    CURRENT_ORDER_CONSTRAINT,
    MAX_ORDER_TOTAL,
    MAX_QUANTITY,
    ItemStatus,
    KitchenPrintAttempt,
    KitchenTicket,
    Order,
    OrderItem,
    OrderPayment,
    OrderStatus,
    PaymentRecordStatus,
    PaymentStatus,
    PrintOutcome,
    PrintStatus,
)
from .permissions import require_order_permission

AUDIT_ENTITY_TYPES = {Order: "order", OrderItem: "order_item", KitchenTicket: "kitchen_ticket", OrderPayment: "payment"}


def _audit(actor, order, entity, action, instant, previous_state, new_state, metadata, *, reason_code=None):
    record_audit_event(
        actor_id=actor.pk,
        order_id=order.pk,
        entity_type=AUDIT_ENTITY_TYPES[type(entity)],
        entity_id=entity.pk,
        action=action,
        occurred_at=instant,
        previous_state=previous_state,
        new_state=new_state,
        reason_code=reason_code,
        metadata=metadata,
    )


def _item_metadata(item):
    return {"product_id": item.product_id, "quantity": item.quantity, "unit_price": f"{item.unit_price_snapshot:.2f}"}


def _touch(order, instant):
    order.updated_at = instant
    order.save(update_fields=["updated_at"])


def _lock_order(actor: User, order_id: int, codename: str) -> Order:
    require_order_permission(actor, codename)
    order = Order.objects.select_for_update().get(pk=order_id)
    require_order_permission(actor, codename, order)
    return order


def _require_capture_open(order: Order) -> None:
    if order.status != OrderStatus.OPEN or order.payment_status == PaymentStatus.PAID:
        raise ValidationError("La orden no admite cambios de captura.")
    _require_uncommitted_balance(order)
    if not Table.objects.filter(pk=order.table_id, is_active=True).exists():
        raise ValidationError("Reactiva la mesa antes de continuar la captura.")


def _require_uncommitted_balance(order: Order) -> None:
    if order.payment_status != PaymentStatus.UNPAID or order.payments.filter(
        models.Q(status=PaymentRecordStatus.PENDING) | models.Q(settled_at__isnull=False),
    ).exists():
        raise ValidationError("La orden tiene reservas o cobros y sus importes están protegidos.", code="conflict")


def _lock_draft(order: Order, item_id: int, expected_updated_at: datetime) -> OrderItem:
    item = OrderItem.objects.select_for_update().get(pk=item_id, order=order)
    if not item.is_unissued:
        raise ValidationError("La entrada ya está sellada y no se puede modificar.", code="conflict")
    if item.updated_at != expected_updated_at:
        raise ValidationError("La entrada cambió. Vuelve a cargar la orden.", code="conflict")
    return item


def _lock_available_products(product_ids: set[int]) -> dict[int, Product]:
    products, categories = lock_menu_products(product_ids)
    if products.keys() != product_ids:
        raise ValidationError("Un producto de la selección ya no está disponible.", code="conflict")
    for product in products.values():
        if not product.is_active or not product.is_available or not categories[product.category_id]:
            raise ValidationError(f"{product.name} ya no está disponible en el menú.", code="conflict")
    return products


def _lock_product_drafts(order, product_id):
    return list(order.items.select_for_update().filter(
        product_id=product_id, status=ItemStatus.PENDING, kitchen_ticket__isnull=True,
    ).order_by("pk"))


def _validate_item_fields(quantity: int, notes: str) -> str:
    if type(quantity) is not int or not 1 <= quantity <= MAX_QUANTITY:
        raise ValidationError({"quantity": "Introduce una cantidad positiva válida."})
    notes = notes.strip()
    if len(notes) > 255 or "\x00" in notes:
        raise ValidationError({"notes": "Introduce notas válidas de hasta 255 caracteres."})
    return notes


def _check_total(order: Order, new_subtotal, *, excluding_item_id=None) -> None:
    items = order.items.exclude(status=ItemStatus.CANCELLED)
    if excluding_item_id is not None:
        items = items.exclude(pk=excluding_item_id)
    total = items.aggregate(total=Sum(F("quantity") * F("unit_price_snapshot"), default=0))["total"]
    if total + new_subtotal > MAX_ORDER_TOTAL:
        raise ValidationError({"quantity": "El importe superaría el límite de la orden."})


def _current_order(table: Table, actor: User) -> Order | None:
    order = Order.objects.select_for_update().filter(CURRENT_ORDER, table=table).first()
    if order is not None:
        require_order_permission(actor, "create_order", order)
        require_order_permission(actor, "view_order", order)
    return order


@transaction.atomic
def open_order(*, actor: User, table_id: int) -> Order:
    require_order_permission(actor, "create_order")
    require_order_permission(actor, "view_order")
    table = Table.objects.select_for_update().get(pk=table_id)
    existing = _current_order(table, actor)
    if existing is not None:
        return existing
    if not table.is_active:
        raise ValidationError("La mesa está inactiva.")

    now = timezone.now()
    try:
        with transaction.atomic():
            order = Order.objects.create(table=table, opened_by=actor, opened_at=now, updated_at=now)
    except IntegrityError as exc:
        cause = exc.__cause__
        if not (
            isinstance(cause, UniqueViolation)
            and cause.diag.table_name == Order._meta.db_table
            and cause.diag.constraint_name == CURRENT_ORDER_CONSTRAINT
        ):
            raise
        existing = _current_order(table, actor)
        if existing is None:
            raise ValidationError("Cambió la ocupación de la mesa. Vuelve a intentarlo.", code="conflict") from exc
        return existing
    _audit(actor, order, order, "order_opened", now, None, OrderStatus.OPEN, {"table_id": table.pk})
    return order


@transaction.atomic
def add_order_item(
    *, actor: User, order_id: int, product_id: int, quantity: int, notes: str = "", merge_draft: bool = False,
) -> OrderItem:
    order = _lock_order(actor, order_id, "manage_pending_items")
    _require_capture_open(order)
    notes = _validate_item_fields(quantity, notes)
    drafts = _lock_product_drafts(order, product_id)
    product = _lock_available_products({product_id})[product_id]
    stock = stock_by_product({product_id}, lock=True).get(product_id)
    check_stock(product, sum(draft.quantity for draft in drafts) + quantity, stock)
    if merge_draft and not notes:
        draft = next((draft for draft in drafts if not draft.notes and draft.unit_price_snapshot == product.price
                      and draft.product_name_snapshot == product.name), None)
        if draft is not None:
            return _update_draft(order, actor, draft, draft.quantity + quantity, "")
    _check_total(order, product.price * quantity)
    now = timezone.now()
    item = OrderItem.objects.create(
        order=order, product=product, product_name_snapshot=product.name, unit_price_snapshot=product.price,
        quantity=quantity, notes=notes, created_at=now, updated_at=now,
    )
    _touch(order, now)
    _audit(actor, order, item, "item_added", now, None, ItemStatus.PENDING, _item_metadata(item))
    return item


@transaction.atomic
def update_pending_item(
    *, actor: User, order_id: int, item_id: int, expected_updated_at: datetime,
    product_id: int, quantity: int, notes: str = "", split_note: bool = False,
) -> OrderItem:
    order = _lock_order(actor, order_id, "manage_pending_items")
    _require_capture_open(order)
    item = _lock_draft(order, item_id, expected_updated_at)
    notes = _validate_item_fields(quantity, notes)
    if (item.product_id, item.quantity, item.notes) == (product_id, quantity, notes):
        return item
    split = split_note and notes and not item.notes and item.quantity > 1 and product_id == item.product_id
    drafts = _lock_product_drafts(order, product_id)
    product = _lock_available_products({product_id})[product_id]
    stock = stock_by_product({product_id}, lock=True).get(product_id)
    other_quantity = sum(draft.quantity for draft in drafts if draft.pk != item.pk)
    check_stock(product, other_quantity + (item.quantity if split else quantity), stock)
    if split:
        _update_draft(order, actor, item, item.quantity - 1, "")
        now = timezone.now()
        separate = OrderItem.objects.create(
            order=order, product_id=item.product_id, product_name_snapshot=item.product_name_snapshot,
            unit_price_snapshot=item.unit_price_snapshot, quantity=1, notes=notes, created_at=now, updated_at=now,
        )
        _touch(order, now)
        _audit(actor, order, separate, "item_added", now, None, ItemStatus.PENDING, _item_metadata(separate))
        return separate
    if item.product_id != product_id:
        item.product = product
        item.product_name_snapshot = product.name
        item.unit_price_snapshot = product.price
    return _update_draft(order, actor, item, quantity, notes)


def _update_draft(order, actor, item, quantity, notes):
    _validate_item_fields(quantity, notes)
    _check_total(order, item.unit_price_snapshot * quantity, excluding_item_id=item.pk)
    now = timezone.now()
    item.quantity = quantity
    item.notes = notes
    item.updated_at = now
    item.save(update_fields=["product", "product_name_snapshot", "unit_price_snapshot", "quantity", "notes", "updated_at"])
    _touch(order, now)
    _audit(actor, order, item, "item_updated", now, ItemStatus.PENDING, ItemStatus.PENDING, _item_metadata(item))
    return item


@transaction.atomic
def remove_pending_item(*, actor: User, order_id: int, item_id: int, expected_updated_at: datetime) -> None:
    order = _lock_order(actor, order_id, "manage_pending_items")
    _require_capture_open(order)
    item = _lock_draft(order, item_id, expected_updated_at)
    now = timezone.now()
    _audit(actor, order, item, "item_removed", now, ItemStatus.PENDING, None, _item_metadata(item))
    item.delete()
    _touch(order, now)


@transaction.atomic
def emit_kitchen_ticket(
    *, actor: User, order_id: int, item_ids: list[int], idempotency_key: UUID,
    expected_versions: dict[int, datetime] | None = None,
) -> KitchenTicket:
    order = _lock_order(actor, order_id, "emit_ticket")
    if not item_ids or any(type(pk) is not int or pk < 1 for pk in item_ids) or len(set(item_ids)) != len(item_ids):
        raise ValidationError("Selecciona entradas nuevas válidas para la comanda.")
    existing = order.tickets.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        if list(existing.items.order_by("pk").values_list("pk", flat=True)) != sorted(item_ids):
            raise ValidationError("La clave de emisión ya corresponde a otras entradas.", code="conflict")
        return existing

    _require_capture_open(order)
    drafts = OrderItem.objects.select_for_update().filter(
        pk__in=item_ids, order=order, status=ItemStatus.PENDING, kitchen_ticket__isnull=True,
    ).order_by("pk")
    items = list(drafts)
    if len(items) != len(item_ids) or (
        expected_versions is not None and any(expected_versions.get(item.pk) != item.updated_at for item in items)
    ):
        raise ValidationError("La selección ya cambió. Recarga la orden y vuelve a elegir las entradas.", code="conflict")

    quantities = Counter()
    for item in items:
        quantities[item.product_id] += item.quantity
    products = _lock_available_products(set(quantities))
    stock = stock_by_product(products, lock=True)
    for product_id, quantity in quantities.items():
        check_stock(products[product_id], quantity, stock.get(product_id))
    now = timezone.now()
    number = (order.tickets.aggregate(last=Max("number"))["last"] or 0) + 1
    ticket = KitchenTicket.objects.create(
        order=order, number=number, idempotency_key=idempotency_key, table_code_snapshot=order.table.code,
        emitted_by=actor, emitted_at=now, updated_at=now,
    )
    drafts.update(kitchen_ticket=ticket, updated_at=now)
    _touch(order, now)
    _audit(
        actor, order, ticket, "ticket_emitted", now, None, PrintStatus.PENDING,
        {"ticket_number": number, "item_count": len(items)},
    )
    deduct_sales(actor=actor, order_id=order.pk, ticket_key=ticket.idempotency_key,
                 lines=[(item.pk, item.product_id, item.quantity) for item in items], stock=stock, instant=now)
    return ticket


@transaction.atomic
def record_ticket_print(
    *, actor: User, order_id: int, ticket_id: int, idempotency_key: UUID, outcome: str, is_reprint: bool,
) -> KitchenPrintAttempt:
    if type(is_reprint) is not bool or outcome not in PrintOutcome.values:
        raise ValidationError("Selecciona un resultado válido de impresión.")
    permission = "reprint_ticket" if is_reprint else "record_ticket_print"
    order = _lock_order(actor, order_id, permission)
    ticket = KitchenTicket.objects.select_for_update().get(pk=ticket_id, order=order)
    attempt = ticket.print_attempts.filter(idempotency_key=idempotency_key).first()
    if attempt is not None:
        if (attempt.outcome, attempt.is_reprint) != (outcome, is_reprint):
            raise ValidationError("La clave del intento ya registra otro resultado.", code="conflict")
        return attempt

    if order.status == OrderStatus.CANCELLED:
        raise ValidationError("La orden está cancelada.", code="conflict")
    previous_state = ticket.print_status
    if is_reprint and ticket.items.filter(status=ItemStatus.CANCELLED).exists():
        raise ValidationError("La comanda tiene entradas canceladas. Solo está disponible para consulta.", code="conflict")
    if is_reprint != (previous_state == PrintStatus.PRINTED):
        raise ValidationError("Cambió el estado de impresión. Vuelve a abrir la comanda.", code="conflict")
    now = timezone.now()
    attempt = KitchenPrintAttempt.objects.create(
        ticket=ticket, idempotency_key=idempotency_key,
        number=(ticket.print_attempts.aggregate(last=Max("number"))["last"] or 0) + 1,
        outcome=outcome, is_reprint=is_reprint, actor=actor, occurred_at=now,
    )
    if not is_reprint:
        ticket.print_status = PrintStatus.PRINTED if outcome == PrintOutcome.PRINTED else PrintStatus.FAILED
        if ticket.print_status == PrintStatus.PRINTED:
            ticket.printed_at = now
    ticket.updated_at = now
    ticket.save(update_fields=["print_status", "printed_at", "updated_at"])
    _touch(order, now)
    _audit(
        actor, order, ticket, "ticket_print_recorded", now, previous_state, ticket.print_status,
        {"ticket_number": ticket.number, "attempt_number": attempt.number, "outcome": outcome, "is_reprint": is_reprint},
    )
    if not is_reprint and ticket.print_status == PrintStatus.PRINTED:
        items = list(ticket.items.select_for_update().filter(order=order, status=ItemStatus.PENDING).order_by("pk"))
        OrderItem.objects.filter(pk__in=[item.pk for item in items]).update(
            status=ItemStatus.IN_PREPARATION, updated_at=now,
        )
        for item in items:
            _audit(
                actor, order, item, "item_preparation_started", now, ItemStatus.PENDING, ItemStatus.IN_PREPARATION,
                {"ticket_id": ticket.pk, "quantity": item.quantity},
            )
    return attempt


@sensitive_variables()
def cancel_sent_order_item(*, actor: User, order_id: int, item_id: int, reason_code: str, raw_pin: str) -> OrderItem:
    require_order_permission(actor, "cancel_sent_item", Order.objects.get(pk=order_id))
    verify_operator_pin(actor, raw_pin)
    return _cancel_sent_order_item(actor=actor, order_id=order_id, item_id=item_id, reason_code=reason_code)


@transaction.atomic
def _cancel_sent_order_item(*, actor: User, order_id: int, item_id: int, reason_code: str) -> OrderItem:
    order = _lock_order(actor, order_id, "cancel_sent_item")
    item = OrderItem.objects.select_for_update().get(order=order, pk=item_id)
    if not isinstance(reason_code, str) or reason_code not in ITEM_CANCELLATION_REASONS:
        raise ValidationError({"reason_code": "Selecciona un motivo válido."})
    if item.status == ItemStatus.CANCELLED:
        if item.cancellation_reason_code != reason_code:
            raise ValidationError("La entrada ya se canceló con otro motivo.", code="conflict")
        return item
    if order.status == OrderStatus.CANCELLED:
        raise ValidationError("La orden está cancelada.", code="conflict")
    _require_uncommitted_balance(order)
    if not item.can_be_cancelled:
        raise ValidationError("Solo puedes retirar entradas en preparación o entregadas.", code="conflict")

    previous_state = item.status
    now = timezone.now()
    item.status = ItemStatus.CANCELLED
    item.cancelled_at = item.updated_at = now
    item.cancelled_by = actor
    item.cancellation_reason_code = reason_code
    item.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancellation_reason_code", "updated_at"])
    _touch(order, now)
    _audit(
        actor, order, item, "item_cancelled", now, previous_state, ItemStatus.CANCELLED,
        {"product_id": item.product_id, "quantity": item.quantity, "amount": f"{item.subtotal:.2f}"},
        reason_code=reason_code,
    )
    review_cancelled_sales(actor=actor, order_id=order.pk, line_ids=[item.pk], reason_code=reason_code, instant=now)
    return item


@transaction.atomic
def mark_item_delivered(*, actor: User, order_id: int, item_id: int) -> OrderItem:
    order = _lock_order(actor, order_id, "mark_delivered")
    if order.status == OrderStatus.CANCELLED:
        raise ValidationError("La orden está cancelada.", code="conflict")
    item = OrderItem.objects.select_for_update().get(order=order, pk=item_id)
    if item.status == ItemStatus.DELIVERED:
        return item
    if item.status == ItemStatus.CANCELLED:
        raise ValidationError("No puedes entregar una entrada cancelada.", code="conflict")
    if item.status != ItemStatus.IN_PREPARATION:
        raise ValidationError("Confirma la impresión antes de registrar la entrega.")
    now = timezone.now()
    item.status = ItemStatus.DELIVERED
    item.delivered_at = item.updated_at = now
    item.delivered_by = actor
    item.save(update_fields=["status", "delivered_at", "delivered_by", "updated_at"])
    _touch(order, now)
    _audit(
        actor, order, item, "item_delivered", now, ItemStatus.IN_PREPARATION, ItemStatus.DELIVERED,
        {"ticket_id": item.kitchen_ticket_id, "quantity": item.quantity},
    )
    return item
