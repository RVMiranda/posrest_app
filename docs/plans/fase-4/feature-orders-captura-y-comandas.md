# Plan de módulo 3 — `apps/orders` (Captura, comandas idempotentes y entregas)

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md) (entrega 1 de 3; requiere Fases 2 y 3 integradas en `develop`)
- **Rama sugerida:** `feat/orders-capture-tickets` (desde `develop`)

## 1. Objetivo

Implementar el núcleo operativo `mesa → orden → comanda → entrega por entrada`: abrir o recuperar la orden de una mesa, capturar entradas con precio congelado, emitir comandas de forma idempotente solo con entradas nuevas, imprimir en formato ticket desacoplado del hardware y marcar entregas individuales por entrada manteniendo la orden abierta para nuevos pedidos.

## 2. Dependencias

- **Depende de:** `apps/accounts`, `apps/audit`, `apps/tables`, `apps/menu`.
- **Bloquea a:** Planes 4 y 5 (deben construirse sobre esta migración base de `apps/orders`).

## 3. Alcance de diseño

### Modelos e invariantes en PostgreSQL (`backend/apps/orders/models.py`)
1. **`Order`:**
   - `table` (`ForeignKey(tables.Table, on_delete=PROTECT)`).
   - `opened_by` (`ForeignKey(AUTH_USER_MODEL, on_delete=PROTECT, related_name="opened_orders")`).
   - `assigned_waiter` (`ForeignKey(AUTH_USER_MODEL, on_delete=PROTECT, null=True, blank=True, related_name="assigned_orders")`) — preparado por si el cliente restringe acceso por mesero.
   - `status`: `open`, `closed`, `cancelled` (`CheckConstraint` de valores válidos).
   - `payment_status`: `unpaid`, `partial`, `paid` (`CheckConstraint` de valores válidos, default `unpaid`).
   - `opened_at`, `closed_at` (nullable), `paid_at` (nullable), `updated_at`.
2. **`OrderItem` (Entrada individual):**
   - `order` (`ForeignKey(Order, on_delete=CASCADE, related_name="items")`).
   - `product` (`ForeignKey(menu.Product, on_delete=PROTECT)`).
   - `product_name_snapshot` (`CharField(max_length=120)`) y `unit_price_snapshot` (`DecimalField(max_digits=10, decimal_places=2)`) congelados al capturar.
   - `quantity` (`PositiveIntegerField`, `CheckConstraint(quantity__gt=0)`).
   - `notes` (`CharField(max_length=255)`, blank=True).
   - `status`: `pending`, `in_preparation`, `delivered`, `cancelled` (`CheckConstraint`).
   - `kitchen_ticket` (`ForeignKey(KitchenTicket, on_delete=PROTECT, null=True, blank=True, related_name="items")`).
   - `delivered_at`, `delivered_by` (nullable).
   - Campos preparados para Plan 4: `cancelled_at`, `cancelled_by`, `cancellation_reason` (con `CheckConstraint`: si `status='cancelled'`, `cancellation_reason <> ''`).
3. **`KitchenTicket` (Comanda):**
   - `order` (`ForeignKey(Order, on_delete=CASCADE, related_name="tickets")`).
   - `ticket_number` (`PositiveIntegerField`, único por orden: `UniqueConstraint(fields=["order", "ticket_number"])`).
   - `idempotency_key` (`UUIDField` / `CharField`, `UniqueConstraint(fields=["order", "idempotency_key"])`).
   - `print_status`: `pending_print`, `printed`, `print_failed`, `reprinted`.
   - `print_attempts` (`PositiveIntegerField(default=0)`), `last_print_error` (`TextField(blank=True)`).
   - `emitted_by`, `emitted_at`, `printed_at` (nullable).

### Servicios transaccionales (`backend/apps/orders/services.py`)
- `open_order(*, actor, table_id)` → abre orden (`status=open`), audita `order_opened`.
- `add_order_item(*, actor, order_id, product_id, quantity, notes="")` → bloquea `Order` con `select_for_update()`, exige `status=open` y producto activo/disponible, congela nombre y precio, crea `OrderItem(status=pending)`.
- `update_or_remove_pending_item(...)` → solo permite editar/quitar entradas en estado `pending` (rechaza en servidor cualquier entrada `in_preparation`, `delivered` o `cancelled`).
- `emit_kitchen_ticket(*, actor, order_id, idempotency_key)` → en `transaction.atomic()` con `select_for_update()` sobre `Order`:
  - Si ya existe `KitchenTicket` con `(order_id, idempotency_key)`, devuelve esa misma comanda sin duplicar.
  - Selecciona únicamente las entradas `pending` sin `kitchen_ticket`.
  - Crea `KitchenTicket`, enlaza las entradas y las pasa a `in_preparation`, registra `ticket_emitted` mediante `record_audit_event` con la marca temporal de la emisión.
- `mark_item_delivered(*, actor, item_id)` → exige `status=in_preparation`, pasa solo esa entrada a `delivered`, mantiene `Order.status=open`, audita `item_delivered`.

### Adaptador de impresión desacoplado (`backend/apps/orders/printing.py`)
- Interfaz mínima `TicketPrinter` + implementación V1 `BrowserPrintAdapter` (vista HTML/CSS `@media print` 80 mm / 58 mm en `/orders/tickets/<id>/print/` y endpoints explícitos para confirmar impresión o registrar fallo/reimpresión auditada).
- Nunca ejecuta I/O de impresora dentro de `transaction.atomic()`.

### Interfaz operativa (Django Templates + HTMX + polling ligero)
- Tablero de mesas (`/orders/tables/`) con polling ligero (`hx-trigger="every 5s"`) mostrando mesas libres/con orden abierta y conteo de entradas por estado.
- Vista de detalle de orden (`/orders/<id>/`) con captura rápida vía HTMX, emisión de comanda y botón de entrega por entrada.

### Permisos granulares
- `orders.view_order`, `orders.create_order`, `orders.emit_ticket`, `orders.mark_delivered`, `orders.reprint_ticket` (asignados vía `sync_roles`).

## 4. Criterios de aceptación y pruebas en PostgreSQL

- Agregar entradas adicionales a una orden con ítems ya `delivered` emite una nueva comanda que contiene **únicamente** las entradas `pending` nuevas.
- Dos solicitudes concurrentes con la misma `idempotency_key` (conexiones independientes en PostgreSQL) crean **una sola** `KitchenTicket`.
- Dos estaciones agregando entradas compatibles a la misma orden conservan ambas sin perder datos ni provocar HTTP 500.
- Intentar editar producto o cantidad de una entrada `in_preparation` o `delivered` es rechazado en servidor.
- Cambiar el precio de un `Product` en `menu` no altera el total de órdenes existentes.

## 5. Adaptabilidad futura

- Agregar rol `Cocinero` o pantalla KDS solo requiere sumar un estado `ready` y permisos, reutilizando `KitchenTicket` y `OrderItem`.
- Cambiar a impresora térmica Ethernet (TCP 9100) solo agrega un adaptador en `printing.py` sin cambiar modelos ni vistas.
- Restringir acceso por mesa/mesero se activa en un único helper de autorización usando `assigned_waiter`.
