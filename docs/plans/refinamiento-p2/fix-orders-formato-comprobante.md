# Plan de corrección — Formato y título del comprobante de pago (PR 2)

- **Fecha:** 28 de diciembre de 2026 (actualizado 30 de diciembre de 2026)
- **Plan maestro:** [Refinamiento Prioridad 2](../refinamiento-p2.md) (PR 2 de 4)
- **Rama propuesta:** `fix/orders-receipt-layout` desde `develop`
- **Migraciones:** Ninguna (solo plantilla, hoja de estilos local y pruebas)
- **Referencias:** [ADR-0007](../../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md) · [Plan previo de impresiones](../fix-impresiones/fix-orders-impresion-de-tickets.md) · [Requisitos de órdenes y cobro](../../requirements/ordenes-y-comandas.md)

## 1. Diagnóstico del estado actual

En [receipt.html](../../../backend/templates/orders/receipt.html) y [ticket.css](../../../backend/static/orders/ticket.css) se detectaron tres defectos reportados por el cliente:
1. **Título:** la cuenta completa muestra `<h1>Cuenta pagada</h1>` y `<title>Cuenta pagada ...</title>` en lugar de **`Comprobante de pago`**.
2. **Alineación de Orden y Mesa:** `.ticket-reference` imprime `Orden #N<br>Mesa ...<br>Fecha` en filas separadas en lugar de alinear **`Orden #N`** y **`Mesa ...`** en la misma línea.
3. **Desface en la columna `Cant.` (58 mm):** `.ticket-paper` usa `10pt`, `padding: 3mm` (`52 mm` útiles), `overflow-wrap: anywhere` y `.ticket-items th:first-child { width: 16%; }` (`8.3 mm` efectivos), haciendo que `"Cant."` se parta en dos filas (`Can` / `t.`). Además, `.ticket-paper` se comparte con la comanda de cocina (`ticket_print.html`), por lo que cualquier regla nueva debe aislarse para no alterar la comanda.

## 2. Cambios técnicos exactos

1. **`backend/templates/orders/receipt.html`:**
   - Añadir la clase específica **`ticket-receipt`** al `<article class="ticket-paper ticket-receipt ticket-width-{{ width }}">` para aislar completamente los estilos del comprobante respecto a la comanda de cocina.
   - Cambiar `<title>` a `Comprobante de pago — Orden #{{ order.pk }}` (y `· Subpago #{{ payment.pk }}` en pago individual).
   - Cambiar `<h1>` a **`Comprobante de pago`** (sin usar `"Cuenta pagada"`). En subpago individual, mostrar `Subpago #{{ payment.pk }}` en la zona de referencia debajo de `Orden` y `Mesa`.
   - Reestructurar `.ticket-reference` usando un contenedor `.ticket-meta-row` que coloque **`Orden #{{ order.pk }}`** a la izquierda y **`Mesa {{ order.table.code }}`** a la derecha en la misma fila (admitiendo envoltura controlada si un código de mesa de hasta 20 caracteres excede el ancho útil de 58 mm sin salirse del papel), y debajo la fecha/hora (y `Subpago #{{ payment.pk }}` si aplica).
2. **`backend/static/orders/ticket.css` (reglas acotadas a `.ticket-receipt`):**
   - Definir `.ticket-receipt .ticket-meta-row` (`display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: .5mm 2mm;`) para mantener `Orden #N` y `Mesa ...` en una misma fila en casos normales y envolver limpiamente sin desborde horizontal ante la combinación de un código de mesa de hasta 20 caracteres y un folio de 19 dígitos.
   - Ajustar escala tipográfica y padding solo dentro de `.ticket-receipt`:
     - **58 mm (`.ticket-receipt.ticket-width-58`):** `font-size: 8.5pt` (`h1` `11pt`, `.ticket-total` `9.5pt`), `padding: 2mm`.
     - **80 mm (`.ticket-receipt.ticket-width-80`):** `font-size: 9.5pt` (`h1` `12pt`, `.ticket-total` `10.5pt`), `padding: 3mm`.
   - Dimensionar la tabla `.ticket-receipt .ticket-items` evitando tanto el quiebre de `"Cant."` como el desborde horizontal de cifras grandes:
     - Usar `table-layout: auto` con `width: 100%` (o columnas `auto` / `1fr` / `auto` con `min-width` para `Cant.` e `Importe`, y `max-width` / `overflow-wrap: break-word` en la columna central `Producto`), evitando un `white-space: nowrap` rígido sobre celdas numéricas que pudiera desbordar el borde derecho con cantidades o importes en los límites admitidos (`MAX_QUANTITY` / `MAX_ORDER_TOTAL`); reservar `white-space: nowrap` solo a los encabezados cortos (`Cant.`, `Importe`) que caben cómodamente en ambos anchos.
   - Verificar que `.ticket-kitchen-items` y `ticket_print.html` permanecen **sin cambios visuales**.

## 3. Verificación obligatoria

- Actualizar pruebas de comprobante en `backend/apps/orders/test_payments.py` verificando `"Comprobante de pago"`, ausencia de `"Cuenta pagada"`, presencia de `.ticket-receipt` y `.ticket-meta-row`, y soporte para cuenta consolidada y subpagos con y sin productos.
- Comprobar visual y geométricamente en Edge (Playwright) en pantalla y en **vista previa de impresión (`@media print` / PDF)** a **58 mm** y **80 mm**, cubriendo:
  1. Caso normal (cuenta completa con efectivo recibido y cambio).
  2. **Código de mesa de 20 caracteres junto a un folio de orden de 19 dígitos** (`BigAutoField`). Comprobar a 58 y 80 mm que las referencias se mantienen alineadas cuando caben y se envuelven de forma legible en el caso extremo, sin solapamiento ni desborde horizontal.
  3. **Cantidades e importes en los límites admitidos** y nombres largos de productos (sin que `"Cant."` se parta en doble línea y sin que ningún importe exceda `scrollWidth <= clientWidth` del papel).
  4. **Subpago individual con productos** y **subpago individual por importe sin productos**.
  5. Comanda de cocina en 58 mm y 80 mm sin regresiones.
  6. *(Opcional si hay hardware disponible)* prueba física en la impresora de la demostración.
- Ejecutar suite completa en PostgreSQL 17.12, `manage.py check`, `ruff check backend` y `git diff --check`.
- Registrar evidencia en `docs/reports/refinamiento-p2/verificacion-formato-comprobante.md`.
