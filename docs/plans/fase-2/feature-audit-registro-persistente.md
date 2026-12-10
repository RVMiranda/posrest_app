# Plan de módulo · Auditoría persistente y silenciosa

- **Fase:** [Fase 2 — Auditoría](../fase-2-auditoria.md)
- **Rama local:** `feat/audit-persistent-log`, desde `develop`
- **Decisión de arquitectura:** [ADR-0004](../../adr/0004-auditoria-persistente.md)

## 1. Alcance y dependencias

Implementar `apps/audit`, su contrato de escritura y la consulta `/audit/`. La única dependencia de dominio es el modelo de usuario mediante `settings.AUTH_USER_MODEL`. Las referencias al resto de entidades son identificadores, con independencia de sus modelos y migraciones.

Fase 2 amplía la sincronización de permisos y valida el servicio con datos de prueba. Las altas, bajas y cambios de rol de `accounts` conservan su registro actual en `posrest.audit`. Su incorporación a la bitácora persistente se evaluará como una entrega posterior. Mesas, menú y órdenes consumirán el servicio al implementar sus propias operaciones.

## 2. Contrato de AuditEvent

| Campo | Tipo y regla inicial |
| --- | --- |
| `id` | `BigAutoField`. Sirve para identificar el evento y desempatar la ordenación temporal. |
| `actor` | FK a `AUTH_USER_MODEL` con `PROTECT`. Obligatorio para acciones humanas. Admite `NULL` únicamente en acciones de sistema previstas en el catálogo. La baja lógica de una cuenta conserva su vínculo. |
| `action`, `entity_type` | `CharField(max_length=64)` y `CharField(max_length=32)`. Códigos estables en inglés, agrupados por acción y tipo de entidad. Cada productor declara sus códigos y reglas al integrarse. |
| `entity_id`, `order_id` | Enteros de 64 bits con restricción de valor positivo. `entity_id` identifica el objeto afectado. `order_id` es opcional y vincula a la línea de tiempo de una orden. Se usan referencias simples a los dominios futuros. |
| `previous_state`, `new_state` | `CharField(max_length=32)`, con nulo cuando la acción carece de ese estado. El catálogo valida los valores aplicables a cada operación. |
| `reason_code` | `CharField(max_length=64)`, nulo para acciones ordinarias y obligatorio cuando el catálogo exige justificación. El código se presenta con su etiqueta en español. El texto libre de una excepción se evaluará en Fase 4 si el cliente lo requiere. |
| `metadata` | `JSONField(default=dict)`. Objeto de datos con claves y tipos permitidos por acción. El límite inicial del JSON serializado es 4 KiB en UTF-8. Usar referencias mínimas. Los futuros importes se representarán como cadenas decimales exactas cuando la acción los requiera. |
| `occurred_at` | `DateTimeField` obligatorio y consciente de zona horaria. Recibe el mismo instante que la operación de origen. Es la única referencia temporal del evento para el historial y el día operativo. |

La base comprueba las invariantes simples. El servicio valida la combinación de acción y entidad, los estados, el motivo, la presencia de actor y los datos admitidos. Rechazar claves desconocidas o sensibles, también en estructuras anidadas. Evitar pasar formularios, solicitudes, objetos completos o cuerpos de error. Los eventos y el logger excluyen contraseñas, PIN, hashes y credenciales.

## 3. Servicio, atomicidad y reloj compartido

- Punto de entrada `record_audit_event` con `actor_id`, `action`, `entity_type`, `entity_id` y `occurred_at` obligatorios en la llamada. Acepta también `order_id`, los estados, `reason_code` y `metadata` cuando apliquen. El llamador entrega la conexión de la transacción si difiere de la conexión por defecto.
- El servicio exige una transacción activa. La mutación del dominio y el `INSERT` de auditoría usan la misma conexión y el mismo `atomic()`. Un error al validar o insertar el evento aborta la mutación crítica. El rollback revierte ambos registros.
- Después de autorizar, validar y adquirir los bloqueos de la operación, el servicio de dominio captura **una sola vez** el tiempo consciente de zona del servidor en el momento de efectuar la transición. Reutiliza exactamente ese instante para la marca temporal del dominio, cuando la operación la persiste, y para `AuditEvent.occurred_at`. El campo de auditoría recibe el valor explícito, aunque el commit ocurra después de medianoche.
- El `id` sirve para desempatar el orden de consulta y puede asignarse antes del commit. La fecha operativa se determina con el instante compartido. La hora llega desde el servidor y las importaciones o correcciones retroactivas requerirán un contrato aparte.
- Usar `on_commit()` en la misma conexión para emitir un resumen aprobado a `posrest.audit`. El resumen toma la hora operativa del evento, aunque el logger registre su propia hora de emisión. Si el logger falla después del commit, la fila sigue siendo el registro oficial y se reporta el fallo por el mecanismo habitual de observación.
- Los productores gestionan la idempotencia de sus operaciones. Un reintento que devuelve una comanda o un pago ya registrado conserva también su evento anterior.

## 4. Protección de PostgreSQL y migración

