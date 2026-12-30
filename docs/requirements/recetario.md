# Requisitos operativos — Recetario (`apps/recipes`)

- **Fecha:** 21 de diciembre de 2026.
- **Estado:** Alcance base confirmado por el PM, incluida la captura de recetas internas. Criterios provisionales identificados abajo.
- **Referencias:** [ADR-0006](../adr/0006-recetario-desacoplado-de-inventario.md) · [ADR-0007, permisos vigentes para Refinamiento P2](../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md) · [Plan de Fase 6](../plans/fase-6-recetario.md) · [Roles e integridad](roles-e-integridad.md).

## 1. Requisitos y reglas confirmadas

1. **Fichas y relación con Menú**
   - El Recetario es un espacio de consulta y captura para guardar recetas. Una **receta interna** tiene título propio y puede registrarse aunque todavía no exista un platillo en Menú. Esto cubre preparaciones como salsas, bases y pruebas.
   - Una **receta de Menú** se vincula a un producto existente. Cada producto admite como máximo una ficha, incluso cuando esta se da de baja. El nombre y la categoría mostrados provienen del producto, y la ficha se puede editar o reactivar.
   - En esta entrega el tipo se elige al crear la ficha. Las bajas de recetas son lógicas.
2. **Contenido**
   - **Ingredientes.** De 1 a 100 filas de texto libre con nombre, cantidad o medida (por ejemplo, «250 g», «2 piezas» o «Al gusto») y nota opcional. El orden capturado se conserva en consulta e impresión.
   - **Preparación.** Procedimiento obligatorio. **Tiempo.** Duración estimada en minutos, como entero positivo. **Rendimiento.** Cantidad positiva con unidad de texto, inicialmente «porciones».
   - **Indicaciones.** Texto opcional para notas técnicas de emplatado, temperatura o ingredientes relevantes. **Comentarios.** Observaciones operativas opcionales.
3. **Límites del módulo**
   - Las fichas y los ingredientes se gestionan en Recetario. La captura y consulta de recetas son independientes de existencias, kardex, mermas y emisión de comandas.
4. **Permisos**
   - **Administrador y Gerente** consultan todas las fichas y pueden crearlas, editarlas, desactivarlas, reactivarlas e imprimirlas.
   - **Mesero** **no tiene acceso al Recetario de ninguna manera** (decisión definitiva del cliente comunicada el 28 de diciembre de 2026; pendiente de aplicar en [PR 1 de Refinamiento P2](../plans/refinamiento-p2/fix-recipes-acceso-mesero.md) y [ADR-0007](../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md)). Cualquier intento de consulta o gestión debe recibir `403` y el enlace se oculta en la navegación.
   - **Django Admin** ofrece consulta de solo lectura exclusiva para Administrador.
5. **Consulta y captura**
   - Listado por altas más recientes, con búsqueda por título interno, nombre de platillo o ingrediente. Administrador y Gerente pueden filtrar por tipo y estado. El filtro de categoría selecciona fichas de Menú.
   - El alta ofrece **Receta interna** y **Vincular a producto**. Como criterio provisional, el selector muestra únicamente productos y categorías activos sin ficha asociada. La disponibilidad temporal para vender un producto es independiente de su elegibilidad para documentar su receta.
   - Agregar, quitar y reordenar ingredientes, guardar y consultar la ficha imprimible son flujos HTML completos. Los controles con JavaScript usan activos locales. La impresión funciona mediante el navegador de la estación conectada al servidor local.

## 2. Integración con los módulos existentes

| Módulo | Relación con `apps/recipes` |
| --- | --- |
| Cuentas | `recipes.view_recipe` y `recipes.manage_recipes` se sincronizan mediante `sync_roles`. |
| Auditoría | Alta, edición, baja y reactivación se registran con el mismo instante y en la misma transacción. |
| Menú | `Recipe.menu_product` es opcional, único cuando se asigna y protegido por `PROTECT`. |
| Inventario y Órdenes | Dependencias excluidas del módulo de Recetario. |

## 3. Decisiones abiertas y evolución

- Validar con el cliente si desea ajustar qué productos son elegibles para el vínculo de una receta al Menú. Mientras tanto, aplica el criterio provisional de consulta y captura de este documento.
- El vínculo de ingredientes con Inventario para costeo o descuento, la composición de recetas mediante referencias entre fichas y las fotografías de emplatado son posibles extensiones posteriores.
