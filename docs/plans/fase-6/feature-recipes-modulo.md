# Plan técnico — Módulo de Recetario (`apps/recipes`)

- **Fecha:** 21 de diciembre de 2026.
- **Fase:** [Fase 6 — Recetario](../fase-6-recetario.md) (un PR de implementación).
- **Rama:** `feat/recipes-module` desde `develop`, tras integrar `docs/fase-6-recetario-planes`.
- **Referencias:** [ADR-0006](../../adr/0006-recetario-desacoplado-de-inventario.md) · [Requisitos de Recetario](../../requirements/recetario.md).

## 1. Modelo e integridad en PostgreSQL

Registrar `apps/recipes` con `Recipe` y `RecipeIngredient`, ambos con `default_permissions = ()`. La migración inicial depende de la migración vigente de Menú. Las operaciones en Recetario usan los servicios de Cuentas y Auditoría. Inventario y Órdenes quedan fuera del grafo del módulo.

### `Recipe`

| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `id` | PK automática | Identidad de la ficha y clave de paginación. |
| `menu_product` | `OneToOneField("menu.Product", on_delete=PROTECT, null=True, blank=True, related_name="recipe")` | Sin valor en las internas. En las fichas de Menú, la unicidad abarca fichas activas e inactivas. La FK ya aporta el índice único. |
| `internal_title` | `CharField(max_length=160, blank=True, default="")` | Obligatorio y recortado en fichas internas. Cadena vacía en las vinculadas, que muestran el nombre y categoría vigentes de Menú. |
| `servings` | `DecimalField(max_digits=8, decimal_places=2)` | Finito, `0 < servings <= 999999.99` y hasta dos decimales en la entrada. |
| `servings_unit` | `CharField(max_length=40, default="porciones")` | Unidad de rendimiento recortada y con texto. |
| `prep_time_minutes` | `PositiveIntegerField()` | De 1 a 10 080 minutos. |
| `preparation` | `TextField()` | Texto obligatorio, hasta 10 000 caracteres en el servicio. |
| `indications`, `comments` | `TextField(blank=True, default="")` | Textos opcionales, hasta 4 000 caracteres cada uno en el servicio. |
| `is_active` | `BooleanField(default=True)` | Baja lógica. |
| `created_at`, `updated_at` | `DateTimeField()` | Instantes asignados por el servicio. `updated_at` se usa para control optimista y coincide con la fecha del evento de auditoría de cada mutación. |

- `CheckConstraint` para la exclusividad entre `menu_product` e `internal_title`. Una fila interna exige título no blanco y FK nula y una fila de Menú exige FK presente y título interno vacío. El tipo se deriva de la FK. El título interno es editable y la identidad se mantiene en `id`.
- Aplicar en BD cotas de rendimiento y tiempo y restricciones de texto no blanco para unidad, título interno y preparación. En campos de una línea, comprobar que los extremos no tengan espacios. Para preparación, comprobar que exista contenido fuera de clases de espacio, incluidos tabuladores y saltos de línea. El servicio recorta, valida escalas y rechaza `\x00` antes de persistir. Conservar saltos de línea dentro del procedimiento.
- Declarar permisos explícitos `view_recipe` y `manage_recipes` en `Recipe.Meta`.
- Usar `models.Index(fields=("-id",), condition=Q(is_active=True), name="recipes_active_id_idx")` para el recorrido de fichas activas. El listado general reutiliza la B-tree de la PK. Declarar el campo real `id` en el índice.

### `RecipeIngredient`

| Campo | Tipo y restricciones |
| --- | --- |
| `recipe` | FK a `Recipe` con `CASCADE` y `related_name="ingredients"`. Las filas se mantienen como parte de la ficha. |
| `display_order` | Entero entre 1 y 100. `UniqueConstraint(fields=("recipe", "display_order"), name="recipes_ingredient_unique_order")`. |
| `name` | `CharField(max_length=120)`, obligatorio y recortado. |
| `quantity_text` | `CharField(max_length=60)`, obligatorio y recortado. |
| `notes` | `CharField(max_length=160, blank=True, default="")`, recortado. |

