from django.urls import path

from . import views

app_name = "tables"

urlpatterns = [
    path("", views.table_list_view, name="list"),
    path("manage/", views.table_manage_view, name="manage"),
    path("manage/<int:table_id>/edit/", views.table_edit_view, name="edit"),
    path(
        "manage/<int:table_id>/deactivate/",
        views.table_state_view,
        {"active": False},
        name="deactivate",
    ),
    path(
        "manage/<int:table_id>/reactivate/",
        views.table_state_view,
        {"active": True},
        name="reactivate",
    ),
]
