from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.accounts.security import verify_operator_pin
from apps.audit.contracts import ITEM_CANCELLATION_REASONS, ORDER_REOPEN_REASONS
from apps.inventory.sales import review_cancelled_sales

from .models import (
    MAX_ORDER_TOTAL,
    ItemStatus,
    Order,
    OrderPayment,
    OrderPaymentItem,
    OrderStatus,
    PaymentMethod,
    PaymentRecordStatus,
    PaymentStatus,
    SplitMode,
)
from .permissions import require_order_permission
from .services import _audit, _lock_order

CENT = Decimal("0.01")


def payment_balance(order):
    total = order.items.exclude(status=ItemStatus.CANCELLED).aggregate(
        total=Sum(F("quantity") * F("unit_price_snapshot"), default=0),
    )["total"]
    totals = dict(order.payments.order_by().values("status").annotate(total=Sum("amount")).values_list("status", "total"))
    paid = totals.get(PaymentRecordStatus.SETTLED, Decimal(0))
    reserved = totals.get(PaymentRecordStatus.PENDING, Decimal(0))
    reconciliation = order.payments.filter(status=PaymentRecordStatus.VOIDED, settled_at__isnull=False).aggregate(
        total=Sum("amount", default=0),
    )["total"]
    return {
        "total": total, "paid": paid, "reserved": reserved,
        "outstanding": total - paid, "available": total - paid - reserved, "reconciliation": reconciliation,
    }


def remaining_item_quantities(order) -> dict[int, int]:
    allocated = dict(
        OrderPaymentItem.objects.filter(
            payment__order=order,
            payment__status__in=[PaymentRecordStatus.PENDING, PaymentRecordStatus.SETTLED],
        ).order_by().values("order_item_id").annotate(units=Sum("quantity")).values_list("order_item_id", "units")
    )
    return {
        item.pk: max(item.quantity - allocated.get(item.pk, 0), 0)
        for item in order.items.exclude(status=ItemStatus.CANCELLED)
    }


def can_print_paid_account(order, balance):
    return (
        order.payment_status == PaymentStatus.PAID and order.paid_at is not None
        and balance["total"] > 0 and balance["paid"] == balance["total"]
        and not balance["reserved"] and not balance["reconciliation"]
    )


def _conflict(message):
    return ValidationError(message, code="conflict")


@sensitive_variables()
def _authorize_pin(actor, order_id, permission, raw_pin):
    require_order_permission(actor, permission)
    order = Order.objects.get(pk=order_id)
    require_order_permission(actor, permission, order)
    verify_operator_pin(actor, raw_pin)


def _current_for_payment(order):
    if order.status == OrderStatus.CANCELLED or order.payment_status in {PaymentStatus.PAID, PaymentStatus.REVIEW}:
        raise _conflict("Esta orden no admite cobros ni cambios de cierre.")
    if order.payments.filter(status=PaymentRecordStatus.VOIDED, settled_at__isnull=False).exists():
        raise _conflict("Hay un pago anulado por conciliar. La orden no admite más cobros ni cambios de cierre.")


def _issued_items(order):
    if order.items.filter(status=ItemStatus.PENDING).exists():
        raise _conflict("Resuelve las entradas pendientes y confirma la impresión antes de continuar.")


def _save_order(order, now, *fields):
    order.updated_at = now
    order.save(update_fields=[*fields, "updated_at"])


def _validate_reason(reason_code, catalog):
    if not isinstance(reason_code, str) or reason_code not in catalog:
        raise ValidationError({"reason_code": "Selecciona un motivo válido."})


@transaction.atomic
def close_order(*, actor, order_id):
    order = _lock_order(actor, order_id, "close_order")
    if order.status == OrderStatus.CLOSED:
        return order
    _current_for_payment(order)
    _issued_items(order)
    now = timezone.now()
    order.status = OrderStatus.CLOSED
    order.closed_at = now
    _save_order(order, now, "status", "closed_at")
    _audit(actor, order, order, "order_closed", now, OrderStatus.OPEN, OrderStatus.CLOSED, {"trigger": "manual"})
    return order


@sensitive_variables()
def reopen_order(*, actor, order_id, raw_pin, reason_code):
    _authorize_pin(actor, order_id, "reopen_order", raw_pin)
    _validate_reason(reason_code, ORDER_REOPEN_REASONS)
    with transaction.atomic():
        order = _lock_order(actor, order_id, "reopen_order")
        _current_for_payment(order)
        if order.status != OrderStatus.CLOSED:
            raise _conflict("Solo puedes reabrir una orden cerrada vigente.")
        now = timezone.now()
        order.status = OrderStatus.OPEN
        order.closed_at = None
        _save_order(order, now, "status", "closed_at")
        _audit(actor, order, order, "order_reopened", now, OrderStatus.CLOSED, OrderStatus.OPEN,
               {"table_id": order.table_id}, reason_code=reason_code)
        return order


