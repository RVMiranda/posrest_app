from django.contrib import admin

from .models import AuditEvent
from .permissions import can_view_audit_log


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "action_label", "actor", "entity_type", "entity_id", "order_id")
    list_select_related = ("actor",)
    actions = None

    def has_view_permission(self, request, obj=None):
        return can_view_audit_log(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
