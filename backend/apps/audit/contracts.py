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
