from decimal import Decimal

from django.db import models
from django.db.models import Q

CANONICAL_LINE = r"^[^[:space:]]([^\r\n]*[^[:space:]])?$"
MAX_INGREDIENTS = 100
MAX_MINUTES = 10080
MAX_SERVINGS = Decimal("999999.99")


class Recipe(models.Model):
    menu_product = models.OneToOneField(
        "menu.Product", models.PROTECT, related_name="recipe", null=True, blank=True, verbose_name="producto de Menú",
    )
    internal_title = models.CharField("título interno", max_length=160, blank=True, default="")
    servings = models.DecimalField("rendimiento", max_digits=8, decimal_places=2)
    servings_unit = models.CharField("unidad de rendimiento", max_length=40, default="porciones")
    prep_time_minutes = models.PositiveIntegerField("tiempo de preparación en minutos")
    preparation = models.TextField("preparación")
    indications = models.TextField("indicaciones", blank=True, default="")
    comments = models.TextField("comentarios", blank=True, default="")
    is_active = models.BooleanField("activa", default=True)
    created_at = models.DateTimeField("creada el")
    updated_at = models.DateTimeField("actualizada el")

    class Meta:
        verbose_name = "receta"
        verbose_name_plural = "recetas"
        default_permissions = ()
        permissions = [
            ("view_recipe", "Puede consultar el recetario"),
            ("manage_recipes", "Puede crear, editar, desactivar y reactivar recetas"),
        ]
        ordering = ("-id",)
        indexes = [models.Index(fields=("-id",), condition=Q(is_active=True), name="recipes_active_id_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(menu_product__isnull=True, internal_title__regex=CANONICAL_LINE)
                | Q(menu_product__isnull=False, internal_title=""),
                name="recipes_recipe_identity",
            ),
            models.CheckConstraint(
                condition=Q(servings__gt=0, servings__lte=MAX_SERVINGS), name="recipes_recipe_servings_range",
            ),
            models.CheckConstraint(
                condition=Q(prep_time_minutes__gte=1, prep_time_minutes__lte=MAX_MINUTES), name="recipes_recipe_minutes_range",
            ),
            models.CheckConstraint(
                condition=Q(servings_unit__regex=CANONICAL_LINE, preparation__regex=r"[^[:space:]]"),
                name="recipes_recipe_required_text",
            ),
        ]

    @property
    def title(self):
        return self.menu_product.name if self.menu_product_id is not None else self.internal_title

    def __str__(self):
        return self.title


class RecipeIngredient(models.Model):
    recipe = models.ForeignKey(Recipe, models.CASCADE, related_name="ingredients", verbose_name="receta")
    display_order = models.PositiveSmallIntegerField("posición")
    name = models.CharField("ingrediente", max_length=120)
    quantity_text = models.CharField("cantidad y medida", max_length=60)
    notes = models.CharField("nota", max_length=160, blank=True, default="")

    class Meta:
        verbose_name = "ingrediente de receta"
        verbose_name_plural = "ingredientes de recetas"
        default_permissions = ()
        ordering = ("display_order",)
        constraints = [
            models.UniqueConstraint(fields=("recipe", "display_order"), name="recipes_ingredient_unique_order"),
            models.CheckConstraint(
                condition=Q(display_order__gte=1, display_order__lte=MAX_INGREDIENTS), name="recipes_ingredient_order_range",
            ),
            models.CheckConstraint(
                condition=Q(name__regex=CANONICAL_LINE, quantity_text__regex=CANONICAL_LINE)
                & (Q(notes="") | Q(notes__regex=CANONICAL_LINE)), name="recipes_ingredient_canonical_text",
            ),
        ]

    def __str__(self):
        return self.name
