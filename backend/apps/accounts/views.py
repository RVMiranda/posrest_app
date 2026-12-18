import logging

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import ManagedUserCreateForm, ManagedUserEditForm, PosRestLoginForm
from .models import User
from .services import (
    can_change_target_role,
    can_change_user_roles,
    can_edit_user,
    can_manage_users,
    create_managed_user,
    deactivate_managed_user,
    reactivate_managed_user,
    require_can_edit_user,
    require_user_role_manager,
    update_managed_user,
)

audit_logger = logging.getLogger("posrest.audit")


class PosRestLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = PosRestLoginForm
    redirect_authenticated_user = True

    def get_success_url(self):
        if self.request.user.role == User.Role.WAITER:
            redirect_to = self.get_redirect_url()
            if redirect_to and redirect_to != reverse("accounts:dashboard"):
                return redirect_to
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


@never_cache
@login_required
@sensitive_post_parameters("password", "raw_pin")
@sensitive_variables()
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
    user_rows = [
        {
            "account": item,
            "can_edit": can_edit_user(request.user, item),
            "can_toggle_active": item.pk != request.user.pk and (request.user.is_admin_role or not item.is_admin_role),
        }
        for item in users
    ]
    return render(
        request,
        "accounts/user_list.html",
        {
            "users": users,
            "user_rows": user_rows,
            "form": form,
        },
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("new_password", "confirm_password", "raw_pin")
@sensitive_variables()
def user_edit_view(request: HttpRequest, user_id: int) -> HttpResponse:
    _ensure_can_manage_users(request.user)
    target = get_object_or_404(User, pk=user_id)
    require_can_edit_user(request.user, target, action="edit_admin")
    allow_role_change = can_change_target_role(request.user, target)

    if request.method == "POST" and not allow_role_change:
        posted_role = request.POST.get("role")
        if posted_role is not None and posted_role != target.role and not can_change_user_roles(request.user):
            require_user_role_manager(request.user, action="change_user_role")

    form = ManagedUserEditForm(
        request.POST if request.method == "POST" else None,
        target=target,
        allow_role_change=allow_role_change,
        initial={
            "username": target.username,
            "first_name": target.first_name,
            "last_name": target.last_name,
            "email": target.email,
            "role": target.role,
        },
    )
    if form.is_valid():
        requested_role = (
            form.cleaned_data["role"]
            if allow_role_change
            else request.POST.get("role")
            if "role" in request.POST and request.POST.get("role") != target.role
            else None
        )
        try:
            target, password_changed = update_managed_user(
                actor=request.user,
                target_id=user_id,
                username=form.cleaned_data["username"],
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
                email=form.cleaned_data["email"],
                role=requested_role,
                new_password=form.cleaned_data["new_password"],
                raw_pin=form.cleaned_data["raw_pin"],
                clear_pin=form.cleaned_data.get("clear_pin", False),
            )
        except User.DoesNotExist as exc:
            raise Http404("No se encontró al usuario.") from exc
        except ValidationError as exc:
            for error in exc.messages:
                form.add_error(None, error)
        else:
            if password_changed and target.pk == request.user.pk:
                update_session_auth_hash(request, target)
            messages.success(request, f"Usuario '{target.username}' actualizado correctamente.")
            return redirect("accounts:user_list")

    return render(request, "accounts/user_edit.html", {"target": target, "form": form})


@never_cache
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


@never_cache
@login_required
@require_POST
def user_reactivate_view(request: HttpRequest, user_id: int) -> HttpResponse:
    _ensure_can_manage_users(request.user)
    try:
        target = reactivate_managed_user(actor=request.user, target_id=user_id)
    except User.DoesNotExist as exc:
        raise Http404("No se encontró al usuario.") from exc
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Usuario '{target.username}' reactivado.")
    return redirect("accounts:user_list")
