# Órdenes, comandas y cobro

## Confirmado con el cliente y el PM

- El mesero captura una orden por mesa. Una orden cerrada para pedidos que sigue por cobrar conserva la mesa. Al liquidarla se libera la mesa y se conserva el historial.
- Cada solicitud nueva agrega entradas a la orden. Cada comanda reúne entradas nuevas y se imprime como ticket para llevarlo a cocina. El mesero marca las entradas conforme las sirve. El flujo inicial funciona sin estación ni rol de cocinero.
- Cerrar una cuenta detiene pedidos nuevos. La cuenta cerrada puede seguir sin pago o con pago parcial. Una cuenta abierta puede cobrarse directamente. Al liquidarla se cierra en la misma operación si seguía abierta.
- El mesero registra cobros con su propio PIN. Reabrir una orden cerrada y aún sin liquidar requiere permiso, motivo y PIN propio del operador autenticado. La asignación concreta del permiso de reapertura queda por confirmar.
- Una orden admite varios subpagos, cada uno pendiente o liquidado. Se pueden combinar subpagos por importe, incluidas partes iguales, con subpagos por unidades de productos. Deben distinguirse el importe ya cobrado, lo reservado y lo que queda por repartir. Un pago por importe cubre saldo general y conserva sin atribución las unidades que el comensal no seleccionó.
- La orden se liquida cuando los subpagos liquidados cubren el total vigente y no quedan pendientes. Un subpago pendiente reserva parte del saldo y, si corresponde, unidades. Aún no representa dinero recibido.
- Una entrada enviada queda protegida contra modificaciones directas. Retirarla exige una excepción autorizada con motivo. El historial de operaciones queda disponible para los roles autorizados en la bitácora.

| Elemento | Estados operativos | Regla |
| --- | --- | --- |
| Orden | Abierta, cerrada | Abierta admite pedidos dentro de las reglas de captura. Cerrada conserva los cobros habilitados. Una orden liquidada queda cerrada y es histórica. |
| Entrada | Pendiente, en preparación, entregada, cancelada | Una entrada incluida en una comanda se sella. El detalle técnico distingue emisión digital y confirmación de impresión. Las entregas se registran por entrada y conservan el estado operativo de la orden. |
| Subpago | Pendiente, liquidado | Se liquida con PIN. La gestión de un pendiente sin cobro se decidirá con el PM. |
| Pago de la orden | Sin pago, pago parcial, liquidada | Se deriva de los importes liquidados frente al total vigente y de las reservas pendientes. |

## Decisiones pendientes por entrega

| Entrega | Validación pendiente |
| --- | --- |
| PR 1 · Captura | Precisar si los meseros pueden ver y operar cualquier mesa o solo sus asignadas antes de habilitar operación real. Para validar el ticket en sitio, confirmar impresora, conexión, ancho y señal de impresión. El plan propone confirmación manual para la impresión desde navegador. |
| PR 2 · Excepciones | Confirmar quién puede autorizar retiros de entradas enviadas, catálogo de motivos y si cocina recibe aviso impreso. Definir cómo liberar una orden abandonada con saldo cero. |
| PR 3 · Cobros | Confirmar quién puede reabrir (incluido el Mesero), medios de pago, provisión y restablecimiento de PIN para cuentas existentes, y si se puede modificar el pedido cuando hay reservas o cobros. Acordar si puede cobrarse una entrada aún por entregar, cómo liquidar órdenes de total cero y cómo retirar una reserva pendiente sin movimiento de dinero. |
| Evolución posterior | Confirmar si existirán anulaciones o devoluciones de dinero ya cobrado, quién autoriza y efectos sobre caja, saldo e historial. Automatizar el cierre por horario requerirá definir horario, excepciones y actor. |

Consultar el [plan maestro de Fase 4](../plans/fase-4-ordenes-y-cobros.md) para los contratos técnicos, las opciones provisionales y sus pruebas.
