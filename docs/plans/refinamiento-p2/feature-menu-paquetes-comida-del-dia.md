# Plan técnico — Paquetes / Combos y "Comida del día" con descuento de inventario (PR 4)

- **Fecha:** 28 de diciembre de 2026 (actualizado 30 de diciembre de 2026)
- **Plan maestro:** [Refinamiento Prioridad 2](../refinamiento-p2.md) (PR 4 de 4)
- **Rama propuesta:** `feat/menu-combos-daily-meal` desde `develop` (después de integrar PR 3)
- **Estado de requisitos:** Reglas aprobadas el 30 de diciembre de 2026. El plan incorpora el cierre técnico de la segunda auditoría. La implementación y las pruebas están pendientes.
- **Dependencias técnicas:** `apps/menu`, `apps/inventory`, `apps/orders`, `apps/audit` (mantiene intacto el grafo acíclico `orders → inventory / menu / audit / accounts`, `inventory → menu / audit / accounts`)
- **Referencias:** [ADR-0007](../../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md) · [Plan de Menú](../fase-3/feature-menu-catalogo.md) · [Contrato de integridad de Inventario](../fase-5/contrato-datos-e-integridad.md) · [Plan de Inventario PR 2](../fase-5/feature-inventory-integracion-ordenes.md)

## 1. Objetivo

1. Incorporar soporte de **paquetes / combos** y **"Comida del día"** en `apps/menu`, compuestos desde **1 hasta 30 productos estándar** del menú (bebida completamente opcional) bajo un precio diferenciado.
2. Incluir por cada paquete (`combo` o `daily_meal`) la opción **"Restablecer automáticamente"** (`auto_reset_daily`): si se activa, vence automáticamente al cambiar el día operativo (`America/Mexico_City`) hasta que Admin/Gerente lo actualice o reactive para hoy; si se desactiva, permanece vigente hasta edición o desactivación manual.
3. Guardar un **desglose estructurado congelado** (`OrderItemComponent`) en cada entrada de paquete para alimentar comanda de cocina, fusión de borradores y demanda de Inventario sin truncamientos ni ambigüedad por nombre.
4. Aplicar el **descuento automático de inventario** en flujo normal sobre los componentes contables incluidos, conservando la compatibilidad de reintentos con ventas estándar previas, generando `InventoryWasteReview` por componente al cancelar y reflejando disponibilidad y cambios de oferta en Servicio.

## 2. Modelo de datos e integridad en PostgreSQL

### A. En `backend/apps/menu/models.py` (migración aditiva `0002_packages_and_daily_meal.py`)

#### Extensión aditiva en `Product`
| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `product_type` | `CharField("tipo de producto", max_length=16, choices=ProductType, default=ProductType.STANDARD)` | Valores cerrados: `standard` (Producto individual), `combo` (Paquete / Combo), `daily_meal` (Comida del día). Todos los registros existentes reciben `standard`. El tipo se fija al crear. |
| `daily_description` | `CharField("detalle del día", max_length=255, blank=True, default="")` | Nota complementaria opcional solo para `combo` o `daily_meal` (vacía en `standard`). |
| `auto_reset_daily` | `BooleanField("restablecer automáticamente", default=False)` | Configurable en cada `combo` y `daily_meal` (`False` obligatorio en `standard`; sugerido `True` al crear `daily_meal` y `False` en `combo`). |
| `active_service_date` | `DateField("fecha operativa vigente", null=True, blank=True)` | Fecha local (`America/Mexico_City`) en la que un paquete con `auto_reset_daily=True` está publicado para venta. Nulo cuando `auto_reset_daily=False`. |

**Restricciones de PostgreSQL en `Product`:**
- `CheckConstraint(condition=Q(product_type__in=["standard", "combo", "daily_meal"]), name="menu_product_valid_type")`.
- `CheckConstraint(condition=Q(product_type__in=["combo", "daily_meal"]) | Q(daily_description=""), name="menu_product_package_description_scope")`.
- `CheckConstraint`:
  - `Q(product_type="standard", auto_reset_daily=False, active_service_date__isnull=True)`
  - `| Q(product_type__in=["combo", "daily_meal"], auto_reset_daily=False, active_service_date__isnull=True)`
  - `| Q(product_type__in=["combo", "daily_meal"], auto_reset_daily=True, active_service_date__isnull=False)`
  (`name="menu_product_daily_reset_fields"`).

