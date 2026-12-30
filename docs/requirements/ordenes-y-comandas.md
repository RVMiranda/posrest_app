# Órdenes, comandas y cobro

## Confirmado con el cliente y el PM

- El mesero captura una orden por mesa. Una orden cerrada para pedidos que sigue por cobrar conserva la mesa. Al liquidarla se libera la mesa y se conserva el historial.
- Cada solicitud nueva agrega entradas a la orden. Cada comanda reúne entradas nuevas y se imprime como ticket para llevarlo a cocina. El mesero marca las entradas conforme las sirve. El flujo inicial funciona sin estación ni rol de cocinero.
- Cerrar una cuenta detiene pedidos nuevos. La cuenta cerrada puede seguir sin pago o con pago parcial. Una cuenta abierta puede cobrarse directamente. Al liquidarla se cierra en la misma operación si seguía abierta.
- El mesero registra cobros con su propio PIN. Reabrir una orden cerrada y aún sin liquidar requiere permiso, motivo y PIN propio del operador autenticado. La asignación concreta del permiso de reapertura queda por confirmar.
- Una orden admite varios subpagos, cada uno pendiente o liquidado. Se pueden combinar subpagos por importe, incluidas partes iguales, con subpagos por unidades de productos. Deben distinguirse el importe ya cobrado, lo reservado y lo que queda por repartir. Un pago por importe cubre saldo general y conserva sin atribución las unidades que el comensal no seleccionó.
- La orden se liquida cuando los subpagos liquidados cubren el total vigente y no quedan pendientes. Un subpago pendiente reserva parte del saldo y, si corresponde, unidades. Aún no representa dinero recibido.
- Al liquidar toda la orden, se puede imprimir el **Comprobante de pago** consolidado para el cliente (título `"Comprobante de pago"`, con `Orden` y `Mesa` alineados en la misma fila y columnas legibles sin cortes en 58 mm y 80 mm; ajuste planificado en [Refinamiento P2](../plans/refinamiento-p2/fix-orders-formato-comprobante.md)). En una cuenta dividida, cada subpago liquidado tiene un comprobante individual con el mismo título, un folio de subpago visible, el importe cobrado y las cantidades de los productos que se le asignaron. Para una división solo por importe, se indica que el pago cubre parte de la cuenta sin asignación de productos. Ver [plan de impresiones](../plans/fix-impresiones/fix-orders-impresion-de-tickets.md).
- **Control de meseros por turno.** Administrador y Gerente registran meseros activos por turno (`Matutino` y `Vespertino`), con número y nombre editables. Cada orden nueva requiere una selección vigente. La orden conserva quién la abrió y la cuenta que tiene permiso para operarla. Administrador y Gerente pueden reasignar una orden abierta y el cambio queda en auditoría. Ver [plan de turnos](../plans/refinamiento-p2/feature-accounts-turnos-meseros.md).
- **Paquetes y Comida del día.** Administrador y Gerente pueden configurar ofertas desde un solo platillo con bebida opcional y vencimiento por día operativo configurable. La orden guarda el desglose de la oferta capturada y descuenta de Inventario los componentes contables al emitir la comanda. Ver [plan de paquetes](../plans/refinamiento-p2/feature-menu-paquetes-comida-del-dia.md) y [ADR-0007](../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md).
- Una entrada enviada queda protegida contra modificaciones directas. Retirarla exige una excepción autorizada con motivo. El historial de operaciones queda disponible para los roles autorizados en la bitácora.
- **Cancelaciones de órdenes y pagos confirmadas (11 de diciembre de 2026; roles actualizados el 21 de diciembre de 2026):** el cliente confirmó que se manejarán cancelaciones tanto de órdenes como de pagos, seleccionando un motivo del catálogo (sin campo de texto libre por ahora). El mesero, dentro de su alcance y con su propio PIN, puede cancelar entradas enviadas, subpagos pendientes y órdenes incluso con entradas vigentes. La cancelación de una orden conserva las entradas y las comandas, cancela sus reservas pendientes y libera la mesa. `Administrador` y `Gerente` autorizados pueden consultar el historial de cobros (`/orders/payments/history/`) y anular un pago liquidado con su PIN. El procedimiento de devolución queda pendiente. Motivos confirmados que complementan el catálogo: **Comida fuera de tiempo** (`late_food`), **Alimento en mal estado** (`spoiled_food`) y **Otro** (`other`), junto con los existentes (`wrong_preparation`, `wrong_order`, `customer_changed_mind`).

| Elemento | Estados operativos | Regla |
| --- | --- | --- |
| Orden | Abierta, cerrada, cancelada | Abierta admite pedidos dentro de las reglas de captura. Cerrada conserva los cobros habilitados. Cancelada libera la mesa mediante transición explícita con motivo auditado. Una orden liquidada queda cerrada y es histórica. |
| Entrada | Pendiente, en preparación, entregada, cancelada | Una entrada incluida en una comanda se sella. El detalle técnico distingue emisión digital y confirmación de impresión. Las entregas se registran por entrada y conservan el estado operativo de la orden. |
| Subpago | Pendiente, liquidado, cancelado | Se liquida con PIN. La cancelación/anulación exige motivo de catálogo auditado y conserva el registro original sin borrado físico. |
| Pago de la orden | Sin pago, pago parcial, liquidada | Se deriva de los importes liquidados frente al total vigente y de las reservas pendientes. |

## Área de trabajo del mesero

El PM aprobó como base de diseño (Flujo A: se implementa tras cerrar `feat/orders-close-payments`) las **pestañas superiores** **Mesas**, **Productos** y **Comandas** en una misma pantalla, con filtros por zona/estado en Mesas y por categoría + búsqueda local en Productos, y el detalle contextual en un **panel lateral derecho** persistente cuando el ancho lo permita. Las tarjetas de productos llevan nombre y precio, sin fotos, con objetivo de 5 tarjetas por fila a 1280 px y 6 a 1440 px. Tocar la tarjeta de un producto suma `+1` a su borrador `Por enviar` sin nota; al agregar una nota de cocina (ej. `"sin cebolla"`), se separa como una entrada individual. Las entradas nuevas quedan seleccionadas para la comanda tras su alta confirmada y el mesero puede desmarcarlas antes de emitir.

La densidad, el orden de acciones y la interacción en la estación real quedan por validar con los meseros. Ver [plan del área de trabajo](../plans/fase-4/feature-orders-workspace.md).

## Decisiones pendientes por entrega

| Entrega | Validación pendiente |
| --- | --- |
| PR 1 · Captura | Para validar el ticket en sitio, confirmar impresora, conexión, ancho y señal de impresión. El alcance del mesero por orden se define en el plan de turnos de Refinamiento P2. El plan propone confirmación manual para la impresión desde navegador. |
| PR 2 · Excepciones | Acordar si cocina recibe aviso de los retiros y cómo se maneja una comanda con resultado de impresión incierto. |
| PR 3 · Cobros | Confirmar quién puede reabrir (incluido el Mesero), medios de pago, provisión y restablecimiento de PIN para cuentas existentes, y si se puede modificar el pedido cuando hay reservas o cobros. Acordar si puede cobrarse una entrada aún por entregar y cómo liquidar órdenes de total cero con productos sin costo. |
| Evolución posterior | Definir el procedimiento de devolución y conciliación de un pago liquidado que fue anulado, con sus efectos en caja y reportes. Automatizar el cierre por horario requerirá definir horario, excepciones y actor. |

Consultar el [plan maestro de Fase 4](../plans/fase-4-ordenes-y-cobros.md) para los contratos técnicos, las opciones provisionales y sus pruebas.
