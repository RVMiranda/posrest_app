# Ajuste de Servicio para la demostración

Propuesta implementada en `fix/service-demo-flow` desde `develop`. Los cambios siguen los criterios de jerarquía y agrupación de Apple Design y conservan las vistas operables por teclado.

| Flujo | Criterio de aceptación |
| --- | --- |
| Espacio y cobros | Las mesas y las comandas aprovechan el ancho disponible. El saldo pendiente y **Cobrar importe** se ven primero. **Dividir cuenta** agrupa cobros por productos, partes iguales y reservas. **Gestionar orden** contiene las acciones de cierre, reapertura y cancelación. |
| Confirmación | Cada formulario muestra el saldo o importe del subpago. Cobrar por importe propone el saldo disponible y permite editarlo. El subtotal de unidades seleccionadas y el reparto por centavos se actualizan en pantalla. El servidor valida los importes y las reservas. |
| Avisos y mesa | Los avisos superiores de Servicio desaparecen a los cinco segundos. Los errores de formulario permanecen junto al formulario. El tablero marca libre la mesa al confirmar la liquidación y permite acceder al ticket. Al cerrar el diálogo abierto por **Imprimir**, se vuelve a Mesas. |
| Comandas del día | Una mesa libre u ocupada muestra sus comandas emitidas desde la medianoche local de `America/Mexico_City`, con 24 resultados por página. El mesero conserva acceso únicamente a las órdenes que puede consultar. |
| Acceso de mesero | El inicio de sesión y una visita a la raíz llevan a `/orders/tables/`. El panel principal conserva el acceso de los demás roles. |

El navegador emite el mismo evento al terminar o cancelar su diálogo de impresión. El botón **Volver a mesas** sigue disponible para el flujo con el menú del navegador. La liberación depende de la liquidación registrada en PostgreSQL.
