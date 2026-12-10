# Plan de módulo — `apps/menu` (Catálogo de categorías y productos)

- **Fase:** [Fase 3 — Catálogos](../fase-3-catalogos.md) (PR 2 de 2 — secuencial tras integrar `feat/tables-catalog` en `develop`)
- **Rama sugerida:** `feat/menu-catalog` (desde `develop`)

## 1. Objetivo

Implementar el catálogo de categorías y productos del restaurante (`apps/menu`) con precios exactos en `Decimal`, cambio rápido de disponibilidad (`is_available`) vía HTMX local con CSRF, baja lógica y auditoría persistente en `apps/audit`, preservando total independencia respecto a `apps/tables` y `apps/orders`.

## 2. Dependencias y frontera de acoplamiento

- **Depende únicamente de:** `apps/accounts`, `apps/audit` y los assets locales HTMX/CSRF incorporados en `base.html` por PR 1.
- **No importa:** `apps/tables` ni `apps/orders`.

## 3. Diseño técnico

### Modelos (`backend/apps/menu/models.py`)
1. **`Category`:**
   - `name` (`CharField(max_length=80)`), normalizado con `strip()`.
   - `display_order` (`PositiveIntegerField(default=0)`).
   - `is_active` (`BooleanField(default=True)` — baja lógica).
   - `created_at`, `updated_at` (asignados explícitamente con `occurred_at` en servicios).
   - `Meta`: `default_permissions = ()`, `ordering = ("display_order", "name")`, comprobación con nombre para `name` no vacío tras recortar espacios, `UniqueConstraint(Lower("name"), name="menu_category_unique_lower_name")`.
2. **`Product`:**
   - `category` (`ForeignKey(Category, on_delete=PROTECT, related_name="products")`).
   - `name` (`CharField(max_length=120)`), normalizado con `strip()`.
   - `sku` (`CharField(max_length=40)`, `blank=True`, `default=""`), normalizado con `strip().upper()`.
   - `price` (`DecimalField(max_digits=10, decimal_places=2)`).
   - `is_available` (`BooleanField(default=True)` — agotado/disponible sin retirar del catálogo).
   - `is_active` (`BooleanField(default=True)` — baja lógica para no romper órdenes históricas).
   - `created_at`, `updated_at` (asignados explícitamente con `occurred_at` en servicios).
   - `Meta`:
     - `default_permissions = ()`
     - `permissions = [("view_menu", "Puede consultar el menú"), ("manage_menu", "Puede administrar categorías y productos"), ("toggle_availability", "Puede cambiar la disponibilidad de productos")]`
     - `ordering = ("category__display_order", "name")`
     - `constraints`:
       - `CheckConstraint` para `0 <= price <= 99999999.99` (`menu_product_non_negative_price`). El límite superior coincide con la precisión de la columna y excluye `NaN` en PostgreSQL.
       - comprobación `menu_product_non_empty_name` para `name` no vacío tras recortar espacios
       - `UniqueConstraint(Lower("sku"), condition=~Q(sku=""), name="menu_product_unique_lower_sku")`

Los nombres de producto pueden repetirse. Los SKU no vacíos y los nombres de categoría siguen reservados mientras la fila esté inactiva. Los servicios validan `strip()`, longitudes y escala de precio antes de guardar: rechazan entradas no finitas, negativas o con más de dos decimales, y admiten cero.

### Contrato de auditoría (`backend/apps/audit/contracts.py`)
Registrar las acciones de `entity_type="category"` y `entity_type="product"` (actor humano obligatorio, `occurred_at` compartido, importes `Decimal` como `str` exacto):
- `category_created` (`new_states={"active"}`, `metadata_types={"name": str}`)
- `category_updated` (`previous_states={"active", "inactive"}`, `new_states={"active", "inactive"}`, `metadata_types={"name": str}`)
- `category_deactivated` (`previous_states={"active"}`, `new_states={"inactive"}`, `metadata_types={"name": str}`)
- `category_reactivated` (`previous_states={"inactive"}`, `new_states={"active"}`, `metadata_types={"name": str}`)
- `product_created` (`new_states={"active"}`, `metadata_types={"name": str, "price": str, "category_id": int}`)
- `product_updated` (`previous_states={"active", "inactive"}`, `new_states={"active", "inactive"}`, `metadata_types={"name": str, "category_id": int}`)
- `product_price_changed` (`previous_states={"active", "inactive"}`, `new_states={"active", "inactive"}`, `metadata_types={"previous_price": str, "new_price": str}`)
- `product_availability_changed` (`previous_states={"available", "unavailable"}`, `new_states={"available", "unavailable"}`, `metadata_types={"name": str}`)
- `product_deactivated` (`previous_states={"active"}`, `new_states={"inactive"}`, `metadata_types={"name": str}`)
- `product_reactivated` (`previous_states={"inactive"}`, `new_states={"active"}`, `metadata_types={"name": str}`)

