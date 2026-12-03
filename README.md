# POSRest

Sistema de gestión para un restaurante. Base de desarrollo y producción con Django 5.2 LTS, PostgreSQL 17 y Docker Compose (zona horaria `America/Mexico_City`).

## Arranque local en Windows (desarrollo)

Con Docker Compose y el motor de contenedores Linux activos, ejecuta desde la raíz en PowerShell. El siguiente bloque crea `.env` con credenciales aleatorias de desarrollo si todavía no existe.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    $djangoSecret = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $postgresPassword = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    @(
        "DJANGO_SECRET_KEY=$djangoSecret"
        "POSTGRES_PASSWORD=$postgresPassword"
    ) | Set-Content -LiteralPath .env -Encoding ascii
}

docker compose config --quiet
docker compose up --build --wait
docker compose exec web python manage.py migrate
docker compose exec web python manage.py sync_roles
docker compose exec web python manage.py check
Invoke-RestMethod http://127.0.0.1:8000/health/
```

Para crear el primer administrador en desarrollo (no existen usuarios predeterminados por seguridad; ver [guía completa](docs/operations/usuarios-y-primer-administrador.md)):

```powershell
docker compose exec web python manage.py createsuperuser
```

`docker compose` carga automáticamente `compose.yaml` + `compose.override.yaml` (imagen `posrest-web:dev` con `requirements/dev.txt`, recarga automática con `runserver` y montaje con escritura en `backend/` para permitir `makemigrations`).

`/health/` devuelve `ok` cuando Django puede consultar PostgreSQL. Si cambias `POSREST_PORT` en `.env`, usa ese puerto. `docker compose stop` detiene el entorno conservando el volumen.

Para validar la configuración de producción (`compose.prod.yaml` con imagen `posrest-web:prod`, `requirements/prod.txt` y Gunicorn), consulta [Entornos de desarrollo y producción](docs/operations/entornos-y-despliegue.md).

## Documentación

- [Contexto del proyecto](docs/context/proyecto.md)
- [Arquitectura](docs/architecture/diseno.md)
- [Decisiones arquitectónicas (ADR)](docs/adr/README.md)
- [Roles e integridad](docs/requirements/roles-e-integridad.md)
- [Reglas de desarrollo](docs/rules/desarrollo.md)
- [Reglas de Git y GitHub](docs/rules/git-y-github.md)
- [Procedimientos operativos (Runbooks)](docs/operations/README.md)
- [Plan Fase 1 — Fundamentos](docs/plans/fase-1-fundamentos.md) (detalle en `docs/plans/fase-1/`)
- [Plan Fase 2 — Auditoría](docs/plans/fase-2-auditoria.md) (detalle en `docs/plans/fase-2/`)
- [Plan Fase 3 — Catálogos](docs/plans/fase-3-catalogos.md) (detalle en `docs/plans/fase-3/`)
- [Plan Fase 4 — Órdenes y cobros](docs/plans/fase-4-ordenes-y-cobros.md) (detalle en `docs/plans/fase-4/`)
- [Reportes de verificación por fase](docs/reports/README.md)
