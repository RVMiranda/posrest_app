# Plan de módulo — Cobros sin fricciones: unidades restantes, cambio en efectivo y alertas

- **Fecha:** 16 de diciembre de 2026
- **Plan maestro:** [Refinamiento Prioridad 1](../refinamiento-p1.md) (Entrega 2 de 3)
- **Rama sugerida:** `fix/orders-payment-ux` desde `develop`
- **Módulos afectados:** `backend/apps/orders/` (`models.py`, migración `0004_payment_cash_tendered.py`, `payments.py`, `payment_forms.py`, `payment_views.py`, `test_payments.py`), `backend/apps/audit/contracts.py`, `backend/apps/accounts/views.py`, `backend/static/orders/` (`payment-preview.js`, `workspace.js`) y `backend/templates/orders/` (`payment_panel.html`, `payment_preview.html`, `payment_action.html`, `receipt.html`)
- **Migraciones requeridas:** `orders.0004_payment_cash_tendered` (campos `tendered_amount` y `change_amount` en `OrderPayment` con `CheckConstraint` en PostgreSQL 17).

## 1. Problemas detectados

1. **Unidades ya cobradas o reservadas siguen apareciendo como disponibles en el formulario:** en `ItemsPaymentForm`, cada fila muestra `"hasta N unidades"` usando `item.quantity` en lugar de las unidades aún no asignadas a subpagos `pending` o `settled`. Aunque `payments.py` rechaza correctamente cualquier intento de sobreasignación en servidor, el mesero ve cantidades irreales y el subtotal en vivo suma productos ya pagados.
2. **Sin cálculo de cambio en efectivo:** al seleccionar `Efectivo` en un cobro directo o liquidación, el mesero debe calcular el cambio mentalmente o con calculadora externa.
3. **Etiquetas técnicas en división de cuenta:** *"Reservar por importe"* / *"Reservar por productos"* requieren explicación adicional para el personal de piso frente a alternativas más claras (*"Apartar por importe"* / *"Apartar por productos"* o similar según validación con el cliente).
4. **Detalles menores de auditoría previa:**
   - En formularios de excepción (`Reabrir`, `Cancelar orden`, `Cancelar reserva`, `Anular pago`), `PIN operativo` aparece antes que `Motivo`.
   - En `workspace.js`, las alertas de fallo de red o conflicto concurrente emitidas vía `announce()` desaparecen automáticamente a los 5 segundos igual que los avisos de éxito.
   - En `accounts/views.py`, `PosRestLoginView` sobrescribe `get_success_url()` en vez de `get_default_redirect_url()`, ignorando `?next=...` cuando a un mesero le expira la sesión.

## 2. Alcance técnico

### 2.1 Unidades restantes reales en `ItemsPaymentForm`
1. Reutilizar (o extraer como helper público en `payments.py`, por ejemplo `remaining_item_quantities(order)`) el cálculo de unidades ya asignadas en `OrderPaymentItem` pertenecientes a subpagos en estado `PENDING` o `SETTLED`:
   - `remaining = item.quantity - allocated_units`.
2. En `ItemsPaymentForm.__init__(..., order=order)`:
   - Incluir únicamente entradas no canceladas con `remaining > 0`.
   - Etiqueta clara: `"{producto} · {remaining} disponible(s) · ${precio:.2f} c/u"` (si hubo unidades ya cubiertas, puede indicarse `"de {item.quantity}"` para transparencia).
   - Configurar `min_value=0`, `max_value=remaining`, `widget=forms.NumberInput(attrs={"data-unit-cents": int(item.unit_price_snapshot * 100), "max": remaining, "min": 0})`.
3. **Caso borde (todas las unidades ya asignadas, pero queda saldo monetario libre):**
   - Si una orden tuvo reservas por productos que cubrieron todas las unidades o ya no quedan unidades asignables (`not has_available_items`), mostrar mensaje claro en el formulario (*"Todas las unidades ya están asignadas a otros subpagos. Usa cobro o reserva por importe."*) y deshabilitar el botón de confirmar en esa acción.
4. **Concurrencia:** el servidor en `payments.py` sigue revalidando las unidades bajo `select_for_update()` sobre `Order`; si otra estación asignó una unidad mientras el formulario estaba abierto, se responde `409 Conflict` y el formulario se recarga mostrando las nuevas unidades restantes.

### 2.2 Efectivo recibido, cambio en vivo y persistencia en comprobante (aprobado por el PM)
1. **Modelo de datos y migración (`orders.0004_payment_cash_tendered`):**
   - Añadir en `OrderPayment`:
     - `tendered_amount = models.DecimalField("efectivo recibido", max_digits=16, decimal_places=2, null=True, blank=True)`
     - `change_amount = models.DecimalField("cambio", max_digits=16, decimal_places=2, null=True, blank=True)`
   - Respaldar en PostgreSQL con `CheckConstraint` (`orders_payment_cash_tendered_fields`):
     - Ambos campos son `NULL` (medios no efectivo, apartados pendientes o pagos en efectivo sin desglose de recibido), **O BIEN**
     - `method = 'cash'`, `settled_at IS NOT NULL`, `tendered_amount IS NOT NULL`, `change_amount IS NOT NULL`, `tendered_amount >= amount`, `tendered_amount <= MAX_ORDER_TOTAL` y `change_amount = tendered_amount - amount`.
   - En `backend/apps/audit/contracts.py`: añadir `"tendered_amount": str` y `"change_amount": str` a `metadata_types` de `payment_settled` para registrar el desglose (solo cuando exista) sin romper eventos existentes.
