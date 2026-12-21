from django.contrib import admin

from apps.accounts.admin import ReadOnlyAdminMixin

from .models import (
    KitchenPrintAttempt,
    KitchenTicket,
    Order,
    OrderItem,
    OrderPayment,
    OrderPaymentItem,
)
from .permissions import can_operate


class ReadOnlyOrdersAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    actions = None

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and can_operate(request.user, "view_order")

    def has_module_permission(self, request):
        return self.has_view_permission(request)


@admin.register(Order)
class OrderAdmin(ReadOnlyOrdersAdmin):
    list_display = ("id", "table", "status", "payment_status", "opened_at")
    list_select_related = ("table",)


@admin.register(OrderItem)
class OrderItemAdmin(ReadOnlyOrdersAdmin):
    list_display = ("id", "order", "product_name_snapshot", "quantity", "status")
    list_select_related = ("order",)


@admin.register(KitchenTicket)
class KitchenTicketAdmin(ReadOnlyOrdersAdmin):
    list_display = ("number", "order", "print_status", "emitted_at")
    list_select_related = ("order",)


@admin.register(KitchenPrintAttempt)
class KitchenPrintAttemptAdmin(ReadOnlyOrdersAdmin):
    list_display = ("ticket", "number", "outcome", "is_reprint", "occurred_at")
    list_select_related = ("ticket",)


@admin.register(OrderPayment)
class OrderPaymentAdmin(ReadOnlyOrdersAdmin):
    list_display = ("id", "order", "amount", "split_mode", "status", "method", "settled_at")
    list_select_related = ("order",)


@admin.register(OrderPaymentItem)
class OrderPaymentItemAdmin(ReadOnlyOrdersAdmin):
    list_display = ("id", "payment", "order_item", "quantity", "unit_price_snapshot")
    list_select_related = ("payment", "order_item")
