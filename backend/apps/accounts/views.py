import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import ManagedUserCreateForm, ManagedUserRoleForm, PosRestLoginForm
from .models import User
from .services import (
    can_change_user_roles,
    can_manage_users,
    change_user_role,
    create_managed_user,
    deactivate_managed_user,
    require_user_role_manager,
)

audit_logger = logging.getLogger("posrest.audit")


class PosRestLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = PosRestLoginForm
    redirect_authenticated_user = True

    def get_success_url(self):
        if self.request.user.role == User.Role.WAITER:
            return reverse("orders:board")
        return super().get_success_url()

    def form_valid(self, form):
        response = super().form_valid(form)
        audit_logger.info("user_login user=%s role=%s", self.request.user.username, self.request.user.role)
        return response


class PosRestLogoutView(LogoutView):
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            audit_logger.info("user_logout user=%s", request.user.username)
        return super().post(request, *args, **kwargs)


@login_required
@require_GET
def dashboard_view(request: HttpRequest) -> HttpResponse:
    if request.user.role == User.Role.WAITER:
        return redirect("orders:board")
    return render(
        request,
        "accounts/dashboard.html",
        {
            "can_manage_users": can_manage_users(request.user),
        },
    )


def _ensure_can_manage_users(user: User) -> None:
    if not can_manage_users(user):
        raise PermissionDenied("No tienes permiso para administrar usuarios.")


@login_required
def user_list_view(request: HttpRequest) -> HttpResponse:
    _ensure_can_manage_users(request.user)
    form = ManagedUserCreateForm(actor=request.user)

    if request.method == "POST":
        form = ManagedUserCreateForm(request.POST, actor=request.user)
        if request.POST.get("role") == User.Role.ADMIN:
            require_user_role_manager(request.user, action="create_admin")

        if form.is_valid():
            try:
                user = create_managed_user(
                    actor=request.user,
                    username=form.cleaned_data["username"],
                    password=form.cleaned_data["password"],
                    role=form.cleaned_data["role"],
                    first_name=form.cleaned_data["first_name"],
                    last_name=form.cleaned_data["last_name"],
                    email=form.cleaned_data["email"],
                    raw_pin=form.cleaned_data["raw_pin"],
                )
            except ValidationError as exc:
                for error in exc.messages:
                    form.add_error(None, error)
            else:
                messages.success(request, f"Usuario '{user.username}' creado correctamente.")
                return redirect("accounts:user_list")

    users = User.objects.order_by("username")
    return render(
        request,
        "accounts/user_list.html",
        {
            "users": users,
            "form": form,
            "can_change_user_roles": can_change_user_roles(request.user),
        },
    )


@login_required
@require_POST
def user_deactivate_view(request: HttpRequest, user_id: int) -> HttpResponse:
    _ensure_can_manage_users(request.user)
    try:
        target = deactivate_managed_user(actor=request.user, target_id=user_id)
    except User.DoesNotExist as exc:
        raise Http404("No se encontró al usuario.") from exc
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Usuario '{target.username}' dado de baja.")
    return redirect("accounts:user_list")


@login_required
@require_http_methods(["GET", "POST"])
def user_change_role_view(request: HttpRequest, user_id: int) -> HttpResponse:
    require_user_role_manager(request.user, action="change_user_role")
    target = get_object_or_404(User, pk=user_id)
    form = ManagedUserRoleForm(
        request.POST if request.method == "POST" else None,
        initial={"role": target.role},
    )
    if form.is_valid():
        try:
            target = change_user_role(
                actor=request.user,
                target_id=user_id,
                new_role=form.cleaned_data["role"],
            )
        except User.DoesNotExist as exc:
            raise Http404("No se encontró al usuario.") from exc
        except ValidationError as exc:
            for error in exc.messages:
                form.add_error(None, error)
        else:
            messages.success(request, f"Rol de '{target.username}' actualizado.")
            return redirect("accounts:user_list")

    return render(request, "accounts/user_change_role.html", {"target": target, "form": form})
