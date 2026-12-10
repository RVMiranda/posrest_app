# Plan Fase 2 — Auditoría persistente y trazabilidad

- **Fecha:** 3 de diciembre de 2026
- **Estado:** Implementación verificada localmente, pendiente de revisión e integración
- **Rama local:** `feat/audit-persistent-log`, desde `develop`
- **Depende de:** [Fase 1 — Fundamentos](fase-1-fundamentos.md)
- **Decisión:** [ADR-0004 — Auditoría persistente](../adr/0004-auditoria-persistente.md)
- **Evidencia:** [Reportes de Fase 2](../reports/fase-2/README.md)

## Objetivo

Preparar `apps/audit` como bitácora persistente de solo inserción en PostgreSQL. La fila de auditoría se registra en la transacción de la operación, con la misma marca temporal, y se puede consultar desde un panel autorizado. El logger `posrest.audit` emite el resumen después del commit.

## Orden de implementación

1. Definir `AuditEvent`, su migración inicial, las restricciones, los índices y la protección del historial con privilegios por tabla y trigger.
2. Implementar el servicio transaccional y probar que la operación y la auditoría comparten instante y fecha operativa en `America/Mexico_City`.
3. Ampliar `sync_roles` al catálogo de permisos por aplicación y habilitar la vista paginada y de solo lectura.
4. Validar en PostgreSQL 17 los escenarios normales, fallos, permisos de producción y consulta. Registrar evidencia antes de integrar.

El [plan técnico](fase-2/feature-audit-registro-persistente.md) define tipos, precondiciones de despliegue y pruebas. Las mutaciones existentes de `accounts` conservan temporalmente su logger y sirven como referencia de autorización. Fase 3 y Fase 4 usarán el servicio al incorporar sus propios eventos. Impresoras, modalidades de cobro e integración de cuentas se definen en sus entregas correspondientes.

## Cierre

- Migración sin deriva y validada en instalación limpia y actualización.
- Pruebas de rollback, privilegios y trigger con conexiones de PostgreSQL adecuadas, más casos de medianoche, autorización y paginación.
- Ruff, comprobaciones de Django, prueba de migraciones y CI en verde. Evidencia en el reporte de la fase.