**Regla determinista de vigencia diaria (sin cron ni tareas externas):**
- Menú define una sola regla de elegibilidad comercial por día para catálogo, captura, edición a otra oferta y emisión. El producto padre debe estar activo, disponible, en una categoría activa y vigente en el día local (`auto_reset_daily=False` o `active_service_date == localdate(now)`). Cada componente estándar de un paquete debe estar activo, disponible y en una categoría activa. Las altas y sustituciones consultan la composición publicada y la edición del mismo producto y la emisión validan el desglose congelado. La disponibilidad por existencias se calcula aparte sobre esa misma composición.
- Cuando llega un nuevo día operativo (`localdate(now) > active_service_date`), los paquetes con `auto_reset_daily=True` dejan de ofrecerse automáticamente en Servicio (`available_products()` y `add_order_item`). En `/menu/manage/` aparecen claramente marcados como **`Vencido · Requiere actualizar para hoy`** con acciones directas **Editar para hoy** y **Activar para hoy** (que actualizan `active_service_date = localdate(now)` y `is_available = True` dentro de la misma transacción).
- Pueden coexistir **1 o varias** opciones de **Comida del día** activas al mismo tiempo.

#### Nueva tabla `MenuPackageItem` (`default_permissions = ()`)
| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `package` | `ForeignKey(Product, models.CASCADE, related_name="package_items")` | Producto padre (`product_type` en `{"combo", "daily_meal"}`). |
| `component` | `ForeignKey(Product, models.PROTECT, related_name="included_in_packages")` | Producto estándar incluido (`product_type == "standard"`, impide combos anidados). |
| `quantity` | `PositiveSmallIntegerField(default=1)` | `1 <= quantity <= 50`. |
| `display_order` | `PositiveSmallIntegerField()` | `1 <= display_order <= 30`, orden de presentación. |

- Restricciones por fila: `~Q(package=F("component"))`, `quantity` `1..50`, `display_order` `1..30`, `UniqueConstraint(package, component)` y `UniqueConstraint(package, display_order)`. La unicidad y el rango limitan la composición a 30 filas. `save_package` exige al menos una fila y valida los tipos de padre y componente bajo bloqueo, ya que dependen de otras filas. Registrar en `apps/menu/admin.py` con `ReadOnlyMenuAdmin`.

### B. En `backend/apps/orders/models.py` (migración aditiva `0007_order_item_components.py`)

#### Nueva tabla `OrderItemComponent` (`default_permissions = ()`)
Única fuente de verdad estructurada de la composición congelada de una línea de paquete/Comida del día (sin truncamientos de 255 caracteres ni colisiones por nombres iguales):

| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `order_item` | `ForeignKey(OrderItem, models.CASCADE, related_name="components")` | Línea de orden padre (vacía para productos `standard`). |
| `product` | `ForeignKey("menu.Product", models.PROTECT, related_name="+")` | Producto estándar incluido al capturar. |
| `product_name_snapshot` | `CharField(max_length=120)` | Nombre congelado del componente al capturar. |
| `quantity_per_unit` | `PositiveSmallIntegerField()` | Unidades del componente por cada 1 paquete (`1..50`). |
| `display_order` | `PositiveSmallIntegerField()` | Posición `1..30` en el paquete al capturar. |

