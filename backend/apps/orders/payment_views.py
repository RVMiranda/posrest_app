from collections import defaultdict
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import (
    ItemStatus,
    Order,
    OrderPayment,
    PaymentMethod,
    PaymentRecordStatus,
    PaymentStatus,
    SplitMode,
)
from .payment_forms import (
    AmountForm,
    DirectItemsPaymentForm,
    DirectPaymentForm,
    EqualSplitForm,
    ItemsPaymentForm,
    ReasonPinForm,
    ReopenForm,
    SettleForm,
)
from .payments import (
    can_print_paid_account,
    cancel_order,
    cancel_payment,
    close_order,
    payment_balance,
    prepare_payment,
    record_direct_payment,
    reopen_order,
    settle_payment,
)
from .permissions import require_order_permission
from .views import _form_errors, _order_error, _order_for_view
from .workspace import render_workspace, return_to_order, workspace_tab, workspace_url

ORDER_ACTIONS = {
    "reopen": ("Reabrir orden", "reopen_order", ReopenForm, reopen_order),
    "cancel": ("Cancelar orden", "cancel_order", ReasonPinForm, cancel_order),
    "amount": ("Apartar por importe", "record_payment", AmountForm, prepare_payment),
    "items": ("Apartar por productos", "record_payment", ItemsPaymentForm, prepare_payment),
    "equal": ("Dividir en partes iguales", "record_payment", EqualSplitForm, prepare_payment),
    "direct": ("Cobrar importe", "record_payment", DirectPaymentForm, record_direct_payment),
    "direct-items": ("Cobrar productos", "record_payment", DirectItemsPaymentForm, record_direct_payment),
}
PAYMENT_ACTIONS = {
    "settle": ("Liquidar subpago", "record_payment", SettleForm, settle_payment, {}),
    "cancel-pending": ("Cancelar apartado", "cancel_pending_payment", ReasonPinForm, cancel_payment, {"settled": False}),
    "void": ("Anular pago liquidado", "void_settled_payment", ReasonPinForm, cancel_payment, {"settled": True}),
}
EXPLANATIONS = {
    "cancel": "La mesa quedará libre. Se conservarán las entradas y comandas, y se cancelarán los subpagos pendientes.",
    "void": "El pago original quedará registrado y su importe pasará a conciliación. Esta acción no devuelve dinero.",
    "cancel-pending": "El importe y las unidades apartadas quedarán disponibles para otro subpago.",
}


@never_cache
@login_required
@require_GET
def receipt_view(request, order_id, payment_id=None):
    order = _order_for_view(request, order_id)
    balance = payment_balance(order)
    by_method = defaultdict(Decimal)
    payment = None
    tendered_amount = None
    change_amount = None
    if payment_id is None:
        if not can_print_paid_account(order, balance):
            raise Http404("La cuenta no está liquidada.")
        entries = [
            (item.quantity, item.product_name_snapshot, item.subtotal)
            for item in order.items.exclude(status=ItemStatus.CANCELLED)
        ]
        cash_tendered_total = Decimal(0)
        cash_change_total = Decimal(0)
        has_cash_tendered = False
        for method, amount, tendered, change in order.payments.filter(
            status=PaymentRecordStatus.SETTLED,
        ).values_list("method", "amount", "tendered_amount", "change_amount"):
            by_method[method] += amount
            if method == PaymentMethod.CASH and tendered is not None and change is not None:
                cash_tendered_total += tendered
                cash_change_total += change
                has_cash_tendered = True
        if has_cash_tendered:
            tendered_amount = cash_tendered_total
            change_amount = cash_change_total
        total = balance["total"]
        if sum(by_method.values()) != total or sum(amount for _, _, amount in entries) != total:
            raise Http404("La cuenta no está liquidada.")
    else:
        payment = get_object_or_404(
            order.payments.prefetch_related("allocations__order_item"), pk=payment_id, status=PaymentRecordStatus.SETTLED,
            amount__lt=balance["total"],
        )
        entries = [
            (allocation.quantity, allocation.order_item.product_name_snapshot, allocation.quantity * allocation.unit_price_snapshot)
            for allocation in payment.allocations.all()
        ]
        total = payment.amount
        if payment.split_mode == SplitMode.ITEMS and sum(amount for _, _, amount in entries) != total:
            raise Http404("No se puede comprobar el desglose del subpago.")
        by_method[payment.method] = total
        if payment.method == PaymentMethod.CASH and payment.tendered_amount is not None and payment.change_amount is not None:
            tendered_amount = payment.tendered_amount
            change_amount = payment.change_amount

    tab = workspace_tab(request)
    filters = {key: request.GET[key] for key in ("category", "q") if tab == "products" and request.GET.get(key)}
    back_url = reverse("orders:board") if payment is None else (
        workspace_url(tab, order=order.pk, panel=True, filters=filters)
        if tab else reverse("orders:detail", args=[order.pk])
    )
    return render(request, "orders/receipt.html", {
        "order": order, "payment": payment, "entries": entries, "total": total,
        "paid_at": payment.settled_at if payment else order.paid_at,
        "methods": [(label, by_method[value]) for value, label in PaymentMethod.choices if value in by_method],
        "tendered_amount": tendered_amount,
        "change_amount": change_amount,
        "width": "58" if request.GET.get("width") == "58" else "80",
        "paper_query": "&" + urlencode({"workspace": tab, **filters}) if tab else "",
        "back_url": back_url,
    })


