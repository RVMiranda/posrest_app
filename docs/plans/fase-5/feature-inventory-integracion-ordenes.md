# Plan de módulo — Integración de inventario con Menú y Órdenes (PR 2)

- **Fecha:** 17 de diciembre de 2026
- **Fase:** [Fase 5 — Inventario](../fase-5-inventario.md) (PR 2 de 2)
- **Rama propuesta:** `feat/inventory-orders-integration` desde `develop` (después de integrar PR 1 `feat/inventory-catalog-movements`)
- **Dependencias técnicas:** PR 1 integrado (`apps/inventory`), `apps/orders`, `apps/audit`, `apps/accounts`
- **Estado de requisitos:** Reglas confirmadas por el PM (descuento al emitir comanda; cancelaciones de entradas/órdenes descontadas pasan a **merma en verificación** con su motivo para resolución gerencial con PIN). Ver [ADR-0005](../../adr/0005-inventario-kardex-y-acoplamiento.md) y [requisitos de inventario](../../requirements/inventario.md).

## 1. Objetivo

Conectar los **productos contables** del inventario con `apps/menu` y `apps/orders` sin romper el grafo acíclico de dependencias:
1. Vincular productos contables del menú (1:1) con su artículo en almacén.
2. **Descontar existencias automáticamente al emitir comanda** dentro de la misma transacción en `apps/orders`.
3. **Impedir vender productos sin existencia** incluso cuando dos estaciones operan al mismo tiempo sobre la última unidad.
4. Registrar toda cancelación de productos contables ya descontados como **merma en estado de verificación** (`InventoryWasteReview`) con el motivo capturado, para que un **Administrador** o **Gerente** decida con su **PIN operativo** si se confirma como merma o regresa al stock.
5. Mostrar indicadores claros de **Stock bajo** y **Agotado** en la pestaña **Productos** del área de Servicio.

## 2. Modelo de verificación de mermas