- Restricciones: `quantity_per_unit` `1..50`, `display_order` `1..30`, `UniqueConstraint(order_item, display_order)` y `UniqueConstraint(order_item, product)`. Al persistir la línea, el servicio comprueba que un paquete tenga un desglose completo y que una línea estándar quede sin componentes.
- Proteger el desglose emitido en PostgreSQL con un trigger para `INSERT`, `UPDATE` y `DELETE` sobre `OrderItemComponent`. El trigger comprueba la línea padre bajo el mismo bloqueo que la emisión y rechaza cambios cuando tenga `kitchen_ticket_id`, incluida una inserción tardía. La relación del componente con su línea es fija durante la vida de la fila. Para editar un borrador se pueden recrear sus filas en la misma transacción. El servicio conserva el rechazo de mutaciones sobre una línea sellada y registra el admin en solo lectura.
- Registrar `OrderItemComponent` en `apps/orders/admin.py` con `ReadOnlyOrdersAdmin`.
- **Uso unificado:**
  - **Comanda de cocina y panel de orden.** Renderizan cada `OrderItemComponent` debajo del platillo en su orden congelado. La comanda muestra el total por componente de esa entrada (`order_item.quantity × quantity_per_unit`), conserva su nota y permite nombres largos y hasta 30 componentes.
  - **Fusión de borradores (`merge_draft=True`).** Solo fusiona borradores sin nota del mismo paquete cuando coinciden nombre, precio y firma exacta ordenada `[(product_id, product_name_snapshot, quantity_per_unit), ...]`.
  - **Demanda de Inventario:** se calcula directamente desde `OrderItemComponent` (`order_item.quantity * comp.quantity_per_unit` por cada `comp.product_id`).

### C. En `backend/apps/inventory/` (migraciones controladas `0005` y `0006`)

1. **`inventory.0005_package_sale_line_uniqueness`:**
   - Reemplazar `inventory_unique_sale_line` (`fields=("reference_order_item_id",)`, `condition=Q(movement_type="sale")`) por `UniqueConstraint(fields=("reference_order_item_id", "item_id"), condition=Q(movement_type=MovementType.SALE), name="inventory_unique_sale_line_item")`.
   - El despliegue coordina la restricción y la función como un único cambio operativo. Detener escrituras de la aplicación, aplicar ambas migraciones, comprobar definición y permisos y levantar la versión compatible. `inventory.0006` depende de `inventory.0005` y `orders.0007`, y `orders.0007` depende de `orders.0006` y `menu.0002`.
   - **Recuperación.** Tras registrar ventas con varios movimientos por línea, la unicidad anterior ya no es aplicable. La recuperación ordinaria conserva los datos y corrige hacia adelante. Una restauración al respaldo previo recupera únicamente ese punto en el tiempo. Las ventas posteriores quedarían fuera y requieren cuantificar el intervalo, obtener aprobación y planificar conciliación antes de restaurar. Incorporar el procedimiento y un ensayo de restauración en el [manual de respaldos](../../operations/respaldos-y-restauracion.md) durante la implementación.
2. **`inventory.0006_package_sale_operation`:**
   - Actualizar `public.inventory_post_sale(...)` con `CREATE OR REPLACE FUNCTION`, conservando la firma. La función valida la pertenencia de `p_line` a `p_order` y la correspondencia con la línea incluida en una comanda. Obtiene el tipo y la composición desde las relaciones persistidas. `is_package_component` es una decisión de Python para construir la clave, sin autoridad sobre la validación en SQL.
   - Para una línea estándar, exigir `p_product` igual al producto de la línea y `p_quantity` igual a su cantidad. Consultar el movimiento previo por `p_line` y conservar el rechazo si ya existe para otro artículo o con datos distintos. Para una línea de paquete, exigir `p_product` en su `OrderItemComponent` y `p_quantity` igual a `quantity × quantity_per_unit`. Consultar el movimiento previo por `(p_line, p_item)`. En ambas ramas se conserva la comparación de intención e idempotencia y se verifica que, para una venta nueva, `p_item` sea el artículo activo, contable, en piezas y vinculado a `p_product`.
   - Calcular la multiplicación y las sumas con enteros anchos y cotejar la demanda con el stock y el rango admitido antes de llamar a la función con `p_quantity integer`. Un fallo de validación revierte la emisión entera y no deja movimientos ni revisiones parciales.
   - Conceder al `posrest_inventory_writer` solo las lecturas requeridas de las tablas de órdenes, componentes y menú. Declarar explícitamente `SECURITY DEFINER` y `SET search_path = pg_catalog`, usar nombres de tabla calificados y comprobar propietario, ACL (`EXECUTE` para la cuenta cotidiana y sin permisos para `PUBLIC`) y revocaciones de DML directo. Repetir la comprobación tras instalación limpia, actualización incremental, reejecución de `init-roles.sh` y `pg_restore`.
