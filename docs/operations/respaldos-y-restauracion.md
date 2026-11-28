# Respaldos y restauración de PostgreSQL

> Procedimiento base pendiente de completar con el RPO/RTO acordados con el cliente y el destino físico externo cifrado.

## Respaldo lógico manual (formato custom)

Ejecutar desde la raíz del proyecto (guardando el archivo fuera del repositorio y nunca bajo control de versiones):

```powershell
$fecha = Get-Date -Format "yyyyMMdd-HHmmss"
New-Item -ItemType Directory -Force -Path .\backups | Out-Null
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > ".\backups\posrest-$fecha.dump"
```

*(La carpeta `/backups/` está excluida en `.gitignore` y `.dockerignore`. En producción, las copias deben cifrarse y copiarse fuera del disco/volumen principal).*

## Prueba de restauración (obligatoria)

Un respaldo no se considera válido hasta probar su restauración en una base limpia o temporal:

```powershell
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" posrest_restore_test'
Get-Content -Raw -Encoding Byte ".\backups\posrest-ARCHIVO.dump" | docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d posrest_restore_test --no-owner --exit-on-error'
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" posrest_restore_test'
```

## Pendientes por confirmar con el cliente

- Frecuencia de respaldo (RPO) y tiempo máximo de recuperación (RTO).
- Destino externo para copias cifradas (disco externo, NAS u otro equipo en LAN).
- Calendario de simulacros periódicos de restauración.
