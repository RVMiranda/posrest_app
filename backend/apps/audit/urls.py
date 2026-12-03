from django.urls import path

from .views import event_list_view

app_name = "audit"

urlpatterns = [
    path("", event_list_view, name="event_list"),
]
