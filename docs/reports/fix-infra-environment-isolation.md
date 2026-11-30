# Verificación — Aislamiento de entornos, roles de PostgreSQL y respaldos binarios

Comprobaciones ejecutadas el 28 de noviembre de 2026 en Windows (PowerShell `5.1.26100.9818`) sobre `fix/infra-environment-isolation` conforme a [fix-fase-1-fundamentos.md](../plans/fix-fase-1-fundamentos.md).

## Inventario de volumen previo

- Volumen existente identificado antes de cambiar nombres: `posrest-app_postgres_data` (conservado intacto; no se eliminó).
- Nuevo volumen de desarrollo aislado: `posrest-dev_postgres_data_dev`.
- Nuevo volumen de producción aislado: `posrest-prod_postgres_data_prod`.

## Cambios aplicados

- **Aislamiento de Compose y entorno:** [compose.yaml](../../compose.yaml), [compose.override.yaml](../../compose.override.yaml) (`name: posrest-dev`, `postgres_data_dev`, puerto `8000`), [compose.prod.yaml](../../compose.prod.yaml) (`name: posrest-prod`, `postgres_data_prod`, puerto `8001`, servicio `migrate` bajo `profiles: [ops]`), [.env.example](../../.env.example), [.env.prod.example](../../.env.prod.example) y [.gitignore](../../.gitignore).
- **Separación de credenciales PostgreSQL:** [infra/postgres/init-roles.sh](../../infra/postgres/init-roles.sh) (crea `migrator` con privilegios DDL + `ALTER DEFAULT PRIVILEGES` y `app` solo DML sin `CREATE` en `public`), [base.py](../../backend/config/settings/base.py) y [production.py](../../backend/config/settings/production.py) (exige `POSTGRES_APP_USER` y `POSTGRES_APP_PASSWORD` explícitos).
- **Respaldo y restauración binaria en PowerShell:** [infra/scripts/backup-db.ps1](../../infra/scripts/backup-db.ps1) y [infra/scripts/restore-db-test.ps1](../../infra/scripts/restore-db-test.ps1) (usan archivo temporal dentro del contenedor + `docker compose cp` binario, evitando corrupción por redirección de texto en PowerShell 5.1).
- **Runbooks actualizados:** [entornos-y-despliegue.md](../operations/entornos-y-despliegue.md) y [respaldos-y-restauracion.md](../operations/respaldos-y-restauracion.md).

## Evidencia verificada

| Prueba | Resultado |
| --- | --- |
| `docker compose config` (dev) vs. `compose.prod.yaml` | Proyectos y volúmenes separados: `posrest-dev` (`postgres_data_dev`, `:8000`) y `posrest-prod` (`postgres_data_prod`, `:8001`). |
| Arranque simultáneo y datos distinguibles | `posrest-dev` y `posrest-prod` operativos al mismo tiempo (`DEV_USERS: ['dev_probe_user']`, `PROD_USERS: ['prod_probe_user']`, `/health/` HTTP `200` en `:8000` y `:8001`). Detener `posrest-prod` dejó `posrest-dev` sano (`ok`). |
| Separación de roles PostgreSQL en `posrest-prod` | `--profile ops run --rm migrate` aplicó las 19 migraciones con `posrest_migrator`. `web` conectó como `posrest_app` (`SELECT current_user` → `posrest_app`), ejecutó DML normalmente y su intento de `CREATE TABLE ddl_forbidden_test (id int)` fue rechazado por PostgreSQL (`permission denied for schema public`). |
| Respaldo binario (`backup-db.ps1 -Env dev`) | Archivo `.dump` válido de `30921 bytes` en `0.47s` (PowerShell `5.1.26100.9818`). |
| Restauración en base temporal (`restore-db-test.ps1 -Env dev`) | Restauración verificada en `posrest_restore_test_20261128203107` (`tablas_public|usuarios=10|0`, `1.06s`), base temporal eliminada en `finally`. |
| Prueba negativa con archivo inválido | `pg_restore` falló con código `1` (`input file does not appear to be a valid archive`) y el script propagó el error sin anunciar éxito. |
| Regresión (`ruff check .` + `manage.py test apps.accounts`) | `All checks passed!`; **12/12 pruebas aprobadas** en PostgreSQL (`0.460s`). |

## Alineación de zona horaria (Django y PostgreSQL)

- Se eliminó la opción redundante `"options": "-c timezone=America/Mexico_City"` en `backend/config/settings/base.py` (que era sobrescrita por Django) y se configuró directamente `"TIME_ZONE": TIME_ZONE` (`America/Mexico_City`) en `DATABASES["default"]`, manteniendo `USE_TZ = True` y `TZ`/`PGTZ` en `America/Mexico_City` ([ADR-0003](../adr/0003-despliegue-windows-y-entornos.md)).
- **Verificación en vivo (30 de noviembre de 2026):** `DJANGO_TZ: America/Mexico_City`, `DB_TZ: America/Mexico_City`, `PG_SESSION_TZ: America/Mexico_City`, `SELECT now()` devolvió `2026-11-30T14:43:18.487697-06:00`, medianoche local `2026-11-28T23:30:00-06:00` (`OP_DATE: 2026-11-28`), `manage.py check` 0 incidencias, `manage.py test apps.accounts` 12/12 aprobadas (`1.003s`), `check --deploy` 0 errores (solo aviso esperado `security.W004` por HSTS) y `ruff check .` `All checks passed!`.

## Correcciones de la revisión independiente del 30 de noviembre de 2026

| Hallazgo | Corrección y resultado |
| --- | --- |
| Arranque limpio con archivo de modo `0644` | Solo producción monta el inicializador. El subshell evita que sus opciones o terminación afecten al entrypoint. Desarrollo arrancó desde un volumen vacío. Una prueba adicional con PostgreSQL 17.12 forzó el modo `0644` en producción y confirmó el arranque definitivo y la creación de ambos roles. |
| Nombre de base de datos | `docker compose --profile ops config` resolvió el mismo `POSTGRES_DB` de prueba en `db`, `web` y `migrate`. Sin esa variable, la validación falló con el mensaje esperado. Se conservaron los nombres de proyectos, servicios y volúmenes. |
| Respaldo desde un proyecto explícito | En PowerShell 7.6.9 se probó `backup-db.ps1 -ProjectName` contra un proyecto desechable con otro proyecto en la variable de entorno. El archivo se nombró con el proyecto de origen y se restauró en una base temporal con diez tablas y una cuenta de muestra. Un archivo inválido fue rechazado. |

En la prueba integrada, ambos entornos arrancaron simultáneamente y desarrollo permaneció disponible al detener producción de prueba. La credencial de aplicación hizo DML y PostgreSQL rechazó su intento de DDL. Se comprobó la fecha operativa a ambos lados de la medianoche local. Con las correcciones de cuentas en la copia de pruebas, pasaron Ruff, `manage.py check`, `makemigrations --check --dry-run` y las 21 pruebas en PostgreSQL. Solo se eliminaron recursos temporales de la verificación. Queda pendiente la validación de HTTPS, estáticos y arranque desatendido en el servidor del cliente.
