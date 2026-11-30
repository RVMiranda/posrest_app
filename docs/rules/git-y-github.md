# Reglas de Git, ramas, commits y GitHub

Estas reglas aplican a todo el equipo (desarrolladores en Windows y macOS, Codex y Antigravity) para mantener un historial limpio, seguro y compatible entre sistemas operativos.

## 1. Estrategia de ramas

| Rama | Propósito | Reglas |
| --- | --- | --- |
| `main` | Versión final y estable lista para producción. *(Si más adelante se requiere una rama `production` separada, se decidirá mediante ADR).* | Protegida. Sin push directo ni force-push. Recibe cambios mediante Pull Request desde `develop` (o `hotfix/*` en emergencias), conforme a la regla de revisión vigente. |
| `develop` | Rama de desarrollo segura. Contiene únicamente cambios revisados y probados, seguros para hacer `pull` por cualquier integrante del equipo. | Protegida. Sin push directo. Recibe cambios mediante Pull Request desde ramas de feature, fase o arreglo, conforme a la regla de revisión vigente. |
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
- Todo PR hacia `develop` o `main` requiere evidencia de pruebas ejecutadas en PostgreSQL. La regla habitual exige una aprobación de otra persona. El PM retiró temporalmente la aprobación obligatoria mientras se incorporan los colaboradores. Los PR y la resolución de conversaciones siguen siendo obligatorios.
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

## 5. Protección de ramas y CI en GitHub

- `main` y `develop` exigen PR, conversaciones resueltas y un merge commit para conservar los commits originales. Se bloquean el push directo, el force-push y la eliminación.
- Restablecer la aprobación obligatoria cuando el PM confirme los colaboradores. La regla puede descartar aprobaciones obsoletas al publicar cambios.
- La CI de GitHub Actions ejecuta Ruff, comprobaciones de Django y pruebas en PostgreSQL. También valida que Compose pueda resolver ambos entornos con valores de prueba. Antes de exigir un chequeo en la protección de ramas, comprobar que los PR pendientes pueden ejecutarlo.
