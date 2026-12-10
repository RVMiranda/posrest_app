# Alta del primer administrador y usuarios iniciales

Por seguridad, POSRest **no incluye usuarios ni contraseñas predeterminadas** en el código, migraciones ni documentación. En una instalación limpia (desarrollo o producción) es necesario crear manualmente el primer perfil de `Administrador`.

## 1. Prerrequisitos

- Tener los contenedores activos y saludables (`web` y `db`).
- Haber aplicado las migraciones (`migrate`) y sincronizado los grupos base (`sync_roles`).

## 2. Crear el primer Administrador en desarrollo

Ejecuta desde la raíz del repositorio en PowerShell o terminal (en modo interactivo, sin `-T`):

```powershell
docker compose up -d --wait
docker compose exec web python manage.py migrate
docker compose exec web python manage.py sync_roles
docker compose exec web python manage.py createsuperuser
```

El comando solicitará de forma interactiva:
1. `Username` (nombre de usuario).
2. `Email address` (opcional; puedes presionar Enter para omitirlo).
3. `Password` y confirmación (debe cumplir las reglas de seguridad de Django; no se muestra en pantalla).

### ¿Qué configura automáticamente?
El `UserManager.create_superuser` de `apps/accounts` asigna automáticamente:
- `role = "admin"` (`Administrador`)
- `is_staff = True`
- `is_superuser = True`

Esto cumple la restricción de PostgreSQL (`accounts_user_only_admin_can_be_staff`) y habilita acceso tanto al panel operativo (`/`) como a Django Admin (`/admin/`).

## 3. Crear el primer Administrador en producción

El procedimiento es el mismo, indicando los archivos de Compose de producción:

```powershell
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod exec web python manage.py sync_roles
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.prod exec web python manage.py createsuperuser
```

## 4. Iniciar sesión y crear el resto de usuarios

1. Abre `http://127.0.0.1:8000/accounts/login/` en el navegador (o la URL HTTPS de la LAN en producción).
2. Inicia sesión con el administrador recién creado.
3. Desde el **Panel operativo** (`/`):
   - Entra a **Administrar usuarios** (`/accounts/users/`) para dar de alta perfiles de `Gerente`, `Mesero` u otro `Administrador` (incluyendo opcionalmente el PIN numérico de 4 a 6 dígitos).
4. Tras integrar la corrección de cuentas, el **Panel Django Admin** (`/admin/`) queda reservado para consultas de administradores. Las altas, bajas y cambios de rol se realizan desde el panel operativo.

## 5. Buenas prácticas de seguridad

- **Nunca** escribas contraseñas reales en el repositorio, issues, PRs, documentación ni capturas de pantalla.
- Mantén el número de cuentas `Administrador` al mínimo indispensable.
- Para pruebas locales, usa credenciales propias de desarrollo distintas a las de producción.
- Las bajas de personal se realizan como desactivación lógica (`is_active = False`) desde `/accounts/users/` para conservar el historial y la auditoría.
