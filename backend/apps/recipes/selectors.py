from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef, Q

from apps.accounts.models import User
from apps.audit.services import MAX_BIGINT
from apps.menu.models import Product

from .models import Recipe, RecipeIngredient
from .permissions import can_view_recipes

PAGE_SIZE = 25
CURSOR_SALT = "posrest.recipes.list"


def visible_recipes(actor):
    if not can_view_recipes(actor):
        raise PermissionDenied("No tienes permiso para consultar el recetario.")
    recipes = Recipe.objects.all()
    if actor.role == User.Role.WAITER:
        recipes = recipes.filter(is_active=True, menu_product__is_active=True, menu_product__category__is_active=True)
    return recipes


def recipe_listing(actor, filters):
    recipes = visible_recipes(actor)
    if term := filters.get("q"):
        ingredients = RecipeIngredient.objects.filter(recipe_id=OuterRef("pk"), name__icontains=term)
        recipes = recipes.filter(Q(internal_title__icontains=term) | Q(menu_product__name__icontains=term) | Q(Exists(ingredients)))
    if category_id := filters.get("category"):
        recipes = recipes.filter(menu_product__category_id=category_id)
    if actor.role != User.Role.WAITER:
        if kind := filters.get("kind"):
            recipes = recipes.filter(menu_product__isnull=kind == "internal")
        if status := filters.get("status"):
            recipes = recipes.filter(is_active=status == "active")
    return recipes.select_related("menu_product__category").only(
        "id", "internal_title", "is_active", "prep_time_minutes", "servings", "servings_unit",
        "menu_product__name", "menu_product__category__name",
    ).order_by("-id")


def recipe_page(actor, filters, token):
    recipes = recipe_listing(actor, filters)
    scope = "menu" if actor.role == User.Role.WAITER else "all"
    if token:
        try:
            cursor = signing.loads(token, salt=CURSOR_SALT)
            last_id = cursor["id"]
            if cursor["filters"] != filters or cursor["scope"] != scope or type(last_id) is not int or not 1 <= last_id <= MAX_BIGINT:
                raise ValueError("Cursor incompatible")
        except (signing.BadSignature, KeyError, TypeError, ValueError) as exc:
            raise ValidationError("El enlace de paginación no corresponde a estos filtros. Vuelve al inicio.") from exc
        recipes = recipes.filter(id__lt=last_id)
    rows = list(recipes[:PAGE_SIZE + 1])
    next_token = None
    if len(rows) > PAGE_SIZE:
        next_token = signing.dumps({"id": rows[PAGE_SIZE - 1].pk, "filters": filters, "scope": scope}, salt=CURSOR_SALT)
    return rows[:PAGE_SIZE], next_token


def recipe_detail(actor, recipe_id):
    visible = visible_recipes(actor).filter(pk=recipe_id)
    for _ in range(2):
        recipe = visible.select_related("menu_product__category").get()
        ingredients = list(recipe.ingredients.all())
        if visible.filter(updated_at=recipe.updated_at).exists():
            return recipe, ingredients
    if not visible.exists():
        raise Recipe.DoesNotExist
    raise ValidationError("La ficha cambió mientras se cargaba. Recarga la página.", code="conflict")


def eligible_products(query):
    eligible = Product.objects.filter(is_active=True, category__is_active=True, recipe__isnull=True)
    if query:
        eligible = eligible.filter(name__icontains=query)
    return eligible.order_by("name", "id")
