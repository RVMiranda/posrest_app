from apps.accounts.models import User


def can_view_tables(actor: User) -> bool:
    return (
        actor.is_authenticated
        and actor.is_active
        and actor.role in User.Role.values
        and actor.has_perm("tables.view_table")
    )


def can_manage_tables(actor: User) -> bool:
    return (
        actor.is_authenticated
        and actor.is_active
        and actor.role in {User.Role.ADMIN, User.Role.MANAGER}
        and actor.has_perm("tables.manage_tables")
    )
