# Plan de módulo — `apps/tables` (Catálogo de mesas y assets locales)

- **Fase:** [Fase 3 — Catálogos](../fase-3-catalogos.md) (entrega 1 de 2)
- **Rama sugerida:** `feat/tables-catalog` (desde `develop`)

## 1. Objetivo

Implementar el catálogo base de mesas del restaurante (`apps/tables`) con permisos granulares y auditoría en `apps/audit`, e incorporar localmente `HTMX` y `Alpine.js` en `backend/static/vendor/` para operar sin Internet.

## 2. Dependencias y frontera de acoplamiento

- **Depende únicamente de:** `apps/accounts` y `apps/audit`.
- **No importa:** `apps/menu` ni `apps/orders`.

## 3. Alcance de diseño

### Modelo `Table` (`backend/apps/tables/models.py`)
- `code` (`CharField(max_length=20)`, único, ej. `M1`, `M2`, `TERRAZA-1`).
- `name` (`CharField(max_length=80)`).
- `zone` (`CharField(max_length=50)`, blank=True, preparado para salones/terrazas).
- `capacity` (`PositiveSmallIntegerField`, `CheckConstraint(capacity__gt=0)`).
- `display_order` (`PositiveIntegerField(default=0)`).
- `is_active` (`BooleanField(default=True)` — baja lógica, nunca borrado físico).
- `created_at`, `updated_at`.

### Servicios, permisos y vistas
- Permisos granulares: `tables.view_table` (roles operativos), `tables.manage_tables` (`Administrador`, `Gerente`).
- Servicios transaccionales para alta, edición y desactivación lógica con registro en `apps/audit`.
- Vista de administración operativa (`/tables/manage/`) y registro en Django Admin (exclusivo de `Administrador`).
- Vendoring local de `htmx.min.js` y `alpine.min.js` en `backend/static/vendor/` referenciados desde `backend/templates/base.html` (cero CDNs).

## 4. Criterios de aceptación y pruebas en PostgreSQL

- `CheckConstraint(capacity__gt=0)` y unicidad de `code` verificadas en PostgreSQL.
- `Mesero` puede consultar mesas activas pero recibe HTTP `403` al intentar crear, editar o desactivar.
- Altas y bajas quedan registradas en `AuditEvent` y `posrest.audit` tras commit.
- Ninguna plantilla referencia URLs externas.
