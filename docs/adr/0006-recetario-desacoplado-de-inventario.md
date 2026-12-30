# ADR-0006: Recetario con fichas internas y vínculo opcional a Menú

- **Fecha:** 2026-12-21.
- **Estado:** Decisión de alcance aprobada por el PM, incluida la captura de fichas internas.

El apartado de acceso para Mesero se actualiza en el [ADR-0007](0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md). Esta ficha conserva la decisión original de Fase 6.

## Problema

El cliente necesita guardar fichas de preparación, incluidas recetas internas que pueden existir antes de que haya un producto comercial. Recetario debe tener permisos propios y funcionar con el servidor local. El módulo documenta el procedimiento y el rendimiento de cocina. El costeo y la automatización de existencias quedan para una decisión posterior.

## Alternativas

1. **Guardar la ficha en `apps/menu` o exigir un producto de Menú para cada receta.** Reutiliza la identidad comercial, pero obliga a crear productos para salsas, bases y pruebas que quizá nunca se vendan.
2. **Crear `apps/recipes` con fichas internas y un vínculo 1:1 opcional a Menú.** Permite registrar preparaciones desde el inicio y consultar el nombre y categoría comercial de las fichas vinculadas desde su fuente de verdad. El modelo mantiene una sola identidad visible por ficha y exige distinguir los dos casos al darla de alta.
3. **Introducir un motor de recetas integrado a Inventario.** Permitiría automatizar el consumo. Requiere acuerdos sobre conversiones, rendimiento y mermas para emitir movimientos confiables.

## Decisión

Adoptar la opción 2.

1. **Dependencias.** `recipes` usa `menu`, `accounts` y `audit`. Menú, Inventario y Órdenes conservan sus interfaces vigentes.
2. **Identidad.** Toda ficha tiene su propia PK `id`. Una ficha interna guarda un título y deja vacío el vínculo. Una ficha de Menú referencia un único `menu.Product` con `OneToOneField(null=True, on_delete=PROTECT)` y muestra su nombre y categoría. Cada producto admite una ficha, incluida una archivada. El tipo se fija al crear y las bajas son lógicas.
3. **Ingredientes.** `RecipeIngredient` conserva nombre, cantidad en texto, nota y posición dentro de la ficha. El modelo documenta preparaciones y carece de referencias a artículos o movimientos de almacén.
4. **Acceso.** Se conservan Admin y Gerente como responsables de gestión y Mesero como lector de fichas activas de Menú. La consulta de fichas internas se reserva provisionalmente a Admin y Gerente. Django Admin mantiene la consulta de solo lectura.
5. **Cambios auditados.** La ficha, sus ingredientes y su evento se escriben en la misma transacción. El evento identifica la ficha y el producto cuando existe vínculo. Los textos de cocina quedan en el Recetario.

## Consecuencias

Un PR de implementación puede incorporar el módulo después de integrar los planes. Las fichas internas se pueden registrar sin preparar el catálogo comercial. En fichas vinculadas, un cambio de nombre o categoría de Menú se refleja en la consulta. Archivar un producto o su categoría retira su ficha de la consulta de Mesero y permite que los responsables la sigan consultando.

Si el cliente solicita usar una ficha como ingrediente de otra, vincular posteriormente una ficha interna a Menú o generar consumos para Inventario, habrá que acordar esa evolución y su efecto sobre las fichas existentes.
