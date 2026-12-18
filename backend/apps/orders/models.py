from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.audit.contracts import ITEM_CANCELLATION_REASONS
from apps.menu.models import MAX_PRICE

CURRENT_ORDER_CONSTRAINT = "orders_order_one_current_per_table"
MAX_ORDER_TOTAL = Decimal("99999999999999.99")
MAX_QUANTITY = 2_147_483_647


class OrderStatus(models.TextChoices):
    OPEN = "open", "Abierta"
    CLOSED = "closed", "Cerrada"
    CANCELLED = "cancelled", "Cancelada"


class PaymentStatus(models.TextChoices):
    UNPAID = "unpaid", "Sin pago"
    PARTIAL = "partial", "Pago parcial"
    PAID = "paid", "Liquidada"
    REVIEW = "review", "Anulación por conciliar"


CURRENT_ORDER = models.Q(
    status__in=[OrderStatus.OPEN, OrderStatus.CLOSED],
    payment_status__in=[PaymentStatus.UNPAID, PaymentStatus.PARTIAL],
)


class Order(models.Model):
    table = models.ForeignKey("tables.Table", models.PROTECT, related_name="orders", verbose_name="mesa")
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, related_name="opened_orders", verbose_name="abierta por",
    )
    status = models.CharField("estado", max_length=16, choices=OrderStatus, default=OrderStatus.OPEN)
    payment_status = models.CharField(
        "estado de pago", max_length=16, choices=PaymentStatus, default=PaymentStatus.UNPAID,
    )
    opened_at = models.DateTimeField("fecha de apertura")
    updated_at = models.DateTimeField("último cambio")
    closed_at = models.DateTimeField("fecha de cierre", null=True, blank=True)
    paid_at = models.DateTimeField("fecha de liquidación", null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+", null=True, blank=True)
    cancellation_reason_code = models.CharField(max_length=32, blank=True, default="")

    class Meta:
        verbose_name = "orden"
        verbose_name_plural = "órdenes"
        default_permissions = ()
        permissions = [
            ("view_order", "Puede consultar órdenes"),
            ("create_order", "Puede abrir órdenes"),
            ("manage_pending_items", "Puede gestionar entradas sin emitir"),
            ("emit_ticket", "Puede emitir comandas"),
            ("record_ticket_print", "Puede registrar impresiones"),
            ("reprint_ticket", "Puede reimprimir comandas"),
            ("mark_delivered", "Puede registrar entregas"),
            ("cancel_sent_item", "Puede retirar entradas enviadas"),
            ("close_order", "Puede cerrar órdenes"),
            ("reopen_order", "Puede reabrir órdenes"),
            ("record_payment", "Puede registrar cobros"),
            ("cancel_order", "Puede cancelar órdenes"),
            ("cancel_pending_payment", "Puede cancelar reservas"),
            ("void_settled_payment", "Puede anular pagos liquidados"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["table"], condition=CURRENT_ORDER, name=CURRENT_ORDER_CONSTRAINT),
            models.CheckConstraint(
                condition=(
                    models.Q(status=OrderStatus.OPEN, closed_at__isnull=True)
                    | models.Q(status=OrderStatus.CLOSED, closed_at__isnull=False)
                    | models.Q(status=OrderStatus.CANCELLED, payment_status=PaymentStatus.UNPAID)
                ),
                name="orders_order_closed_timestamp",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(payment_status__in=[PaymentStatus.PAID, PaymentStatus.REVIEW], status=OrderStatus.CLOSED, paid_at__isnull=False)
                    | models.Q(payment_status__in=[PaymentStatus.UNPAID, PaymentStatus.PARTIAL], paid_at__isnull=True)
                ),
                name="orders_order_paid_timestamp",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=OrderStatus.CANCELLED, cancelled_at__isnull=False, cancelled_by__isnull=False, cancellation_reason_code__in=tuple(ITEM_CANCELLATION_REASONS))
                    | (~models.Q(status=OrderStatus.CANCELLED) & models.Q(cancelled_at__isnull=True, cancelled_by__isnull=True, cancellation_reason_code=""))
                ),
                name="orders_order_cancellation_fields",
            ),
        ]

    def __str__(self):
        return f"Orden {self.pk}"


