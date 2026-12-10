from django import forms

from .contracts import AUDIT_ACTIONS
from .services import MAX_BIGINT


class AuditFilterForm(forms.Form):
    date = forms.DateField(
        label="Fecha operativa",
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    actor = forms.IntegerField(label="ID del actor", required=False, min_value=1, max_value=MAX_BIGINT)
    action = forms.ChoiceField(label="Acción", required=False)
    order_id = forms.IntegerField(label="ID de la orden", required=False, min_value=1, max_value=MAX_BIGINT)
    cursor = forms.CharField(required=False, max_length=2048, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["action"].choices = [("", "Todas")] + [
            (code, definition.label) for code, definition in AUDIT_ACTIONS.items()
        ]

    def filter_values(self) -> dict[str, str]:
        return {
            key: str(value)
            for key, value in self.cleaned_data.items()
            if key != "cursor" and value not in ("", None)
        }
