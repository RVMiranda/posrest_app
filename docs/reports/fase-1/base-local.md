# Verificación de la base local

Comprobaciones del 27 de noviembre de 2026 en la carpeta de desarrollo de Windows.

| Comprobación | Resultado |
| --- | --- |
| `git status --short --branch` y `git remote -v` | Rama local `main` sin commits. `origin` apunta al repositorio indicado por el PM. |
| `docker compose config --quiet` | Configuración válida. Django se publica en `127.0.0.1:8000` y PostgreSQL queda en una red interna sin puerto publicado. |
| `docker compose up --build --wait` | Imagen de Django construida y ambos servicios en estado saludable. |
| `docker compose exec -T web python manage.py check` | Cero incidencias. |
| `GET /health/` | Respuesta con `status: ok`. Django ejecutó una consulta en PostgreSQL. |
| Interrupción y recuperación de PostgreSQL | `/health/` devolvió HTTP 503 al detener `db` y HTTP 200 al iniciarlo de nuevo. Ambos servicios quedaron en estado saludable. |

Se generaron credenciales locales de desarrollo en `.env`, excluido de Git. La elección del modelo de usuario precede a las primeras migraciones. Las pruebas de permisos y concurrencia del flujo de negocio se ejecutarán cuando exista el flujo implementado.
