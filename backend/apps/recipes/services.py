from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from psycopg.errors import UniqueViolation

from apps.audit.services import MAX_BIGINT, record_audit_event
from apps.menu.models import Category, Product

from .models import MAX_INGREDIENTS, MAX_MINUTES, MAX_SERVINGS, Recipe, RecipeIngredient
from .permissions import require_recipe_manager

PRODUCT_UNIQUE_CONSTRAINT = "recipes_recipe_menu_product_id_key"


def _text(value, field, maximum, *, required=False, multiline=False):
    if not isinstance(value, str) or "\x00" in value:
        raise ValidationError({field: "Introduce texto válido."})
    value = value.strip()
    if required and not value:
        raise ValidationError({field: "Completa este campo."})
    if len(value) > maximum:
        raise ValidationError({field: f"Usa hasta {maximum} caracteres."})
    if not multiline and ("\n" in value or "\r" in value):
        raise ValidationError({field: "Escribe el texto en una sola línea."})
    return value


def _content(*, menu_product_id, internal_title, servings, servings_unit, prep_time_minutes, preparation, indications, comments):
    if not isinstance(servings, Decimal) or not servings.is_finite() or not 0 < servings <= MAX_SERVINGS:
        raise ValidationError({"servings": "Introduce un rendimiento mayor que cero y de hasta 999 999.99."})
    if servings.as_tuple().exponent < -2:
        raise ValidationError({"servings": "Usa como máximo dos decimales."})
    if type(prep_time_minutes) is not int or not 1 <= prep_time_minutes <= MAX_MINUTES:
        raise ValidationError({"prep_time_minutes": "Introduce un tiempo de 1 a 10 080 minutos."})
    title = _text(internal_title, "internal_title", 160, required=menu_product_id is None)
    if menu_product_id is not None and title:
        raise ValidationError({"internal_title": "Una ficha de Menú toma su título del producto vinculado."})
    return {
        "internal_title": title, "servings": servings, "prep_time_minutes": prep_time_minutes,
        "servings_unit": _text(servings_unit, "servings_unit", 40, required=True),
        "preparation": _text(preparation, "preparation", 10000, required=True, multiline=True),
        "indications": _text(indications, "indications", 4000, multiline=True),
        "comments": _text(comments, "comments", 4000, multiline=True),
    }


def _ingredient_values(ingredients):
    if not isinstance(ingredients, list | tuple) or not 1 <= len(ingredients) <= MAX_INGREDIENTS:
        raise ValidationError("Registra de 1 a 100 ingredientes válidos.")
    result = []
    for position, entry in enumerate(ingredients, 1):
        if not isinstance(entry, dict):
            raise ValidationError(f"El ingrediente {position} no es válido.")
        try:
            row = (
                _text(entry.get("name"), "name", 120, required=True),
                _text(entry.get("quantity_text"), "quantity_text", 60, required=True),
                _text(entry.get("notes", ""), "notes", 160),
            )
        except ValidationError as exc:
            raise ValidationError(f"Revisa el ingrediente {position}. {exc.messages[0]}") from exc
        result.append(row)
    return result


def _insert_ingredients(recipe, rows):
    RecipeIngredient.objects.bulk_create([
        RecipeIngredient(recipe=recipe, display_order=position, name=name, quantity_text=quantity, notes=notes)
        for position, (name, quantity, notes) in enumerate(rows, 1)
    ])


def _state(recipe):
    return "active" if recipe.is_active else "inactive"


def _audit(actor, recipe, action, *, previous_state=None, ingredient_count=None):
    metadata = {"recipe_type": "internal" if recipe.menu_product_id is None else "menu"}
    if recipe.menu_product_id is not None:
        metadata["product_id"] = recipe.menu_product_id
    if ingredient_count is not None:
        metadata["ingredient_count"] = ingredient_count
    record_audit_event(
        actor_id=actor.pk, action=action, entity_type="recipe", entity_id=recipe.pk,
        previous_state=previous_state, new_state=_state(recipe), metadata=metadata, occurred_at=recipe.updated_at,
    )


