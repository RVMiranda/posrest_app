from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("accounts/login/", views.PosRestLoginView.as_view(), name="login"),
    path("accounts/logout/", views.PosRestLogoutView.as_view(), name="logout"),
    path("accounts/users/", views.user_list_view, name="user_list"),
    path("accounts/users/<int:user_id>/edit/", views.user_edit_view, name="user_edit"),
    path("accounts/users/<int:user_id>/deactivate/", views.user_deactivate_view, name="user_deactivate"),
    path("accounts/users/<int:user_id>/reactivate/", views.user_reactivate_view, name="user_reactivate"),
]
