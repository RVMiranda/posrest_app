# Verificación de Fase 4 · Cierre, cobros y cancelaciones

- **Fecha:** 11 de diciembre de 2026.
- **Rama:** `feat/orders-close-payments` desde `develop` (`17990be`).
- **Estado:** PR 3 implementado y verificado localmente. Pendientes revisión, CI e integración.

## Resultado

- Cerrar detiene la captura. Reabrir requiere motivo, permiso y PIN propio. Cobrar una orden abierta permite cerrarla al quedar liquidada. Un cierre previo conserva su fecha.
- Los subpagos admiten importe, unidades de productos y reparto en partes iguales. La cuenta puede combinar modalidades. Los servicios conservan precios congelados, comparan reservas y unidades bajo el bloqueo de la orden y aplican idempotencia a la intención original.
- El Mesero puede cancelar entradas, reservas y órdenes dentro de su alcance con PIN y motivo de catálogo. Se admite cancelar una orden con entradas vigentes: se conservan las entradas y comandas como historial, se cancelan las reservas pendientes y se libera la mesa en la misma transacción. La orden cancelada deja de admitir captura, entrega o impresión operativa.
- Solo el Gerente puede anular un pago liquidado, con su PIN. La anulación conserva los datos del cobro. El importe queda por conciliar y se bloquean cobros nuevos y cambios de importes en esa orden. Si la mesa ya se había liberado, la orden pasa a revisión histórica sin recuperar su ocupación. El Gerente puede acceder a esos cobros desde el historial del tablero.
- El PIN usa `User.check_pin()`, controles de acceso y límite persistente de cinco intentos fallidos por cuenta en cinco minutos. Las vistas y los servicios excluyen el PIN de los informes de excepción, la bitácora y los resultados de formulario.

## Evidencia local

| Comprobación | Resultado |
| --- | --- |
| `ruff check backend infra/postgres`, `manage.py check`, `makemigrations --check --dry-run` | Pasaron. La migración corresponde al modelo. |
| `python manage.py test --noinput` | 95 pruebas aprobadas en PostgreSQL 17.12. Incluyen carreras entre cobros y cancelación, duplicados, centavos exactos, rollback de auditoría, permisos, reserva por unidades, CSRF y PIN. |
| `migrate --noinput` y `sync_roles` en desarrollo | Se aplicó `orders.0003_close_payments` sobre la base con Captura y Excepciones. Los grupos se sincronizaron y sus asignaciones exactas se verificaron en la suite. |
| `manage.py check --deploy` con configuración de producción | Solo el aviso HSTS `security.W004` registrado en fases previas. |

La migración introduce pagos y estados históricos. Una reversión después de registrar operaciones de PR 3 requiere un procedimiento de conservación de datos. Los formularios se probaron mediante el cliente HTTP de Django con CSRF y PostgreSQL.

## Pendientes operativos

- Definir devolución del dinero, conciliación, efectos en caja y reportes, y cuándo se puede retomar el cobro de una orden en revisión.
- Confirmar los medios de pago definitivos, quién más puede reabrir, la provisión y el restablecimiento del PIN de cuentas existentes, el aviso a cocina y la liquidación de órdenes con productos sin costo.
- Cierre y cobro rechazan entradas pendientes de emisión o impresión. Tras una impresión confirmada se permite cobrar antes de registrar todas las entregas. El comportamiento se mantiene como política provisional hasta validar el flujo real con el cliente.

[Plan del PR 3](../../plans/fase-4/feature-orders-cierre-y-cobros.md) · [Plan maestro de Fase 4](../../plans/fase-4-ordenes-y-cobros.md).
