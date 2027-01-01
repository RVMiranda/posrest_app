# Retiro de acceso de Mesero al Recetario

Implementación local en `fix/recipes-waiter-access`, basada en `develop` (`bb81fd8`). [Plan aprobado](../../plans/refinamiento-p2/fix-recipes-acceso-mesero.md).

El permiso de consulta requiere una cuenta activa de Administrador o Gerente con `recipes.view_recipe`. Las plantillas existentes consultan la misma regla. El listado mantiene la búsqueda, los filtros y la paginación por cursor firmado con alcance `all`.

## Verificación en desarrollo

Se ejecutaron los comandos de Django en contenedores de desarrollo con el código del worktree. PostgreSQL informó `server_version_num = 170012`.

| Comprobación | Resultado |
| --- | --- |
| `python manage.py sync_roles` | Tres grupos sincronizados. Una consulta posterior confirmó cero permisos de Recetario en Mesero y los permisos `view_recipe` y `manage_recipes` en Administrador y Gerente. |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | 157 pruebas aprobadas en 32,898 s. |
| `python manage.py check` | Sin incidencias. |
| `python manage.py makemigrations --check --dry-run` | Sin cambios de modelo. |
| `ruff check --no-cache backend infra/postgres` y `git diff --check` | Ambas comprobaciones pasaron. |
| `python manage.py check --deploy --settings=config.settings.production` | Ejecutado con configuración de producción en un contenedor de verificación. Único aviso: `security.W004` por HSTS pendiente. |

La prueba de revocación conserva la misma sesión de Mesero antes y después de sincronizar el grupo y mantiene permisos directos residuales. Comprueba las seis rutas, incluido el POST de cambio de estado con CSRF válido, y la denegación en los selectores de listado y detalle y en el servicio de alta. Las pruebas de los roles autorizados cubren fichas internas y vinculadas, búsqueda, cursor, edición, cambio de estado e impresión.

## Comprobación en Edge

Playwright abrió Edge 159.0.4402.78 en modo headless con una sesión independiente por rol. Se usó un servidor en loopback con una base PostgreSQL temporal y dos fichas de prueba. El contexto del navegador bloqueó solicitudes de las páginas fuera del origen local y deshabilitó los service workers.

| Rol | Anchos comprobados | Navegación y acceso directo |
| --- | --- | --- |
| Mesero | 1440, 1280 y 390 px | La raíz redirigió a Servicio. El enlace estuvo ausente y `/recipes/` devolvió 403. |
| Administrador y Gerente | 1440, 1280 y 390 px por rol | Enlace presente en la raíz y en Servicio. El listado devolvió 200 y ambos roles abrieron una ficha y su vista imprimible. |

El servidor temporal finalizó y eliminó su base de pruebas. La sincronización de grupos se aplicó en desarrollo. El [procedimiento de despliegue](../../operations/entornos-y-despliegue.md) incluye su ejecución obligatoria al actualizar cada instalación.
