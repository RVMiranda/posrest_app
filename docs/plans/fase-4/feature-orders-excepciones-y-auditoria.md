# Plan de módulo — Excepciones y auditoría de órdenes

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md), PR 2 de 3.
- **Rama:** `feat/orders-exceptions-audit` desde `develop`, tras integrar Captura.

## 1. Retiro de entradas enviadas

- Las entradas selladas conservan producto, precio, cantidad y comanda. El retiro cambia su estado a `cancelled` y mantiene la fila.
- El PM confirmó que el Mesero puede retirar entradas enviadas dentro de su alcance con su propio PIN y motivo de catálogo. Administrador y Gerente también requieren PIN. Queda por confirmar cómo manejar una comanda pendiente o incierta y el aviso a cocina.
- `cancel_sent_order_item` comprueba rol, permiso, alcance y motivo. Bloquea orden y entrada. Habilita la transición desde `in_preparation` o `delivered` según política aprobada. Conserva `cancelled_at`, `cancelled_by`, `cancellation_reason_code` y `updated_at`. La BD exige actor, fecha y motivo válido para filas canceladas. Repetición equivalente no genera otro evento; un motivo distinto sobre una cancelación ya registrada se rechaza.
- La entrada cancelada deja de contribuir al total. Rechazar si la orden ya se liquidó. Antes de habilitar PR 3, integrar las guardas bajo el mismo bloqueo de orden para impedir retiros que dejen pagos o reservas por encima del total o que afecten unidades asignadas. La política provisional de [Cobros](feature-orders-cierre-y-cobros.md) congela el total mientras hay reservas o cobros. No resolver diferencias con conversiones, ajustes o devoluciones automáticas.
- La cancelación completa de una orden, incluso con entradas vigentes, se implementa en [Cierre y cobros](feature-orders-cierre-y-cobros.md). Una cuenta de saldo cero conserva su mesa hasta una transición explícita.

## 2. Contrato con auditoría y permisos

- Declarar `("orders", "order", "cancel_sent_item")` y asignarlo en `sync_roles` conforme a la decisión. Las verificaciones de alcance se reutilizan del PR 1.
- `item_cancelled`, entidad `order_item`, estados anteriores `in_preparation` y `delivered`, estado nuevo `cancelled`. Catálogo de motivos (sin campo de texto libre por confirmación del cliente del 11 de diciembre de 2026): `wrong_preparation` ("Mala preparación"), `wrong_order` ("Orden incorrecta"), `late_food` ("Comida fuera de tiempo"), `spoiled_food` ("Alimento en mal estado"), `customer_changed_mind` ("Cambio solicitado por cliente") y `other` ("Otro"). Los dos códigos nuevos (`late_food`, `spoiled_food`) se añaden al contrato y migración en PR 3. Metadata: `product_id:int`, `quantity:int`, `amount:str`. Usar el importe congelado de las unidades retiradas. Vincular `order_id` y usar el instante de cancelación.
- La bitácora sigue reservada a Administrador y Gerente. Los operadores ven los resultados y errores necesarios para trabajar.

## Implementación provisional

- PR 2 entregó la cancelación con habilitación provisional. PR 3 habilita el retiro con PIN, permisos por orden y el catálogo de motivos confirmado.
- Una comanda con entradas canceladas se conserva para consulta histórica y se bloquea su reimpresión. La política de comunicación con cocina sigue pendiente.
- PR 2 rechaza retiros con cobros parciales o totales. PR 3 añadirá la comprobación de reservas pendientes bajo el bloqueo de la orden.

## 3. Pruebas de aceptación

- Rechazo de la edición y el borrado de entradas selladas, tanto por API HTTP como por servicio.
- Motivo ausente o no admitido, falta de permiso o de alcance, e intento sobre orden liquidada. Ningún rechazo altera saldo, estado ni bitácora de éxito.
- Dos retiros concurrentes del mismo ítem dejan una sola transición y un solo evento. Probar fecha operativa, pérdida por rollback, conservación de la comanda y ajuste del importe exacto.
- Al integrar PR 3, probar retiro frente a creación de una reserva y cobro simultáneo. Ningún intercalado deja inválida la cobertura monetaria o de unidades.
