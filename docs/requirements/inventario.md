# Requisitos operativos — Inventario (`apps/inventory`)

- **Fecha:** 17 de diciembre de 2026
- **Estado:** Reglas núcleo aprobadas por el PM el 17 de diciembre de 2026; implementación en dos entregas según el [plan](../plans/fase-5-inventario.md).
- **Referencias:** [ADR-0005](../adr/0005-inventario-kardex-y-acoplamiento.md) · [Plan de Fase 5](../plans/fase-5-inventario.md) · [Órdenes, comandas y cobro](ordenes-y-comandas.md) · [Roles e integridad](roles-e-integridad.md).

## 1. Requisitos y reglas confirmadas

1. **Datos mínimos por producto de inventario:**
   - **Código identificador** (único, sin distinción de mayúsculas/minúsculas).
   - **Nombre de producto**.
   - **Tipo:** catálogo inicial aprobado (`countable` = Producto contable, `ingredient` = Insumo, `supply` = Suministro).
   - **Unidad de medida:** catálogo inicial aprobado (`piece` = Pieza, `kg`, `g`, `l`, `ml`, `pack` = Paquete), exigiendo enteros exactos en `piece` y hasta 3 decimales en peso/volumen.
   - **Proveedor:** gestionado mediante catálogo ligero propio (`Supplier`, nombre único sin distinción de mayúsculas/minúsculas y datos de contacto opcionales).
   - **Precio unitario** (costo unitario de adquisición/almacén, independiente del precio de venta del menú).
   - **Cantidad en almacén** (existencia vigente, nunca negativa).
   - **Umbral de stock mínimo** y alertas visuales de **Stock bajo** y **Sin existencia / Agotado**.
   - **Movimientos de entrada, merma y ajuste** en kardex inmutable.
2. **Seguridad en mermas y ajustes negativos:**
   - Toda merma o ajuste negativo exige **motivo de catálogo obligatorio** y **PIN operativo** del usuario autenticado (con protección anti fuerza bruta y auditoría transaccional).
3. **Descuento de productos contables y prevención de sobreventa:**
   - Los artículos marcados como contables y vinculados 1:1 a un producto del menú descuentan existencias automáticamente **al emitir comanda** (`emit_kitchen_ticket`), con validación anticipada al capturar borradores.
   - El sistema valida el total de unidades por artículo en cada comanda y evita el descuento duplicado por línea. Los vínculos a artículos inactivos bloquean la emisión hasta que se resuelva la indisponibilidad.
4. **Cancelaciones en estado de verificación gerencial:**
   - Cuando se cancela una entrada enviada o una orden que ya descontó unidades de un producto contable, se conserva el **motivo indicado** y esas unidades se registran como **merma en estado de verificación** (`pending_review`), sin regresar automáticamente al stock.
   - El **Administrador** o **Gerente** activo y autorizado resuelve con su **PIN operativo** si el registro se **confirma como merma** (sin reingreso) o si **regresa como stock** al almacén (`sale_reversal`). Cada revisión se refiere al descuento original; una comanda anterior a la integración solo genera revisión si existe ese descuento en el kardex.

## 2. Integración esperada con los módulos existentes

| Módulo existente | Relación con `apps/inventory` |
| --- | --- |
| `apps/accounts` | Control de acceso mediante permisos granulares sincronizados por `sync_roles` (`Administrador` y `Gerente` gestionan inventario y revisan/resuelven mermas en verificación; `Mesero` solo ve disponibilidad/agotado en Servicio sin acceder a costos ni ajustes) y servicio compartido de verificación de PIN operativo. |
| `apps/audit` | Cada alta, edición, baja, entrada de almacén, merma, ajuste, descuento por comanda, registro de merma por verificar y resolución gerencial genera un `AuditEvent` en la misma transacción e instante operativo (`America/Mexico_City`). |
| `apps/menu` | Vínculo opcional 1:1 desde `InventoryItem.menu_product` hacia `menu.Product` para productos contables. `apps/menu` no importa `apps/inventory`. |
| `apps/orders` | Valida existencia al capturar, descuenta existencias al emitir comanda dentro de la misma transacción con bloqueo ordenado en PostgreSQL, registra merma en verificación al cancelar productos contables ya descontados y muestra badges de **Stock bajo** y **Agotado** en la pestaña Productos de Servicio. |

## 3. Puntos no bloqueantes / evolución posterior

| # | Tema | Estado y criterio provisional |
| --- | --- | --- |
| 1 | **Visibilidad del conteo exacto para Mesero en Servicio** | **Confirmado provisionalmente por el PM (18 de diciembre de 2026).** En PR 2 mostrar badge **Agotado** (botón deshabilitado) y **Stock bajo · Quedan N** cuando `0 < stock <= mínimo`; se ajustará posteriormente solo si el cliente solicita ocultar la cifra exacta. |
| 2 | **Recetas / insumos compuestos (BOM)** | **Diferido a fase posterior.** Fase 5 cubre productos contables 1:1 e inventario manual de insumos/suministros; el descuento por recetas se diseñará solo si el cliente estandariza porciones. |
