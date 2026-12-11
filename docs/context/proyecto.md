# Contexto del proyecto

PosRest administrará operaciones de un restaurante mediante un monolito modular en Python y Django 5.2 LTS, con PostgreSQL 17 y Docker Compose. Un equipo de tres desarrolladores trabaja con VS Code, Git y GitHub, con apoyo de Codex y Antigravity.

El anfitrión de producción será Windows en un equipo físico del establecimiento (dejando evaluadas VM Linux o equipo dedicado Linux como alternativas futuras). Las estaciones accederán por navegador y LAN mediante Django Templates + HTMX + Alpine.js local y polling ligero, sin depender de Internet. La zona horaria operativa es `America/Mexico_City` (`USE_TZ = True`).

El código (apps, modelos, campos) usa inglés; la interfaz y la documentación usan español. El remoto informado por el PM es [RVMiranda/posrest_app](https://github.com/RVMiranda/posrest_app).

## Estado actual (handoff)

- **Base de entornos y gobierno lista:** `requirements/{base,dev,prod}.txt`, configuraciones Compose aisladas (`posrest-dev` / `posrest-prod`), roles mínimos en PostgreSQL, respaldos binarios en PowerShell, CI en PostgreSQL, `docs/adr/` y `docs/operations/`.
- **Primera app implementada y verificada (`backend/apps/accounts`):** `AUTH_USER_MODEL = "accounts.User"`, roles iniciales (`admin`, `manager`, `waiter`), campo opcional `pin_hash` (4–6 dígitos con hash), restricciones `CheckConstraint` en PostgreSQL, Django Admin exclusivo para `Administrador`, auditoría en `posrest.audit`, migración inicial `0001_initial.py` aplicada y pruebas aprobadas en PostgreSQL ([reportes de Fase 1](../reports/fase-1/README.md)).
- **Fase 2 completada e integrada (`backend/apps/audit`, PR #5):** bitácora persistente de solo inserción (`AuditEvent`), protección en PostgreSQL por rol cotidiano + trigger `BEFORE UPDATE OR DELETE`, reloj compartido `occurred_at`, `sync_roles` por `(app_label, model, codename)`, consulta `/audit/` paginada por cursor y prueba real de roles en CI ([reporte de Fase 2](../reports/fase-2/verificacion-auditoria-persistente.md)).
- **Fase 3 completada e integrada (`backend/apps/tables`, `backend/apps/menu` + assets locales, PRs #6 y #7):** catálogos de mesas y menú con baja lógica, unicidad case-insensitive, control optimista HTTP `409`, `apps.menu.selectors.available_products`, `HTMX 2.0.11` + `Alpine.js 3.17.6` locales con CSRF (cero CDN), Django Admin solo lectura y 61 pruebas aprobadas en PostgreSQL ([reportes de Fase 3](../reports/fase-3/README.md)).
- **Git:** rama `main` contiene la base del proyecto. `develop` (`132bee5`) integra Fases 1, 2 y 3 completas (PRs #1 a #7), con ramas ya integradas limpias en local y remoto. Reglas de ramas (`main`, `develop`, `feat/*`, `phase/*`, `fix/*`), commits en español y compatibilidad Windows/macOS documentadas en [git-y-github.md](../rules/git-y-github.md).
- **Siguiente objetivo:** ejecutar [Fase 4 — Órdenes, comandas, excepciones y cobros (`apps/orders`)](../plans/fase-4-ordenes-y-cobros.md) en 3 PRs secuenciales (`feat/orders-capture-tickets` → `feat/orders-exceptions-audit` → `feat/orders-close-payments`), con una orden vigente por mesa, cierre operativo independiente de liquidación, división mixta y validación de PIN en cobros y reaperturas. Las cancelaciones autorizadas se registrarán en el PR 3. El procedimiento de devolución del dinero y su conciliación siguen pendientes.
- **Cobros:** el mesero puede cobrar directamente órdenes abiertas o cerradas (sin rol específico de caja en esta versión), validando su PIN operativo. Ver [órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md).

## Pendientes con el cliente / PM

- Confirmar versión y edición de Windows, hardware, red y periféricos (y separación de red operativa e invitados).
- Validar con el cliente la impresora y su flujo de confirmación, el alcance por mesa u orden, la autorización de cancelaciones y las políticas de saldo, reapertura y provisión de PIN para la operación. Ver [órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md).
- Acordar pérdida máxima de datos (RPO), tiempo objetivo de recuperación (RTO) y destino externo cifrado para respaldos.
