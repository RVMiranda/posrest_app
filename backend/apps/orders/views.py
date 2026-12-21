from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.services import can_manage_users
from apps.tables.models import Table

from .forms import (
    CancelItemForm,
    EmitTicketForm,
    OrderItemEditForm,
    OrderItemForm,
    OrderItemVersionForm,
    RecordPrintForm,
)
from .models import (
    ItemStatus,
    KitchenTicket,
    Order,
    OrderItem,
    OrderStatus,
    PaymentStatus,
    PrintStatus,
)
from .payments import can_print_paid_account, payment_balance
from .permissions import can_operate, require_order_permission
from .selectors import board_rows
from .services import (
    add_order_item,
    cancel_sent_order_item,
    emit_kitchen_ticket,
    mark_item_delivered,
    open_order,
    record_ticket_print,
    remove_pending_item,
    update_pending_item,
)
from .workspace import render_workspace, return_to_order, workspace_tab, workspace_url


def _board_context(request):
    require_order_permission(request.user, "view_order")
    return {
        "rows": list(board_rows(request.user)),
        "can_open": can_operate(request.user, "create_order"),
        "can_review_payments": can_operate(request.user, "void_settled_payment"),
        "missing_pin": not request.user.has_pin,
        "can_configure_own_pin": can_manage_users(request.user),
    }


def _order_for_view(request, order_id, codename="view_order"):
    require_order_permission(request.user, "view_order")
    order = get_object_or_404(Order.objects.select_related("table"), pk=order_id)
    require_order_permission(request.user, "view_order", order)
    if codename != "view_order":
        require_order_permission(request.user, codename, order)
    return order


def _order_context(request, order, form=None):
    items = list(order.items.select_related("kitchen_ticket"))
    balance = payment_balance(order)
    can_transition = (
        order.status in {OrderStatus.OPEN, OrderStatus.CLOSED}
        and order.payment_status in {PaymentStatus.UNPAID, PaymentStatus.PARTIAL}
        and not balance["reconciliation"]
    )
    amounts_editable = can_transition and not balance["reserved"] and not balance["paid"]
    open_for_capture = amounts_editable and order.status == OrderStatus.OPEN and order.table.is_active
    ready_for_payment = not any(item.status == ItemStatus.PENDING for item in items)
    can_pay = can_transition and ready_for_payment and can_operate(request.user, "record_payment", order)
    return {
        "order": order,
        "items": items,
        "has_drafts": any(item.is_unissued for item in items),
        "total": balance["total"],
        "balance": balance,
        "can_print_account": can_print_paid_account(order, balance),
        "payments": order.payments.prefetch_related("allocations__order_item"),
        "can_pay": can_pay,
        "can_close": can_transition and ready_for_payment and order.status == OrderStatus.OPEN and can_operate(request.user, "close_order", order),
        "can_reopen": can_transition and order.status == OrderStatus.CLOSED and can_operate(request.user, "reopen_order", order),
        "can_cancel_order": can_transition and order.payment_status == PaymentStatus.UNPAID and can_operate(request.user, "cancel_order", order),
        "can_cancel_pending": can_operate(request.user, "cancel_pending_payment", order),
        "can_void_settled": can_operate(request.user, "void_settled_payment", order),
        "tickets": order.tickets.all(),
        "add_form": form if form is not None else OrderItemForm(),
        "can_capture": open_for_capture and can_operate(request.user, "manage_pending_items", order),
        "can_emit": open_for_capture and can_operate(request.user, "emit_ticket", order),
        "can_deliver": order.status != OrderStatus.CANCELLED and can_operate(request.user, "mark_delivered", order),
        "can_cancel": (
            amounts_editable and can_operate(request.user, "cancel_sent_item", order)
        ),
        "emission_key": uuid4(),
    }


def _form_errors(form, exc):
    if hasattr(exc, "error_dict"):
        for field, errors in exc.error_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, exc)


def _capture_fields(form):
    return {
        "product_id": form.cleaned_data["product"].pk,
        "quantity": form.cleaned_data["quantity"],
        "notes": form.cleaned_data["notes"],
    }


@never_cache
@login_required
@require_GET
def board_view(request: HttpRequest) -> HttpResponse:
    return render_workspace(request, refresh=request.GET.get("refresh") == "1")


@never_cache
@login_required
@require_GET
def board_rows_view(request: HttpRequest) -> HttpResponse:
    return render(request, "orders/board_rows.html", _board_context(request))


