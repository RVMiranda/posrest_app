# Plan Fase 3 — Catálogos operativos y assets locales (`apps/tables` y `apps/menu`)

- **Fecha:** 7 de diciembre de 2026
- **Estado:** Mesas integrado en `develop` (PR #6, `ce60f32`). Menú implementado y verificado localmente en `feat/menu-catalog`, pendiente de CI e integración.
- **Depende de:** [Fase 1 — Fundamentos](fase-1-fundamentos.md) y [Fase 2 — Auditoría](fase-2-auditoria.md) (ambas integradas en `develop`)
- **Decisiones aplicables:** [ADR-0002 — UI y actualizaciones](../adr/0002-estrategia-ui-y-actualizaciones.md) · [ADR-0004 — Auditoría persistente](../adr/0004-auditoria-persistente.md)
- **Reportes de la fase:** [docs/reports/fase-3/](../reports/fase-3/README.md)

## 1. Objetivo

Construir los dos catálogos base que consumirá la operación diaria —mesas (`apps/tables`) y menú (`apps/menu`)— junto con los recursos estáticos locales (`HTMX` y `Alpine.js` con soporte CSRF en `base.html`, sin CDN), cumpliendo estrictamente los contratos de auditoría y permisos integrados en Fase 2 y manteniendo cero acoplamiento con `apps/orders`.

## 2. Reglas transversales obligatorias de Fase 3

1. **Orden secuencial de PRs:** integrar primero `feat/tables-catalog` y abrir `feat/menu-catalog` desde el `develop` que ya incluya el primer PR. Ambas apps tocan configuración, URL raíz, permisos, contratos de auditoría y dashboard. El primer PR es responsable de `base.html` y `static/vendor/`. Cada PR debe incluir su propia migración y evidencia.
2. **Contrato de auditoría (`apps/audit`):** registrar cada acción en `AUDIT_ACTIONS` con etiqueta en español, actor humano y PK de la entidad. En la misma transacción y conexión, capturar `timezone.now()` una vez después de adquirir bloqueos y validar el cambio, y compartirlo entre las marcas del modelo y `AuditEvent.occurred_at`. Para catálogos, `order_id` y `reason_code` son `None`. Construir la metadata plana con los campos tipados del plan desde valores validados, sin copiar el POST, texto libre ni datos sensibles. Cada productor comprueba los campos de metadata que le corresponden, porque `AuditAction.metadata_types` admite claves pero no obliga a incluirlas. El servicio de auditoría ya registra en `posrest.audit` después del commit.
3. **Permisos granulares (`default_permissions = ()`):** declarar permisos explícitos por modelo y añadir los triples `(app_label, model, codename)` a `ROLE_PERMISSIONS` conservando las asignaciones de cuentas y auditoría. En una base nueva y en una actualizada desde Fase 2, ejecutar `migrate` y luego `sync_roles` según el [procedimiento vigente](../operations/entornos-y-despliegue.md). Ejecutar `sync_roles` dos veces y comprobar asignaciones exactas y acceso de usuarios existentes. Verificar rol activo y permiso en servidor, incluidos servicios de escritura, aunque el usuario conserve un permiso residual.
4. **Django Admin en solo lectura:** `Table`, `Category` y `Product` se consultan en `/admin/` únicamente por `Administrador` (con `add`, `change`, `delete` y acciones masivas deshabilitadas), centralizando toda escritura auditada en los servicios y vistas operativas (`/tables/manage/` y `/menu/manage/`).
5. **Unicidad y concurrencia en PostgreSQL:** normalizar y validar en servidor, con `CheckConstraint` para invariantes locales y `UniqueConstraint(Lower(...))` para unicidad. Capturar `django.db.IntegrityError` fuera del savepoint de escritura y traducir solo la `UniqueViolation` de la restricción esperada, identificada por `__cause__` y `diag.constraint_name`, siguiendo el patrón de `accounts`. Bloquear las filas relevantes antes de comparar y mutar. Una operación sin cambio conserva `updated_at` y no genera evento. Rechazar una edición completa si la versión `updated_at` leída bajo bloqueo difiere de la que cargó el formulario, y pedir recargar.

## 3. Planes de funcionalidad de la fase (orden obligatorio)

| Orden | Plan | Rama desde `develop` | Alcance |
| --- | --- | --- | --- |
| 1 | [feature-tables-mesas.md](fase-3/feature-tables-mesas.md) | `feat/tables-catalog` | App `apps/tables` (`Table`, restricciones PostgreSQL, auditoría en `apps/audit`, permisos granulares, panel `/tables/manage/`, Admin solo lectura) + vendor local de `HTMX` y `Alpine.js` + `X-CSRFToken` en `base.html`. |
| 2 | [feature-menu-catalogo.md](fase-3/feature-menu-catalogo.md) | `feat/menu-catalog` | App `apps/menu` (`Category`, `Product` con `Decimal >= 0`, disponibilidad rápida vía HTMX, baja lógica, auditoría en `apps/audit`, permisos granulares, panel `/menu/manage/`, Admin solo lectura). |

## 4. Criterios de cierre

- Restricciones `CheckConstraint` y `UniqueConstraint(Lower(...))` verificadas en PostgreSQL 17.
- Ninguna app de Fase 3 importa `orders` ni depende de la otra app de catálogo.
- Cada cambio real genera los eventos definidos para la operación, con `occurred_at` compartido; un rollback, un rechazo o un no-op no deja eventos de operación ni el resumen de éxito en `posrest.audit`. Verificar el filtro de acciones y el día operativo en `/audit/`, incluyendo instantes a ambos lados de medianoche de `America/Mexico_City`.
- Ejecutar `collectstatic` en un entorno de comprobación. Con un navegador con salida a Internet deshabilitada y acceso LAN, comprobar la carga de recursos locales y el uso de ambos catálogos. Probar POST con CSRF válido, rechazo con CSRF ausente o inválido y el formulario HTML del cambio de disponibilidad sin JavaScript.
- `ruff check backend infra/postgres`, `manage.py check`, `manage.py check --deploy` con configuración de producción, `makemigrations --check --dry-run`, suite completa y CI en PostgreSQL. Usar `TransactionTestCase` y conexiones independientes para las carreras, sincronizadas mediante barreras o eventos y con espera acotada. Registrar comandos, resultados y limitaciones en [docs/reports/fase-3/](../reports/fase-3/README.md).

## 5. Contrato para Fase 4

- `orders` consumirá los IDs estables de mesa y producto y revalidará en servidor la elegibilidad al abrir una orden o capturar una entrada. Una mesa debe estar activa para abrir una orden nueva. Un producto es elegible si está activo, disponible y su categoría está activa. La vista de catálogo y la validación futura deben compartir esta regla.
- Los cambios de catálogo se aplican a selecciones nuevas. Fase 4 conserva las órdenes existentes y congela nombre y precio de cada producto al capturar la entrada. Fase 3 deja fuera ocupación de mesas, recetas, inventario y enrutamiento de impresión.
