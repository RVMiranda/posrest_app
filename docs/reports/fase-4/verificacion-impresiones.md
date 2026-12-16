# Verificación de Fase 4 · Impresiones

- **Fecha:** 12 de diciembre de 2026.
- **Rama:** `docs/print-tickets` desde `develop` (`344ce26`, PR #13).
- **Plan:** [Ajuste de impresiones](../../plans/fix-impresiones/fix-orders-impresion-de-tickets.md).

## Resultado

- El ticket consolidado se ofrece en el panel al liquidar la orden. Usa las cantidades y precios congelados y agrupa los cobros vigentes por medio. La consulta comprueba saldo y permisos y deja de mostrar la cuenta como pagada si hay un pago anulado por conciliar.
- En una cuenta dividida, cada subpago liquidado se puede imprimir desde su renglón, aun con saldo general pendiente. El comprobante enumera únicamente las unidades que se le asignaron. Para repartos por importe indica **Sin productos asignados**. Repetir la vista conserva el identificador del pago y su fecha de liquidación.
- La comanda comparte el papel entre la vista directa y el panel. Incluye número, mesa, usuario operativo que la emitió, cantidades, productos y notas de cocina. Los precios quedan en los comprobantes del cliente. Se conserva la confirmación física de cocina como paso separado del diálogo de impresión.
- Los tres documentos usan estilos locales, perfiles de 58 y 80 mm y el menú de impresión del navegador como respaldo.

## Evidencia

| Comprobación | Resultado |
| --- | --- |
| `python manage.py test --noinput` con `config.settings.test` | 101 pruebas en PostgreSQL 17.12. Incluyen cobro mixto, reparto por centavos, estados no imprimibles, acceso por orden, aislamiento entre subpagos y papel de cocina compartido. |
| `ruff check .`, `python manage.py check` y `python manage.py makemigrations --check --dry-run` | Aprobadas. Sin migraciones. |
| `python manage.py check --deploy` con configuración de producción | Aviso HSTS previo `security.W004`. |
| Playwright CLI con Edge en Windows y orígenes externos bloqueados | Cobro por un producto con cuenta parcial, cobro complementario por importe y ticket final con ambos medios. Comprobante y ticket a 58 y 80 mm. Comanda a 58 mm en el panel y a 80 mm en la ruta directa con el mismo contenido, nombre largo y nota. El modo de impresión omitió los controles y los datos de prueba no desbordaron el ancho elegido. El ticket conservó el acceso con JavaScript desactivado. |

Quedan pendientes la prueba con la impresora del local, sus márgenes y su corte, el perfil predeterminado y la confirmación de campos comerciales adicionales y política de copias. El perfil inicial de la vista es de 80 mm.
