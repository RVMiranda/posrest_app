# Plan de corrección — Retirar acceso de Mesero al Recetario (PR 1)

- **Fecha:** 28 de diciembre de 2026 (actualizado 30 de diciembre de 2026)
- **Plan maestro:** [Refinamiento Prioridad 2](../refinamiento-p2.md) (PR 1 de 4)
- **Rama propuesta:** `fix/recipes-waiter-access` desde `develop`
- **Migraciones:** Ninguna (solo ajuste de permisos en `sync_roles`, predicado de autorización y pruebas)
- **Referencias:** [ADR-0007](../../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md) · [Requisitos de Recetario](../../requirements/recetario.md) · [Despliegue y sincronización de roles](../../operations/entornos-y-despliegue.md)

## 1. Objetivo

Cumplir la confirmación definitiva del cliente: el rol **Mesero no debe ver ni consultar las recetas de ninguna manera**. El módulo `/recipes/` queda restringido exclusivamente a **Administrador** y **Gerente** activos y autorizados, bloqueando de inmediato incluso sesiones de `Mesero` iniciadas antes de desplegar el cambio.

## 2. Cambios técnicos exactos

1. **`backend/apps/accounts/services.py` (`ROLE_PERMISSIONS`):**
   - Retirar `VIEW_RECIPE` de `ROLE_PERMISSIONS[User.Role.WAITER]` (el Mesero conserva únicamente `VIEW_TABLE`, `VIEW_MENU` y `*ORDER_PERMISSIONS`).
   - Mantener `VIEW_RECIPE` y `MANAGE_RECIPES` en `User.Role.ADMIN` y `User.Role.MANAGER`.
2. **`backend/apps/recipes/permissions.py`:**
   - Restringir `can_view_recipes(actor)` a:
     `actor.is_authenticated and actor.is_active and actor.role in {User.Role.ADMIN, User.Role.MANAGER} and actor.has_perm("recipes.view_recipe")`.
   - Así, incluso antes de ejecutar `sync_roles` o si a un `Mesero` se le conservara un permiso residual directo `recipes.view_recipe` o una sesión previa abierta, el servidor devuelve **`403 Forbidden`** en todas las rutas y selectores.
3. **Limpieza segura en `backend/apps/recipes/selectors.py` y `forms.py`:**
   - Eliminar las ramas muertas exclusivas de `User.Role.WAITER` (`scope == "menu"` o borrado de filtros `kind`/`status` para mesero), manteniendo `visible_recipes(actor)` protegido por `can_view_recipes(actor)` y el cursor firmado ligado a filtros y `scope` (`"all"`).
4. **Navegación (`templates/base.html` y `templates/accounts/dashboard.html`):**
   - Ambos usan `{% can_view_recipes user as show_recipes %}`: al restringir `can_view_recipes`, el enlace **Recetario** desaparece automáticamente de la barra superior para todo Mesero (incluido en `/orders/tables/`).
5. **Procedimiento de despliegue:**
   - Incluir obligatoriamente `python manage.py sync_roles` al actualizar entornos existentes (desarrollo y producción) para retirar `recipes.view_recipe` del grupo `Mesero` en base de datos, además de la guarda de rol en servidor.

## 3. Verificación obligatoria

- Actualizar `backend/apps/accounts/tests.py` (`test_sync_roles_management_command_is_idempotent`) verificando que el grupo `Mesero` ya no contiene `view_recipe`.
- Actualizar `backend/apps/recipes/tests.py` verificando que:
  - Una **sesión de `Mesero` iniciada antes de ejecutar `sync_roles`** (conservando temporalmente el permiso previo en grupo o permiso residual directo `recipes.view_recipe` y `recipes.manage_recipes`) recibe **`403`** en `/recipes/`, `/recipes/<pk>/`, `/recipes/<pk>/print/`, `/recipes/new/`, `/recipes/<pk>/edit/` y `/recipes/<pk>/state/` (en esta última, usar `POST` con CSRF válido), así como `PermissionDenied` en `visible_recipes`, `recipe_detail` y `create_recipe`.
  - Tras ejecutar `sync_roles`, la misma sesión sigue recibiendo `403` y en `/orders/tables/` el HTML renderizado **no** contiene `href="/recipes/"` ni la palabra `"Recetario"`.
  - `Administrador` y `Gerente` siguen operando con normalidad fichas internas y de Menú, búsqueda, cursor e impresión.
- Ejecutar `sync_roles` en desarrollo, suite completa en PostgreSQL 17.12, `manage.py check`, `makemigrations --check --dry-run`, `ruff check backend` y `git diff --check`.
- Registrar evidencia en `docs/reports/refinamiento-p2/verificacion-recetario-mesero.md`.
