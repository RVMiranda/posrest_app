# Plan Fase 4 — Operación esencial: órdenes, comandas, excepciones y cobros (`apps/orders`)

- **Fecha:** 3 de diciembre de 2026
- **Estado:** Propuesto para revisión
- **Depende de:** [Fase 1](fase-1-fundamentos.md), [Fase 2 — Auditoría](fase-2-auditoria.md) y [Fase 3 — Catálogos](fase-3-catalogos.md)
- **Requisitos funcionales:** [Órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md) · [Roles e integridad](../requirements/roles-e-integridad.md)
- **Reportes de la fase:** [docs/reports/fase-4/](../reports/fase-4/README.md)

## 1. Objetivo

Conectar `accounts`, `audit`, `tables` y `menu` dentro de `apps/orders` para operar el flujo completo del restaurante (`mesa → orden → comanda impresa → entrega por entrada → excepciones auditadas → cierre y cobro parcial/total`), de forma secuencial y preparada para futuras adaptaciones (impresora térmica Ethernet, rol `Cocinero`/KDS, rol `Cajero`, caja en Fase 5 y PIN por acción).

## 2. Regla estricta de orden (grafo lineal de migraciones)

Las entregas de Fase 4 modifican `apps/orders` y **deben integrarse en `develop` de manera secuencial** (una rama/PR a la vez) para evitar divergencias en el grafo de migraciones y conflictos en `services.py`.

## 3. Planes de funcionalidad de la fase

| Orden | Plan | Rama sugerida desde `develop` | Alcance |
| --- | --- | --- | --- |
| Referencia | [feature-orders-primer-flujo.md](fase-4/feature-orders-primer-flujo.md) | — | Visión funcional integral del primer flujo, criterios de impresión e integridad. |
| 1 | [feature-orders-captura-y-comandas.md](fase-4/feature-orders-captura-y-comandas.md) | `feat/orders-capture-tickets` | `Order`, `OrderItem` (snapshot de nombre/precio), `KitchenTicket` idempotente, entrega por entrada, polling ligero de mesas y adaptador de impresión V1 (`@media print`). |
| 2 | [feature-orders-excepciones-y-auditoria.md](fase-4/feature-orders-excepciones-y-auditoria.md) | `feat/orders-exceptions-audit` | Inmutabilidad de entradas enviadas/entregadas, retiro con motivo obligatorio (`CheckConstraint`), permiso `orders.cancel_sent_item` y auditoría silenciosa. |
| 3 | [feature-orders-cierre-y-cobros.md](fase-4/feature-orders-cierre-y-cobros.md) | `feat/orders-close-payments` | Cierre de orden, `OrderPayment`, `sin_pago`/`pago_parcial`/`pagado`, idempotencia y prevención de sobrecobro concurrente (tras confirmar reglas finales con el cliente). |

## 4. Criterios de cierre

- Pruebas de concurrencia, idempotencia y rollback verificadas con conexiones independientes a PostgreSQL.
- `ruff check .`, `manage.py check`, `manage.py check --deploy` y `makemigrations --check --dry-run` en verde.
- Evidencia registrada por entrega en [docs/reports/fase-4/](../reports/fase-4/README.md).
