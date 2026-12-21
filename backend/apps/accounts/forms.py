from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import User


class PosRestLoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Usuario",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    password = forms.CharField(
        label="Contraseña",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class ManagedUserCreateForm(forms.Form):
    username = forms.CharField(label="Usuario", max_length=150)
    first_name = forms.CharField(label="Nombre", max_length=150, required=False)
    last_name = forms.CharField(label="Apellido", max_length=150, required=False)
    email = forms.EmailField(label="Correo electrónico", required=False)
    role = forms.ChoiceField(label="Rol", choices=User.Role.choices)
    password = forms.CharField(
        label="Contraseña",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    raw_pin = forms.CharField(
        label="PIN operativo (opcional, 4 a 6 dígitos)",
        strip=False,
        max_length=6,
        required=False,
        widget=forms.PasswordInput(
            attrs={"inputmode": "numeric", "autocomplete": "off", "placeholder": "Opcional"}
        ),
    )

    def __init__(self, *args, actor: User | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if actor is not None and not actor.is_admin_role:
            self.fields["role"].choices = [
                choice for choice in User.Role.choices if choice[0] != User.Role.ADMIN
            ]


class ManagedUserEditForm(forms.Form):
    username = forms.CharField(label="Usuario", max_length=150)
    first_name = forms.CharField(label="Nombre", max_length=150, required=False)
    last_name = forms.CharField(label="Apellido", max_length=150, required=False)
    email = forms.EmailField(label="Correo electrónico", required=False)
    role = forms.ChoiceField(label="Rol", choices=User.Role.choices)
    new_password = forms.CharField(
        label="Nueva contraseña (opcional)",
        strip=False,
        required=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "placeholder": "Dejar vacío para conservar la actual"}
        ),
    )
    confirm_password = forms.CharField(
        label="Confirmar nueva contraseña",
        strip=False,
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    raw_pin = forms.CharField(
        label="Nuevo PIN operativo (4 a 6 dígitos, opcional)",
        strip=False,
        max_length=6,
        required=False,
        widget=forms.PasswordInput(
            attrs={"inputmode": "numeric", "autocomplete": "off", "placeholder": "Dejar vacío para conservar el actual"}
        ),
    )
    clear_pin = forms.BooleanField(label="Quitar PIN operativo actual", required=False)

    def __init__(self, *args, target: User | None = None, allow_role_change: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if not allow_role_change:
            self.fields.pop("role", None)
        if target is not None and not target.has_pin:
            self.fields.pop("clear_pin", None)

    def clean(self):
        cleaned = super().clean()
        new_password = cleaned.get("new_password") or ""
        confirm_password = cleaned.get("confirm_password") or ""
        if (new_password or confirm_password) and new_password != confirm_password:
            self.add_error("confirm_password", "Las contraseñas no coinciden.")
        if cleaned.get("clear_pin") and cleaned.get("raw_pin"):
            raise forms.ValidationError("No puedes asignar y quitar el PIN operativo al mismo tiempo.")
        return cleaned