La restricción de posición y unicidad acota los ingredientes en BD y da un índice para leerlos por ficha en `display_order ASC`. Validar también texto obligatorio y canónico en BD para `name` y `quantity_text`. El **mínimo de un ingrediente válido** y el orden contiguo `1..N` se garantizan en el servicio dentro de la transacción de guardado. La baja lógica y la edición del vínculo fijo se aplican por las rutas y servicios autorizados.

## 2. Acceso y servicios

- Sincronizar por tupla `("recipes", "recipe", "view_recipe")` y `("recipes", "recipe", "manage_recipes")` en `apps/accounts/services.py`. Admin y Gerente reciben ambos y Mesero recibe `view_recipe`. Toda entrada valida sesión activa, rol permitido y permiso explícito mediante los mismos predicados. Mesero recibe `403` en gestión aun con permisos residuales.
- En listado, búsqueda, detalle e impresión usar un selector de visibilidad compartido. Admin y Gerente pueden ver todas las fichas. Mesero ve solo fichas vinculadas activas de producto y categoría activos. El acceso directo a una ficha fuera de ese alcance devuelve `404`. `Product.is_available` expresa disponibilidad temporal de venta y queda fuera de esa comprobación. Aplicar `never_cache` a las vistas protegidas.
- Registrar ambos modelos en Django Admin con `ReadOnlyAdminMixin`. Administrador abre listado y detalle mediante GET (incluida la ruta `change` en solo lectura). Alta, guardado y borrado quedan denegados.

### Altas y selección de producto

1. `create_recipe` valida la autorización, la combinación de título/vínculo y los campos e ingredientes antes de escribir. Para la opción interna guarda la ficha sin consultas ni bloqueos a Menú.
2. En la variante de Menú, la lista inicial ofrece productos **activos, en categorías activas y sin ficha**, conforme al criterio provisional del PM. Buscar y servir opciones en el servidor de forma acotada (hasta 25 resultados por consulta, en orden `name, id`). Mantener la búsqueda utilizable sin JavaScript. Al guardar, validar la forma del identificador independientemente del filtro aplicado a las opciones del GET.
3. Dentro de `transaction.atomic()`, bloquear la fila de `Product` y luego su `Category` con `select_for_update(no_key=True)`, sin bloquear relaciones mediante joins. Revalidar existencia, actividad y ausencia de receta. Si el producto quedó ocupado o cambió su elegibilidad desde que se mostró, responder `409` con un mensaje específico y conservar lo capturado. El caso de identificador mal formado devuelve error de formulario. Conservar la restricción única como última garantía y traducir únicamente el conflicto de esa restricción desde un savepoint.
4. Guardar ficha e ingredientes ordenados con `bulk_create` y registrar `recipe_created` con el mismo instante de creación. Todo se revierte si falla la auditoría.

### Edición, baja y reactivación

1. `update_recipe` y `set_recipe_active` bloquean la ficha y validan `expected_updated_at` antes de mutar. Una versión obsoleta devuelve `409` y mantiene los datos enviados para revisión. La UI pide recargar antes de aplicar cambios mediante una versión nueva.
2. `update_recipe` compara los valores normalizados y los ingredientes en orden. Un guardado idéntico con versión vigente devuelve la ficha sin cambio ni evento. Si cambia la lista, sustituye sus filas dentro de la transacción y vuelve a numerarlas de `1..N`. El título interno se puede editar. El tipo y `menu_product` se fijan en el alta.
3. `set_recipe_active` guarda el booleano validado y audita la transición. Si la versión es vigente y el estado ya coincide, devuelve el resultado guardado. Una reactivación de una ficha vinculada a Menú inactivo permite su gestión interna; su visibilidad operativa sigue el selector.
4. En detalle e impresión, cargar producto y categoría con la ficha y los ingredientes en una consulta separada y ordenada. Para servir una revisión coherente durante una edición concurrente, comprobar la versión y visibilidad después de cargar las filas. Si cambiaron, volver a leer una vez y, ante otro cambio, ofrecer recargar.

