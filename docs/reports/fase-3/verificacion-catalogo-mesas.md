# Verificación de Fase 3 · Catálogo de mesas

- **Fecha:** 7 de diciembre de 2026
- **Rama:** `feat/tables-catalog`, basada en `develop` (`5801225`)
- **Estado:** Primer PR implementado y verificado localmente, pendiente de revisión y CI en GitHub.
- **Entorno:** Windows, Docker Compose, Django 5.2 y PostgreSQL 17.12.

## Entregado

- Consulta de mesas activas en `/tables/` para Administrador, Gerente y Mesero. Alta, edición, baja lógica y reactivación en `/tables/manage/` para Administrador y Gerente. Django Admin permite consulta al Administrador con permiso explícito.
- La migración inicial crea controles de capacidad positiva, código y nombre no vacíos y código único sin distinguir mayúsculas. Los códigos de mesas inactivas siguen reservados. Las ediciones comparan la versión del formulario con la fila bloqueada y devuelven HTTP 409 si quedó desactualizada.
- Las cuatro acciones de catálogo registran el actor y el ID de mesa en PostgreSQL, con el mismo instante que la operación. Un fallo de auditoría revierte el cambio. Una solicitud repetida que no cambia el estado conserva la fecha y no duplica el evento.
- HTMX 2.0.11 y Alpine.js 3.17.6 se sirven desde estáticos locales con versiones, hashes y licencias registrados. La plantilla base incluye CSRF para solicitudes HTMX del mismo origen. Los formularios de Mesas funcionan con POST HTML.

## Evidencia

| Comprobación | Resultado |
| --- | --- |
| `ruff check backend infra/postgres` | Pasó en la imagen de desarrollo con el directorio de scripts montado en solo lectura. |
| `python manage.py check` y `makemigrations --check --dry-run` | Sin incidencias ni migraciones pendientes de generar. |
| `python manage.py test --noinput` | **49 pruebas aprobadas** en una base de pruebas nueva. Incluyen dos conexiones simultáneas, restricciones en PostgreSQL, reversión si falla auditoría, fecha operativa al cruzar medianoche en Ciudad de México, edición desactualizada, permisos residuales del Mesero, Admin de solo lectura y CSRF. |
| `migrate --noinput` y dos ejecuciones de `sync_roles` sobre la base local existente | `audit.0001_initial` ya estaba aplicada. Se aplicó `tables.0001_initial` y se confirmaron los permisos exactos de los tres grupos. |
| `check --deploy` y `collectstatic --noinput` con configuración de producción | Persiste únicamente el aviso HSTS `security.W004` registrado en Fase 2. Se recolectaron 133 archivos en el contenedor efímero sin acceso a red y los hashes de los dos JavaScript coincidieron. |
| Edge en loopback, base desechable y tráfico externo bloqueado | El navegador cargó ambas bibliotecas locales, registró una mesa por formulario HTML y comprobó una baja mediante una sonda HTMX con CSRF heredado. La mesa desapareció de la consulta de activas. El HTML de origen sirvió las referencias locales. El navegador bloqueó tres solicitudes inyectadas por el antivirus del equipo. |
| `python manage.py test apps.tables --noinput --verbosity 0` | 9 pruebas aprobadas tras añadir las confirmaciones de edición, baja y reactivación. La prueba web comprueba los avisos tras la redirección y su ausencia en una edición desactualizada. |

El navegador se verificó en loopback con los destinos externos bloqueados. La prueba desde una estación física de la LAN y la ejecución de CI quedan pendientes. Los servicios de desarrollo quedaron activos para revisión y la base desechable del navegador se retiró al finalizar.

## Siguiente entrega

El PM aprobó que la baja de una categoría oculte sus productos conservando sus estados individuales. Al reactivarla volverán a mostrarse los productos activos y disponibles. La implementación de Menú empieza en `feat/menu-catalog` una vez integrado el primer PR a `develop`. [Plan de menú](../../plans/fase-3/feature-menu-catalogo.md).
