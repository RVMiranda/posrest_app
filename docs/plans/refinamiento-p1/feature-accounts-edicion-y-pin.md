# Plan de módulo — Edición de usuarios y gestión operativa de PIN

- **Fecha:** 16 de diciembre de 2026
- **Plan maestro:** [Refinamiento Prioridad 1](../refinamiento-p1.md) (Entrega 1 de 3)
- **Rama sugerida:** `feat/accounts-edit-and-pin` desde `develop`
- **Módulos afectados:** `backend/apps/accounts/` y aviso no bloqueante en `backend/apps/orders/`
- **Migraciones requeridas:** Ninguna (`User` ya dispone de `username`, `first_name`, `last_name`, `email`, `password`, `pin_hash`, `role`, `is_active`, `updated_at`).

## 1. Problema detectado

Actualmente en `/accounts/users/`:
- Solo se puede crear un usuario, cambiar su rol (`Administrador`) o darlo de baja.
- No es posible editar nombre, apellido, correo, nombre de usuario ni restablecer contraseña desde la interfaz operativa.
- No existe flujo para asignar, cambiar o retirar el **PIN operativo** (`pin_hash`) de un usuario existente —incluyendo al propio `Administrador` (por ejemplo, cuentas creadas por consola con `Sin PIN`)—, aunque el módulo de Órdenes exige PIN para cobrar, cancelar y reabrir.
- Si un operador entra a Servicio sin PIN configurado, solo descubre el problema al fallar la validación en el formulario de cobro o cancelación.

## 2. Alcance funcional

### 2.1 Edición de perfil, rol, contraseña y PIN (`apps/accounts`)
Agregar vista operativa `GET/POST /accounts/users/<int:user_id>/edit/` (y servicio transaccional en `apps/accounts/services.py`), consolidando el cambio de rol dentro de esta misma pantalla y retirando el botón/ruta redundante `Cambiar rol` (`/accounts/users/<id>/role/`):
- **Datos editables:** `username`, `first_name`, `last_name`, `email`.
- **Rol (solo `Administrador` sobre otras cuentas no superusuario):** campo `role` integrado dentro de la vista de edición cuando el actor cuenta con `assign_admin_role`, no edita su propia cuenta ni a un `superuser`. Reemplaza los permisos del grupo de rol anterior sin tocar grupos independientes y audita `user_role_changed`. Cualquier intento forzado por un `Gerente` de alterar `role` en POST responde `403` con `admin_privilege_escalation_blocked`.
- **Contraseña (opcional en edición):** campos `new_password` y `confirm_password`. Si se dejan vacíos, la contraseña actual no cambia; si se llenan, deben coincidir y pasar `validate_password(password, user=target)`.
- **PIN operativo (opcional en edición):**
  - Campo `raw_pin` (4 a 6 dígitos numéricos, `PasswordInput(render_value=False)`): si se llena, actualiza `target.set_pin(raw_pin)`.
  - Casilla explícita `clear_pin` (*"Quitar PIN operativo"*): permite limpiar el PIN (`target.clear_pin()`) si se requiere revocarlo. No se permite marcar `clear_pin` y enviar un nuevo `raw_pin` al mismo tiempo (error de validación claro).
- **Reactivación de baja (aprobada por el PM):** acción `POST /accounts/users/<int:user_id>/reactivate/` simétrica a `user_deactivate_view`, con las mismas restricciones de rol (`Gerente` no puede reactivar a un `Administrador`; nadie puede operar baja/reactivación sobre su propia cuenta; idempotente si ya está activo).
- **Acceso propio para perfil/PIN:** un `Administrador` o `Gerente` con acceso a `/accounts/users/` **sí debe poder editar su propio nombre, correo y PIN** desde la tabla de usuarios (la restricción de "no sobre tu propia cuenta" aplica únicamente a **dar de baja** y **cambiar rol**, no a editar perfil ni configurar PIN).

### 2.2 Matriz de autorización obligatoria (servidor)

