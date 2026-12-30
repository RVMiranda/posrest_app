# Plan técnico — Registro diario de meseros por turno y asignación en mesa (PR 3)

- **Fecha:** 28 de diciembre de 2026 (actualizado 30 de diciembre de 2026)
- **Plan maestro:** [Refinamiento Prioridad 2](../refinamiento-p2.md) (PR 3 de 4)
- **Rama propuesta:** `feat/waiters-daily-shifts` desde `develop` (después de integrar PR 1 y PR 2)
- **Estado de requisitos:** Reglas aprobadas el 30 de diciembre de 2026. El plan incorpora el cierre técnico de la segunda auditoría. La implementación y las pruebas están pendientes.
- **Dependencias técnicas:** `apps/accounts`, `apps/audit`, `apps/orders` (mantiene intacto el grafo `orders → accounts / audit`)
- **Referencias:** [ADR-0007](../../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md) · [Órdenes, comandas y cobro](../../requirements/ordenes-y-comandas.md)

## 1. Objetivo

Permitir a **Administrador** y **Gerente**:
1. Mantener un catálogo operativo de meseros con **número identificador** y **nombre** editables (soportando altas, ediciones y bajas de personal sin perder historial ni romper cuentas de inicio de sesión).
2. Registrar qué meseros están **activos en el día operativo** (`America/Mexico_City`), separados por turno (**Matutino** y **Vespertino**), con control de concurrencia sobre cada turno.
3. Exigir al abrir una orden un mesero activo del turno seleccionado y conservar la fecha, el turno, el número, el nombre y la cuenta operadora fijados en la asignación. **Administrador** y **Gerente** pueden actualizar esa asignación mediante una reasignación auditada mientras la cuenta esté abierta.

## 2. Modelo de datos e integridad en PostgreSQL

### A. En `backend/apps/accounts/models.py` (migración aditiva `0003_waiter_shifts.py`)

#### `ServiceWaiter`
| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `waiter_number` | `PositiveSmallIntegerField("número de mesero")` | Entero `1..999`. Único entre registros activos (`UniqueConstraint(fields=("waiter_number",), condition=Q(is_active=True), name="accounts_waiter_unique_active_number")`), permitiendo reasignar un número tras una baja lógica. |
| `full_name` | `CharField("nombre", max_length=120)` | Recortado, no vacío, una sola línea (`CANONICAL_LINE`), editable. |
| `user` | `OneToOneField("accounts.User", models.PROTECT, null=True, blank=True, related_name="waiter_profile")` | Vínculo opcional a una cuenta de usuario del sistema (`accounts.User`). Al elegir el mesero, el vínculo debe corresponder a un usuario activo con rol `Mesero`. Una edición posterior del vínculo solo afecta asignaciones futuras. |
| `is_active` | `BooleanField(default=True)` | Baja lógica. |
| `created_at`, `updated_at` | `DateTimeField()` | Conscientes de zona (`America/Mexico_City`); `updated_at` se usa para control optimista (`409`). |

#### `DailyShift` (cabecera única por fecha y turno — serializa guardados concurrentes)
| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `service_date` | `DateField("día operativo")` | Fecha local en `America/Mexico_City`. |
| `shift` | `CharField(max_length=16, choices=[("morning", "Matutino"), ("evening", "Vespertino")])` | Turno del día (`CheckConstraint` de valores cerrados). |
| `updated_by` | `ForeignKey("accounts.User", models.PROTECT, related_name="+")` | Último responsable del cambio. |
| `created_at`, `updated_at` | `DateTimeField()` | `updated_at` actúa como versión optimista (`expected_updated_at` → `409`). |

- `UniqueConstraint(fields=("service_date", "shift"), name="accounts_daily_shift_unique_date_shift")`.

#### `DailyShiftMember`
| Campo | Tipo y restricciones | Regla |
| --- | --- | --- |
| `daily_shift` | `ForeignKey(DailyShift, models.CASCADE, related_name="members")` | Cabecera del turno. |
| `waiter` | `ForeignKey(ServiceWaiter, models.PROTECT, related_name="shift_memberships")` | Mesero incluido en el turno. |
| `is_active` | `BooleanField(default=True)` | Permite activar o retirar del turno sin perder rastro histórico. |
| `updated_at` | `DateTimeField()` | Instante de la última actualización. |

