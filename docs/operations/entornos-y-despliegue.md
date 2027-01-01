# Entornos de desarrollo y producción

Desarrollo y producción comparten la base [compose.yaml](../../compose.yaml), pero operan completamente **aislados** en proyecto Compose, volumen de PostgreSQL, puerto, archivo de entorno y credenciales de base de datos.

| Aspecto | Desarrollo (`posrest-dev`) | Producción (`posrest-prod`) |
| --- | --- | --- |
| Archivos Compose | `compose.yaml` + `compose.override.yaml` (automático) | `compose.yaml` + `compose.prod.yaml` (explícito) |
| Archivo de entorno | `.env` (plantilla [.env.example](../../.env.example)) | `.env.prod` (plantilla [.env.prod.example](../../.env.prod.example)) |
| Base de datos | `posrest` por defecto | `POSTGRES_DB` obligatorio, `posrest_prod` en la plantilla |
| Volumen PostgreSQL | `posrest-dev_postgres_data_dev` | `posrest-prod_postgres_data_prod` |
| Puerto local por defecto | `127.0.0.1:8000` (`POSREST_PORT`) | `127.0.0.1:8001` (`POSREST_PROD_PORT`) |
| Imagen / WSGI | `posrest-web:dev` (`runserver`) | `posrest-web:prod` (`gunicorn`) |
| Roles PostgreSQL | `POSTGRES_USER` (desarrollo) | Separados: `bootstrap`, `migrator` (DDL) y `app` (sin DDL) |

> Si necesitas conservar los datos de `posrest-app_postgres_data`, respalda primero el [proyecto anterior](respaldos-y-restauracion.md#respaldo-del-proyecto-anterior-posrest-app) mientras su base esté activa. Antes de levantar `posrest-dev` en el puerto `8000`, detén el proyecto anterior con `docker compose -p posrest-app stop`. El volumen anterior conserva su nombre y sus datos.

## 1. Desarrollo (`posrest-dev`)

```powershell
docker compose config --quiet
docker compose up --build --wait
docker compose exec web python manage.py migrate
docker compose exec web python manage.py sync_roles
docker compose exec web python manage.py check
```

Al actualizar una instalación existente, ejecutar `python manage.py sync_roles` en desarrollo y producción después de migrar. Este paso retira `recipes.view_recipe` del grupo Mesero y conserva los permisos de Administrador y Gerente.

## 2. Producción (`posrest-prod`) con separación de credenciales PostgreSQL

1. Crea `.env.prod` a partir de [.env.prod.example](../../.env.prod.example). Define `POSTGRES_DB` una vez para `db`, `web` y `migrate`. Compose rechaza un valor vacío o ausente. Usa contraseñas únicas y distintas para:
   - `POSTGRES_USER` / `POSTGRES_PASSWORD`: inicialización de PostgreSQL y respaldos.
   - `POSTGRES_MIGRATOR_USER` / `POSTGRES_MIGRATOR_PASSWORD`: migraciones DDL (`migrate`).
   - `POSTGRES_APP_USER` / `POSTGRES_APP_PASSWORD`: ejecución cotidiana de Django (`web`), **sin permisos DDL** (`CREATE`/`ALTER`/`DROP` rechazados).
2. Compose monta [infra/postgres/init-roles.sh](../../infra/postgres/init-roles.sh) solo en producción. Al inicializar un volumen nuevo, el script crea y sincroniza automáticamente ambos roles con `ALTER DEFAULT PRIVILEGES` para que cada tabla creada por `migrator` otorgue `SELECT, INSERT, UPDATE, DELETE` a `app`.
3. Comandos explícitos de producción:

```powershell
# Validar configuración
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod config --quiet

# Levantar base de datos (y aprovisionar roles en primer arranque)
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod up -d db --wait

# Al incorporar Inventario a un volumen existente, preparar su rol interno antes de la migración aprobada
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod exec -T db sh /docker-entrypoint-initdb.d/01-init-roles.sh

# Aplicar migraciones con la credencial dedicada (migrator)
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod --profile ops run --rm --build migrate

# Levantar la aplicación y sincronizar permisos creados por migrate
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod up -d --build --wait web
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod exec web python manage.py sync_roles
```

### Validación de permisos mínimos en PostgreSQL

- Con `POSTGRES_APP_USER` (`web`): `manage.py check`, `/health/` y lecturas/escrituras DML funcionan normalmente, mientras que un intento de `CREATE TABLE` es rechazado por PostgreSQL (`permission denied for schema public`).
- Con `POSTGRES_MIGRATOR_USER` (`--profile ops run --rm migrate`), la credencial dedicada aplica las migraciones. Compose pasa a `migrate` el nombre del rol cotidiano como `POSTGRES_AUDIT_RUNTIME_ROLE` para restringir la tabla de auditoría a consultas e inserciones.
- En la bitácora, el rol cotidiano carece de `UPDATE`, `DELETE` y `TRUNCATE`. Una reejecución autorizada de `init-roles.sh` conserva esa excepción. Ver [reporte de Fase 2](../reports/fase-2/README.md).
- El rol interno `posrest_inventory_writer` es `NOLOGIN` y posee las rutinas de saldo, kardex y revisión de mermas. El rol cotidiano consulta las tres tablas y ejecuta las operaciones autorizadas. `init-roles.sh` restaura estas excepciones al reaplicar los permisos generales. En desarrollo, una sola credencial ejecuta la aplicación y las migraciones. La separación efectiva se verifica en un entorno de prueba con configuración de producción.

## 3. Pendiente para servidor físico Windows (fase de despliegue)

- Proxy inverso con HTTPS en LAN, validación de `X-Forwarded-Proto`, publicación de estáticos (`collectstatic`) y `SECURE_HSTS_SECONDS` una vez verificado el certificado interno.
- Arranque desatendido tras reinicio eléctrico en la edición exacta de Windows del establecimiento (o evaluación de servidor/VM Linux).
