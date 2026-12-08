from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import AvailabilityForm, CategoryEditForm, CategoryForm, ProductEditForm, ProductForm
from .models import Category, Product
from .permissions import can_manage_menu, can_toggle_availability, can_view_menu
from .selectors import available_products
from .services import (
    create_category,
    create_product,
    set_category_active,
    set_product_active,
    set_product_availability,
    update_category,
    update_product,
)


def _require_manager(request: HttpRequest) -> None:
    if not can_manage_menu(request.user):
        raise PermissionDenied("No tienes permiso para administrar el menú.")


def _add_service_errors(form, error: ValidationError) -> int:
    if hasattr(error, "error_dict"):
        for field, errors in error.error_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, error)
    return 409 if getattr(error, "code", None) == "stale" else 200


@never_cache
@login_required
@require_GET
def menu_list_view(request: HttpRequest) -> HttpResponse:
    if not can_view_menu(request.user):
        raise PermissionDenied("No tienes permiso para consultar el menú.")
    return render(
        request, "menu/menu_list.html",
        {"products": available_products(), "can_manage_menu": can_manage_menu(request.user)},
    )


@never_cache
@login_required
@require_GET
def menu_manage_view(request: HttpRequest) -> HttpResponse:
    _require_manager(request)
    categories = list(Category.objects.all())
    return render(
        request, "menu/menu_manage.html",
        {
            "categories": categories,
            "has_active_categories": any(category.is_active for category in categories),
            "products": Product.objects.select_related("category"),
            "can_toggle_availability": can_toggle_availability(request.user),
        },
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def category_form_view(request: HttpRequest, category_id: int | None = None) -> HttpResponse:
    _require_manager(request)
    data = request.POST if request.method == "POST" else None
    category = get_object_or_404(Category, pk=category_id) if category_id is not None else None
    form = CategoryEditForm(data, category=category) if category else CategoryForm(data)
    status = 200
    if form.is_valid():
        try:
            if category:
                update_category(actor=request.user, category_id=category.pk, **form.cleaned_data)
            else:
                create_category(actor=request.user, **form.cleaned_data)
        except Category.DoesNotExist as exc:
            raise Http404("No se encontró la categoría.") from exc
        except ValidationError as exc:
            status = _add_service_errors(form, exc)
        else:
            messages.success(request, "Categoría guardada." if category else "Categoría registrada.")
            return redirect("menu:manage")

    title = "Editar categoría" if category else "Registrar categoría"
    return render(request, "menu/catalog_form.html", {"form": form, "title": title}, status=status)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def product_form_view(request: HttpRequest, product_id: int | None = None) -> HttpResponse:
    _require_manager(request)
    data = request.POST if request.method == "POST" else None
    product = get_object_or_404(Product, pk=product_id) if product_id is not None else None
    form = ProductEditForm(data, product=product) if product else ProductForm(data)
    status = 200
    if form.is_valid():
        fields = form.cleaned_data.copy()
        fields["category_id"] = fields.pop("category").pk
        try:
            if product:
                update_product(actor=request.user, product_id=product.pk, **fields)
            else:
                create_product(actor=request.user, **fields)
        except Product.DoesNotExist as exc:
            raise Http404("No se encontró el producto.") from exc
        except ValidationError as exc:
            status = _add_service_errors(form, exc)
        else:
            messages.success(request, "Producto guardado." if product else "Producto registrado.")
            return redirect("menu:manage")

    title = "Editar producto" if product else "Registrar producto"
    return render(request, "menu/catalog_form.html", {"form": form, "title": title}, status=status)


@never_cache
@login_required
@require_POST
def category_state_view(request: HttpRequest, category_id: int, *, is_active: bool) -> HttpResponse:
    try:
        set_category_active(actor=request.user, category_id=category_id, is_active=is_active)
    except Category.DoesNotExist as exc:
        raise Http404("No se encontró la categoría.") from exc
    messages.success(request, "La categoría está activa." if is_active else "La categoría está dada de baja.")
    return redirect("menu:manage")


@never_cache
@login_required
@require_POST
def product_state_view(request: HttpRequest, product_id: int, *, is_active: bool) -> HttpResponse:
    try:
        set_product_active(actor=request.user, product_id=product_id, is_active=is_active)
    except Product.DoesNotExist as exc:
        raise Http404("No se encontró el producto.") from exc
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "El producto está activo." if is_active else "El producto está dado de baja.")
    return redirect("menu:manage")


@never_cache
@login_required
@require_POST
def product_availability_view(request: HttpRequest, product_id: int) -> HttpResponse:
    if not can_toggle_availability(request.user):
        raise PermissionDenied("No tienes permiso para cambiar la disponibilidad.")
    form = AvailabilityForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Selecciona un estado de disponibilidad válido.")

    error = None
    try:
        set_product_availability(
            actor=request.user, product_id=product_id, is_available=form.cleaned_data["is_available"],
        )
    except Product.DoesNotExist as exc:
        raise Http404("No se encontró el producto.") from exc
    except ValidationError as exc:
        error = " ".join(exc.messages)

    if request.headers.get("HX-Request") == "true":
        product = get_object_or_404(Product.objects.select_related("category"), pk=product_id)
        return render(
            request, "menu/product_availability.html",
            {"product": product, "can_toggle_availability": True, "availability_error": error},
        )

    if error:
        messages.error(request, error)
    else:
        messages.success(request, "Disponibilidad guardada.")
    return redirect("menu:manage" if can_manage_menu(request.user) else "menu:list")
