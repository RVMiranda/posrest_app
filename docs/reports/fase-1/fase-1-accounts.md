# Verificación Fase 1 — App `apps/accounts` y entornos dev/prod

Comprobaciones ejecutadas el 27 de noviembre de 2026 en Windows con Docker Compose y PostgreSQL 17.

## Alcance implementado

- Entornos separados manteniendo base común: `requirements/{base,dev,prod}.txt`, `compose.yaml`, `compose.override.yaml` (`posrest-web:dev`) y `compose.prod.yaml` (`posrest-web:prod`).
- Zona horaria operativa configurada en `America/Mexico_City` (`USE_TZ = True`) y logging estructurado con logger `posrest.audit`.
- App `backend/apps/accounts` con modelo personalizado `User(AbstractUser)`, roles (`admin`, `manager`, `waiter`), campo opcional `pin_hash` (4–6 dígitos numéricos con hash), restricciones `CheckConstraint` en PostgreSQL, servicios transaccionales (`services.py`), comando idempotente `sync_roles`, panel de Django Admin restringido exclusivamente a `Administrador`, vistas/plantillas locales (sin CDN) y 12 pruebas automatizadas.

## Impacto de migraciones

- `apps/accounts/migrations/0001_initial.py`: crea la tabla personalizada de `User` (`AUTH_USER_MODEL = "accounts.User"`) con dos restricciones `CheckConstraint`:
  - `accounts_user_valid_role`: restringe `role` a los valores válidos.
  - `accounts_user_only_admin_can_be_staff`: impide a nivel de PostgreSQL que un usuario no administrador tenga `is_staff=True` o `is_superuser=True`.
- Se aplicaron las migraciones base de Django (`contenttypes`, `auth`, `accounts`, `admin`, `sessions`) sin incidencias.

## Comandos y resultados verificados

| Comprobación | Resultado |
| --- | --- |
| `docker compose exec -T web python manage.py makemigrations accounts` | Generó `apps/accounts/migrations/0001_initial.py`. |
| `docker compose exec -T web python manage.py migrate` | Todas las migraciones aplicadas (`OK`). |
| `docker compose exec -T web python manage.py sync_roles` | `Grupos de roles sincronizados: Administrador, Gerente, Mesero`. |
| `docker compose exec -T web python manage.py check` | `System check identified no issues (0 silenced).` |
| `docker compose exec -T -e DJANGO_SETTINGS_MODULE=config.settings.test web python manage.py test apps.accounts --verbosity=2` | **12/12 pruebas aprobadas** en PostgreSQL (`0.470s`), incluyendo `CheckConstraint`, validación/hash de PIN, bloqueo de escalamiento de privilegios, restricción de `/admin/` y emisión de logs en `posrest.audit` con hora `America/Mexico_City`. |
| `docker compose exec -T -e DJANGO_SETTINGS_MODULE=config.settings.production -e DJANGO_ALLOWED_HOSTS=posrest.local web python manage.py check --deploy` | 0 errores; 1 aviso esperado (`security.W004` HSTS, pendiente hasta instalar certificado HTTPS en LAN). |
| `docker compose exec -T web ruff check .` | Validado sobre imagen dev `posrest-web:dev`. |
| `GET /health/` | HTTP `200 {"status": "ok"}`, `Cache-Control: no-store`. |

## Limitaciones conocidas

- El flujo operativo de PIN en estaciones compartidas solo tiene preparado el campo y validación en el modelo; su interfaz y reglas dependen de confirmación del cliente.
- Nota posterior a la verificación, 28 de noviembre de 2026. El cliente confirmó que el mesero puede cobrar una cuenta abierta. El alcance actual prescinde de un rol específico de caja. El rol de cocinero sigue pendiente. La decisión de negocio se mantiene en [roles e integridad](../../requirements/roles-e-integridad.md).
