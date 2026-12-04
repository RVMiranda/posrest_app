# ADR-0004: Auditoría persistente y fecha operativa compartida

- **Fecha:** 2026-12-03
- **Estado:** Aprobado para Fase 2

## Problema

Las operaciones críticas del restaurante necesitan evidencia durable, protegida de cambios ordinarios y con la misma fecha operativa que la transición que auditan.

## Alternativas consideradas

1. Solo emitir al logger después del commit. Mantiene bajo el costo de integración y depende de la conservación de logs.
2. Guardar el evento en la misma transacción en PostgreSQL y conservar el logger como salida posterior al commit. Permite consultar el historial y comprobar consistencia entre los dos registros.
3. Escribir en un sistema externo. Añade otro servicio y exige decidir cómo reconciliar fallos entre ambos sistemas.

## Decisión

PostgreSQL conserva la bitácora oficial de solo inserción. La operación y el evento comparten transacción e instante. El filtro de fecha operativa usa `America/Mexico_City` sobre ese instante. El rol migrador posee la tabla. El rol cotidiano puede insertar y consultar, con un trigger adicional contra modificaciones y eliminaciones ordinarias. `posrest.audit` emite un resumen tras el commit.

## Justificación

La decisión aprovecha la transacción local de PostgreSQL y la separación de credenciales existente. Un solo instante evita diferencias entre el historial de auditoría y la fecha operativa de las acciones que pueden atravesar la medianoche.

## Consecuencias

Fase 2 entrega la base sin conectar las mutaciones de cuentas existentes. Las apps futuras consumen el contrato de auditoría al implementar sus operaciones. El mantenimiento privilegiado y la retención requieren un procedimiento aprobado. El [plan técnico](../plans/fase-2/feature-audit-registro-persistente.md) detalla los controles y la evidencia de cierre.
