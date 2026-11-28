# Plan Fase 1 — Fundamentos técnicos y `apps/accounts`

## Estado actual

- **Completado y verificado:**
  - Separación de entornos (`requirements/{base,dev,prod}.txt`, `compose.yaml`, `compose.override.yaml`, `compose.prod.yaml`).
  - Configuración `config.settings.{base,development,test,production}` con `TIME_ZONE = "America/Mexico_City"` y logger `posrest.audit`.
  - Documentación de decisiones en [docs/adr/](../adr/README.md) y runbooks base en [docs/operations/](../operations/README.md).
  - Primera app funcional `backend/apps/accounts`: `User(AbstractUser)` con campo opcional `pin_hash`, restricciones `CheckConstraint` en PostgreSQL, servicios transaccionales, `sync_roles`, Django Admin restringido a `Administrador`, login/logout, gestión controlada de usuarios y 12 pruebas en PostgreSQL ([reporte de verificación](../reports/fase-1-accounts.md)).

## Pendiente para cerrar Fase 1 y preparar Fase 2

1. **Protección de ramas y CI en GitHub:** activar reglas de protección en `main` y `develop` y flujo de CI una vez autorizado por el PM.
2. **Definición con el cliente antes de Fase 2 (`mesa → orden → comanda`):**
   - Roles pendientes: `Cajero` y `Cocinero` (permisos y acceso a datos).
   - Modo de estación compartida: confirmar si se activará validación por PIN de 4–6 dígitos por acción.
   - Reglas del primer flujo: alcance de mesero por mesa/orden, edición o cancelación tras enviar comanda, bloqueo/reapertura al cerrar cuenta y dispositivo de cocina (pantalla, impresora o ambas).
3. **Siguiente paso sugerido para Codex (cuando el PM autorice):**
   - Una vez confirmadas las reglas de `mesa → orden → comanda`, crear plan `docs/plans/feature-orders-primer-flujo.md` y documentación de dominio en `docs/requirements/` antes de implementar las apps `tables`, `menu` y `orders` (incluyendo HTMX local sin CDN, `select_for_update()` e idempotencia en comandas).
