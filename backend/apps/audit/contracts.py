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
    requires_all_metadata: bool = False
    preserves_state: bool = False
    forbids_order_id: bool = False
    requires_order_id: bool = False
    optional_metadata_types: dict[str, type] = field(default_factory=dict)


ITEM_CANCELLATION_REASONS = {
    "wrong_preparation": "Mala preparación",
    "wrong_order": "Orden incorrecta",
    "customer_changed_mind": "Cambio solicitado por cliente",
    "late_food": "Comida fuera de tiempo",
    "spoiled_food": "Alimento en mal estado",
    "other": "Otro",
}


ORDER_REOPEN_REASONS = {
    "additional_request": "Pedido adicional",
    "correction": "Corrección operativa",
    "other": "Otro",
}

INVENTORY_WASTE_REASONS = {
    "expired": "Caducidad",
    "damaged": "Daño o rotura",
    "spill": "Derrame",
    "preparation_loss": "Merma de preparación",
    "physical_count": "Ajuste por conteo físico",
    "other": "Otro",
}


def inventory_catalog_actions(entity, labels, metadata, *, update_metadata=None):
    active = frozenset({"active"})
    inactive = frozenset({"inactive"})
    either = active | inactive
    transitions = {
        "created": (frozenset({None}), active),
        "updated": (either, either),
        "deactivated": (active, inactive),
        "reactivated": (inactive, active),
    }
    return {
        f"{entity}_{action}": AuditAction(
            label, entity, *transitions[action], metadata_types=metadata,
            requires_all_metadata=True, preserves_state=action == "updated", forbids_order_id=True,
            optional_metadata_types=(update_metadata or {}) if action == "updated" else {},
        )
        for action, label in labels.items()
    }


def inventory_movement_action(label, *, reasons_required=False):
    return AuditAction(
        label, "inventory_movement",
        reasons=INVENTORY_WASTE_REASONS if reasons_required else {},
        metadata_types={"item_id": int, "quantity_delta": str, "stock_after": str, "unit_cost": str},
        requires_all_metadata=True, forbids_order_id=True,
    )


RECIPE_AUDIT_OPTIONS = {
    "entity_type": "recipe",
    "requires_all_metadata": True,
    "forbids_order_id": True,
    "optional_metadata_types": {"product_id": int},
}

