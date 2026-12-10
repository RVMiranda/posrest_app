from datetime import datetime
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from psycopg.errors import UniqueViolation

from apps.accounts.models import User
from apps.audit.services import record_audit_event

from .models import CATEGORY_NAME_CONSTRAINT, PRODUCT_SKU_CONSTRAINT, Category, Product
from .permissions import can_manage_menu, can_toggle_availability

CATALOG_CONFLICTS = {
    (Category._meta.db_table, CATEGORY_NAME_CONSTRAINT): ("name", "Ya existe una categoría con ese nombre."),
    (Product._meta.db_table, PRODUCT_SKU_CONSTRAINT): ("sku", "Ya existe un producto con ese SKU."),
}


def _require_manager(actor: User) -> None:
    if not can_manage_menu(actor):
        raise PermissionDenied("No tienes permiso para administrar el menú.")


def _require_current_version(item: Category | Product, expected_updated_at: datetime) -> None:
    if item.updated_at != expected_updated_at:
        raise ValidationError(
            "Otra operación modificó este registro. Vuelve a abrir la edición para cargar los datos actuales.",
            code="stale",
        )


def _save_catalog_item(item: Category | Product, **options) -> None:
    try:
        with transaction.atomic():
            item.save(**options)
    except IntegrityError as exc:
        cause = exc.__cause__
        if isinstance(cause, UniqueViolation):
            conflict = CATALOG_CONFLICTS.get((cause.diag.table_name, cause.diag.constraint_name))
            if conflict:
                field, message = conflict
                raise ValidationError({field: message}) from exc
        raise


def _record(
    actor: User, item: Category | Product, action: str, *,
    previous_state: str | None = None, new_state: str, metadata: dict,
) -> None:
    record_audit_event(
        actor_id=actor.pk,
        action=action,
        entity_type=item._meta.model_name,
        entity_id=item.pk,
        previous_state=previous_state,
        new_state=new_state,
        occurred_at=item.updated_at,
        metadata=metadata,
    )


def _active_state(active: bool) -> str:
    return "active" if active else "inactive"


def _availability_state(available: bool) -> str:
    return "available" if available else "unavailable"


def _lock_active_category(category_id: int) -> Category:
    # Mutations of existing products lock the product before locking the destination category.
    category = Category.objects.select_for_update().filter(pk=category_id).first()
    if category is None or not category.is_active:
        raise ValidationError({"category": "Selecciona una categoría activa."})
    return category


def _validated_price(price: Decimal) -> Decimal:
    if not isinstance(price, Decimal) or not price.is_finite():
        raise ValidationError({"price": "Introduce un importe válido."})
    try:
        price = Product._meta.get_field("price").clean(price, None)
    except ValidationError as exc:
        raise ValidationError({"price": exc}) from exc
    return price.copy_abs() if price.is_zero() else price


@transaction.atomic
def create_category(*, actor: User, name: str, display_order: int) -> Category:
    _require_manager(actor)
    category = Category(name=name.strip(), display_order=display_order)
    category.clean_fields(exclude={"created_at", "updated_at"})
    category.created_at = category.updated_at = timezone.now()
    _save_catalog_item(category, force_insert=True)
    _record(actor, category, "category_created", new_state="active", metadata={"name": category.name})
    return category


@transaction.atomic
def update_category(
    *, actor: User, category_id: int, expected_updated_at: datetime, name: str, display_order: int,
) -> Category:
    _require_manager(actor)
    category = Category.objects.select_for_update().get(pk=category_id)
    _require_current_version(category, expected_updated_at)
    name = name.strip()
    if (category.name, category.display_order) == (name, display_order):
        return category

    category.name = name
    category.display_order = display_order
    category.clean_fields()
    category.updated_at = timezone.now()
    _save_catalog_item(category, update_fields=["name", "display_order", "updated_at"])
    state = _active_state(category.is_active)
    _record(
        actor, category, "category_updated", previous_state=state, new_state=state,
        metadata={"name": category.name},
    )
    return category


