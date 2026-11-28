import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .forms import ManagedUserCreateForm, PosRestLoginForm
from .models import User
from .services import create_managed_user, deactivate_managed_user

audit_logger = logging.getLogger("posrest.audit")


class PosRestLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = PosRestLoginForm
    redirect_authenticated_user = True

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
    can_manage_users = request.user.is_admin_role or request.user.has_perm("accounts.manage_staff_users")
    return render(
        request,
        "accounts/dashboard.html",
        {
            "can_manage_users": can_manage_users,
        },
    )


def _ensure_can_manage_users(user: User) -> None:
    if not (user.is_admin_role or user.has_perm("accounts.manage_staff_users")):
        raise PermissionDenied("No tienes permiso para administrar usuarios.")


@login_required
def user_list_view(request: HttpRequest) -> HttpResponse:
    _ensure_can_manage_users(request.user)
    form = ManagedUserCreateForm(actor=request.user)

    if request.method == "POST":
        form = ManagedUserCreateForm(request.POST, actor=request.user)
        # Allow service-layer validation even if a raw POST attempts an unauthorized role
        requested_role = request.POST.get("role", "")
        if requested_role == User.Role.ADMIN and not request.user.is_admin_role:
            create_managed_user(
                actor=request.user,
                username=request.POST.get("username", ""),
                password=request.POST.get("password", ""),
                role=requested_role,
            )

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
        },
    )


@login_required
@require_POST
def user_deactivate_view(request: HttpRequest, user_id: int) -> HttpResponse:
    _ensure_can_manage_users(request.user)
    target = get_object_or_404(User, pk=user_id)
    try:
        deactivate_managed_user(actor=request.user, target_id=target.pk)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Usuario '{target.username}' dado de baja.")
    return redirect("accounts:user_list")
