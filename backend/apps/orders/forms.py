from django import forms
from django.db.models import Q

from apps.audit.contracts import ITEM_CANCELLATION_REASONS
from apps.menu.selectors import available_products

from .models import MAX_QUANTITY, PrintOutcome


class OrderItemForm(forms.Form):
    product = forms.ModelChoiceField(queryset=available_products(), label="Producto")
    quantity = forms.IntegerField(label="Cantidad", min_value=1, max_value=MAX_QUANTITY, initial=1)
    notes = forms.CharField(
        label="Notas para cocina", max_length=255, required=False, widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, data=None, *, item=None):
        initial = None
        if item is not None:
            initial = {
                "product": item.product_id, "quantity": item.quantity, "notes": item.notes,
                "expected_updated_at": item.updated_at.isoformat(),
            }
        super().__init__(data, initial=initial)
        if item is not None:
            # Preserve the captured product even if the catalog no longer offers it.
            products = self.fields["product"].queryset.model.objects
            self.fields["product"].queryset = products.filter(
                Q(pk=item.product_id) | Q(pk__in=available_products().order_by().values("pk")),
            )


class OrderItemVersionForm(forms.Form):
    expected_updated_at = forms.DateTimeField(label="Versión de la entrada", widget=forms.HiddenInput)


class OrderItemEditForm(OrderItemForm, OrderItemVersionForm):
    pass


class EmitTicketForm(forms.Form):
    item_ids = forms.Field(widget=forms.CheckboxSelectMultiple, label="Entradas")
    idempotency_key = forms.UUIDField(widget=forms.HiddenInput)

    def clean_item_ids(self):
        field = forms.IntegerField(min_value=1, max_value=(1 << 63) - 1)
        return [field.clean(pk) for pk in self.cleaned_data["item_ids"]]


class CancelItemForm(forms.Form):
    reason_code = forms.ChoiceField(label="Motivo", choices=[("", "Selecciona un motivo"), *ITEM_CANCELLATION_REASONS.items()])


class RecordPrintForm(forms.Form):
    idempotency_key = forms.UUIDField(widget=forms.HiddenInput)
    is_reprint = forms.TypedChoiceField(choices=(("0", "Impresión"), ("1", "Reimpresión")), coerce=lambda value: value == "1")
    outcome = forms.ChoiceField(choices=PrintOutcome.choices)
