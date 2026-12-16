from datetime import datetime, time, timedelta

from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from apps.accounts.models import User
from apps.tables.models import Table

from .models import CURRENT_ORDER, ItemStatus, KitchenTicket, Order
from .permissions import can_operate


def board_rows(actor):
    current = Order.objects.filter(CURRENT_ORDER).annotate(
        pending_count=Count("items", filter=Q(items__status=ItemStatus.PENDING)),
        preparing_count=Count("items", filter=Q(items__status=ItemStatus.IN_PREPARATION)),
        delivered_count=Count("items", filter=Q(items__status=ItemStatus.DELIVERED)),
    )
    tables = (
        Table.objects.filter(Q(is_active=True) | Q(orders__in=current.values("pk")))
        .distinct()
        .prefetch_related(Prefetch("orders", queryset=current, to_attr="current_orders"))
    )
    for table in tables:
        order = next(iter(table.current_orders), None)
        visible_order = order if order and can_operate(actor, "view_order", order) else None
        if table.is_active or visible_order:
            yield table, visible_order, bool(order)


def daily_table_tickets(actor, table_id):
    zone = timezone.get_default_timezone()
    day = timezone.localdate(timezone=zone)
    start = datetime.combine(day, time.min, zone)
    end = datetime.combine(day + timedelta(days=1), time.min, zone)
    tickets = KitchenTicket.objects.filter(order__table_id=table_id, emitted_at__gte=start, emitted_at__lt=end)
    if actor.role == User.Role.WAITER:
        tickets = tickets.filter(order__opened_by=actor)
    return day, tickets.order_by("-emitted_at", "-pk")
