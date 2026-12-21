from uuid import uuid4

from django import forms
from django.core.validators import RegexValidator
from django.db.models import Q

from apps.audit.contracts import INVENTORY_WASTE_REASONS
from apps.menu.models import Product

from .models import (
    MAX_COST,
    MAX_STOCK,
    InventoryItem,
    ItemType,
    MovementType,
    ReviewStatus,
    Supplier,
)


class CatalogForm(forms.ModelForm):
    expected_updated_at = forms.DateTimeField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["expected_updated_at"].required = True
            self.initial["expected_updated_at"] = self.instance.updated_at.isoformat()


class SupplierForm(CatalogForm):
    class Meta:
        model = Supplier
        fields = ("name", "contact_info")


class ItemForm(CatalogForm):
    class Meta:
        model = InventoryItem
        fields = ("code", "name", "item_type", "unit", "supplier", "unit_cost", "min_stock_threshold")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["supplier"].queryset = Supplier.objects.filter(Q(is_active=True) | Q(pk=self.instance.supplier_id))


class CatalogStateForm(forms.Form):
    expected_updated_at = forms.DateTimeField(widget=forms.HiddenInput)


class MenuLinkForm(CatalogStateForm):
    menu_product = forms.ModelChoiceField(
        label="Producto del menú", queryset=Product.objects.none(), required=False, empty_label="Sin vínculo",
    )

    def __init__(self, *args, item, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.update(expected_updated_at=item.updated_at.isoformat(), menu_product=item.menu_product_id)
        self.fields["menu_product"].queryset = Product.objects.filter(
            Q(is_active=True, category__is_active=True, inventoryitem__isnull=True) | Q(pk=item.menu_product_id),
        ).order_by("name", "pk")


class WasteResolutionForm(forms.Form):
    status = forms.ChoiceField(label="Decisión", choices=[("", "Selecciona una decisión"),
        (ReviewStatus.WASTE, "Confirmar merma"), (ReviewStatus.RESTOCKED, "Reingresar al almacén")])
    notes = forms.CharField(label="Nota operativa", max_length=255, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    raw_pin = forms.CharField(
        label="PIN operativo", max_length=6, strip=False,
        validators=[RegexValidator(r"\A[0-9]{4,6}\Z", "Introduce de 4 a 6 dígitos.")],
        widget=forms.PasswordInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )


class InventoryFilterForm(forms.Form):
    q = forms.CharField(label="Código o nombre", required=False, max_length=120)
    item_type = forms.ChoiceField(label="Tipo", choices=[("", "Todos los tipos"), *ItemType.choices], required=False)
    supplier = forms.ModelChoiceField(
        label="Proveedor", queryset=Supplier.objects.all(), required=False, empty_label="Todos los proveedores",
    )
    stock = forms.ChoiceField(
        label="Estado", choices=[("", "Todos los estados"), ("low", "Stock bajo"), ("empty", "Agotado"),
                                 ("inactive", "Inactivos")], required=False,
    )


class MovementForm(forms.Form):
    idempotency_key = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)
    quantity = forms.DecimalField(label="Cantidad", max_digits=12, decimal_places=3, min_value=0, max_value=MAX_STOCK)
    notes = forms.CharField(label="Nota operativa", max_length=255, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, kind, item, **kwargs):
        super().__init__(*args, **kwargs)
        if kind == MovementType.ENTRY:
            self.fields["unit_cost"] = forms.DecimalField(
                label="Nuevo costo unitario", max_digits=10, decimal_places=2, min_value=0, max_value=MAX_COST,
                required=False, help_text="En blanco conserva el costo vigente.",
            )
            self.order_fields(["idempotency_key", "quantity", "unit_cost", "notes"])
            return
        self.fields["reason_code"] = forms.ChoiceField(
            label="Motivo", choices=[("", "Selecciona un motivo"), *INVENTORY_WASTE_REASONS.items()],
        )
        self.fields["raw_pin"] = forms.CharField(
            label="PIN operativo", required=kind == MovementType.WASTE, max_length=6, strip=False,
            validators=[RegexValidator(r"\A[0-9]{4,6}\Z", "Introduce de 4 a 6 dígitos.")],
            widget=forms.PasswordInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
        )
        if kind == MovementType.ADJUSTMENT:
            self.fields["expected_revision"] = forms.IntegerField(
                min_value=0, max_value=(1 << 63) - 1, widget=forms.HiddenInput, initial=item.balance.revision,
            )
            self.fields["quantity"].label = "Existencia objetivo"
            self.fields["raw_pin"].help_text = "Obligatorio cuando el ajuste reduce la existencia."
        self.order_fields(["idempotency_key", "expected_revision", "quantity", "reason_code", "notes", "raw_pin"])
