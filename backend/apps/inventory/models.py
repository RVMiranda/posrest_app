from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Floor, Lower

from apps.audit.contracts import INVENTORY_WASTE_REASONS, ITEM_CANCELLATION_REASONS

MAX_STOCK = Decimal("999999999.999")
MAX_COST = Decimal("99999999.99")
CANONICAL_TEXT = r"^[^[:space:]](.*[^[:space:]])?$"


class ItemType(models.TextChoices):
    COUNTABLE = "countable", "Producto contable"
    INGREDIENT = "ingredient", "Insumo"
    SUPPLY = "supply", "Suministro"


class MeasurementUnit(models.TextChoices):
    PIECE = "piece", "Pieza"
    KILOGRAM = "kg", "Kilogramo"
    GRAM = "g", "Gramo"
    LITER = "l", "Litro"
    MILLILITER = "ml", "Mililitro"
    PACK = "pack", "Paquete"


class MovementType(models.TextChoices):
    ENTRY = "entry", "Entrada"
    WASTE = "waste", "Merma"
    ADJUSTMENT = "adjustment", "Ajuste"
    SALE = "sale", "Venta"
    SALE_REVERSAL = "sale_reversal", "Reversión de venta"


class Supplier(models.Model):
    name = models.CharField("nombre", max_length=120)
    contact_info = models.CharField("contacto operativo", max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        verbose_name = "proveedor"
        verbose_name_plural = "proveedores"
        default_permissions = ()
        ordering = ("name", "pk")
        constraints = [
            models.UniqueConstraint(Lower("name"), name="inventory_supplier_unique_name"),
            models.CheckConstraint(condition=Q(name__regex=CANONICAL_TEXT), name="inventory_supplier_trimmed"),
        ]

    def __str__(self):
        return self.name


class InventoryItem(models.Model):
    code = models.CharField("código", max_length=40)
    name = models.CharField("nombre", max_length=120)
    item_type = models.CharField("tipo", max_length=16, choices=ItemType)
    unit = models.CharField("unidad", max_length=8, choices=MeasurementUnit)
    supplier = models.ForeignKey(Supplier, models.PROTECT, null=True, blank=True, verbose_name="proveedor")
    menu_product = models.OneToOneField("menu.Product", models.PROTECT, null=True, blank=True)
    unit_cost = models.DecimalField("costo unitario", max_digits=10, decimal_places=2)
    min_stock_threshold = models.DecimalField("existencia mínima", max_digits=12, decimal_places=3, default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        verbose_name = "artículo de inventario"
        verbose_name_plural = "artículos de inventario"
        default_permissions = ()
        permissions = [
            ("view_inventory", "Puede consultar inventario y kardex"),
            ("manage_inventory", "Puede administrar el catálogo y registrar entradas"),
            ("record_waste", "Puede registrar mermas y ajustes"),
        ]
        ordering = ("code", "pk")
        constraints = [
            models.UniqueConstraint(Lower("code"), name="inventory_item_unique_code"),
            models.CheckConstraint(
                condition=Q(code__regex=CANONICAL_TEXT, name__regex=CANONICAL_TEXT), name="inventory_item_trimmed",
            ),
            models.CheckConstraint(condition=Q(item_type__in=ItemType.values), name="inventory_item_valid_type"),
            models.CheckConstraint(condition=Q(unit__in=MeasurementUnit.values), name="inventory_item_valid_unit"),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0, unit_cost__lte=MAX_COST), name="inventory_item_valid_cost",
            ),
            models.CheckConstraint(
                condition=Q(min_stock_threshold__gte=0, min_stock_threshold__lte=MAX_STOCK)
                & (~Q(unit=MeasurementUnit.PIECE) | Q(min_stock_threshold=Floor("min_stock_threshold"))),
                name="inventory_item_valid_threshold",
            ),
            models.CheckConstraint(
                condition=Q(menu_product__isnull=True) | Q(item_type=ItemType.COUNTABLE, unit=MeasurementUnit.PIECE),
                name="inventory_item_valid_menu_link",
            ),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"


class InventoryBalance(models.Model):
    item = models.OneToOneField(InventoryItem, models.PROTECT, primary_key=True, related_name="balance")
    stock_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    revision = models.PositiveBigIntegerField(default=0)

    class Meta:
        verbose_name = "saldo de inventario"
        verbose_name_plural = "saldos de inventario"
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=Q(stock_quantity__gte=0, stock_quantity__lte=MAX_STOCK), name="inventory_balance_valid_stock",
            ),
        ]