def _money(amount):
    if not isinstance(amount, Decimal) or not amount.is_finite() or not 0 < amount <= MAX_ORDER_TOTAL:
        raise ValidationError({"amount": "Introduce un importe positivo válido."})
    if amount.as_tuple().exponent < -2:
        raise ValidationError({"amount": "Usa como máximo dos decimales."})
    return amount.quantize(CENT)


def _method(method):
    if method not in PaymentMethod.values:
        raise ValidationError({"method": "Selecciona un medio de pago válido."})


def _normalize_tendered(method, tendered_amount):
    if tendered_amount is None:
        return None
    if method != PaymentMethod.CASH:
        raise ValidationError({"tendered_amount": "El efectivo recibido solo aplica para pagos en efectivo."})
    if not isinstance(tendered_amount, Decimal) or not tendered_amount.is_finite() or not 0 < tendered_amount <= MAX_ORDER_TOTAL:
        raise ValidationError({"tendered_amount": "Introduce un monto recibido válido."})
    if tendered_amount.as_tuple().exponent < -2:
        raise ValidationError({"tendered_amount": "Usa como máximo dos decimales en el efectivo recibido."})
    return tendered_amount.quantize(CENT)


def _cash_tendered(method, amount, tendered_amount):
    tendered = _normalize_tendered(method, tendered_amount)
    if tendered is None:
        return None, None
    if tendered < amount:
        raise ValidationError({"tendered_amount": "El efectivo recibido no alcanza para cubrir el importe."})
    return tendered, (tendered - amount).quantize(CENT)


def _allocation_intent(item_quantities):
    if not item_quantities or any(
        type(pk) is not int or not 1 <= pk <= 2**63 - 1 or type(qty) is not int or qty < 1
        for pk, qty in item_quantities.items()
    ):
        raise ValidationError("Selecciona entradas y cantidades válidas.")
    return sorted([pk, quantity] for pk, quantity in item_quantities.items())


def _replay(order, key, intent):
    if not isinstance(key, UUID):
        raise ValidationError("La clave de la operación no es válida.")
    payments = list(order.payments.filter(idempotency_key=key).order_by("part_number"))
    if payments and payments[0].intent != intent:
        raise _conflict("La clave ya corresponde a una operación diferente.")
    return payments


def _allocated_items(order, selection):
    items = {
        item.pk: item
        for item in order.items.select_for_update().filter(pk__in=[pk for pk, _ in selection])
        .exclude(status=ItemStatus.CANCELLED).order_by("pk")
    }
    if len(items) != len(selection):
        raise ValidationError("Hay entradas canceladas o que no pertenecen a la orden.")
    reserved_units = dict(
        OrderPaymentItem.objects.filter(
            payment__order=order, payment__status__in=[PaymentRecordStatus.PENDING, PaymentRecordStatus.SETTLED],
            order_item_id__in=items,
        ).order_by().values("order_item_id").annotate(units=Sum("quantity")).values_list("order_item_id", "units")
    )
    allocations = []
    for pk, quantity in selection:
        item = items[pk]
        if reserved_units.get(pk, 0) + quantity > item.quantity:
            raise _conflict("Una entrada ya tiene parte de sus unidades asignadas.")
        allocations.append((item, quantity))
    return allocations


def _audit_settlement(actor, order, payment, now, previous):
    metadata = {
        "amount": f"{payment.amount:.2f}",
        "split_mode": str(payment.split_mode),
        "method": str(payment.method),
    }
    if payment.tendered_amount is not None and payment.change_amount is not None:
        metadata["tendered_amount"] = f"{payment.tendered_amount:.2f}"
        metadata["change_amount"] = f"{payment.change_amount:.2f}"
    _audit(actor, order, payment, "payment_settled", now, previous, PaymentRecordStatus.SETTLED, metadata)


def _refresh_payment_status(actor, order, now):
    balance = payment_balance(order)
    previous = order.payment_status
    if previous == PaymentStatus.REVIEW:
        _save_order(order, now)
        return
    if previous == PaymentStatus.PAID and balance["reconciliation"]:
        state = PaymentStatus.REVIEW
    elif balance["total"] > 0 and balance["paid"] == balance["total"] and not balance["reserved"]:
        state = PaymentStatus.PAID
    else:
        state = PaymentStatus.PARTIAL if balance["paid"] else PaymentStatus.UNPAID

    if state == previous:
        _save_order(order, now)
        return
    order.payment_status = state
    metadata = {"total_paid": f'{balance["paid"]:.2f}'}
    if state == PaymentStatus.PAID:
        if order.status == OrderStatus.OPEN:
            order.status = OrderStatus.CLOSED
            order.closed_at = now
            _audit(actor, order, order, "order_closed", now, OrderStatus.OPEN, OrderStatus.CLOSED, {"trigger": "settlement"})
        order.paid_at = now
        _audit(actor, order, order, "order_settled", now, previous, state, metadata)
    else:
        _audit(actor, order, order, "payment_status_changed", now, previous, state, metadata)
    _save_order(order, now, "payment_status", "status", "closed_at", "paid_at")