- `UniqueConstraint(fields=("daily_shift", "waiter"), name="accounts_shift_member_unique_waiter")`.
- `Index(fields=("daily_shift", "is_active"), name="accounts_shift_member_active_idx")`.
- Permisos explícitos (`default_permissions = ()` en los tres modelos): `("manage_waiter_shifts", "Puede gestionar el catálogo y turnos diarios de meseros")` en `ServiceWaiter.Meta`, sincronizado en `sync_roles` para **Administrador** y **Gerente** (`Mesero` recibe `403` en `/accounts/waiters/` incluso con permisos residuales).
- Registrar `ServiceWaiter`, `DailyShift` y `DailyShiftMember` en `apps/accounts/admin.py` con `ReadOnlyAdminMixin`.

### B. En `backend/apps/orders/models.py` (migración aditiva `0006_order_assigned_waiter.py`)

Agregar campos en `Order` (nullable/con default únicamente para preservar registros históricos ya existentes en base de datos):
- `assigned_waiter = ForeignKey("accounts.ServiceWaiter", models.PROTECT, null=True, blank=True, related_name="attended_orders")`
- `assigned_operator = ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True, blank=True, related_name="assigned_service_orders")` identifica la cuenta operadora fijada al abrir o reasignar.
- `assigned_waiter_number_snapshot = PositiveSmallIntegerField(null=True, blank=True)`
- `assigned_waiter_name_snapshot = CharField(max_length=120, blank=True, default="")`
- `service_shift = CharField(max_length=16, choices=ShiftChoices, blank=True, default="")`
- `service_shift_date = DateField(null=True, blank=True)`
- El `CheckConstraint` de coherencia admite dos estados:
  - Histórica sin asignación: `assigned_waiter`, `assigned_operator`, `assigned_waiter_number_snapshot` y `service_shift_date` son `NULL`. El nombre y el turno están vacíos.
  - Asignación completa: `assigned_waiter`, `assigned_operator`, `assigned_waiter_number_snapshot` y `service_shift_date` tienen `IS NOT NULL`, el número está en `1..999`, el nombre cumple el formato canónico y el turno es `morning` o `evening`. El `IS NOT NULL` explícito del número evita que una comparación con `NULL` satisfaga el `CHECK`.
- `ServiceWaiter.waiter_number` también tiene `CheckConstraint` para `1..999`. La migración conserva el historial sin inventar asignaciones. `orders.0006` depende de `orders.0005` y `accounts.0003`, y `accounts.0003` agrega únicamente su dependencia local sobre `accounts.0002`.
- `opened_by` se conserva **inmutable** como el usuario autenticado que abrió la orden (evidencia de auditoría).

## 3. Transferencia de acceso operativo en `apps/orders`

- Compartir la regla de titularidad de `Mesero` entre la guarda de servidor y el filtro de consultas (`orders/permissions.py`, `orders/selectors.py`). Se aplica a mesas, captura, comandas del día, entregas, cobros, comprobantes, URLs directas y sondeo de Servicio. Las mutaciones vuelven a validar la autorización con la orden bloqueada.
  - En cada apertura o reasignación se fija `assigned_operator_id` al `user_id` válido del perfil elegido. Si el perfil carece de vínculo, se fija `opened_by_id` como respaldo y el formulario indica qué cuenta conserva la operación. Una cuenta vinculada inactiva o con otro rol invalida la selección.
  - Las órdenes históricas sin asignación usan `opened_by_id`. En las órdenes asignadas el permiso depende de la cuenta fijada y de su rol, actividad y permisos vigentes. Editar, dar de baja o desvincular un perfil, o retirar su turno, conserva la titularidad registrada. Si la cuenta operadora se desactiva, Gerencia o Administración puede resolverlo mediante la reasignación autorizada de una cuenta abierta.
  - Con esto, si **Ana** abre la Mesa 3 en Matutino y Gerencia la reasigna a **Bruno** (con cuenta vinculada) en Vespertino:
    - **Bruno** adquiere de inmediato acceso a la orden, sus comandas del día, cobros y comprobantes desde su propia sesión.
    - **Ana** deja de ver/operar la Mesa 3 en su sesión de Mesero.
    - `Order.opened_by` conserva a Ana para trazabilidad histórica y el **PIN operativo** siempre se valida contra el usuario autenticado que ejecuta la acción.
  - `Administrador` y `Gerente` mantienen acceso total independientemente del mesero asignado.

## 4. Servicios, orden de bloqueos y auditoría