| Actor | Editar datos/PIN/contraseña de `Mesero` o `Gerente` | Editar datos/PIN/contraseña propios | Editar datos/PIN/contraseña de otro `Administrador` o `superuser` | Cambiar rol | Dar de baja / Reactivar |
| --- | --- | --- | --- | --- | --- |
| `Administrador` | Sí | Sí | Sí (excepto `is_superuser` si el actor no lo es; nunca tocar `is_superuser`/`is_staff` desde edición de perfil) | Sí (otros no superuser) | Sí (otros) |
| `Gerente` | Sí (solo `Mesero` y `Gerente`) | Sí | **No (`403` + log `admin_privilege_escalation_blocked`)** | **No (`403`)** | Solo `Mesero` y `Gerente` (no propia cuenta ni `Administrador`) |
| `Mesero` | **No (`403`)** | **No** desde `/accounts/users/` | **No (`403`)** | **No (`403`)** | **No (`403`)** |

### 2.3 Aviso temprano de PIN faltante en Servicio (`apps/orders`)
- En el área de Servicio (`board.html` / `workspace_panel.html`), si `not request.user.has_pin`, mostrar un aviso discreto pero claro (sin bloquear la toma de pedidos ni la impresión de comandas):
  - Ejemplo: *"Tu cuenta aún no tiene PIN operativo configurado. Solicítalo a un Administrador o Gerente para poder cobrar o cancelar."*
  - Si el actor tiene `can_manage_users(request.user)`, incluir enlace directo a su edición de perfil (`/accounts/users/<pk>/edit/`).

## 3. Reglas técnicas, seguridad y auditoría

1. **Bloqueo y concurrencia:** `update_managed_user` y `reactivate_managed_user` usan `@transaction.atomic` y `User.objects.select_for_update().get(pk=target_id)`. Colisión de `username` duplicado traducida mediante savepoint + captura de `UniqueViolation` (`accounts_user_username_key`) a `ValidationError` (igual que `create_managed_user`).
2. **Protección de secretos:**
   - Decorar `user_list_view` (alta con `password`/`raw_pin`) y `user_edit_view` con `@never_cache`, `@sensitive_post_parameters("password", "new_password", "confirm_password", "raw_pin")` y `@sensitive_variables()`.
   - Mantener `PasswordInput` (`render_value=False`) para contraseña y PIN.
   - Si se cambia la contraseña del **propio** usuario autenticado, llamar `update_session_auth_hash(request, target)` para no expulsarlo de sesión inesperadamente. Si se cambia la contraseña de **otro** usuario, su sesión existente queda invalidada automáticamente por Django al cambiar el hash.
3. **Auditoría:** registrar después del commit en `posrest.audit` (sin incluir jamás contraseñas ni PINs):
   - `user_updated actor=<...> target=<...> role=<...> fields=<lista_campos_modificados> password_changed=<bool> pin_action=<unchanged|set|cleared>`
   - `user_reactivated actor=<...> target=<...> role=<...>`
   - En intentos bloqueados de un `Gerente` sobre un `Administrador`: `admin_privilege_escalation_blocked`.
4. **Reset de intentos fallidos de PIN (opcional recomendado):** si se cambia el PIN de un usuario, opcionalmente documentar si `OperatorPinAttempt` se mantiene (por seguridad, conservar el rate-limit de 5 min no debilita la protección y evita acoplar `accounts` con `orders`). **Decisión recomendada:** no acoplar `accounts` → `orders`; mantener el límite de 5 minutos independiente.

## 4. Criterios de aceptación y pruebas

- `Administrador` puede editar su propio nombre y configurar su PIN, editar cualquier `Mesero`/`Gerente` y restablecer contraseña o PIN sin modificar su rol.
- `Gerente` puede editar `Mesero` y `Gerente` (incluido él mismo), pero recibe `403` y evento `admin_privilege_escalation_blocked` si intenta editar perfil, contraseña o PIN de un `Administrador` o `superuser`.
- `Mesero` recibe `403` en `/accounts/users/` y `/accounts/users/<id>/edit/`.
- `username` duplicado devuelve error de formulario limpio sin error 500 ni fuga de transacción.
- PIN inválido (<4 o >6 dígitos o no numérico) y combinación `raw_pin` + `clear_pin` son rechazados por servidor.
- Ningún log ni HTML renderizado tras un error contiene el `raw_pin` ni la `new_password`.
- En `/orders/tables/`, un usuario sin PIN ve el aviso temprano y sigue pudiendo abrir mesas, capturar productos y emitir comandas.
- Todas las pruebas pasan en PostgreSQL 17.12 junto con `ruff check .`, `manage.py check` y `check --deploy`.