class PrintStatus(models.TextChoices):
    PENDING = "pending_print", "Pendiente de impresión"
    FAILED = "print_failed", "Impresión sin confirmar"
    PRINTED = "printed", "Impresión confirmada"


class KitchenTicket(models.Model):
    order = models.ForeignKey(Order, models.PROTECT, related_name="tickets", verbose_name="orden")
    number = models.PositiveIntegerField("número", validators=[MinValueValidator(1)])
    idempotency_key = models.UUIDField("clave de emisión")
    table_code_snapshot = models.CharField("código de mesa al emitir", max_length=20)
    emitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, verbose_name="emitida por")
    emitted_at = models.DateTimeField("fecha de emisión")
    updated_at = models.DateTimeField("último cambio")
    print_status = models.CharField("impresión", max_length=16, choices=PrintStatus, default=PrintStatus.PENDING)
    printed_at = models.DateTimeField("primera impresión confirmada", null=True, blank=True)

    class Meta:
        verbose_name = "comanda"
        verbose_name_plural = "comandas"
        default_permissions = ()
        ordering = ("number",)
        constraints = [
            models.CheckConstraint(condition=models.Q(number__gt=0), name="orders_ticket_positive_number"),
            models.UniqueConstraint(fields=["order", "number"], name="orders_ticket_unique_number"),
            models.UniqueConstraint(fields=["order", "idempotency_key"], name="orders_ticket_unique_intent"),
            models.CheckConstraint(
                condition=(
                    models.Q(print_status=PrintStatus.PRINTED, printed_at__isnull=False)
                    | models.Q(print_status__in=[PrintStatus.PENDING, PrintStatus.FAILED], printed_at__isnull=True)
                ),
                name="orders_ticket_print_timestamp",
            ),
        ]

    def __str__(self):
        return f"Comanda {self.order_id}-{self.number}"


