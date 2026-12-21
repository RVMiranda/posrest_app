from decimal import Decimal
from uuid import uuid4

from django import forms
from django.core.validators import RegexValidator

from apps.audit.contracts import ITEM_CANCELLATION_REASONS, ORDER_REOPEN_REASONS

from .models import MAX_ORDER_TOTAL, ItemStatus, PaymentMethod
from .payments import remaining_item_quantities


class PinForm(forms.Form):
    raw_pin = forms.CharField(
        label="PIN operativo", strip=False, max_length=6,
        validators=[RegexValidator(r"\A[0-9]{4,6}\Z", "Introduce de 4 a 6 dígitos.")],
        widget=forms.PasswordInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )


class ReasonPinForm(PinForm):
    reason_code = forms.ChoiceField(label="Motivo", choices=[("", "Selecciona un motivo"), *ITEM_CANCELLATION_REASONS.items()])
    field_order = ["reason_code", "raw_pin"]


class ReopenForm(PinForm):
    reason_code = forms.ChoiceField(label="Motivo", choices=[("", "Selecciona un motivo"), *ORDER_REOPEN_REASONS.items()])
    field_order = ["reason_code", "raw_pin"]


class SettleForm(PinForm):
    method = forms.ChoiceField(label="Medio de pago", choices=[("", "Selecciona un medio"), *PaymentMethod.choices])
    tendered_amount = forms.DecimalField(
        label="Efectivo recibido (opcional)",
        max_digits=16,
        decimal_places=2,
        min_value=Decimal("0.01"),
        max_value=MAX_ORDER_TOTAL,
        required=False,
        widget=forms.NumberInput(
            attrs={
                "inputmode": "decimal",
                "step": "0.01",
                "min": "0.01",
                "placeholder": "Monto entregado por el cliente",
            }
        ),
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("method") != PaymentMethod.CASH and cleaned.get("tendered_amount") is not None:
            self.add_error("tendered_amount", "El efectivo recibido solo aplica para pagos en efectivo.")
        return cleaned


class PaymentIntentForm(forms.Form):
    idempotency_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class AmountForm(PaymentIntentForm):
    amount = forms.DecimalField(label="Importe", max_digits=16, decimal_places=2, min_value=Decimal("0.01"), max_value=MAX_ORDER_TOTAL)


class DirectPaymentForm(AmountForm, SettleForm):
    pass


class EqualSplitForm(PaymentIntentForm):
    parts = forms.IntegerField(label="Número de partes", min_value=2, max_value=100)
    expected_updated_at = forms.DateTimeField(widget=forms.HiddenInput)

    def __init__(self, data=None, *, order):
        super().__init__(data, initial={"expected_updated_at": order.updated_at.isoformat()})


class ItemsPaymentForm(PaymentIntentForm):
    def __init__(self, *args, order, **kwargs):
        super().__init__(*args, **kwargs)
        remaining = remaining_item_quantities(order)
        self.has_available_items = False
        for item in order.items.exclude(status=ItemStatus.CANCELLED):
            available = remaining.get(item.pk, 0)
            if available <= 0:
                continue
            self.has_available_items = True
            unit_label = "disponible" if available == 1 else "disponibles"
            availability = (
                f"{available} de {item.quantity} {unit_label}"
                if available < item.quantity
                else f"{available} {unit_label}"
            )
            self.fields[f"item_{item.pk}"] = forms.IntegerField(
                label=f"{item.product_name_snapshot} · {availability} · ${item.unit_price_snapshot:.2f} c/u",
                min_value=0,
                max_value=available,
                required=False,
                widget=forms.NumberInput(
                    attrs={"data-unit-cents": int(item.unit_price_snapshot * 100), "min": 0, "max": available}
                ),
            )

    def clean(self):
        cleaned = super().clean()
        if not self.has_available_items:
            raise forms.ValidationError(
                "Todas las unidades ya están asignadas a otros subpagos. Usa cobro o apartado por importe."
            )
        if any(key.startswith("item_") and key not in self.fields for key in self.data):
            raise forms.ValidationError("La selección incluye entradas que no están disponibles en esta orden.")
        return cleaned

    def payment_fields(self):
        fields = {key: value for key, value in self.cleaned_data.items() if not key.startswith("item_")}
        fields["item_quantities"] = {
            int(key.removeprefix("item_")): quantity
            for key, quantity in self.cleaned_data.items() if key.startswith("item_") and quantity
        }
        return fields


class DirectItemsPaymentForm(ItemsPaymentForm, SettleForm):
    pass
