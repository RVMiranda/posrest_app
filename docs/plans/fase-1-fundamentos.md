# Plan Fase 1 — Fundamentos técnicos y `apps/accounts`

## Estado actual

- **Completado y verificado:**
  - Configuraciones diferenciadas por entorno (`requirements/{base,dev,prod}.txt`, `compose.yaml`, `compose.override.yaml`, `compose.prod.yaml`). El aislamiento de volúmenes y credenciales queda en el plan de corrección.
  - Configuración `config.settings.{base,development,test,production}` con `TIME_ZONE = "America/Mexico_City"` y logger `posrest.audit`.
  - Documentación de decisiones en [docs/adr/](../adr/README.md) y runbooks base en [docs/operations/](../operations/README.md).
  - Primera app funcional `backend/apps/accounts`: `User(AbstractUser)` con campo opcional `pin_hash`, restricciones `CheckConstraint` en PostgreSQL, servicios transaccionales, `sync_roles`, Django Admin restringido a `Administrador`, login/logout, gestión controlada de usuarios y 12 pruebas en PostgreSQL ([reporte de verificación](../reports/fase-1-accounts.md)).

## Pendiente para cerrar Fase 1 y preparar Fase 2

1. Ejecutar y verificar el [plan de corrección de Fase 1](fix-fase-1-fundamentos.md).
2. Activar protección de `main` y `develop` y CI en GitHub una vez autorizado por el PM.
3. **Definiciones con el cliente para Fase 2 (`mesa → orden → comanda`):**
   - Confirmar el rol `Cocinero`, sus permisos y acceso a datos.
   - Modo de estación compartida: confirmar si se activará validación por PIN por acción y acordar su longitud.
   - Reglas del primer flujo: alcance de mesero por mesa/orden, edición o cancelación tras enviar comanda, bloqueo/reapertura al cerrar cuenta y dispositivo de cocina (pantalla, impresora o ambas).
   - El mesero puede cobrar cuentas abiertas. El alcance actual prescinde de un rol específico de caja. Queda por acordar qué cuentas puede cobrar y cómo cambia su estado. Ver [roles e integridad](../requirements/roles-e-integridad.md).
4. **Siguiente paso sugerido para Codex (cuando el PM autorice):**
   - Una vez confirmadas las reglas de `mesa → orden → comanda`, crear plan `docs/plans/feature-orders-primer-flujo.md` y documentación de dominio en `docs/requirements/` antes de implementar las apps `tables`, `menu` y `orders` (incluyendo HTMX local sin CDN, `select_for_update()` e idempotencia en comandas).
