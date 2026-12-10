# Reglas de desarrollo

## Arquitectura y calidad de código
- Usar inglés para nombres de apps, modelos, campos y símbolos de código; español para la interfaz de usuario y toda la documentación del repositorio.
- Organizar Django por dominio e ir creando apps gradualmente conforme se confirmen reglas con el cliente. Usar modelos y restricciones de PostgreSQL para persistencia e invariantes, servicios para operaciones que coordinan cambios y vistas para autorización y gestión HTTP.
- Aplicar transacciones cortas (`transaction.atomic()`), bloqueos explícitos (`select_for_update()`) o control de concurrencia y claves de idempotencia en PostgreSQL para evitar inconsistencias, actualizaciones erróneas y operaciones duplicadas (comandas, cobros, movimientos de inventario).
- Para efectos externos o fallos transitorios (como impresión de comandas o tickets), diseñar un mecanismo controlado de reintentos fuera de la transacción crítica de base de datos, sin perder ni duplicar registros.
- Mantener la zona horaria operativa en `America/Mexico_City` con almacenamiento consciente de zona horaria (`USE_TZ = True`).

## Seguridad y auditoría
- Comprobar cambios y migraciones en PostgreSQL. Revisar permisos en servidor, CSRF, validación de entradas y manejo de errores. Restringir Django Admin exclusivamente al rol `Administrador`.
- Registrar toda operación crítica (altas/bajas de usuarios, anulaciones, descuentos, cortes de caja, ajustes de inventario) mediante auditoría trazable y el logger `posrest.audit`, sin exponer contraseñas ni datos sensibles.
- Mantener las credenciales y dependencias de desarrollo y producción separadas (`requirements/base.txt`, `dev.txt`, `prod.txt` y `compose.yaml`, `compose.override.yaml`, `compose.prod.yaml`).

## Git y migraciones
- Seguir la estrategia de ramas (`main`, `develop`, `feat/*`, `phase/*`, `fix/*`), commits en español y compatibilidad Windows/macOS definida en [Reglas de Git y GitHub](git-y-github.md).
- Las migraciones están permitidas durante el desarrollo; en producción requieren un usuario/credencial con privilegios dedicados y aprobación del PM. Coordinar con el responsable si dos cambios divergen en el grafo de migraciones.

## Documentación y organización de planes
- Registrar decisiones importantes en [docs/adr/](../adr/README.md) usando [la plantilla](../adr/0000-plantilla.md).
- Documentar las reglas de negocio por dominio/feature dentro de `docs/requirements/` (un archivo por dominio conforme crezca el proyecto) para evitar repeticiones y saturación.
- Mantener los procedimientos operativos en [docs/operations/](../operations/README.md) y los resultados verificados agrupados por fase en [docs/reports/](../reports/README.md) (`docs/reports/fase-<N>/`).
- Organizar `docs/plans/` con un plan maestro en la raíz por fase (`fase-<N>-<nombre>.md`) y una subcarpeta `docs/plans/fase-<N>/` para sus planes detallados con prefijo según su tipo:
  - `feature-<app>-<nombre>.md`: plan de desarrollo de una app o funcionalidad.
  - `test-<alcance>.md`: plan de pruebas.
  - `fix-<tema>.md`: plan de corrección de errores.