3. **Compatibilidad de claves de idempotencia (`apps/inventory/sales.py`):**
   - **Líneas estándar (`is_package_component=False`):** conservar exactamente la clave vigente `sale:{order_id}:{ticket_key}:{line_id}` para preservar 100 % de compatibilidad en reintentos sobre datos anteriores.
   - **Componentes de paquetes (`is_package_component=True`):** derivar `sale:{order_id}:{ticket_key}:{line_id}:{item_id}`, pasando como `p_product` el `component.product_id` (estándar vinculado).
   - `review_cancelled_sales` ya itera todos los movimientos `sale` de `reference_order_item_id__in=line_ids` ordenados por `pk`, generando automáticamente una `InventoryWasteReview` por cada componente contable descontado al cancelar una línea o una orden.
4. **Elegibilidad del vínculo 1:1 en Inventario:**
   - `MenuLinkForm` y `set_menu_product_link` aceptan exclusivamente `product.product_type == ProductType.STANDARD`.

## 3. Servicios, comportamiento de borradores y orden global de bloqueos

1. **En `apps/menu/services.py`:**
   - `save_package(*, actor, category_id, name, price, product_type, daily_description="", auto_reset_daily=False, components=(), sku="", product_id=None, expected_updated_at=None)`:
     - Exige `menu.manage_menu` y rol `Administrador` o `Gerente`; `product_type in {"combo", "daily_meal"}` (fijo en el alta).
     - Valida **entre 1 y 30 componentes estándar activos** (`1 <= quantity <= 50`, sin duplicados, sin auto-referencia y sin combos anidados; bebida opcional).
     - Si `auto_reset_daily=True`, asigna `active_service_date = localdate(now)` (y si `False`, `None`).
     - Bloquea `Product` (paquete si existe + componentes ordenados por PK con `FOR NO KEY UPDATE`) y luego `Category` involucradas ordenadas por PK, guardando `Product` + `MenuPackageItem` y auditando en la misma transacción.
   - `set_product_availability(..., is_available=True)` sobre un paquete con `auto_reset_daily=True` actualiza `active_service_date` para reactivarlo, incluso si `is_available` ya era `True`. El retorno sin cambios exige que también coincida la fecha. La fecha operativa y `occurred_at` se derivan del mismo `now` tras bloquear las filas.
2. **En `apps/orders/services.py` (`add_order_item`, `update_pending_item`, `emit_kitchen_ticket`):**
   - **Orden global de bloqueos.** `Order → OrderItem (PK) → Product (paquetes y componentes por PK) → Category (PK) → InventoryItem (PK) → InventoryBalance (FOR UPDATE al descontar)`. Reunir los IDs involucrados y bloquearlos en un único orden por tipo de fila. Al leer una composición antes de bloquear, releerla bajo bloqueo y responder `409` si cambió y exige repetir la operación con otro conjunto de IDs. Tomar la fecha operativa del instante de la operación tras bloquear. Usar ese mismo instante para los cambios y la auditoría.
   - **Captura (`add_order_item`):**
     - Aplica la regla compartida de elegibilidad del paquete y de cada componente publicado, incluida su disponibilidad y la actividad de su categoría.
     - Crea el `OrderItem` y sus filas `OrderItemComponent` congeladas en la misma transacción (o fusiona si `merge_draft=True` y la firma de componentes coincide), validando la demanda acumulada de todos los borradores de la orden contra `stock_by_product`.
   - **Borradores vigentes ante cambios posteriores del paquete (`emit_kitchen_ticket` y `update_pending_item`):**
     - Cambiar cantidad o nota del mismo producto conserva nombre, precio y desglose congelados. Separar una unidad para ponerle una nota copia el desglose íntegro a la línea nueva y reduce la cantidad de la original en la misma transacción. Conserva las posiciones y excluye la línea original del doble conteo de stock.
     - Sustituir el producto valida la oferta nueva, reemplaza el desglose de la línea en la misma transacción y deja cero componentes si el destino es estándar. La validación de demanda usa el resultado de la sustitución o separación e incluye las otras líneas borrador que consumen los mismos artículos.
     - La emisión vuelve a validar la elegibilidad del padre y de los componentes congelados, sin releer la composición publicada para esa línea. El stock se exige sobre la suma de las líneas de la comanda, incluidas líneas individuales y paquetes que compartan artículo. Si la vigencia, la disponibilidad o el stock fallan, devuelve `409` con la causa, sin sellar entradas ni descontar existencias. El mesero puede quitar la entrada afectada y recapturar la oferta vigente.
