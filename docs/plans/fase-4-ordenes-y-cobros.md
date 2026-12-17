# Plan Fase 4 — Órdenes, comandas, excepciones y cobros

- **Fecha:** 11 de diciembre de 2026
- **Estado:** Fase 4 completa e integrada en `develop` (`3728f66`, PRs #8 a #15, incluyendo Área de trabajo del mesero, comprobantes de pago y ajuste de demostración). Refinamientos operativos de Prioridad 1 planificados en [Refinamiento P1](refinamiento-p1.md).
- **Depende de:** [Fase 1](fase-1-fundamentos.md), [Fase 2 — Auditoría](fase-2-auditoria.md) y [Fase 3 — Catálogos](fase-3-catalogos.md).
- **Requisitos:** [Órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md) · [Roles e integridad](../requirements/roles-e-integridad.md).
- **Reportes:** [Fase 4](../reports/fase-4/README.md).

## 1. Objetivo

Conectar `accounts`, `audit`, `tables` y `menu` en `apps/orders` para capturar pedidos, imprimir comandas, registrar entregas y excepciones, y liquidar cuentas abiertas o cerradas con subpagos mixtos.

## 2. Reglas transversales

1. **Una orden vigente por mesa.** Una orden `open` o `closed` cuyo cobro siga `unpaid` o `partial` ocupa la mesa. Aplicar unicidad parcial sobre `table` con ese predicado desde PR 1. `paid` exige `closed`; su transición atómica libera la mesa. Cancelar una orden completa libera la mesa mediante una transición explícita y auditada. La anulación de un cobro histórico conserva el historial y deja el importe por conciliar.
2. **Estado de cocina y estado financiero.** El cierre manual detiene nuevos pedidos y permite cobrar. La liquidación directa puede cerrar automáticamente. Reabrir requiere permiso, motivo y PIN propio, y nunca reabre una orden liquidada. El cierre programado por horario queda para una fase posterior.
3. **Autorización por operación.** Comprobar sesión, usuario activo, rol, permiso granular y política de acceso a la orden en vistas y servicios. Centralizar el alcance por objeto y aplicarlo al tablero, detalle, impresión, fragmentos y mutaciones. Mantener `default_permissions = ()`, permisos expresos en `Order.Meta`, triples de `sync_roles` y Admin de solo lectura para Administrador. Verificar permisos en bases nuevas y existentes con `migrate` seguido de `sync_roles`.
4. **Auditoría transaccional.** Registrar en `AUDIT_ACTIONS` las acciones según cada plan, con etiqueta en español, actor humano, `entity_id` de la entidad e `order_id` de su orden (también en eventos de la propia orden). Compartir transacción e instante con el cambio real. Usar listas cerradas de metadata, motivos codificados e importes como cadenas decimales. Excluir PIN, hash, notas libres y datos bancarios. `posrest.audit` emite éxito después del commit. Denegaciones operativas van al logger con campos mínimos y sin éxito persistente. Gerente y Administrador conservan el acceso previsto a la bitácora.
5. **Bloqueos y consistencia.** Apertura bloquea `Table` y luego la orden vigente, si existe. Las mutaciones de orden bloquean `Order` y luego sus filas hijas por PK cuando corresponda. Captura bloquea después `Product → Category` para revalidar disponibilidad y congelar precio y nombre. Los flujos que empiezan por `Order` no adquieren después un bloqueo explícito sobre `Table`. Las consultas de saldos y asignaciones se hacen tras bloquear `Order`. Traducir únicamente colisiones esperadas por restricción y usar savepoint para recuperar la transacción.
6. **Exactitud monetaria.** Usar `Decimal` o centavos enteros para reparto. Cada almacenaje monetario tiene su propia cota finita acorde con su precisión. La cota del precio unitario del catálogo no es la del total de una orden; definir y probar límites de cantidad, subtotal e importe contra la precisión de los campos.
7. **Idempotencia.** Las solicitudes de emisión y de cobro se identifican por intención. Una repetición equivalente devuelve el resultado original sin duplicar efectos. Una clave reutilizada con datos distintos produce conflicto. El servidor verifica permisos también al servir un resultado anterior.

## 3. Entregas secuenciales

| Orden | Plan | Rama desde `develop` | Alcance |
| --- | --- | --- | --- |
| Referencia | [Primer flujo](fase-4/feature-orders-primer-flujo.md) | — | Guía de lectura y validación horizontal. |
| 1 | [Captura y comandas](fase-4/feature-orders-captura-y-comandas.md) | `feat/orders-capture-tickets` | Ocupación de mesa, captura con precio congelado, comanda idempotente, impresión y registro de entregas. |
| 2 | [Excepciones y auditoría](fase-4/feature-orders-excepciones-y-auditoria.md) | `feat/orders-exceptions-audit` | Retiro autorizado de entradas enviadas, política de saldo y motivos auditados. |
| 3 | [Cierre y cobros](fase-4/feature-orders-cierre-y-cobros.md) | `feat/orders-close-payments` | Cierre, reapertura con PIN, división mixta, reservas, liquidación con PIN y cancelaciones auditadas de órdenes y pagos con motivos confirmados. |
| 4 | [Área de trabajo del mesero](fase-4/feature-orders-workspace.md) | `feat/orders-workspace` | Pestañas superiores (`Mesas`, `Productos`, `Comandas`), filtros locales, panel lateral persistente con flujo completo incluyendo cobro. |

Cada rama parte de `develop` después de integrar la entrega anterior (**Flujo A** aprobado por el PM: primero lógica de cobros en PR 3, después interfaz unificada en PR 4). Así se conserva el grafo de migraciones y se evita editar vistas y plantillas dos veces.

## Mejora de interfaz del mesero

El [área de trabajo del mesero](fase-4/feature-orders-workspace.md) incorpora en el PR 4 las operaciones de las primeras tres entregas. Consultar la [matriz de pruebas](fase-4/test-orders-workspace.md) y su [reporte de verificación](../reports/fase-4/verificacion-area-trabajo-mesero.md).

El [ajuste de impresiones](fix-impresiones/fix-orders-impresion-de-tickets.md) documenta el ticket de cuenta pagada y la comanda de cocina como una entrega acotada sobre esta fase.

El [ajuste de Servicio para la demostración](fase-4/fix-orders-demo-flow.md) abarca la estructura de cobros, los importes en formularios, el retorno a Mesas, las comandas del día y el acceso del mesero.

## 4. Criterios de cierre

- Verificar en PostgreSQL 17 ocupación de mesa, bloqueos con conexiones independientes, colisiones e idempotencia, exactitud monetaria, permisos por objeto, PIN y rollback de operaciones y auditoría. Probar cambios de día operativo en `America/Mexico_City`.
- Ejecutar `ruff check backend infra/postgres`, `manage.py check`, `manage.py check --deploy`, `makemigrations --check --dry-run` y CI. Registrar evidencia por entrega, con prueba del ticket y del flujo sin Internet en el entorno operativo.
