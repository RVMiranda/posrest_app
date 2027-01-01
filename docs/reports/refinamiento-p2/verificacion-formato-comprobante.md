# Verificación del comprobante de pago

PR 2 de Refinamiento Prioridad 2. Rama local `fix/orders-receipt-layout`, basada en `develop` (`6501ce4`). [Plan aprobado](../../plans/refinamiento-p2/fix-orders-formato-comprobante.md).

El comprobante consolidado y el individual muestran «Comprobante de pago» en el encabezado y en el título del documento. Orden y mesa comparten fila cuando caben. El comprobante individual identifica además el subpago debajo de esa fila. La tipografía, el espacio interior y los anchos de las columnas se ajustan al papel mediante reglas exclusivas de `.ticket-receipt`.

## Comprobaciones de aplicación

| Comando en el entorno local | Resultado |
| --- | --- |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | 157 pruebas aprobadas en 16,544 s con PostgreSQL 17.12. La prueba de cobros mixtos recorre las vistas reales del consolidado y los subpagos por productos y por importe. |
| `python manage.py check` y `python manage.py makemigrations --check --dry-run` | Sin incidencias ni migraciones pendientes. |
| `ruff check --no-cache backend infra/postgres` y `git diff --check` | Ambas comprobaciones pasaron. |
| `python manage.py sync_roles` | Tres grupos sincronizados en desarrollo. |
| `python manage.py check --deploy --settings=config.settings.production` | Comprobado con ajustes de producción en un contenedor local. Único aviso conocido de HSTS, `security.W004`. |

## Impresión en Edge

Playwright cargó en Edge 159.0.4402.78 las plantillas renderizadas por Django con datos ficticios y las hojas de estilo locales. Se comprobaron cinco casos en papel de 58 y 80 mm, con pantallas de 1440, 1280 y 390 px y los medios de pantalla e impresión. Pasaron las 60 combinaciones y se generaron diez PDF en memoria, uno por caso y ancho de papel.

- Cuenta consolidada con efectivo recibido y cambio, subpago con productos y subpago por importe sin productos.
- Folio de 19 dígitos y mesa de 20 caracteres juntos, producto de 120 caracteres sin espacios, cantidad e importe máximos. Se midieron el ancho del papel y los límites horizontales del contenido. «Cant.» ocupó una línea en todos los casos con tabla y las referencias normales quedaron alineadas.
- Comanda con nota de cocina. Sus capturas coincidieron píxel a píxel al alternar la hoja de estilos de esta rama y la de la base integrada.

La verificación cubre el renderizado del navegador y su salida PDF. La impresión física queda pendiente de validación en la impresora del establecimiento.
