# Plan de módulo — Área de trabajo del mesero

- **Fecha:** 11 de diciembre de 2026.
- **Estado:** Plan complementado y aprobado por el PM (Flujo A: se implementa después de integrar `feat/orders-close-payments`). Validación con meseros pendiente.
- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md) (PR 4 de 4).
- **Rama de implementación propuesta:** `feat/orders-workspace`, desde `develop` (tras integrar PR 3 `feat/orders-close-payments`).
- **Referencias:** [Requisitos operativos](../../requirements/ordenes-y-comandas.md) · [ADR de interfaz](../../adr/0002-estrategia-ui-y-actualizaciones.md) · [Plan de pruebas](test-orders-workspace.md).

## Alcance

Un área de trabajo con **pestañas superiores horizontales** (**Mesas**, **Productos** y **Comandas**, sin barra lateral izquierda ancha para preservar densidad de tarjetas) y un **panel lateral derecho** persistente como extensión del contenido activo. En escritorio permanece a la derecha (`320–360 px`) y conserva la mesa al cambiar de pestaña. En pantallas estrechas se integra al mismo documento y se accede con **Ver orden**. Abrir, cerrar o volver al panel conserva el contexto y la posición de trabajo. Al ejecutarse después de PR 3 (`feat/orders-close-payments`), el panel lateral integra desde el inicio el flujo completo: captura, emisión, impresión, entrega, excepciones (cuando estén habilitadas), cierre/reapertura con PIN y resumen/acción de cobro.

## Composición y comportamiento

| Elemento | Diseño y comportamiento |
| --- | --- |
| Mesas | Barra superior de filtros por **zona** (`Todas` + valores de `Table.zone`) y estado (`Todas`, `Libres`, `Ocupadas`). Cuadrícula de tarjetas con código visible, nombre si aporta contexto y estado textual. Seleccionar una mesa muestra su resumen en el panel. Para una mesa libre, **Abrir orden** es una acción explícita. Si está ocupada por otro mesero, indicar **Ocupada** y respetar el alcance vigente al mostrar detalles y acciones. |
| Productos | Barra de **categorías** + campo de **búsqueda rápida local** por nombre (Alpine.js sobre el catálogo ya cargado, 100 % sin Internet, con respaldo por query string `?category=` / `?q=` sin JS). Cuadrícula de tarjetas de texto sin fotos, con nombre y precio en posiciones consistentes. Al tocar una tarjeta, **suma +1** a la cantidad del borrador `Por enviar` existente de ese mismo producto **sin nota**; si el mesero agrega una nota de cocina (ej. `"sin cebolla"`), se separa como una **entrada individual** (`OrderItem` aparte) para mantener claras las instrucciones de cocina. Cada tarjeta completa tiene un nombre accesible específico y conserva el foco al agregar. |
| Panel de orden | Encabezado estable con mesa, número de orden y estados (orden y pago). Agrupar entradas en **Por enviar**, **Por imprimir**, **En preparación**, **Entregadas** y **Canceladas** (si aplica). En cada fila `Por enviar`, ofrecer controles compactos en línea (`−` / `+` / `Nota` / `Quitar` vía HTMX con `expected_updated_at`) sin salir del área de trabajo. Mostrar resumen de total/pagos y la acción principal coherente con el estado (`Emitir comanda`, `Cerrar`, `Cobrar`). |
| Comandas | Mostrar número, mesa y estado de impresión. Seleccionar una comanda abre su detalle en el mismo panel. **Imprimir ticket** y **Confirmar que salió el ticket** son pasos separados. Ante un resultado incierto, guiar a revisar la impresora y recuperar esa misma comanda. Los anchos de 58 y 80 mm quedan como opción secundaria. |
| Entrega | Mostrar **Entregar** en la fila correspondiente, con un nombre accesible que incluya el producto. Cuando se guarda la entrega, actualizar solo el estado afectado, anunciar el resultado y mover el foco a la siguiente acción lógica si el botón desaparece. |

## Rejilla responsiva y consistencia visual

