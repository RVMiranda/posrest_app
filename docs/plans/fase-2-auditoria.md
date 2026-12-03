# Plan Fase 2 — Auditoría persistente y trazabilidad (`apps/audit`)

- **Fecha:** 3 de diciembre de 2026
- **Estado:** Propuesto para ejecución (siguiente fase inmediata desde `develop`)
- **Depende de:** [Fase 1 — Fundamentos](fase-1-fundamentos.md) (`apps/accounts`)
- **Reportes de la fase:** [docs/reports/fase-2/](../reports/fase-2/README.md)

## 1. Objetivo

Implementar de forma detallada e independiente la app transversal `apps/audit` para que **todas** las fases posteriores (`tables`, `menu`, `orders`, caja e inventario) dispongan desde el primer día de una auditoría persistente, silenciosa e inmutable en PostgreSQL, sincronizada con el logger `posrest.audit` mediante `transaction.on_commit()`.

## 2. Por qué inicia como Fase 2 independiente

- Es el módulo con **menor acoplamiento** (solo depende de `apps/accounts`, no importa ningún dominio de negocio).
- Permite probar atomicidad, rollback, permisos granulares (`audit.view_audit_log`) y consultas filtradas por fecha operativa (`America/Mexico_City`) antes de construir mesas, menú y órdenes.
- Se puede ejecutar al 100 % sin depender de respuestas pendientes del cliente ni del hardware de impresión.

## 3. Planes de funcionalidad de la fase

| Orden | Plan | Rama sugerida desde `develop` | Alcance |
| --- | --- | --- | --- |
| 1 | [feature-audit-registro-persistente.md](fase-2/feature-audit-registro-persistente.md) | `feat/audit-persistent-log` | Modelo inmutable `AuditEvent`, servicio `record_audit_event`, permiso `audit.view_audit_log`, vista `/audit/` oculta al mesero y pruebas de rollback/autorización en PostgreSQL. |

## 4. Criterios de cierre

- Migración inicial de `audit` limpia y verificada con `makemigrations --check --dry-run`.
- Pruebas en PostgreSQL acreditan: persistencia en commit, ausencia de registro y log tras rollback, bloqueo `403` para `Mesero` y ausencia de contraseñas/PIN/hashes en eventos.
- `ruff check .`, `manage.py check` y CI en verde, con evidencia registrada en [docs/reports/fase-2/](../reports/fase-2/README.md).
