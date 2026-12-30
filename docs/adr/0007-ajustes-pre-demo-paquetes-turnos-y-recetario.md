# ADR-0007: Ajustes pre-demostración — Paquetes y Comida del día con descuento de inventario, turnos de meseros y cierre de Recetario para Mesero

- **Fecha:** 2026-12-28 (actualizado 2026-12-30)
- **Estado:** Aprobado por el PM (2026-12-30, tras auditoría técnica de planes)

## Problema

Antes de la demostración deben incorporarse cuatro ajustes confirmados con el cliente sobre `develop` (`fd0391e`, Fases 1–6 completas, 156 pruebas aprobadas) **sin romper ningún flujo existente** (comandas, cobros mixtos, inventario protegido ni recetario):

1. Retirar por completo el acceso del rol `Mesero` al módulo de Recetario (`apps/recipes`).
2. Corregir redacción y maquetación del comprobante de pago (`Comprobante de pago`, `Mesa` alineada en la misma fila que `Orden`, y ajuste tipográfico/de columnas sin cortes ni desbordes en 58 mm y 80 mm).
3. Permitir a `Administrador` y `Gerente` registrar los meseros activos del día separados por turno (`Matutino` y `Vespertino`), con número identificador y nombre editables, exigiendo elegir quién atiende cada orden, transfiriendo el acceso operativo cuando se reasigna en cuenta abierta y serializando los guardados concurrentes de turno.
4. Incorporar **Comida del día** y **paquetes / combos** (desde 1 solo platillo, bebida opcional, con opción por paquete **"Restablecer automáticamente"** cada día operativo) en `apps/menu` a precio diferenciado, congelando su desglose estructurado en cada entrada y aplicando **descuento automático de inventario** sobre sus componentes contables.

## Alternativas consideradas

1. **Turnos diarios de meseros y transferencia de acceso:**
   - *Opción A (descartada):* Asignación solo informativa manteniendo `opened_by` como único dueño operativo y bloqueando solo los perfiles de mesero al guardar turnos. En cambio de turno el mesero reasignado no podría operar la cuenta y dos guardados simultáneos del mismo turno podrían mezclar listas.
   - *Opción B (seleccionada):* Cabecera única `DailyShift(service_date, shift)` con bloqueo `select_for_update` y versión `updated_at` (`409` en conflicto) + miembros `DailyShiftMember` + catálogo `ServiceWaiter`. En `Order`, conservar `opened_by` inmutable para auditoría y fijar `Order.assigned_operator` al abrir o reasignar a partir de la cuenta activa de Mesero vinculada al perfil. Las órdenes históricas sin asignación y las asignaciones a un perfil sin vínculo usan `opened_by` como respaldo. Una edición posterior del vínculo conserva la titularidad registrada. El PIN siempre corresponde al usuario autenticado.
2. **Paquetes, Comida del día, vigencia diaria y descuento de inventario:**
   - *Opción A (descartada):* Desglose solo en texto `CharField(255)` y clave de venta modificada para todas las líneas de Inventario. Truncaría paquetes grandes, no distinguiría nombres duplicados y rompería compatibilidad de reintentos con ventas estándar previas.
   - *Opción B (seleccionada):* Extender `menu.Product` con `product_type` (`standard`, `combo`, `daily_meal`), `auto_reset_daily` (**"Restablecer automáticamente"**) y `active_service_date` (fecha operativa en `America/Mexico_City`), más `MenuPackageItem` (`1..30` componentes estándar). En `orders`, persistir `OrderItemComponent` (tabla hija estructurada con `FK PROTECT` a `menu.Product`) como única fuente de verdad para comanda, fusión de borradores y demanda de Inventario. En `inventory`, ampliar la unicidad de venta a `(reference_order_item_id, item_id)` y conservar la clave determinista previa para líneas estándar, usando la clave por artículo solo para componentes de paquetes.

## Decisión

