# Puntos por confirmar — Fase 4 · Cierre, cobros y cancelaciones

Fecha: 11 de diciembre de 2026  
Rama de origen: `feat/orders-close-payments`  
Referencia técnica: [Verificación de cierre y cobros](verificacion-cierre-y-cobros.md)

Este documento concentra las observaciones no bloqueantes detectadas durante la auditoría del PR 3 y los puntos operativos que siguen pendientes de confirmación con el cliente o con el PM antes de congelar reglas definitivas.

## 1. Observaciones técnicas de auditoría (sistema)

| # | Tema | Estado actual en PR 3 | Decisión pendiente |
| --- | --- | --- | --- |
| 1 | Acceso a `/orders/payments/history/` | La vista exige `orders.void_settled_payment`, por lo que únicamente el rol `Gerente` puede consultar el historial de cobros (ni `Administrador` ni `Mesero` tienen acceso). | Confirmar si `Administrador` debe poder consultar `/orders/payments/history/` en solo lectura (separando un permiso de consulta) o si permanece reservado exclusivamente al `Gerente`. |
| 2 | Consulta de subpagos en Django Admin | `Order`, `OrderItem`, `KitchenTicket` y `KitchenPrintAttempt` están registrados en solo lectura en `apps/orders/admin.py`; `OrderPayment`, `OrderPaymentItem` y `OperatorPinAttempt` no están registrados. | Confirmar si el `Administrador` necesitará consultar `OrderPayment` y `OrderPaymentItem` en modo solo lectura dentro de Django Admin para soporte técnico o si basta con las vistas operativas y `/audit/`. |
| 3 | Activación por defecto de retiros enviados | `ORDER_SENT_ITEM_CANCELLATION_ENABLED = True` en `config/settings/base.py` tras confirmarse con el cliente las cancelaciones y sus motivos de catálogo, siempre protegido por PIN operativo y auditoría. | Confirmar antes del paso a producción si el retiro de entradas enviadas se mantiene activo para `Mesero`, `Gerente` y `Administrador` o si requiere restricción adicional por rol o por ventana de tiempo. |

## 2. Puntos pendientes de confirmación con el cliente

Los requisitos detallados viven en [órdenes, comandas y cobro](../../requirements/ordenes-y-comandas.md) y [roles e integridad](../../requirements/roles-e-integridad.md). Se resumen aquí los que impactan directamente el flujo de cierre, cobros y cancelaciones:

1. **Devolución de dinero y conciliación:** Definir el procedimiento operativo y contable tras anular un pago liquidado (actualmente la orden pasa a estado `En revisión` y bloquea nuevos cobros, sin registrar devolución de efectivo ni cancelar la orden completa).
2. **Alcance definitivo de reapertura y cobros del Mesero:** Confirmar si el `Mesero` podrá reabrir órdenes cerradas con su PIN (actualmente reservado a `Administrador` y `Gerente`) y si puede operar órdenes abiertas por otro mesero.
3. **Medios de pago y provisión de PIN:** Confirmar el catálogo final de medios de pago (actualmente `Efectivo`, `Tarjeta`, `Transferencia`) y el flujo de alta/restablecimiento de PIN para cuentas existentes.
4. **Modificaciones con reservas o cobros parciales:** Validar si se mantiene el bloqueo actual que impide agregar o retirar productos una vez que existen reservas pendientes o cobros liquidados en la orden.
5. **Reglas de borde en cobro:** Definir si puede cobrarse una entrada aún no marcada como entregada, cómo liquidar órdenes con total cero y las reglas del cierre automático por horario de cocina (horario, excepciones y actor).
6. **Aviso a cocina tras cancelaciones:** Definir cómo se notifica a cocina cuando se cancela una orden o se retira una entrada que ya fue impresa en comanda.
