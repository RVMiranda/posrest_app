from django.contrib import admin

from apps.accounts.admin import ReadOnlyAdminMixin

from .models import Recipe, RecipeIngredient


@admin.register(Recipe)
class RecipeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("title", "is_active", "servings", "updated_at")
    list_select_related = ("menu_product",)
    list_filter = ("is_active",)
    search_fields = ("internal_title", "menu_product__name")


@admin.register(RecipeIngredient)
class RecipeIngredientAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("name", "recipe", "display_order", "quantity_text")
    list_select_related = ("recipe__menu_product",)
    ordering = ("recipe_id", "display_order", "id")