AUDIT_ACTIONS = {
    "recipe_created": AuditAction(
        "Alta de receta", new_states=frozenset({"active"}),
        metadata_types={"recipe_type": str, "ingredient_count": int}, **RECIPE_AUDIT_OPTIONS,
    ),
    "recipe_updated": AuditAction(
        "Edición de receta", previous_states=frozenset({"active", "inactive"}),
        new_states=frozenset({"active", "inactive"}), preserves_state=True,
        metadata_types={"recipe_type": str, "ingredient_count": int}, **RECIPE_AUDIT_OPTIONS,
    ),
    "recipe_deactivated": AuditAction(
        "Baja de receta", previous_states=frozenset({"active"}), new_states=frozenset({"inactive"}),
        metadata_types={"recipe_type": str}, **RECIPE_AUDIT_OPTIONS,
    ),
    "recipe_reactivated": AuditAction(
        "Reactivación de receta", previous_states=frozenset({"inactive"}), new_states=frozenset({"active"}),
        metadata_types={"recipe_type": str}, **RECIPE_AUDIT_OPTIONS,
    ),
    **inventory_catalog_actions("supplier", {
        "created": "Alta de proveedor", "updated": "Edición de proveedor",
        "deactivated": "Baja de proveedor", "reactivated": "Reactivación de proveedor",
    }, {"name": str}),
    **inventory_catalog_actions("inventory_item", {
        "created": "Alta de artículo", "updated": "Edición de artículo",
        "deactivated": "Baja de artículo", "reactivated": "Reactivación de artículo",
    }, {"code": str, "item_type": str, "unit": str}, update_metadata={
        "previous_menu_product_id": int, "new_menu_product_id": int,
    }),
    "inventory_entry_recorded": inventory_movement_action("Entrada de inventario"),
    "inventory_waste_recorded": inventory_movement_action("Merma de inventario", reasons_required=True),
    "inventory_adjustment_recorded": inventory_movement_action("Ajuste de inventario", reasons_required=True),
    "inventory_sale_deducted": AuditAction(
        "Descuento por comanda", "inventory_movement", requires_order_id=True, requires_all_metadata=True,
        metadata_types={"item_id": int, "order_item_id": int, "quantity_delta": str, "stock_after": str},
    ),
    "inventory_waste_review_created": AuditAction(
        "Merma enviada a revisión", "inventory_waste_review", new_states=frozenset({"pending_review"}),
        reasons=ITEM_CANCELLATION_REASONS, requires_order_id=True, requires_all_metadata=True,
        metadata_types={"source_sale_id": int, "quantity": str},
    ),
    "inventory_waste_confirmed": AuditAction(
        "Merma confirmada", "inventory_waste_review", previous_states=frozenset({"pending_review"}),
        new_states=frozenset({"confirmed_waste"}), requires_order_id=True, requires_all_metadata=True,
        metadata_types={"source_sale_id": int, "quantity": str},
    ),
    "inventory_sale_reversed": AuditAction(
        "Reingreso de unidades", "inventory_waste_review", previous_states=frozenset({"pending_review"}),
        new_states=frozenset({"restocked"}), requires_order_id=True, requires_all_metadata=True,
        metadata_types={"source_sale_id": int, "movement_id": int, "quantity_delta": str, "stock_after": str},
    ),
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
    "order_opened": AuditAction(
        label="Apertura de orden",
        entity_type="order",
        new_states=frozenset({"open"}),
        metadata_types={"table_id": int},
    ),
    "item_added": AuditAction(
        label="Alta de entrada",
        entity_type="order_item",
        new_states=frozenset({"pending"}),
        metadata_types={"product_id": int, "quantity": int, "unit_price": str},
    ),
    "item_updated": AuditAction(
        label="Edición de entrada",
        entity_type="order_item",
        previous_states=frozenset({"pending"}),
        new_states=frozenset({"pending"}),
        metadata_types={"product_id": int, "quantity": int, "unit_price": str},
    ),
    "item_removed": AuditAction(
        label="Retiro de entrada sin emitir",
        entity_type="order_item",
        previous_states=frozenset({"pending"}),
        new_states=frozenset({None}),
        metadata_types={"product_id": int, "quantity": int, "unit_price": str},
    ),
    "ticket_emitted": AuditAction(
        label="Emisión de comanda",
        entity_type="kitchen_ticket",
        new_states=frozenset({"pending_print"}),
        metadata_types={"ticket_number": int, "item_count": int},
    ),
    "ticket_print_recorded": AuditAction(
        label="Resultado de impresión de comanda",
        entity_type="kitchen_ticket",
        previous_states=frozenset({"pending_print", "print_failed", "printed"}),
        new_states=frozenset({"pending_print", "print_failed", "printed"}),
        metadata_types={"ticket_number": int, "attempt_number": int, "outcome": str, "is_reprint": bool},
    ),
    "item_preparation_started": AuditAction(
        label="Inicio de preparación",
        entity_type="order_item",
        previous_states=frozenset({"pending"}),
        new_states=frozenset({"in_preparation"}),
        metadata_types={"ticket_id": int, "quantity": int},
    ),
    "item_cancelled": AuditAction(
        label="Retiro de entrada enviada",
        entity_type="order_item",
        previous_states=frozenset({"in_preparation", "delivered"}),
        new_states=frozenset({"cancelled"}),
        reasons=ITEM_CANCELLATION_REASONS,
        metadata_types={"product_id": int, "quantity": int, "amount": str},
    ),
    "item_delivered": AuditAction(
        label="Entrega de entrada",
        entity_type="order_item",
        previous_states=frozenset({"in_preparation"}),
        new_states=frozenset({"delivered"}),
        metadata_types={"ticket_id": int, "quantity": int},
    ),
    "order_closed": AuditAction(
        label="Cierre de orden", entity_type="order", previous_states=frozenset({"open"}),
        new_states=frozenset({"closed"}), metadata_types={"trigger": str},
    ),
    "order_reopened": AuditAction(
        label="Reapertura de orden", entity_type="order", previous_states=frozenset({"closed"}),
        new_states=frozenset({"open"}), reasons=ORDER_REOPEN_REASONS, metadata_types={"table_id": int},
    ),
    "order_cancelled": AuditAction(
        label="Cancelación de orden", entity_type="order", previous_states=frozenset({"open", "closed"}),
        new_states=frozenset({"cancelled"}), reasons=ITEM_CANCELLATION_REASONS,
        metadata_types={"table_id": int, "amount": str},
    ),
    "payment_created": AuditAction(
        label="Reserva de subpago", entity_type="payment", new_states=frozenset({"pending"}),
        metadata_types={"amount": str, "split_mode": str},
    ),
    "payment_settled": AuditAction(
        label="Liquidación de subpago", entity_type="payment", previous_states=frozenset({None, "pending"}),
        new_states=frozenset({"settled"}),
        metadata_types={"amount": str, "method": str, "split_mode": str, "tendered_amount": str, "change_amount": str},
    ),
    "payment_cancelled": AuditAction(
        label="Cancelación de subpago", entity_type="payment", previous_states=frozenset({"pending", "settled"}),
        new_states=frozenset({"voided"}), reasons=ITEM_CANCELLATION_REASONS,
        metadata_types={"amount": str, "requires_reconciliation": bool},
    ),
    "payment_status_changed": AuditAction(
        label="Cambio de estado de cobro", entity_type="order",
        previous_states=frozenset({"unpaid", "partial", "paid"}), new_states=frozenset({"unpaid", "partial", "review"}),
        metadata_types={"total_paid": str},
    ),
    "order_settled": AuditAction(
        label="Liquidación de orden", entity_type="order", previous_states=frozenset({"unpaid", "partial"}),
        new_states=frozenset({"paid"}), metadata_types={"total_paid": str},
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