- Objetivo en escritorio con pestañas superiores y panel abierto: **5 tarjetas por fila a 1280 px y 6 a 1440 px**, siempre que el área útil sostenga los mínimos. Calcular por el ancho del contenedor real, incluido el panel, y reducir columnas antes de encoger texto o controles.
- Usar CSS Grid con ancho mínimo inicial de tarjeta de **144 px** y altura mínima de **76 px**. Estos valores son una referencia de diseño que se verificará con nombres largos, ampliación del navegador y la estación del restaurante. Los controles primarios y destinos táctiles deben ofrecer al menos **44 × 44 px**.
- Estandarizar tokens CSS en `backend/static/css/app.css` (fondo neutro claro, tarjetas blancas con borde sutil, badges con texto + color de apoyo de alto contraste WCAG AA para `Libre`, `Abierta`, `Cerrada`, `En preparación`, `Entregada`, `Pago parcial`, `Liquidada` y `Cancelada`, más cifras tabulares `tabular-nums` en precios y totales). Dentro de cada fila, igualar alturas, permitir que nombres largos envuelvan el texto y mantener el precio alineado en la parte inferior. Dejar espacio para el foco y evitar truncar nombres que distinguen productos.
- A anchos intermedios conservar el panel lateral mientras quepan catálogo y panel. Como punto inicial, evaluar un panel de aproximadamente **320–360 px**. Cuando falte espacio, presentar el detalle a ancho completo en la misma pantalla mediante **Ver orden** y **Volver al catálogo**. El panel, el total y las acciones deben poder leerse sin desplazamiento horizontal.
- Usar texto para todos los estados relevantes y el color como apoyo. Ajustar cabeceras y pies al crecimiento de contenido, al zoom y a tamaños de texto mayores. Si la acción principal se fija en un borde, reservar su espacio para que nunca tape una fila, un error o el elemento con foco.

## Selección y consistencia con el servidor

1. **Selección por orden.** Después de que el servidor confirme el alta y devuelva el ID, incluir la entrada nueva en la selección de esa orden. Los borradores que el mesero desmarque conservan su decisión al refrescar el detalle. Una unidad añadida a un borrador ya existente conserva la selección de ese borrador. Cambiar de mesa cambia el conjunto de selección.
2. **Reconciliación.** Cruzar los IDs seleccionados con los borradores vigentes devueltos por el servidor. Retirar de la selección lo que otra estación editó, eliminó o selló si afecta la intención de envío, y comunicarlo. Ignorar respuestas que pertenezcan a otra orden o a una vista anterior. Los totales y estados se toman de respuestas confirmadas.
3. **Envío explícito.** Mostrar el número de entradas seleccionadas junto a **Emitir comanda** y desactivar la acción cuando falten entradas elegibles. Durante una petición usar un estado visible de progreso. Una selección confirmada se envía como conjunto exacto con su clave de idempotencia. Reintentar esa intención reutiliza la clave. Cambiar la selección crea otra intención. Un conflicto exige revisar la selección vigente.
4. **Refresco y accesibilidad.** Actualizar únicamente el tablero o el fragmento que corresponda. Una actualización periódica nunca quita foco, desplaza la página ni reinicia una selección. Agrupar los avisos de éxito con `aria-live`; mostrar errores junto al control afectado y ofrecer un paso de recuperación. Teclado, ratón y toque deben seguir el mismo flujo. Al cerrar el panel, devolver el foco al control que lo abrió.
5. **Integración.** Mantener el ADR de Django Templates, HTMX, Alpine.js local cuando aporte valor y CSS propio. Reutilizar servicios, permisos por objeto, CSRF y bitácora de Órdenes. Conservar enlaces directos y formularios HTML funcionales cuando JavaScript no esté disponible. La URL o el historial deben permitir recuperar la pestaña y la orden autorizada. El servidor conserva la decisión sobre disponibilidad, estados y totales.

## Secuencia de implementación

1. Construir el contenedor, las pestañas y la navegación responsive. Verificar selección de mesa, recuperación de la vista y conservación del foco durante el refresco.
2. Integrar la cuadrícula de productos, el panel de orden, la reconciliación de selección y los mensajes de estado. Verificar casos de concurrencia en captura y emisión.
3. Integrar el detalle de comanda y el flujo de impresión y entrega. Revisar tipografía, alineación, tamaños, navegación por teclado y la degradación sin JavaScript.
4. Ejecutar el [plan de pruebas](test-orders-workspace.md) y registrar resultados por pantalla, tamaño y modalidad de entrada en [reportes de Fase 4](../../reports/fase-4/README.md).

La implementación debe partir de un `develop` actualizado. Coordinar su orden de integración con el PR de Cierre y cobros antes de editar vistas o plantillas de Órdenes compartidas. La entrevista con meseros y la prueba con impresora física sirven para ajustar densidad, nombres y orden de acciones.
