from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import (
    INGREDIENT_FIELDS,
    MAX_RENDERED_FORMS,
    IngredientFormSet,
    RecipeCreateForm,
    RecipeEditForm,
    RecipeFilters,
    RecipeStateForm,
)
from .models import Recipe
from .permissions import can_manage_recipes, require_recipe_manager
from .selectors import PAGE_SIZE, eligible_products, recipe_detail, recipe_page, visible_recipes
from .services import create_recipe, set_recipe_active, update_recipe

CONTENT_FIELDS = ("internal_title", "servings", "servings_unit", "prep_time_minutes", "preparation", "indications", "comments")


@never_cache
@login_required
@require_GET
def index(request):
    visible_recipes(request.user)
    form = RecipeFilters(request.GET, actor=request.user)
    context = {"form": form, "can_manage": can_manage_recipes(request.user)}
    if not form.is_valid():
        return render(request, "recipes/index.html", context, status=400)
    filters = {key: value for key, value in form.cleaned_data.items() if key != "cursor" and value not in ("", None)}
    context["filters_query"] = urlencode(filters)
    try:
        rows, next_token = recipe_page(request.user, filters, form.cleaned_data["cursor"])
    except ValidationError as exc:
        form.add_error(None, exc)
        return render(request, "recipes/index.html", context, status=400)
    context["recipes"] = rows
    if next_token:
        context["next_query"] = urlencode({**filters, "cursor": next_token})
    return render(request, "recipes/index.html", context)


def _show_detail(request, pk, *, printable=False, state_error="", status=200):
    try:
        recipe, ingredients = recipe_detail(request.user, pk)
    except Recipe.DoesNotExist as exc:
        raise Http404 from exc
    except ValidationError as exc:
        return render(request, "recipes/conflict.html", {"error": exc.messages[0], "recipe_id": pk}, status=409)
    template = "recipes/print.html" if printable else "recipes/detail.html"
    return render(request, template, {
        "recipe": recipe, "ingredients": ingredients, "can_manage": can_manage_recipes(request.user), "error": state_error,
    }, status=status)


@never_cache
@login_required
@require_GET
def detail(request, pk):
    return _show_detail(request, pk)


@never_cache
@login_required
@require_GET
def print_recipe(request, pk):
    return _show_detail(request, pk, printable=True)


def _set_product_options(form):
    query = str(form["product_query"].value() or "").strip()[:120]
    options = list(eligible_products(query).values_list("id", "name", "category__name")[:PAGE_SIZE])
    field = form.fields["menu_product_id"]
    try:
        selected = field.clean(form["menu_product_id"].value())
    except ValidationError:
        selected = None
    retained = []
    if selected and all(pk != selected for pk, _, _ in options):
        retained = list(eligible_products("").filter(pk=selected).values_list("id", "name", "category__name"))
        if not retained:
            retained = [(selected, "Selección anterior no disponible", "")]
        options = options[:PAGE_SIZE - 1]
    field.widget.choices = [("", "Sin producto"), *[
        (pk, f"{name} · {category}" if category else name) for pk, name, category in retained + options
    ]]
    return len(options)


def _add_row(formset):
    management = formset.management_form
    if management.is_valid():
        initial = management.cleaned_data["INITIAL_FORMS"]
        total = management.cleaned_data["TOTAL_FORMS"]
        if 0 <= initial <= total < MAX_RENDERED_FORMS:
            data = formset.data.copy()
            data[formset.add_prefix("TOTAL_FORMS")] = str(total + 1)
            return IngredientFormSet(data, initial=formset.initial, prefix=formset.prefix), ""
    return formset, "No se pudo agregar una fila. Revisa el límite y el estado del formulario."


def _form_error(form, exc):
    if hasattr(exc, "error_dict"):
        for field, errors in exc.error_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, exc)
    return 409 if getattr(exc, "code", None) == "conflict" else 200


def _editor(request, recipe=None, ingredients=()):
    form_data = request.POST if request.method == "POST" else None
    if recipe is None:
        form = RecipeCreateForm(form_data)
    else:
        initial = {field: getattr(recipe, field) for field in CONTENT_FIELDS}
        initial["expected_updated_at"] = recipe.updated_at.isoformat()
        form = RecipeEditForm(form_data, recipe=recipe, initial=initial)
    rows = [{key: getattr(entry, key) for key in INGREDIENT_FIELDS} for entry in ingredients]
    formset = IngredientFormSet(form_data, initial=rows, prefix="ingredients")
    found_products = _set_product_options(form) if recipe is None else 0
    status, error, draft_only = 200, "", False
    if form_data is not None:
        intent = form_data.get("intent", "save")
        if intent == "add_row":
            formset, error = _add_row(formset)
            draft_only = not error
        elif intent == "search_product" and recipe is None:
            draft_only = True
        elif intent != "save":
            status, error = 400, "La acción solicitada no es válida."
        else:
            form_valid = form.is_valid()
            formset_valid = formset.is_valid()
            if form_valid and formset_valid:
                values = {key: form.cleaned_data[key] for key in CONTENT_FIELDS if key in form.cleaned_data}
                values["ingredients"] = formset.ingredient_values()
                try:
                    if recipe is None:
                        saved = create_recipe(actor=request.user, menu_product_id=form.cleaned_data["menu_product_id"], **values)
                    else:
                        saved = update_recipe(actor=request.user, recipe_id=recipe.pk,
                                              expected_updated_at=form.cleaned_data["expected_updated_at"], **values)
                except Recipe.DoesNotExist as exc:
                    raise Http404 from exc
                except ValidationError as exc:
                    status = _form_error(form, exc)
                else:
                    messages.success(request, "Ficha guardada en el recetario.")
                    return redirect("recipes:detail", pk=saved.pk)
    # Render the bound draft without validating unfilled fields during an interface action.
    context = {
        "recipe": recipe, "form": form, "formset": formset, "product_count": found_products,
        "error": error, "draft_only": draft_only, "conflict": status == 409,
    }
    return render(request, "recipes/editor.html", context, status=status)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def create(request):
    require_recipe_manager(request.user)
    return _editor(request)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    require_recipe_manager(request.user)
    if request.method == "GET":
        try:
            recipe, ingredients = recipe_detail(request.user, pk)
        except Recipe.DoesNotExist as exc:
            raise Http404 from exc
        except ValidationError as exc:
            return render(request, "recipes/conflict.html", {"error": exc.messages[0], "recipe_id": pk}, status=409)
    else:
        recipe = get_object_or_404(Recipe.objects.select_related("menu_product"), pk=pk)
        ingredients = list(recipe.ingredients.all())
    return _editor(request, recipe, ingredients)


@never_cache
@login_required
@require_POST
def state(request, pk):
    require_recipe_manager(request.user)
    form = RecipeStateForm(request.POST)
    if not form.is_valid():
        return _show_detail(request, pk, status=400, state_error="El estado o la versión de la receta no son válidos.")
    try:
        set_recipe_active(actor=request.user, recipe_id=pk, **form.cleaned_data)
    except Recipe.DoesNotExist as exc:
        raise Http404 from exc
    except ValidationError as exc:
        return _show_detail(request, pk, status=409, state_error=exc.messages[0])
    messages.success(request, "Estado de la receta actualizado.")
    return redirect("recipes:detail", pk=pk)