1. **En `apps/accounts/waiters.py`:**
   - `save_service_waiter`, `set_service_waiter_active`: bloquean `ServiceWaiter` (`select_for_update(no_key=True)`), validan `expected_updated_at` (`409`), capturan `UniqueViolation` del número activo en savepoint (`409`), y registran `AuditEvent` en la misma transacción.
   - `save_daily_shift(*, actor, service_date, shift, waiter_ids, expected_updated_at=None)`:
     - Dentro de `transaction.atomic()`, crea (vía `get_or_create` protegido contra carrera) o bloquea la cabecera `DailyShift(service_date, shift)` con `select_for_update()`.
     - Valida `expected_updated_at`: si otro gerente modificó ese turno mientras el formulario estaba abierto, devuelve **`409`** sin mezclar listas (cuando el turno aún no existía, exige `expected_updated_at is None`; si otro usuario ya lo creó entretanto, devuelve `409`).
     - Bloquea los `ServiceWaiter` solicitados ordenados por PK (`select_for_update(no_key=True)`), valida que todos estén activos, actualiza `DailyShiftMember` de esa cabecera de forma idempotente (sin duplicar auditoría si no hubo cambios reales), actualiza `DailyShift.updated_at` / `updated_by` y registra `daily_shift_updated` en la misma transacción.
   - `active_shift_waiters(service_date=None)` devuelve las cabeceras y membresías activas agrupadas por turno. Los selectores operativos excluyen perfiles dados de baja y vínculos a cuentas inactivas o con otro rol. Incluyen perfiles sin vínculo con el respaldo indicado en la sección 3. Cargar perfiles y cuentas por lote.
2. **En `apps/orders/services.py` (`open_order` y `assign_order_waiter`):**
   - **Orden de bloqueos.** `Table → Order → DailyShift → ServiceWaiter → User` cuando intervienen esas filas. La cuenta vinculada se comprueba con bloqueo después del perfil. Los servicios que cambian el perfil respetan `ServiceWaiter → User`, y los de cuentas pueden actualizar `User` sin adquirir los bloqueos anteriores. Cuando se bloquean varias filas de un mismo tipo, se ordenan por PK.
   - `open_order(*, actor, table_id, assigned_waiter_id, service_shift)`:
     - Si la mesa ya tiene orden vigente, la retorna idempotentemente dentro del alcance del actor y conserva la asignación existente.
     - Toda orden nueva exige la selección en el servicio y en ambos formularios de apertura de `open_view`. Selección ausente, fuera de turno o caducada devuelve `409` sin crear la orden. Los fixtures de pruebas existentes preparan y pasan una asignación válida.
     - Bloquea `DailyShift` del turno de hoy y `ServiceWaiter` con `FOR NO KEY UPDATE`, verifica que mesero y membresía estén activos, valida la cuenta vinculada y guarda asignación y snapshots. Tras adquirir los bloqueos toma un único `now` y confirma que el día de la cabecera coincide con el día local de ese instante. Si cambió durante la espera, responde `409` y pide refrescar. El mismo instante se usa para la orden y su `AuditEvent`.
   - `assign_order_waiter(*, actor, order_id, assigned_waiter_id, service_shift)`:
     - Restringido exclusivamente a **Administrador** y **Gerente** activos con `accounts.manage_waiter_shifts` y `orders.view_order` (`Mesero` recibe `403`, incluso con permisos residuales).
     - Bloquea `Order` (`FOR UPDATE`) y exige `OrderStatus.OPEN`. Aplica la misma validación de turno, cuenta y reloj de la apertura. Actualiza la asignación y registra `order_waiter_assigned` en la misma transacción. Repetir mesero, fecha, turno y cuenta operadora es idempotente. Una transferencia a otra cuenta del mismo perfil es un cambio auditado.
