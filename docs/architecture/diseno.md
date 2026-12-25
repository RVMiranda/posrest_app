# Diseño técnico

La base del proyecto usa Django 5.2 LTS y PostgreSQL 17 con zona horaria operativa `America/Mexico_City` (`USE_TZ = True`). Las dependencias y contenedores se separan por entorno manteniendo una base común (`requirements/base.txt` y `compose.yaml`) con extensiones para desarrollo (`dev.txt`, `compose.override.yaml`) y producción (`prod.txt`, `compose.prod.yaml`).

Las decisiones arquitectónicas detalladas se registran en [docs/adr/](../adr/README.md) y los procedimientos operativos en [docs/operations/](../operations/README.md).

```mermaid
flowchart LR
  browser[Navegador local] -->|HTTP en localhost / HTTPS LAN en prod| web[Django]
  web -->|Red Docker interna| db[PostgreSQL]
  db --- volume[Volumen persistente]
```

## Interfaz operativa y actualizaciones

Se utilizará **Django Templates + HTMX + Alpine.js puntual + CSS moderno** servidos localmente sin dependencias de Internet ([ADR-0002](../adr/0002-estrategia-ui-y-actualizaciones.md)). La actualización de mesas y órdenes iniciará con polling ligero. El panel de Django Admin queda restringido exclusivamente al rol `Administrador` ([ADR-0001](../adr/0001-modelo-usuario-y-permisos.md)).

## Límites del primer flujo e integridad

Las apps de dominio se incorporan gradualmente por fase respetando un grafo acíclico de dependencias ([Fase 2 — Auditoría](../plans/fase-2-auditoria.md) → [Fase 3 — Catálogos](../plans/fase-3-catalogos.md) → [Fase 4 — Órdenes y cobros](../plans/fase-4-ordenes-y-cobros.md) → [Fase 5 — Inventario](../plans/fase-5-inventario.md) → [Fase 6 — Recetario](../plans/fase-6-recetario.md)):

```mermaid
flowchart LR
  orders[apps/orders] --> inventory[apps/inventory]
  orders --> tables[apps/tables]
  orders --> menu[apps/menu]
  orders --> audit[apps/audit]
  orders --> accounts[apps/accounts]
  inventory --> menu
  inventory --> audit
  inventory --> accounts
  recipes[apps/recipes] --> menu
  recipes --> audit
  recipes --> accounts
  tables --> accounts
  tables --> audit
  menu --> accounts
  menu --> audit
  audit --> accounts
```

`tables`, `menu`, `audit`, `inventory` y `recipes` nunca importan `orders`; `menu` nunca importa `inventory` ni `recipes` ([ADR-0005](../adr/0005-inventario-kardex-y-acoplamiento.md), [ADR-0006](../adr/0006-recetario-desacoplado-de-inventario.md)). En Recetario, las fichas internas tienen título propio y las fichas comerciales pueden vincularse 1:1 a Menú. Las dependencias técnicas del módulo son `menu`, `accounts` y `audit`. La autorización usa permisos granulares de Django para permitir ampliar roles o estaciones en el futuro sin reescribir servicios.

Al implementar estos dominios:
- Las vistas recibirán, autorizarán y validarán solicitudes.
- Los servicios coordinarán acciones con efectos sobre varios registros dentro de transacciones cortas.
- PostgreSQL protegerá las invariantes mediante restricciones, bloqueos explícitos y claves de idempotencia contra duplicados o condiciones de carrera.
- Los efectos externos (como impresión) contarán con reintentos controlados fuera de la transacción principal.
- Las operaciones críticas que consuman `apps/audit` comparten transacción e instante con la bitácora de solo inserción en PostgreSQL. El logger `posrest.audit` emite el resumen después del commit. Ver [ADR-0004](../adr/0004-auditoria-persistente.md).

## Decisiones pendientes de despliegue

Se mantiene Windows como servidor físico objetivo para esta etapa ([ADR-0003](../adr/0003-despliegue-windows-y-entornos.md)), dejando documentadas las alternativas (VM Linux o equipo dedicado con Linux) para evaluación antes de producción. Quedan por validar en hardware real: edición de Windows, arranque desatendido, proxy inverso con HTTPS en LAN, credenciales separadas de ejecución y migración, y política de respaldos cifrados.