def _lock_eligible_product(product_id):
    if type(product_id) is not int or not 1 <= product_id <= MAX_BIGINT:
        raise ValidationError({"menu_product_id": "Selecciona un identificador de producto válido."})
    product = Product.objects.select_for_update(no_key=True).filter(pk=product_id).order_by().first()
    if product is None:
        raise ValidationError("El producto ya no existe. Elige otro producto.", code="conflict")
    category = Category.objects.select_for_update(no_key=True).get(pk=product.category_id)
    if not product.is_active or not category.is_active:
        raise ValidationError("El producto o su categoría están inactivos. Elige otro producto.", code="conflict")
    if Recipe.objects.filter(menu_product_id=product_id).exists():
        raise ValidationError("El producto ya tiene una ficha. Elige otro producto.", code="conflict")


@transaction.atomic
def create_recipe(
    *, actor, servings, servings_unit, prep_time_minutes, preparation, ingredients,
    menu_product_id=None, internal_title="", indications="", comments="",
):
    require_recipe_manager(actor)
    values = _content(
        menu_product_id=menu_product_id, internal_title=internal_title, servings=servings, servings_unit=servings_unit,
        prep_time_minutes=prep_time_minutes, preparation=preparation, indications=indications, comments=comments,
    )
    rows = _ingredient_values(ingredients)
    if menu_product_id is not None:
        _lock_eligible_product(menu_product_id)
    now = timezone.now()
    try:
        with transaction.atomic():
            recipe = Recipe.objects.create(menu_product_id=menu_product_id, created_at=now, updated_at=now, **values)
    except IntegrityError as exc:
        cause = exc.__cause__
        if isinstance(cause, UniqueViolation) and cause.diag.constraint_name == PRODUCT_UNIQUE_CONSTRAINT:
            raise ValidationError("El producto ya tiene una ficha. Elige otro producto.", code="conflict") from exc
        raise
    _insert_ingredients(recipe, rows)
    _audit(actor, recipe, "recipe_created", ingredient_count=len(rows))
    return recipe


def _lock_version(recipe_id, expected_updated_at):
    recipe = Recipe.objects.select_for_update(no_key=True).get(pk=recipe_id)
    if recipe.updated_at != expected_updated_at:
        raise ValidationError("La ficha cambió. Recarga la receta antes de guardar.", code="conflict")
    return recipe


@transaction.atomic
def update_recipe(
    *, actor, recipe_id, expected_updated_at, servings, servings_unit, prep_time_minutes, preparation, ingredients,
    internal_title="", indications="", comments="",
):
    require_recipe_manager(actor)
    recipe = _lock_version(recipe_id, expected_updated_at)
    values = _content(
        menu_product_id=recipe.menu_product_id, internal_title=internal_title, servings=servings,
        servings_unit=servings_unit, prep_time_minutes=prep_time_minutes, preparation=preparation,
        indications=indications, comments=comments,
    )
    rows = _ingredient_values(ingredients)
    changed = {field: value for field, value in values.items() if getattr(recipe, field) != value}
    ingredients_changed = rows != list(recipe.ingredients.values_list("name", "quantity_text", "notes"))
    if not changed and not ingredients_changed:
        return recipe
    for field, value in changed.items():
        setattr(recipe, field, value)
    recipe.updated_at = timezone.now()
    recipe.save(update_fields=[*changed, "updated_at"])
    if ingredients_changed:
        recipe.ingredients.all().delete()
        _insert_ingredients(recipe, rows)
    _audit(actor, recipe, "recipe_updated", previous_state=_state(recipe), ingredient_count=len(rows))
    return recipe


@transaction.atomic
def set_recipe_active(*, actor, recipe_id, is_active, expected_updated_at):
    require_recipe_manager(actor)
    if type(is_active) is not bool:
        raise ValidationError({"is_active": "Selecciona un estado válido."})
    recipe = _lock_version(recipe_id, expected_updated_at)
    if recipe.is_active == is_active:
        return recipe
    previous_state = _state(recipe)
    recipe.is_active = is_active
    recipe.updated_at = timezone.now()
    recipe.save(update_fields=["is_active", "updated_at"])
    _audit(actor, recipe, "recipe_reactivated" if is_active else "recipe_deactivated", previous_state=previous_state)
    return recipe
