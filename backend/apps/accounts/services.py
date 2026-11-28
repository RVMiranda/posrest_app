import logging

from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .models import User

audit_logger = logging.getLogger("posrest.audit")

ROLE_GROUP_NAMES = {
    User.Role.ADMIN: "Administrador",
    User.Role.MANAGER: "Gerente",
    User.Role.WAITER: "Mesero",
}

ROLE_PERMISSIONS = {
    User.Role.ADMIN: ["manage_staff_users", "assign_admin_role"],
    User.Role.MANAGER: ["manage_staff_users"],
    User.Role.WAITER: [],
}


def sync_role_groups_and_permissions() -> dict[str, Group]:
    groups: dict[str, Group] = {}
    for role, group_name in ROLE_GROUP_NAMES.items():
        group, _ = Group.objects.get_or_create(name=group_name)
        codenames = ROLE_PERMISSIONS[role]
        perms = Permission.objects.filter(
            content_type__app_label="accounts",
            codename__in=codenames,
        )
        group.permissions.set(perms)
        groups[role] = group
    return groups


def _assign_role_group(user: User, role: str) -> None:
    groups = sync_role_groups_and_permissions()
    role_group_names = list(ROLE_GROUP_NAMES.values())
    user.groups.remove(*user.groups.filter(name__in=role_group_names))
    user.groups.add(groups[role])


def _require_user_manager(actor: User) -> None:
    if not actor or not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("Se requiere un usuario autenticado y activo.")
    if not (actor.is_admin_role or actor.has_perm("accounts.manage_staff_users")):
        audit_logger.warning(
            "user_management_denied actor=%s role=%s",
            actor.username,
            actor.role,
        )
        raise PermissionDenied("No tienes permiso para administrar usuarios.")


def _require_admin_assigner(actor: User, action: str) -> None:
    if not (actor.is_admin_role and (actor.is_superuser or actor.has_perm("accounts.assign_admin_role"))):
        audit_logger.warning(
            "admin_privilege_escalation_blocked actor=%s role=%s action=%s",
            actor.username,
            actor.role,
            action,
        )
        raise PermissionDenied("Solo un administrador puede asignar o modificar el rol de administrador.")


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
        _require_admin_assigner(actor, action="create_admin")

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
    user.save()
    _assign_role_group(user, role)

    audit_logger.info(
        "user_created actor=%s target=%s role=%s has_pin=%s",
        actor.username,
        user.username,
        user.role,
        user.has_pin,
    )
    return user


@transaction.atomic
def deactivate_managed_user(*, actor: User, target_id: int) -> User:
    _require_user_manager(actor)

    target = User.objects.select_for_update().get(pk=target_id)
    if target.pk == actor.pk:
        raise ValidationError("No puedes desactivar tu propia cuenta.")

    if target.is_admin_role:
        _require_admin_assigner(actor, action="deactivate_admin")

    if target.is_active:
        target.is_active = False
        target.save(update_fields=["is_active", "updated_at"])
        audit_logger.info(
            "user_deactivated actor=%s target=%s role=%s",
            actor.username,
            target.username,
            target.role,
        )
    return target


@transaction.atomic
def change_user_role(*, actor: User, target_id: int, new_role: str) -> User:
    _require_user_manager(actor)

    if new_role not in User.Role.values:
        raise ValidationError("Rol de usuario inválido.")

    target = User.objects.select_for_update().get(pk=target_id)
    if target.is_admin_role or new_role == User.Role.ADMIN:
        _require_admin_assigner(actor, action="change_admin_role")

    old_role = target.role
    target.role = new_role
    if not target.is_superuser:
        target.is_staff = new_role == User.Role.ADMIN
    target.full_clean()
    target.save(update_fields=["role", "is_staff", "updated_at"])
    _assign_role_group(target, new_role)

    audit_logger.info(
        "user_role_changed actor=%s target=%s old_role=%s new_role=%s",
        actor.username,
        target.username,
        old_role,
        new_role,
    )
    return target
