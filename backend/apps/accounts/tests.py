from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from .models import User
from .services import (
    change_user_role,
    create_managed_user,
    deactivate_managed_user,
    reactivate_managed_user,
    sync_role_groups_and_permissions,
    update_managed_user,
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

    def test_database_constraint_blocks_unknown_role(self):
        waiter = User.objects.create_user(username="invalid_role")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=waiter.pk).update(role="unknown")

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
            with self.captureOnCommitCallbacks(execute=True):
                created = create_managed_user(
                    actor=self.manager,
                    username="mesero_nuevo",
                    password="Str0ngPassword!2026",
                    role=User.Role.WAITER,
                )
                deactivate_managed_user(actor=self.manager, target_id=created.pk)
                self.assertEqual(captured.output, [])

        created.refresh_from_db()
        self.assertFalse(created.is_active)
        self.assertFalse(created.is_staff)
        joined = "\n".join(captured.output)
        self.assertIn("user_created", joined)
        self.assertIn("user_deactivated", joined)

    def test_rolled_back_mutations_do_not_log_success(self):
        with (
            self.assertNoLogs("posrest.audit", level="INFO"),
            self.captureOnCommitCallbacks(execute=True),
            transaction.atomic(),
        ):
            created = create_managed_user(
                actor=self.admin,
                username="rolled_back",
                password="Str0ngPassword!2026",
                role=User.Role.WAITER,
            )
            deactivate_managed_user(actor=self.admin, target_id=self.waiter.pk)
            change_user_role(actor=self.admin, target_id=self.manager.pk, new_role=User.Role.WAITER)
            transaction.set_rollback(True)

        self.assertFalse(User.objects.filter(pk=created.pk).exists())
        self.waiter.refresh_from_db()
        self.manager.refresh_from_db()
        self.assertTrue(self.waiter.is_active)
        self.assertEqual(self.manager.role, User.Role.MANAGER)

    def test_unrelated_integrity_error_is_not_a_duplicate_username_error(self):
        with (
            patch.object(User, "save", side_effect=IntegrityError("unexpected constraint")),
            self.assertRaises(IntegrityError),
        ):
            create_managed_user(
                actor=self.admin,
                username="unexpected_failure",
                password="Str0ngPassword!2026",
                role=User.Role.WAITER,
            )
        self.assertFalse(User.objects.filter(username="unexpected_failure").exists())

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
        expected = {
            "Administrador": {
                "assign_admin_role", "manage_staff_users", "view_audit_log", "view_table", "manage_tables",
                "view_menu", "manage_menu", "toggle_availability", "view_inventory", "manage_inventory", "record_waste",
                "review_waste", "view_recipe", "manage_recipes",
            },
            "Gerente": {
                "manage_staff_users", "view_audit_log", "view_table", "manage_tables",
                "view_menu", "manage_menu", "toggle_availability", "view_inventory", "manage_inventory", "record_waste",
                "review_waste", "view_recipe", "manage_recipes",
            },
            "Mesero": {"view_table", "view_menu", "view_recipe"},
        }
        order_permissions = {
            "view_order", "create_order", "manage_pending_items", "emit_ticket",
            "record_ticket_print", "reprint_ticket", "mark_delivered", "close_order",
            "record_payment", "cancel_order", "cancel_pending_payment", "cancel_sent_item",
        }
        for permissions in expected.values():
            permissions.update(order_permissions)
        expected["Administrador"].update({"reopen_order", "void_settled_payment"})
        expected["Gerente"].update({"reopen_order", "void_settled_payment"})
        # An empty role catalog represents a fresh installation after migrations.
        separate_group = Group.objects.create(name="Personal")
        self.manager.groups.set([separate_group])
        Group.objects.filter(name__in=expected).delete()

        def permissions_by_group():
            return {
                group.name: {permission.codename for permission in group.permissions.all()}
                for group in Group.objects.filter(name__in=expected).prefetch_related("permissions")
            }

        call_command("sync_roles")
        self.assertEqual(permissions_by_group(), expected)
        first_ids = dict(Group.objects.filter(name__in=expected).values_list("name", "pk"))
        call_command("sync_roles")
        self.assertEqual(permissions_by_group(), expected)
        self.assertEqual(
            dict(Group.objects.filter(name__in=expected).values_list("name", "pk")),
            first_ids,
        )
        self.assertTrue(self.manager.groups.filter(pk=separate_group.pk).exists())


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

    def test_admin_can_consult_users_but_cannot_mutate_users_or_groups_in_admin(self):
        group = Group.objects.get(name="Gerente")
        self.client.force_login(self.admin)
        for kind, pk in (("accounts_user", self.manager.pk), ("auth_group", group.pk)):
            detail = reverse(f"admin:{kind}_change", args=[pk])
            with self.subTest(kind=kind):
                self.assertEqual(self.client.get(detail).status_code, 200)
                self.assertEqual(self.client.post(detail, {}).status_code, 403)
                self.assertEqual(self.client.get(reverse(f"admin:{kind}_add")).status_code, 403)
                delete = reverse(f"admin:{kind}_delete", args=[pk])
                self.assertEqual(self.client.get(delete).status_code, 403)

        password = reverse("admin:auth_user_password_change", args=[self.manager.pk])
        self.assertEqual(self.client.get(password).status_code, 403)

        secondary = create_managed_user(
            actor=self.admin,
            username="admin_consult",
            password=self.password,
            role=User.Role.ADMIN,
        )
        self.client.force_login(secondary)
        self.assertEqual(self.client.get(reverse("admin:accounts_user_changelist")).status_code, 200)

    def test_operational_role_change_removes_old_role_permissions(self):
        separate_group = Group.objects.create(name="Personal")
        separate_group.permissions.add(
            Permission.objects.get(content_type__app_label="auth", codename="view_group")
        )
        self.manager.groups.add(separate_group)
        edit_url = reverse("accounts:user_edit", args=[self.manager.pk])
        self.client.force_login(self.manager)
        list_response = self.client.get(reverse("accounts:user_list"))
        self.assertEqual(list_response.status_code, 200)
        self.assertNotContains(list_response, "Cambiar rol")
        with self.assertLogs("posrest.audit", level="WARNING") as blocked:
            forged = self.client.post(edit_url, {"username": self.manager.username, "role": User.Role.ADMIN})
        self.assertEqual(forged.status_code, 403)
        self.assertIn("admin_privilege_escalation_blocked", "\n".join(blocked.output))

        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse("accounts:user_list")), "Cambiar rol")
        edit_page = self.client.get(edit_url)
        self.assertContains(edit_page, 'name="role"')
        # Admin editing own account does not see role selector and cannot forge own role change.
        own_edit_url = reverse("accounts:user_edit", args=[self.admin.pk])
        self.assertNotContains(self.client.get(own_edit_url), 'name="role"')
        own_forged = self.client.post(own_edit_url, {"username": self.admin.username, "role": User.Role.WAITER})
        self.assertEqual(own_forged.status_code, 200)
        self.assertContains(own_forged, "El rol de esta cuenta no se puede cambiar.")

        with self.assertLogs("posrest.audit", level="INFO") as captured:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    edit_url,
                    {"username": self.manager.username, "role": User.Role.WAITER},
                )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.assertIn("user_role_changed", "\n".join(captured.output))

        updated_manager = User.objects.get(pk=self.manager.pk)
        self.assertEqual(updated_manager.role, User.Role.WAITER)
        self.assertEqual(
            set(updated_manager.groups.values_list("name", flat=True)),
            {"Mesero", "Personal"},
        )
        self.assertTrue(updated_manager.has_perm("auth.view_group"))
        self.assertFalse(updated_manager.has_perm("accounts.manage_staff_users"))
        self.client.force_login(updated_manager)
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 403)

    def test_waiter_with_a_stale_manager_group_is_denied(self):
        self.waiter.groups.add(Group.objects.get(name="Gerente"))
        self.client.force_login(self.waiter)
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 403)

    def test_deactivate_unknown_user_returns_not_found(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("accounts:user_deactivate", args=[0]))
        self.assertEqual(response.status_code, 404)

    def test_manager_can_deactivate_waiter_from_operational_panel(self):
        self.client.force_login(self.manager)
        url = reverse("accounts:user_deactivate", args=[self.waiter.pk])
        with self.assertLogs("posrest.audit", level="INFO") as captured:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(url)

        self.assertRedirects(response, reverse("accounts:user_list"))
        self.waiter.refresh_from_db()
        self.assertFalse(self.waiter.is_active)
        self.assertIn("user_deactivated", "\n".join(captured.output))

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
            data={"username": self.waiter.username, "password": self.password, "next": reverse("accounts:dashboard")},
        )
        self.assertRedirects(response, reverse("orders:board"))
        self.assertRedirects(self.client.get(reverse("accounts:dashboard")), reverse("orders:board"))

        logout_response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(logout_response, reverse("accounts:login"))

        deep_link = reverse("orders:board") + "?tab=products"
        deep_response = self.client.post(
            reverse("accounts:login"),
            data={"username": self.waiter.username, "password": self.password, "next": deep_link},
        )
        self.assertRedirects(deep_response, deep_link)

    def test_admin_can_edit_own_profile_pin_and_password_keeping_session(self):
        self.client.force_login(self.admin)
        edit_url = reverse("accounts:user_edit", args=[self.admin.pk])
        self.assertContains(self.client.get(reverse("accounts:user_list")), edit_url)

        new_password = "NewAdminPassword!2026"
        new_pin = "48291"
        with self.assertLogs("posrest.audit", level="INFO") as captured:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    edit_url,
                    data={
                        "username": self.admin.username,
                        "first_name": "Ana",
                        "last_name": "Admin",
                        "email": "ana@posrest.local",
                        "new_password": new_password,
                        "confirm_password": new_password,
                        "raw_pin": new_pin,
                    },
                )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.first_name, "Ana")
        self.assertEqual(self.admin.last_name, "Admin")
        self.assertEqual(self.admin.email, "ana@posrest.local")
        self.assertTrue(self.admin.check_password(new_password))
        self.assertTrue(self.admin.check_pin(new_pin))

        logs = "\n".join(captured.output)
        self.assertIn("user_updated", logs)
        self.assertIn("password_changed=True", logs)
        self.assertIn("pin_action=set", logs)
        self.assertNotIn(new_password, logs)
        self.assertNotIn(new_pin, logs)

        # Session stays valid after changing own password.
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 200)

        # Clearing PIN works cleanly.
        with self.assertLogs("posrest.audit", level="INFO") as clear_logs:
            with self.captureOnCommitCallbacks(execute=True):
                clear_response = self.client.post(
                    edit_url,
                    data={
                        "username": self.admin.username,
                        "first_name": "Ana",
                        "last_name": "Admin",
                        "email": "ana@posrest.local",
                        "clear_pin": "on",
                    },
                )
        self.assertRedirects(clear_response, reverse("accounts:user_list"))
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.has_pin)
        self.assertIn("pin_action=cleared", "\n".join(clear_logs.output))

    def test_manager_can_edit_and_reactivate_waiter_but_cannot_touch_admin(self):
        self.client.force_login(self.manager)
        waiter_edit = reverse("accounts:user_edit", args=[self.waiter.pk])
        with self.assertLogs("posrest.audit", level="INFO") as captured:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    waiter_edit,
                    data={
                        "username": "mesero_actualizado",
                        "first_name": "Luis",
                        "last_name": "Pérez",
                        "email": "luis@posrest.local",
                        "raw_pin": "7391",
                    },
                )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.waiter.refresh_from_db()
        self.assertEqual(self.waiter.username, "mesero_actualizado")
        self.assertEqual(self.waiter.get_full_name(), "Luis Pérez")
        self.assertTrue(self.waiter.check_pin("7391"))
        self.assertNotIn("7391", "\n".join(captured.output))

        # Deactivate and reactivate waiter.
        self.client.post(reverse("accounts:user_deactivate", args=[self.waiter.pk]))
        self.waiter.refresh_from_db()
        self.assertFalse(self.waiter.is_active)

        with self.assertLogs("posrest.audit", level="INFO") as reactivated_logs:
            with self.captureOnCommitCallbacks(execute=True):
                reactivate_response = self.client.post(reverse("accounts:user_reactivate", args=[self.waiter.pk]))
        self.assertRedirects(reactivate_response, reverse("accounts:user_list"))
        self.waiter.refresh_from_db()
        self.assertTrue(self.waiter.is_active)
        self.assertIn("user_reactivated", "\n".join(reactivated_logs.output))

        # Manager is blocked from editing or reactivating an admin (both GET and POST).
        admin_edit = reverse("accounts:user_edit", args=[self.admin.pk])
        with self.assertLogs("posrest.audit", level="WARNING") as blocked_logs:
            self.assertEqual(self.client.get(admin_edit).status_code, 403)
            self.assertEqual(
                self.client.post(admin_edit, data={"username": self.admin.username, "raw_pin": "1111"}).status_code,
                403,
            )
            self.assertEqual(self.client.post(reverse("accounts:user_reactivate", args=[self.admin.pk])).status_code, 403)
        self.assertIn("admin_privilege_escalation_blocked", "\n".join(blocked_logs.output))

    def test_secondary_admin_cannot_edit_superuser_but_can_edit_other_admin(self):
        secondary = create_managed_user(
            actor=self.admin,
            username="admin_sec",
            password=self.password,
            role=User.Role.ADMIN,
        )
        third_admin = create_managed_user(
            actor=self.admin,
            username="admin_ter",
            password=self.password,
            role=User.Role.ADMIN,
        )
        self.client.force_login(secondary)
        with self.assertLogs("posrest.audit", level="WARNING"):
            self.assertEqual(self.client.get(reverse("accounts:user_edit", args=[self.admin.pk])).status_code, 403)
        response = self.client.post(
            reverse("accounts:user_edit", args=[third_admin.pk]),
            data={"username": third_admin.username, "first_name": "Tercero", "role": third_admin.role, "raw_pin": "2468"},
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        third_admin.refresh_from_db()
        self.assertTrue(third_admin.check_pin("2468"))

    def test_waiter_is_denied_edit_and_reactivate_endpoints(self):
        self.client.force_login(self.waiter)
        self.assertEqual(self.client.get(reverse("accounts:user_edit", args=[self.waiter.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("accounts:user_reactivate", args=[self.waiter.pk])).status_code, 403)

    def test_edit_validation_errors_never_echo_secrets_and_handle_duplicate_username(self):
        self.waiter.set_pin("1234")
        self.waiter.save(update_fields=["pin_hash"])
        self.client.force_login(self.admin)
        edit_url = reverse("accounts:user_edit", args=[self.waiter.pk])

        # Mismatched passwords + simultaneous pin set/clear.
        bad_secret = "SecretPass!999"
        bad_pin = "8888"
        response = self.client.post(
            edit_url,
            data={
                "username": self.waiter.username,
                "new_password": bad_secret,
                "confirm_password": "OtherPassword!999",
                "raw_pin": bad_pin,
                "clear_pin": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Las contraseñas no coinciden.")
        self.assertContains(response, "No puedes asignar y quitar el PIN operativo al mismo tiempo.")
        self.assertNotContains(response, bad_secret)
        self.assertNotContains(response, bad_pin)

        # Duplicate username returns form error cleanly.
        dup_response = self.client.post(
            edit_url,
            data={"username": self.manager.username, "role": self.waiter.role},
        )
        self.assertEqual(dup_response.status_code, 200)
        self.assertContains(dup_response, "Ya existe un usuario con ese nombre.")

        # Invalid PIN rejected by service and not echoed back.
        invalid_pin_response = self.client.post(
            edit_url,
            data={"username": self.waiter.username, "role": self.waiter.role, "raw_pin": "12ab"},
        )
        self.assertEqual(invalid_pin_response.status_code, 200)
        self.assertContains(invalid_pin_response, "El PIN debe contener entre 4 y 6 dígitos numéricos.")
        self.assertNotContains(invalid_pin_response, "12ab")

    def test_reactivate_unknown_user_and_rollback_behavior(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(reverse("accounts:user_reactivate", args=[0])).status_code, 404)

        deactivate_managed_user(actor=self.admin, target_id=self.waiter.pk)
        with (
            self.assertNoLogs("posrest.audit", level="INFO"),
            self.captureOnCommitCallbacks(execute=True),
            transaction.atomic(),
        ):
            reactivate_managed_user(actor=self.admin, target_id=self.waiter.pk)
            update_managed_user(
                actor=self.admin,
                target_id=self.waiter.pk,
                username=self.waiter.username,
                first_name="Revertido",
                raw_pin="5555",
            )
            transaction.set_rollback(True)

        self.waiter.refresh_from_db()
        self.assertFalse(self.waiter.is_active)
        self.assertEqual(self.waiter.first_name, "")
        self.assertFalse(self.waiter.has_pin)

    def test_service_board_shows_early_missing_pin_notice_until_configured(self):
        board_url = reverse("orders:board")
        self.client.force_login(self.waiter)
        waiter_response = self.client.get(board_url)
        self.assertContains(waiter_response, "Tu cuenta aún no tiene PIN operativo configurado.")
        self.assertNotContains(waiter_response, "Configurar mi PIN")

        self.client.force_login(self.admin)
        admin_response = self.client.get(board_url)
        self.assertContains(admin_response, "Configurar mi PIN")
        self.assertContains(admin_response, reverse("accounts:user_edit", args=[self.admin.pk]))

        update_managed_user(
            actor=self.admin,
            target_id=self.admin.pk,
            username=self.admin.username,
            raw_pin="4321",
        )
        after_response = self.client.get(board_url)
        self.assertNotContains(after_response, "Tu cuenta aún no tiene PIN operativo configurado.")


class ConcurrentUserCreationTests(TransactionTestCase):
    def test_duplicate_simultaneous_posts_create_one_account(self):
        admin = User.objects.create_superuser(username="concurrent_admin")
        original_save = User.save
        both_validated = Barrier(2, timeout=10)
        url = reverse("accounts:user_list")
        data = {
            "username": "concurrent_waiter",
            "password": "Str0ngPassword!2026",
            "role": User.Role.WAITER,
        }

        def wait_after_validation(user, *args, **kwargs):
            if user.username == data["username"] and user.pk is None:
                both_validated.wait()
            return original_save(user, *args, **kwargs)

        def submit_user():
            try:
                client = Client()
                client.force_login(User.objects.get(pk=admin.pk))
                return client.post(url, data)
            finally:
                connections.close_all()

        with patch.object(User, "save", wait_after_validation), ThreadPoolExecutor(2) as pool:
            submissions = [pool.submit(submit_user) for _ in range(2)]
            responses = [submission.result(timeout=20) for submission in submissions]

        responses.sort(key=lambda response: response.status_code)
        self.assertContains(responses[0], "Ya existe un usuario con ese nombre.")
        self.assertEqual(responses[1].status_code, 302)
        self.assertEqual(User.objects.filter(username=data["username"]).count(), 1)
