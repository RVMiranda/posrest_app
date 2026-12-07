from django.contrib import admin

from apps.accounts.admin import ReadOnlyAdminMixin

from .models import Table
from .permissions import can_view_tables


@admin.register(Table)
class TableAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    actions = None
    list_display = ("code", "name", "zone", "capacity", "display_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "zone")

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and can_view_tables(request.user)