class ItemStatus(models.TextChoices):
    PENDING = "pending", "Pendiente"
    IN_PREPARATION = "in_preparation", "En preparación"
    DELIVERED = "delivered", "Entregada"
    CANCELLED = "cancelled", "Cancelada"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, models.PROTECT, related_name="items", verbose_name="orden")
    product = models.ForeignKey("menu.Product", models.PROTECT, verbose_name="producto")
    kitchen_ticket = models.ForeignKey(
        KitchenTicket, models.PROTECT, related_name="items", null=True, blank=True, verbose_name="comanda",
    )
    product_name_snapshot = models.CharField("producto al capturar", max_length=120)
    unit_price_snapshot = models.DecimalField("precio unitario", max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField("cantidad", validators=[MinValueValidator(1)])
    notes = models.CharField("notas para cocina", max_length=255, blank=True, default="")
    status = models.CharField("estado", max_length=16, choices=ItemStatus, default=ItemStatus.PENDING)
    created_at = models.DateTimeField("fecha de captura")
    updated_at = models.DateTimeField("último cambio")
    delivered_at = models.DateTimeField("fecha de entrega", null=True, blank=True)
    delivered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, null=True, blank=True, verbose_name="entregada por",
    )
    cancelled_at = models.DateTimeField("fecha de cancelación", null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, null=True, blank=True,
        related_name="cancelled_order_items", verbose_name="cancelada por",
    )
    cancellation_reason_code = models.CharField(
        "motivo de cancelación", max_length=32, blank=True, default="", choices=tuple(ITEM_CANCELLATION_REASONS.items()),
    )

    class Meta:
        verbose_name = "entrada de orden"
        verbose_name_plural = "entradas de orden"
        default_permissions = ()
        ordering = ("pk",)
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="orders_item_positive_quantity"),
            models.CheckConstraint(
                condition=models.Q(unit_price_snapshot__gte=0, unit_price_snapshot__lte=MAX_PRICE),
                name="orders_item_finite_price",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=ItemStatus.DELIVERED, delivered_at__isnull=False, delivered_by__isnull=False, kitchen_ticket__isnull=False)
                    | models.Q(status=ItemStatus.PENDING, delivered_at__isnull=True, delivered_by__isnull=True)
                    | models.Q(status=ItemStatus.IN_PREPARATION, delivered_at__isnull=True, delivered_by__isnull=True, kitchen_ticket__isnull=False)
                    | (
                        models.Q(status=ItemStatus.CANCELLED, kitchen_ticket__isnull=False)
                        & (
                            models.Q(delivered_at__isnull=True, delivered_by__isnull=True)
                            | models.Q(delivered_at__isnull=False, delivered_by__isnull=False)
                        )
                    )
                ),
                name="orders_item_delivery_fields",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status=ItemStatus.CANCELLED,
                        cancelled_at__isnull=False,
                        cancelled_by__isnull=False,
                        cancellation_reason_code__in=tuple(ITEM_CANCELLATION_REASONS),
                    )
                    | (
                        ~models.Q(status=ItemStatus.CANCELLED)
                        & models.Q(cancelled_at__isnull=True, cancelled_by__isnull=True, cancellation_reason_code="")
                    )
                ),
                name="orders_item_cancellation_fields",
            ),
        ]

    @property
    def is_unissued(self):
        return self.status == ItemStatus.PENDING and self.kitchen_ticket_id is None

    @property
    def can_be_cancelled(self):
        return self.status in {ItemStatus.IN_PREPARATION, ItemStatus.DELIVERED}

    @property
    def subtotal(self):
        return self.unit_price_snapshot * self.quantity

    def __str__(self):
        return f"{self.quantity} × {self.product_name_snapshot}"


class PrintOutcome(models.TextChoices):
    PRINTED = "printed", "Impresión confirmada"
    FAILED = "failed", "Falló la impresión"
    UNCERTAIN = "uncertain", "Resultado incierto"


class KitchenPrintAttempt(models.Model):
    ticket = models.ForeignKey(KitchenTicket, models.PROTECT, related_name="print_attempts", verbose_name="comanda")
    idempotency_key = models.UUIDField("clave del intento")
    number = models.PositiveIntegerField("número de intento", validators=[MinValueValidator(1)])
    outcome = models.CharField("resultado", max_length=12, choices=PrintOutcome)
    is_reprint = models.BooleanField("reimpresión")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, verbose_name="registrado por")
    occurred_at = models.DateTimeField("fecha del resultado")

    class Meta:
        verbose_name = "intento de impresión"
        verbose_name_plural = "intentos de impresión"
        default_permissions = ()
        ordering = ("number",)
        constraints = [
            models.CheckConstraint(condition=models.Q(number__gt=0), name="orders_print_positive_number"),
            models.CheckConstraint(condition=models.Q(outcome__in=PrintOutcome.values), name="orders_print_valid_outcome"),
            models.UniqueConstraint(fields=["ticket", "number"], name="orders_print_unique_number"),
            models.UniqueConstraint(fields=["ticket", "idempotency_key"], name="orders_print_unique_intent"),
        ]

    def __str__(self):
        return f"{self.ticket_id} · {self.number}"

class PaymentRecordStatus(models.TextChoices):
    PENDING = "pending", "Pendiente"
    SETTLED = "settled", "Liquidado"
    VOIDED = "voided", "Cancelado"


class SplitMode(models.TextChoices):
    AMOUNT = "amount", "Por importe"
    ITEMS = "items", "Por productos"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Efectivo"
    CARD = "card", "Tarjeta"
    TRANSFER = "transfer", "Transferencia"


