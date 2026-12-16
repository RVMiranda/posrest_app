from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.services import sync_role_groups_and_permissions

from .contracts import AUDIT_ACTIONS, AuditAction
from .models import AuditEvent
from .services import record_audit_event

User = get_user_model()


class AuditServiceTests(TransactionTestCase):
    def setUp(self):
        self.actor = User.objects.create_user(username="test_operator")
        self.instant = timezone.now()

    def record(self, **changes):
        values = {
            "actor_id": self.actor.pk,
            "entity_type": "user",
            "entity_id": self.actor.pk,
            "action": "user_created",
            "new_state": "active",
            "occurred_at": self.instant,
        }
        return record_audit_event(**(values | changes))

    def test_event_and_domain_timestamp_match_after_commit(self):
        mexico = ZoneInfo("America/Mexico_City")
        self.instant = datetime(2026, 12, 3, 23, 59, 59, tzinfo=mexico)
        with (
            patch("apps.audit.services.audit_logger.info") as log,
            patch("django.utils.timezone.now", return_value=self.instant + timedelta(seconds=2)),
        ):
            with transaction.atomic():
                User.objects.filter(pk=self.actor.pk).update(date_joined=self.instant)
                event = self.record(occurred_at=self.instant.astimezone(UTC))
                log.assert_not_called()
            log.assert_called_once()
            self.assertEqual(log.call_args.args[-1], self.instant.isoformat())
        self.actor.refresh_from_db()
        event.refresh_from_db()
        self.assertEqual(event.occurred_at, self.actor.date_joined)
        self.assertEqual(event.occurred_at.astimezone(mexico).date(), self.instant.date())

    def test_outside_transaction_is_rejected(self):
        with self.assertRaises(transaction.TransactionManagementError):
            self.record()
        self.assertFalse(AuditEvent.objects.exists())

    def test_outer_rollback_removes_event_and_callback(self):
        with patch("apps.audit.services.audit_logger.info") as log, transaction.atomic():
            self.record()
            transaction.set_rollback(True)
        log.assert_not_called()
        self.assertFalse(AuditEvent.objects.exists())

    def test_savepoint_rollback_discards_only_its_event(self):
        with patch("apps.audit.services.audit_logger.info") as log, transaction.atomic():
            retained = self.record()
            with transaction.atomic():
                self.record()
                transaction.set_rollback(True)
        log.assert_called_once()
        self.assertEqual(list(AuditEvent.objects.values_list("pk", flat=True)), [retained.pk])

    def test_failed_insert_aborts_domain_mutation(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.actor.pk).update(first_name="Reverted")
            self.record(actor_id=self.actor.pk + 100000)
        self.actor.refresh_from_db()
        self.assertEqual(self.actor.first_name, "")
        self.assertFalse(AuditEvent.objects.exists())

    def test_caught_validation_error_still_rolls_back_domain_mutation(self):
        with transaction.atomic():
            User.objects.filter(pk=self.actor.pk).update(first_name="Reverted")
            with self.assertRaises(ValidationError):
                self.record(new_state="unexpected")
        self.actor.refresh_from_db()
        self.assertEqual(self.actor.first_name, "")
        self.assertFalse(AuditEvent.objects.exists())

    def test_system_actor_requires_explicit_action_support(self):
        definition = AuditAction(label="Prueba de sistema", entity_type="user", allows_system_actor=True)
        with (
            patch.dict(AUDIT_ACTIONS, {"test_system": definition}),
            patch("apps.audit.services.audit_logger.info"),
            transaction.atomic(),
        ):
            event = self.record(actor_id=None, action="test_system", new_state=None)
        self.assertIsNone(event.actor_id)

    def test_logger_failure_does_not_remove_committed_event(self):
        with (
            patch("apps.audit.services.audit_logger.info", side_effect=OSError("test failure")),
            self.assertLogs("django.db.backends.base", level="ERROR"),
            transaction.atomic(),
        ):
            event = self.record()
        self.assertTrue(AuditEvent.objects.filter(pk=event.pk).exists())

    def test_validate_actor_entity_states_reason_and_payload_without_logging_secret(self):
        unsafe = "synthetic-value-for-privacy-regression"
        actions = {
            "test_cancelled": AuditAction(
                label="Cancelación de prueba",
                entity_type="user",
                reasons={"duplicate": "Duplicado"},
                metadata_types={"tag": str, "pin_hash": str},
            )
        }
        with (
            patch.dict(AUDIT_ACTIONS, actions),
            patch("apps.audit.services.audit_logger.info") as log,
        ):
            for invalid in (
                {"actor_id": None},
                {"entity_type": "other"},
                {"entity_id": -1},
                {"order_id": 0},
                {"occurred_at": self.instant.replace(tzinfo=None)},
                {"new_state": "invented"},
                {"action": "test_cancelled", "new_state": None},
                {"metadata": {"request": {"pin": unsafe}}},
                {"action": "test_cancelled", "new_state": None, "reason_code": "duplicate", "metadata": {"pin_hash": unsafe}},
                {"action": "test_cancelled", "new_state": None, "reason_code": "duplicate", "metadata": {"tag": "é" * 4096}},
            ):
                with self.subTest(invalid=list(invalid)):
                    with self.assertRaises(ValidationError) as exc, transaction.atomic():
                        self.record(**invalid)
                    self.assertNotIn(unsafe, str(exc.exception))
            log.assert_not_called()
            self.assertFalse(AuditEvent.objects.exists())
            with transaction.atomic():
                safe = self.record(
                    action="test_cancelled",
                    reason_code="duplicate",
                    new_state=None,
                    metadata={"tag": "allowed"},
                )
            self.assertEqual(safe.reason_label, "Duplicado")
            self.assertEqual(safe.metadata, {"tag": "allowed"})
            self.assertNotIn(unsafe, str(log.call_args))


class AuditModelAndPermissionsTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_user(username="audit_actor")
        self.event = AuditEvent.objects.create(
            actor=self.actor,
            action="user_created",
            entity_type="user",
            entity_id=self.actor.pk,
            occurred_at=timezone.now(),
        )

    def test_database_rejects_update_and_delete_for_table_owner(self):
        mutations = (
            lambda: AuditEvent.objects.filter(pk=self.event.pk).update(new_state="inactive"),
            lambda: AuditEvent.objects.filter(pk=self.event.pk).delete(),
        )
        for mutation in mutations:
            with self.assertRaises(DatabaseError) as exc, transaction.atomic():
                mutation()
            self.assertEqual(exc.exception.__cause__.sqlstate, "55000")
        self.assertTrue(AuditEvent.objects.filter(pk=self.event.pk).exists())

    def test_constraints_check_ids_and_metadata_type(self):
        for changes in ({"entity_id": 0}, {"order_id": 0}, {"metadata": ["invalid"]}):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                AuditEvent.objects.create(
                    **({
                        "actor": self.actor,
                        "action": "user_created",
                        "entity_type": "user",
                        "entity_id": self.actor.pk,
                        "occurred_at": timezone.now(),
                    } | changes)
                )

    def test_actor_link_is_retained_after_deactivation(self):
        self.actor.is_active = False
        self.actor.save(update_fields=["is_active"])
        self.event.refresh_from_db()
        self.assertFalse(self.event.actor.is_active)
        with self.assertRaises(ProtectedError):
            self.actor.delete()

    def test_only_custom_permission_is_created_and_sync_is_repeatable(self):
        permissions = Permission.objects.filter(content_type__app_label="audit", content_type__model="auditevent")
        self.assertEqual(list(permissions.values_list("codename", flat=True)), ["view_audit_log"])
        view_permission = permissions.get()
        for _ in range(2):
            groups = sync_role_groups_and_permissions()
            self.assertIn(view_permission, groups[User.Role.ADMIN].permissions.all())
            self.assertIn(view_permission, groups[User.Role.MANAGER].permissions.all())
            self.assertNotIn(view_permission, groups[User.Role.WAITER].permissions.all())

    def test_missing_permission_preserves_existing_groups(self):
        administrator = Group.objects.create(name="Administrador")
        existing = Permission.objects.get(content_type__app_label="accounts", codename="assign_admin_role")
        administrator.permissions.add(existing)
        Permission.objects.filter(content_type__app_label="audit", codename="view_audit_log").delete()
        with self.assertRaises(ImproperlyConfigured):
            sync_role_groups_and_permissions()
        self.assertEqual(list(administrator.permissions.all()), [existing])
        self.assertFalse(Group.objects.filter(name="Gerente").exists())


