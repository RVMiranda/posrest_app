import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from html.parser import HTMLParser
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import ROLE_GROUP_NAMES, sync_role_groups_and_permissions
from apps.audit.models import AuditEvent

from .models import Table
from .services import create_table, deactivate_table, reactivate_table, update_table

TABLE_FIELDS = {
    "code": "m1",
    "name": "Mesa uno",
    "zone": "",
    "capacity": 4,
    "display_order": 0,
}


def make_operator(role: str) -> User:
    actor = User.objects.create_user(
        username=role, role=role, is_staff=(role == User.Role.ADMIN),
    )
    actor.groups.add(Group.objects.get(name=ROLE_GROUP_NAMES[role]))
    return actor


class PageResources(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.scripts = []
        self.csrf_token = None
        self.form_version = None
        self.feed(response.content.decode(response.charset))

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "script" and "src" in attributes:
            self.scripts.append(attributes["src"])
        if tag == "body":
            self.csrf_token = json.loads(attributes["hx-headers"])["X-CSRFToken"]
        if tag == "input" and attributes.get("name") == "expected_updated_at":
            self.form_version = attributes["value"]


class TableIntegrityTests(TransactionTestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.manager = make_operator(User.Role.MANAGER)

    def test_database_constraints_reject_invalid_rows(self):
        current = timezone.now()
        defaults = TABLE_FIELDS | {"created_at": current, "updated_at": current}
        for change, constraint in (
            ({"capacity": 0}, "tables_table_positive_capacity"),
            ({"code": " \t "}, "tables_table_non_empty_code"),
            ({"name": "  "}, "tables_table_non_empty_name"),
        ):
            with self.subTest(change=change), self.assertRaises(IntegrityError) as error:
                with transaction.atomic():
                    Table.objects.create(**(defaults | change))
            self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)
        Table.objects.create(**defaults)
        with self.assertRaises(IntegrityError) as error, transaction.atomic():
            Table.objects.create(**(defaults | {"code": "M1"}))
        self.assertEqual(error.exception.__cause__.diag.constraint_name, "tables_table_unique_lower_code")

    def test_concurrent_duplicate_creation_preserves_one_table_and_one_event(self):
        barrier = Barrier(2)

        def create(code):
            try:
                actor = User.objects.get(pk=self.manager.pk)
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '8s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                barrier.wait(timeout=8)
                try:
                    create_table(actor=actor, **(TABLE_FIELDS | {"code": code}))
                except ValidationError as error:
                    self.assertIn("code", error.message_dict)
                    return pid, "duplicate"
                return pid, "created"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, code) for code in (" m1 ", "M1")]
            results = [future.result(timeout=20) for future in futures]
        self.assertEqual(len({pid for pid, _ in results}), 2)
        self.assertCountEqual([result for _, result in results], ["created", "duplicate"])
        self.assertEqual(list(Table.objects.values_list("code", flat=True)), ["M1"])
        self.assertEqual(AuditEvent.objects.filter(action="table_created").count(), 1)

    def test_audit_failure_rolls_back_catalog_and_success_log(self):
        table = create_table(actor=self.manager, **TABLE_FIELDS)
        with (
            patch("apps.audit.services.audit_logger.info") as log,
            patch("apps.audit.services.AuditEvent.objects") as audit,
        ):
            audit.using.return_value.create.side_effect = IntegrityError("Prueba de escritura")
            with self.assertRaises(IntegrityError):
                deactivate_table(actor=self.manager, table_id=table.pk)
            log.assert_not_called()
        table.refresh_from_db()
        self.assertTrue(table.is_active)
        self.assertEqual(table.updated_at, table.created_at)
        self.assertEqual(list(AuditEvent.objects.values_list("action", flat=True)), ["table_created"])

    def test_lifecycle_preserves_timestamps_and_ignores_retries(self):
        start = datetime(2026, 12, 7, 23, 59, 59, 123456, tzinfo=ZoneInfo(settings.TIME_ZONE))
        instants = [start + timedelta(seconds=i) for i in range(4)]
        with patch("apps.tables.services.timezone.now", side_effect=instants) as clock:
            table = create_table(actor=self.manager, **(TABLE_FIELDS | {"name": " Mesa uno "}))
            self.assertEqual(table.updated_at, table.created_at)
            self.assertEqual(table.name, "Mesa uno")
            update_table(
                actor=self.manager, table_id=table.pk, expected_updated_at=table.updated_at,
                **TABLE_FIELDS,
            )
            update_table(
                actor=self.manager, table_id=table.pk, expected_updated_at=table.updated_at,
                **(TABLE_FIELDS | {"capacity": 6}),
            )
            inactive = deactivate_table(actor=self.manager, table_id=table.pk)
            repeated = deactivate_table(actor=self.manager, table_id=table.pk)
            self.assertEqual(repeated.updated_at, inactive.updated_at)
            reactivate_table(actor=self.manager, table_id=table.pk)
            self.assertEqual(clock.call_count, 4)

        events = list(AuditEvent.objects.filter(entity_type="table").order_by("id"))
        self.assertEqual([event.occurred_at for event in events], instants)
        self.assertEqual(
            [(event.action, event.previous_state, event.new_state) for event in events],
            [
                ("table_created", None, "active"),
                ("table_updated", "active", "active"),
                ("table_deactivated", "active", "inactive"),
                ("table_reactivated", "inactive", "active"),
            ],
        )
        self.assertEqual(events[1].metadata, {"code": "M1", "capacity": 6})
        self.assertTrue(all(event.actor_id == self.manager.pk for event in events))
        self.assertTrue(all(event.entity_id == table.pk and event.order_id is None for event in events))

        self.client.force_login(self.manager)
        day_before = self.client.get(reverse("audit:event_list"), {"date": "2026-12-07"})
        self.assertEqual(list(day_before.context["events"]), [events[0]])
        day_after = self.client.get(
            reverse("audit:event_list"), {"date": "2026-12-08", "action": "table_updated"},
        )
        self.assertEqual(list(day_after.context["events"]), [events[1]])
        table.refresh_from_db()
        self.assertEqual(table.updated_at, events[-1].occurred_at)


class TableWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_role_groups_and_permissions()
        cls.admin = make_operator(User.Role.ADMIN)
        cls.manager = make_operator(User.Role.MANAGER)
        cls.waiter = make_operator(User.Role.WAITER)
        cls.table = create_table(actor=cls.manager, **TABLE_FIELDS)
        cls.hidden = create_table(
            actor=cls.manager, **(TABLE_FIELDS | {"code": "M2", "name": "Mesa oculta"}),
        )
        deactivate_table(actor=cls.manager, table_id=cls.hidden.pk)

    def test_waiter_sees_only_active_tables_and_cannot_mutate_with_residual_permission(self):
        self.waiter.user_permissions.add(
            Permission.objects.get(content_type__app_label="tables", codename="manage_tables")
        )
        self.client.force_login(self.waiter)
        self.assertNotContains(self.client.get(reverse("accounts:dashboard"), follow=True), "Administrar mesas")
        listing = self.client.get(reverse("tables:list"))
        self.assertContains(listing, "Mesa uno")
        self.assertNotContains(listing, "Mesa oculta")
        self.assertEqual(self.client.get(reverse("tables:edit", args=[self.hidden.pk])).status_code, 403)

        for action in ("manage", "edit", "deactivate", "reactivate"):
            with self.subTest(action=action):
                args = [] if action == "manage" else [self.table.pk]
                response = self.client.post(reverse(f"tables:{action}", args=args), TABLE_FIELDS)
                self.assertEqual(response.status_code, 403)
        self.assertEqual(Table.objects.filter(is_active=True).count(), 1)

    def test_manager_role_alone_does_not_grant_catalog_access(self):
        self.manager.groups.clear()
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse("tables:list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tables:manage")).status_code, 403)

    def test_html_crud_and_stale_form(self):
        self.client.force_login(self.manager)
        manage = reverse("tables:manage")
        data = TABLE_FIELDS | {"code": " patio-3 ", "zone": " Patio "}
        self.assertRedirects(self.client.post(manage, data), manage)
        table = Table.objects.get(code="PATIO-3")
        self.assertEqual(table.zone, "Patio")
        edit = reverse("tables:edit", args=[table.pk])
        version = PageResources(self.client.get(edit)).form_version
        self.assertIsNotNone(version)
        payload = data | {"expected_updated_at": version, "name": "Mesa de patio"}
        saved = self.client.post(edit, payload, follow=True)
        self.assertRedirects(saved, manage)
        self.assertContains(saved, "Mesa guardada.")
        conflict = self.client.post(edit, payload | {"name": "Dato desactualizado"})
        self.assertContains(conflict, "Otra operación modificó esta mesa", status_code=409)
        self.assertNotContains(conflict, "Mesa guardada.", status_code=409)
        table.refresh_from_db()
        self.assertEqual(table.name, "Mesa de patio")
        self.assertEqual(AuditEvent.objects.filter(action="table_updated", entity_id=table.pk).count(), 1)
        deactivated = self.client.post(reverse("tables:deactivate", args=[table.pk]), follow=True)
        self.assertRedirects(deactivated, manage)
        self.assertContains(deactivated, "La mesa está dada de baja.")
        self.assertNotContains(self.client.get(reverse("tables:list")), "PATIO-3")
        reactivated = self.client.post(reverse("tables:reactivate", args=[table.pk]), follow=True)
        self.assertRedirects(reactivated, manage)
        self.assertContains(reactivated, "La mesa está activa.")
        self.assertContains(self.client.get(reverse("tables:list")), "PATIO-3")
        duplicate = self.client.post(manage, TABLE_FIELDS | {"code": "m2"})
        self.assertFormError(duplicate.context["form"], "code", "Ya existe una mesa con ese código.")

    def test_catalog_post_requires_csrf_and_assets_are_local(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        manage = reverse("tables:manage")
        response = client.get(manage)
        page = PageResources(response)
        self.assertEqual(page.scripts, ["/static/vendor/htmx.min.js", "/static/vendor/alpine.min.js"])
        self.assertIn("no-store", response["Cache-Control"])
        switch = reverse("tables:deactivate", args=[self.table.pk])
        self.assertEqual(client.get(switch).status_code, 405)
        self.assertEqual(client.post(switch, HTTP_HX_REQUEST="true").status_code, 403)
        self.assertEqual(client.post(switch, HTTP_X_CSRFTOKEN="incorrecto").status_code, 403)
        self.assertEqual(
            client.post(switch, HTTP_HX_REQUEST="true", HTTP_X_CSRFTOKEN=page.csrf_token).status_code,
            302,
        )
        self.assertEqual(
            client.post(
                reverse("tables:reactivate", args=[self.table.pk]),
                {"csrfmiddlewaretoken": page.csrf_token},
            ).status_code,
            302,
        )

    def test_admin_is_read_only_even_on_direct_urls(self):
        self.client.force_login(self.admin)
        listing = reverse("admin:tables_table_changelist")
        detail = reverse("admin:tables_table_change", args=[self.table.pk])
        delete = reverse("admin:tables_table_delete", args=[self.table.pk])
        add = reverse("admin:tables_table_add")
        self.assertContains(self.client.get(listing), "Mesa uno")
        self.assertContains(self.client.get(detail), "Mesa uno")
        for url in (add, delete):
            self.assertEqual(self.client.get(url).status_code, 403)
        for url in (add, delete, detail):
            self.assertEqual(self.client.post(url, TABLE_FIELDS).status_code, 403)
        self.client.post(listing, {"action": "delete_selected", "_selected_action": self.table.pk})
        self.assertTrue(Table.objects.filter(pk=self.table.pk).exists())
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(listing).status_code, 302)