@transaction.atomic
def set_category_active(*, actor: User, category_id: int, is_active: bool) -> Category:
    _require_manager(actor)
    if type(is_active) is not bool:
        raise ValidationError("Selecciona un estado de categoría válido.")
    category = Category.objects.select_for_update().get(pk=category_id)
    if category.is_active == is_active:
        return category

    category.is_active = is_active
    category.updated_at = timezone.now()
    category.save(update_fields=["is_active", "updated_at"])
    _record(
        actor, category, "category_reactivated" if is_active else "category_deactivated",
        previous_state=_active_state(not is_active), new_state=_active_state(is_active),
        metadata={"name": category.name},
    )
    return category


@transaction.atomic
def create_product(
    *, actor: User, category_id: int, name: str, sku: str, price: Decimal,
) -> Product:
    _require_manager(actor)
    product = Product(
        category=_lock_active_category(category_id),
        name=name.strip(),
        sku=sku.strip().upper(),
        price=_validated_price(price),
    )
    product.clean_fields(exclude={"category", "price", "created_at", "updated_at"})
    product.created_at = product.updated_at = timezone.now()
    _save_catalog_item(product, force_insert=True)
    _record(
        actor, product, "product_created", new_state="active",
        metadata={"name": product.name, "price": f"{product.price:.2f}", "category_id": product.category_id},
    )
    return product


@transaction.atomic
def update_product(
    *, actor: User, product_id: int, expected_updated_at: datetime, category_id: int,
    name: str, sku: str, price: Decimal,
) -> Product:
    _require_manager(actor)
    product = Product.objects.select_for_update().get(pk=product_id)
    _require_current_version(product, expected_updated_at)
    name = name.strip()
    sku = sku.strip().upper()
    price = _validated_price(price)
    previous_price = product.price
    details_changed = (product.name, product.sku, product.category_id) != (name, sku, category_id)
    price_changed = previous_price != price
    if not details_changed and not price_changed:
        return product

    if category_id != product.category_id:
        product.category = _lock_active_category(category_id)
    product.name = name
    product.sku = sku
    product.price = price
    product.clean_fields(exclude={"category", "price"})
    product.updated_at = timezone.now()
    _save_catalog_item(product, update_fields=["category", "name", "sku", "price", "updated_at"])
    state = _active_state(product.is_active)
    if details_changed:
        _record(
            actor, product, "product_updated", previous_state=state, new_state=state,
            metadata={"name": product.name, "category_id": product.category_id},
        )
    if price_changed:
        _record(
            actor, product, "product_price_changed", previous_state=state, new_state=state,
            metadata={"previous_price": f"{previous_price:.2f}", "new_price": f"{product.price:.2f}"},
        )
    return product


@transaction.atomic
def set_product_active(*, actor: User, product_id: int, is_active: bool) -> Product:
    _require_manager(actor)
    if type(is_active) is not bool:
        raise ValidationError("Selecciona un estado de producto válido.")
    product = Product.objects.select_for_update().get(pk=product_id)
    if product.is_active == is_active:
        return product
    if is_active:
        _lock_active_category(product.category_id)

    product.is_active = is_active
    product.updated_at = timezone.now()
    product.save(update_fields=["is_active", "updated_at"])
    _record(
        actor, product, "product_reactivated" if is_active else "product_deactivated",
        previous_state=_active_state(not is_active), new_state=_active_state(is_active),
        metadata={"name": product.name},
    )
    return product


@transaction.atomic
def set_product_availability(*, actor: User, product_id: int, is_available: bool) -> Product:
    if not can_toggle_availability(actor):
        raise PermissionDenied("No tienes permiso para cambiar la disponibilidad.")
    if type(is_available) is not bool:
        raise ValidationError("Selecciona un estado de disponibilidad válido.")

    product = Product.objects.select_for_update().get(pk=product_id)
    if not product.is_active:
        raise ValidationError("El producto debe estar activo para cambiar su disponibilidad.")
    _lock_active_category(product.category_id)
    if product.is_available == is_available:
        return product

    product.is_available = is_available
    product.updated_at = timezone.now()
    product.save(update_fields=["is_available", "updated_at"])
    _record(
        actor, product, "product_availability_changed",
        previous_state=_availability_state(not is_available), new_state=_availability_state(is_available),
        metadata={"name": product.name},
    )
    return product
