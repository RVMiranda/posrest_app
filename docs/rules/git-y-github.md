# Reglas de Git, ramas, commits y GitHub

Estas reglas aplican a todo el equipo (desarrolladores en Windows y macOS, Codex y Antigravity) para mantener un historial limpio, seguro y compatible entre sistemas operativos.

## 1. Estrategia de ramas

| Rama | Propósito | Reglas |
| --- | --- | --- |
| `main` | Versión final y estable lista para producción. *(Si más adelante se requiere una rama `production` separada, se decidirá mediante ADR).* | Protegida. Sin push directo ni force-push. Solo recibe cambios mediante Pull Request aprobado desde `develop` (o `hotfix/*` en emergencias). |
| `develop` | Rama de desarrollo segura. Contiene únicamente cambios revisados y probados, seguros para hacer `pull` por cualquier integrante del equipo. | Protegida. Sin push directo. Recibe cambios mediante Pull Request aprobado desde ramas de feature, fase o arreglo. |
| `feat/<area>-<resumen>` o `phase/<n>-<nombre>` | Desarrollo de una nueva funcionalidad o fase. | Se permite push constante para revisión continua y respaldo. Se integra en `develop` mediante PR cuando pasa pruebas y revisión. |
| `fix/<area>-<resumen>` | Corrección de errores o ajustes de una característica en desarrollo. | Sale de `develop` y regresa a `develop` por PR. |
| `hotfix/<resumen>` | Corrección urgente sobre producción (`main`). | Sale de `main` y se integra por PR a `main` y luego a `develop`. |
| `docs/<tema>` o `chore/<tema>` | Cambios exclusivos de documentación o mantenimiento/configuración. | Sale de `develop` y regresa a `develop` por PR. |

### Nombres de ramas
- **Idioma:** inglés, en minúsculas, separando palabras con guiones (`-`), sin acentos, espacios ni caracteres especiales.
- **Ejemplos válidos:** `feat/accounts-user-roles`, `phase/2-orders-flow`, `fix/accounts-admin-redirect`, `docs/git-workflow`.

## 2. Convención de commits

- **Idioma:** **español**, para asegurar lectura clara de todo el equipo.
- **Formato:** `tipo(área): resumen descriptivo`
  - Tipos permitidos: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`.
  - Debe explicar con claridad **qué funcionalidad, implementación o corrección** aporta, sin ser excesivamente extenso (idealmente <= 72 caracteres en la primera línea).
  - Si un commit incluye una migración o detalle importante, agregar un cuerpo breve separado por una línea en blanco.

**Ejemplos correctos:**
- `feat(accounts): agrega modelo de usuario personalizado con roles y pin opcional`
- `fix(orders): evita envio duplicado de comandas por doble clic`
- `docs(rules): define estrategia de ramas, commits y compatibilidad windows-mac`
- `chore(docker): separa configuracion de desarrollo y produccion`

**Evitar:**
- `cambios varios`, `fix`, `update`, `wip` (en ramas integradas a `develop`/`main`).

## 3. Pull Requests y revisión

- Usar la plantilla [.github/PULL_REQUEST_TEMPLATE.md](../../.github/PULL_REQUEST_TEMPLATE.md).
- Mantener PR pequeños y enfocados en un solo objetivo.
- Todo PR hacia `develop` o `main` requiere revisión de otra persona y evidencia de pruebas ejecutadas en PostgreSQL.
- Si dos ramas agregan migraciones en la misma app, coordinar el orden con el responsable antes de hacer merge y verificar `python manage.py makemigrations --check --dry-run`.
- Los agentes (Codex y Antigravity) **no hacen commits, merges ni push** sin autorización expresa del PM.

## 4. Compatibilidad Windows y macOS

El equipo trabaja en computadoras Windows y macOS desplegando sobre contenedores Linux. Para evitar conflictos de saltos de línea y archivos basura:

- [.gitattributes](../../.gitattributes) fuerza saltos de línea `LF` en código, configuración y documentación, y `CRLF` únicamente en scripts de Windows (`.ps1`, `.bat`, `.cmd`).
- [.editorconfig](../../.editorconfig) estandariza UTF-8, `LF`, sangría y saltos finales en VS Code (se recomienda instalar la extensión *EditorConfig for VS Code*).
- [.gitignore](../../.gitignore) excluye `.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`, `.env` y respaldos locales.
- [pyproject.toml](../../pyproject.toml) centraliza las reglas de formato y lint (`ruff`) tanto en local como dentro de Docker.

### Configuración recomendada en cada equipo (una sola vez)

```bash
git config --global core.autocrlf input   # macOS / Linux
git config --global core.autocrlf false   # Windows (deja el control a .gitattributes)
git config --global fetch.prune true
```

## 5. Protección sugerida en GitHub (requiere aprobación del PM)

Cuando el PM autorice configurar el repositorio remoto en GitHub:
1. Proteger `main` y `develop`: exigir Pull Request, mínimo 1 aprobación, descartar aprobaciones obsoletas tras nuevos pushes y bloquear force-push/eliminación.
2. Activar CI (GitHub Actions) para ejecutar `ruff check`, `manage.py check`, `makemigrations --check --dry-run` y pruebas contra PostgreSQL en cada PR.
