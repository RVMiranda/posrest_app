import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import User

from .models import OperatorPinAttempt

logger = logging.getLogger("posrest.audit")
PIN_ATTEMPT_LIMIT = 5
PIN_WINDOW = timedelta(minutes=5)


@sensitive_variables()
def verify_operator_pin(actor, raw_pin):
    # Commit failed attempts before the transaction for the financial operation begins.
    with transaction.atomic():
        now = timezone.now()
        attempt, _ = OperatorPinAttempt.objects.select_for_update().get_or_create(
            actor_id=actor.pk, defaults={"window_started_at": now},
        )
        if attempt.window_started_at + PIN_WINDOW <= now:
            attempt.failures = 0
            attempt.window_started_at = now
        operator = User.objects.get(pk=actor.pk)
        valid = (
            attempt.failures < PIN_ATTEMPT_LIMIT
            and operator.is_active
            and operator.role == actor.role
            and isinstance(raw_pin, str)
            and raw_pin.isascii()
            and raw_pin.isdecimal()
            and operator.check_pin(raw_pin)
        )
        if valid:
            attempt.failures = 0
            attempt.window_started_at = now
        elif attempt.failures < PIN_ATTEMPT_LIMIT:
            attempt.failures += 1
        attempt.save(update_fields=["failures", "window_started_at"])
    if not valid:
        logger.warning("order_pin_rejected actor_id=%s", actor.pk)
        raise ValidationError({"raw_pin": "No se pudo validar el PIN. Revisa el dato o vuelve a intentarlo más tarde."})
