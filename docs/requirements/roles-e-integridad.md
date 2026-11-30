# Roles e integridad del primer flujo

## Decisiones comunicadas por el PM

| Rol | Alcance definido |
| --- | --- |
| Administrador | Tiene todos los permisos funcionales y es el **único rol con acceso a Django Admin**. Solo un administrador puede asignar ese rol. El acceso a servicios externos se maneja por separado con las credenciales entregadas al cliente. |
| Gerente | Puede autorizar altas y bajas de usuarios y administrar personal, inventario y nómina. El detalle de acciones y el alcance de cada área siguen por validar. |
| Mesero | Puede tomar órdenes, agregar y quitar productos, cerrar la cuenta para que pase a cobro y cobrar una cuenta abierta. |

El cliente confirmó el 28 de noviembre de 2026 que el mesero puede registrar el cobro de una cuenta abierta. El alcance actual prescinde de un rol específico de caja. Un futuro rol `Cajero` requerirá una definición nueva de permisos.

## Seguridad en estaciones y auditoría

- Para evitar suplantaciones en estaciones compartidas, está en evaluación operar con sesión abierta en terminal y solicitar una **clave numérica (PIN de 4 o 6 dígitos)** al ejecutar operaciones sensibles o de captura para identificar con certeza al mesero responsable.
- Las operaciones críticas (usuarios, anulaciones, descuentos, caja, inventario) deben dejar registro en logs de auditoría (`posrest.audit`) y trazabilidad verificable para prevenir fraudes o discrepancias financieras.

## Pendientes con el cliente

- Confirmar el rol de cocinero, sus acciones y su acceso a datos.
- Confirmar si se utilizará PIN de 4 o 6 dígitos por operación en estaciones compartidas.
- Precisar quién ejecuta altas y bajas autorizadas, qué significa una baja, y cómo se crea el primer administrador.
- Determinar quién puede modificar una orden después de enviar una comanda y si cerrar la cuenta impide ediciones o permite reabrirla. Confirmar si cocina usa pantalla, impresión o ambas.
- Acordar el alcance por mesa u orden de los permisos del mesero y los permisos del gerente sobre información sensible de personal y nómina.
- Precisar qué cuentas abiertas puede cobrar cada mesero, cómo se relacionan el cierre para cobro y el registro del pago, y cuál es el estado resultante. Validar medios de pago y tratamiento de pagos divididos, anulaciones y devoluciones antes de implementarlos.

## Criterios de aceptación para implementar el flujo

- Todo cambio protegido se autoriza en servidor. Se comprueba que un gerente puede autorizar altas y bajas dentro de su alcance y que ninguna vía de edición puede concederle el rol de administrador ni acceso a Django Admin.
- Si falla una operación a mitad de una transacción, los cambios de base de datos que forman parte de ella se revierten juntos.
- Dos estaciones que editan la misma orden conservan los cambios compatibles o reciben un conflicto explícito. La prueba se hace con conexiones independientes a PostgreSQL.
- Repetir la misma solicitud de envío de comanda produce un solo registro. Cuando exista impresión, la recuperación ante fallos o resultados inciertos se valida con reintentos controlados.
- Un mesero autorizado puede registrar el pago de una cuenta abierta dentro del alcance que se acuerde. El permiso se verifica en servidor sin exigir un rol de caja. Una solicitud repetida para el mismo cobro genera un solo registro, incluso con solicitudes concurrentes. El cierre para cobro se prueba de acuerdo con la transición que se valide con el cliente.
