# Roles e integridad del primer flujo

## Decisiones comunicadas por el PM

| Rol | Alcance definido |
| --- | --- |
| Administrador | Es el **único rol con acceso a Django Admin** (consulta de solo lectura sobre modelos operativos). Ejerce acceso completo a los permisos funcionales del sistema, incluidos historial de cobros, anulación de pagos liquidados con PIN y revisión de mermas. Solo un administrador puede asignar ese rol. El acceso a servicios externos se maneja por separado con las credenciales entregadas al cliente. |
| Gerente | Puede autorizar altas y bajas de usuarios y administrar personal, inventario, revisión de mermas, historial de cobros y anulación de pagos liquidados con PIN. El detalle de nómina sigue por validar. |
| Mesero | Puede tomar órdenes, agregar y quitar productos, cerrar la cuenta para detener nuevos pedidos y cobrar una cuenta abierta o cerrada con su PIN. Puede cancelar entradas, reservas y órdenes dentro de su alcance con su propio PIN y motivo de catálogo. |

El cliente confirmó el 28 de noviembre de 2026 que el mesero puede registrar el cobro de una cuenta abierta. El alcance actual prescinde de un rol específico de caja. Un futuro rol `Cajero` requerirá una definición nueva de permisos.

En la actualización del 2 de diciembre, el cliente confirmó que cocina recibe un ticket físico y que el mesero registra las entregas. La operación inicial carece de un rol de cocinero. El [flujo de órdenes y comandas](ordenes-y-comandas.md) recoge la confirmación del PM de que el cierre es independiente del cobro y que la reapertura requiere PIN.

## Seguridad en estaciones y auditoría

- Los cobros, reaperturas y cancelaciones exigen el PIN operativo propio del usuario autenticado. El modelo actual admite de 4 a 6 dígitos. La política para sesiones compartidas, otras acciones y altas o restablecimientos de PIN debe definirse antes de habilitar esos flujos.
- Las operaciones críticas deben dejar evidencia verificable. Las mutaciones existentes de usuarios conservan `posrest.audit`. La bitácora de [Fase 2](../plans/fase-2-auditoria.md) se integra en Órdenes: guarda el evento en PostgreSQL en la misma transacción e instante que la operación y emite el resumen al logger después del commit.

## Pendientes con el cliente

- Confirmar cómo se provisiona y restablece el PIN y si se necesita restringir su longitud dentro del rango admitido.
- Precisar quién ejecuta altas y bajas autorizadas, qué significa una baja, y cómo se crea el primer administrador.
- Validar el aviso a cocina ante retiros, el procedimiento de impresión y el alcance definitivo de la reapertura de una orden cerrada. Ver [órdenes, comandas y cobro](ordenes-y-comandas.md).
- Acordar el alcance por mesa u orden de los permisos del mesero y los permisos del gerente sobre información sensible de personal y nómina.
- Precisar qué cuentas abiertas puede cobrar cada mesero, quién puede reabrir y cuáles serán los medios de pago. Validar el procedimiento de devolución y conciliación después de una anulación.

## Criterios de aceptación para implementar el flujo

- Todo cambio protegido se autoriza en servidor. Se comprueba que un gerente puede autorizar altas y bajas dentro de su alcance y que ninguna vía de edición puede concederle el rol de administrador ni acceso a Django Admin.
- Si falla una operación a mitad de una transacción, los cambios de base de datos que forman parte de ella se revierten juntos.
- Dos estaciones que editan la misma orden conservan los cambios compatibles o reciben un conflicto explícito. La prueba se hace con conexiones independientes a PostgreSQL.
- Repetir la misma solicitud de envío de comanda produce un solo registro. Cuando exista impresión, la recuperación ante fallos o resultados inciertos se valida con reintentos controlados.
- El permiso del mesero para registrar pagos se verifica en servidor dentro del alcance acordado. Una solicitud repetida para el mismo cobro genera un solo registro, incluso con solicitudes concurrentes. La transición entre orden abierta, cierre y registro de un pago parcial o total se prueba según las reglas confirmadas en los requisitos del flujo.