3. **Disponibilidad efectiva, umbral de stock bajo y refresco de catálogo en Servicio (`apps/orders/workspace.py` y `workspace.js`):**
   - Las consultas de Menú aplican en lote la regla de elegibilidad compartida a los productos, categorías y componentes. El catálogo precarga la composición y las categorías con un número acotado de consultas.
   - Una consulta por lote `stock_by_product` cubre productos estándar directos y todos los componentes de paquetes (cero N+1).
   - **Umbral de stock bajo en paquetes:**
     - **Agotado / Artículo inactivo:** si algún componente contable vinculado está inactivo o tiene `stock < comp.quantity`.
     - **Stock bajo:** se evalúa en las **unidades reales del artículo en almacén** (`0 < stock_componente <= min_stock_threshold` en al menos un componente contable), y la cifra mostrada al mesero se convierte a **paquetes completos vendibles**: `available_packages = min(int(stock_componente // comp.quantity))` → badge **`Stock bajo · Quedan {available_packages}`**.
   - **Refresco de cambios de menú en Servicio (`workspace.js`):**
     - `workspace_refresh.html` expone `data-catalog-version` calculado a partir del día local y una proyección ordenada de los IDs elegibles, su precio, estado, versiones de producto y categoría, y la composición ordenada con las versiones de los componentes y sus categorías. Limitar la proyección a los campos requeridos y obtenerla por lote sin consultas por tarjeta. Una permuta de categorías con igual conteo y misma versión máxima debe cambiar el valor, al igual que la pérdida de elegibilidad de un componente.
     - Si cambia la oferta del día, precio o composición mientras una estación está en la pestaña Productos, el sondeo muestra un aviso claro con botón **Actualizar productos** (o refresca la cuadrícula automáticamente si el operador no tiene búsqueda ni foco activo dentro del catálogo), preservando la orden seleccionada.

4. **Contrato de auditoría de paquetes (`apps/audit/contracts.py`):**
   - Conservar `product_created`, `product_updated` y `product_price_changed` para los cambios ya cubiertos. Añadir `package_components_changed` para una composición creada o modificada y `package_publication_changed` para cambios reales de política, fecha o disponibilidad diaria, incluida la reactivación con `is_available=True` que cambia la fecha. El vencimiento por lectura al pasar de día no escribe un evento de publicación.
   - Ambas acciones usan `entity_type="product"`, `entity_id` igual al PK del producto, `forbids_order_id=True`, `requires_all_metadata=True` y metadatos planos. Para composición, los estados son `None → configured` en el alta y `configured → configured` en cambios posteriores. Requiere `product_type: str`, `component_count: int` y `composition_revision: str` (ISO del `updated_at` de la composición). Toda edición de la composición incrementa su versión mediante `Product.updated_at`. El desglose operativo de cada venta permanece en `OrderItemComponent`.
   - Para publicación, los estados anterior y nuevo son `available` o `unavailable`, con `None` como estado anterior solo en el alta. Requiere `product_type: str` y `auto_reset_daily: bool`, con `previous_service_date: str` y `service_date: str` opcionales en ISO cuando exista fecha. Un cambio real de fecha se audita aunque el estado siga en `available`. Las transiciones usan el instante de la operación y la bitácora se escribe en la misma transacción. Un fallo de validación de auditoría revierte el guardado.

## 4. Interfaz operativa

- **Gestión de Menú (`/menu/manage/`):**
  - Acciones claras: **Nueva categoría**, **Nuevo producto**, **Nuevo paquete / combo** y **Comida del día**.
  - En el formulario de paquete / Comida del día: casilla **"Restablecer automáticamente (vence al cambiar de día)"**, tabla dinámica de componentes (`1..30` filas, cantidad por componente y orden) con respaldo completo sin JavaScript, y resumen opcional.
  - En el listado: badge **`Comida del día`** / **`Paquete`**, estado **`Vencido · Activar para hoy`** cuando `auto_reset_daily=True` y `active_service_date < hoy`, lista de componentes y aviso si algún componente está inactivo.
