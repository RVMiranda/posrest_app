"""Run in a disposable CI database through Django's shell."""

import os

from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.accounts.services import sync_role_groups_and_permissions
from apps.audit.models import AuditEvent

migrator = os.environ["POSREST_EXPECTED_AUDIT_MIGRATOR"]
runtime = os.environ["POSTGRES_APP_USER"]


def verify_runtime_role():
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT current_user, pg_get_userbyid(relowner)
            FROM pg_class WHERE oid = 'public.audit_auditevent'::regclass
            """
        )
        actual_role, owner = cursor.fetchone()
        if actual_role != runtime or owner != migrator or actual_role == owner:
            raise AssertionError("La comprobación requiere el rol cotidiano y un dueño distinto.")

        event = AuditEvent.objects.create(
            action="ci_probe",
            entity_type="user",
            entity_id=1,
            occurred_at=timezone.now(),
        )
        if AuditEvent.objects.get(pk=event.pk).action != "ci_probe":
            raise AssertionError("El rol cotidiano debe poder insertar y consultar.")

        for sql in (
            "UPDATE public.audit_auditevent SET action = action",
            "DELETE FROM public.audit_auditevent",
            "TRUNCATE public.audit_auditevent",
        ):
            try:
                with transaction.atomic():
                    cursor.execute(sql)
            except DatabaseError as exc:
                if getattr(exc.__cause__, "sqlstate", None) != "42501":
                    raise
            else:
                raise AssertionError(f"Se esperaba el rechazo por privilegios de {sql.split()[0]}.")
        transaction.set_rollback(True)

    sync_role_groups_and_permissions()
    print("Rol cotidiano verificado: inserción y lectura permitidas, modificación y borrado rechazados.")


verify_runtime_role()
