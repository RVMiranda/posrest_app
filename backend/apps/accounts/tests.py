from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .models import User
from .services import (
    change_user_role,
    create_managed_user,
    deactivate_managed_user,
    sync_role_groups_and_permissions,
)


class UserModelAndConstraintsTests(TestCase):
    def test_create_superuser_sets_admin_role_and_staff(self):
        admin_user = User.objects.create_superuser(
            username="root_admin",
            email="admin@posrest.local",
            password="Str0ngPassword!2026",
        )
        self.assertEqual(admin_user.role, User.Role.ADMIN)
        self.assertTrue(admin_user.is_staff)
        self.assertTrue(admin_user.is_superuser)
        self.assertTrue(admin_user.is_admin_role)

    def test_database_constraint_blocks_non_admin_staff(self):
        waiter = User.objects.create_user(
            username="mesero_1",
            password="Str0ngPassword!2026",
            role=User.Role.WAITER,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.filter(pk=waiter.pk).update(is_staff=True)

    def test_optional_pin_hashing_and_validation(self):
        waiter = User.objects.create_user(
            username="mesero_pin",
            password="Str0ngPassword!2026",
            role=User.Role.WAITER,
        )
        self.assertFalse(waiter.has_pin)
        self.assertFalse(waiter.check_pin("1234"))

        with self.assertRaises(ValidationError):
            waiter.set_pin("123")
        with self.assertRaises(ValidationError):
            waiter.set_pin("12ab")
        with self.assertRaises(ValidationError):
            waiter.set_pin("1234567")

        waiter.set_pin("4829")
        waiter.save()
        self.assertTrue(waiter.has_pin)
        self.assertNotEqual(waiter.pin_hash, "4829")
        self.assertTrue(waiter.check_pin("4829"))
        self.assertFalse(waiter.check_pin("0000"))

        waiter.clear_pin()
        waiter.save()
        self.assertFalse(waiter.has_pin)


class AccountsAuthorizationAndAuditTests(TestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.admin = User.objects.create_superuser(
            username="admin_main",
            password="Str0ngPassword!2026",
        )
        self.manager = create_managed_user(
            actor=self.admin,
            username="gerente_1",
            password="Str0ngPassword!2026",
            role=User.Role.MANAGER,
        )
        self.waiter = create_managed_user(
            actor=self.manager,
            username="mesero_2",
            password="Str0ngPassword!2026",
            role=User.Role.WAITER,
            raw_pin="192837",
        )

    def test_manager_can_create_and_deactivate_waiter_with_audit_logs(self):
        with self.assertLogs("posrest.audit", level="INFO") as captured:
            created = create_managed_user(
                actor=self.manager,
                username="mesero_nuevo",
                password="Str0ngPassword!2026",
                role=User.Role.WAITER,
            )
            deactivate_managed_user(actor=self.manager, target_id=created.pk)

        created.refresh_from_db()
        self.assertFalse(created.is_active)
        self.assertFalse(created.is_staff)
        joined = "\n".join(captured.output)
        self.assertIn("user_created", joined)
        self.assertIn("user_deactivated", joined)

    def test_manager_cannot_create_promote_or_deactivate_admin(self):
        with self.assertLogs("posrest.audit", level="WARNING"):
            with self.assertRaises(PermissionDenied):
                create_managed_user(
                    actor=self.manager,
                    username="admin_falso",
                    password="Str0ngPassword!2026",
                    role=User.Role.ADMIN,
                )

        with self.assertRaises(PermissionDenied):
            change_user_role(
                actor=self.manager,
                target_id=self.manager.pk,
                new_role=User.Role.ADMIN,
            )

        with self.assertRaises(PermissionDenied):
            change_user_role(
                actor=self.manager,
                target_id=self.waiter.pk,
                new_role=User.Role.ADMIN,
            )

        with self.assertRaises(PermissionDenied):
            deactivate_managed_user(actor=self.manager, target_id=self.admin.pk)

    def test_admin_can_create_another_admin(self):
        second_admin = create_managed_user(
            actor=self.admin,
            username="admin_2",
            password="Str0ngPassword!2026",
            role=User.Role.ADMIN,
        )
        self.assertEqual(second_admin.role, User.Role.ADMIN)
        self.assertTrue(second_admin.is_staff)
        self.assertFalse(second_admin.is_superuser)

    def test_waiter_cannot_manage_users(self):
        with self.assertRaises(PermissionDenied):
            create_managed_user(
                actor=self.waiter,
                username="otro_mesero",
                password="Str0ngPassword!2026",
                role=User.Role.WAITER,
            )

    def test_sync_roles_management_command_is_idempotent(self):
        call_command("sync_roles")
        call_command("sync_roles")


class AccountsViewsAndAdminAccessTests(TestCase):
    def setUp(self):
        sync_role_groups_and_permissions()
        self.password = "Str0ngPassword!2026"
        self.admin = User.objects.create_superuser(username="admin_web", password=self.password)
        self.manager = create_managed_user(
            actor=self.admin,
            username="gerente_web",
            password=self.password,
            role=User.Role.MANAGER,
        )
        self.waiter = create_managed_user(
            actor=self.manager,
            username="mesero_web",
            password=self.password,
            role=User.Role.WAITER,
        )

    def test_only_admin_can_access_django_admin(self):
        admin_url = reverse("admin:index")

        self.client.force_login(self.waiter)
        response = self.client.get(admin_url)
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.manager)
        response = self.client.get(admin_url)
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.admin)
        response = self.client.get(admin_url)
        self.assertEqual(response.status_code, 200)

    def test_waiter_gets_403_on_user_management_view(self):
        self.client.force_login(self.waiter)
        response = self.client.get(reverse("accounts:user_list"))
        self.assertEqual(response.status_code, 403)

    def test_manager_forged_post_for_admin_role_gets_403(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("accounts:user_list"),
            data={
                "username": "forged_admin",
                "role": User.Role.ADMIN,
                "password": self.password,
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="forged_admin").exists())

    def test_login_and_logout_flow(self):
        response = self.client.post(
            reverse("accounts:login"),
            data={"username": self.waiter.username, "password": self.password},
        )
        self.assertRedirects(response, reverse("accounts:dashboard"))

        logout_response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(logout_response, reverse("accounts:login"))
