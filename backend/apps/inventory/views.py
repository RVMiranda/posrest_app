from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import CatalogStateForm, InventoryFilterForm, ItemForm, MovementForm, SupplierForm
from .models import InventoryBalance, InventoryItem, MovementType, Supplier
from .services import (
    can_access,
    record_movement,
    require_access,
    save_item,
    save_supplier,
    set_catalog_active,
)

LOW = Q(balance__stock_quantity__gt=0, balance__stock_quantity__lte=F("min_stock_threshold"))
EMPTY = Q(balance__stock_quantity=0)
ACTIVE = Q(is_active=True)
MOVEMENT_LABELS = {
    MovementType.ENTRY: "Registrar entrada",
    MovementType.WASTE: "Registrar merma",
    MovementType.ADJUSTMENT: "Ajustar existencia",
}


def _form_error(form, error):
    if hasattr(error, "error_dict"):
        for field, messages in error.error_dict.items():
            form.add_error(field if field in form.fields else None, messages)
    else:
        form.add_error(None, error)
    return 409 if getattr(error, "code", None) == "conflict" else 200


@never_cache
@login_required
@require_GET
def index(request):
    require_access(request.user, "view_inventory")
    form = InventoryFilterForm(request.GET)
    items = InventoryItem.objects.select_related("supplier", "balance")
    totals = InventoryItem.objects.aggregate(
        active=Count("pk", filter=ACTIVE),
        low=Count("pk", filter=ACTIVE & LOW),
        empty=Count("pk", filter=ACTIVE & EMPTY),
    )
    form.is_valid()
    filters = form.cleaned_data
    if query := filters.get("q"):
        items = items.filter(Q(code__icontains=query) | Q(name__icontains=query))
    if item_type := filters.get("item_type"):
        items = items.filter(item_type=item_type)
    if supplier := filters.get("supplier"):
        items = items.filter(supplier=supplier)
    items = items.filter({"low": ACTIVE & LOW, "empty": ACTIVE & EMPTY, "inactive": ~ACTIVE}.get(filters.get("stock"), Q()))
    return render(request, "inventory/index.html", {
        "form": form, "totals": totals, "page": Paginator(items, 25).get_page(request.GET.get("page")),
        "can_manage": can_access(request.user, "manage_inventory"),
        "can_record_waste": can_access(request.user, "record_waste"),
    })


@never_cache
@login_required
@require_GET
def suppliers(request):
    require_access(request.user, "view_inventory")
    return render(request, "inventory/suppliers.html", {
        "page": Paginator(Supplier.objects.all(), 25).get_page(request.GET.get("page")),
        "can_manage": can_access(request.user, "manage_inventory"),
    })


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def edit_catalog(request, kind, pk=None):
    require_access(request.user, "manage_inventory")
    is_item = kind == "item"
    model = InventoryItem if is_item else Supplier
    form_class = ItemForm if is_item else SupplierForm
    instance = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(request.POST if request.method == "POST" else None, instance=instance)
    back = "inventory:index" if is_item else "inventory:suppliers"
    status = 200
    if form.is_bound and form.is_valid():
        fields = form.cleaned_data.copy()
        try:
            if is_item:
                supplier = fields.pop("supplier")
                save_item(actor=request.user, item_id=pk, supplier_id=supplier.pk if supplier else None, **fields)
            else:
                save_supplier(actor=request.user, supplier_id=pk, **fields)
        except model.DoesNotExist as exc:
            raise Http404 from exc
        except ValidationError as exc:
            status = _form_error(form, exc)
        else:
            messages.success(request, "Registro guardado.")
            return redirect(back)
    return render(request, "inventory/form.html", {
        "form": form, "back": back, "title": "Artículo de inventario" if is_item else "Proveedor",
    }, status=status)


@never_cache
@login_required
@require_POST
def change_state(request, kind, pk):
    require_access(request.user, "manage_inventory")
    model = InventoryItem if kind == "item" else Supplier
    back = "inventory:index" if kind == "item" else "inventory:suppliers"
    instance = get_object_or_404(model, pk=pk)
    form = CatalogStateForm(request.POST)
    if form.is_valid() and request.POST.get("state") in {"active", "inactive"}:
        try:
            set_catalog_active(
                actor=request.user, model=model, pk=pk, is_active=request.POST["state"] == "active", **form.cleaned_data,
            )
        except model.DoesNotExist as exc:
            raise Http404 from exc
        except ValidationError as exc:
            return render(request, "inventory/form.html", {
                "error": exc.messages[0], "title": str(instance), "back": back,
            }, status=409)
        messages.success(request, "Estado actualizado.")
        return redirect(back)
    return render(request, "inventory/form.html", {
        "error": "Revisa el estado y vuelve a intentarlo.", "title": str(instance), "back": back,
    }, status=400)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("raw_pin")
@sensitive_variables()
def movement(request, pk, kind):
    if kind not in MOVEMENT_LABELS:
        raise Http404
    require_access(request.user, "manage_inventory" if kind == MovementType.ENTRY else "record_waste")
    item = get_object_or_404(InventoryItem.objects.select_related("balance"), pk=pk)
    form = MovementForm(request.POST if request.method == "POST" else None, item=item, kind=kind)
    status = 200
    if form.is_bound and form.is_valid():
        try:
            record_movement(actor=request.user, item_id=item.pk, kind=kind, **form.cleaned_data)
        except (InventoryItem.DoesNotExist, InventoryBalance.DoesNotExist) as exc:
            raise Http404 from exc
        except ValidationError as exc:
            status = _form_error(form, exc)
            item.balance.refresh_from_db()
        else:
            messages.success(request, "Movimiento registrado.")
            return redirect("inventory:kardex", pk=pk)
    return render(request, "inventory/form.html", {
        "form": form, "back": "inventory:index", "title": MOVEMENT_LABELS[kind], "item": item,
    }, status=status)


@never_cache
@login_required
@require_GET
def kardex(request, pk):
    require_access(request.user, "view_inventory")
    item = get_object_or_404(InventoryItem.objects.select_related("balance"), pk=pk)
    return render(request, "inventory/kardex.html", {
        "item": item, "page": Paginator(item.movements.select_related("actor"), 25).get_page(request.GET.get("page")),
    })
