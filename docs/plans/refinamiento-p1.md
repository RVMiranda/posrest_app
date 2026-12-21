# Plan de Refinamiento Prioridad 1 — Fricciones operativas, usuarios y armonía visual

- **Fecha:** 16 de diciembre de 2026
- **Estado:** Planes aprobados por el PM (ramas separadas por entrega, reactivación de usuarios, persistencia de efectivo recibido/cambio en ticket y cambio de etiquetas a *Apartar*).
- **Base:** `develop` (`3728f66`, tras integrar Fase 4 completa y el ajuste de demostración PR #15).
- **Referencias:** [Contexto del proyecto](../context/proyecto.md) · [Plan de Fase 4](fase-4-ordenes-y-cobros.md) · [Pendientes de cierre y cobros](../reports/fase-4/por-confirmar-cierre-y-cobros.md) · [Reportes de Refinamiento P1](../reports/refinamiento-p1/README.md).

## 1. Objetivo

Eliminar las fricciones detectadas durante el uso real previo a la demostración y cerrar huecos operativos críticos de los módulos ya integrados (`accounts`, `orders` y estilos transversales) antes de iniciar Fase 5:

1. Permitir la **edición de usuarios y gestión operativa del PIN** desde `/accounts/users/` (más aviso temprano en Servicio si el operador no tiene PIN).
2. Corregir el cálculo de **unidades restantes** en cobros/reservas por productos, incorporar **calculadora de cambio en efectivo**, mejorar claridad de etiquetas y corregir detalles menores de auditoría en `apps/orders`.
3. Estandarizar el **espaciado y armonía visual** en toda la aplicación (`accounts`, `tables`, `menu`, `audit` y `orders`), corrigiendo botones pegados, desalineaciones en el panel de cobros y ritmo tipográfico/tabular.
4. Dejar trazada una **estrategia sin sobreingeniería para impresión en hora pico** lista para ejecutar en cuanto el cliente confirme la impresora térmica física.

## 2. Entregas y orden confirmado (ramas separadas y bajo acoplamiento)

Para evitar conflictos en archivos compartidos y mantener un historial limpio con revisiones independientes, se divide el trabajo en **3 PRs secuenciales + 1 guía técnica de impresión**:

| Orden | Plan detallado | Rama desde `develop` | Áreas principales | Depende de |
| --- | --- | --- | --- | --- |
| 1 | [Edición de usuarios, reactivación y PIN operativo](refinamiento-p1/feature-accounts-edicion-y-pin.md) | `feat/accounts-edit-and-pin` | `apps/accounts`, `templates/accounts/`, aviso no bloqueante en `apps/orders` | Ninguna (independiente) |
| 2 | [Cobros sin fricciones: unidades, cambio en ticket y apartados](refinamiento-p1/fix-orders-cobros-cambio-y-unidades.md) | `fix/orders-payment-ux` | `apps/orders` (`models.py`, migración `0004`, `payments.py`, `payment_forms.py`, `payment_views.py`), `apps/audit/contracts.py`, `receipt.html`, `payment-preview.js`, `workspace.js` | Integrar después de PR 1 |
| 3 | [Armonía visual y escala de espaciado global](refinamiento-p1/fix-ui-espaciado-y-armonia.md) | `fix/ui-spacing-harmony` | `backend/static/css/app.css` y plantillas transversales (`accounts`, `tables`, `menu`, `audit`, `orders`) | Integrar al final para pulir juntas las vistas de PR 1 y PR 2 |
| Guía | [Estrategia de impresión en hora pico](refinamiento-p1/spike-impresion-hora-pico.md) | Sin código hasta confirmar hardware | `docs/operations/` y configuración de estaciones Windows / impresora térmica | Confirmación de modelo e interfaz de impresora con el cliente |

## 3. Reglas transversales obligatorias

- **Migración acotada únicamente en PR 2:** PR 1 (`accounts`) y PR 3 (`CSS/plantillas`) no requieren migraciones. PR 2 (`orders`) añade `0004_payment_cash_tendered` (`tendered_amount` y `change_amount` en `OrderPayment` con `CheckConstraint` en PostgreSQL 17, verificada en instalación limpia y actualización desde `0003_close_payments`).
- **Cero regresiones de seguridad:** nunca registrar contraseñas ni PIN en logs, formularios re-renderizados o trazas de error; mantener `@sensitive_post_parameters`, `@sensitive_variables`, `OperationalExceptionReporterFilter`, permisos en servidor y bloqueo de escalación de privilegios (`Gerente` nunca modifica a `Administrador`).
- **Offline-first y degradación sin JS:** ningún recurso externo ni CDN; todas las pantallas y formularios siguen siendo operables con JavaScript desactivado.
- **Pruebas obligatorias antes de commit:** `manage.py check`, `makemigrations --check --dry-run`, `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` (PostgreSQL 17), `ruff check .`, `manage.py check --deploy`, `node --check` sobre JS modificados y revisión visual en navegador (escritorio 1440/1280 px y móvil 390 px, zoom 200 %).

## 4. Decisiones aprobadas por el PM (16 de diciembre de 2026)

1. **Ramas separadas:** las 3 entregas se implementarán en ramas independientes hacia `develop` (`feat/accounts-edit-and-pin` → `fix/orders-payment-ux` → `fix/ui-spacing-harmony`).
2. **Reactivación de usuarios:** incluida en PR 1 dentro de `/accounts/users/`, respetando la jerarquía de roles.
3. **Efectivo recibido y cambio persistidos en ticket:** incluidos en PR 2 con validación exacta en PostgreSQL y despliegue en el comprobante impreso (`receipt.html`).
4. **Etiquetas cotidianas desde ya:** sustituir `"Reservar por importe"` / `"Reservar por productos"` / `"Cancelar reserva"` por `"Apartar por importe"` / `"Apartar por productos"` / `"Cancelar apartado"` en PR 2 (sujeto a ajuste posterior si el cliente prefiere otra redacción).
