# Plan Fase 6 — Recetario (`apps/recipes`)

- **Fecha:** 21 de diciembre de 2026.
- **Estado:** Plan ajustado con las aclaraciones del PM, listo para revisión de la documentación.
- **Depende de:** [Fase 1](fase-1-fundamentos.md), [Fase 2 — Auditoría](fase-2-auditoria.md) y [Fase 3 — Catálogos](fase-3-catalogos.md).
- **Requisitos:** [Recetario](../requirements/recetario.md) · [Roles e integridad](../requirements/roles-e-integridad.md).
- **ADR:** [ADR-0006](../adr/0006-recetario-desacoplado-de-inventario.md).
- **Evidencia:** [Reportes de Fase 6](../reports/fase-6/README.md).

## 1. Objetivo

Incorporar `apps/recipes` para guardar, consultar e imprimir recetas internas y fichas de platillos de Menú. Cada ficha conserva el procedimiento, ingredientes ordenados de texto libre, rendimiento, tiempo, indicaciones y comentarios. Recetario funciona como módulo de documentación de cocina independiente del control de existencias y de la emisión de comandas.

## 2. Reglas transversales

1. **Una ficha, una identidad.** La ficha interna lleva título propio. La ficha vinculada obtiene su nombre y categoría de Menú mediante una relación 1:1 opcional. Las bajas son lógicas y las ediciones validan `expected_updated_at`.
2. **Permisos.** Administrador y Gerente gestionan todas las fichas. Mesero conserva lectura e impresión de las fichas activas de Menú. Aplicar el [alcance provisional](../requirements/recetario.md#3-decisiones-abiertas-y-evolución) de fichas internas y del selector.
3. **Consistencia.** Cambios de ficha, ingredientes y auditoría se confirman en una transacción con el mismo instante operativo.
4. **Consulta con volumen.** Listar primero las altas más recientes en orden estable por `id DESC` y recorrer el catálogo por cursor. Buscar ingredientes en la base de datos y medir primera página y páginas profundas.
5. **Operación local.** Capturar, quitar y reordenar filas, consultar e imprimir con HTML funcional sin JavaScript. Los controles enriquecidos y estilos se sirven localmente.

## 3. Entregas

| Orden | Rama desde `develop` | Alcance | Prerrequisito |
| --- | --- | --- | --- |
| 0 | `docs/fase-6-recetario-planes` | ADR, requisitos y planes de esta fase. | Revisión de la documentación. |
| 1 | `feat/recipes-module` | [Módulo de Recetario](fase-6/feature-recipes-modulo.md), permisos, auditoría, listado, formularios, impresión, Django Admin y pruebas. | Planes integrados en `develop`. |

## 4. Criterios de cierre

- Suite completa en PostgreSQL 17.12, con creación interna, unicidad del vínculo, conflicto de altas sobre el mismo producto, versiones obsoletas, auditoría transaccional y acceso por rol en listado, detalle e impresión.
- Instalación limpia y actualización desde `develop` con roles PostgreSQL separados. Ejecutar `migrate` antes de `sync_roles` y verificar los permisos del rol cotidiano.
- Pruebas de navegador a 1440, 1280 y 390 px con tráfico externo bloqueado. Verificar el editor con y sin JavaScript, la ficha imprimible y la recuperación ante conflictos.
- Medición de consultas y planes de PostgreSQL con datos de prueba de volumen representativo. Registrar el resultado con `check`, `makemigrations --check --dry-run`, Ruff, `git diff --check`, `check --deploy` y CI en el [reporte de la fase](../reports/fase-6/README.md).
