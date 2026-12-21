from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.inventory.selectors import stock_by_product
from apps.menu.selectors import available_products

from .forms import OrderItemForm, OrderItemVersionForm
from .models import MAX_QUANTITY, ItemStatus, Order, OrderItem
from .selectors import daily_table_tickets
from .services import add_order_item, remove_pending_item, update_pending_item

TABS = {"tables": "Mesas", "products": "Productos", "tickets": "Comandas"}


def identifier(value):
    return int(value) if value and value.isascii() and value.isdecimal() and len(value) <= 18 else None


def workspace_tab(request):
    tab = request.GET.get("workspace")
    return tab if tab in TABS else None


def workspace_url(tab="tables", *, order=None, table=None, ticket=None, picked=None, panel=False, filters=None):
    params = {"tab": tab}
    for key, value in (("order", order), ("table", table), ("ticket", ticket), ("picked", picked)):
        if value is not None:
            params[key] = value
    if panel:
        params["panel"] = "1"
    if filters:
        params.update({key: value for key, value in filters.items() if value})
    return reverse("orders:board") + "?" + urlencode(params)


def return_to_order(request, order, *, ticket=None):
    tab = workspace_tab(request)
    if tab:
        filters = None
        if ticket:
            filters = {"width": request.GET.get("width")}
        elif tab == "products":
            filters = {"category": request.GET.get("category"), "q": request.GET.get("q")}
        return redirect(workspace_url(
            "tickets" if ticket else tab, order=order.pk, ticket=ticket, panel=True,
            filters=filters,
        ))
    if ticket:
        if request.GET.get("width") == "58":
            return redirect(reverse("orders:ticket_print", args=[ticket]) + "?width=58")
        return redirect("orders:ticket_print", ticket_id=ticket)
    return redirect("orders:detail", order_id=order.pk)


def render_workspace(
    request, *, order=None, action=None, error="", picked=None, changed=None, status=200, show_panel=False,
    refresh=False,
):
    from .views import (
        _board_context,
        _order_context,
        _order_for_view,
        _ticket_context,
        _ticket_for_view,
    )

    tab = workspace_tab(request) or request.GET.get("tab", "tables")
    if tab not in TABS:
        tab = "tables"
    order_id = identifier(request.GET.get("order"))
    if order is None and order_id is not None:
        order = _order_for_view(request, order_id)
    board = _board_context(request)
    rows = board["rows"]
    table_id = order.table_id if order else identifier(request.GET.get("table"))
    selected_table = next((row for row in rows if row[0].pk == table_id), None)
    if order is None and selected_table and selected_table[1]:
        order = _order_for_view(request, selected_table[1].pk)
    zone = request.GET.get("zone", "")[:50]
    occupancy = request.GET.get("state", "")
    category = identifier(request.GET.get("category"))
    query = request.GET.get("q", "").strip()[:120]
    ticket_id = identifier(request.GET.get("ticket"))
    preview = None
    active_order = order
    if tab == "tickets" and ticket_id:
        ticket = _ticket_for_view(request, ticket_id)
        if table_id != ticket.order.table_id:
            raise Http404
        active_order = selected_table[1] if selected_table else None
        order = ticket.order
        preview = _ticket_context(request, ticket)
    context = {
        **board, "tab": tab, "action": action, "workspace_error": error,
        "selected_table": selected_table, "table_id": table_id, "zones": sorted({row[0].zone for row in rows if row[0].zone}),
        "zone": zone, "occupancy": occupancy, "category_id": category, "query": query,
        "selected_ticket": preview,
        "show_panel": request.GET.get("panel") == "1" or bool(action) or show_panel,
        "picked": picked or identifier(request.GET.get("picked")), "changed": changed,
        "workspace_suffix": "?" + urlencode({
            "workspace": tab,
            **({"category": category or "", "q": query} if tab == "products" else {}),
        }),
    }
    if tab == "tables":
        context["rows"] = [
            row for row in rows if (not zone or row[0].zone == zone)
            and (occupancy not in {"free", "occupied"} or row[2] == (occupancy == "occupied"))
        ]
    if order:
        context.update(_order_context(request, order))
        items = context.pop("items")
        sections = (
            ("Por enviar", [item for item in items if item.is_unissued]),
            ("Por imprimir", [item for item in items if item.status == ItemStatus.PENDING and item.kitchen_ticket_id]),
            ("En preparación", [item for item in items if item.status == ItemStatus.IN_PREPARATION]),
            ("Entregadas", [item for item in items if item.status == ItemStatus.DELIVERED]),
            ("Canceladas", [item for item in items if item.status == ItemStatus.CANCELLED]),
        )
        context["item_sections"] = [(title, entries) for title, entries in sections if entries]
    if tab == "products" and refresh:
        ids = list(available_products().values_list("pk", flat=True))
        stock = stock_by_product(ids)
        context["product_statuses"] = [(pk, stock.get(pk)) for pk in ids]
    if tab == "products" and not refresh:
        products = list(available_products())
        stock = stock_by_product([product.pk for product in products])
        context["categories"] = list({product.category_id: product.category for product in products}.values())
        context["products"] = [
            (product, (category is None or product.category_id == category) and query.casefold() in product.name.casefold(),
             stock.get(product.pk))
            for product in products
        ]
        context["has_matches"] = any(matches for _, matches, _ in context["products"])
    if tab == "tickets" and (order or selected_table) and not refresh:
        day, tickets = daily_table_tickets(request.user, table_id)
        context["ticket_day"] = day
        context["ticket_page"] = Paginator(tickets, 24).get_page(request.GET.get("page"))
    context["tabs"] = [
        (key, label, workspace_url(key, order=active_order.pk if active_order else None,
                                   table=table_id if not active_order else None))
        for key, label in TABS.items()
    ]
    filters = {
        "products": {"category": category, "q": query},
        "tables": {"zone": zone, "state": occupancy},
    }.get(tab)
    selection = {"order": order.pk} if order else {"table": table_id}
    context["workspace_url"] = workspace_url(tab, **selection, filters=filters)
    context["workspace_panel_url"] = context["workspace_url"]
    if context.get("selected_ticket"):
        context["workspace_panel_url"] = workspace_url(
            tab, **selection, ticket=ticket_id,
            filters={"width": request.GET.get("width"), "reprint": request.GET.get("reprint")},
        )
    template = "orders/workspace_refresh.html" if refresh else "orders/board.html"
    return render(request, template, context, status=status)


