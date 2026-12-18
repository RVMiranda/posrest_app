# Plan de módulo — Catálogo de inventario, entradas, mermas y kardex (PR 1)

- **Fecha:** 17 de diciembre de 2026
- **Fase:** [Fase 5 — Inventario](../fase-5-inventario.md) (PR 1 de 2)
- **Rama propuesta:** `feat/inventory-catalog-movements` desde `develop`
- **Dependencias técnicas:** `apps/accounts`, `apps/audit`, `apps/menu` (solo lectura/FK opcional), `infra/postgres/init-roles.sh`
- **Estado de requisitos:** Aprobados por el PM (`Supplier` en catálogo propio, tipos/unidades confirmados y PIN operativo + motivo obligatorio en mermas y ajustes negativos). Ver [ADR-0005](../../adr/0005-inventario-kardex-y-acoplamiento.md) y [requisitos de inventario](../../requirements/inventario.md).

## 1. Objetivo

Crear la aplicación `backend/apps/inventory` de forma independiente de `apps/orders`, entregando el catálogo de almacén, la gestión de proveedores, el registro idempotente y auditado de **entradas**, **mermas** y **ajustes**, el kardex inmutable protegido en PostgreSQL y las alertas visuales de **Stock bajo** y **Agotado**.

## 2. Modelo de datos y restricciones en PostgreSQL 17

Aplicar el [contrato de datos](contrato-datos-e-integridad.md). El esquema base se crea en PR 1. PR 2 agrega las revisiones y habilita la gestión y el consumo del vínculo con Menú.

| Entidad | Datos y reglas |
| --- | --- |
| `Supplier` | Nombre de hasta 120 caracteres, contacto opcional de hasta 200, estado y fechas. Normalizar espacios externos, prohibir blancos y garantizar unicidad por nombre sin distinción de mayúsculas. |
| `InventoryItem` | Código de hasta 40 caracteres normalizado y único sin distinción de mayúsculas, nombre, tipo, unidad, FK opcional `supplier` con `PROTECT`, costo vigente, umbral, estado y fechas. `menu_product` es una FK única opcional con `PROTECT`. Se reserva en PR 1. |
| `InventoryBalance` | Una fila por artículo, identificada por su FK. Guarda el saldo materializado y una revisión que aumenta con cada movimiento. Las altas arrancan con saldo cero y las existencias iniciales se registran como entrada. |
| `InventoryMovement` | Una fila por aplicación de stock. Conserva artículo, tipo, delta, saldos anterior y posterior, costo histórico, actor, instante, motivo y nota cuando corresponda. Almacena la identidad de la intención e identificadores de orden solo en movimientos de venta. Las reversiones referencian la venta de origen. |

Usar `default_permissions = ()` en los cuatro modelos. Declarar permisos explícitos en `InventoryItem.Meta`. Mantener los índices del kardex por artículo e historial general. Aplicar restricciones de signos, escala y referencias definidas en el contrato desde PR 1, aunque todavía no se creen ventas ni reversiones.

## 3. Permisos, auditoría y servicios

### 3.1 Matriz de permisos y PIN