- El rol migrador es dueño de la tabla. La credencial cotidiana de Django, distinta del dueño y sin membresía en el rol dueño, queda con `SELECT`, `INSERT` y el uso de secuencia necesario. Las concesiones generales actuales deben exceptuar la tabla de auditoría. Verificar que el rol cotidiano carece de `UPDATE`, `DELETE` y `TRUNCATE`, incluso por roles heredados o `PUBLIC`.
- La tarea de migración debe recibir de forma separada el **nombre** del rol cotidiano al que ajusta los permisos. En el Compose actual, `POSTGRES_APP_USER` dentro de `migrate` identifica al migrador. En `compose.prod.yaml`, pasar `POSTGRES_AUDIT_RUNTIME_ROLE: ${POSTGRES_APP_USER}` al servicio `migrate` permite revocar las concesiones del rol correcto. En producción, el procedimiento falla si falta el rol destinatario o coincide con el dueño. Probar instalación limpia y actualización de una base existente.
- En `infra/postgres/init-roles.sh`, además de la revocación aplicada por la migración, incorporar un `REVOKE UPDATE, DELETE, TRUNCATE ON TABLE public.audit_auditevent` condicional (`IF to_regclass('public.audit_auditevent') IS NOT NULL`) después del `GRANT ... ON ALL TABLES` para que reejecutar `init-roles.sh` en el futuro nunca vuelva a otorgar permisos de modificación o borrado sobre la bitácora.
- Incorporar un trigger de sentencia `BEFORE UPDATE OR DELETE` que rechace ambas operaciones, incluso por SQL directo. Complementa las restricciones del modelo, del Admin y de la credencial web. `TRUNCATE` queda bloqueado por privilegios en la cuenta cotidiana, lo que deja disponible la preparación y limpieza de bases desechables con su rol de pruebas.
- Aplicar la separación a migraciones futuras y verificar los permisos después de una restauración. Los roles privilegiados de infraestructura continúan bajo control operativo. Cualquier retención, purga o reparación requerirá política y procedimiento aprobados.

## 5. Permisos, sync_roles y lectura

- Definir `default_permissions = ()` en `AuditEvent.Meta` y declarar explícitamente únicamente el permiso `("view_audit_log", "Puede consultar el registro de auditoría")`, evitando que Django cree permisos innecesarios de escritura (`add_auditevent`, `change_auditevent`, `delete_auditevent`).
- Cambiar el registro de permisos gestionados a referencias completas `(app_label, model, codename)`. Conservar la matriz actual de cuentas y añadir `(audit, auditevent, view_audit_log)` a Administrador y Gerente. Mesero queda fuera. La matriz usa nombres de permisos y evita importar modelos o servicios desde `accounts`.
- Resolver todos los permisos exactos antes de reemplazar asignaciones, dentro de una transacción. Un permiso faltante cancela la sincronización e identifica la referencia sin dejar grupos parcialmente actualizados. El registro sigue siendo la fuente de verdad de los grupos de rol. Los grupos ajenos al catálogo y sus asignaciones se conservan. Ejecutar `sync_roles` después de que `migrate` termine de crear los permisos.
- `/audit/` es una vista de solo lectura. Exige una cuenta autenticada y activa, rol Administrador o Gerente y `audit.view_audit_log`. Un permiso residual de Mesero carece de efecto. Mostrar un resumen autorizado y mantener la navegación operativa del Mesero libre de enlaces de auditoría. Si se registra el modelo en Django Admin, la consulta exclusiva del Administrador también comprobará el permiso personalizado y deshabilitará todas las acciones de escritura, incluido el borrado masivo.
- Filtrar por fecha operativa, actor, código de acción y `order_id`. Convertir cada fecha local en un intervalo de dos medianoches conscientes de `America/Mexico_City`, con inicio incluido y fin excluido. Comparar sobre `occurred_at` para conservar el uso del índice. La interfaz muestra la hora local usando la misma zona.
- Ordenar por `occurred_at DESC, id DESC`. Usar paginación por cursor sobre ese par, asociado a los filtros activos, con 50 eventos por página inicialmente. Rechazar cursores y filtros inválidos de manera controlada. Cargar el actor en la misma consulta.
- Crear un B-tree para `(occurred_at, id)` y otro para `(order_id, occurred_at, id)`. Revisar los demás índices con `EXPLAIN` y datos representativos antes de añadirlos. Evitar un índice simple redundante sobre la hora.

## 6. Evidencia obligatoria

| Área | Casos para cerrar la fase |
| --- | --- |
| Persistencia | Commit, rollback externo y rollback de un savepoint. Un fallo al insertar revierte el cambio de dominio. El fallo del logger tras el commit conserva el registro persistente. |
| Fecha operativa | Operaciones justo antes y después de la medianoche local, con un commit posterior a medianoche. La marca del dominio coincide exactamente con `occurred_at` y el evento pertenece al mismo día operativo. Probar un instante equivalente expresado con otro desplazamiento. |
| Protección | PostgreSQL 17 con un rol cotidiano distinto del dueño. Inserción y lectura permitidas, `UPDATE`, `DELETE` y `TRUNCATE` rechazados. Probar el trigger con un rol de prueba que sí tenga privilegios de modificación. Probar también escrituras denegadas desde Admin y la conservación del actor tras la baja lógica. |
| Permisos | Instalación limpia y actualización, `sync_roles` repetible, permiso faltante sin cambios parciales, grupos ajenos conservados y Mesero rechazado incluso con una concesión residual. |
| Datos y consulta | Validación de referencias, motivo por acción, carga anidada con un secreto sintético y ausencia del valor en tabla, logger y HTML. Paginación con marcas de tiempo iguales y entradas nuevas, filtros inválidos, y revisión de las consultas por orden y día. |

La CI general del repositorio se complementará con una prueba que aplique el esquema y las concesiones usando el rol migrador y consulte con el rol cotidiano. Guardar los comandos, resultados y limitaciones en [reportes de Fase 2](../../reports/fase-2/README.md). Las políticas de retención y los eventos históricos de cuentas quedan para decisión posterior.
