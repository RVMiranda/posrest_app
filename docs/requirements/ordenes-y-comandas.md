# Órdenes, comandas y cobro

## Confirmado con el cliente

- El mesero toma el pedido en la mesa y captura la orden en POSRest.
- La comanda se imprime como ticket y se lleva físicamente a cocina. El alcance inicial carece de estación y rol de cocinero.
- Al servir los productos, el mesero marca las entradas correspondientes como entregadas.
- El mesero es quien puede cobrar. Sigue vigente la confirmación anterior sobre poder cobrar una cuenta abierta y sobre operar inicialmente sin rol de caja. Falta precisar si el flujo habitual de cierre debe ser un requisito técnico previo al cobro.

## Propuesta inicial del PM

Cada nueva solicitud de la mesa se agrega como entradas adicionales de la misma orden. Cada entrada tiene su propio estado y puede entregarse de forma independiente. Una comanda reúne las entradas nuevas que se envían juntas a cocina. Si el cliente pide algo adicional, se emite una nueva comanda con esas entradas.

| Elemento | Estados iniciales propuestos | Regla |
| --- | --- | --- |
| Orden | `abierta`, `cerrada` | Una orden abierta puede recibir entradas nuevas aunque otras ya estén entregadas. Cerrar la orden prepara la cuenta para el cobro. Quedan por confirmar el momento exacto de apertura y si puede reabrirse. |
| Entrada | `pendiente` antes de emitir, `en_preparacion`, `entregada`, `cancelada` (excepción con motivo) | Tras la emisión del ticket, la entrada pasa a preparación. El mesero la marca como entregada al servirla. En preparación o entregada queda protegida contra cambios directos de producto o cantidad; solo puede pasar a `cancelada` mediante retiro autorizado con motivo obligatorio. |
| Pago de la orden | `sin_pago`, `pago_parcial`, `pagado` | La cuenta puede dividirse entre personas de la mesa. Uno o más pagos pueden cubrir una parte. Al liquidar el saldo completo, el estado pasa a pagado. El estado de pago se conserva separado del estado de la orden. |

Una orden puede estar abierta con dos entradas entregadas y una en preparación. Puede estar cerrada con pago parcial y seguir pendiente de liquidar. Los estados de la tabla sirven para discutir el flujo. La forma de nombrarlos en código y sus transiciones definitivas se decidirán al implementar.

### Retiro de productos y auditoría

- Retirar una entrada ya enviada o entregada requiere una acción de cancelación o ajuste con motivo obligatorio. Ejemplos del PM incluyen preparación incorrecta y orden equivocada. Se conserva la entrada original, su estado anterior y el efecto del ajuste sobre la cuenta.
- El sistema registra automáticamente las acciones relevantes sin añadir un paso de auditoría para el mesero. El registro debe identificar actor, fecha, orden o entrada, acción, estado anterior y nuevo cuando corresponda, y justificación para las excepciones. Se debe acordar quién puede consultar el registro.
- El diseño deberá vincular los cambios críticos confirmados con su evidencia persistente (`apps/audit` en la misma transacción) y emitir al logger `posrest.audit` en `on_commit`. Toda autorización se implementará con permisos granulares de Django para facilitar futuros roles o estaciones sin reescribir servicios.

## Preguntas prioritarias de validación

1. **Impresión.** Confirmar impresora, conexión, estación que imprime y si el envío requiere diálogo o debe ser automático. Acordar qué evidencia habilita `en_preparacion` y qué hace el mesero si el ticket no sale o su resultado es incierto.
2. **Permisos y cancelación.** Confirmar qué mesas u órdenes puede operar cada mesero y quién autoriza el retiro de una entrada en preparación o entregada. Precisar qué efecto tiene sobre el cobro y si cocina recibe un aviso impreso.
3. **Cierre y pagos.** Confirmar si cerrar es obligatorio antes del primer pago, quién puede reabrir una orden, si se pueden agregar entradas con un pago parcial y si la división se hace por importe, por productos o de ambas maneras. Validar medios de pago, redondeos, anulaciones y devoluciones antes de implementar esas variantes.