@never_cache
@login_required
@require_POST
def open_view(request: HttpRequest, table_id: int) -> HttpResponse:
    try:
        order = open_order(actor=request.user, table_id=table_id)
    except Table.DoesNotExist as exc:
        raise Http404("No se encontró la mesa.") from exc
    except ValidationError as exc:
        if workspace_tab(request):
            return render_workspace(request, error=" ".join(exc.messages), status=409)
        messages.error(request, " ".join(exc.messages))
        return redirect("orders:board")
    if workspace_tab(request):
        return redirect(workspace_url("products", order=order.pk))
    return redirect("orders:detail", order_id=order.pk)


@never_cache
@login_required
@require_GET
def detail_view(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id)
    return render(request, "orders/detail.html", _order_context(request, order))


@never_cache
@login_required
@require_POST
def add_item_view(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id, "manage_pending_items")
    form = OrderItemForm(request.POST)
    htmx = request.headers.get("HX-Request") == "true"
    status = 200
    if form.is_valid():
        try:
            add_order_item(actor=request.user, order_id=order_id, **_capture_fields(form))
        except Order.DoesNotExist as exc:
            raise Http404("No se encontró la orden.") from exc
        except ValidationError as exc:
            _form_errors(form, exc)
            if getattr(exc, "code", None) == "conflict":
                status = 409
        else:
            if not htmx:
                return redirect("orders:detail", order_id=order_id)
            form = OrderItemForm()

    order.refresh_from_db()
    template = "orders/order_panel.html" if htmx else "orders/detail.html"
    return render(request, template, _order_context(request, order, form), status=status)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def edit_item_view(request: HttpRequest, order_id: int, item_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id, "manage_pending_items")
    item = get_object_or_404(OrderItem, order=order, pk=item_id)
    if not item.is_unissued or order.status != OrderStatus.OPEN or not order.table.is_active:
        return render(request, "orders/conflict.html", {"order": order, "error": "Esta entrada ya no admite edición."}, status=409)

    form = OrderItemEditForm(request.POST if request.method == "POST" else None, item=item)
    status = 200
    if form.is_valid():
        try:
            update_pending_item(
                actor=request.user, order_id=order_id, item_id=item_id,
                expected_updated_at=form.cleaned_data["expected_updated_at"], **_capture_fields(form),
            )
        except (Order.DoesNotExist, OrderItem.DoesNotExist) as exc:
            raise Http404("No se encontró la entrada.") from exc
        except ValidationError as exc:
            _form_errors(form, exc)
            if getattr(exc, "code", None) == "conflict":
                status = 409
        else:
            return redirect("orders:detail", order_id=order_id)
    return render(request, "orders/edit_item.html", {"form": form, "order": order}, status=status)


def _order_error(request, order, exc):
    if workspace_tab(request):
        order.refresh_from_db()
        return render_workspace(request, order=order, error=" ".join(exc.messages), status=409, show_panel=True)
    if getattr(exc, "code", None) == "conflict":
        return render(request, "orders/conflict.html", {"order": order, "error": " ".join(exc.messages)}, status=409)
    messages.error(request, " ".join(exc.messages))
    return redirect("orders:detail", order_id=order.pk)


@never_cache
@login_required
@require_POST
def remove_item_view(request: HttpRequest, order_id: int, item_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id, "manage_pending_items")
    form = OrderItemVersionForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("La versión de la entrada no es válida.")
    try:
        remove_pending_item(actor=request.user, order_id=order_id, item_id=item_id, **form.cleaned_data)
    except (Order.DoesNotExist, OrderItem.DoesNotExist) as exc:
        raise Http404("No se encontró la entrada.") from exc
    except ValidationError as exc:
        return _order_error(request, order, exc)
    return redirect("orders:detail", order_id=order_id)


@never_cache
@login_required
@require_POST
def emit_ticket_view(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id, "emit_ticket")
    form = EmitTicketForm(request.POST)
    if not form.is_valid():
        return _order_error(request, order, ValidationError("Selecciona entradas nuevas para emitir la comanda."))
    versions = None
    if workspace_tab(request):
        try:
            versions = {pk: parse_datetime(request.POST.get(f"version_{pk}", "")) for pk in form.cleaned_data["item_ids"]}
        except ValueError:
            return _order_error(request, order, ValidationError("La selección cambió. Revisa las entradas."))
    try:
        ticket = emit_kitchen_ticket(actor=request.user, order_id=order_id, expected_versions=versions, **form.cleaned_data)
    except Order.DoesNotExist as exc:
        raise Http404("No se encontró la orden.") from exc
    except ValidationError as exc:
        return _order_error(request, order, exc)
    return return_to_order(request, order, ticket=ticket.pk)


