# Verificación de Fase 3 · Catálogo de menú

- **Fecha:** 7 de diciembre de 2026
- **Rama:** `feat/menu-catalog`, basada en `develop` (`ce60f32`, PR #6 de Mesas integrado).
- **Estado:** Segundo PR implementado y verificado localmente. La fase queda pendiente de revisión, CI e integración.
- **Entorno:** Windows, Docker Compose, Django 5.2 y PostgreSQL 17.12.

## Entregado

- Consulta en `/menu/` para Administrador, Gerente y Mesero. Solo muestra productos activos y disponibles de categorías activas. Administrador y Gerente pueden gestionar categorías, productos y disponibilidad en `/menu/manage/`. Django Admin da acceso de consulta al Administrador con permiso explícito.
- La baja lógica de una categoría oculta sus productos y conserva sus estados, precios y fechas. Al reactivarla vuelven a aparecer los productos activos y disponibles. Crear, trasladar o reactivar un producto requiere una categoría destino activa.
- Los nombres de categoría y SKU no vacíos son únicos sin distinguir mayúsculas, incluso para registros inactivos. Los precios usan `Decimal` de dos decimales y las ediciones completas detectan formularios desactualizados.
- El formulario de disponibilidad envía el estado solicitado. Repetir el mismo valor no modifica la fecha ni duplica la auditoría. Con HTMX actualiza el fragmento de disponibilidad. Sin JavaScript redirige al panel tras el POST.
- Las acciones de auditoría se guardan en la transacción del catálogo con el mismo instante de la operación. Una edición que cambia datos generales y precio produce ambos eventos. Si falla el segundo, se revierten los dos cambios de catálogo y la escritura del primer evento.

## Evidencia

| Comprobación | Resultado |
| --- | --- |
| `ruff check backend infra/postgres`, `manage.py check` y `makemigrations --check --dry-run` | Sin errores ni cambios de esquema pendientes de generar. |
| `python manage.py test --noinput` | 61 pruebas aprobadas en PostgreSQL 17.12. Incluyen carreras por duplicados, baja de categoría contra alta, traslado y reactivación, solicitudes concurrentes de disponibilidad, restricción SQL de precios no finitos, rollback, permisos y CSRF. |
| `migrate --noinput` y dos ejecuciones de `sync_roles` sobre la base local existente | `tables.0001_initial` ya estaba aplicada. Se aplicó `menu.0001_initial` y se comprobaron los permisos exactos de los tres grupos. |
| Instalación limpia en Compose efímero con configuración de producción | El migrador dedicado aplicó todas las migraciones. El rol cotidiano sincronizó grupos, escribió en el catálogo y registró los eventos. La sonda de Fase 2 confirmó que el rol cotidiano puede insertar y consultar eventos, con modificación y borrado rechazados. |
| `manage.py check --deploy` y `collectstatic --noinput` | Se recolectaron 133 archivos. El único aviso fue `security.W004` de HSTS, registrado desde Fase 2. |
| Edge con acceso externo bloqueado | Se consultaron Menú y Mesas desde el servidor local. El cambio a agotado usó el fragmento HTMX con CSRF y la recuperación a disponible usó el formulario HTML con JavaScript deshabilitado. Ambos cambios se reflejaron en la consulta. |

Se retiraron los entornos desechables al terminar las pruebas. El servidor de desarrollo quedó disponible para revisión. La CI de GitHub y la validación desde una estación física de la LAN siguen pendientes.

## Entrega a Fase 4

El catálogo expone la consulta de productos elegibles en `apps.menu.selectors.available_products`. La captura futura debe revalidar en servidor la mesa activa, el producto activo y disponible y la categoría activa. Cada entrada de orden conservará el nombre y precio capturados. [Plan maestro de Fase 3](../../plans/fase-3-catalogos.md).
