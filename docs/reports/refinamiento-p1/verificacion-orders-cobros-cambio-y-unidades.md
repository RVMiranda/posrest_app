# Verificación de Refinamiento P1 · Cobros sin fricciones, unidades restantes y cambio en efectivo

- **Fecha:** 17 de diciembre de 2026
- **Rama:** `fix/orders-payment-ux` desde `develop` (`4d1fba4`, PR #17)
- **Plan de referencia:** [Cobros sin fricciones: unidades restantes, cambio en efectivo y alertas](../../plans/refinamiento-p1/fix-orders-cobros-cambio-y-unidades.md)

## 1. Cambios implementados

- **Unidades restantes reales en cobros y apartados por productos:** nuevo helper `remaining_item_quantities(order)` en `apps/orders/payments.py`. `ItemsPaymentForm` muestra solo unidades no asignadas a subpagos `pending` o `settled` (`"X de Y disponibles"`), ajusta `max_value` y `max` al saldo restante, oculta productos cubiertos al 100 % y muestra estado claro sin botón de envío cuando no quedan unidades disponibles.
- **Efectivo recibido y cambio persistidos en PostgreSQL y comprobante:**
  - Migración `orders/migrations/0004_payment_cash_tendered.py` agregando `tendered_amount` y `change_amount` en `OrderPayment` con `CheckConstraint` `orders_payment_cash_tendered_fields` (ambos nulos, o bien `method='cash'`, `settled_at IS NOT NULL`, `amount <= tendered_amount <= MAX_ORDER_TOTAL` y `change_amount = tendered_amount - amount`).
  - Validación exacta en `Decimal` en `record_direct_payment` y `settle_payment` (rechazando efectivo insuficiente o montos recibidos en `Tarjeta`/`Transferencia`), inclusión en la intención idempotente (`409 Conflict` ante discrepancia), auditoría en `payment_settled` (`apps/audit/contracts.py`) y despliegue de **Efectivo recibido** y **Cambio** en `receipt.html` tanto en subpagos individuales como en la cuenta pagada completa.
  - Cálculo en vivo 100 % offline con `BigInt` en `payment-preview.js`, ocultando el campo cuando el medio no es `Efectivo` y mostrando **Cambio a devolver** o **Faltan para cubrir**.
- **Etiquetas cotidianas, orden de campos y alertas persistentes:**
  - Etiquetas visibles actualizadas a **Apartar por importe**, **Apartar por productos**, **Cancelar apartado** y **Apartado** en `payment_panel.html`, `payment_preview.html` y `payment_views.py`.
  - `reason_code` siempre antes que `raw_pin` (incluyendo `CancelItemForm`) y `method` / `tendered_amount` siempre antes que `raw_pin`.
  - Separación en `workspace.js` y `board.html`: avisos de éxito en `#workspace-status` (auto-ocultables a 5 s) frente a alertas críticas de red/conflicto en `#workspace-alert` (persistentes con botón `Cerrar aviso`).
  - Redirección `?next=` preservada para `Mesero` en `PosRestLoginView` cuando el destino es distinto de `/`.

## 2. Evidencia de verificación

Ejecutado en `posrest-dev-web-1` (Python 3.13, Django 5.2 LTS, PostgreSQL 17.12):

| Comprobación | Resultado |
| --- | --- |
| `python manage.py migrate --noinput` | `orders.0004_payment_cash_tendered` aplicada `OK` |
| `python manage.py check` | `0` incidencias |
| `python manage.py makemigrations --check --dry-run` | `No changes detected` |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | **113 pruebas OK** (`11.547s`, +3 escenarios integrales en `test_payments.py` + verificación de `?next=` en `accounts/tests.py`) |
| `ruff check .` | `All checks passed!` |
| `DJANGO_SETTINGS_MODULE=config.settings.production ... python manage.py check --deploy` | Solo aviso esperado `security.W004` (HSTS pendiente de TLS definitivo) |
| `node --check` (`payment-preview.js`, `workspace.js`) y `git diff --check` | Aprobadas |

## 3. Pendientes / limitaciones

- CI remota en GitHub al publicar la rama (incluye instalación limpia con roles separados de migración y operación).
- Armonía visual y escala global de espaciado planificadas para la Entrega 3 (`fix/ui-spacing-harmony`).
