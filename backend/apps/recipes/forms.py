from decimal import Decimal

from django import forms
from django.forms import BaseFormSet, formset_factory

from apps.accounts.models import User
from apps.audit.services import MAX_BIGINT
from apps.menu.models import Category

from .models import MAX_INGREDIENTS, MAX_MINUTES, MAX_SERVINGS

MAX_RENDERED_FORMS = 200
INGREDIENT_FIELDS = ("name", "quantity_text", "notes")


class RecipeFilters(forms.Form):
    q = forms.CharField(label="Receta o ingrediente", max_length=120, required=False)
    category = forms.TypedChoiceField(label="Categoría de Menú", coerce=int, empty_value=None, required=False)
    kind = forms.ChoiceField(label="Tipo", choices=[("", "Todos"), ("internal", "Interna"), ("menu", "De Menú")], required=False)
    status = forms.ChoiceField(label="Estado", choices=[("", "Todos"), ("active", "Activa"), ("inactive", "Inactiva")], required=False)
    cursor = forms.CharField(max_length=2048, required=False, widget=forms.HiddenInput)

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        categories = Category.objects.order_by("display_order", "name", "id")
        if actor.role == User.Role.WAITER:
            del self.fields["kind"]
            del self.fields["status"]
            categories = categories.filter(is_active=True)
        self.fields["category"].choices = [("", "Todas"), *categories.values_list("id", "name")]


class RecipeContentForm(forms.Form):
    internal_title = forms.CharField(label="Título interno", max_length=160, required=False)
    servings = forms.DecimalField(
        label="Rendimiento", min_value=Decimal("0.01"), max_value=MAX_SERVINGS, max_digits=8, decimal_places=2,
    )
    servings_unit = forms.CharField(label="Unidad de rendimiento", max_length=40, initial="porciones")
    prep_time_minutes = forms.IntegerField(label="Tiempo de preparación en minutos", min_value=1, max_value=MAX_MINUTES)
    preparation = forms.CharField(label="Preparación", max_length=10000, widget=forms.Textarea(attrs={"rows": 6}))
    indications = forms.CharField(label="Indicaciones", max_length=4000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    comments = forms.CharField(label="Comentarios", max_length=4000, required=False, widget=forms.Textarea(attrs={"rows": 3}))


class RecipeCreateForm(RecipeContentForm):
    kind = forms.ChoiceField(label="Tipo de ficha", choices=[("internal", "Receta interna"), ("menu", "Vincular a producto")],
                             initial="internal", widget=forms.RadioSelect)
    menu_product_id = forms.IntegerField(label="Producto de Menú", min_value=1, max_value=MAX_BIGINT,
                                         required=False, widget=forms.Select)
    product_query = forms.CharField(label="Buscar producto de Menú", max_length=120, required=False)

    def clean(self):
        values = super().clean()
        if values.get("kind") == "menu" and values.get("menu_product_id") is None and not self.has_error("menu_product_id"):
            self.add_error("menu_product_id", "Selecciona un producto de Menú.")
        if values.get("kind") == "internal" and values.get("menu_product_id") is not None:
            self.add_error("menu_product_id", "Elige «Sin producto» para una receta interna.")
        return values


class RecipeEditForm(RecipeContentForm):
    expected_updated_at = forms.DateTimeField(widget=forms.HiddenInput)

    def __init__(self, *args, recipe, **kwargs):
        super().__init__(*args, **kwargs)
        if recipe.menu_product_id is not None:
            del self.fields["internal_title"]


class RecipeStateForm(forms.Form):
    is_active = forms.TypedChoiceField(choices=[("1", "Activa"), ("0", "Inactiva")], coerce=lambda value: value == "1")
    expected_updated_at = forms.DateTimeField(widget=forms.HiddenInput)


class IngredientForm(forms.Form):
    name = forms.CharField(label="Ingrediente", max_length=120)
    quantity_text = forms.CharField(label="Cantidad y medida", max_length=60)
    notes = forms.CharField(label="Nota", max_length=160, required=False)


class BaseIngredientFormSet(BaseFormSet):
    ordering_widget = forms.NumberInput(attrs={"min": 1, "inputmode": "numeric"})

    def clean(self):
        initial = self.management_form.cleaned_data["INITIAL_FORMS"]
        total = self.management_form.cleaned_data["TOTAL_FORMS"]
        if not 0 <= initial <= total <= MAX_RENDERED_FORMS:
            raise forms.ValidationError("La cantidad de filas del formulario no es válida.")
        if any(self.errors):
            return
        positions = []
        for row in self.forms:
            values = row.cleaned_data
            if not values or values.get("DELETE"):
                continue
            positions.append(values.get("ORDER"))
            if values.get("ORDER") is None or values["ORDER"] < 1:
                row.add_error("ORDER", "Introduce una posición positiva.")
        if len(positions) != len(set(positions)):
            raise forms.ValidationError("Usa una posición distinta para cada ingrediente.")

    def ingredient_values(self):
        return [{key: row.cleaned_data[key] for key in INGREDIENT_FIELDS} for row in self.ordered_forms]


IngredientFormSet = formset_factory(
    IngredientForm, formset=BaseIngredientFormSet, can_order=True, can_delete=True, extra=0,
    min_num=1, validate_min=True, max_num=MAX_INGREDIENTS, validate_max=True, absolute_max=MAX_RENDERED_FORMS,
)
