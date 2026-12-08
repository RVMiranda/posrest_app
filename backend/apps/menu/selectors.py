from django.db.models import QuerySet

from .models import Product


def available_products() -> QuerySet[Product]:
    return Product.objects.filter(
        is_active=True, is_available=True, category__is_active=True,
    ).select_related("category").order_by("category__display_order", "category__name", "name", "pk")
