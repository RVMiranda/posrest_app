from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group

from .models import User


def _admin_only_has_permission(request) -> bool:
    user = request.user
    return bool(
        user.is_active
        and user.is_authenticated
        and user.is_staff
        and user.is_admin_role
    )


admin.site.has_permission = _admin_only_has_permission
admin.site.site_header = "POSRest — Administración"
admin.site.site_title = "POSRest Admin"
admin.site.index_title = "Panel de administración"


class ReadOnlyAdminMixin:
    def has_module_permission(self, request):
        return _admin_only_has_permission(request)

    def has_view_permission(self, request, obj=None):
        return _admin_only_has_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.unregister(Group)


@admin.register(Group)
class RoleGroupAdmin(ReadOnlyAdminMixin, GroupAdmin):
    pass


@admin.register(User)
class UserAdmin(ReadOnlyAdminMixin, BaseUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "is_active", "has_pin_flag")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "first_name", "last_name", "email")
    readonly_fields = ("last_login", "date_joined", "updated_at", "has_pin_flag")

    fieldsets = (
        (None, {"fields": ("username",)}),
        ("Información personal", {"fields": ("first_name", "last_name", "email")}),
        ("Rol y seguridad operativa", {"fields": ("role", "has_pin_flag")}),
        (
            "Permisos",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Fechas", {"fields": ("last_login", "date_joined", "updated_at")}),
    )

    @admin.display(boolean=True, description="PIN configurado")
    def has_pin_flag(self, obj: User) -> bool:
        return obj.has_pin