@never_cache
@login_required
@require_GET
def payment_history_view(request):
    require_order_permission(request.user, "view_order")
    require_order_permission(request.user, "void_settled_payment")
    history = Order.objects.filter(
        payment_status__in=[PaymentStatus.PAID, PaymentStatus.REVIEW],
    ).select_related("table").order_by("-paid_at", "-pk")
    page = Paginator(history, 25).get_page(request.GET.get("page"))
    return render(request, "orders/payment_history.html", {"page": page})


@never_cache
@login_required
@require_POST
def close_order_view(request, order_id):
    order = _order_for_view(request, order_id, "close_order")
    try:
        close_order(actor=request.user, order_id=order_id)
    except ValidationError as exc:
        return _order_error(request, order, exc)
    messages.success(request, "La orden está cerrada.")
    return return_to_order(request, order)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("raw_pin")
@sensitive_variables()
def payment_action_view(request, order_id, action, payment_id=None):
    operation = (ORDER_ACTIONS if payment_id is None else PAYMENT_ACTIONS).get(action)
    if operation is None:
        raise Http404
    title, permission, form_class, service, *options = operation
    order = _order_for_view(request, order_id, permission)
    fields = dict(options[0]) if options else {}
    payment = None
    if payment_id is not None:
        payment = get_object_or_404(order.payments, pk=payment_id)
        fields["payment_id"] = payment_id
    form_args = {"order": order} if issubclass(form_class, ItemsPaymentForm | EqualSplitForm) else {}
    balance = payment_balance(order)
    if action == "direct":
        form_args["initial"] = {"amount": max(balance["available"], Decimal(0))}
    form = form_class(request.POST if request.method == "POST" else None, **form_args)
    form.order_fields(
        ["amount", "parts", "reason_code", "method", "tendered_amount", "raw_pin"]
        if not isinstance(form, ItemsPaymentForm)
        else [*[name for name in form.fields if name.startswith("item_")], "method", "tendered_amount", "raw_pin"]
    )
    status = 200
    if form.is_valid():
        fields.update(form.payment_fields() if isinstance(form, ItemsPaymentForm) else form.cleaned_data)
        try:
            service(actor=request.user, order_id=order_id, **fields)
        except (Order.DoesNotExist, OrderPayment.DoesNotExist) as exc:
            raise Http404("No se encontró la orden o el subpago.") from exc
        except ValidationError as exc:
            _form_errors(form, exc)
            status = 409 if getattr(exc, "code", None) == "conflict" else 200
        else:
            messages.success(request, "Operación registrada.")
            if action in {"direct", "direct-items", "settle"} and workspace_tab(request):
                order.refresh_from_db(fields=["payment_status"])
                if order.payment_status == PaymentStatus.PAID:
                    return redirect(workspace_url(order=order.pk, panel=True))
            return return_to_order(request, order)
    context = {
        "order": order, "payment": payment, "form": form, "title": title,
        "explanation": EXPLANATIONS.get(action, ""),
        "payment_balance": payment_balance(order) if form.is_bound else balance,
        "show_amount_preview": action in {"amount", "items", "equal", "direct", "direct-items"},
        "no_available_items": isinstance(form, ItemsPaymentForm) and not form.has_available_items,
    }
    if workspace_tab(request):
        return render_workspace(request, order=order, action=context, status=status)
    return render(request, "orders/payment_action.html", context, status=status)
