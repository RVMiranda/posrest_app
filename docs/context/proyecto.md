# Contexto del proyecto

PosRest administrará operaciones de un restaurante mediante un monolito modular en Python y Django 5.2 LTS, con PostgreSQL 17 y Docker Compose. Un equipo de tres desarrolladores trabaja con VS Code, Git y GitHub, con apoyo de Codex y Antigravity.

El anfitrión de producción será Windows en un equipo físico del establecimiento (dejando evaluadas VM Linux o equipo dedicado Linux como alternativas futuras). Las estaciones accederán por navegador y LAN mediante Django Templates + HTMX + Alpine.js local y polling ligero, sin depender de Internet. La zona horaria operativa es `America/Mexico_City` (`USE_TZ = True`).

El código (apps, modelos, campos) usa inglés; la interfaz y la documentación usan español. El remoto informado por el PM es [RVMiranda/posrest_app](https://github.com/RVMiranda/posrest_app).

## Estado actual (handoff)

- **Base de entornos y gobierno disponible:** `requirements/{base,dev,prod}.txt`, configuraciones Compose de desarrollo y producción, `docs/adr/` y `docs/operations/`. El aislamiento de datos y credenciales sigue en el [plan de corrección](../plans/fix-fase-1-fundamentos.md).
- **Primera app implementada y verificada (`backend/apps/accounts`):** `AUTH_USER_MODEL = "accounts.User"`, roles iniciales (`admin`, `manager`, `waiter`), campo opcional `pin_hash` (4–6 dígitos con hash), restricciones `CheckConstraint` en PostgreSQL, Django Admin exclusivo para `Administrador`, auditoría en `posrest.audit`, migración inicial `0001_initial.py` aplicada y 12 pruebas aprobadas ([reporte](../reports/fase-1-accounts.md)).
- **Git:** rama `main` contiene la base del proyecto y `develop` integra los módulos verificados (`apps/accounts`). Reglas de ramas (`main`, `develop`, `feat/*`, `phase/*`, `fix/*`), commits en español y compatibilidad Windows/macOS documentadas en [git-y-github.md](../rules/git-y-github.md).
- **Siguiente objetivo:** cerrar definiciones de negocio con el cliente para iniciar Fase 2 (`mesa → orden → comanda`). Ver [plan de Fase 1](../plans/fase-1-fundamentos.md).
- **Cobros:** el cliente confirmó que el mesero puede cobrar una cuenta abierta. El alcance actual opera sin un rol específico de caja, que se podrá evaluar más adelante.

## Pendientes con el cliente / PM

- Confirmar versión y edición de Windows, hardware, red y periféricos (y separación de red operativa e invitados).
- Validar con el cliente los detalles del primer flujo (`mesa → orden → comanda`), el uso y longitud del PIN por acción en estaciones compartidas, el rol de cocinero y el alcance y las transiciones del cobro por meseros. Ver [roles e integridad](../requirements/roles-e-integridad.md).
- Acordar pérdida máxima de datos (RPO), tiempo objetivo de recuperación (RTO) y destino externo cifrado para respaldos.