@transaction.atomic
def _create_payments(
    *, actor, order_id, idempotency_key, amount=None, item_quantities=None, parts=None, method="",
    expected_updated_at=None, tendered_amount=None,
):
    order = _lock_order(actor, order_id, "record_payment")
    if sum(value is not None for value in (amount, item_quantities, parts)) != 1:
        raise ValidationError("Selecciona una sola modalidad de división.")
    mode = str(SplitMode.ITEMS if item_quantities is not None else SplitMode.AMOUNT)
    intent = {"mode": mode, "method": method}
    normalized_tendered = _normalize_tendered(method, tendered_amount)
    if normalized_tendered is not None:
        intent["tendered_amount"] = str(normalized_tendered)
    if item_quantities is not None:
        intent["items"] = _allocation_intent(item_quantities)
    elif parts is not None:
        if type(parts) is not int or not 2 <= parts <= 100 or method:
            raise ValidationError("Introduce entre 2 y 100 partes para dividir el saldo.")
        intent["parts"] = parts
    else:
        intent["amount"] = str(_money(amount))

    existing = _replay(order, idempotency_key, intent)
    if existing:
        return existing
    _current_for_payment(order)
    _issued_items(order)
    balance = payment_balance(order)
    allocations = []
    if mode == SplitMode.ITEMS:
        allocations = _allocated_items(order, intent["items"])
        amounts = [_money(sum(item.unit_price_snapshot * quantity for item, quantity in allocations))]
    elif parts is not None:
        if expected_updated_at != order.updated_at:
            raise _conflict("La orden cambió. Vuelve a abrir la división para revisar el saldo.")
        base, remainder = divmod(int(balance["available"] * 100), parts)
        if base < 1:
            raise _conflict("El saldo disponible es insuficiente para las partes seleccionadas.")
        amounts = [Decimal(base + (index < remainder)) * CENT for index in range(parts)]
    else:
        amounts = [Decimal(intent["amount"])]
    if sum(amounts) > balance["available"]:
        raise _conflict("El importe supera el saldo disponible.")

    now = timezone.now()
    state = PaymentRecordStatus.SETTLED if method else PaymentRecordStatus.PENDING
    payments = []
    for part, value in enumerate(amounts, start=1):
        tendered, change = _cash_tendered(method, value, normalized_tendered)
        payment = OrderPayment.objects.create(
            order=order, amount=value, split_mode=mode, status=state, method=method,
            tendered_amount=tendered, change_amount=change,
            idempotency_key=idempotency_key, part_number=part, intent=intent,
            created_by=actor, created_at=now, updated_at=now,
            settled_at=now if method else None, settled_by=actor if method else None,
        )
        if allocations:
            OrderPaymentItem.objects.bulk_create([
                OrderPaymentItem(payment=payment, order_item=item, quantity=quantity, unit_price_snapshot=item.unit_price_snapshot)
                for item, quantity in allocations
            ])
        if method:
            _audit_settlement(actor, order, payment, now, None)
        else:
            _audit(actor, order, payment, "payment_created", now, None, state, {"amount": f"{value:.2f}", "split_mode": mode})
        payments.append(payment)
    if method:
        _refresh_payment_status(actor, order, now)
    else:
        _save_order(order, now)
    return payments


def prepare_payment(*, actor, order_id, idempotency_key, amount=None, item_quantities=None, parts=None, expected_updated_at=None):
    return _create_payments(actor=actor, order_id=order_id, idempotency_key=idempotency_key,
                            amount=amount, item_quantities=item_quantities, parts=parts, expected_updated_at=expected_updated_at)


@sensitive_variables()
def record_direct_payment(*, actor, order_id, idempotency_key, method, raw_pin, amount=None, item_quantities=None, tendered_amount=None):
    _authorize_pin(actor, order_id, "record_payment", raw_pin)
    _method(method)
    return _create_payments(actor=actor, order_id=order_id, idempotency_key=idempotency_key,
                            method=method, amount=amount, item_quantities=item_quantities,
                            tendered_amount=tendered_amount)[0]


