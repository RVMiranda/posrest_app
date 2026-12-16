from decimal import Decimal
from uuid import uuid4

from django import forms
from django.core.validators import RegexValidator

from apps.audit.contracts import ITEM_CANCELLATION_REASONS, ORDER_REOPEN_REASONS

from .models import MAX_ORDER_TOTAL, ItemStatus, PaymentMethod


class PinForm(forms.Form):
    raw_pin = forms.CharField(
        label="PIN operativo", strip=False, max_length=6,
        validators=[RegexValidator(r"\A[0-9]{4,6}\Z", "Introduce de 4 a 6 dígitos.")],
        widget=forms.PasswordInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )


class ReasonPinForm(PinForm):
    reason_code = forms.ChoiceField(label="Motivo", choices=[("", "Selecciona un motivo"), *ITEM_CANCELLATION_REASONS.items()])


class ReopenForm(PinForm):
    reason_code = forms.ChoiceField(label="Motivo", choices=[("", "Selecciona un motivo"), *ORDER_REOPEN_REASONS.items()])


class SettleForm(PinForm):
    method = forms.ChoiceField(label="Medio de pago", choices=[("", "Selecciona un medio"), *PaymentMethod.choices])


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
        for item in order.items.exclude(status=ItemStatus.CANCELLED):
            self.fields[f"item_{item.pk}"] = forms.IntegerField(
                label=f"{item.product_name_snapshot} · hasta {item.quantity} unidades · {item.unit_price_snapshot:.2f} por unidad",
                min_value=0, max_value=item.quantity, required=False,
                widget=forms.NumberInput(attrs={"data-unit-cents": int(item.unit_price_snapshot * 100)}),
            )

    def clean(self):
        cleaned = super().clean()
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
