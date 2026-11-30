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

## 3. Pendientes por confirmar con el cliente

- Frecuencia de respaldo (RPO) y tiempo máximo de recuperación (RTO).
- Destino externo físico para copias cifradas (disco externo, NAS u otro equipo en LAN).
- Calendario de simulacros periódicos de restauración.
