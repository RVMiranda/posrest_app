import logging

from django.conf import settings
from django.core.exceptions import PermissionDenied

from apps.accounts.models import User

from .models import Order

audit_logger = logging.getLogger("posrest.audit")


def can_operate(actor: User, codename: str, order: Order | None = None) -> bool:
    return (
        actor.is_authenticated
        and actor.is_active
        and actor.role in User.Role.values
        and actor.has_perm(f"orders.{codename}")
        and (codename != "cancel_sent_item" or settings.ORDER_SENT_ITEM_CANCELLATION_ENABLED)
        and (codename != "void_settled_payment" or actor.role in {User.Role.ADMIN, User.Role.MANAGER})
        and (codename != "reopen_order" or actor.role in {User.Role.ADMIN, User.Role.MANAGER})
        and (order is None or actor.role != User.Role.WAITER or order.opened_by_id == actor.pk)
    )


def require_order_permission(actor: User, codename: str, order: Order | None = None) -> None:
    if not can_operate(actor, codename, order):
        audit_logger.warning(
            "order_access_denied actor_id=%s permission=%s order_id=%s",
            getattr(actor, "pk", None), codename, order.pk if order else None,
        )
        raise PermissionDenied("No tienes acceso a esta operación de órdenes.")
