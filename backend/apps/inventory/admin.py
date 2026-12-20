from django.contrib import admin

from apps.accounts.admin import ReadOnlyAdminMixin

from .models import (
    InventoryBalance,
    InventoryItem,
    InventoryMovement,
    InventoryWasteReview,
    Supplier,
)


class ReadOnlyInventoryAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    pass


admin.site.register((Supplier, InventoryItem, InventoryBalance, InventoryMovement), ReadOnlyInventoryAdmin)


@admin.register(InventoryWasteReview)
class WasteReviewAdmin(ReadOnlyInventoryAdmin):
    list_display = ("source_sale", "status", "reason_code", "created_at", "resolved_at")
    list_filter = ("status", "reason_code")
