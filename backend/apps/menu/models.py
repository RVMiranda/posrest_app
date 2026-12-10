from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower

CATEGORY_NAME_CONSTRAINT = "menu_category_unique_lower_name"
PRODUCT_SKU_CONSTRAINT = "menu_product_unique_lower_sku"
MAX_PRICE = Decimal("99999999.99")


class Category(models.Model):
    name = models.CharField("nombre", max_length=80)
    display_order = models.PositiveIntegerField("orden de visualización", default=0)
    is_active = models.BooleanField("activa", default=True)
    created_at = models.DateTimeField("fecha de alta")
    updated_at = models.DateTimeField("último cambio")

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        default_permissions = ()
        ordering = ("display_order", "name")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(name__regex=r"[^[:space:]]"),
                name="menu_category_non_empty_name",
            ),
            models.UniqueConstraint(Lower("name"), name=CATEGORY_NAME_CONSTRAINT),
        ]

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", verbose_name="categoría",
    )
    name = models.CharField("nombre", max_length=120)
    sku = models.CharField("SKU", max_length=40, blank=True, default="")
    price = models.DecimalField(
        "precio", max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))],
    )
    is_available = models.BooleanField("disponible", default=True)
    is_active = models.BooleanField("activo", default=True)
    created_at = models.DateTimeField("fecha de alta")
    updated_at = models.DateTimeField("último cambio")

    class Meta:
        verbose_name = "producto"
        verbose_name_plural = "productos"
        default_permissions = ()
        permissions = [
            ("view_menu", "Puede consultar el menú"),
            ("manage_menu", "Puede administrar categorías y productos"),
            ("toggle_availability", "Puede cambiar la disponibilidad de productos"),
        ]
        ordering = ("category__display_order", "name", "pk")
        constraints = [
            # PostgreSQL sorts numeric NaN above all finite numbers.
            models.CheckConstraint(
                condition=models.Q(price__gte=0, price__lte=MAX_PRICE),
                name="menu_product_non_negative_price",
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"[^[:space:]]"),
                name="menu_product_non_empty_name",
            ),
            models.UniqueConstraint(
                Lower("sku"), condition=~models.Q(sku=""), name=PRODUCT_SKU_CONSTRAINT,
            ),
        ]

    def __str__(self) -> str:
        return self.name