class InventoryMovement(models.Model):
    item = models.ForeignKey(InventoryItem, models.PROTECT, related_name="movements")
    movement_type = models.CharField(max_length=16, choices=MovementType)
    quantity_delta = models.DecimalField(max_digits=12, decimal_places=3)
    stock_before = models.DecimalField(max_digits=12, decimal_places=3)
    stock_after = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=8, choices=MeasurementUnit)
    unit_cost_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    occurred_at = models.DateTimeField()
    reason_code = models.CharField(max_length=32, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    idempotency_key = models.UUIDField()
    intent_fingerprint = models.CharField(max_length=64)
    reference_order_id = models.PositiveBigIntegerField(null=True, blank=True)
    reference_order_item_id = models.PositiveBigIntegerField(null=True, blank=True)
    source_sale = models.ForeignKey("self", models.PROTECT, null=True, blank=True, related_name="reversals")

    @property
    def reason_label(self):
        return INVENTORY_WASTE_REASONS.get(self.reason_code, self.reason_code)

    class Meta:
        verbose_name = "movimiento de inventario"
        verbose_name_plural = "movimientos de inventario"
        default_permissions = ()
        ordering = ("-occurred_at", "-pk")
        indexes = [
            models.Index(fields=("item", "-occurred_at", "-id"), name="inventory_kardex_item_idx"),
            models.Index(fields=("-occurred_at", "-id"), name="inventory_kardex_time_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=("item", "idempotency_key"), name="inventory_movement_unique_intent"),
            models.UniqueConstraint(
                fields=("reference_order_item_id",), condition=Q(movement_type=MovementType.SALE),
                name="inventory_unique_sale_line",
            ),
            models.UniqueConstraint(
                fields=("source_sale",), condition=Q(movement_type=MovementType.SALE_REVERSAL),
                name="inventory_unique_sale_reversal",
            ),
            models.CheckConstraint(
                condition=Q(quantity_delta__gte=-MAX_STOCK, quantity_delta__lte=MAX_STOCK,
                            stock_before__gte=0, stock_before__lte=MAX_STOCK, stock_after__gte=0,
                            stock_after__lte=MAX_STOCK, stock_after=F("stock_before") + F("quantity_delta"),
                            unit_cost_snapshot__gte=0, unit_cost_snapshot__lte=MAX_COST),
                name="inventory_movement_valid_amounts",
            ),
            models.CheckConstraint(
                condition=Q(unit__in=MeasurementUnit.values) & (
                    ~Q(unit=MeasurementUnit.PIECE) | Q(quantity_delta=Floor("quantity_delta"),
                                                       stock_before=Floor("stock_before"),
                                                       stock_after=Floor("stock_after"))
                ),
                name="inventory_movement_valid_unit",
            ),
            models.CheckConstraint(
                condition=(
                    Q(movement_type__in=[MovementType.ENTRY, MovementType.SALE_REVERSAL], quantity_delta__gt=0)
                    | Q(movement_type__in=[MovementType.WASTE, MovementType.SALE], quantity_delta__lt=0)
                    | (Q(movement_type=MovementType.ADJUSTMENT) & ~Q(quantity_delta=0))
                ),
                name="inventory_movement_valid_sign",
            ),
            models.CheckConstraint(
                condition=(
                    Q(movement_type=MovementType.SALE, source_sale__isnull=True,
                      reference_order_id__isnull=False, reference_order_item_id__isnull=False,
                      reference_order_id__gt=0, reference_order_item_id__gt=0)
                    | Q(movement_type=MovementType.SALE_REVERSAL, source_sale__isnull=False,
                        reference_order_id__isnull=True, reference_order_item_id__isnull=True)
                    | Q(movement_type__in=[MovementType.ENTRY, MovementType.WASTE, MovementType.ADJUSTMENT],
                        source_sale__isnull=True, reference_order_id__isnull=True, reference_order_item_id__isnull=True)
                ),
                name="inventory_movement_valid_origin",
            ),
            models.CheckConstraint(
                condition=(
                    Q(movement_type__in=[MovementType.WASTE, MovementType.ADJUSTMENT],
                      reason_code__in=INVENTORY_WASTE_REASONS)
                    | Q(movement_type__in=[MovementType.ENTRY, MovementType.SALE, MovementType.SALE_REVERSAL],
                        reason_code="")
                ),
                name="inventory_movement_valid_reason",
            ),
        ]


class ReviewStatus(models.TextChoices):
    PENDING = "pending_review", "Por revisar"
    WASTE = "confirmed_waste", "Merma confirmada"
    RESTOCKED = "restocked", "Reingresado"


class InventoryWasteReview(models.Model):
    source_sale = models.OneToOneField(InventoryMovement, models.PROTECT, related_name="waste_review")
    status = models.CharField(max_length=16, choices=ReviewStatus, default=ReviewStatus.PENDING)
    reason_code = models.CharField(max_length=32, choices=ITEM_CANCELLATION_REASONS)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="inventory_reviews_created")
    created_at = models.DateTimeField()
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, related_name="inventory_reviews_resolved", null=True, blank=True,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "revisión de merma"
        verbose_name_plural = "revisiones de merma"
        default_permissions = ()
        permissions = [("review_waste", "Puede revisar y resolver mermas por cancelación")]
        ordering = ("-created_at", "-pk")
        indexes = [models.Index(fields=("status", "-created_at", "-id"), name="inventory_review_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(status=ReviewStatus.PENDING, resolved_by__isnull=True, resolved_at__isnull=True, resolution_note="")
                    | Q(status__in=[ReviewStatus.WASTE, ReviewStatus.RESTOCKED], resolved_by__isnull=False,
                        resolved_at__isnull=False, resolved_at__gte=F("created_at"))
                ), name="inventory_review_resolution_fields",
            ),
            models.CheckConstraint(
                condition=Q(reason_code__in=ITEM_CANCELLATION_REASONS), name="inventory_review_valid_reason",
            ),
        ]

    @property
    def reason_label(self):
        return ITEM_CANCELLATION_REASONS[self.reason_code]

    @property
    def quantity(self):
        return -self.source_sale.quantity_delta