def _ticket_for_view(request, ticket_id):
    require_order_permission(request.user, "view_order")
    ticket = get_object_or_404(KitchenTicket.objects.select_related("order", "emitted_by"), pk=ticket_id)
    require_order_permission(request.user, "view_order", ticket.order)
    return ticket


@never_cache
@login_required
@require_GET
def ticket_print_view(request: HttpRequest, ticket_id: int) -> HttpResponse:
    ticket = _ticket_for_view(request, ticket_id)
    return render(request, "orders/ticket_print.html", _ticket_context(request, ticket))


def _ticket_context(request, ticket):
    printed = ticket.print_status == PrintStatus.PRINTED
    items = list(ticket.items.filter(order=ticket.order))
    contains_cancellation = ticket.order.status == OrderStatus.CANCELLED or any(item.status == ItemStatus.CANCELLED for item in items)
    wants_reprint = printed and request.GET.get("reprint") == "1"
    if wants_reprint:
        require_order_permission(request.user, "reprint_ticket", ticket.order)
    reprint = wants_reprint and not contains_cancellation
    can_reprint = not contains_cancellation and can_operate(request.user, "reprint_ticket", ticket.order)
    width = "58" if request.GET.get("width") == "58" else "80"
    return {
        "ticket": ticket,
        "items": items,
        "contains_cancellation": contains_cancellation,
        "width": width,
        "is_reprint": reprint,
        "can_reprint": can_reprint,
        "can_print": not contains_cancellation and (reprint or (not printed and can_operate(request.user, "record_ticket_print", ticket.order))),
        "attempt_key": uuid4(),
    }


@never_cache
@login_required
@require_POST
def print_result_view(request: HttpRequest, ticket_id: int) -> HttpResponse:
    ticket = _ticket_for_view(request, ticket_id)
    form = RecordPrintForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("El resultado de impresión no es válido.")
    try:
        record_ticket_print(actor=request.user, order_id=ticket.order_id, ticket_id=ticket_id, **form.cleaned_data)
    except (Order.DoesNotExist, KitchenTicket.DoesNotExist) as exc:
        raise Http404("No se encontró la comanda.") from exc
    except ValidationError as exc:
        return _order_error(request, ticket.order, exc)
    messages.success(request, "Resultado de impresión registrado.")
    return return_to_order(request, ticket.order, ticket=ticket_id)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("raw_pin")
@sensitive_variables()
def cancel_item_view(request: HttpRequest, order_id: int, item_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id, "cancel_sent_item")
    item = get_object_or_404(OrderItem, order=order, pk=item_id)
    if request.method == "GET" and (not item.can_be_cancelled or order.payment_status != PaymentStatus.UNPAID):
        return _order_error(request, order, ValidationError("Esta entrada no admite el retiro.", code="conflict"))

    form = CancelItemForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            cancel_sent_order_item(actor=request.user, order_id=order_id, item_id=item_id, **form.cleaned_data)
        except (Order.DoesNotExist, OrderItem.DoesNotExist) as exc:
            raise Http404("No se encontró la entrada.") from exc
        except ValidationError as exc:
            if getattr(exc, "code", None) == "conflict":
                return _order_error(request, order, exc)
            _form_errors(form, exc)
        else:
            messages.success(request, "La entrada está cancelada.")
            return return_to_order(request, order)
    if workspace_tab(request):
        action = {"title": "Retirar entrada", "form": form, "item": item}
        return render_workspace(request, order=order, action=action)
    return render(request, "orders/cancel_item.html", {"form": form, "order": order, "item": item})


@never_cache
@login_required
@require_POST
def deliver_item_view(request: HttpRequest, order_id: int, item_id: int) -> HttpResponse:
    order = _order_for_view(request, order_id, "mark_delivered")
    try:
        mark_item_delivered(actor=request.user, order_id=order_id, item_id=item_id)
    except (Order.DoesNotExist, OrderItem.DoesNotExist) as exc:
        raise Http404("No se encontró la entrada.") from exc
    except ValidationError as exc:
        return _order_error(request, order, exc)
    messages.success(request, "La entrada está entregada.")
    return return_to_order(request, order)
