from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower

TABLE_CODE_CONSTRAINT = "tables_table_unique_lower_code"


class Table(models.Model):
    code = models.CharField("código", max_length=20)
    name = models.CharField("nombre", max_length=80)
    zone = models.CharField("zona", max_length=50, blank=True, default="")
    capacity = models.PositiveSmallIntegerField("capacidad", validators=[MinValueValidator(1)])
    display_order = models.PositiveIntegerField("orden de visualización", default=0)
    is_active = models.BooleanField("activa", default=True)
    created_at = models.DateTimeField("fecha de alta")
    updated_at = models.DateTimeField("último cambio")

    class Meta:
        verbose_name = "mesa"
        verbose_name_plural = "mesas"
        default_permissions = ()
        permissions = [
            ("view_table", "Puede consultar mesas"),
            ("manage_tables", "Puede administrar el catálogo de mesas"),
        ]
        ordering = ("display_order", "code")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(capacity__gt=0), name="tables_table_positive_capacity"
            ),
            models.CheckConstraint(
                condition=models.Q(code__regex=r"[^[:space:]]"),
                name="tables_table_non_empty_code",
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"[^[:space:]]"),
                name="tables_table_non_empty_name",
            ),
            models.UniqueConstraint(Lower("code"), name=TABLE_CODE_CONSTRAINT),
        ]

    def __str__(self) -> str:
        return f"{self.code} · {self.name}"
