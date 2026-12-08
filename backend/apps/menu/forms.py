from django import forms
from django.db.models import Q
from django.forms.models import model_to_dict

from .models import Category, Product


class CategoryForm(forms.Form):
    name = Category._meta.get_field("name").formfield()
    display_order = Category._meta.get_field("display_order").formfield()


class CategoryEditForm(CategoryForm):
    expected_updated_at = forms.DateTimeField(label="Versión que se está editando", widget=forms.HiddenInput)

    def __init__(self, data=None, *, category: Category):
        initial = model_to_dict(category, fields=CategoryForm.base_fields)
        initial["expected_updated_at"] = category.updated_at.isoformat()
        super().__init__(data, initial=initial)


class ProductForm(forms.Form):
    category = forms.ModelChoiceField(queryset=Category.objects.none(), label="Categoría")
    name = Product._meta.get_field("name").formfield()
    sku = Product._meta.get_field("sku").formfield()
    price = Product._meta.get_field("price").formfield(min_value=0)

    def __init__(self, *args, current_category_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(
            Q(is_active=True) | Q(pk=current_category_id),
        )


class ProductEditForm(ProductForm):
    expected_updated_at = forms.DateTimeField(label="Versión que se está editando", widget=forms.HiddenInput)

    def __init__(self, data=None, *, product: Product):
        initial = model_to_dict(product, fields=ProductForm.base_fields)
        initial["expected_updated_at"] = product.updated_at.isoformat()
        super().__init__(data, current_category_id=product.category_id, initial=initial)


class AvailabilityForm(forms.Form):
    is_available = forms.TypedChoiceField(
        choices=(("true", "Disponible"), ("false", "Agotado")),
        coerce=lambda value: value == "true",
    )
