import re

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

PIN_REGEX = re.compile(r"^\d{4,6}$")


class OperatorPinAttempt(models.Model):
    actor = models.OneToOneField("accounts.User", models.CASCADE, primary_key=True)
    failures = models.PositiveSmallIntegerField(default=0)
    window_started_at = models.DateTimeField()

    class Meta:
        db_table = "orders_operatorpinattempt"
        default_permissions = ()


class UserManager(DjangoUserManager):
    def create_user(self, username, email=None, password=None, **extra_fields):
        role = extra_fields.setdefault("role", User.Role.WAITER)
        if role != User.Role.ADMIN:
            extra_fields["is_staff"] = False
            extra_fields["is_superuser"] = False
        return super().create_user(username, email=email, password=password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields["role"] = User.Role.ADMIN
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrador"
        MANAGER = "manager", "Gerente"
        WAITER = "waiter", "Mesero"

    role = models.CharField(
        "rol",
        max_length=20,
        choices=Role.choices,
        default=Role.WAITER,
    )
    pin_hash = models.CharField(
        "hash de PIN operativo",
        max_length=128,
        blank=True,
        default="",
        help_text="PIN numérico opcional de 4 a 6 dígitos almacenado con hash.",
    )
    updated_at = models.DateTimeField("última actualización", auto_now=True)

    objects = UserManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        permissions = [
            ("manage_staff_users", "Puede dar de alta y baja usuarios no administradores"),
            ("assign_admin_role", "Puede asignar el rol de administrador"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=["admin", "manager", "waiter"]),
                name="accounts_user_valid_role",
            ),
            models.CheckConstraint(
                condition=Q(is_staff=False, is_superuser=False) | Q(role="admin"),
                name="accounts_user_only_admin_can_be_staff",
            ),
        ]

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def has_pin(self) -> bool:
        return bool(self.pin_hash)

    def set_pin(self, raw_pin: str) -> None:
        if not raw_pin or not PIN_REGEX.match(raw_pin):
            raise ValidationError("El PIN debe contener entre 4 y 6 dígitos numéricos.")
        self.pin_hash = make_password(raw_pin)

    def check_pin(self, raw_pin: str) -> bool:
        if not self.pin_hash or not raw_pin or not PIN_REGEX.match(raw_pin):
            return False
        return check_password(raw_pin, self.pin_hash)

    def clear_pin(self) -> None:
        self.pin_hash = ""
