from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("tables/", views.board_view, name="board"),
    path("tables/rows/", views.board_rows_view, name="board_rows"),
    path("tables/<int:table_id>/open/", views.open_view, name="open"),
    path("<int:order_id>/", views.detail_view, name="detail"),
    path("<int:order_id>/items/add/", views.add_item_view, name="item_add"),
    path("<int:order_id>/items/<int:item_id>/edit/", views.edit_item_view, name="item_edit"),
    path("<int:order_id>/items/<int:item_id>/remove/", views.remove_item_view, name="item_remove"),
    path("<int:order_id>/items/<int:item_id>/deliver/", views.deliver_item_view, name="item_deliver"),
    path("<int:order_id>/items/<int:item_id>/cancel/", views.cancel_item_view, name="item_cancel"),
    path("<int:order_id>/tickets/emit/", views.emit_ticket_view, name="ticket_emit"),
    path("tickets/<int:ticket_id>/print/", views.ticket_print_view, name="ticket_print"),
    path("tickets/<int:ticket_id>/result/", views.print_result_view, name="ticket_result"),
]