2. **Servicio de dominio (`payments.py`):**
   - `record_direct_payment` y `settle_payment` aceptan `tendered_amount: Decimal | None = None`.
   - Si `method != PaymentMethod.CASH`: rechazar cualquier `tendered_amount` no nulo con `ValidationError` (nunca almacenar efectivo recibido en pagos con tarjeta o transferencia).
   - Si `method == PaymentMethod.CASH` y se captura `tendered_amount`: validar `amount <= tendered_amount <= MAX_ORDER_TOTAL` y calcular en servidor `change_amount = tendered_amount - amount` en `Decimal` exacto. Si se deja vacío, conservar ambos campos en `None` (no bloquea cobros exactos rápidos ni operación sin JS).
   - Incluir `tendered_amount` en la intención canónica (`intent`) del cobro directo para que reutilizar la misma `idempotency_key` con distinto efectivo recibido responda `409 Conflict`.
3. **Formulario y cálculo en vivo (`payment_forms.py`, `payment-preview.js`):**
   - En formularios de liquidación (`direct`, `direct-items`, `settle`), incluir campo opcional `tendered_amount` (*"Efectivo recibido"*, `inputmode="decimal"`), visible únicamente cuando el medio seleccionado es `Efectivo` (y degradando como campo opcional visible si JavaScript está desactivado).
   - En [payment-preview.js](file:///c:/Users/MACHENIKE/Projects/posrest-app/backend/static/orders/payment-preview.js): calcular en `BigInt` (centavos exactos) contra el importe de la operación (`amount`, suma de productos o `payment.amount`):
     - Si `recibido >= monto`: mostrar **"Cambio a devolver: \$X.XX"**.
     - Si `recibido < monto`: mostrar aviso **"Faltan \$X.XX para cubrir el cobro"**.
4. **Comprobante impreso (`payment_views.py` y `receipt.html`):**
   - En comprobante de **subpago individual** en efectivo: si `payment.tendered_amount is not None`, mostrar las líneas **"Efectivo recibido"** y **"Cambio"** en el resumen del ticket.
   - En comprobante de **cuenta pagada completa**: sumar `tendered_amount` y `change_amount` de los pagos en efectivo liquidados que cuenten con ese registro y mostrar **"Efectivo recibido"** y **"Cambio"** en el resumen (omitiéndolo limpiamente si no hubo efectivo recibido registrado).

### 2.3 Pulido operativo y correcciones de auditoría
1. **Orden de campos en formularios:** ajustar `order_fields` en [payment_views.py](file:///c:/Users/MACHENIKE/Projects/posrest-app/backend/apps/orders/payment_views.py) para ubicar siempre `"reason_code"` antes de `"raw_pin"`, y `"method"`, `"tendered_amount"` antes de `"raw_pin"` (`raw_pin` siempre al final como confirmación).
2. **Separar avisos de éxito y alertas críticas en [workspace.js](file:///c:/Users/MACHENIKE/Projects/posrest-app/backend/static/orders/workspace.js):**
   - Los avisos de éxito (`#workspace-status`) siguen auto-ocultándose a los 5 segundos.
   - Los errores de red (`htmx:afterRequest` fallido) y advertencias de cambio concurrente (`reconcile`) se renderizan en un contenedor persistente de alerta (`role="alert"`, con botón opcional `"Cerrar aviso"` o limpieza en la siguiente acción exitosa), nunca desapareciendo solos a los 5 segundos.
3. **Lenguaje cotidiano en `Dividir cuenta` (aprobado por el PM):** sustituir desde esta entrega `"Reservar por importe"`, `"Reservar por productos"`, `"Cancelar reserva"` y `"Reservado"` en textos visibles al mesero por `"Apartar por importe"`, `"Apartar por productos"`, `"Cancelar apartado"` y `"Apartado"` (coherente entre botones, títulos, ayudas y pruebas; las claves internas de URL/modelo se conservan para evitar cambios disruptivos innecesarios).
4. **Respetar `?next=` en login de mesero:** cambiar `get_success_url()` por `get_default_redirect_url()` en `PosRestLoginView` (protegido por la validación nativa de `url_has_allowed_host_and_scheme` de Django).

## 3. Criterios de aceptación y pruebas

- Tras cobrar o apartar `1` de `3` unidades de un producto, `Cobrar productos` y `Apartar por productos` muestran exactamente `2` disponibles y rechazan `3` en validación de formulario y servidor.
- Si todas las unidades de un producto ya fueron pagadas/apartadas, ese producto no aparece en el formulario de productos; si no queda ninguno, se muestra aviso claro sin permitir envío vacío.
- Seleccionar `Efectivo` muestra el cálculo exacto en centavos (`BigInt`) de cambio a devolver o monto faltante en `direct`, `direct-items` y `settle`; cambiar a `Tarjeta` o `Transferencia` oculta el bloque de cambio.
- En PostgreSQL 17: un cobro en efectivo con `tendered_amount >= amount` persiste `tendered_amount` y `change_amount` exactos, los refleja en `receipt.html` (individual y cuenta pagada) y los audita en `payment_settled`; un `tendered_amount < amount` o enviado con `Tarjeta`/`Transferencia` es rechazado en servicio y protegido por el `CheckConstraint` en base de datos.
- La migración `0004_payment_cash_tendered` se verifica en instalación limpia y actualización desde `0003_close_payments`, con roles separados de migración y ejecución.
- En formularios con motivo (`reopen`, `cancel`, `cancel-pending`, `void`), `Motivo` aparece arriba y `PIN operativo` al final.
- Ante fallo de red simulado en navegador, la alerta permanece visible pasados 6 segundos hasta que el usuario reintenta o la descarta.
- Todas las pruebas en PostgreSQL 17, `ruff check .`, `node --check` y pruebas sin JavaScript pasan sin regresiones.