Aplicar el [contrato de datos](contrato-datos-e-integridad.md#modelo-relacional-y-datos-derivados). Cada `InventoryWasteReview` referencia mediante FK única con `PROTECT` una venta existente. Conserva motivo de cancelación, autor y fecha de creación, estado, responsable y fecha de resolución y nota operativa opcional. El artículo y la cantidad se obtienen de la venta. La reversión referencia la venta mediante `source_sale` y se deriva desde ese vínculo.

- `pending_review` exige responsable y fecha de resolución nulos. `confirmed_waste` y `restocked` los exigen presentes. El servicio guarda `restocked` únicamente junto al movimiento de reversión correcto y al evento en la misma transacción.
- Solo un Administrador o Gerente activo con `inventory.review_waste` puede leer la bandeja y resolver. Validar rol y permiso en GET, POST y servicio, rechazando Mesero incluso con permisos residuales y cuentas sin el permiso. El Administrador conserva además consulta de solo lectura en Django Admin y de eventos en Auditoría.
- La resolución exige PIN antes de la transacción. Bloquear revisión, luego artículo y proyección. Releer estado antes de mutar. La misma decisión recupera el resultado original sin modificar la nota ni volver a afectar stock. Una decisión distinta devuelve `409`. Identificar la reversión por la venta y mantener unicidad en PostgreSQL.

## 3. Vínculo, transacciones y orden de bloqueos

PR 1 reserva `InventoryItem.menu_product`. PR 2 habilita su uso con operaciones autorizadas. Inventario consulta Menú y expone operaciones de stock a Órdenes. Los productos sin vínculo siguen las reglas comerciales de Menú.

1. En Órdenes tomar `Order` primero, las filas hijas existentes según la operación y después, por etapas, **todos** los `Product` ordenados por PK, **todas** las `Category` por PK y **todos** los `InventoryItem` por PK. Bloquear la proyección de saldo al aplicar el movimiento. Al tomar las filas evitar capturar relaciones adicionales por joins implícitos. Mantener el orden vigente de `OrderPayment` al cancelar una orden completa y bloquear las entradas elegibles antes de procesar inventario. Revisar tanto bloqueos explícitos como esperas de FK.
2. En Inventario tomar revisión antes de artículo cuando exista revisión. Si el flujo modifica o autoriza el vínculo, bloquear primero los productos involucrados y categorías en el orden global y solo después los artículos. Estabilizar por `Product` incluso la ausencia de vínculo. Preservar el orden al crear varias revisiones y evitar recorridos que vuelvan de un artículo bloqueado a una revisión existente.
3. Validar el vínculo contable y la unidad con fecha de corte al emitir. Las bajas lógicas conservan el vínculo. Una baja del artículo vuelve no vendible el vínculo y un borrador previo recibe conflicto al emitir. La emisión también vuelve a comprobar los cambios comerciales hechos después del borrador. Conservar unidad y tipo de artículos con historial. Restringir el retiro o reemplazo del vínculo con ventas históricas o revisiones pendientes hasta definir un procedimiento posterior. Un alta inicial del vínculo afecta a los borradores vigentes solo cuando se vuelven a validar.
4. Una cancelación identifica el descuento mediante el movimiento de venta por línea, incluso si la situación comercial cambió. Una comanda anterior a esta fase puede carecer de descuento. Esas líneas carecen de revisión automática. Un Gerente puede resolver una revisión histórica de un artículo inactivo contra el artículo de origen. El reingreso respeta el máximo y no cambia su estado comercial. Si falla la cota, la revisión sigue pendiente y se informa el conflicto.

## 4. Enganches exactos en Órdenes

| Punto | Comportamiento |
| --- | --- |
| `add_order_item` y `update_pending_item` | Validar el total resultante por producto en los borradores de la orden. En una edición, retirar de la suma la fila previa e incorporar su valor nuevo. En el botón `+` usar la cantidad final del borrador. Separar una nota conserva la suma cuando solo divide unidades. La captura orienta al usuario y no aparta stock entre mesas. |
| `emit_kitchen_ticket` | Recuperar la comanda existente antes de mutar y respetar las versiones de borrador vigentes. Revalidar asociaciones y disponibilidad de cada producto y sumar las cantidades por artículo bajo bloqueo. Ejemplo de regresión con dos líneas del mismo producto y dos piezas en cada una. Tres piezas en almacén dan `409` sin cambios. Cuatro permiten una comanda y dos movimientos únicos por línea. Saldo, kardex, comanda, sellado y auditoría se confirman juntos. |
| `cancel_sent_order_item` y `cancel_order` | Registrar una revisión por venta de origen dentro de la transacción. La cancelación total parte de las ventas de las líneas incluidas porque la rutina cambia el estado de la orden y conserva estados de sus entradas. Reutilizar revisiones existentes y conservar su motivo original. Mantener las reglas vigentes de conciliación de cobros. |
| Resolución de merma | Confirmar merma conserva el descuento y registra la resolución. Reingresar aplica una única reversión al saldo de origen con el costo histórico de esa venta. Autor, estado, movimiento y auditoría se guardan juntos. |

## 5. Interfaz operativa

- En Servicio enriquecer el catálogo con una consulta de disponibilidad por lote, usando solo los datos operativos necesarios para presentar los badges. Mantener **Stock bajo · Quedan N** (confirmado por el PM, ajustable si el cliente pide ocultar la cifra) y **Agotado** en el área de la tarjeta, conservar 5 tarjetas por fila a 1280 px y 6 a 1440 px, y comprobar 390 px y nombres largos. Un vínculo contable inactivo muestra un estado de indisponibilidad explícito.
- Compatibilizar el refresco de disponibilidad con el sondeo actual, que excluye la cuadrícula de Productos. Actualizar el estado en bloque cuando Productos está visible, preservando filtros, foco y selecciones. Los POST con stock desactualizado responden `409` con indicación concreta, para HTMX y para HTML estándar. La UI opera con CSS, HTMX y Alpine locales y conserva navegación y formularios sin JavaScript.
- Paginar `/inventory/reviews/` y cargar venta, artículo y actores en una consulta de relaciones por página. El contador se obtiene de forma agregada. Las acciones POST requieren CSRF y PIN con protección de datos sensibles. Comprobar que la cantidad de consultas permanece acotada al aumentar el número de filas.

## 6. Auditoría

Aplicar la [matriz de auditoría](contrato-datos-e-integridad.md#contrato-de-auditoría). La emisión correlaciona cada descuento con su movimiento y línea. La resolución de reingreso identifica tanto la revisión como la reversión. Cada evento usa el `order_id` de origen y el reloj de la transición en curso.

## 7. Pruebas y verificación obligatoria (PR 2)

- PostgreSQL 17 con conexiones independientes. Probar dos meseros por la última unidad, dos líneas del mismo producto con y sin nota, lotes con categorías cruzadas, emisión concurrente con alta o baja del vínculo y borradores que cambian.
- Reintentar emisión y cancelación, incluida una orden que ya tenía un retiro individual. Probar una comanda previa a la fase, artículo inactivo, reingreso que excede la cota y resolución concurrente idéntica o distinta.
- Rechazar acceso de Mesero, permisos residuales y cuentas administrativas sin `inventory.review_waste`. Aceptar Administrador y Gerente activos con permiso y PIN correcto. Comprobar rollback al fallar cualquier auditoría, incluidas filas de revisión, movimiento, comanda y saldo.
- Verificar etiquetas, densidad, contadores, límites de consultas, HTML sin JavaScript y comportamiento offline. Registrar evidencia en el [índice de reportes](../../reports/fase-5/README.md).
