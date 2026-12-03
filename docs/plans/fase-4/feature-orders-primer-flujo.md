# Fase 2 · Primer flujo de órdenes y comandas

- **Fecha** 2 de diciembre de 2026.
- **Estado** Propuesta de trabajo. Reglas confirmadas y pendientes en [Órdenes, comandas y cobro](../../requirements/ordenes-y-comandas.md).
- **Base** `develop` con Fase 1 integrada y CI verificada.
- **Plan maestro de la fase:** [Plan Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md) (requiere [Fase 2 — Auditoría](../fase-2-auditoria.md) y [Fase 3 — Catálogos](../fase-3-catalogos.md)):
  1. [Captura, comandas y entregas](feature-orders-captura-y-comandas.md)
  2. [Excepciones y auditoría](feature-orders-excepciones-y-auditoria.md)
  3. [Cierre y cobros](feature-orders-cierre-y-cobros.md)

## Entregas

| Entrega | Alcance | Decisión previa |
| --- | --- | --- |
| Captura | Abrir o recuperar la orden de una mesa, capturar entradas y agregar nuevas a la misma orden. Mantener visibles los estados individuales. | Alcance de acceso por mesa u orden, momento de apertura y catálogo mínimo de productos. |
| Comanda y entrega | Generar el ticket de las entradas nuevas, imprimir desde la estación elegida y registrar la entrega por entrada. | Impresora y mecanismo de impresión, señal válida de emisión, manejo del fallo y de reimpresiones. |
| Excepciones | Retirar entradas enviadas o entregadas con motivo, autorización en servidor y auditoría persistente. | Quién autoriza, efecto en el saldo y aviso a cocina. Aprobar persistencia y permisos de consulta de auditoría. |
| Cierre y cobro | Preparar la cuenta y registrar pagos individuales hasta liquidarla. | Confirmar relación entre cierre y cobro, alcance de los meseros, cambios tras pago parcial y modalidad de división. |

La captura y la prueba con la impresora pueden prepararse en paralelo. El registro de entregas depende de que se haya definido cuándo una entrada pasa a preparación. La definición de pagos puede avanzar con el cliente durante esas entregas.

## Impresión e integridad

El envío de una comanda debe guardar una sola solicitud con las entradas que le corresponden. Una vez confirmada la transacción, se puede intentar imprimir. Registrar el resultado de ese intento por separado permite distinguir una comanda registrada de una cuya impresión sigue pendiente o es incierta. Si el mecanismo solo confirma que recibió la solicitud, falta acordar si esa señal es suficiente para pasar las entradas a preparación o si el mesero debe confirmar el ticket.

Probar primero un ticket representativo con la impresora y la estación previstas. Evaluar impresión desde el navegador o mediante un componente local solo si la prueba demuestra que hace falta mayor control. Acordar la política de reimpresión antes de automatizar reintentos que puedan generar una copia física.

## Criterios de aceptación

- **Entrega por entrada.** Al servir una parte del pedido, solo esas entradas pasan a entregadas. Una orden abierta admite entradas adicionales y su ticket incluye únicamente las entradas nuevas.
- **Emisión y reintento.** Dos solicitudes iguales de emisión producen una sola comanda en PostgreSQL. Ante un fallo o resultado incierto de impresión, el operador puede identificar la misma comanda y aplicar el procedimiento aprobado de reimpresión.
- **Integridad de la orden.** El servidor rechaza editar directamente producto o cantidad de una entrada en preparación o entregada. Un retiro autorizado exige motivo y conserva la entrada y su historial. Dos estaciones que editan a la vez conservan los cambios compatibles o reciben un conflicto explícito.
- **Auditoría.** Emisión, entregas, ajustes, cierre y pagos dejan evidencia vinculada a la orden según el diseño aprobado. Un rollback no deja evidencia de éxito de una operación que no se guardó.
- **Pagos.** Con la regla de cierre acordada, un pago inferior al saldo deja `pago_parcial`. Al liquidarlo pasa a `pagado`. Dos solicitudes repetidas o concurrentes no duplican el mismo pago ni registran un total por encima del saldo autorizado.

## Integración

Después de acordar el alcance, preparar los PR secuenciales desde `develop` según el [plan maestro de Fase 4](../fase-4-ordenes-y-cobros.md). Cada PR de implementación incluirá pruebas de autorización y estado. Las regresiones de concurrencia, rollback e idempotencia se comprobarán en PostgreSQL con conexiones independientes cuando corresponda.
