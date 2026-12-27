# Verificación de Recetario

- Rama local `feat/recipes-module`, desde `develop` en `a251c49`.
- Alcance en el [plan técnico de Fase 6](../../plans/fase-6/feature-recipes-modulo.md) y el [ADR-0006](../../adr/0006-recetario-desacoplado-de-inventario.md).

## Entrega

- `/recipes/` ofrece búsqueda de fichas por título, platillo o ingrediente, filtros de categoría, tipo y estado según rol, y paginación por cursor firmado. El orden por `id DESC` se mantiene aunque se edite una ficha.
- Las fichas internas tienen título propio. Las fichas vinculadas toman nombre y categoría de Menú, con un vínculo por producto que también se reserva si la ficha está inactiva. Los ingredientes son texto libre y se guardan en la posición elegida. Recetario depende de Menú, Cuentas y Auditoría.
- Administrador y Gerente gestionan las dos variantes. Mesero consulta e imprime fichas activas de Menú con categoría y producto activos. Django Admin permite consulta de solo lectura al Administrador.
- Los cambios en la ficha, sus ingredientes y la auditoría se confirman juntos. La edición valida la versión de la ficha, evalúa simultáneamente los errores del formulario principal y del formset de ingredientes en un solo envío, y el detalle vuelve a verificar su versión y visibilidad tras cargar los ingredientes.

## Evidencia local

| Comprobación | Resultado |
| --- | --- |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | 156 pruebas aprobadas sobre PostgreSQL 17.12. Las 14 de Recetario cubren restricciones, dos altas concurrentes que compiten por un vínculo, desactivación de categoría, lectura durante reemplazo de ingredientes, validación simultánea de formulario e ingredientes en un solo envío, permisos, CSRF, cursores, metadatos, rollback y consultas acotadas. |
| `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `ruff check backend infra/postgres` y `git diff --check` | Correctos. |
| Instalación limpia y actualización incremental desde `a251c49` | En dos bases aisladas se ejecutó `migrate` con el migrador y luego `sync_roles` con el rol cotidiano. El rol cotidiano consultó, creó, editó y desactivó fichas y reemplazó ingredientes. Se comprobaron los propietarios, los privilegios de Recetario y el rechazo `42501` de mutaciones directas sobre tablas protegidas de Auditoría e Inventario. Se conservó una cuenta de prueba creada desde la versión anterior. |
| `python manage.py check --deploy` | Conserva el aviso `security.W004` por HSTS. El [procedimiento de despliegue](../../operations/entornos-y-despliegue.md) lo vincula con la validación de HTTPS en LAN. |
| Edge con Playwright a 1440, 1280 y 390 px | Listado, formularios y ficha de título largo sin desborde horizontal. Sin JavaScript se vinculó un producto, se conservaron los datos al agregar una fila, se cambió el orden y se quitó un ingrediente. Con JavaScript se creó una ficha interna, se movieron filas con el teclado y se comprobó que un `409` conserva el texto enviado. La vista de impresión generó un PDF en el ensayo. Mesero recibió `404` en la ficha interna y `200` en la impresión de Menú. Los intentos de terceros provinieron del antivirus del anfitrión y el navegador los bloqueó. |
| CI de GitHub | Pendiente de la publicación de la rama y la apertura del PR. |

## Medición en PostgreSQL 17.12

Se cargaron 10 000 fichas y 100 000 ingredientes sintéticos, con 1 000 productos vinculados. Se ejecutó `ANALYZE` y se usó `EXPLAIN (ANALYZE, BUFFERS)` sobre las consultas reales del listado de 26 filas, incluida la fila que indica si existe otra página. La transacción de datos sintéticos se revirtió al terminar.

| Consulta | Ejecución | Bloques en caché | Plan observado |
| --- | ---: | ---: | --- |
| Activas | 0.064 ms | 16 | Índice de la PK, sin ordenamiento separado. |
| Histórico de inactivas | 0.067 ms | 8 | Índice de la PK, sin ordenamiento separado. |
| Todas | 0.057 ms | 13 | Índice de la PK, sin ordenamiento separado. |
| Cursor profundo, fichas activas | 0.059 ms | 16 | Índice de la PK con límite por identificador. |
| Categoría de Menú | 0.789 ms | 806 | Índice de ficha y producto, con filtro de categoría. |
| Ingrediente frecuente | 24.322 ms | 1 007 | Lectura secuencial y ordenamiento. |
| Ingrediente raro | 19.673 ms | 1 007 | Lectura secuencial y ordenamiento. |

Estos tiempos corresponden a una ejecución local con los bloques en caché y excluyen la red y la renderización HTML. El optimizador eligió la PK en lugar del índice parcial de activas con esta distribución. La búsqueda textual concentra el mayor costo observado.

## Puntos de auditoría para Antigravity

- Contrastar el [guardado transaccional y los bloqueos de Menú](../../../backend/apps/recipes/services.py) con la restricción única y el contrato de auditoría.
- Revisar el [alcance de visibilidad y la lectura coherente](../../../backend/apps/recipes/selectors.py), especialmente el `404` para fichas internas desde Mesero y el vínculo entre cursor, filtros y alcance.
- Revisar las [acciones del formulario](../../../backend/apps/recipes/views.py) y del [editor local](../../../backend/static/recipes/editor.js). Agregar una fila y buscar productos conservan el borrador y la versión. Guardar es la acción que persiste la ficha.
