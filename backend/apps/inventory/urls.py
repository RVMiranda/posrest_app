from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.index, name="index"),
    path("reviews/", views.reviews, name="reviews"),
    path("reviews/<int:pk>/", views.review_detail, name="review_detail"),
    path("suppliers/", views.suppliers, name="suppliers"),
    path("suppliers/new/", views.edit_catalog, {"kind": "supplier"}, name="supplier_new"),
    path("suppliers/<int:pk>/edit/", views.edit_catalog, {"kind": "supplier"}, name="supplier_edit"),
    path("suppliers/<int:pk>/state/", views.change_state, {"kind": "supplier"}, name="supplier_state"),
    path("items/new/", views.edit_catalog, {"kind": "item"}, name="item_new"),
    path("items/<int:pk>/edit/", views.edit_catalog, {"kind": "item"}, name="item_edit"),
    path("items/<int:pk>/menu-link/", views.edit_menu_link, name="menu_link"),
    path("items/<int:pk>/state/", views.change_state, {"kind": "item"}, name="item_state"),
    path("items/<int:pk>/movements/", views.kardex, name="kardex"),
    path("items/<int:pk>/movements/<slug:kind>/", views.movement, name="movement"),
]