class OrderPayment(models.Model):
    order = models.ForeignKey(Order, models.PROTECT, related_name="payments")
    amount = models.DecimalField("importe", max_digits=16, decimal_places=2)
    split_mode = models.CharField("división", max_length=8, choices=SplitMode)
    status = models.CharField("estado", max_length=8, choices=PaymentRecordStatus)
    method = models.CharField("medio", max_length=10, choices=PaymentMethod, blank=True, default="")
    tendered_amount = models.DecimalField("efectivo recibido", max_digits=16, decimal_places=2, null=True, blank=True)
    change_amount = models.DecimalField("cambio", max_digits=16, decimal_places=2, null=True, blank=True)
    idempotency_key = models.UUIDField()
    part_number = models.PositiveIntegerField(default=1)
    intent = models.JSONField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    settled_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+", null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+", null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    settled_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason_code = models.CharField(max_length=32, default="", blank=True)

    class Meta:
        default_permissions = ()
        ordering = ("pk",)
        constraints = [
            models.UniqueConstraint(fields=["order", "idempotency_key", "part_number"], name="orders_payment_unique_intent_part"),
            models.CheckConstraint(condition=models.Q(amount__gt=0, amount__lte=MAX_ORDER_TOTAL, part_number__gt=0), name="orders_payment_positive_finite"),
            models.CheckConstraint(condition=models.Q(split_mode__in=SplitMode.values), name="orders_payment_split_mode"),
            models.CheckConstraint(
                condition=(
                    models.Q(status__in=[PaymentRecordStatus.PENDING, PaymentRecordStatus.VOIDED], settled_at__isnull=True, settled_by__isnull=True, method="")
                    | models.Q(status__in=[PaymentRecordStatus.SETTLED, PaymentRecordStatus.VOIDED], settled_at__isnull=False, settled_by__isnull=False, method__in=PaymentMethod.values)
                ),
                name="orders_payment_settlement_fields",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=PaymentRecordStatus.VOIDED, cancelled_at__isnull=False, cancelled_by__isnull=False, cancellation_reason_code__in=tuple(ITEM_CANCELLATION_REASONS))
                    | models.Q(status__in=[PaymentRecordStatus.PENDING, PaymentRecordStatus.SETTLED], cancelled_at__isnull=True, cancelled_by__isnull=True, cancellation_reason_code="")
                ),
                name="orders_payment_cancellation_fields",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(tendered_amount__isnull=True, change_amount__isnull=True)
                    | models.Q(
                        method=PaymentMethod.CASH,
                        settled_at__isnull=False,
                        tendered_amount__isnull=False,
                        change_amount__isnull=False,
                        tendered_amount__gte=models.F("amount"),
                        tendered_amount__lte=MAX_ORDER_TOTAL,
                        change_amount=models.F("tendered_amount") - models.F("amount"),
                    )
                ),
                name="orders_payment_cash_tendered_fields",
            ),
        ]

    @property
    def awaiting_reconciliation(self):
        return self.status == PaymentRecordStatus.VOIDED and self.settled_at is not None


class OrderPaymentItem(models.Model):
    payment = models.ForeignKey(OrderPayment, models.PROTECT, related_name="allocations")
    order_item = models.ForeignKey(OrderItem, models.PROTECT, related_name="payment_allocations")
    quantity = models.PositiveIntegerField()
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        default_permissions = ()
        ordering = ("pk",)
        constraints = [
            models.UniqueConstraint(fields=["payment", "order_item"], name="orders_payment_unique_item"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0, unit_price_snapshot__gte=0, unit_price_snapshot__lte=MAX_PRICE), name="orders_allocation_valid_amount"),
        ]


class OperatorPinAttempt(models.Model):
    actor = models.OneToOneField(settings.AUTH_USER_MODEL, models.CASCADE, primary_key=True)
    failures = models.PositiveSmallIntegerField(default=0)
    window_started_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