@never_cache
@login_required
@require_POST
def workspace_item_view(request, order_id, operation, item_id=None):
    from .views import _order_for_view

    order = _order_for_view(request, order_id, "manage_pending_items")
    tab = workspace_tab(request) or "products"
    if operation == "add" and item_id is None:
        form = OrderItemForm({"product": request.POST.get("product"), "quantity": 1})
        if not form.is_valid():
            return render_workspace(request, order=order, error="El producto ya no está disponible. Revisa el catálogo.", status=409)
        try:
            item = add_order_item(actor=request.user, order_id=order.pk, product_id=form.cleaned_data["product"].pk, quantity=1, merge_draft=True)
        except ValidationError as exc:
            return render_workspace(request, order=order, error=" ".join(exc.messages), status=409)
        picked, changed = item.pk, item.pk
        message = f"Se agregó una unidad de {item.product_name_snapshot}."
    elif operation in {"increase", "decrease", "note", "remove"} and item_id is not None:
        item = order.items.filter(pk=item_id).first()
        form = OrderItemVersionForm(request.POST)
        if not item or not form.is_valid():
            return render_workspace(request, order=order, error="La entrada cambió. Revisa la orden antes de continuar.", status=409)
        version = form.cleaned_data["expected_updated_at"]
        quantity = item.quantity + {"increase": 1, "decrease": -1}.get(operation, 0)
        picked, changed = None, item.pk
        try:
            if operation == "remove":
                remove_pending_item(actor=request.user, order_id=order.pk, item_id=item.pk, expected_updated_at=version)
            elif 1 <= quantity <= MAX_QUANTITY:
                result = update_pending_item(
                    actor=request.user, order_id=order.pk, item_id=item.pk, expected_updated_at=version,
                    product_id=item.product_id, quantity=quantity, split_note=operation == "note",
                    notes=request.POST.get("notes", "") if operation == "note" else item.notes,
                )
                if result.pk != item.pk:
                    picked = result.pk
            else:
                raise ValidationError("La cantidad no es válida. Usa Quitar para retirar la última unidad.")
        except (ValidationError, Order.DoesNotExist, OrderItem.DoesNotExist) as exc:
            error = " ".join(exc.messages) if isinstance(exc, ValidationError) else "La entrada ya no está disponible."
            return render_workspace(request, order=order, error=error, status=409)
        message = f"Se actualizó la entrada de {item.product_name_snapshot}."
    else:
        raise Http404
    messages.success(request, message)
    order.refresh_from_db()
    if request.headers.get("HX-Request") == "true":
        return render_workspace(request, order=order, picked=picked, changed=changed, show_panel=operation != "add")
    return redirect(workspace_url(
        tab, order=order.pk, picked=picked, panel=operation != "add",
        filters={"category": request.GET.get("category"), "q": request.GET.get("q")} if tab == "products" else None,
    ))
