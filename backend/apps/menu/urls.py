from django.urls import path

from . import views

app_name = "menu"

urlpatterns = [
    path("", views.menu_list_view, name="list"),
    path("manage/", views.menu_manage_view, name="manage"),
    path("manage/categories/new/", views.category_form_view, name="category_create"),
    path("manage/categories/<int:category_id>/edit/", views.category_form_view, name="category_edit"),
    path(
        "manage/categories/<int:category_id>/deactivate/",
        views.category_state_view, {"is_active": False}, name="category_deactivate",
    ),
    path(
        "manage/categories/<int:category_id>/reactivate/",
        views.category_state_view, {"is_active": True}, name="category_reactivate",
    ),
    path("manage/products/new/", views.product_form_view, name="product_create"),
    path("manage/products/<int:product_id>/edit/", views.product_form_view, name="product_edit"),
    path(
        "manage/products/<int:product_id>/deactivate/",
        views.product_state_view, {"is_active": False}, name="product_deactivate",
    ),
    path(
        "manage/products/<int:product_id>/reactivate/",
        views.product_state_view, {"is_active": True}, name="product_reactivate",
    ),
    path(
        "manage/products/<int:product_id>/availability/",
        views.product_availability_view, name="product_availability",
    ),
]
