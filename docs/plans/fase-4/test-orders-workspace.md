# Plan de pruebas — Área de trabajo del mesero

- **Estado:** Verificación técnica local registrada. La validación presencial y con tecnología de asistencia está pendiente.
- **Referencia:** [Plan del área de trabajo del mesero](feature-orders-workspace.md).
- **Evidencia:** [Verificación del área de trabajo](../../reports/fase-4/verificacion-area-trabajo-mesero.md).

## Preparación

Usar PostgreSQL de pruebas y datos ficticios con varias mesas libres, ocupadas y con orden propia. Incluir una orden con entradas en cada estado y productos de dos o más categorías, con nombres cortos, largos y similares. Probar con usuario Mesero y otro operador en segunda sesión para simular cambios concurrentes.

## Matriz de aceptación

| Caso | Resultado esperado |
| --- | --- |
| Navegación y panel | Elegir mesa, abrir orden, cambiar de pestaña y volver conserva la mesa y el contexto. Cerrar y volver a abrir el panel no descarta la selección. Un enlace directo recupera la orden autorizada. |
| Filtros locales y captura con notas | Filtrar mesas por zona y estado, y productos por categoría y búsqueda rápida (con respaldo sin JS). Tocar dos veces la misma tarjeta suma `+1` en el borrador `Por enviar` sin nota; agregar una nota (ej. `"sin cebolla"`) crea una entrada individual separada sin mezclarla con las unidades sin nota. Ajustar `−`/`+`/`Nota`/`Quitar` en línea dentro del panel lateral respeta `expected_updated_at`. |
| Cuadrícula a 1280 y 1440 px | Con el panel abierto, comprobar 5 y 6 tarjetas por fila respectivamente cuando haya espacio. Alinear nombres y precios al variar el contenido. Ningún control queda recortado por bordes, encabezados o pies. |
| Pantallas de 320, 390, 768 y 1024 px y zoom de 200 % | La cuadrícula reduce columnas. Cuando el panel cambia de posición, encabezado, total y acciones se pueden alcanzar sin desplazamiento horizontal. Verificar orientación horizontal y vertical en los tamaños aplicables. |
| Teclado y toque | Completar el flujo con Tab, Shift+Tab, Enter y Espacio. El refresco periódico conserva foco y desplazamiento. La captura devuelve el foco a la tarjeta y los avisos se anuncian sin repetirlos en cada refresco. Probar con lector de pantalla el nombre del control y cambios de estado, y verificar los destinos táctiles en las pantallas del restaurante cuando estén disponibles. |
| Selección tras altas, edición y refresco | Un alta confirmada queda seleccionada. Si el usuario desmarca un borrador y agrega otro, el nuevo queda seleccionado y el anterior permanece desmarcado. Si cambia de mesa, la selección de una orden no pasa a otra. Un alta rechazada no aparece como seleccionada. |
| Emisión concurrente e intentos repetidos | Simular otra estación que modifica o sella entradas seleccionadas. El envío conserva solo una intención válida y la UI muestra el conflicto antes de volver a enviar. Repetir la misma petición con la misma clave recupera una sola comanda. Respuestas tardías de otra mesa no reemplazan el panel actual. |
| Comanda e impresión | Emitir, registrar impresión incierta, recuperar la misma comanda, confirmar y comprobar que solo las entradas correspondientes pasan a preparación. Comparar vistas de impresión de 58 y 80 mm. Registrar la prueba física por separado. |
| Entrega y permisos | Entregar una sola entrada; las otras conservan su estado. La UI comunica el resultado con texto y deja el foco en una acción útil. Verificar que el panel y sus rutas directas respetan permisos y alcance por mesa. |
| Errores y operación local | Probar validación, producto agotado durante captura, conflicto y petición fallida. Con tráfico externo bloqueado funciona el recorrido desde la LAN. Con JavaScript desactivado, las rutas y formularios HTML siguen disponibles. |

Ejecutar la suite Django sobre PostgreSQL y los recorridos de navegador con Playwright como herramienta externa local de verificación (sin agregar Playwright ni Chromium a `requirements/dev.txt` ni al `Dockerfile` de Django). Guardar comandos, resultados, tamaños probados y limitaciones en el reporte de implementación. La prueba con meseros debe confirmar si encuentran las acciones principales y pueden resolver una impresión incierta con el número de comanda original.
