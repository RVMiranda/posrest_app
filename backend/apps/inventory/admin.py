from django.contrib import admin

from apps.accounts.admin import ReadOnlyAdminMixin

from .models import InventoryBalance, InventoryItem, InventoryMovement, Supplier


class ReadOnlyInventoryAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    pass


admin.site.register((Supplier, InventoryItem, InventoryBalance, InventoryMovement), ReadOnlyInventoryAdmin)
