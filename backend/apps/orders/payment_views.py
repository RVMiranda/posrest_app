from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import Order, OrderPayment, PaymentStatus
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
    cancel_order,
    cancel_payment,
    close_order,
    prepare_payment,
    record_direct_payment,
    reopen_order,
    settle_payment,
)
from .permissions import require_order_permission
from .views import _form_errors, _order_error, _order_for_view
from .workspace import render_workspace, return_to_order, workspace_tab

ORDER_ACTIONS = {
    "reopen": ("Reabrir orden", "reopen_order", ReopenForm, reopen_order),
    "cancel": ("Cancelar orden", "cancel_order", ReasonPinForm, cancel_order),
    "amount": ("Reservar por importe", "record_payment", AmountForm, prepare_payment),
    "items": ("Reservar por productos", "record_payment", ItemsPaymentForm, prepare_payment),
    "equal": ("Dividir en partes iguales", "record_payment", EqualSplitForm, prepare_payment),
    "direct": ("Cobrar importe", "record_payment", DirectPaymentForm, record_direct_payment),
    "direct-items": ("Cobrar productos", "record_payment", DirectItemsPaymentForm, record_direct_payment),
}
PAYMENT_ACTIONS = {
    "settle": ("Liquidar subpago", "record_payment", SettleForm, settle_payment, {}),
    "cancel-pending": ("Cancelar reserva", "cancel_pending_payment", ReasonPinForm, cancel_payment, {"settled": False}),
    "void": ("Anular pago liquidado", "void_settled_payment", ReasonPinForm, cancel_payment, {"settled": True}),
}
EXPLANATIONS = {
    "cancel": "La mesa quedará libre. Se conservarán las entradas y comandas, y se cancelarán los subpagos pendientes.",
    "void": "El pago original quedará registrado y su importe pasará a conciliación. Esta acción no devuelve dinero.",
    "cancel-pending": "El importe y las unidades reservadas quedarán disponibles para otro subpago.",
}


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
    form = form_class(request.POST if request.method == "POST" else None, **form_args)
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
            return return_to_order(request, order)
    context = {
        "order": order, "payment": payment, "form": form, "title": title,
        "explanation": EXPLANATIONS.get(action, ""),
    }
    if workspace_tab(request):
        return render_workspace(request, order=order, action=context, status=status)
    return render(request, "orders/payment_action.html", context, status=status)
