## Descripción

<!-- Explica brevemente qué funcionalidad, mejora o corrección introduce este PR. -->

## Tipo de cambio

- [ ] Nueva funcionalidad (`feat`)
- [ ] Corrección de error (`fix`)
- [ ] Documentación (`docs`)
- [ ] Refactorización / mantenimiento (`refactor` / `chore`)
- [ ] Pruebas (`test`)

## Impacto en base de datos y migraciones

- [ ] No incluye migraciones
- [ ] Incluye migraciones (detallar impacto y compatibilidad abajo):
  -

## Verificación realizada

- [ ] `docker compose exec -T web python manage.py check`
- [ ] `docker compose exec -T -e DJANGO_SETTINGS_MODULE=config.settings.test web python manage.py test`
- [ ] `docker compose exec -T web ruff check .`
- [ ] `docker compose exec -T web python manage.py makemigrations --check --dry-run`

## Revisión de seguridad e integridad

- [ ] Permisos validados en servidor (sin depender solo del frontend)
- [ ] Sin secretos, contraseñas, tokens ni datos personales en el diff
- [ ] Operaciones críticas protegidas contra duplicados o condiciones de carrera (si aplica)
