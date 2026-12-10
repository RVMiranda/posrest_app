# Verificación de Fase 2 · Auditoría persistente

- **Fecha:** 3 de diciembre de 2026
- **Rama:** `feat/audit-persistent-log`, basada en `develop` (`fcfbe98`)
- **Entorno:** Windows, Docker Compose y PostgreSQL 17.12 en proyectos desechables
- **Estado:** Implementación verificada localmente y lista para revisión

## Entregado

- `AuditEvent` con permiso único `audit.view_audit_log`, índices para fecha y orden y migración inicial con trigger de solo inserción.
- Servicio de escritura dentro de la transacción de dominio. El evento conserva el instante recibido y el logger emite un resumen después del commit, con la hora operativa de `America/Mexico_City`.
- `sync_roles` resuelve los permisos por aplicación, modelo y código. Administrador y Gerente pueden consultar `/audit/` con filtros y paginación. Django Admin ofrece consulta de solo lectura a los administradores autorizados.
- Compose pasa el nombre del rol cotidiano al migrador. El inicializador de credenciales mantiene la excepción de la bitácora cuando se reaplica. GitHub Actions ejecutará la prueba con ambos roles usando un PostgreSQL efímero.

## Evidencia

| Comprobación | Resultado |
| --- | --- |
| `ruff check` en el backend y la sonda de PostgreSQL | Pasó. |
| `python manage.py check` y `makemigrations --check --dry-run` | Sin incidencias ni cambios de esquema pendientes. |
| `python manage.py test --noinput` | 40 pruebas aprobadas. Incluyen commit y rollback, cambio de fecha en Ciudad de México, fallos de inserción y de logger, restricciones y trigger, roles, filtros y paginación. |
| instalación limpia en Compose con configuración de producción | `audit.0001_initial` aplicada por el migrador. El rol cotidiano pudo insertar y consultar, con rechazo de `UPDATE`, `DELETE` y `TRUNCATE` por privilegios. |
| actualización de una base con esquema de Fase 1 | La migración de auditoría se aplicó sobre la base anterior de prueba. Se comprobó la propiedad de la tabla, los privilegios del rol cotidiano y la sincronización de permisos. |
| reejecución de `infra/postgres/init-roles.sh` | Conservó el bloqueo de escritura sobre el historial. La sonda volvió a pasar en las dos configuraciones. |
| `manage.py check --deploy` | Solo el aviso `security.W004` de HSTS, que permanece pendiente de la configuración de HTTPS del establecimiento. |

Las pruebas usaron credenciales y datos temporales. Los contenedores y volúmenes desechables se retiraron al terminar. La CI de GitHub queda por ejecutar después de publicar la rama.

## Alcance para las siguientes fases

Las altas, bajas y cambios de rol de `accounts` continúan emitiendo al logger existente. El servicio de auditoría está listo para que los nuevos módulos registren eventos cuando implementen sus operaciones. La política de conservación y las excepciones que requieran motivos adicionales se acordarán con el PM. Consultar el [plan técnico](../../plans/fase-2/feature-audit-registro-persistente.md) y el [runbook de despliegue](../../operations/entornos-y-despliegue.md).
