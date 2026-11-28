# Contexto del proyecto

PosRest administrará operaciones de un restaurante mediante un monolito modular en Python y Django 5.2 LTS, con PostgreSQL 17 y Docker Compose. Un equipo de tres desarrolladores trabaja con VS Code, Git y GitHub, con apoyo de Codex y Antigravity.

El anfitrión de producción será Windows en un equipo físico del establecimiento (dejando evaluadas VM Linux o equipo dedicado Linux como alternativas futuras). Las estaciones accederán por navegador y LAN mediante Django Templates + HTMX + Alpine.js local y polling ligero, sin depender de Internet. La zona horaria operativa es `America/Mexico_City` (`USE_TZ = True`).

El código (apps, modelos, campos) usa inglés; la interfaz y la documentación usan español. El remoto informado por el PM es [RVMiranda/posrest_app](https://github.com/RVMiranda/posrest_app).

## Estado actual (handoff)

- **Base de entornos y gobierno lista:** `requirements/{base,dev,prod}.txt`, `compose.yaml` + `compose.override.yaml` (desarrollo) + `compose.prod.yaml` (producción), `docs/adr/` y `docs/operations/`.
- **Primera app implementada y verificada (`backend/apps/accounts`):** `AUTH_USER_MODEL = "accounts.User"`, roles iniciales (`admin`, `manager`, `waiter`), campo opcional `pin_hash` (4–6 dígitos con hash), restricciones `CheckConstraint` en PostgreSQL, Django Admin exclusivo para `Administrador`, auditoría en `posrest.audit`, migración inicial `0001_initial.py` aplicada y 12 pruebas aprobadas ([reporte](../reports/fase-1-accounts.md)).
- **Git:** rama `main` contiene la base del proyecto y `develop` integra los módulos verificados (`apps/accounts`). Reglas de ramas (`main`, `develop`, `feat/*`, `phase/*`, `fix/*`), commits en español y compatibilidad Windows/macOS documentadas en [git-y-github.md](../rules/git-y-github.md).
- **Siguiente objetivo:** cerrar definiciones de negocio con el cliente para iniciar Fase 2 (`mesa → orden → comanda`). Ver [plan de Fase 1](../plans/fase-1-fundamentos.md).

## Pendientes con el cliente / PM

- Confirmar versión y edición de Windows, hardware, red y periféricos (y separación de red operativa e invitados).
- Validar con el cliente los detalles del primer flujo (`mesa → orden → comanda`), uso de PIN de 4–6 dígitos por acción en estaciones compartidas y los [permisos](../requirements/roles-e-integridad.md), incluidos los roles de cajero y cocinero.
- Acordar pérdida máxima de datos (RPO), tiempo objetivo de recuperación (RTO) y destino externo cifrado para respaldos.
