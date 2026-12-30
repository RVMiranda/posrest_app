# Plan de Refinamiento Prioridad 2 — Ajustes pre-demostración del cliente

- **Fecha:** 28 de diciembre de 2026 (actualizado 30 de diciembre de 2026)
- **Estado:** Reglas aprobadas por el PM el 30 de diciembre de 2026. Planes complementados tras la segunda auditoría técnica. Implementación y verificación pendientes.
- **Base:** `develop` (`fd0391e`, con Fases 1 a 6 completas y 156 pruebas aprobadas en PostgreSQL 17.12).
- **ADR aplicable:** [ADR-0007](../adr/0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md).
- **Referencias:** [Contexto del proyecto](../context/proyecto.md) · [Órdenes, comandas y cobro](../requirements/ordenes-y-comandas.md) · [Recetario](../requirements/recetario.md) · [Reportes de Refinamiento P2](../reports/refinamiento-p2/README.md).

## 1. Objetivo

Incorporar los cuatro ajustes confirmados con el cliente antes de la demostración, mitigando todos los riesgos de concurrencia, permisos, compatibilidad de reintentos y maquetación sobre los módulos integrados (`accounts`, `audit`, `tables`, `menu`, `orders`, `inventory` y `recipes`):

1. **Retirar el acceso del `Mesero` al Recetario** (`apps/recipes`), reservando consulta y gestión exclusivamente a `Administrador` y `Gerente`, con cierre inmediato incluso para sesiones ya abiertas.
2. **Corregir redacción y maquetación del comprobante de pago** (`Comprobante de pago`, `Orden` y `Mesa` en la misma fila, estilos exclusivos del comprobante y pruebas de límites extremos en 58 mm y 80 mm, incluido un folio de orden de 19 dígitos junto a un código de mesa de 20 caracteres).
3. **Registrar meseros activos del día por turno (`Matutino` / `Vespertino`)** mediante cabecera serializada `DailyShift`, exigiendo seleccionar mesero activo en turno al abrir mesa y permitiendo a `Administrador` y `Gerente` reasignar el mesero en cuenta abierta **transfiriendo la operación** a la cuenta fijada en la orden. Se conserva `opened_by` para auditoría.
4. **Incorporar Paquetes / Combos y "Comida del día"** (desde 1 solo platillo, bebida opcional y opción por paquete **"Restablecer automáticamente"** cada día operativo) en `apps/menu`, con desglose estructurado congelado (`OrderItemComponent`) en `apps/orders`, refresco de catálogo en Servicio y **descuento automático de inventario** compatible con reintentos previos y `InventoryWasteReview` por componente.

## 2. Entregas y orden de ejecución (de menor a mayor acoplamiento)

Se mantienen **4 PRs independientes** hacia `develop`:

| Orden | Plan detallado | Rama desde `develop` | Migraciones | Módulos tocados | Depende de |
| --- | --- | --- | --- | --- | --- |
| 0 | Documentación y ADR | `docs/refinamiento-p2-planes` | Ninguna | `docs/` | Revisión del PM |
| 1 | [Retirar acceso de Mesero al Recetario](refinamiento-p2/fix-recipes-acceso-mesero.md) | `fix/recipes-waiter-access` | Ninguna | `apps/accounts` (`sync_roles`), `apps/recipes` | PR 0 integrado |
| 2 | [Formato y título del comprobante de pago](refinamiento-p2/fix-orders-formato-comprobante.md) | `fix/orders-receipt-layout` | Ninguna | `templates/orders/receipt.html`, `static/orders/ticket.css`, `apps/orders` (pruebas) | Independiente (tras PR 1) |
| 3 | [Registro diario de meseros por turno y asignación en mesa](refinamiento-p2/feature-accounts-turnos-meseros.md) | `feat/waiters-daily-shifts` | Aditiva en `accounts` (`ServiceWaiter`, `DailyShift`, `DailyShiftMember`) y `orders` (`Order`) | `apps/accounts`, `apps/audit/contracts.py`, `apps/orders` | Integrar después de PR 1 y PR 2 |
| 4 | [Paquetes / Combos y Comida del día con descuento de inventario](refinamiento-p2/feature-menu-paquetes-comida-del-dia.md) | `feat/menu-combos-daily-meal` | Aditiva en `menu`, `orders` (`OrderItemComponent`) e `inventory` (`inventory_unique_sale_line_item` y `inventory_post_sale`) | `apps/menu`, `apps/inventory`, `apps/orders`, `apps/audit/contracts.py`, `docs/operations/` | Integrar después de PR 3 |

## 3. Reglas transversales de estabilidad pre-demostración

- **Compatibilidad retroactiva y recuperación.** Las columnas nuevas conservan el historial sin asignaciones ni composiciones retroactivas inventadas. El PR 4 preserva la clave previa de venta estándar y su unicidad por línea en la operación SQL. Tras registrar ventas de paquetes con varios movimientos por línea, la recuperación ordinaria corrige hacia adelante para conservar las operaciones posteriores.
- **Grafo acíclico intacto:** `orders → inventory / menu / tables / audit / accounts`; `inventory → menu / audit / accounts`; `recipes → menu / audit / accounts`. La función valida el vínculo de la venta con la línea o su componente congelado. La actualización de `public.inventory_post_sale(...)` preserva `OWNER TO posrest_inventory_writer`, `SECURITY DEFINER`, `SET search_path = pg_catalog` y ACL, verificada tras instalación limpia, actualización incremental, reejecución de `init-roles.sh` y `pg_restore`.
- **Operación offline y degradación sin JS:** CSS y JS 100 % locales, formularios utilizables sin JavaScript, validación de servidor y CSRF en toda mutación.
- **Verificación obligatoria en cada PR:** suite completa en PostgreSQL 17.12 (`DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput`), instalación limpia e incremental con roles separados (`migrator` / `app` donde haya migración), `sync_roles`, `manage.py check`, `makemigrations --check --dry-run`, `ruff check backend infra/postgres`, `git diff --check`, `check --deploy` y revisión visual en navegador (1440, 1280, 390 px y 58/80 mm para ticket).
- **Evidencia:** cada entrega registra su reporte en [docs/reports/refinamiento-p2/](../reports/refinamiento-p2/README.md).
