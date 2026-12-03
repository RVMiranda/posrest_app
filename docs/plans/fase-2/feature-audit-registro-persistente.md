# Plan de módulo 1 — `apps/audit` (Auditoría persistente y silenciosa)

- **Fase:** [Fase 2 — Auditoría](../fase-2-auditoria.md) (base transversal; sin dependencias de negocio)
- **Rama sugerida:** `feat/audit-persistent-log` (desde `develop`)

## 1. Objetivo

Proveer un registro de auditoría persistente, inmutable y silencioso en PostgreSQL que vincule cada operación crítica con su actor, marca temporal en `America/Mexico_City`, entidad afectada, transición de estado y motivo, emitiendo también al logger `posrest.audit` únicamente cuando la transacción confirma (`transaction.on_commit()`).

## 2. Dependencias y frontera de acoplamiento

- **Depende únicamente de:** `apps/accounts` (`AUTH_USER_MODEL`).
- **No importa:** `tables`, `menu`, `orders` ni módulos futuros. Recibe referencias genéricas (`entity_type`, `entity_id`, `order_reference_id` nullable) para mantener cero acoplamiento circular.

## 3. Alcance de diseño

### Modelo `AuditEvent` (solo inserción)
- `actor` (`ForeignKey(AUTH_USER_MODEL, on_delete=PROTECT, null=True)`): quién ejecutó la acción.
- `action` (`CharField`, ej. `order_opened`, `ticket_emitted`, `item_delivered`, `item_cancelled`, `order_closed`, `payment_recorded`).
- `entity_type` (`CharField`, ej. `order`, `order_item`, `kitchen_ticket`, `payment`, `user`).
- `entity_id` (`BigIntegerField` o `CharField` indexado).
- `order_id` (`BigIntegerField`, nullable e indexado, para consultar rápidamente toda la línea de tiempo de una orden sin acoplar FK).
- `previous_state` (`CharField`, blank=True) y `new_state` (`CharField`, blank=True).
- `reason` (`TextField`, blank=True): justificación obligatoria en cancelaciones/excepciones.
- `metadata` (`JSONField`, default=dict): datos estructurados no sensibles (nunca contraseñas, PIN ni hashes).
- `created_at` (`DateTimeField(auto_now_add=True)`, indexado).

### Servicio público (`apps/audit/services.py`)
- `record_audit_event(*, actor, action, entity_type, entity_id, order_id=None, previous_state="", new_state="", reason="", metadata=None)`:
  - Crea `AuditEvent` dentro de la transacción activa del llamador.
  - Registra `transaction.on_commit(...)` para emitir la línea estructurada en `posrest.audit`.
  - Si la transacción hace rollback, no queda fila en BD ni evento de éxito en logs.

### Permisos y consulta
- Permiso granular `audit.view_audit_log` asignado únicamente a `Administrador` y `Gerente` (nunca a `Mesero`).
- Vista de solo lectura (`/audit/`) con filtros por fecha operativa (`America/Mexico_City`), actor, acción y `order_id`.
- En Django Admin: `has_add_permission`, `has_change_permission` y `has_delete_permission` devuelven `False` (inmutabilidad).

## 4. Archivos previstos

- `backend/apps/audit/` (`models.py`, `services.py`, `views.py`, `urls.py`, `admin.py`, `migrations/0001_initial.py`, `tests.py`)
- `backend/templates/audit/event_list.html`
- Ajuste mínimo en `backend/config/settings/base.py`, `backend/config/urls.py` y `backend/apps/accounts/services.py` (`sync_roles` para asignar `audit.view_audit_log`)

## 5. Criterios de aceptación y pruebas en PostgreSQL

- Un evento registrado dentro de `transaction.atomic()` existe tras el commit y emite en `posrest.audit`.
- Si la transacción falla y hace rollback, no persiste `AuditEvent` ni se emite evento de éxito en `posrest.audit`.
- `Mesero` recibe HTTP `403` en `/audit/`; `Gerente` y `Administrador` pueden consultar.
- Ningún campo de auditoría almacena contraseñas, PIN ni hashes.

## 6. Adaptabilidad futura

- Preparado para auditar inventario, caja, turnos y descuentos en Fases 3–4 sin cambios de esquema.