3. **Contrato de auditoría (`apps/audit/contracts.py`):**
   - `waiter_created`, `waiter_updated`, `waiter_deactivated`, `waiter_reactivated` (`entity_type="service_waiter"`, `forbids_order_id=True`, `metadata={"waiter_number": int, "full_name": str}`).
   - `daily_shift_updated` (`entity_type="daily_shift"`, `forbids_order_id=True`, `metadata={"service_date": str, "shift": str, "active_count": int}`).
   - `order_opened` conserva `table_id` y agrega como `optional_metadata_types` `waiter_id`, `waiter_number`, `operator_id` (enteros), `service_shift` y `service_date` (cadenas, fecha ISO). El servicio envía todo el conjunto al abrir una orden nueva.
   - `order_waiter_assigned`: `entity_type="order"`, `entity_id=order.pk`, `requires_order_id=True`, `requires_all_metadata=True` y transición `open → open`. Requiere los campos de asignación de `order_opened` y `previous_operator_id: int`, calculado a partir de la cuenta operadora anterior o `opened_by_id`. Si existía asignación previa, incluye también `previous_waiter_id`, `previous_waiter_number`, `previous_service_shift` y `previous_service_date`.

## 5. Interfaz operativa

- **Panel `/accounts/waiters/` (solo `Administrador` y `Gerente`, enlazado desde el dashboard y `/accounts/users/`):**
  - Bloque **Turnos de hoy (`dd/mm/aaaa`)** con formularios independientes para **Matutino** y **Vespertino** (cada uno lleva su `expected_updated_at` de `DailyShift` para evitar pisarse entre dos gerentes, contador de activos por turno y consulta por fecha).
  - Bloque **Catálogo de meseros**: tabla con `# Número`, `Nombre`, `Cuenta vinculada` (opcional), `Estado` y acciones `Editar` / `Dar de baja` / `Reactivar`, más alta rápida.
- **Área de Servicio (`/orders/tables/`):**
  - En mesa libre: selector obligatorio **`Mesero en turno`** agrupado por **Matutino** y **Vespertino** (`#N · Nombre`), preseleccionando automáticamente al mesero vinculado a la sesión actual si está activo hoy. Si no hay turnos registrados hoy, el botón de apertura queda deshabilitado con aviso explícito (y enlace a `/accounts/waiters/` para Admin/Gerente).
  - Tras abrir para otro operador, `open_view` comprueba el permiso del actor original. Si carece de alcance sobre esa orden, vuelve a Mesas con un aviso de apertura exitosa y sin abrir el detalle. Para quienes sí conservan acceso, continúa al destino actual de captura.
  - En tarjetas de mesa ocupada, panel lateral de la orden y `/orders/payments/history/`: mostrar **`Mesero #N · Nombre (Matutino/Vespertino)`**.
  - En **Gestionar orden** (solo **Administrador** y **Gerente**, cuando la orden está **Abierta**): acción **`Reasignar mesero`** eligiendo entre los meseros activos de los turnos de hoy.

## 6. Verificación obligatoria

- Pruebas en PostgreSQL 17.12:
  - Concurrencia con conexiones independientes: dos guardados simultáneos del mismo `DailyShift` con listas distintas → 1 éxito y 1 `409`, sin mezclar miembros; unicidad concurrente de `waiter_number` activo y reutilización tras baja lógica.
  - Apertura sin selección rechazada tanto por HTTP como en el servicio, dos formularios funcionales con turno válido y cambio de día durante una espera. Probar la apertura para otro mesero, la redirección a Mesas del actor original y la visibilidad del destinatario.
  - Probar por escritura directa en PostgreSQL que una asignación completa salvo por el número `NULL` falla con `IntegrityError`. Cubrir también los límites `0` y `1000`, cuenta ausente y migración de una orden histórica sin asignar.
  - Editar nombre o número, cambiar o desvincular la cuenta y retirar al perfil del turno después de abrir. Comprobar que se conservan los snapshots y permisos de esa orden, que la siguiente asignación usa el vínculo nuevo y que una cuenta inactiva o con rol incorrecto no se admite como destino.
  - **Transferencia real de operación al reasignar:** Ana abre la orden, Gerente la reasigna a Bruno (activo en turno Vespertino) → Bruno opera, ve comandas del día y cobra con su propio PIN; Ana pierde acceso (`403`/`404` según vista); `order.opened_by` conserva a Ana y `AuditEvent` registra fecha, turno y meseros anterior y nuevo.
  - Rechazo al intentar reasignar a un mesero fuera del turno del día, rechazo `403` para `Mesero` (incluso con permisos residuales) y `409` en órdenes cerradas/liquidadas/canceladas.
  - Rollback conjunto por fallo de auditoría, migración limpia e incremental con roles separados (`migrator` / `app`), consultas acotadas sin N+1 y pruebas en navegador (1440/1280/390 px, sin JS).
- Registrar evidencia en `docs/reports/refinamiento-p2/verificacion-turnos-meseros.md`.
