import json
import logging
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import DEFAULT_DB_ALIAS, connections, transaction
from django.utils.timezone import get_default_timezone, is_aware, localtime

from .contracts import AUDIT_ACTIONS, AuditAction
from .models import AuditEvent

audit_logger = logging.getLogger("posrest.audit")
MAX_METADATA_BYTES = 4096
MAX_BIGINT = (1 << 63) - 1
SENSITIVE_KEYS = {"password", "passwordhash", "pin", "rawpin", "pinhash", "hash", "token", "secret", "credentials", "authorization"}


def _valid_identifier(value: int | None) -> bool:
    return type(value) is int and 0 < value <= MAX_BIGINT


def _validate_details(
    definition: AuditAction,
    *,
    previous_state: str | None,
    new_state: str | None,
    reason_code: str | None,
    metadata: dict,
) -> None:
    if (previous_state is not None and not isinstance(previous_state, str)) or (
        new_state is not None and not isinstance(new_state, str)
    ):
        raise ValidationError("Estado de auditoría inválido para la acción.")
    if previous_state not in definition.previous_states or new_state not in definition.new_states:
        raise ValidationError("Estado de auditoría inválido para la acción.")
    if definition.preserves_state and previous_state != new_state:
        raise ValidationError("La acción de auditoría debe conservar el estado.")
    if reason_code is not None and not isinstance(reason_code, str):
        raise ValidationError("Motivo inválido para la acción de auditoría.")
    if (definition.reasons and reason_code not in definition.reasons) or (
        not definition.reasons and reason_code is not None
    ):
        raise ValidationError("Motivo inválido para la acción de auditoría.")
    # Producers declare a narrow, flat schema of non-sensitive scalar values.
    if not isinstance(metadata, dict) or (
        definition.requires_all_metadata and not definition.metadata_types.keys() <= metadata.keys()
    ):
        raise ValidationError("Datos de auditoría no permitidos.")
    allowed_types = definition.metadata_types | definition.optional_metadata_types
    if any(
        not isinstance(key, str)
        or key.casefold().replace("_", "").replace("-", "") in SENSITIVE_KEYS
        or key not in allowed_types
        or type(value) not in (str, int, bool)
        or type(value) is not allowed_types[key]
        for key, value in metadata.items()
    ):
        raise ValidationError("Datos de auditoría no permitidos.")
    try:
        encoded = json.dumps(metadata, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ValidationError("Datos de auditoría inválidos.") from exc
    if len(encoded) > MAX_METADATA_BYTES:
        raise ValidationError("Los datos de auditoría exceden el tamaño permitido.")


def record_audit_event(
    *,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int,
    occurred_at: datetime,
    order_id: int | None = None,
    previous_state: str | None = None,
    new_state: str | None = None,
    reason_code: str | None = None,
    metadata: dict | None = None,
    using: str = DEFAULT_DB_ALIAS,
) -> AuditEvent:
    if not connections[using].in_atomic_block:
        raise transaction.TransactionManagementError("La auditoría requiere una transacción activa.")

    try:
        definition = AUDIT_ACTIONS.get(action) if isinstance(action, str) else None
        if definition is None or definition.entity_type != entity_type:
            raise ValidationError("Acción o entidad de auditoría inválida.")
        if actor_id is None:
            if not definition.allows_system_actor:
                raise ValidationError("La acción de auditoría requiere un actor.")
        elif not _valid_identifier(actor_id):
            raise ValidationError("Actor de auditoría inválido.")
        if not _valid_identifier(entity_id) or (order_id is not None and not _valid_identifier(order_id)):
            raise ValidationError("Referencia de auditoría inválida.")
        if definition.forbids_order_id and order_id is not None:
            raise ValidationError("La acción de auditoría no admite una referencia de orden.")
        if definition.requires_order_id and order_id is None:
            raise ValidationError("La acción de auditoría requiere una referencia de orden.")
        if not isinstance(occurred_at, datetime) or not is_aware(occurred_at):
            raise ValidationError("La auditoría requiere un instante con zona horaria.")

        payload = {} if metadata is None else metadata
        _validate_details(
            definition,
            previous_state=previous_state,
            new_state=new_state,
            reason_code=reason_code,
            metadata=payload,
        )
        event = AuditEvent.objects.using(using).create(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            order_id=order_id,
            previous_state=previous_state,
            new_state=new_state,
            reason_code=reason_code,
            metadata=payload,
            occurred_at=occurred_at,
        )
        log_fields = (
            event.pk,
            action,
            actor_id,
            entity_type,
            entity_id,
            order_id,
            localtime(occurred_at, get_default_timezone()).isoformat(),
        )

        def log_committed_event():
            audit_logger.info(
                "audit_event id=%s action=%s actor_id=%s entity_type=%s entity_id=%s order_id=%s occurred_at=%s",
                *log_fields,
            )

        transaction.on_commit(log_committed_event, using=using, robust=True)
        return event
    except Exception:
        transaction.set_rollback(True, using=using)
        raise
