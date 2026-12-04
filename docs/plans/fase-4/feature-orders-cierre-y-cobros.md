# Plan de módulo 5 — `apps/orders` (Cierre de orden y cobros parciales/totales)

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md) (entrega 3 de 3; secuencial después de `feat/orders-exceptions-audit`)
- **Rama sugerida:** `feat/orders-close-payments` (desde `develop`)

## 1. Objetivo

Implementar el cierre de cuenta para cobro y el registro seguro de pagos individuales (`sin_pago` → `pago_parcial` → `pagado`) ejecutados por meseros autorizados (sin requerir un rol dedicado de caja en esta versión), garantizando exactitud decimal, prevención de sobrecobro y resistencia a solicitudes duplicadas o concurrentes en PostgreSQL.

## 2. Dependencias y validaciones previas con el cliente

- **Depende técnicamente de:** Plan 4 integrado en `develop`.
- **Confirmaciones recomendadas con el cliente antes de congelar reglas:**
  1. ¿Cerrar la orden (`status=closed`) es obligatorio antes del primer pago, o puede cobrarse también en estado `open`?
  2. ¿Se permite reabrir una orden cerrada (y qué permiso lo autoriza)?
  3. ¿Se pueden agregar nuevas entradas cuando ya existe un `pago_parcial`?
  4. Modalidad de división de cuenta: por importe (V1 nativa), por productos o ambas.
  5. Medios de pago habilitados inicialmente (efectivo, tarjeta, transferencia).

## 3. Alcance de diseño

### Modelo `OrderPayment` (`backend/apps/orders/models.py`)
- `order` (`ForeignKey(Order, on_delete=PROTECT, related_name="payments")`).
- `amount` (`DecimalField(max_digits=10, decimal_places=2)`, `CheckConstraint(amount__gt=0)`).
- `method`: `cash`, `card`, `transfer` (`CheckConstraint`).
- `status`: `recorded`, `voided` (`CheckConstraint`; nunca borrado físico).
- `idempotency_key` (`UUIDField` / `CharField`, `UniqueConstraint(fields=["order", "idempotency_key"])`).
- `recorded_by` (`ForeignKey(AUTH_USER_MODEL, on_delete=PROTECT)`).
- `notes` (`CharField(max_length=255)`, blank=True), `created_at`.

### Servicios transaccionales (`backend/apps/orders/services.py`)
- `close_order(*, actor, order_id)`:
  - Bloquea `Order` con `select_for_update()`. Exige permiso `orders.close_order`.
  - Valida que no queden entradas `pending` sin decidir (o aplica la regla confirmada) y cambia `Order.status` a `closed`, registra `closed_at` y llama a `record_audit_event` con la acción `order_closed` y ese mismo instante.
- `reopen_order(*, actor, order_id, reason)`:
  - Exige permiso `orders.reopen_order` (`Gerente`/`Administrador`) y motivo obligatorio; rechaza si `payment_status == "paid"`. Registra `order_reopened` mediante `record_audit_event` con el instante de la reapertura y su código de motivo.
- `record_order_payment(*, actor, order_id, amount, method, idempotency_key, notes="")`:
  - Exige permiso `orders.record_payment` (asignado inicialmente a `Mesero`, `Gerente` y `Administrador` vía `sync_roles`).
  - Bloquea `Order` con `select_for_update()` dentro de `transaction.atomic()`.
  - Si ya existe `OrderPayment` con `(order_id, idempotency_key)`, devuelve ese pago sin duplicar.
  - Calcula en servidor con `Decimal`: `order_total = sum(active_items)` y `paid_total = sum(recorded_payments)`.
  - Rechaza si `amount > (order_total - paid_total)` (prevención estricta de sobrecobro).
  - Inserta `OrderPayment(status=recorded)` y actualiza `Order.payment_status`:
    - `partial` si `0 < new_paid_total < order_total`
    - `paid` si `new_paid_total == order_total` (y registra `paid_at`).
  - Registra `payment_recorded` mediante `record_audit_event` dentro de la misma transacción y con el mismo instante del pago.

### Permisos granulares
- `orders.close_order`, `orders.reopen_order`, `orders.record_payment`, `orders.void_payment` (asignados vía `sync_roles`).

## 4. Criterios de aceptación y pruebas en PostgreSQL

- Un pago menor al saldo deja `payment_status = partial`; un segundo pago por el remanente deja `payment_status = paid`.
- Dos solicitudes concurrentes con la misma `idempotency_key` producen un único `OrderPayment`.
- Dos solicitudes concurrentes con distinta `idempotency_key` que juntas excedan el saldo: la primera se registra y la segunda es rechazada por el bloqueo `select_for_update()` sin sobrecobrar.
- Todas las sumas y remanentes usan `Decimal` exacto.
- Un usuario sin `orders.record_payment` recibe HTTP `403`; todo cobro queda auditado en `AuditEvent` y `posrest.audit`.

## 5. Adaptabilidad futura (Fase 3 — Caja y reportes)

- En Fase 3, `apps/cash` podrá enlazar `OrderPayment` a un turno de caja (`cash_shift` FK nullable) para arqueos y cortes diarios en zona horaria `America/Mexico_City` sin reescribir pagos.
- Si en el futuro el cliente introduce rol `Cajero`, solo se reasigna el permiso `orders.record_payment` en `sync_roles`.
- Si el cliente requiere división por productos, se añade una tabla opcional `OrderPaymentItem` sin alterar `OrderPayment`.
