# Plan Fase 3 — Catálogos operativos y assets locales (`apps/tables` y `apps/menu`)

- **Fecha:** 3 de diciembre de 2026
- **Estado:** Propuesto para revisión
- **Depende de:** [Fase 1 — Fundamentos](fase-1-fundamentos.md) y [Fase 2 — Auditoría](fase-2-auditoria.md)
- **Reportes de la fase:** [docs/reports/fase-3/](../reports/fase-3/README.md)

## 1. Objetivo

Construir los dos catálogos base que consumirá la operación diaria —mesas (`apps/tables`) y menú (`apps/menu`)— junto con los recursos estáticos locales (`HTMX` y `Alpine.js` sin CDN), manteniendo total independencia respecto a `apps/orders`.

## 2. Por qué se agrupan en Fase 3 con planes separados

- Ambos son catálogos ligeros sin dependencias entre sí ni hacia `orders`, pero cada uno tiene su propio plan y su propia app para mantener bajo acoplamiento y trazabilidad limpia.
- Pueden implementarse en **dos PRs secuenciales o paralelos** (`feat/tables-catalog` y `feat/menu-catalog`) coordinando únicamente el registro en `settings/base.py`, `urls.py` y `sync_roles`.
- Pueden avanzar completamente sin depender del hardware de impresión ni de decisiones finales de cobro.

## 3. Planes de funcionalidad de la fase

| Orden | Plan | Rama sugerida desde `develop` | Alcance |
| --- | --- | --- | --- |
| 1 | [feature-tables-mesas.md](fase-3/feature-tables-mesas.md) | `feat/tables-catalog` | App `apps/tables` (`Table` con zonas, capacidad > 0, baja lógica, permisos granulares y auditoría en `apps/audit`) + vendor local de HTMX/Alpine en `static/vendor/`. |
| 2 | [feature-menu-catalogo.md](fase-3/feature-menu-catalogo.md) | `feat/menu-catalog` | App `apps/menu` (`Category`, `Product` con precio `Decimal >= 0`, disponibilidad `is_available`, baja lógica, permisos granulares y auditoría). |

## 4. Criterios de cierre

- Restricciones `CheckConstraint` verificadas en PostgreSQL (`capacity > 0`, `price >= 0`).
- Ninguna app de Fase 3 importa `orders`.
- Operación verificada 100 % sin Internet (cero enlaces a CDNs externos).
- Evidencia registrada en [docs/reports/fase-3/](../reports/fase-3/README.md).
