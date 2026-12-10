# Plan Fase 1 — Fundamentos técnicos y `apps/accounts`

## Estado actual

- **Completado y verificado:**
  - Configuraciones diferenciadas por entorno (`requirements/{base,dev,prod}.txt`, `compose.yaml`, `compose.override.yaml`, `compose.prod.yaml`), con aislamiento de volúmenes y credenciales.
  - Configuración `config.settings.{base,development,test,production}` con `TIME_ZONE = "America/Mexico_City"` y logger `posrest.audit`.
  - Documentación de decisiones en [docs/adr/](../adr/README.md) y runbooks base en [docs/operations/](../operations/README.md).
  - Primera app funcional `backend/apps/accounts`: `User(AbstractUser)` con campo opcional `pin_hash`, restricciones `CheckConstraint` en PostgreSQL, servicios transaccionales, `sync_roles`, Django Admin restringido a `Administrador`, login/logout, gestión controlada de usuarios y pruebas en PostgreSQL ([reportes de Fase 1](../reports/fase-1/README.md)).

## Pendiente para cerrar Fase 1 y continuar con Fases 2–4

1. Las correcciones de cuentas e infraestructura se integraron en `develop`. El [plan de corrección](fase-1/fix-fase-1-fundamentos.md) conserva los criterios de prueba y las verificaciones pendientes en el servidor del cliente.
2. Las ramas `main` y `develop` tienen protección y la CI pasó sobre `develop`. La exigencia de chequeos en la regla de ramas y el restablecimiento de la aprobación humana se gestionan con el PM.
3. Siguiente fase en orden de dependencias: [Fase 2 — Auditoría (`apps/audit`)](fase-2-auditoria.md), seguida de [Fase 3 — Catálogos (`apps/tables`, `apps/menu`)](fase-3-catalogos.md) y [Fase 4 — Órdenes, comandas y cobros (`apps/orders`)](fase-4-ordenes-y-cobros.md). Ver [requisitos del flujo](../requirements/ordenes-y-comandas.md).
