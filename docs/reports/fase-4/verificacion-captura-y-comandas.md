# Verificación de Fase 4 · Captura, comandas y entregas

- **Fecha:** 10 de diciembre de 2026.
- **Rama:** `feat/orders-capture-tickets`, desde `develop` (`132bee5`).
- **Estado:** Primer PR implementado y verificado localmente. Pendientes revisión, CI e integración.
- **Entorno:** Windows, Docker Compose, Django 5.2 y PostgreSQL 17.

## Entregado

- El tablero `/orders/tables/` se actualiza con HTMX local y permite abrir o recuperar la orden vigente de una mesa. La unicidad parcial incluye las órdenes cerradas sin liquidar. El Mesero ve los detalles de las órdenes que abrió. Las órdenes de otro mesero solo figuran como ocupación en mesas activas.
- Cada entrada conserva nombre y precio de captura. Se puede editar o quitar mientras siga sin emitir, con control de versión. La emisión sella únicamente los ítems seleccionados y una misma intención recupera la comanda existente. Otra selección con la misma clave produce conflicto.
- La vista local del ticket permite seleccionar 58 u 80 mm. La confirmación manual de primera impresión mueve a preparación únicamente las entradas de esa comanda. Fallos, resultados inciertos y reimpresiones conservan el mismo número y se registran como intentos. Un fallo de reimpresión conserva la primera confirmación.
- Se registra la entrega por entrada sin cambiar el estado de la orden. La bitácora conserva el actor, la orden, la entidad y el instante de cada cambio. Django Admin permite consulta de solo lectura al Administrador con permiso.
- La migración inicial añade cuatro modelos: `Order`, `OrderItem`, `KitchenTicket` y `KitchenPrintAttempt`. El subtotal usa `Decimal` y el servicio limita el total a `99999999999999.99` bajo el bloqueo de la orden.

## Evidencia

| Comprobación | Resultado |
| --- | --- |
| `ruff check backend infra/postgres`, `manage.py check`, `makemigrations --check --dry-run` | Pasaron. El modelo coincide con la migración generada. |
| `python manage.py test --noinput` | 74 pruebas aprobadas en PostgreSQL. Incluyen aperturas y emisiones concurrentes, ocupación con saldo, captura simultánea, cambio de catálogo durante captura, precio congelado, edición obsoleta, reintentos, reimpresión, permisos, CSRF y reversión conjunta de impresión y bitácora. |
| `migrate --noinput` y `sync_roles` dos veces en desarrollo | Se aplicó `orders.0001_initial` después de la Fase 3 y se sincronizaron los tres grupos. |
| `check --deploy` y `collectstatic --noinput` con configuración de producción en un contenedor sin red | Se recolectaron 135 archivos y se verificaron el CSS y JS del ticket. El único aviso fue `security.W004` de HSTS, registrado desde Fase 2. |
| Edge con acceso externo bloqueado y una base desechable | Se verificó apertura, captura HTMX con CSRF, emisión, estilos de impresión en 58 y 80 mm, confirmación manual y entrega. Se comprobó que invocar el diálogo no produce un POST de confirmación. |

## Pendientes

- Validar con el cliente el alcance definitivo de los meseros, el relevo de órdenes y la confirmación con una impresora física en la estación de la LAN. La prueba de navegador emuló los estilos de impresión y usó loopback.
- Excepciones y cancelaciones de entradas selladas corresponden al PR 2. Cierre, reapertura y cobros corresponden al PR 3.
- La CI del repositorio queda pendiente de publicar la rama. El servidor de desarrollo quedó disponible para revisión.

[Plan de captura y comandas](../../plans/fase-4/feature-orders-captura-y-comandas.md) · [Plan maestro](../../plans/fase-4-ordenes-y-cobros.md).