### Servicios transaccionales (`backend/apps/menu/services.py`)
- Aplicar las reglas transversales a todos los servicios. Traducir colisiones de `menu_category_unique_lower_name` a `name` y de `menu_product_unique_lower_sku` a `sku`. Los errores inesperados conservan su manejo general.
- `update_product` emite `product_updated` si cambian datos generales y `product_price_changed` si cambia el precio. Si cambian ambos, crea ambos eventos con el mismo instante en la misma transacción. Emitir los precios anterior y nuevo como cadenas exactas de dos decimales. Las ediciones generales conservan el estado de actividad y la disponibilidad.
- Baja reversible aprobada para Fase 3 el 7 de diciembre de 2026: desactivar una categoría oculta sus productos de la consulta operativa y conserva sus flags y precios. Reactivarla vuelve a mostrar solo los productos activos y disponibles. El panel de gestión permite consultar los elementos ocultos y muestra ese efecto antes de confirmar una baja o reactivación.
- Crear, mover o reactivar un producto exige que la categoría destino esté activa. Para comprobarlo bajo concurrencia, bloquear la categoría destino antes de validar su estado. En productos existentes que involucren ambas filas, bloquear primero el producto y luego la categoría destino. La baja de categoría bloquea solo su propia fila y no escribe sus productos. Si la baja gana la carrera, la mutación que requiere categoría activa se rechaza; si gana la mutación, la baja posterior oculta el producto.
- Implementar `set_product_availability(..., is_available=...)` con un valor booleano explícito y validado. Repetir el mismo valor tras un doble clic o reintento deja `updated_at` intacto y no duplica eventos. Restringir este cambio rápido a productos activos de categorías activas y comprobarlo bajo los mismos bloqueos. La baja o reactivación de un producto conserva su flag de disponibilidad.

### Permisos en `sync_roles` (`backend/apps/accounts/services.py`)
- `VIEW_MENU = ("menu", "product", "view_menu")` → `Administrador`, `Gerente`, `Mesero`.
- `MANAGE_MENU = ("menu", "product", "manage_menu")` → `Administrador`, `Gerente`.
- `TOGGLE_AVAILABILITY = ("menu", "product", "toggle_availability")` → `Administrador`, `Gerente`.

### Vistas y Admin
- Consulta operativa en `/menu/` con `menu.view_menu`, aplicando el filtro conjunto `product.is_active`, `product.is_available` y `category.is_active`. El panel de gestión usa una consulta independiente.
- Panel operativo (`/menu/manage/`) para `Administrador` y `Gerente`, con enlace condicional en `dashboard.html`. Usar un formulario `POST` con CSRF y `hx-post` para fijar disponibilidad; sin JavaScript usa la misma operación y redirige al panel tras el éxito. Con HTMX devuelve el fragmento actualizado desde el estado persistido. Validar permiso `menu.toggle_availability` en esa operación y `menu.manage_menu` en las demás escrituras. Las lecturas usan GET y los errores de validación se muestran en español.
- Django Admin (`apps/menu/admin.py`): **solo lectura** para `Administrador` (`has_view_permission` comprueba rol y `menu.view_menu` en ambos modelos, `has_add/change/delete_permission -> False`, `actions = None`).

## 4. Criterios de aceptación y pruebas en PostgreSQL

- `CheckConstraint(price >= 0)`, unicidad case-insensitive de `Category.name` y unicidad parcial case-insensitive de `Product.sku` (permitiendo múltiples `sku=""` y rechazando duplicados no vacíos) verificadas en PostgreSQL.
- Exactitud `Decimal` validada de extremo a extremo (sin `float`) y auditoría de `product_price_changed` con `previous_price` y `new_price` exactos.
- `Mesero` puede consultar productos disponibles (`view_menu`), pero recibe HTTP `403` en mutaciones de categorías, productos y disponibilidad.
- Probar con CSRF real el POST de disponibilidad para HTMX y HTML, incluidos valor inválido, permiso residual del Mesero y reintentos consecutivos o concurrentes. Comprobar estado final, un solo evento para un cambio real y ausencia de escritura ante GET o un POST rechazado.
- Probar baja y reactivación de categoría con productos activos, inactivos y agotados, y las carreras de baja contra alta, traslado y reactivación de producto. Probar colisión concurrente de nombre de categoría y SKU con conexiones distintas.
- Probar edición solo de precio, solo de datos generales y de ambos, con el número de eventos especificado. Si falla la escritura del segundo evento, verificar que se revierten el primer evento y los cambios al producto, sin log de éxito.
- Django Admin permite al Administrador consultar ambos modelos y rechaza `add`, `change`, `delete` y acciones masivas, incluso por URL directa. El Mesero no puede consultar un producto oculto por URL directa.
