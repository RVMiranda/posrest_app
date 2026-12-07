# Contexto del proyecto

PosRest administrará operaciones de un restaurante mediante un monolito modular en Python y Django 5.2 LTS, con PostgreSQL 17 y Docker Compose. Un equipo de tres desarrolladores trabaja con VS Code, Git y GitHub, con apoyo de Codex y Antigravity.

El anfitrión de producción será Windows en un equipo físico del establecimiento (dejando evaluadas VM Linux o equipo dedicado Linux como alternativas futuras). Las estaciones accederán por navegador y LAN mediante Django Templates + HTMX + Alpine.js local y polling ligero, sin depender de Internet. La zona horaria operativa es `America/Mexico_City` (`USE_TZ = True`).

El código (apps, modelos, campos) usa inglés; la interfaz y la documentación usan español. El remoto informado por el PM es [RVMiranda/posrest_app](https://github.com/RVMiranda/posrest_app).

## Estado actual (handoff)

- **Base de entornos y gobierno lista:** `requirements/{base,dev,prod}.txt`, configuraciones Compose aisladas (`posrest-dev` / `posrest-prod`), roles mínimos en PostgreSQL, respaldos binarios en PowerShell, CI en PostgreSQL, `docs/adr/` y `docs/operations/`.
- **Primera app implementada y verificada (`backend/apps/accounts`):** `AUTH_USER_MODEL = "accounts.User"`, roles iniciales (`admin`, `manager`, `waiter`), campo opcional `pin_hash` (4–6 dígitos con hash), restricciones `CheckConstraint` en PostgreSQL, Django Admin exclusivo para `Administrador`, auditoría en `posrest.audit`, migración inicial `0001_initial.py` aplicada y pruebas aprobadas en PostgreSQL ([reportes de Fase 1](../reports/fase-1/README.md)).
- **Fase 2 completada e integrada (`backend/apps/audit`, PR #5):** bitácora persistente de solo inserción (`AuditEvent`), protección en PostgreSQL por rol cotidiano + trigger `BEFORE UPDATE OR DELETE`, reloj compartido `occurred_at`, `sync_roles` por `(app_label, model, codename)`, consulta `/audit/` paginada por cursor y prueba real de roles en CI ([reporte de Fase 2](../reports/fase-2/verificacion-auditoria-persistente.md)).
- **Git:** rama `main` contiene la base del proyecto y `develop` (`5801225`) integra Fases 1 y 2 completas (PRs #1 a #5), con ramas ya integradas limpias en local y remoto. Reglas de ramas (`main`, `develop`, `feat/*`, `phase/*`, `fix/*`), commits en español y compatibilidad Windows/macOS documentadas en [git-y-github.md](../rules/git-y-github.md).
- **Siguiente objetivo (orden de menor acoplamiento a integración):**
  1. [Fase 3 — Catálogos (`apps/tables` → `apps/menu` + assets locales HTMX/Alpine)](../plans/fase-3-catalogos.md) *(planes complementados y listos para implementar secuencialmente: `feat/tables-catalog` y luego `feat/menu-catalog`)*.
  2. [Fase 4 — Órdenes, comandas, excepciones y cobros (`apps/orders`)](../plans/fase-4-ordenes-y-cobros.md)
- **Cobros:** el cliente confirmó que el mesero puede cobrar una cuenta abierta. El alcance actual opera sin un rol específico de caja, que se podrá evaluar más adelante.

## Pendientes con el cliente / PM

- Confirmar versión y edición de Windows, hardware, red y periféricos (y separación de red operativa e invitados).
- Validar con el cliente la impresora y su flujo de confirmación, el alcance por mesa u orden, la autorización de cancelaciones y las transiciones de cierre y cobro. Confirmar el uso y longitud del PIN en estaciones compartidas. Ver [órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md).
- Acordar pérdida máxima de datos (RPO), tiempo objetivo de recuperación (RTO) y destino externo cifrado para respaldos.
