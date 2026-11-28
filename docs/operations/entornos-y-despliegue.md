# Entornos de desarrollo y producción

## Desarrollo local (Windows + PowerShell)

Docker Compose carga automáticamente `compose.yaml` y `compose.override.yaml`.

- Usa `requirements/dev.txt` y `config.settings.development`.
- Ejecuta `runserver` con recarga automática al editar archivos en `backend/`.
- Monta `./backend` con permisos de lectura y escritura para poder crear y aplicar migraciones durante el desarrollo.

Comandos habituales:

```powershell
docker compose config --quiet
docker compose up --build --wait
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations
docker compose exec web python manage.py migrate
```

## Producción (validación y arranque)

Producción utiliza explícitamente `compose.yaml` + `compose.prod.yaml` (omitiendo `compose.override.yaml`).

- Usa `requirements/prod.txt` (`gunicorn`) y `config.settings.production`.
- Configura `restart: unless-stopped` en `db` y `web` para recuperación tras fallos o reinicios del motor de contenedores.
- Requiere definir `DJANGO_ALLOWED_HOSTS` y credenciales de producción independientes en `.env`.

Validación de configuración:

```powershell
docker compose -f compose.yaml -f compose.prod.yaml config --quiet
```

## Migraciones seguras

- **Desarrollo:** permitidas con `docker compose exec web python manage.py makemigrations` y `migrate` tras revisar el impacto de cada migración.
- **Producción:** nunca aplicar migraciones destructivas sin respaldo verificado previo ni aprobación del PM. Antes de liberar, validar con `python manage.py migrate --check` y utilizar una credencial dedicada con privilegios DDL separada del usuario de ejecución cotidiana.

## Pendiente para servidor físico Windows

Antes de liberar en el restaurante se debe documentar y probar en el hardware real:
- Estrategia de arranque desatendido tras reinicio eléctrico en la edición exacta de Windows (o evaluación de servidor/VM Linux).
- Proxy inverso con HTTPS en LAN y separación de red operativa e invitados.
