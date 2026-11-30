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


class ManagedUserRoleForm(forms.Form):
    role = forms.ChoiceField(label="Rol", choices=User.Role.choices)
