# Plan Fase 5 — Inventario (`apps/inventory`)

- **Fecha:** 17 de diciembre de 2026
- **Estado:** Reglas núcleo aprobadas por el PM y planes ajustados tras la auditoría. PR 1 inicia desde `develop` después de integrar la documentación.
- **Depende de:** [Fase 1](fase-1-fundamentos.md), [Fase 2 — Auditoría](fase-2-auditoria.md), [Fase 3 — Catálogos](fase-3-catalogos.md), [Fase 4 — Órdenes y cobros](fase-4-ordenes-y-cobros.md) y [Refinamiento Prioridad 1](refinamiento-p1.md).
- **Requisitos:** [Inventario](../requirements/inventario.md) · [Órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md) · [Roles e integridad](../requirements/roles-e-integridad.md).
- **Reportes:** [Fase 5](../reports/fase-5/README.md).

## 1. Objetivo

Incorporar el módulo `backend/apps/inventory` dentro del monolito modular para gestionar artículos de almacén (código, nombre, tipo, proveedor, costo unitario, existencias y umbral mínimo), registrar entradas, mermas y ajustes en un kardex inmutable en PostgreSQL 17, y conectar los **productos contables** con `apps/menu` y `apps/orders` para descontar existencias automáticamente, alertar stock bajo e impedir ventas sin existencia.

## 2. Reglas transversales

El [contrato de datos e integridad](fase-5/contrato-datos-e-integridad.md) define las relaciones, restricciones, permisos de base, migración de PIN y matriz de auditoría comunes.

1. **Dependencias acíclicas.** Inventario depende de Cuentas, Auditoría y Menú. Órdenes consume Inventario. La transferencia del modelo de intentos usa dependencias históricas de migración y conserva una única tabla.
2. **Normalización y saldo.** Proveedor, artículo, proyección de saldo, movimiento y revisión tienen identidades y responsabilidades propias. El kardex conserva instantáneas históricas y la única proyección de stock se actualiza junto al movimiento mediante una operación controlada en PostgreSQL.
3. **Concurrencia.** Bloquear las filas por etapas y en orden de PK dentro de cada conjunto. La emisión valida existencias agrupadas por artículo y registra un descuento por línea. Cada revisión y reversión se vinculan a una venta de origen.
4. **Autorización y auditoría.** Validar rol y permiso en servidor. Mermas, ajustes negativos y resoluciones exigen PIN propio compartido. La resolución operativa pertenece a Administrador y Gerente autorizados. Los eventos se confirman en la misma transacción e instante que su operación.
5. **Exactitud e idempotencia.** Validar escalas, cotas finitas y signos, y conservar el resultado de una intención idéntica. La comparación de existencias usa decimales y cantidades enteras para piezas.
6. **Operación local.** Django Templates con estilos propios, scripts locales y formularios HTML completos.

## 3. Entregas secuenciales

| Orden | Plan detallado | Rama desde `develop` | Alcance | Prerrequisitos |
| --- | --- | --- | --- | --- |
| 1 | [Catálogo de almacén, entradas, mermas y kardex](fase-5/feature-inventory-catalogo-y-movimientos.md) | `feat/inventory-catalog-movements` | App `apps/inventory`, catálogo `Supplier`, `InventoryItem`, `InventoryMovement` inmutable, verificación de PIN compartida para mermas/ajustes con motivo, permisos en `sync_roles`, acciones en `apps/audit/contracts.py`, panel `/inventory/` con alertas de stock bajo/agotado y pruebas en PostgreSQL. | Merge de esta documentación en `develop`. |
| 2 | [Integración con Menú y Órdenes (descuento, existencias y verificación de mermas)](fase-5/feature-inventory-integracion-ordenes.md) | `feat/inventory-orders-integration` | Habilitación del vínculo 1:1 `InventoryItem.menu_product` reservado en PR 1, descuento atómico al emitir comanda, bloqueo HTTP `409` por falta de existencia, registro de merma en verificación (`InventoryWasteReview`) al cancelar con bandeja gerencial (confirmar merma vs. regresar a stock con PIN), badges **Stock bajo** / **Agotado** en Servicio y pruebas de concurrencia. | PR 1 integrado en `develop`. |

## 4. Criterios de cierre de Fase 5

- Verificar en PostgreSQL 17.12: protección append-only de `inventory_inventorymovement` (incluyendo reejecución de `infra/postgres/init-roles.sh`), `CheckConstraint(stock_quantity >= 0)`, alta concurrente de código duplicado, competencia concurrente de dos meseros por la última unidad disponible, idempotencia de movimientos y rollback conjunto de stock + kardex + auditoría.
- Comprobar instalación limpia, migración desde Refinamiento P1 y restauración aislada con roles separados. Verificar contador de PIN conservado, propietarios y ACL efectivos, coherencia entre saldo y kardex y que la restauración admite la siguiente migración.
- Ejecutar `ruff check backend infra/postgres`, `manage.py check`, `manage.py check --deploy`, `makemigrations --check --dry-run` y CI en GitHub.
- Validar vistas en navegador (escritorio 1440/1280 px y móvil 390 px, sin Internet y sin JavaScript) y registrar reportes en [docs/reports/fase-5/](../reports/fase-5/README.md).

## 5. Riesgos y preguntas pendientes

- **Riesgo de sobreventa o bloqueos largos:** mitigado con transacciones cortas, bloqueos ordenados por PK y restricción `stock_quantity >= 0` en PostgreSQL.
- **Riesgo de desalineación operativa si el restaurante no captura existencias iniciales de un producto contable:** el control aplica a productos vinculados a un artículo de tipo `countable`. Una baja conserva el vínculo y bloquea la venta. Los platillos sin vínculo siguen las reglas de Menú.
- **Puntos no bloqueantes y evolución futura:** ver [requisitos de inventario](../requirements/inventario.md#3-puntos-no-bloqueantes--evolución-posterior).
