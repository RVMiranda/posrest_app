import logging
from functools import partial

from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from psycopg.errors import UniqueViolation

from .models import User

audit_logger = logging.getLogger("posrest.audit")
USERNAME_UNIQUE_CONSTRAINT = "accounts_user_username_key"

ROLE_GROUP_NAMES = {
    User.Role.ADMIN: "Administrador",
    User.Role.MANAGER: "Gerente",
    User.Role.WAITER: "Mesero",
}

MANAGE_STAFF_USERS = ("accounts", "user", "manage_staff_users")
ASSIGN_ADMIN_ROLE = ("accounts", "user", "assign_admin_role")
VIEW_AUDIT_LOG = ("audit", "auditevent", "view_audit_log")
VIEW_TABLE = ("tables", "table", "view_table")
MANAGE_TABLES = ("tables", "table", "manage_tables")
VIEW_MENU = ("menu", "product", "view_menu")
MANAGE_MENU = ("menu", "product", "manage_menu")
TOGGLE_AVAILABILITY = ("menu", "product", "toggle_availability")
ORDER_PERMISSIONS = tuple(
    ("orders", "order", codename)
    for codename in (
        "view_order", "create_order", "manage_pending_items", "emit_ticket",
        "record_ticket_print", "reprint_ticket", "mark_delivered", "close_order",
        "record_payment", "cancel_order", "cancel_pending_payment", "cancel_sent_item",
    )
)
REOPEN_ORDER = ("orders", "order", "reopen_order")
VOID_SETTLED_PAYMENT = ("orders", "order", "void_settled_payment")

ROLE_PERMISSIONS = {
    User.Role.ADMIN: (
        MANAGE_STAFF_USERS, ASSIGN_ADMIN_ROLE, VIEW_AUDIT_LOG, VIEW_TABLE, MANAGE_TABLES,
        VIEW_MENU, MANAGE_MENU, TOGGLE_AVAILABILITY, *ORDER_PERMISSIONS, REOPEN_ORDER,
    ),
    User.Role.MANAGER: (
        MANAGE_STAFF_USERS, VIEW_AUDIT_LOG, VIEW_TABLE, MANAGE_TABLES,
        VIEW_MENU, MANAGE_MENU, TOGGLE_AVAILABILITY, *ORDER_PERMISSIONS, REOPEN_ORDER, VOID_SETTLED_PAYMENT,
    ),
    User.Role.WAITER: (VIEW_TABLE, VIEW_MENU, *ORDER_PERMISSIONS),
}


@transaction.atomic
def sync_role_groups_and_permissions() -> dict[str, Group]:
    required = {reference for references in ROLE_PERMISSIONS.values() for reference in references}
    candidates = Permission.objects.filter(
        content_type__app_label__in={app_label for app_label, _, _ in required},
        codename__in={codename for _, _, codename in required},
    ).values_list("content_type__app_label", "content_type__model", "codename", "pk")
    by_reference = {
        (app_label, model, codename): pk for app_label, model, codename, pk in candidates
    }
    missing = required - by_reference.keys()
    if missing:
        references = ", ".join(".".join(reference) for reference in sorted(missing))
        raise ImproperlyConfigured(f"Ejecuta migrate antes de sincronizar los roles. Faltan permisos: {references}")

    groups: dict[str, Group] = {}
    for role, group_name in ROLE_GROUP_NAMES.items():
        group, _ = Group.objects.select_for_update().get_or_create(name=group_name)
        group.permissions.set([by_reference[reference] for reference in ROLE_PERMISSIONS[role]])
        groups[role] = group
    return groups


def _assign_role_group(user: User, role: str) -> None:
    groups = sync_role_groups_and_permissions()
    role_group_names = list(ROLE_GROUP_NAMES.values())
    user.groups.remove(*user.groups.filter(name__in=role_group_names))
    user.groups.add(groups[role])


def can_manage_users(actor: User) -> bool:
    return bool(
        actor.is_authenticated
        and actor.is_active
        and (
            actor.is_admin_role
            or (actor.role == User.Role.MANAGER and actor.has_perm("accounts.manage_staff_users"))
        )
    )


