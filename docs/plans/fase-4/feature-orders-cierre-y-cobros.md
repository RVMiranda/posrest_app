# Plan de módulo — Cierre, reapertura y subpagos mixtos

- **Fase:** [Fase 4 — Órdenes y cobros](../fase-4-ordenes-y-cobros.md), PR 3 de 3.
- **Rama:** `feat/orders-close-payments` desde `develop`, tras integrar Excepciones.
- **Requisitos vigentes:** [Órdenes, comandas y cobro](../../requirements/ordenes-y-comandas.md).

## 1. Estados y transiciones

| Operación | Regla |
| --- | --- |
| Cerrar | `open → closed`, sin alterar el estado financiero. Impide nuevas entradas y edición de borradores. La orden vigente sigue ocupando la mesa. Repetir el cierre conserva fecha e historial. |
| Reabrir | `closed → open` solo si la orden sigue vigente, con permiso, motivo y PIN propio. Limpiar `closed_at`; el cierre previo permanece en la bitácora. Reabrir no modifica pagos ni reservas. |
| Preparar subpago | Crea un subpago `pending` y reserva saldo y unidades cuando corresponde. No mueve dinero y no cambia `payment_status`. |
| Liquidar subpago | `pending → settled` con PIN y medio autorizado. El cobro directo también puede crear un subpago `settled` en una sola transacción con PIN. Ambos flujos aceptan órdenes abiertas y cerradas vigentes. |
| Liquidar orden | La suma ya liquidada iguala el total vigente, el total es positivo y no quedan subpagos pendientes. Estado financiero `paid`, `paid_at` y cierre automático si seguía `open`. Si ya estaba `closed`, conservar `closed_at`. Liberar la mesa en la misma transacción. |

El cierre manual o por liquidación y los pagos son hechos distintos. El cierre por horario queda fuera de esta entrega. El cobro de esta fase registra el pago recibido por el operador. Integrar una terminal o procesador requeriría un contrato separado de confirmación y conciliación.

## 2. División y saldo

- Calcular en servidor `total = Σ(cantidad × precio_unitario_congelado)` para las entradas vigentes elegibles, `cobrado = Σ(settled)` y `reservado = Σ(pending)`. Mantener `0 ≤ cobrado + reservado ≤ total`. Mostrar total, cobrado, reservado, pendiente de cobro (`total - cobrado`) y disponible para repartir (`total - cobrado - reservado`).
- Cada subpago usa `amount` o `items`. Una cuenta mixta combina ambos tipos. El subpago por importe reduce el saldo general y no atribuye unidades a personas. En el modo por productos, el servidor calcula el importe desde las unidades seleccionadas y sus precios congelados. La suma de unidades reservadas o liquidadas por entrada no puede superar su cantidad. Comprobar pertenencia a la orden, exclusión de canceladas, límites de cantidad y también el saldo monetario global.
- Para partes iguales convertir a centavos, usar cociente y distribuir el residuo de a un centavo según el orden estable de las partes. Ejemplo: 100.00 entre tres produce 33.34, 33.33 y 33.33. Rechazar partes de cero e importes que excedan el saldo disponible. Si se confirman varias partes de una división en una sola acción, guardarlas juntas y verificar la versión y el saldo de nuevo bajo bloqueo.
- Ejemplo mixto: cuenta de 100.00 con productos de 60.00 y 40.00. Reservar y liquidar el de 60.00 identifica ese producto como cubierto. Un subpago general de 40.00 completa la cuenta sin asignarse a una unidad concreta. Si primero se reservan 50.00 como importe, ya no cabe otra reserva por el producto de 60.00 mientras esa reserva siga vigente.
- La liquidación de un pendiente mueve su monto de reservado a cobrado sin reservarlo de nuevo. El cobro directo consume saldo sin reservar. La orden permanece `unpaid` si no hay cobros; pasa a `partial` al cobrar parte del total. Derivar el nuevo estado bajo bloqueo después de cada liquidación y guardar solo transiciones reales.
- **Propuesta para aprobar:** permitir descartar de forma auditada una reserva pendiente sin movimiento de dinero, conservando importe y asignaciones de referencia y liberándolos del cálculo. Puede representarse como `discarded` si se aprueba. Dejarla irrevocable bloquearía el saldo ante errores de reparto. Cuando hay reservas o cobros, congelar inicialmente las operaciones que cambian el total o unidades. Permitir cambios compatibles tras un pago parcial exigiría recalcular saldos y resolver asignaciones en la misma transacción.
- **Por validar antes de habilitar cobros:** si se puede cobrar antes de servir. Propuesta: exigir que toda entrada a cobrar tenga impresión confirmada y permitir que se registre su entrega después del pago. Para cerrar manualmente con borradores o impresión sin confirmar, resolverlos antes del cierre o aprobar una política explícita de continuidad. Para total cero, separar la cancelación de una orden vacía (PR 2) de una orden con productos sin costo. Definir una liquidación explícita y auditada sin crear subpagos ficticios antes de habilitar este último caso.

## 3. Persistencia, idempotencia y bloqueos

