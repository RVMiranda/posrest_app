# Guía de Fase 4 · Primer flujo de órdenes y comandas

- **Base:** `develop` en `132bee5`, con los catálogos de Fase 3 integrados.
- **Fuentes vigentes:** [Requisitos](../../requirements/ordenes-y-comandas.md) y [plan maestro](../fase-4-ordenes-y-cobros.md).

| Entrega | Qué validar de punta a punta |
| --- | --- |
| [Captura, comandas y entregas](feature-orders-captura-y-comandas.md) | Una mesa vigente recupera su misma orden. Una comanda contiene únicamente entradas nuevas. Un fallo de impresión conserva el documento original para confirmación o reimpresión. |
| [Excepciones y auditoría](feature-orders-excepciones-y-auditoria.md) | El retiro se autoriza en servidor, conserva el historial y aplica el ajuste de cuenta previsto. La bitácora queda fuera de la operación diaria del mesero. |
| [Cierre y cobros](feature-orders-cierre-y-cobros.md) | Una cuenta cerrada puede seguir por cobrar y ocupar la mesa. Cobrar una cuenta abierta no exige cierre previo. Una división mixta conserva reservas, importes liquidados y trazabilidad de unidades. |

Probar primero un ticket representativo en la estación e impresora previstas. Registrar qué señal aporta el equipo real y dónde sigue siendo necesaria la confirmación del operador.
