# Respaldos y restauración de PostgreSQL

> **Importante en Windows PowerShell:** nunca redirijas `pg_dump -Fc` con `>` ni uses `Get-Content | docker compose exec` en PowerShell 5.1, porque la canalización de texto recodifica el flujo y **corrompe archivos binarios**. Usa siempre los scripts en `infra/scripts/`, que escriben dentro del contenedor y transfieren el archivo binario mediante `docker compose cp`.

## 1. Generar un respaldo binario válido

Los respaldos se guardan fuera del volumen de PostgreSQL (por defecto en `.\backups\`, excluido de Git y Docker; en producción deben copiarse cifrados a un medio externo distinto del disco principal).

### Desarrollo (`posrest-dev`)
```powershell
.\infra\scripts\backup-db.ps1 -Env dev
```

### Producción (`posrest-prod`)
```powershell
.\infra\scripts\backup-db.ps1 -Env prod -EnvFile .env.prod -OutputDir D:\posrest-backups
```

El script verifica que `pg_dump` termine con código `0`, que `docker compose cp` complete la copia binaria y que el archivo resultante exista y tenga tamaño mayor a cero antes de reportar éxito, limpiando siempre el archivo temporal dentro del contenedor.

### Respaldo del proyecto anterior `posrest-app`

Con el contenedor original de PostgreSQL en ejecución y su archivo `.env` local disponible:

```powershell
docker compose -p posrest-app --env-file .env ps db
.\infra\scripts\backup-db.ps1 -Env dev -EnvFile .env -ProjectName posrest-app
```

Comprueba que la primera orden muestre el contenedor original. El respaldo usa el usuario y el nombre de base del contenedor seleccionado. El archivo se identifica como `posrest-app-<fecha>.dump`. Si la base original está detenida, usa la configuración con la que se creó para volver a ponerla en marcha antes de ejecutar el respaldo.

Verifica el archivo en una base de prueba compatible con el esquema de origen. Si el volumen viene de `main` y contiene usuarios de `auth_user`, revisa la transferencia a `accounts.User` antes de importar datos al entorno nuevo.

## 2. Prueba de restauración (obligatoria)

Un respaldo no se considera válido hasta probar su restauración en una base de datos temporal explícita (`posrest_restore_test_<timestamp>`):

### Desarrollo (`posrest-dev`)
```powershell
.\infra\scripts\restore-db-test.ps1 -Env dev -DumpPath .\backups\posrest-dev-ARCHIVO.dump
```

### Producción (`posrest-prod`)
```powershell
.\infra\scripts\restore-db-test.ps1 -Env prod -EnvFile .env.prod -DumpPath D:\posrest-backups\posrest-prod-ARCHIVO.dump
```

El script:
1. Copia el respaldo en modo binario al contenedor (`docker compose cp`).
2. Crea una base temporal explícita (`createdb`).
3. Ejecuta `pg_restore --no-owner --exit-on-error` (falla con código distinto de cero ante archivos corruptos o inválidos).
4. Verifica tablas y conteo de usuarios restaurados.
5. Elimina siempre la base temporal y el archivo temporal en el bloque `finally`.

### Ensayo de recuperación con roles separados

Para validar un respaldo que contiene Inventario, confirma que el clúster de prueba tiene los roles globales de origen y `posrest_inventory_writer`. Los respaldos de una base no incluyen esos roles. Crea una base desechable vacía, conéctate como rol de inicialización y ejecuta `pg_restore --exit-on-error` conservando propietarios y ACL. Aplica `init-roles.sh` **después** de restaurar. Si se aplica antes, los privilegios por defecto del rol de inicialización pueden conceder escritura al crear las tablas durante `pg_restore`. Completa la sincronización y valida los permisos antes de habilitar conexiones de la aplicación.

Comprueba que `inventory_post_movement`, `inventory_post_sale`, `inventory_open_waste_review` e `inventory_resolve_waste_review` pertenecen al rol interno, y que la cuenta cotidiana conserva lectura y ejecución con el DML directo revocado para saldo, kardex y revisiones. Verifica los triggers del kardex y los triggers diferidos que vinculan un reingreso con su revisión. Contrasta el saldo y su revisión con los movimientos, confirma que se conserva el contador de PIN y aplica una migración de prueba como migrador en la misma copia aislada.

## 3. Pendientes por confirmar con el cliente

- Frecuencia de respaldo (RPO) y tiempo máximo de recuperación (RTO).
- Destino externo físico para copias cifradas (disco externo, NAS u otro equipo en LAN).
- Calendario de simulacros periódicos de restauración.