- **Área de Servicio (`/orders/tables/?tab=products`) y Comandas:**
  - Badge **`Comida del día`** / **`Paquete`** (más badge de stock si algún componente es contable), conservando 5 tarjetas a 1280 px, 6 a 1440 px y buena lectura a 390 px.
  - En el panel lateral de la orden y en la comanda impresa: mostrar cada `OrderItemComponent` debajo del nombre del paquete/Comida del día.

## 5. Verificación obligatoria

- Pruebas en PostgreSQL 17.12:
  - Verificar las restricciones SQL de `Product`, `MenuPackageItem` y `OrderItemComponent`. Probar en el servicio la validación de los tipos de producto y la composición mínima. Con la cuenta cotidiana, comprobar que una inserción, actualización o eliminación directa de un componente emitido es rechazada, y que se pueden editar y retirar borradores.
  - Creación de paquete y Comida del día desde **1 solo platillo** (con y sin bebida) y verificación de vencimiento automático al avanzar al día operativo siguiente cuando `auto_reset_daily=True` (vs. permanencia cuando `auto_reset_daily=False`), además de reactivación para hoy.
  - Descuento automático de inventario al emitir comanda de un paquete con 1 o varios componentes contables y suma combinada con líneas individuales (ej. `1× Refresco` + `1× Comida del día` con `1× Refresco` vs. 1 pieza en stock → `409` sin cambios).
  - Competencia concurrente con conexiones independientes (dos meseros por la última unidad de una bebida contable entre producto individual y Comida del día → 1 éxito, 1 `409`, stock final `0`).
  - **Compatibilidad de reintentos:** probar reintento de emisión de una venta estándar registrada con la clave previa (`sale:{order_id}:{ticket_key}:{line_id}`) y reintento de emisión de paquete con múltiples componentes contables; probar cancelación y generación de `InventoryWasteReview` + resolución con PIN por componente.
  - Capturar dos unidades de un paquete, editar su composición publicada y separar una unidad con nota. Verificar desglose congelado en ambas líneas, comanda y movimientos por componente con las cantidades exactas. Cubrir sustituciones paquete → estándar y estándar → paquete y cambios solo de cantidad o nota.
  - Para una categoría desactivada, un componente no disponible y un cambio de día, comprobar coherencia entre catálogo, captura y emisión de un borrador, con `409` y sin movimientos, sellado ni eventos de emisión cuando corresponda. Verificar que reactivar un paquete existente con `is_available=True` renueva la fecha y genera un único evento.
  - Probar `inventory_post_sale` con el rol cotidiano. Reintento estándar válido conserva su movimiento. Un segundo artículo de una línea estándar o un producto ajeno al desglose de un paquete se rechaza sin modificar kardex ni saldo. Verificar también los límites de cantidad y la atomicidad si falla el segundo componente de una comanda.
  - Verificar el umbral de stock en piezas y su traducción a paquetes vendibles. Probar que el sondeo detecta una permuta de categorías con igual conteo y versión máxima, además de cambios de precio, composición y disponibilidad de un componente. Conservar búsqueda, foco y orden seleccionada.
  - Probar los contratos de auditoría de composición y publicación con metadatos válidos, rechazo de campos ajenos y rollback del catálogo ante fallo de auditoría.
  - Instalación limpia, actualización incremental desde `develop`, reejecución de `init-roles.sh` y ensayo `pg_dump` / `pg_restore` con roles separados (`migrator` / `app`), verificando `OWNER TO posrest_inventory_writer`, ACL, triggers y restricción `inventory_unique_sale_line_item`.
  - Conteo acotado de consultas (`CaptureQueriesContext`), rollback por fallo de auditoría y pruebas visuales en Edge (1440, 1280 y 390 px, tráfico externo bloqueado, con y sin JS).
- Registrar evidencia en `docs/reports/refinamiento-p2/verificacion-paquetes-comida-del-dia.md` y actualizar el apartado de recuperación en `docs/operations/respaldos-y-restauracion.md`.
