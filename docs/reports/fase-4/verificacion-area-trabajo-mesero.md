# Verificación de Fase 4 · Área de trabajo del mesero

- **Fecha:** 11 de diciembre de 2026.
- **Rama:** `feat/orders-workspace` desde `develop` (`f334fb9`, PR #12).
- **Estado:** Implementación local para revisión independiente de Antigravity.

## Resultado

- El tablero de Órdenes se convierte en el área de Servicio con pestañas horizontales **Mesas**, **Productos** y **Comandas**. En escritorio el panel lateral acompaña al catálogo. En tamaños estrechos se alterna entre ambos en el mismo documento. Los enlaces conservan la orden autorizada y dejan recuperar el contexto.
- Las tarjetas son textuales. Una pulsación agrega una unidad al borrador sin nota con el mismo precio y nombre congelados. Agregar una nota a un borrador de varias unidades separa una unidad y conserva su precio. **−**, **+**, **Nota** y **Quitar** validan la versión de la entrada.
- La selección se guarda por orden y operador en la pestaña del navegador. El servidor comprueba las versiones de las entradas antes de sellarlas. Un conflicto permite revisar el panel actualizado. Se reutiliza la clave cuando se reintenta la misma selección durante la navegación.
- El detalle de comanda separa imprimir de confirmar el resultado. Un intento incierto mantiene la misma comanda. Las entregas, el retiro autorizado, el cierre, la reapertura con PIN y los cobros se gestionan desde el panel con los servicios y permisos ya establecidos.
- Django entrega navegación, filtros y formularios HTML que funcionan con JavaScript desactivado. Los recursos de aplicación son locales. HTMX agrega actualizaciones parciales y Alpine.js aplica los filtros del catálogo en el navegador.

## PostgreSQL y comprobaciones

| Comprobación | Resultado |
| --- | --- |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | 98 pruebas aprobadas en PostgreSQL 17.12. Las nuevas cubren captura paralela en un mismo borrador, auditoría, separación de una nota, conflicto por versión, reemisión idempotente y alcance del mesero. |
| `ruff check .`, `python manage.py check`, `python manage.py makemigrations --check --dry-run` | Aprobadas. Sin migraciones pendientes. |
| `DJANGO_SETTINGS_MODULE=config.settings.production python manage.py check --deploy` | Aviso HSTS previo `security.W004`. |
| `node --check backend/static/orders/workspace.js`, `git diff --check` | Aprobadas. |

## Navegador

Playwright CLI con Microsoft Edge contra un entorno de desarrollo aislado, datos ficticios y tráfico a orígenes externos bloqueado.

| Matriz | Evidencia |
| --- | --- |
| Escritorio | 5 tarjetas por fila a 1280 px con panel de 320 px y 6 a 1440 px con panel de 360 px. Tarjetas de 76 px de alto como mínimo y sin desbordamiento horizontal. El total y **Emitir comanda** quedaron visibles con un área de 900 px de alto en ambos anchos. |
| Pantallas estrechas y ampliación | Panel sin desbordamiento a 320, 390, 768 y 1024 px, y a 844 × 390 px en horizontal. Apertura con Enter y restitución del foco al volver al catálogo. La ampliación al 200 % se comprobó con `zoom: 2` en Chromium. |
| Productos y captura | Búsqueda y categoría locales con estado en la URL, y filtro de mesas por zona y ocupación. Captura por teclado y toque emulado, foco de vuelta a la tarjeta, selección automática y conservación de un borrador desmarcado. Edición de cantidad y separación de una unidad con nota. |
| Refrescos y concurrencia | Una segunda pestaña modificó un borrador seleccionado. Se verificó el conflicto HTTP 409 al emitir, la clave estable entre pestañas de navegación y la reconciliación durante el sondeo sin pérdida de foco ni desplazamiento. |
| Impresión y entrega | Vistas de 80 y 58 mm, vista de impresión con solo el papel, resultado incierto y confirmación en la misma comanda. Entrega individual sin afectar acciones de las otras entradas. |
| Cuenta | Cierre desde el panel, reapertura por gerente con PIN y cobros por unidades e importe hasta liquidar la orden. El mesero conservó su alcance vigente de permisos. |
| Fallo de red y contraste | Una captura con petición abortada mostró el aviso para revisar antes de reintentar. El contraste calculado de los pares de texto, foco, botón principal, estados y alerta revisados fue de 6.41:1 a 13.23:1. |
| Sin JavaScript | A 390 px se verificaron búsqueda, captura, emisión, acceso a impresión manual, confirmación y entrega mediante enlaces y formularios. |

## Pendientes de validación

- Prueba con meseros, estación táctil del restaurante, lector de pantalla e impresora física en ambos anchos.
- Decisiones de reapertura para Mesero, aviso a cocina, devolución y conciliación según los [pendientes de cierre y cobros](por-confirmar-cierre-y-cobros.md).

[Matriz de aceptación](../../plans/fase-4/test-orders-workspace.md) · [Plan del área de trabajo](../../plans/fase-4/feature-orders-workspace.md).