@sensitive_variables()
def settle_payment(*, actor, order_id, payment_id, method, raw_pin, tendered_amount=None):
    _authorize_pin(actor, order_id, "record_payment", raw_pin)
    _method(method)
    normalized_tendered = _normalize_tendered(method, tendered_amount)
    with transaction.atomic():
        order = _lock_order(actor, order_id, "record_payment")
        payment = order.payments.select_for_update().get(pk=payment_id)
        if payment.settled_at is not None:
            if payment.method != method:
                raise _conflict("El subpago ya se liquidó con otro medio.")
            if normalized_tendered is not None and payment.tendered_amount != normalized_tendered:
                raise _conflict("El subpago ya se liquidó con otro monto recibido.")
            return payment
        if payment.status != PaymentRecordStatus.PENDING:
            raise _conflict("El subpago ya no está pendiente.")
        _current_for_payment(order)
        _issued_items(order)
        if payment_balance(order)["available"] < 0:
            raise _conflict("Los apartados superan el total de la orden.")
        tendered, change = _cash_tendered(method, payment.amount, normalized_tendered)
        now = timezone.now()
        payment.status = PaymentRecordStatus.SETTLED
        payment.method = method
        payment.tendered_amount = tendered
        payment.change_amount = change
        payment.settled_by = actor
        payment.settled_at = payment.updated_at = now
        payment.save(
            update_fields=["status", "method", "tendered_amount", "change_amount", "settled_by", "settled_at", "updated_at"]
        )
        _audit_settlement(actor, order, payment, now, PaymentRecordStatus.PENDING)
        _refresh_payment_status(actor, order, now)
        return payment


def _void_payment(actor, order, payment, reason_code, now):
    previous = payment.status
    payment.status = PaymentRecordStatus.VOIDED
    payment.cancelled_at = payment.updated_at = now
    payment.cancelled_by = actor
    payment.cancellation_reason_code = reason_code
    payment.save(update_fields=["status", "cancelled_at", "updated_at", "cancelled_by", "cancellation_reason_code"])
    _audit(actor, order, payment, "payment_cancelled", now, previous, PaymentRecordStatus.VOIDED, {
        "amount": f"{payment.amount:.2f}", "requires_reconciliation": payment.settled_at is not None,
    }, reason_code=reason_code)


@sensitive_variables()
def cancel_payment(*, actor, order_id, payment_id, raw_pin, reason_code, settled=False):
    permission = "void_settled_payment" if settled else "cancel_pending_payment"
    _authorize_pin(actor, order_id, permission, raw_pin)
    _validate_reason(reason_code, ITEM_CANCELLATION_REASONS)
    with transaction.atomic():
        order = _lock_order(actor, order_id, permission)
        payment = order.payments.select_for_update().get(pk=payment_id)
        if (payment.settled_at is not None) != settled:
            raise _conflict("El subpago cambió de estado. Vuelve a consultar la orden.")
        if payment.status == PaymentRecordStatus.VOIDED:
            if payment.cancellation_reason_code != reason_code:
                raise _conflict("El subpago ya se canceló con otro motivo.")
            return payment
        now = timezone.now()
        _void_payment(actor, order, payment, reason_code, now)
        if settled:
            _refresh_payment_status(actor, order, now)
        else:
            _save_order(order, now)
        return payment


@sensitive_variables()
def cancel_order(*, actor, order_id, raw_pin, reason_code):
    _authorize_pin(actor, order_id, "cancel_order", raw_pin)
    _validate_reason(reason_code, ITEM_CANCELLATION_REASONS)
    with transaction.atomic():
        order = _lock_order(actor, order_id, "cancel_order")
        if order.status == OrderStatus.CANCELLED:
            if order.cancellation_reason_code != reason_code:
                raise _conflict("La orden ya se canceló con otro motivo.")
            return order
        if order.payment_status != PaymentStatus.UNPAID or order.payments.filter(settled_at__isnull=False).exists():
            raise _conflict("La orden tiene cobros y requiere conciliación antes de cancelarse.")
        now = timezone.now()
        amount = payment_balance(order)["total"]
        for payment in order.payments.select_for_update().filter(status=PaymentRecordStatus.PENDING).order_by("pk"):
            _void_payment(actor, order, payment, reason_code, now)
        line_ids = list(order.items.select_for_update().filter(kitchen_ticket__isnull=False).order_by("pk")
                        .values_list("pk", flat=True))
        previous = order.status
        order.status = OrderStatus.CANCELLED
        order.cancelled_at = now
        order.cancelled_by = actor
        order.cancellation_reason_code = reason_code
        _save_order(order, now, "status", "cancelled_at", "cancelled_by", "cancellation_reason_code")
        _audit(actor, order, order, "order_cancelled", now, previous, OrderStatus.CANCELLED,
               {"table_id": order.table_id, "amount": f"{amount:.2f}"}, reason_code=reason_code)
        review_cancelled_sales(actor=actor, order_id=order.pk, line_ids=line_ids, reason_code=reason_code, instant=now)
        return order