def can_change_user_roles(actor: User | None) -> bool:
    return bool(
        actor
        and actor.is_authenticated
        and actor.is_active
        and actor.is_admin_role
        and actor.has_perm("accounts.assign_admin_role")
    )


def _require_user_manager(actor: User) -> None:
    if not actor or not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("Se requiere un usuario autenticado y activo.")
    if not can_manage_users(actor):
        audit_logger.warning(
            "user_management_denied actor=%s role=%s",
            actor.username,
            actor.role,
        )
        raise PermissionDenied("No tienes permiso para administrar usuarios.")


def require_user_role_manager(actor: User, *, action: str) -> None:
    if not can_change_user_roles(actor):
        audit_logger.warning(
            "admin_privilege_escalation_blocked actor=%s role=%s action=%s",
            getattr(actor, "username", ""),
            getattr(actor, "role", ""),
            action,
        )
        raise PermissionDenied("Solo un administrador autorizado puede administrar roles de usuario.")


@transaction.atomic
def create_managed_user(
    *,
    actor: User,
    username: str,
    password: str,
    role: str,
    first_name: str = "",
    last_name: str = "",
    email: str = "",
    raw_pin: str = "",
) -> User:
    _require_user_manager(actor)

    if role not in User.Role.values:
        raise ValidationError("Rol de usuario inválido.")

    if role == User.Role.ADMIN:
        require_user_role_manager(actor, action="create_admin")

    user = User(
        username=username.strip(),
        first_name=first_name.strip(),
        last_name=last_name.strip(),
        email=email.strip(),
        role=role,
        is_staff=(role == User.Role.ADMIN),
        is_superuser=False,
    )
    validate_password(password, user=user)
    user.set_password(password)
    if raw_pin:
        user.set_pin(raw_pin)
    user.full_clean()
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError as exc:
        cause = exc.__cause__
        if (
            isinstance(cause, UniqueViolation)
            and cause.diag.table_name == User._meta.db_table
            and cause.diag.constraint_name == USERNAME_UNIQUE_CONSTRAINT
        ):
            raise ValidationError("Ya existe un usuario con ese nombre.", code="unique") from exc
        raise
    _assign_role_group(user, role)

    transaction.on_commit(
        partial(
            audit_logger.info,
            "user_created actor=%s target=%s role=%s has_pin=%s",
            actor.username,
            user.username,
            user.role,
            user.has_pin,
        )
    )
    return user


@transaction.atomic
def deactivate_managed_user(*, actor: User, target_id: int) -> User:
    _require_user_manager(actor)

    target = User.objects.select_for_update().get(pk=target_id)
    if target.pk == actor.pk:
        raise ValidationError("No puedes desactivar tu propia cuenta.")

    if target.is_admin_role:
        require_user_role_manager(actor, action="deactivate_admin")

    if target.is_active:
        target.is_active = False
        target.save(update_fields=["is_active", "updated_at"])
        transaction.on_commit(
            partial(
                audit_logger.info,
                "user_deactivated actor=%s target=%s role=%s",
                actor.username,
                target.username,
                target.role,
            )
        )
    return target


@transaction.atomic
def change_user_role(*, actor: User, target_id: int, new_role: str) -> User:
    require_user_role_manager(actor, action="change_user_role")

    if new_role not in User.Role.values:
        raise ValidationError("Rol de usuario inválido.")

    target = User.objects.select_for_update().get(pk=target_id)
    old_role = target.role
    if old_role == new_role:
        return target
    if target.pk == actor.pk or target.is_superuser:
        raise ValidationError("El rol de esta cuenta no se puede cambiar.")

    target.role = new_role
    target.is_staff = new_role == User.Role.ADMIN
    target.full_clean()
    target.save(update_fields=["role", "is_staff", "updated_at"])
    _assign_role_group(target, new_role)

    transaction.on_commit(
        partial(
            audit_logger.info,
            "user_role_changed actor=%s target=%s old_role=%s new_role=%s",
            actor.username,
            target.username,
            old_role,
            new_role,
        )
    )
    return target
