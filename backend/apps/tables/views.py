from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import TableEditForm, TableForm
from .models import Table
from .permissions import can_manage_tables, can_view_tables
from .services import create_table, deactivate_table, reactivate_table, update_table


@never_cache
@login_required
@require_GET
def table_list_view(request: HttpRequest) -> HttpResponse:
    if not can_view_tables(request.user):
        raise PermissionDenied("No tienes permiso para consultar mesas.")
    return render(
        request,
        "tables/table_list.html",
        {
            "tables": Table.objects.filter(is_active=True),
            "can_manage_tables": can_manage_tables(request.user),
        },
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def table_manage_view(request: HttpRequest) -> HttpResponse:
    if not can_manage_tables(request.user):
        raise PermissionDenied("No tienes permiso para administrar mesas.")

    form = TableForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            create_table(actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            _add_service_errors(form, exc)
        else:
            messages.success(request, "Mesa registrada.")
            return redirect("tables:manage")

    return render(request, "tables/table_manage.html", {"tables": Table.objects.all(), "form": form})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def table_edit_view(request: HttpRequest, table_id: int) -> HttpResponse:
    if not can_manage_tables(request.user):
        raise PermissionDenied("No tienes permiso para administrar mesas.")

    table = get_object_or_404(Table, pk=table_id)
    form = TableEditForm(request.POST if request.method == "POST" else None, table=table)
    status = 200
    if form.is_valid():
        try:
            update_table(actor=request.user, table_id=table_id, **form.cleaned_data)
        except Table.DoesNotExist as exc:
            raise Http404("No se encontró la mesa.") from exc
        except ValidationError as exc:
            _add_service_errors(form, exc)
            if getattr(exc, "code", None) == "stale":
                status = 409
        else:
            messages.success(request, "Mesa guardada.")
            return redirect("tables:manage")

    return render(request, "tables/table_edit.html", {"form": form, "table_id": table_id}, status=status)


@never_cache
@login_required
@require_POST
def table_state_view(request: HttpRequest, table_id: int, *, active: bool) -> HttpResponse:
    set_state = reactivate_table if active else deactivate_table
    try:
        set_state(actor=request.user, table_id=table_id)
    except Table.DoesNotExist as exc:
        raise Http404("No se encontró la mesa.") from exc
    messages.success(request, "La mesa está activa." if active else "La mesa está dada de baja.")
    return redirect("tables:manage")


def _add_service_errors(form: TableForm, error: ValidationError) -> None:
    if hasattr(error, "error_dict"):
        for field, errors in error.error_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, error)
