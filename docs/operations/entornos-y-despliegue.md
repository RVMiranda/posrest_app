# Entornos de desarrollo y producción

Desarrollo y producción comparten la base [compose.yaml](../../compose.yaml), pero operan completamente **aislados** en proyecto Compose, volumen de PostgreSQL, puerto, archivo de entorno y credenciales de base de datos.

| Aspecto | Desarrollo (`posrest-dev`) | Producción (`posrest-prod`) |
| --- | --- | --- |
| Archivos Compose | `compose.yaml` + `compose.override.yaml` (automático) | `compose.yaml` + `compose.prod.yaml` (explícito) |
| Archivo de entorno | `.env` (plantilla [.env.example](../../.env.example)) | `.env.prod` (plantilla [.env.prod.example](../../.env.prod.example)) |
| Volumen PostgreSQL | `posrest-dev_postgres_data_dev` | `posrest-prod_postgres_data_prod` |
| Puerto local por defecto | `127.0.0.1:8000` (`POSREST_PORT`) | `127.0.0.1:8001` (`POSREST_PROD_PORT`) |
| Imagen / WSGI | `posrest-web:dev` (`runserver`) | `posrest-web:prod` (`gunicorn`) |
| Roles PostgreSQL | `POSTGRES_USER` (desarrollo) | Separados: `bootstrap`, `migrator` (DDL) y `app` (sin DDL) |

> **Nota sobre volumen heredado:** si el equipo ya tenía un entorno previo bajo el proyecto `posrest-app` (`posrest-app_postgres_data`), ese volumen no se elimina automáticamente. Detén el proyecto anterior (`docker compose -p posrest-app stop`) antes de levantar `posrest-dev` en el puerto `8000`, o respalda sus datos con [respaldos-y-restauracion.md](respaldos-y-restauracion.md) si deseas migrarlos.

## 1. Desarrollo (`posrest-dev`)

```powershell
docker compose config --quiet
docker compose up --build --wait
docker compose exec web python manage.py migrate
docker compose exec web python manage.py sync_roles
docker compose exec web python manage.py check
```

## 2. Producción (`posrest-prod`) con separación de credenciales PostgreSQL

1. Crea `.env.prod` a partir de [.env.prod.example](../../.env.prod.example) con contraseñas únicas y distintas para:
   - `POSTGRES_USER` / `POSTGRES_PASSWORD`: inicialización de PostgreSQL y respaldos.
   - `POSTGRES_MIGRATOR_USER` / `POSTGRES_MIGRATOR_PASSWORD`: migraciones DDL (`migrate`).
   - `POSTGRES_APP_USER` / `POSTGRES_APP_PASSWORD`: ejecución cotidiana de Django (`web`), **sin permisos DDL** (`CREATE`/`ALTER`/`DROP` rechazados).
2. Al inicializar un volumen nuevo, [infra/postgres/init-roles.sh](../../infra/postgres/init-roles.sh) crea y sincroniza automáticamente ambos roles con `ALTER DEFAULT PRIVILEGES` para que cada tabla creada por `migrator` otorgue `SELECT, INSERT, UPDATE, DELETE` a `app`.
3. Comandos explícitos de producción:

```powershell
# Validar configuración
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod config --quiet

# Levantar base de datos (y aprovisionar roles en primer arranque)
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod up -d db --wait

# Aplicar migraciones con la credencial dedicada (migrator)
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod --profile ops run --rm migrate

# Levantar aplicación web con la credencial cotidiana (app, sin DDL)
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod up -d --build --wait web
```

### Validación de permisos mínimos en PostgreSQL

- Con `POSTGRES_APP_USER` (`web`): `manage.py check`, `/health/` y lecturas/escrituras DML funcionan normalmente, mientras que un intento de `CREATE TABLE` es rechazado por PostgreSQL (`permission denied for schema public`).
- Con `POSTGRES_MIGRATOR_USER` (`--profile ops run --rm migrate`): las migraciones se aplican normalmente.

## 3. Pendiente para servidor físico Windows (fase de despliegue)

- Proxy inverso con HTTPS en LAN, validación de `X-Forwarded-Proto`, publicación de estáticos (`collectstatic`) y `SECURE_HSTS_SECONDS` una vez verificado el certificado interno.
- Arranque desatendido tras reinicio eléctrico en la edición exacta de Windows del establecimiento (o evaluación de servidor/VM Linux).