- `OrderPayment` con FK protegida a la orden, modo, importe positivo finito `Decimal` a dos decimales con precisión de cobro, estado, clave de idempotencia, actor y fechas. En `pending` no hay medio ni datos de liquidación; en `settled` el medio, actor e instante son obligatorios. Los medios aceptados esperan validación del cliente; registrar solo el código, nunca datos de tarjeta o banca.
- `OrderPaymentItem` liga subpago y entrada con FKs protegidas, unicidad por par, cantidad positiva y valor unitario congelado. Solo el modo `items` tiene asignaciones y el importe coincide con su suma. Pertenencia a la misma orden, unidades acumuladas y topes monetarios se comprueban en servicio bajo bloqueo de `Order`; una restricción local no valida agregados entre filas.
- Clave única por orden e intención para creación de subpago y cobro directo. Comparar una representación canónica persistida de modo, importe, unidades, medio cuando aplique y tipo de operación. Para liquidar un pendiente, usar el identificador de subpago y comprobar el medio de la intención original. Un reintento equivalente autorizado devuelve el resultado original, incluso si ya se liquidó la orden. Un valor distinto devuelve conflicto sin cambiar dinero. La intención excluye PIN, hashes de credenciales y secretos.
- Cobrar, liquidar, descartar una reserva, cerrar, reabrir y retirar entradas comparten el bloqueo de `Order`, seguido de las filas de detalle necesarias en orden estable. Releer estado, reservas, asignaciones y saldos antes de modificar. Cualquier fallo de auditoría revierte también el cobro y la liberación de la mesa.
- **Cancelaciones de órdenes y pagos confirmadas por el cliente (11 de diciembre de 2026):** el cliente confirmó que se manejarán cancelaciones de órdenes y de pagos mediante un motivo de catálogo obligatorio (sin campo de texto libre por ahora). Se amplía el catálogo compartido de motivos en `apps/audit/contracts.py` y en migración de `orders` con: `late_food` ("Comida fuera de tiempo"), `spoiled_food` ("Alimento en mal estado") y `other` ("Otro"), junto con los existentes (`wrong_preparation`, `wrong_order`, `customer_changed_mind`). Las cancelaciones de orden (`order_cancelled`) y anulaciones/cancelaciones de pago (`payment_cancelled` / estado `voided`) conservan siempre el registro original sin borrado físico, actualizan saldo/ocupación bajo bloqueo de `Order` y registran auditoría en la misma transacción.

## 4. Permisos, PIN y auditoría

- Triples en `sync_roles` sobre `Order`: `close_order` y `record_payment` para Administrador, Gerente y Mesero dentro de su alcance. `reopen_order` queda con propuesta inicial de Administrador y Gerente, a confirmar si también lo necesita el Mesero. Si se aprueba descartar pendientes, acordar el permiso de esa operación.
- El PIN es del usuario autenticado que ejecuta la operación. Validar rol y alcance y usar `User.check_pin()` del servidor para cobro directo, liquidación de pendiente y reapertura, sin habilitar usuarios sin PIN ni PIN de otro operador. Aprobar la provisión y el restablecimiento para cuentas existentes. Evaluar limitación persistente de intentos por cuenta con respuesta genérica y ventana definida, independiente del rollback del cobro y eficaz entre procesos. Capturar con control de contraseña vacío al volver a renderizar, proteger CSRF y TLS en la LAN, y excluir el campo de depuración, logs, auditoría y reenvíos automáticos.
- Auditar con actor, orden, entidad e instante compartido. Motivos de reapertura candidatos: `additional_request`, `correction` y `other`; cerrar el catálogo antes de habilitar la operación.

| Acción | Entidad | Transición y metadata escalar permitida |
| --- | --- | --- |
| `order_closed` | `order` | `open → closed`; `trigger:str` de catálogo (`manual` o `settlement`). |
| `order_reopened` | `order` | `closed → open` con motivo; `table_id:int`. |
| `payment_created` | `payment` | `None → pending`; `amount:str`, `split_mode:str`. |
| `payment_settled` | `payment` | `None/pending → settled`; `amount:str`, `method:str`, `split_mode:str`. |
| `payment_status_changed` | `order` | `unpaid → partial`; `total_paid:str`. |
| `order_settled` | `order` | `unpaid/partial → paid`; `total_paid:str`. Si la orden estaba abierta, registrar también `order_closed` con el mismo instante. |

Si se aprueba descartar reservas, añadir evento dedicado `payment_discarded` desde `pending`, con actor, motivo codificado y monto liberado. Los fallos de PIN y denegaciones no registran datos del formulario.

## 5. Pruebas de aceptación

- Orden abierta cobrada de forma directa; orden cerrada todavía sin pago; reapertura válida y rechazos por falta de permiso, motivo, alcance o PIN. Una liquidación con cierre previo conserva su fecha.
- Reparto de centavos, división por unidades y por importe en ambos órdenes, importes máximos y no finitos, asignaciones de otra orden y exceso de unidades o saldo. Liquidar un pendiente consume su reserva una sola vez y no impide cobrar otros subpagos.
- Carreras reales con PostgreSQL para dos cobros con la misma clave, claves distintas que compiten por saldo, reserva por unidades y cancelación contra cobro. Probar reutilización con intención distinta, respuesta perdida tras éxito y reenvío sobre orden ya liquidada.
- Comprobar logs, HTML y bitácora sin valores de PIN, datos bancarios ni payload. Probar la limitación aprobada y el fallo de auditoría sin cambios persistidos en pagos, estado ni ocupación, incluida la transición a `paid`.
