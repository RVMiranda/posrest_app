# Verificación de la integración de Inventario con Menú y Órdenes

- Fecha de verificación: 18 de diciembre de 2026.
- Rama local: `feat/inventory-orders-integration`, desde `develop` en `887ead1`.
- Alcance: [PR 2 de Fase 5](../../plans/fase-5/feature-inventory-integracion-ordenes.md) y [contrato de integridad](../../plans/fase-5/contrato-datos-e-integridad.md).

## Resultado de implementación

- Administrador y Gerente pueden gestionar el vínculo 1:1 desde la ficha del artículo contable en piezas. La edición registra los identificadores anterior y nuevo que existen. PostgreSQL impide retirar o reemplazar vínculos con ventas históricas. Una baja lógica conserva la asociación e impide emitir nuevas comandas de ese producto.
- En Órdenes, la captura comprueba unidades por producto dentro de cada borrador. La emisión recupera primero los reintentos, valida las versiones y el total por artículo con bloqueos ordenados, y registra un descuento por línea. Comanda, sellado, kardex, saldo y auditoría se confirman juntos.
- Cancelar una línea descontada o su orden abre una revisión por venta. La revisión conserva el motivo original aunque después se cancele la orden completa. Las comandas anteriores que carecen de descuento no generan una revisión automática.
- Solo un Administrador o Gerente activo autorizado consulta la bandeja y confirma una resolución con su PIN. Un reingreso restaura las unidades al artículo original con el costo histórico. PostgreSQL valida al confirmar que una revisión en `restocked` tiene exactamente una reversión que coincide con la venta. La decisión original y su nota se conservan al reintentar.
- Servicio muestra **Stock bajo · Quedan N** y **Agotado**. El sondeo actualiza las tarjetas en su sitio y conserva filtros, foco y entradas seleccionadas. Los formularios HTML también consultan la disponibilidad y devuelven `409` si cambió.

## Evidencia local

| Comprobación | Resultado |
| --- | --- |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | 142 pruebas aprobadas sobre PostgreSQL 17.12, incluidas 15 pruebas de integración. Se usaron conexiones independientes para competir por la última unidad, emitir lotes con categorías cruzadas y verificar cambios de vínculo y versión de borrador, además de resoluciones concurrentes y el rechazo `409` al cambiar tipo/unidad de un artículo vinculado. |
| Integridad y rendimiento | Pruebas de dos líneas del mismo producto, idempotencia, comanda histórica, revisión de un artículo inactivo, cota de reingreso, permisos residuales en Mesero y acceso autorizado de Administrador y Gerente, y rollback por fallo de auditoría. El número de consultas de Servicio se mantuvo al agregar productos, y el de la bandeja se mantuvo al pasar de una revisión a 28. |
| `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `ruff check backend infra/postgres` y `git diff --check` | Correctos. |
| `python manage.py check --deploy` | Aviso `security.W004` por HSTS. Su activación sigue pendiente de la validación de HTTPS en LAN descrita en el [procedimiento de despliegue](../../operations/entornos-y-despliegue.md). |
| `migrate` y `sync_roles` con roles separados | Instalación limpia y actualización probada desde el código, el esquema y el script de roles de `887ead1`. El rol cotidiano emitió, canceló y reingresó una venta después de reejecutar `init-roles.sh`. |
| `pg_dump -Fc`, `pg_restore --exit-on-error` y verificación con ambos roles | Se preservaron propietarios, ACL, comanda previa y kardex. El rol cotidiano recibió `42501` para DML directo y `TRUNCATE` en saldo, movimientos y revisiones. Las rutinas protegidas conservaron el dueño `NOLOGIN`, `search_path` fijo y ejecución revocada a `PUBLIC`. PostgreSQL rechazó una revisión que se intentó separar de su reversión al confirmar. El saldo restaurado fue de 3 piezas con revisión 3. El migrador revirtió y reaplicó `inventory.0004` en la copia, y se repitió la verificación. |
| Edge mediante Playwright, orígenes HTTP externos bloqueados | Se comprobó la cuadrícula de 6 columnas a 1440 px, 5 a 1280 px y 2 a 390 px, con nombres largos. Se verificaron los indicadores, los conflictos `409` en HTML y HTMX, el refresco de agotado a disponible con foco y selección conservados y el reingreso desde la bandeja sin JavaScript. El antivirus del equipo intentó cargar un recurso externo y el navegador lo bloqueó durante la prueba. |

## Traspaso a Antigravity

- Revisar [los bloqueos y enganches de emisión](../../../backend/apps/orders/services.py) junto con [las operaciones protegidas](../../../backend/apps/inventory/migrations/0004_order_stock_operations.py). Los borradores solo orientan. La transacción de emisión determina la existencia real y guarda una venta por línea.
- Contrastar [la resolución gerencial y el contrato de auditoría](../../../backend/apps/inventory/sales.py) con los casos de reintento, conflicto y rollback. La revisión y su reversión se comprueban de forma diferida para permitir que se escriban juntas en una transacción.
- Para el despliegue o la recuperación, seguir la [sincronización de roles](../../operations/entornos-y-despliegue.md) y el [ensayo con propietarios y ACL](../../operations/respaldos-y-restauracion.md#ensayo-de-recuperación-con-roles-separados). Las comprobaciones de esta entrega usaron bases aisladas.