class AuditViewTests(TestCase):
    def setUp(self):
        groups = sync_role_groups_and_permissions()
        self.manager = User.objects.create_user(username="audit_manager", role=User.Role.MANAGER)
        self.manager.groups.add(groups[User.Role.MANAGER])
        self.admin = User.objects.create_user(username="audit_admin", role=User.Role.ADMIN, is_staff=True)
        self.admin.groups.add(groups[User.Role.ADMIN])
        self.waiter = User.objects.create_user(username="audit_waiter")
        self.waiter.groups.add(groups[User.Role.MANAGER])  # A stale assignment must not grant access.
        self.view_url = reverse("audit:event_list")

    def make_event(self, occurred_at, **changes):
        return AuditEvent.objects.create(
            **({
                "actor": self.manager,
                "action": "user_created",
                "entity_type": "user",
                "entity_id": self.manager.pk,
                "order_id": 12,
                "occurred_at": occurred_at,
            } | changes)
        )

    def test_only_active_authorized_roles_can_read(self):
        self.assertEqual(self.client.get(self.view_url).status_code, 302)
        for user, expected in ((self.manager, 200), (self.admin, 200), (self.waiter, 403)):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.view_url).status_code, expected)
        self.client.force_login(self.waiter)
        self.assertNotContains(self.client.get(reverse("accounts:dashboard"), follow=True), self.view_url)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("accounts:dashboard")), self.view_url)
        self.manager.is_active = False
        self.manager.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(self.view_url).status_code, 302)

    def test_admin_is_read_only_and_requires_custom_permission(self):
        event = self.make_event(timezone.now())
        self.client.force_login(self.admin)
        detail = reverse("admin:audit_auditevent_change", args=[event.pk])
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.post(detail, {}).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:audit_auditevent_add")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:audit_auditevent_delete", args=[event.pk])).status_code, 403)
        self.admin.groups.clear()
        self.assertEqual(self.client.get(detail).status_code, 403)

    def test_date_filters_use_local_midnights_and_preserve_other_filters(self):
        mexico = ZoneInfo("America/Mexico_City")
        start = datetime(2026, 12, 3, 0, 0, tzinfo=mexico)
        self.make_event(start - timedelta(seconds=1))
        expected = self.make_event(start.astimezone(UTC))
        final = self.make_event(start + timedelta(days=1, microseconds=-1))
        self.make_event(start + timedelta(days=1))
        self.make_event(start, order_id=500)
        self.make_event(start, actor=self.admin)
        self.make_event(start, action="user_role_changed")
        self.client.force_login(self.manager)
        response = self.client.get(
            self.view_url,
            {"date": "2026-12-03", "actor": self.manager.pk, "order_id": 12, "action": "user_created"},
        )
        self.assertEqual([event.pk for event in response.context["events"]], [final.pk, expected.pk])

    def test_cursor_breaks_timestamp_ties_and_ignores_newer_rows(self):
        now = timezone.now()
        AuditEvent.objects.bulk_create([
            AuditEvent(action="user_created", entity_type="user", entity_id=index, order_id=12, occurred_at=now)
            for index in range(1, 56)
        ])
        self.client.force_login(self.manager)
        first = self.client.get(self.view_url, {"order_id": 12})
        first_ids = [event.pk for event in first.context["events"]]
        self.assertEqual(len(first_ids), 50)
        new = self.make_event(now + timedelta(seconds=1))
        query = first.context["next_query"]
        second = self.client.get(f"{self.view_url}?{query}")
        second_ids = [event.pk for event in second.context["events"]]
        self.assertEqual(len(second_ids), 5)
        self.assertEqual(set(first_ids).intersection(second_ids), set())
        self.assertNotIn(new.pk, second_ids)
        self.assertEqual(first_ids + second_ids, sorted(first_ids + second_ids, reverse=True))
        tampered = parse_qs(query)
        tampered["order_id"] = ["25"]
        self.assertEqual(self.client.get(f"{self.view_url}?{urlencode(tampered, doseq=True)}").status_code, 400)
        self.assertEqual(self.client.get(self.view_url, {"cursor": "malformed"}).status_code, 400)
        self.assertEqual(self.client.get(self.view_url, {"date": "2026-02-30"}).status_code, 400)

    def test_list_does_not_leak_rejected_payload(self):
        unsafe = "synthetic-secret-must-not-be-rendered"
        with self.assertRaises(ValidationError), transaction.atomic():
            record_audit_event(
                actor_id=self.manager.pk,
                entity_type="user",
                entity_id=self.manager.pk,
                action="user_created",
                new_state="active",
                occurred_at=timezone.now(),
                metadata={"password": unsafe},
            )
        self.client.force_login(self.manager)
        self.assertNotContains(self.client.get(self.view_url), unsafe)
