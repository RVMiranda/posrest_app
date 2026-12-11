# Plan de módulo — Excepciones y auditoría de órdenes

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md), PR 2 de 3.
- **Rama:** `feat/orders-exceptions-audit` desde `develop`, tras integrar Captura.

## 1. Retiro de entradas enviadas

- Las entradas selladas conservan producto, precio, cantidad y comanda. El retiro cambia su estado a `cancelled` y mantiene la fila.
- Confirmar quién puede autorizar el retiro. Propuesta inicial para aprobar antes de habilitarlo: `orders.cancel_sent_item` para Administrador y Gerente; Mesero solicita la corrección al responsable. Confirmar catálogo de motivos, si una comanda pendiente o incierta se puede descartar, y si cocina recibe aviso impreso.
- `cancel_sent_order_item` comprueba rol, permiso, alcance y motivo. Bloquea orden y entrada. Habilita la transición desde `in_preparation` o `delivered` según política aprobada. Conserva `cancelled_at`, `cancelled_by`, `cancellation_reason_code` y `updated_at`. La BD exige actor, fecha y motivo válido para filas canceladas. Repetición equivalente no genera otro evento; un motivo distinto sobre una cancelación ya registrada se rechaza.
- La entrada cancelada deja de contribuir al total. Rechazar si la orden ya se liquidó. Antes de habilitar PR 3, integrar las guardas bajo el mismo bloqueo de orden para impedir retiros que dejen pagos o reservas por encima del total o que afecten unidades asignadas. La política provisional de [Cobros](feature-orders-cierre-y-cobros.md) congela el total mientras hay reservas o cobros. No resolver diferencias con conversiones, ajustes o devoluciones automáticas.
- **Decisión de cierre de una orden abandonada:** definir cómo liberar una mesa ocupada por una orden vacía o con todas sus entradas canceladas. Propuesta para aprobación: operación expresa de cancelación de orden, con permiso y motivo, si el total es cero, no hay entradas activas y no hay dinero ni reservas. Si se aprueba, añadir el estado y ajustar restricciones y auditoría en el mismo PR. Mientras tanto no liberar una cuenta por el mero hecho de tener saldo cero.

## 2. Contrato con auditoría y permisos

- Declarar `("orders", "order", "cancel_sent_item")` y asignarlo en `sync_roles` conforme a la decisión. Las verificaciones de alcance se reutilizan del PR 1.
- `item_cancelled`, entidad `order_item`, estados anteriores `in_preparation` y `delivered`, estado nuevo `cancelled`. Catálogo de motivos (sin campo de texto libre por confirmación del cliente del 11 de diciembre de 2026): `wrong_preparation` ("Mala preparación"), `wrong_order` ("Orden incorrecta"), `late_food` ("Comida fuera de tiempo"), `spoiled_food` ("Alimento en mal estado"), `customer_changed_mind` ("Cambio solicitado por cliente") y `other` ("Otro"). Los dos códigos nuevos (`late_food`, `spoiled_food`) se añaden al contrato y migración en PR 3. Metadata: `product_id:int`, `quantity:int`, `amount:str`. Usar el importe congelado de las unidades retiradas. Vincular `order_id` y usar el instante de cancelación.
- Si se aprueba la cancelación de orden vacía, declarar una acción `order_cancelled` y permiso dedicado, con los estados de origen autorizados, motivo y actor. El mesero no tiene acceso a los eventos de auditoría. Los operadores ven los resultados y errores que necesitan para trabajar.

## Implementación provisional

- La cancelación queda inactiva por defecto. Solo la configuración de desarrollo permite habilitarla explícitamente para revisar los permisos y motivos candidatos.
- Una comanda con entradas canceladas se conserva para consulta histórica y se bloquea su reimpresión. La política de comunicación con cocina sigue pendiente.
- PR 2 rechaza retiros con cobros parciales o totales. PR 3 añadirá la comprobación de reservas pendientes bajo el bloqueo de la orden.

## 3. Pruebas de aceptación

- Rechazo de la edición y el borrado de entradas selladas, tanto por API HTTP como por servicio.
- Motivo ausente o no admitido, falta de permiso o de alcance, e intento sobre orden liquidada. Ningún rechazo altera saldo, estado ni bitácora de éxito.
- Dos retiros concurrentes del mismo ítem dejan una sola transición y un solo evento. Probar fecha operativa, pérdida por rollback, conservación de la comanda y ajuste del importe exacto.
- Al integrar PR 3, probar retiro frente a creación de una reserva y cobro simultáneo. Ningún intercalado deja inválida la cobertura monetaria o de unidades.