- Administrador y Gerente requieren rol activo y permiso explícito. `view_inventory` habilita inventario y kardex, `manage_inventory` habilita catálogo, proveedores y entradas, y `record_waste` habilita mermas y ajustes. El Mesero carece de acceso al panel, costos y mutaciones manuales, incluso con permisos directos residuales.
- `sync_roles` registra los permisos por `("inventory", "inventoryitem", codename)` después de `migrate` y `post_migrate`. Django Admin usa `ReadOnlyAdminMixin` y el acceso vigente exclusivo de Administrador.
- Completar el [traslado del contador de PIN](contrato-datos-e-integridad.md#traslado-del-verificador-y-contador-de-pin) en la misma entrega. Mermas y ajustes negativos usan el verificador compartido y conservan las protecciones de argumentos, POST y logs.

### 3.2 Contrato de auditoría

Registrar las altas, ediciones reales, bajas y reactivaciones de proveedor y artículo, más entradas, mermas y ajustes mediante la [matriz de auditoría](contrato-datos-e-integridad.md#contrato-de-auditoría). La aplicación guarda el evento en la misma transacción e instante de la operación. El log de éxito se emite al confirmar la transacción.

### 3.3 Servicios transaccionales

- Crear y editar catálogo validando datos y permisos. Usar `expected_updated_at` en ediciones y transiciones de estado. Resolver duplicados por la restricción concreta y traducir un choque de versión a `409`.
- Entradas y mermas expresan cantidades positivas en su formulario. La operación de stock aplica el signo según el tipo. La entrada puede actualizar el costo vigente y guardar el costo aplicado. El formulario de merma pide motivo cerrado y PIN propio.
- El ajuste presenta saldo y revisión, recibe una cantidad objetivo y exige motivo. Antes de la transacción, clasifica el signo sobre la revisión presentada y verifica PIN si corresponde. Dentro de la transacción recupera primero un resultado existente para la intención y, para una operación nueva, exige esa misma revisión bajo bloqueo. Si cambió, devuelve `409` y pide una nueva confirmación. Rechaza el delta cero después de la comprobación de reintento. Un reintento de ajuste negativo conserva la exigencia de PIN del movimiento original.
- El rol cotidiano aplica movimientos mediante la operación controlada de PostgreSQL. La transacción de aplicación incluye la auditoría. Los reintentos idénticos devuelven el movimiento previo y no repiten el efecto ni el evento. La identidad y los parámetros que se comparan están fijados en el contrato.

## 4. Interfaz operativa (`/inventory/`)

Siguiendo `app.css` y la escala `--space-*` del Refinamiento P1:
- **Enlace en `accounts/dashboard.html`** para `Administrador` y `Gerente`: **Inventario**.
- **`GET /inventory/`:** tablero de existencias con filtros por búsqueda de código/nombre, tipo, proveedor y estado de stock (`Todos`, `Stock bajo`, `Agotado`, `Inactivos`), resumen superior de contadores (*Artículos activos*, *Stock bajo*, *Agotados*) y badges de alto contraste WCAG AA (`En existencia`, `Stock bajo`, `Agotado`).
- **Acciones por artículo:** **Registrar entrada**, **Registrar merma**, **Ajuste**, **Kardex** y **Editar** (dentro de `.table-actions`), más gestión de proveedores (`/inventory/suppliers/`).
- **`GET /inventory/items/<id>/movements/`:** kardex paginado con fecha en `America/Mexico_City`, tipo de movimiento, delta, saldo resultante, costo congelado, actor y motivo.
- Paginar tablero y kardex con orden estable. Cargar proveedor y actor en lote mediante `select_related` donde se usan y agregar los contadores en la base. Conservar filtros en enlaces y errores de conflicto en formularios HTML. Operar con recursos locales y con JavaScript desactivado.

## 5. Pruebas y verificación obligatoria (PR 1)

- Instalación limpia y migración incremental desde `5f4ab6a` con el rol migrador, `migrate`, `sync_roles` y el rol cotidiano real. Verificar que conserva un bloqueo de PIN vigente y que intentos alternados entre módulos cuentan para el mismo límite. Cubrir la persistencia del intento fallido ante rollback posterior y las pruebas existentes de Órdenes.
- Probar con PostgreSQL 17 cotas, escala de entrada, `NaN`, signos, unidades enteras, saldos cero de alta, unicidad normalizada, nulabilidad y referencias. Probar escrituras directas contra saldo y kardex, incluyendo `INSERT`, `UPDATE`, `DELETE` y `TRUNCATE` según el rol. Verificar permisos efectivos después de reejecutar `init-roles.sh` y restaurar.
- Con conexiones independientes, probar alta simultánea de código repetido, mermas concurrentes y ajuste cuya revisión cambió por una entrada. Comprobar reintentos idénticos y distintos, ajuste repetido con delta actual cero y rollback conjunto al fallar la auditoría.
- Probar roles con permisos residuales y verificar el costo exclusivamente en las rutas autorizadas. Medir consultas con volúmenes distintos de artículos y movimientos.
- Ejecutar `manage.py check`, `makemigrations --check --dry-run`, suite Django sobre PostgreSQL 17, `ruff check backend infra/postgres` y `manage.py check --deploy`. Revisar 1440, 1280 y 390 px con teclado, sin recursos externos y con JavaScript desactivado.
