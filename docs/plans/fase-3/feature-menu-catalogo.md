# Plan de módulo — `apps/menu` (Catálogo de categorías y productos)

- **Fase:** [Fase 3 — Catálogos](../fase-3-catalogos.md) (entrega 2 de 2)
- **Rama sugerida:** `feat/menu-catalog` (desde `develop`)

## 1. Objetivo

Implementar el catálogo de categorías y productos del restaurante (`apps/menu`) con precios exactos en `Decimal`, control de disponibilidad (`is_available`) y baja lógica para preservar el historial de órdenes futuras.

## 2. Dependencias y frontera de acoplamiento

- **Depende únicamente de:** `apps/accounts` y `apps/audit`.
- **No importa:** `apps/tables` ni `apps/orders`.

## 3. Alcance de diseño

### Modelos (`backend/apps/menu/models.py`)
- `Category`: `name` (único, `max_length=80`), `display_order`, `is_active`.
- `Product`:
  - `category` (`ForeignKey(Category, on_delete=PROTECT)`).
  - `name` (`CharField(max_length=120)`), `sku` (`CharField(max_length=40)`, opcional, único cuando no está vacío).
  - `price` (`DecimalField(max_digits=10, decimal_places=2)`, `CheckConstraint(price__gte=0)`).
  - `is_available` (`BooleanField(default=True)` — permite marcar agotado sin retirar del catálogo).
  - `is_active` (`BooleanField(default=True)` — baja lógica).
  - `created_at`, `updated_at`.

### Servicios, permisos y vistas
- Permisos granulares: `menu.view_menu` (roles operativos), `menu.manage_menu` (`Administrador`, `Gerente`), `menu.toggle_availability` (`Administrador`, `Gerente`).
- Servicios transaccionales con auditoría de cambios de precio, disponibilidad y bajas en `apps/audit`.
- Vista operativa de catálogo (`/menu/manage/`) con actualización rápida de disponibilidad vía HTMX y registro en Django Admin.

## 4. Criterios de aceptación y pruebas en PostgreSQL

- `CheckConstraint(price__gte=0)` y exactitud `Decimal` verificadas en PostgreSQL.
- `Mesero` puede listar productos disponibles y recibe HTTP `403` en mutaciones de catálogo.
- Cambios de precio y bajas lógicas generan eventos en `AuditEvent` y `posrest.audit`.
- Preparado para enlazar recetas/inventario y estaciones de impresión (cocina/barra) en fases futuras sin migraciones destructivas.