## 3. Contrato de auditoría

Agregar las acciones a `apps/audit/contracts.py`. Entidad `recipe`, `entity_id=recipe.id`, actor humano, `order_id` prohibido, motivo ausente e instante compartido con la mutación. Para todas las acciones, `requires_all_metadata=True` y `optional_metadata_types={"product_id": int}`. La aplicación agrega `product_id` solo si existe el vínculo y deriva `recipe_type` como `internal` o `menu`. Omitir títulos, textos de preparación, ingredientes y comentarios.

| Acción | Transición | Claves requeridas |
| --- | --- | --- |
| `recipe_created` | `None → active` | `recipe_type: str`, `ingredient_count: int` |
| `recipe_updated` | Conserva `active` o `inactive` | `recipe_type: str`, `ingredient_count: int` |
| `recipe_deactivated` | `active → inactive` | `recipe_type: str` |
| `recipe_reactivated` | `inactive → active` | `recipe_type: str` |

## 4. Listado, orden y rendimiento

- Orden de altas más recientes por `ORDER BY id DESC` en todos los filtros. Usar un cursor firmado ligado a los filtros normalizados y al alcance de visibilidad, con `id < último_id` y consulta de `25 + 1` filas. Conservar filtros al avanzar y permitir volver al inicio. Validar el cursor y volver al inicio al cambiar filtros. El listado en vivo puede reflejar cambios de estado entre consultas. Su clave de orden permanece fija aunque se edite una receta.
- Buscar por título interno o nombre comercial y por ingrediente mediante `Exists` correlacionado por `recipe_id`. Así cada ficha se devuelve una vez aunque coincidan varios ingredientes. Cargar solo los campos del listado y resolver producto/categoría en la misma consulta. Filtros por tipo y estado para Admin/Gerente. Seleccionar una categoría aplica a fichas de Menú. Normalizar y acotar el texto de búsqueda a 120 caracteres.
- El cursor evita recorrer páginas con `OFFSET` y evita contar el total en cada solicitud. Medir por separado el listado activo y el histórico, y la búsqueda por texto libre, que puede requerir más trabajo. Ejecutar `EXPLAIN (ANALYZE, BUFFERS)` en PostgreSQL 17.12 con datos sintéticos, primera página y cursor profundo, categorías y términos frecuentes y raros. Un volumen inicial de prueba de 10 000 fichas y 100 000 ingredientes permite comparar planes sin asumir que ese sea el volumen del cliente. Ajustar índices de búsqueda solo si la medición muestra un cuello de botella. [Orden e índices B-tree](https://www.postgresql.org/docs/17/indexes-ordering.html) · [Límites y desplazamiento](https://www.postgresql.org/docs/17/queries-limit.html)

## 5. Rutas e interfaz

| Ruta | Método | Operación |
| --- | --- | --- |
| `/recipes/` | GET | Listado, búsqueda y paginación por cursor. |
| `/recipes/new/` | GET/POST | Selección de tipo y alta. Búsqueda acotada de candidatos cuando se elige vincular. |
| `/recipes/<int:pk>/` | GET | Ficha con título visible, rendimiento, tiempo, ingredientes y procedimiento. Mostrar categoría si proviene de Menú. |
| `/recipes/<int:pk>/edit/` | GET/POST | Edición con versión y errores de validación. |
| `/recipes/<int:pk>/state/` | POST | Baja o reactivación con CSRF y versión. |
| `/recipes/<int:pk>/print/` | GET | Ficha imprimible con el mismo alcance de acceso que el detalle y CSS local `@media print`. El menú de impresión del navegador funciona con JavaScript desactivado. |

- Incorporar **Recetario** a la navegación para quienes cumplen `can_view_recipes`, incluido Mesero desde Servicio. Exponer acciones de gestión según `can_manage_recipes`.
- Usar `formset_factory` con `can_order=True`, `can_delete=True`, `min_num=1`, `max_num=100`, `validate_min=True`, `validate_max=True` y `absolute_max=200`. Al guardar, ignorar filas vacías o eliminadas, exigir posiciones positivas y únicas en las filas útiles, ordenar por `ORDER` y reasignar `display_order` desde 1. El techo de formularios incluye filas marcadas para eliminar y acota el trabajo antes de validar la lista útil.
- Sin JavaScript, **Agregar fila** es un POST de interfaz con CSRF que agrega una fila al formulario ligado y conserva los valores, marcas de borrado, selección de producto y `expected_updated_at`. Las acciones de búsqueda del selector que mantengan una edición abierta conservan esos mismos datos. Tales acciones vuelven a renderizar sin llamar a los servicios de escritura. Reordenar con un campo de posición y retirar con la casilla **Quitar**. Mantener los errores al validar el guardado.
- Con JavaScript, los controles locales de agregar, quitar y mover actualizan `TOTAL_FORMS`, `ORDER` e índices de entrada para enviar el mismo contrato. Usar plantillas Django con escape de HTML y CSS compartido. [Orden, borrado y límites en formsets](https://docs.djangoproject.com/en/5.2/topics/forms/formsets/)

## 6. Verificación de implementación

1. **Modelo y BD.** Probar dos fichas internas y dos intentos de vincular el mismo producto, incluso si la ficha previa está inactiva. Probar FK protegida, exclusividad de título/vínculo, números no finitos o fuera de rango y posiciones duplicadas o fuera de `1..100`. Probar como validación de servicio el mínimo de ingredientes, caracteres nulos, texto blanco y escala excesiva.
2. **Concurrencia.** Probar con conexiones independientes dos altas de Menú con formularios abiertos antes de guardar. Verificar un alta, un `409`, un solo evento y datos de formulario conservados. Cubrir también la baja de producto o categoría entre selección y guardado, la edición con versión obsoleta y una lectura durante un reemplazo de ingredientes.
3. **Permisos.** Verificar búsqueda, detalle e impresión de fichas internas y de Menú por rol. Probar producto temporalmente no disponible, producto o categoría inactivos, receta inactiva, accesos directos y permisos residuales. En Admin comprobar GET de listado/detalle `200` con el Administrador y rechazo de POST de edición y acciones de alta/borrado.
4. **Auditoría.** Probar las cuatro transiciones para ambos tipos, metadatos sin textos libres, producto presente solo en fichas vinculadas y rollback de ficha e ingredientes si falla el evento.
5. **Consultas y navegación.** Verificar consultas acotadas al aumentar fichas o ingredientes, cursor inválido, cambio de filtros, coincidencia por varios ingredientes y altas nuevas entre páginas. Registrar los planes de ejecución y sus límites.
6. **Interfaz.** Con y sin JavaScript, probar agregar, quitar, reordenar, guardar, límites, error en una fila y conservación de la versión. Revisar nombres largos, teclado e impresión a 1440, 1280 y 390 px con tráfico externo bloqueado.
7. **Entornos.** Probar instalación limpia y actualización desde `develop` con roles separados y ejecutar `migrate` antes de `sync_roles`. Confirmar DML del rol cotidiano en Recetario y los permisos existentes de Auditoría e Inventario. Ejecutar suite completa en PostgreSQL 17.12, `check`, `makemigrations --check --dry-run`, Ruff, `git diff --check`, `check --deploy` y CI. Registrar resultados en `docs/reports/fase-6/verificacion-recetario.md`.