1. **Retiro de Recetario al Mesero (actualiza el criterio de acceso de [ADR-0006](0006-recetario-desacoplado-de-inventario.md)):** revocar `recipes.view_recipe` del rol `Mesero` en `sync_roles` (incluido en el paso de despliegue) y restringir `can_view_recipes` en servidor exclusivamente a `Administrador` y `Gerente` activos con el permiso, bloqueando incluso sesiones ya abiertas.
2. **Comprobante de pago:** aislar los ajustes de CSS en una clase exclusiva del comprobante (`.ticket-receipt`) para no alterar la comanda de cocina; mostrar `"Comprobante de pago"`, `Orden #N` y `Mesa ...` en la misma fila y dimensionar columnas evitando cortes y desbordes en 58 mm y 80 mm incluso en valores límite. Sin migraciones.
3. **Turnos diarios de meseros en `apps/accounts` y operación transferible en `apps/orders`:** adoptar la Opción B. La apertura operativa exige un mesero activo en turno del día; la reasignación en cuenta abierta (solo `Administrador` y `Gerente`) exige un mesero activo en turno del día, transfiere el acceso operativo de mesa, comandas, cobros y comprobantes a su cuenta vinculada (manteniendo `opened_by` para auditoría) y audita fecha, turno y los meseros y operadores anterior y nuevo. La regla se aplica en el servicio a toda orden nueva y la base verifica la coherencia del conjunto de campos de asignación.
4. **Paquetes y Comida del día en `apps/menu` + desglose estructurado en `apps/orders` + descuento en `apps/inventory`:** adoptar la Opción B:
   - Cada paquete (`combo` o `daily_meal`) admite desde **1 hasta 30 componentes estándar** (bebida opcional) y cuenta con la opción **"Restablecer automáticamente"** (`auto_reset_daily`): si está activa, vence automáticamente al cambiar el día operativo (`America/Mexico_City`) comparando `active_service_date == localdate(now)` sin cron externo; si está desactivada, permanece vigente hasta edición o desactivación manual.
   - `OrderItemComponent` congela ID, nombre, cantidad por unidad y posición. Cambiar cantidad o nota preserva el desglose, separar una unidad con nota lo copia y sustituir el producto lo reemplaza en la misma transacción. El desglose emitido queda protegido en PostgreSQL. Catálogo, captura y emisión comparten las reglas de vigencia y disponibilidad para el padre y sus componentes, con el stock comprobado sobre el desglose correspondiente.
   - `InventoryMovement` amplía su restricción parcial a `(reference_order_item_id, item_id)`. `public.inventory_post_sale(...)` valida el vínculo con la línea emitida y mantiene la búsqueda y la clave vigente por línea para productos estándar. Para paquetes, valida el componente congelado y consulta por línea y artículo con una clave que incluye `:item_id`. Conserva propietario, `SECURITY DEFINER`, `search_path` y ACL. Al cancelar, se abre una revisión por cada movimiento de venta descontado.
   - El umbral de stock bajo se evalúa en unidades del artículo en almacén y se traduce a paquetes completos vendibles en el badge de Servicio; el sondeo de Servicio incorpora una versión del catálogo que incluye categorías, componentes y día operativo. La composición y publicación se registran mediante contratos de auditoría explícitos.

## Justificación

- Fija las invariantes de concurrencia, permisos, compatibilidad de reintentos y vigencia diaria que deben comprobarse al implementar cada PR.
- Mantiene intacto el grafo acíclico (`orders → inventory/menu/tables/audit/accounts`, `inventory → menu/audit/accounts`, `recipes → menu/audit/accounts`) y evita trabajos programados frágiles para la caducidad diaria.

## Consecuencias

- **Impactos positivos:** transferencia real de mesas entre turnos, historial inmutable de composición de paquetes sin truncamientos, caducidad diaria opcional 100 % determinista y control completo de stock en productos contables incluidos en combos.
- **Recuperación.** Tras registrar líneas de paquete con múltiples ventas, `inventory_unique_sale_line_item` requiere correcciones hacia adelante. Restaurar el respaldo anterior recupera ese punto en el tiempo y deja fuera operaciones posteriores. El procedimiento y las pruebas con roles separados, reejecución de `init-roles.sh` y restauración se detallan en el [plan del PR 4](../plans/refinamiento-p2/feature-menu-paquetes-comida-del-dia.md) y se incorporarán al manual operativo durante ese PR.
