# Plan de módulo 4 — `apps/orders` (Excepciones, cancelación con motivo y auditoría)

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md) (entrega 2 de 3; secuencial después de `feat/orders-capture-tickets`)
- **Rama sugerida:** `feat/orders-exceptions-audit` (desde `develop`)

## 1. Objetivo

Blindar la integridad operativa y antifraude sobre entradas ya enviadas a cocina (`in_preparation`) o entregadas (`delivered`): prohibir su edición o borrado físico, habilitar únicamente su retiro controlado con motivo obligatorio y autorización granular en servidor, y registrar cada evento de forma silenciosa en `apps/audit`.

## 2. Dependencias

- **Depende de:** Plan 1 (`apps/audit`) y Plan 3 (`apps/orders` base) integrados en `develop`.

## 3. Alcance de diseño

### Reglas de integridad y servicio (`backend/apps/orders/services.py`)
- `cancel_sent_order_item(*, actor, item_id, reason, reason_category="")`:
  - Verifica permiso granular `orders.cancel_sent_item` en servidor (por defecto asignado a `Administrador` y `Gerente`, y configurable si el cliente autoriza al `Mesero` con motivo registrado).
  - Bloquea `Order` y `OrderItem` con `select_for_update()` dentro de `transaction.atomic()`.
  - Rechaza si `reason.strip()` está vacío (`ValidationError`), si el ítem no está en `in_preparation` o `delivered`, o si la orden ya está `paid`.
  - Conserva el registro original de `OrderItem`, cambia `status` a `cancelled`, guarda `cancelled_by`, `cancelled_at` y `cancellation_reason` (protegido por `CheckConstraint` en PostgreSQL).
  - Excluye el ítem cancelado del saldo vigente de la orden, conservando visible en auditoría el monto cancelado y el estado previo (`in_preparation` vs. `delivered`).
  - Registra `item_cancelled` mediante `record_audit_event` dentro de la misma transacción, con el instante de la cancelación, los estados, `reason_code` y los datos de producto, cantidad e importe que permita el contrato.

### Catálogo inicial de motivos sugeridos (configurable)
- `wrong_preparation` ("Mala preparación")
- `wrong_order` ("Orden incorrecta")
- `customer_changed_mind` ("Cambio solicitado por cliente")
- `other` ("Otro — requiere detalle obligatorio")

### Seguridad y visibilidad
- El mesero **no** recibe pantallas ni alertas que expongan la bitácora de auditoría.
- Gerente y Administrador pueden revisar cancelaciones y cambios de estado por orden desde `/audit/` (Plan 1) filtrando por `order_id` o `action=item_cancelled`.

## 4. Criterios de aceptación y pruebas en PostgreSQL

- No existe ninguna ruta HTTP ni servicio que modifique producto/cantidad o borre físicamente una entrada `in_preparation` o `delivered`.
- Intentar cancelar sin motivo falla tanto en validación de servicio como por `CheckConstraint` de PostgreSQL.
- Cancelar una entrada confirmada genera exactamente un `AuditEvent` persistente y un log en `posrest.audit`; un rollback simulado no deja ninguno de los dos.
- Un usuario sin `orders.cancel_sent_item` recibe HTTP `403` y queda registrado el intento denegado en `posrest.audit`.
- Dos intentos concurrentes de cancelar la misma entrada no generan eventos duplicados ni saldo negativo.

## 5. Adaptabilidad futura

- Si el cliente exige autorización en sitio de Gerente mediante PIN (4–6 dígitos) en la estación del mesero, `cancel_sent_order_item` ya acepta separar `requested_by` y `authorized_by` reutilizando `User.check_pin()` de Fase 1.
- Si cocina requiere ticket físico de aviso de cancelación, se conecta al adaptador `TicketPrinter` del Plan 3 sin alterar la lógica transaccional.
