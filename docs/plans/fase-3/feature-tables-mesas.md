# Plan de módulo — `apps/tables` (Catálogo de mesas y assets locales)

- **Fase:** [Fase 3 — Catálogos](../fase-3-catalogos.md) (PR 1 de 2 — debe integrarse primero en `develop`)
- **Rama sugerida:** `feat/tables-catalog` (desde `develop`)

## 1. Objetivo

Implementar el catálogo base de mesas del restaurante (`apps/tables`) con invariantes en PostgreSQL, permisos granulares y auditoría persistente en `apps/audit`, e incorporar localmente `HTMX` y `Alpine.js` con soporte CSRF en `backend/templates/base.html` para operar sin Internet.

## 2. Dependencias y frontera de acoplamiento

- **Depende únicamente de:** `apps/accounts` y `apps/audit`.
- **No importa:** `apps/menu` ni `apps/orders`.

## 3. Diseño técnico

### Modelo `Table` (`backend/apps/tables/models.py`)
- `code` (`CharField(max_length=20)`): normalizado con `strip().upper()` (ej. `M1`, `M2`, `TERRAZA-1`).
- `name` (`CharField(max_length=80)`): normalizado con `strip()` y obligatorio después de normalizar.
- `zone` (`CharField(max_length=50)`, `blank=True`, `default=""`): preparado para salones/terrazas.
- `capacity` (`PositiveSmallIntegerField`).
- `display_order` (`PositiveIntegerField(default=0)`).
- `is_active` (`BooleanField(default=True)` — baja lógica, nunca borrado físico).
- `created_at` (`DateTimeField`), `updated_at` (`DateTimeField`): asignados explícitamente con el mismo instante `occurred_at` en los servicios.
- **`Meta`:**
  - `default_permissions = ()`
  - `permissions = [("view_table", "Puede consultar mesas"), ("manage_tables", "Puede administrar el catálogo de mesas")]`
  - `ordering = ("display_order", "code")`
  - `constraints`:
    - `CheckConstraint(condition=Q(capacity__gt=0), name="tables_table_positive_capacity")`
    - Comprobaciones con nombre para `code` y `name` no vacíos tras recortar espacios. Validar también en el servicio que `strip()` no produzca una cadena vacía.
    - `UniqueConstraint(Lower("code"), name="tables_table_unique_lower_code")`

### Contrato de auditoría (`backend/apps/audit/contracts.py`)
Registrar las acciones de `entity_type="table"` (actor humano obligatorio, `occurred_at` compartido):
- `table_created`: `new_states={"active"}`, `metadata_types={"code": str, "capacity": int}`.
- `table_updated`: `previous_states={"active", "inactive"}`, `new_states={"active", "inactive"}`, `metadata_types={"code": str, "capacity": int}`.
- `table_deactivated`: `previous_states={"active"}`, `new_states={"inactive"}`, `metadata_types={"code": str}`.
- `table_reactivated`: `previous_states={"inactive"}`, `new_states={"active"}`, `metadata_types={"code": str}`.

### Servicios transaccionales (`backend/apps/tables/services.py`)
- `can_view_tables(actor)` / `can_manage_tables(actor)` validando usuario autenticado, activo, rol permitido y permiso granular (`tables.view_table` / `tables.manage_tables`).
- `create_table`, `update_table`, `deactivate_table`, `reactivate_table`:
  - Ejecutan dentro de `transaction.atomic()` capturando `now = timezone.now()` una sola vez para el modelo y `record_audit_event(..., occurred_at=now)`.
  - Bloquean y releen la mesa en modificaciones y cambios de estado. La edición conserva `is_active`; la baja y la reactivación solo cambian ese estado. Repetir el mismo estado es un no-op. `table_updated` conserva el estado anterior.
  - Traducen a error de `code` la colisión en `tables_table_unique_lower_code`, incluso si la mesa que reserva el código está inactiva. Las demás violaciones no se presentan como duplicados.

### Permisos en `sync_roles` (`backend/apps/accounts/services.py`)
- `VIEW_TABLE = ("tables", "table", "view_table")` → `Administrador`, `Gerente`, `Mesero`.
- `MANAGE_TABLES = ("tables", "table", "manage_tables")` → `Administrador`, `Gerente`.

### Vistas, Admin y assets locales sin Internet
- Consulta operativa de mesas activas en `/tables/`, con permiso `tables.view_table`. Las inactivas se consultan en el panel de gestión.
- Panel operativo (`/tables/manage/`) para `Administrador` y `Gerente` (alta, edición, baja lógica y reactivación con CSRF y `@never_cache`), más enlace condicional en `dashboard.html`.
- Django Admin (`apps/tables/admin.py`): **solo lectura** para `Administrador` (comprobar rol y permiso de consulta explícitamente con `has_view_permission`, `has_add/change/delete_permission -> False`, `actions = None`) para garantizar que toda escritura pase por servicios auditados.
- Assets locales en `backend/static/vendor/`: versionar `htmx.min.js` y `alpine.min.js` (con versión fijada, URL oficial de la distribución, SHA-256 en el inventario y avisos de licencia correspondientes), cargarlos con `{% static %}` en `backend/templates/base.html` y configurar `hx-headers='{"X-CSRFToken": "{{ csrf_token }}"}'` en `<body>` sin desactivar el middleware CSRF. Mantener las solicitudes HTMX en el mismo origen y conservar `{% csrf_token %}` en formularios HTML. Cargar los scripts con `defer` y mantener Alpine disponible para usos puntuales aprobados en el ADR.

## 4. Criterios de aceptación y pruebas en PostgreSQL

- `CheckConstraint` (`capacity > 0`, `code` y `name` no vacíos después de recortar espacios) y `UniqueConstraint(Lower("code"))` verificadas en PostgreSQL (ej. `"m1"` y `"M1"` colisionan y el servicio devuelve `ValidationError` controlado; colisión concurrente con conexiones independientes produce una sola mesa y error controlado en la otra).
- `Mesero` puede consultar mesas activas (`view_table`), pero recibe HTTP `403` al intentar crear, editar, desactivar o reactivar (incluso con permiso residual si no corresponde al rol autorizado).
- Cada alta, edición efectiva, baja y reactivación crea un `AuditEvent` con `occurred_at == table.updated_at`; el alta iguala también `created_at`. Probar rollback al fallar auditoría, reintento de baja y edición desde un formulario desactualizado. Ninguno deja cambios de éxito en catálogo o bitácora.
- Django Admin permite al Administrador listar y abrir el detalle, y rechaza las escrituras por URLs directas o acciones masivas. Verificar que el Mesero no pueda consultar mesas inactivas mediante URL directa ni modificar el catálogo.
- `base.html` carga `htmx.min.js` y `alpine.min.js` desde `/static/vendor/` sin ninguna referencia externa y expone `X-CSRFToken` para HTMX.
