from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_safe


@require_safe
def health(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        response = JsonResponse({"status": "unavailable"}, status=503)
    else:
        response = JsonResponse({"status": "ok"})
    response["Cache-Control"] = "no-store"
    return response


urlpatterns = [
    path("health/", health, name="health"),
    path("admin/", admin.site.urls),
    path("audit/", include("apps.audit.urls")),
    path("tables/", include("apps.tables.urls")),
    path("menu/", include("apps.menu.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("recipes/", include("apps.recipes.urls")),
    path("orders/", include("apps.orders.urls")),
    path("", include("apps.accounts.urls")),
]
