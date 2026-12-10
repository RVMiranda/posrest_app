from apps.accounts.models import User


def can_view_menu(actor: User) -> bool:
    return (
        actor.is_authenticated
        and actor.is_active
        and actor.role in User.Role.values
        and actor.has_perm("menu.view_menu")
    )


def _has_management_permission(actor: User, permission: str) -> bool:
    return (
        actor.is_authenticated
        and actor.is_active
        and actor.role in {User.Role.ADMIN, User.Role.MANAGER}
        and actor.has_perm(permission)
    )


def can_manage_menu(actor: User) -> bool:
    return _has_management_permission(actor, "menu.manage_menu")


def can_toggle_availability(actor: User) -> bool:
    return _has_management_permission(actor, "menu.toggle_availability")
