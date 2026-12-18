# ADR-0005: Inventario con kardex inmutable, vínculo 1:1 y dependencias acíclicas

- **Fecha:** 2026-12-17
- **Estado:** Aprobado (2026-12-17)

## Problema

El cliente solicitó incorporar una fase intermedia de **Inventario** antes de congelar la siguiente entrega mayor. El módulo debe controlar entradas de almacén, mermas, existencias actuales, alertas de stock bajo y **descuento automático de productos contables**, evitando vender productos sin existencia.

Integrar inventario en un monolito modular que ya contiene `accounts`, `audit`, `tables`, `menu` y `orders` presenta tres riesgos críticos si no se fija una frontera clara desde el inicio:
1. **Acoplamiento circular** entre `menu`, `orders` e `inventory`.
2. **Condiciones de carrera y sobreventa** cuando dos estaciones venden simultáneamente la última unidad disponible.
3. **Inconsistencia o manipulación silenciosa** del almacén si se permite sobrescribir existencias directamente sin historial verificable.

## Alternativas consideradas

1. **Opción A — Agregar campos de stock directamente en `menu.Product`:**
   - *Ventajas:* pocos modelos y consultas inmediatas desde el menú.
   - *Desventajas:* mezcla el catálogo comercial (platillos preparados sin control de almacén, precio de venta) con el almacén (insumos, materias primas, suministros, proveedor, costo unitario, mermas y entradas); dificulta separar permisos y futuras recetas.
2. **Opción B — App dedicada `apps/inventory` con stock materializado + kardex inmutable (`InventoryMovement`) y vínculo opcional 1:1 hacia `menu.Product` (recomendada):**
   - *Ventajas:* mantiene `menu` limpio e independiente; soporta tanto **productos contables vinculados al menú** como **insumos/suministros no vendibles directamente**; protege el saldo en PostgreSQL con `CheckConstraint(stock_quantity >= 0)` y bloqueos ordenados; deja trazabilidad total de cada entrada, merma, venta y ajuste.
   - *Desventajas:* requiere una nueva app y dos entregas secuenciales (catálogo/kardex primero, integración con `orders` después).
3. **Opción C — Motor completo de recetas / explosión de materiales (BOM) desde el primer día:**
   - *Ventajas:* descuenta ingredientes compuestos por cada platillo preparado.
   - *Desventajas:* alta complejidad de captura y mantenimiento para un equipo de 3 desarrolladores antes de validar recetas reales y unidades de conversión con el cliente; riesgo de sobreingeniería.

## Decisión

Adoptar la **Opción B**:

El [contrato de datos e integridad](../plans/fase-5/contrato-datos-e-integridad.md) detalla el esquema y las verificaciones.

1. **Dependencias del código.** Inventario consume Cuentas, Auditoría y Menú. Órdenes consume Inventario. Las ventas guardan los identificadores externos de orden y línea sin FK a Órdenes. La transferencia de estado del contador de PIN usa una dependencia histórica explícita entre migraciones.
2. **Saldo y kardex.** `InventoryBalance` es la única proyección de existencias, identificada por la FK de artículo. El rol cotidiano opera mediante una escritura controlada en PostgreSQL que mantiene juntas la proyección y el kardex. El servicio une la auditoría a la misma transacción e instante.
3. **Bloqueos.** Tomar conjuntos de filas por etapas y orden de PK, incluida la modificación del vínculo. Conciliar los bloqueos de la revisión y de sus escrituras con los de Órdenes y las FKs. Probar competencia real en PostgreSQL.
4. **Vínculo y descuento.** La FK única desde Inventario se reserva en PR 1 y se habilita en PR 2. El tipo contable y la unidad pieza habilitan el vínculo. La captura orienta y la emisión decide la disponibilidad con la suma de líneas bajo bloqueo. Cada línea sellada puede descontar una vez.
5. **Cancelaciones y revisión.** La revisión y la reversión derivan de la venta histórica. Solo el Gerente activo autorizado resuelve con su PIN. Confirmar merma conserva el descuento y reingresar restaura unidades del artículo original.
6. **PIN compartido.** Cuentas adopta el estado del modelo y reutiliza la tabla física de Órdenes. Se mantiene un contador por operador, con protección de datos y persistencia del intento fallido fuera de la transacción de negocio.

## Justificación

- Aprovecha las capacidades transaccionales nativas de PostgreSQL 17 y los patrones ya probados en `apps/audit` y `apps/orders` (bloqueos ordenados, `CheckConstraint`, idempotencia, `sync_roles` por tupla y Django Admin de solo lectura).
- Evita sobreingeniería (no introduce colas de eventos, microservicios ni BOM prematuro) y permite entregar valor verificable en dos PRs pequeños.

## Consecuencias

- **Impactos positivos:** validación de existencias bajo bloqueo, historial contable auditable de almacén y bajo acoplamiento entre módulos.
- **Compromisos:** el descuento inicial cubre productos contables 1:1; platillos compuestos que requieran descuento por receta quedarán para una extensión posterior sobre el mismo `InventoryItem` e `InventoryMovement`.
- **Decisiones derivadas pendientes:** únicamente evaluar en una fase posterior si el cliente requerirá gestión de recetas/insumos compuestos ([requisitos de inventario](../requirements/inventario.md)). La visibilidad de la cifra exacta `"Quedan N"` para el Mesero en stock bajo quedó confirmada para PR 2 (ajustable según retroalimentación del cliente).
