import django.db.models.deletion
import django.db.models.lookups
from django.conf import settings
from django.db import migrations, models


def limit_audit_runtime_role(apps, schema_editor):
    role = getattr(settings, "AUDIT_RUNTIME_DB_ROLE", None)
    if not role:
        if getattr(settings, "AUDIT_REQUIRE_RUNTIME_DB_ROLE", False):
            raise RuntimeError("Define POSTGRES_AUDIT_RUNTIME_ROLE para migrar la bitácora.")
        return

    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT current_user, pg_get_userbyid(table_info.relowner),
                   pg_has_role(runtime.oid, table_info.relowner, 'MEMBER'),
                   quote_ident(runtime.rolname),
                   pg_get_serial_sequence('public.audit_auditevent', 'id')
            FROM pg_class AS table_info
            CROSS JOIN pg_roles AS runtime
            WHERE table_info.oid = 'public.audit_auditevent'::regclass
              AND runtime.rolname = %s
            """,
            [role],
        )
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("El rol cotidiano de la bitácora no existe.")
        migrator, owner, is_owner_member, quoted_role, sequence = row
        if migrator != owner or is_owner_member or not sequence:
            raise RuntimeError("La bitácora requiere un rol cotidiano distinto del dueño de la tabla.")
        # PostgreSQL supplied the quoted identifiers for the configured role and its sequence.
        cursor.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON TABLE public.audit_auditevent FROM {quoted_role}")
        cursor.execute(f"GRANT SELECT, INSERT ON TABLE public.audit_auditevent TO {quoted_role}")
        cursor.execute(f"GRANT USAGE ON SEQUENCE {sequence} TO {quoted_role}")
        cursor.execute(
            "SELECT has_table_privilege(%s, 'public.audit_auditevent', 'UPDATE,DELETE,TRUNCATE')",
            [role],
        )
        if cursor.fetchone()[0]:
            raise RuntimeError("El rol cotidiano todavía puede modificar la bitácora por privilegios heredados.")


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AuditEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('action', models.CharField(max_length=64, verbose_name='acción')),
                ('entity_type', models.CharField(max_length=32, verbose_name='tipo de entidad')),
                ('entity_id', models.BigIntegerField(verbose_name='identificador de entidad')),
                ('order_id', models.BigIntegerField(blank=True, null=True, verbose_name='orden')),
                ('previous_state', models.CharField(blank=True, max_length=32, null=True, verbose_name='estado anterior')),
                ('new_state', models.CharField(blank=True, max_length=32, null=True, verbose_name='estado nuevo')),
                ('reason_code', models.CharField(blank=True, max_length=64, null=True, verbose_name='motivo')),
                ('metadata', models.JSONField(blank=True, default=dict, verbose_name='datos')),
                ('occurred_at', models.DateTimeField(verbose_name='instante de la operación')),
                ('actor', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL, verbose_name='actor')),
            ],
            options={
                'verbose_name': 'evento de auditoría',
                'verbose_name_plural': 'eventos de auditoría',
                'ordering': ('-occurred_at', '-id'),
                'permissions': [('view_audit_log', 'Puede consultar el registro de auditoría')],
                'default_permissions': (),
                'indexes': [models.Index(fields=['-occurred_at', '-id'], name='audit_event_time_idx'), models.Index(fields=['order_id', '-occurred_at', '-id'], name='audit_event_order_time_idx')],
                'constraints': [models.CheckConstraint(condition=models.Q(('entity_id__gt', 0)), name='audit_event_positive_entity'), models.CheckConstraint(condition=models.Q(('order_id__isnull', True), ('order_id__gt', 0), _connector='OR'), name='audit_event_positive_order'), models.CheckConstraint(condition=django.db.models.lookups.Exact(models.Func('metadata', function='jsonb_typeof', output_field=models.CharField()), models.Value('object')), name='audit_event_metadata_object')],
            },
        ),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION public.reject_audit_event_mutation()
                RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'La bitácora de auditoría admite solo inserciones.'
                        USING ERRCODE = '55000';
                END;
                $$;
                CREATE TRIGGER audit_event_append_only
                BEFORE UPDATE OR DELETE ON public.audit_auditevent
                FOR EACH STATEMENT EXECUTE FUNCTION public.reject_audit_event_mutation();
            """,
            reverse_sql="""
                DROP TRIGGER audit_event_append_only ON public.audit_auditevent;
                DROP FUNCTION public.reject_audit_event_mutation();
            """,
        ),
        migrations.RunPython(limit_audit_runtime_role, migrations.RunPython.noop),
    ]
