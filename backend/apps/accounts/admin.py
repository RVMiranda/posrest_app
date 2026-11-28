from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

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


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "is_active", "has_pin_flag")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "first_name", "last_name", "email")
    readonly_fields = ("last_login", "date_joined", "updated_at", "has_pin_flag")

    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Información personal", {"fields": ("first_name", "last_name", "email")}),
        ("Rol y seguridad operativa", {"fields": ("role", "has_pin_flag")}),
        (
            "Permisos",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Fechas", {"fields": ("last_login", "date_joined", "updated_at")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "role", "password1", "password2"),
            },
        ),
    )

    @admin.display(boolean=True, description="PIN configurado")
    def has_pin_flag(self, obj: User) -> bool:
        return obj.has_pin
