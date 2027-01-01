from django.core.exceptions import PermissionDenied

from apps.accounts.models import User


def can_view_recipes(actor):
    return (actor.is_authenticated and actor.is_active and actor.role in {User.Role.ADMIN, User.Role.MANAGER}
            and actor.has_perm("recipes.view_recipe"))


def can_manage_recipes(actor):
    return (actor.is_authenticated and actor.is_active and actor.role in {User.Role.ADMIN, User.Role.MANAGER}
            and actor.has_perm("recipes.manage_recipes"))


def require_recipe_manager(actor):
    if not can_manage_recipes(actor):
        raise PermissionDenied("No tienes permiso para administrar el recetario.")
