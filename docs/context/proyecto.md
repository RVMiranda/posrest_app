# Contexto del proyecto

PosRest administrará operaciones de un restaurante mediante un monolito modular en Python y Django 5.2 LTS, con PostgreSQL 17 y Docker Compose. Un equipo de tres desarrolladores trabaja con VS Code, Git y GitHub, con apoyo de Codex y Antigravity.

El anfitrión de producción será Windows en un equipo físico del establecimiento (dejando evaluadas VM Linux o equipo dedicado Linux como alternativas futuras). Las estaciones accederán por navegador y LAN mediante Django Templates + HTMX + Alpine.js local y polling ligero, sin depender de Internet. La zona horaria operativa es `America/Mexico_City` (`USE_TZ = True`).

El código (apps, modelos, campos) usa inglés; la interfaz y la documentación usan español. El remoto informado por el PM es [RVMiranda/posrest_app](https://github.com/RVMiranda/posrest_app).

## Estado actual (handoff)

- **Base de entornos y gobierno lista:** `requirements/{base,dev,prod}.txt`, configuraciones Compose aisladas (`posrest-dev` / `posrest-prod`), roles mínimos en PostgreSQL, respaldos binarios en PowerShell, CI en PostgreSQL, `docs/adr/` y `docs/operations/`.
- **Primera app implementada y verificada (`backend/apps/accounts`):** `AUTH_USER_MODEL = "accounts.User"`, roles iniciales (`admin`, `manager`, `waiter`), campo opcional `pin_hash` (4–6 dígitos con hash), restricciones `CheckConstraint` en PostgreSQL, Django Admin exclusivo para `Administrador`, auditoría en `posrest.audit`, migración inicial `0001_initial.py` aplicada y pruebas aprobadas en PostgreSQL ([reportes de Fase 1](../reports/fase-1/README.md)).
- **Fase 2 completada e integrada (`backend/apps/audit`, PR #5):** bitácora persistente de solo inserción (`AuditEvent`), protección en PostgreSQL por rol cotidiano + trigger `BEFORE UPDATE OR DELETE`, reloj compartido `occurred_at`, `sync_roles` por `(app_label, model, codename)`, consulta `/audit/` paginada por cursor y prueba real de roles en CI ([reporte de Fase 2](../reports/fase-2/verificacion-auditoria-persistente.md)).
- **Fase 3 completada e integrada (`backend/apps/tables`, `backend/apps/menu` + assets locales, PRs #6 y #7):** catálogos de mesas y menú con baja lógica, unicidad case-insensitive, control optimista HTTP `409`, `apps.menu.selectors.available_products`, `HTMX 2.0.11` + `Alpine.js 3.17.6` locales con CSRF (cero CDN), Django Admin solo lectura y 61 pruebas aprobadas en PostgreSQL ([reportes de Fase 3](../reports/fase-3/README.md)).
- **Git:** `main` contiene la versión congelada previa. `develop` (`5f4ab6a`, PR #19) integra Fases 1 a 4 completas y las 3 entregas de Refinamiento Prioridad 1 (113 pruebas aprobadas en PostgreSQL 17.12). Las reglas de ramas, commits en español y compatibilidad Windows/macOS están en [git-y-github.md](../rules/git-y-github.md).
- **Fase 4 completada e integrada (PRs #8–#15):** Captura, Comandas, Excepciones, Cierre y cobros mixtos, Área de trabajo del mesero, Comprobantes de pago y ajuste de flujo de demostración integrados en `develop`. El procedimiento de devolución del dinero y su conciliación siguen pendientes ([pendientes de cierre y cobros](../reports/fase-4/por-confirmar-cierre-y-cobros.md)). Ver [plan de Fase 4](../plans/fase-4-ordenes-y-cobros.md).
- **Refinamiento Prioridad 1 completado e integrado (PRs #16–#19):** edición unificada de usuarios/rol/PIN y reactivación en `apps/accounts`, unidades restantes y efectivo recibido/cambio persistidos en PostgreSQL y comprobante (`orders.0004_payment_cash_tendered`), etiquetas *Apartar*, alertas persistentes y armonía visual global en `app.css`. Ver [reportes de Refinamiento P1](../reports/refinamiento-p1/README.md).
- **Siguiente fase intermedia planificada — Fase 5 (`apps/inventory`):** catálogo de almacén (código, nombre, tipo, proveedor, costo unitario, existencia y umbral mínimo), kardex inmutable de entradas/mermas/ajustes e integración 1:1 con productos contables de Menú y Órdenes para descuento automático y bloqueo de venta sin existencia. Ver [plan de Fase 5](../plans/fase-5-inventario.md), [requisitos de inventario](../requirements/inventario.md) y [ADR-0005](../adr/0005-inventario-kardex-y-acoplamiento.md).
- **Cobros:** el mesero puede cobrar directamente órdenes abiertas o cerradas (sin rol específico de caja en esta versión), validando su PIN operativo. Ver [órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md).

## Pendientes con el cliente / PM

- Confirmar versión y edición de Windows, hardware, red y periféricos (y separación de red operativa e invitados).
- Validar con el cliente la impresora y su flujo de confirmación, el alcance por mesa u orden, la autorización de cancelaciones y las políticas de saldo, reapertura y provisión de PIN para la operación. Ver [órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md).
- Acordar pérdida máxima de datos (RPO), tiempo objetivo de recuperación (RTO) y destino externo cifrado para respaldos.
