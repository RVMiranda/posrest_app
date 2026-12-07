from datetime import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from psycopg.errors import UniqueViolation

from apps.accounts.models import User
from apps.audit.services import record_audit_event

from .models import TABLE_CODE_CONSTRAINT, Table
from .permissions import can_manage_tables


def _require_table_manager(actor: User) -> None:
    if not can_manage_tables(actor):
        raise PermissionDenied("No tienes permiso para administrar mesas.")


def _save_table(table: Table, **save_options) -> None:
    try:
        with transaction.atomic():
            table.save(**save_options)
    except IntegrityError as exc:
        cause = exc.__cause__
        if (
            isinstance(cause, UniqueViolation)
            and cause.diag.table_name == Table._meta.db_table
            and cause.diag.constraint_name == TABLE_CODE_CONSTRAINT
        ):
            raise ValidationError({"code": "Ya existe una mesa con ese código."}) from exc
        raise


def _record_table_event(
    actor: User, table: Table, action: str, previous_state: str | None, metadata: dict,
) -> None:
    record_audit_event(
        actor_id=actor.pk,
        action=action,
        entity_type="table",
        entity_id=table.pk,
        previous_state=previous_state,
        new_state="active" if table.is_active else "inactive",
        metadata=metadata,
        occurred_at=table.updated_at,
    )


@transaction.atomic
def create_table(
    *, actor: User, code: str, name: str, zone: str, capacity: int, display_order: int,
) -> Table:
    _require_table_manager(actor)
    table = Table(
        code=code.strip().upper(),
        name=name.strip(),
        zone=zone.strip(),
        capacity=capacity,
        display_order=display_order,
    )
    table.clean_fields(exclude={"created_at", "updated_at"})
    table.created_at = table.updated_at = timezone.now()
    _save_table(table, force_insert=True)
    _record_table_event(
        actor, table, "table_created", None, {"code": table.code, "capacity": table.capacity},
    )
    return table


@transaction.atomic
def update_table(
    *, actor: User, table_id: int, expected_updated_at: datetime, code: str, name: str,
    zone: str, capacity: int, display_order: int,
) -> Table:
    _require_table_manager(actor)
    table = Table.objects.select_for_update().get(pk=table_id)
    if table.updated_at != expected_updated_at:
        raise ValidationError(
            "Otra operación modificó esta mesa. Vuelve a abrir la edición para cargar los datos actuales.",
            code="stale",
        )

    values = {
        "code": code.strip().upper(),
        "name": name.strip(),
        "zone": zone.strip(),
        "capacity": capacity,
        "display_order": display_order,
    }
    changed_fields = [field for field, value in values.items() if getattr(table, field) != value]
    if not changed_fields:
        return table
    for field in changed_fields:
        setattr(table, field, values[field])
    table.clean_fields()
    table.updated_at = timezone.now()
    _save_table(table, update_fields=[*changed_fields, "updated_at"])
    state = "active" if table.is_active else "inactive"
    _record_table_event(
        actor, table, "table_updated", state, {"code": table.code, "capacity": table.capacity},
    )
    return table


@transaction.atomic
def _set_table_active(*, actor: User, table_id: int, active: bool) -> Table:
    _require_table_manager(actor)
    table = Table.objects.select_for_update().get(pk=table_id)
    if table.is_active == active:
        return table
    table.is_active = active
    table.updated_at = timezone.now()
    table.save(update_fields=["is_active", "updated_at"])
    action = "table_reactivated" if active else "table_deactivated"
    previous_state = "inactive" if active else "active"
    _record_table_event(actor, table, action, previous_state, {"code": table.code})
    return table


def deactivate_table(*, actor: User, table_id: int) -> Table:
    return _set_table_active(actor=actor, table_id=table_id, active=False)


def reactivate_table(*, actor: User, table_id: int) -> Table:
    return _set_table_active(actor=actor, table_id=table_id, active=True)
