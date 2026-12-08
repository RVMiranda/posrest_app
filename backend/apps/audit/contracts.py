from dataclasses import dataclass, field


@dataclass(frozen=True)
class AuditAction:
    label: str
    entity_type: str
    previous_states: frozenset[str | None] = frozenset({None})
    new_states: frozenset[str | None] = frozenset({None})
    reasons: dict[str, str] = field(default_factory=dict)
    metadata_types: dict[str, type] = field(default_factory=dict)
    allows_system_actor: bool = False


AUDIT_ACTIONS = {
    "table_created": AuditAction(
        label="Alta de mesa",
        entity_type="table",
        new_states=frozenset({"active"}),
        metadata_types={"code": str, "capacity": int},
    ),
    "table_updated": AuditAction(
        label="Edición de mesa",
        entity_type="table",
        previous_states=frozenset({"active", "inactive"}),
        new_states=frozenset({"active", "inactive"}),
        metadata_types={"code": str, "capacity": int},
    ),
    "table_deactivated": AuditAction(
        label="Baja de mesa",
        entity_type="table",
        previous_states=frozenset({"active"}),
        new_states=frozenset({"inactive"}),
        metadata_types={"code": str},
    ),
    "table_reactivated": AuditAction(
        label="Reactivación de mesa",
        entity_type="table",
        previous_states=frozenset({"inactive"}),
        new_states=frozenset({"active"}),
        metadata_types={"code": str},
    ),
    "category_created": AuditAction(
        label="Alta de categoría",
        entity_type="category",
        new_states=frozenset({"active"}),
        metadata_types={"name": str},
    ),
    "category_updated": AuditAction(
        label="Edición de categoría",
        entity_type="category",
        previous_states=frozenset({"active", "inactive"}),
        new_states=frozenset({"active", "inactive"}),
        metadata_types={"name": str},
    ),
    "category_deactivated": AuditAction(
        label="Baja de categoría",
        entity_type="category",
        previous_states=frozenset({"active"}),
        new_states=frozenset({"inactive"}),
        metadata_types={"name": str},
    ),
    "category_reactivated": AuditAction(
        label="Reactivación de categoría",
        entity_type="category",
        previous_states=frozenset({"inactive"}),
        new_states=frozenset({"active"}),
        metadata_types={"name": str},
    ),
    "product_created": AuditAction(
        label="Alta de producto",
        entity_type="product",
        new_states=frozenset({"active"}),
        metadata_types={"name": str, "price": str, "category_id": int},
    ),
    "product_updated": AuditAction(
        label="Edición de producto",
        entity_type="product",
        previous_states=frozenset({"active", "inactive"}),
        new_states=frozenset({"active", "inactive"}),
        metadata_types={"name": str, "category_id": int},
    ),
    "product_price_changed": AuditAction(
        label="Cambio de precio de producto",
        entity_type="product",
        previous_states=frozenset({"active", "inactive"}),
        new_states=frozenset({"active", "inactive"}),
        metadata_types={"previous_price": str, "new_price": str},
    ),
    "product_availability_changed": AuditAction(
        label="Cambio de disponibilidad de producto",
        entity_type="product",
        previous_states=frozenset({"available", "unavailable"}),
        new_states=frozenset({"available", "unavailable"}),
        metadata_types={"name": str},
    ),
    "product_deactivated": AuditAction(
        label="Baja de producto",
        entity_type="product",
        previous_states=frozenset({"active"}),
        new_states=frozenset({"inactive"}),
        metadata_types={"name": str},
    ),
    "product_reactivated": AuditAction(
        label="Reactivación de producto",
        entity_type="product",
        previous_states=frozenset({"inactive"}),
        new_states=frozenset({"active"}),
        metadata_types={"name": str},
    ),
    "user_created": AuditAction(
        label="Alta de usuario",
        entity_type="user",
        new_states=frozenset({"active"}),
    ),
    "user_deactivated": AuditAction(
        label="Baja de usuario",
        entity_type="user",
        previous_states=frozenset({"active"}),
        new_states=frozenset({"inactive"}),
    ),
    "user_role_changed": AuditAction(
        label="Cambio de rol de usuario",
        entity_type="user",
        previous_states=frozenset({"admin", "manager", "waiter"}),
        new_states=frozenset({"admin", "manager", "waiter"}),
    ),
}
