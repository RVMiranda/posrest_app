from django import forms
from django.forms.models import model_to_dict

from .models import Table


class TableForm(forms.Form):
    code = Table._meta.get_field("code").formfield()
    name = Table._meta.get_field("name").formfield()
    zone = Table._meta.get_field("zone").formfield()
    capacity = Table._meta.get_field("capacity").formfield(min_value=1)
    display_order = Table._meta.get_field("display_order").formfield()


class TableEditForm(TableForm):
    expected_updated_at = forms.DateTimeField(
        label="Versión que se está editando",
        widget=forms.HiddenInput,
    )

    def __init__(self, data=None, *, table: Table):
        initial = model_to_dict(table, fields=TableForm.base_fields)
        initial["expected_updated_at"] = table.updated_at.isoformat()
        super().__init__(data, initial=initial)
