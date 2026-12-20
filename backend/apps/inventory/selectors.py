from dataclasses import dataclass
from decimal import Decimal

from apps.menu.models import Category, Product

from .models import InventoryItem


@dataclass(frozen=True)
class LinkedStock:
    item_id: int
    active: bool
    quantity: Decimal
    threshold: Decimal

    @property
    def unavailable(self):
        return not self.active or self.quantity == 0

    @property
    def low(self):
        return self.active and 0 < self.quantity <= self.threshold

    @property
    def badge(self):
        if not self.active:
            return "Agotado · Artículo inactivo"
        if self.unavailable:
            return "Agotado"
        if self.low:
            return f"Stock bajo · Quedan {self.quantity:.0f}"
        return ""


def lock_menu_products(product_ids):
    products = list(Product.objects.select_for_update(no_key=True).filter(pk__in=product_ids).order_by("pk"))
    categories = dict(
        Category.objects.select_for_update(no_key=True).filter(pk__in={p.category_id for p in products}).order_by("pk")
        .values_list("pk", "is_active"),
    )
    return {product.pk: product for product in products}, categories


def stock_by_product(product_ids, *, lock=False):
    linked = InventoryItem.objects.filter(menu_product_id__in=product_ids).order_by("pk")
    if lock:
        # Lock the article set first. Balances are read once all articles are stable; stock writes lock them explicitly.
        list(linked.select_for_update(no_key=True).values_list("pk", flat=True))
    return {
        product_id: LinkedStock(item_id, active, quantity, threshold)
        for product_id, item_id, active, quantity, threshold in linked.values_list(
            "menu_product_id", "pk", "is_active", "balance__stock_quantity", "min_stock_threshold",
        )
    }
