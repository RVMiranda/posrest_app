# Plan de módulo — Captura, comandas y entregas

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md), PR 1 de 3.
- **Rama:** `feat/orders-capture-tickets` desde `develop`.
- **Dependencias:** `accounts`, `audit`, `tables` y `menu`.

## 1. Modelo e invariantes

| Modelo | Contrato |
| --- | --- |
| `Order` | FK protegida a mesa y `opened_by`. Estado operativo `open`/`closed` y financiero `unpaid`/`partial`/`paid`, con comprobaciones de valores. Unicidad parcial `orders_order_one_current_per_table` por mesa cuando `status IN (open, closed)` y `payment_status IN (unpaid, partial)`. `closed` requiere `closed_at`; `open` requiere `closed_at` nulo. `paid` requiere `closed` y `paid_at`, que permanece nulo en los demás estados. `assigned_waiter` se incorpora si se aprueba alcance por asignación. |
| `OrderItem` | FK protegida a orden y producto. Conserva nombre y precio unitario de catálogo, cantidad positiva, notas operativas, fecha de alta y cambio. Estados `pending`, `in_preparation`, `delivered`; la cancelación de entradas emitidas se habilita en PR 2. FK nullable protegida a comanda. Una fila pendiente sin comanda es editable. Una fila con comanda está sellada aunque aún espere impresión. Preparación y entrega requieren comanda. Entrega guarda actor y fecha. |
| `KitchenTicket` | FK protegida a orden, actor e instante de emisión, número positivo único por orden asignado bajo su bloqueo, clave de intención única por orden y estado de impresión validado en BD. Conserva `printed_at` de la primera impresión confirmada. Cada intento explícito usa identificador propio y resultado codificado. Registrar resultados e identificar reimpresiones sin almacenar notas libres. |

El servicio comprueba que cada entrada pertenece a la orden de su comanda. La impresión recupera el mismo documento con el número y valores congelados en la emisión, incluso si luego se registra una cancelación. Ninguna ruta operativa elimina órdenes o comandas.

## 2. Servicios y flujo de impresión

- `open_order` bloquea `Table`, busca la orden vigente y la devuelve si el actor tiene acceso. Si quedó liquidada mientras esperaba, vuelve a evaluar ocupación. Si no hay vigente, solo abre en una mesa activa. Si la mesa se dio de baja con orden vigente, conservar acceso a la operación pendiente de resolución. Propuesta conservadora: permitir consulta, entrega de lo ya enviado y cobro, y bloquear nuevas capturas hasta reactivar la mesa. Proteger carreras con la unicidad parcial.
- `add_order_item` bloquea la orden y revalida mesa operable para captura según la política aprobada, más producto activo, disponible y categoría activa bajo los bloqueos descritos en el plan maestro. Congela nombre y precio. `update_pending_item` y `remove_pending_item` exigen orden abierta y entrada pendiente sin comanda. Para una corrección de producto se toma un nuevo precio solo antes de la emisión. Comprobar versión leída bajo bloqueo en ediciones, para evitar sobrescritura de dos estaciones.
- `emit_kitchen_ticket` bloquea la orden, requiere que esté abierta y sella solo las entradas nuevas seleccionadas, elegibles y de la misma orden. Usar la lista de IDs de la solicitud como parte de la intención. Repetir clave e intención devuelve la misma comanda. Repetir clave con otras entradas falla con conflicto. Una clave distinta tampoco puede reenviar entradas selladas.
- **Propuesta V1 para validar en la estación:** emisión sella la comanda en PostgreSQL, y la confirmación manual de primera impresión cambia sus entradas selladas de `pending` a `in_preparation`. Abrir la vista o el diálogo del navegador, o cerrarlo, no confirma impresión. Fallo o resultado incierto conserva el documento para reintento deliberado. Registrar un intento con resultado `printed`, `failed` o `uncertain`, y distinguir reintento de reimpresión tras la primera confirmación. Un intento posterior fallido no borra una impresión confirmada ni retrocede entradas. Evitar reintentos automáticos que puedan imprimir duplicados.
- `mark_item_delivered` requiere entrada en preparación. Guarda actor y fecha; conserva la orden abierta o cerrada según su estado previo. El historial debe permitir finalizar la entrega de entradas ya enviadas si en PR 3 se habilita cobrar antes de servir.
- Vista de impresión HTML/CSS local con `@media print` para 58/80 mm y CSRF en POST de confirmación. La interacción con el navegador o la impresora ocurre fuera de la transacción. Validar la impresora real antes de desplegar la estación.

## 3. Permisos y auditoría

Declarar en `Order.Meta.permissions` y `ROLE_PERMISSIONS` los triples `("orders", "order", codename)`. Asignar a Administrador, Gerente y Mesero para el alcance de objeto aprobado.

| Permiso | Operaciones |
| --- | --- |
| `view_order` | Tablero, detalle, fragmentos y vista de impresión dentro del alcance. |
| `create_order`, `manage_pending_items` | Apertura y cambios de entradas sin comanda, respectivamente. |
| `emit_ticket`, `record_ticket_print`, `reprint_ticket` | Emisión, confirmación de intentos y reimpresión explícita, respectivamente. |
| `mark_delivered` | Registrar entrega. |

El tablero con polling ligero muestra órdenes vigentes abiertas y cerradas pendientes de cobro. Django Admin ofrece consulta de solo lectura. Hasta confirmar el alcance por mesa, usar para desarrollo una política conservadora de Mesero sobre órdenes propias y validar si el negocio necesita relevo o acceso por estación antes de habilitarlo.

Registrar cada cambio real con actor, `order_id` e instante según el plan maestro. Los estados `None` representan alta o desaparición de una entrada sin comanda.

| Acción | Entidad | Transición y metadata escalar permitida |
| --- | --- | --- |
| `order_opened` | `order` | `None → open`; `table_id:int`. |
| `item_added`, `item_updated`, `item_removed` | `order_item` | `None → pending`, `pending → pending`, `pending → None`; `product_id:int`, `quantity:int`, `unit_price:str`. |
| `ticket_emitted` | `kitchen_ticket` | `None → pending_print`; `ticket_number:int`, `item_count:int`. |
| `ticket_print_recorded` | `kitchen_ticket` | Estado de impresión anterior y nuevo (`pending_print`, `print_failed`, `printed`); `ticket_number:int`, `attempt_number:int`, `outcome:str`, `is_reprint:bool`. |
| `item_preparation_started`, `item_delivered` | `order_item` | `pending → in_preparation`, `in_preparation → delivered`; `ticket_id:int`, `quantity:int`. |

## 4. Pruebas de aceptación

- Dos aperturas simultáneas conservan una orden vigente. Una orden cerrada sin pago o con pago parcial conserva la mesa. Una orden histórica liquidada permite abrir otra.
- Captura adicional crea nuevas entradas y no altera comandas previas. Probar modificación concurrente, cambio de precio o disponibilidad de catálogo durante captura y conservación de precios históricos.
- Una intención de emisión repetida crea una sola comanda y evento. Reutilizar la clave con otra selección da conflicto. Entradas selladas se mantienen protegidas aunque falle la impresión.
- Probar confirmación, fallo incierto, reintento y reimpresión. Confirmar la primera impresión una vez actualiza solo sus entradas y eventos. Entregar una entrada conserva el estado operativo; una solicitud repetida no duplica el efecto.
- Verificar acceso a URLs directas y fragmentos, integridad entre orden/entrada/comanda, rollback de escritura y auditoría, y bloqueo de escrituras en Admin.
