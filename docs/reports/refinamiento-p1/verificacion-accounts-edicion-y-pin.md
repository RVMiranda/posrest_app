# Verificación de Refinamiento P1 · Edición de usuarios, reactivación y PIN operativo

- **Fecha:** 17 de diciembre de 2026
- **Rama:** `feat/accounts-edit-and-pin` desde `develop` (`6b1b455`, PR #16)
- **Plan de referencia:** [Edición de usuarios y gestión operativa de PIN](../../plans/refinamiento-p1/feature-accounts-edicion-y-pin.md)

## 1. Cambios implementados

- **Edición unificada de perfil, rol, contraseña y PIN (`apps/accounts`):** nueva vista `GET/POST /accounts/users/<id>/edit/` y servicio transaccional `update_managed_user` con `select_for_update()`, savepoint para traducir colisiones `UniqueViolation` en `username`, cambio de rol integrado (solo para `Administrador` sobre otras cuentas no superusuario, auditando `user_role_changed` y actualizando grupos sin afectar grupos ajenos), validación de contraseña y PIN (4–6 dígitos), opción explícita para quitar PIN, `update_session_auth_hash` al cambiar la contraseña propia y auditoría post-commit (`user_updated`) sin registrar secretos. Se retiraron el botón redundante `Cambiar rol` del listado, la ruta `/accounts/users/<id>/role/`, `ManagedUserRoleForm` y `user_change_role.html`.
- **Reactivación de bajas (`apps/accounts`):** nueva vista `POST /accounts/users/<id>/reactivate/` y servicio idempotente `reactivate_managed_user` con la misma jerarquía de roles que la baja y auditoría `user_reactivated`.
- **Seguridad y permisos:** `Administrador` puede editar su propia cuenta (incluyendo nombre y PIN, sin cambiar su propio rol) y cualquier usuario salvo que un administrador no superusuario intente modificar un `superuser`; `Gerente` puede editar/reactivar `Mesero`, `Gerente` y su propia cuenta, pero recibe `403` + `admin_privilege_escalation_blocked` en GET/POST al intentar modificar a un `Administrador` o forzar un cambio de `role` en POST; `Mesero` recibe `403` en todos los endpoints de gestión. Vistas protegidas con `@never_cache`, `@sensitive_post_parameters` y `@sensitive_variables()`, y formularios con `PasswordInput(render_value=False)`.
- **Interfaz:** listado de `user_list.html` simplificado a `Editar` + `Dar de baja`/`Reactivar` dentro de `.catalog-actions` para eliminar el solapamiento vertical; nueva pantalla `user_edit.html`; aviso temprano no bloqueante en `/orders/tables/` cuando el operador autenticado no tiene PIN (con enlace directo a configurar su PIN si tiene permisos de gestión).

## 2. Evidencia de verificación

Ejecutado en `posrest-dev-web-1` (Python 3.13, Django 5.2 LTS, PostgreSQL 17.12):

| Comprobación | Resultado |
| --- | --- |
| `python manage.py check` | `0` incidencias |
| `python manage.py makemigrations --check --dry-run` | `No changes detected` (sin migraciones requeridas) |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | **110 pruebas OK** (`10.976s`, +7 pruebas nuevas en `apps/accounts/tests.py`) |
| `ruff check .` | `All checks passed!` |
| `DJANGO_SETTINGS_MODULE=config.settings.production ... python manage.py check --deploy` | Solo aviso esperado `security.W004` (HSTS pendiente de TLS definitivo) |
| `git diff --check` | Limpio |

## 3. Pendientes / limitaciones

- CI remota en GitHub al publicar la rama.
- Pulido visual global del resto de tablas, formularios y panel de cobros diferido a la Entrega 3 (`fix/ui-spacing-harmony`).
