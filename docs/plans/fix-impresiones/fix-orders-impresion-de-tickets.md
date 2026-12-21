# Plan de ajuste · Ticket de cuenta y comanda de cocina

- **Fecha:** 12 de diciembre de 2026.
- **Estado:** Implementado localmente. Modelo de impresora, ancho definitivo y pruebas físicas pendientes.
- **Base:** `develop` (`344ce26`, PR #13). Ajuste de Órdenes y cobros implementado en la misma rama del plan, `docs/print-tickets`.
- **Referencias:** [Fase 4](../fase-4-ordenes-y-cobros.md), [requisitos de Órdenes](../../requirements/ordenes-y-comandas.md), [ADR de interfaz](../../adr/0002-estrategia-ui-y-actualizaciones.md).

## Alcance y punto de partida

El negocio se identifica como **TRENZAS Y CONCHAS MEXICANAS**. La nota actual orienta el orden de lectura del ticket del cliente: encabezado, identificación, consumo, total y desglose del cobro. La comanda de referencia orienta el orden de lectura en cocina: mesa, responsable y productos por preparar. Las tres piezas fotografiadas cumplen funciones distintas. El voucher de terminal sirve como referencia del contexto comercial. Los datos impresos en las fotos se tratan como ejemplos y las imágenes quedan fuera del repositorio.

PosRest ya tiene una vista de comanda independiente y otra integrada al panel de Servicio. Ambas ofrecen vistas de 58 y 80 mm y separan el diálogo de impresión de la confirmación física. El cobro ya registra la liquidación, los subpagos y sus medios. Esta entrega añade la salida imprimible de la cuenta y unifica el contenido de la comanda entre sus dos vistas.

## Ticket para el cliente

| Bloque | Contenido propuesto y origen |
| --- | --- |
| Encabezado | **TRENZAS Y CONCHAS MEXICANAS** y **Cuenta pagada**. El nombre va centrado y puede ocupar dos líneas. |
| Identificación | Referencia **Orden #** con el ID existente, mesa, fecha y hora de liquidación desde `Order.paid_at` en `America/Mexico_City`. La referencia se conserva en copias. Se usa un folio independiente solo si el cliente lo solicita y define su numeración. |
| Consumo | Cantidad, nombre e importe por renglón a partir del nombre y precio guardados al capturar. Excluir entradas canceladas. Las notas de preparación se reservan para la comanda. |
| Totales | **Total pagado** destacado en MXN, con dos decimales y cifras alineadas a la derecha. El subtotal aparece solo si en el futuro existe un desglose confirmado que lo distinga del total. |
| Medios de pago | Sumar los subpagos liquidados vigentes por medio de pago. El caso mixto usa una línea por medio y conserva el total general. Los pagos por importe sin unidades asignadas no se atribuyen a productos. |
| Pie | Un solo agradecimiento. RFC, domicilios, personas, descuentos, total con letra, cambio, propina y leyenda comercial se incorporan solo cuando el cliente confirme su necesidad, texto y fuente. |

La propuesta inicial habilita **Imprimir ticket de cuenta** al terminar el cobro que liquida la orden, desde el resultado del panel, también si la cuenta estaba abierta. Una cuenta cerrada todavía por cobrar, una reserva o un pago parcial no generan una **Cuenta pagada**. Mantener disponible la ruta directa desde el detalle autorizado de la orden para que el mesero pueda recuperar el ticket aun si la mesa ya tiene otra orden. El historial de cobros de Gerente conserva su permiso actual.

Resolver la elegibilidad y cruces de importes en el servidor. Mostrar el documento cuando el saldo vigente esté liquidado, los pagos liquidados sumen el total y no haya conciliación pendiente. Si se anula un pago liquidado, rechazar la salida como cuenta pagada mientras la orden quede en revisión. Mantener el historial de la operación. La vista de impresión puede consultarse de nuevo con la misma referencia y fecha de liquidación. Cada consulta es de solo lectura y pasa por el permiso de consulta y alcance por orden. Abrir, cancelar o repetir el diálogo de impresión no cobra, modifica la orden ni registra una devolución. Se excluyen PIN, hashes, números de tarjeta, códigos de autorización y datos del voucher.

Ejemplo con datos ficticios:

```text
       TRENZAS Y CONCHAS
            MEXICANAS
           CUENTA PAGADA
Orden #125 · Mesa M03
12/12/2026 · 10:42
--------------------------------
CANT  PRODUCTO           IMPORTE
  1   Americano           $65.00
  1   Concha de vainilla  $35.00
--------------------------------
TOTAL PAGADO             $100.00
Efectivo                  $35.00
Tarjeta                   $65.00

     Gracias por su visita
```

### Comprobante individual de cuenta dividida

El PM confirmó un comprobante por cada subpago liquidado de una cuenta dividida. Se habilita al confirmar ese cobro, aunque la cuenta general conserve saldo. En el panel se ofrece **Imprimir comprobante** en el renglón del subpago correspondiente. Cuando queda liquidada toda la orden, el ticket consolidado sigue disponible.

| Bloque | Contenido y regla |
| --- | --- |
| Identificación | **Pago individual**, nombre del negocio, referencia de orden y de subpago, mesa, fecha y hora desde `OrderPayment.settled_at` en `America/Mexico_City`. La misma referencia identifica las copias. |
| Pago | **Importe pagado** desde `OrderPayment.amount` y medio desde `OrderPayment.method`. El importe coincide al centavo con el subpago registrado. |
| División por productos | Imprimir solo las asignaciones de `OrderPaymentItem` de ese subpago. Usar el nombre congelado en la entrada, la cantidad asignada y el precio unitario congelado en la asignación. La suma de los renglones coincide con el importe pagado. |
| División por importe o partes iguales | Mostrar **Parte de la cuenta · Sin productos asignados** y el importe exacto cobrado. Cada parte conserva sus centavos registrados. En una cuenta mixta cada comprobante sigue la regla de su subpago. |

La consulta debe validar el alcance de la orden, la pertenencia del subpago a esa orden y su estado **Liquidado**. Un subpago pendiente o anulado queda fuera de la salida como pago válido, incluso si conserva los datos históricos de una liquidación anterior. La impresión y la recuperación son de solo lectura y reutilizan los perfiles de papel de la cuenta consolidada.

```text
       TRENZAS Y CONCHAS
            MEXICANAS
          PAGO INDIVIDUAL
Orden #125 · Subpago #501
Mesa M03 · 12/12/2026 · 10:39
--------------------------------
1 × Americano              $65.00
IMPORTE PAGADO             $65.00
Tarjeta
```

## Comanda para cocina

- Encabezar con **Comanda**, referencia existente de orden y número de comanda, código de mesa guardado al emitir e identificador operativo del usuario que la emitió (`KitchenTicket.emitted_by`). La primera versión usa el nombre de usuario. Si hace falta conservar el rótulo exacto tras renombrar al operador, acordar ese requisito antes de agregar una instantánea.
- Imprimir exclusivamente las entradas de esa comanda. Destacar **cantidad × producto** y ubicar debajo la nota de cocina solo cuando tenga contenido. Conservar notas separadas por entrada. Prescindir de precios, importes, formas de pago y campos del talonario ajenos a cocina. Fecha y hora quedan como dato secundario por confirmar.
- Reutilizar la misma plantilla parcial del papel en la ruta directa y el panel. Mantener el permiso de reimpresión, la marca **Reimpresión**, el bloqueo de comandas con cancelaciones según la política vigente y el registro auditado de resultados. Ante impresión incierta, recuperar la misma comanda. El cambio a **En preparación** sigue dependiendo de la confirmación.

```text
         COMANDA 125-2
Mesa M03
Emitió: Alex
--------------------------------
2 × Americano
1 × Concha de vainilla
    Nota: calentar
```

## Maquetación y secuencia técnica

1. Aplicar la jerarquía tipográfica y la agrupación de Apple Design con criterios de papel térmico. En cocina se detectan primero la mesa y las cantidades. En la cuenta se detecta primero el total. Usar texto negro sobre blanco, tipografía local, cantidades en negrita, cifras tabulares y separadores simples. Permitir que nombres, notas e importes largos envuelvan en sus zonas sin mezclarse con el renglón siguiente.
2. Usar Django Templates y CSS de impresión local. Compartir reglas de papel, márgenes y tipografía entre las dos salidas, con plantillas distintas para cuenta y cocina. Mantener **58 y 80 mm** como perfiles de prueba provisionales. Ajustar al ancho imprimible real del controlador y permitir que el papel crezca en altura. Evitar cortes entre un producto y su nota cuando el navegador lo permita.
3. Reutilizar el flujo de impresión del navegador y conservar el acceso por menú de impresión sin JavaScript. Mostrar controles y avisos en pantalla, y reservar el papel para el documento. Mantener la operación en LAN con recursos locales.
4. Integrar el ticket de cuenta después de liquidar la orden y los comprobantes individuales desde cada subpago confirmado. Añadir recuperación autorizada y reutilizar el servicio de saldos y las asignaciones existentes. Centralizar la comanda impresa sin tocar sus transiciones. La propuesta parte de los datos existentes.

## Criterios de aceptación

| Comprobación | Resultado esperado |
| --- | --- |
| Cuenta pagada | Imprimir una orden liquidada con un solo medio o varios. Cantidades, nombres congelados e importes coinciden con la orden. La suma por medios coincide al centavo con el total, incluso con un subpago por productos y otro por importe. |
| Comprobantes individuales | Con la cuenta aún parcial, imprimir las unidades de un subpago liquidado por productos y emitir otro por importe, sin atribuirle unidades. Verificar partes iguales con ajuste de centavos, asignaciones de unidades de una misma entrada a distintos subpagos y recuperación de la misma referencia. Rechazar pendientes, anulados y cruces entre órdenes. |
| Estados y acceso | Probar cierre sin pago, pago parcial, reservas, liquidación directa desde abierta, anulación en revisión y usuario fuera del alcance de la orden. Solo una liquidación válida y autorizada permite imprimir la cuenta. Repetir la vista conserva la referencia sin crear otro cobro. |
| Comanda | Una mesa con más de una comanda imprime solo las entradas elegidas. Una nota larga o una unidad con nota se lee junto a su producto. Las dos vistas muestran el mismo papel. Incertidumbre, confirmación, reimpresión y cancelaciones conservan su comportamiento actual. |
| Perfiles de papel | Revisar 58 y 80 mm en la vista de impresión de un navegador en Windows. Probar nombre del negocio en dos líneas, productos y notas largas, cantidades de varios dígitos y un ticket largo. Los controles quedan fuera del papel. |
| Pruebas en entorno real | Imprimir ambos documentos en la impresora del local y verificar márgenes, corte, legibilidad y funcionamiento sin Internet. Registrar modelo, conexión, configuración del controlador y ancho imprimible. |

Ejecutar la suite de Django en PostgreSQL y documentar verificación en navegador y prueba física en el [índice de reportes de Fase 4](../../reports/fase-4/README.md). Playwright puede comprobar contenido, navegación y estilos de impresión con datos ficticios. La validación del papel se registra por separado.

## Decisiones pendientes

1. **Equipo y papel.** Confirmar modelo, conexión, ancho del rollo y ancho útil. Mantener ambos perfiles de prueba hasta verificar el controlador y decidir el predeterminado.
2. **Datos comerciales.** Confirmar campos del encabezado y pie, numeración y texto comercial autorizado. Provisionalmente usar solo el nombre confirmado, la referencia de orden y un agradecimiento. Si se aprueban datos adicionales, definir cómo se configuran y cómo se muestran en copias históricas.
3. **Copias.** Confirmar si las copias del ticket consolidado y de los comprobantes individuales deben marcarse y si hace falta registrar su impresión.
