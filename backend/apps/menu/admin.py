from django.contrib import admin

from apps.accounts.admin import ReadOnlyAdminMixin

from .models import Category, Product
from .permissions import can_view_menu


class ReadOnlyMenuAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    actions = None

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and can_view_menu(request.user)


@admin.register(Category)
class CategoryAdmin(ReadOnlyMenuAdmin):
    list_display = ("name", "display_order", "is_active")
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(ReadOnlyMenuAdmin):
    list_display = ("name", "category", "sku", "price", "is_active", "is_available")
    list_filter = ("is_active", "is_available")
    list_select_related = ("category",)
    search_fields = ("name", "sku")
