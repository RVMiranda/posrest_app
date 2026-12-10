# Verificación de Fase 4 · Excepciones y auditoría

- **Fecha:** 10 de diciembre de 2026.
- **Rama:** `feat/orders-exceptions-audit` desde `develop` (`4dd2b44`, PR #8 de Captura integrado).
- **Estado:** Implementado y verificado localmente en PostgreSQL 17.12. Pendientes revisión, CI e integración.

## Entregado

- Una entrada en preparación o entregada puede pasar a cancelada conservando la comanda, el producto y precio congelados, la cantidad y los datos de entrega. El total excluye el importe retirado y la mesa conserva su orden vigente.
- El retiro bloquea primero la orden y luego la entrada. Exige un motivo de catálogo, registra actor e instante en PostgreSQL y guarda `item_cancelled` en la misma transacción. El evento incluye estado previo e importe exacto. Repetir el mismo motivo conserva el evento original.
- El permiso provisional `orders.cancel_sent_item` se asigna a Administrador y Gerente. El Mesero puede ver el estado operativo de la entrada. La consulta de la bitácora sigue reservada a Administrador y Gerente. La función queda desactivada por defecto, con habilitación explícita exclusivamente en configuración de desarrollo.
- Una comanda con entradas canceladas se conserva para consulta histórica. Se bloquean las nuevas reimpresiones de ese documento para evitar el reenvío de entradas retiradas mientras se define el aviso a cocina.

## Evidencia

| Comprobación | Resultado |
| --- | --- |
| `ruff check backend infra/postgres`, `manage.py check`, `makemigrations --check --dry-run` | Pasaron. |
| `python manage.py test --noinput` | 83 pruebas aprobadas. Incluyen dos conexiones concurrentes con una sola transición, actor/fecha/motivo obligatorios en BD, conservación del historial, rollback, CSRF, permiso residual del Mesero y exclusión del importe. |
| `migrate --noinput` y dos ejecuciones de `sync_roles` en desarrollo | Se aplicó `orders.0002_sent_item_cancellation` después de `orders.0001_initial`. La prueba de sincronización verifica los permisos exactos de los tres grupos. |
| Configuraciones de desarrollo y producción | Desactivado por defecto. Desarrollo acepta `ORDER_SENT_ITEM_CANCELLATION_ENABLED=true`; producción permanece desactivada con esa variable. `check --deploy` reportó únicamente el aviso HSTS `security.W004` ya registrado. |

La migración conserva entradas existentes. Si la función llega a usarse y existen entradas canceladas, revertir a `0001` requiere un procedimiento de datos aprobado porque el esquema anterior carece de ese estado.

## Revisión local y pendientes

Para revisar la operación en una instancia de desarrollo separada de la web habitual, con la base de desarrollo ya migrada:

```powershell
docker compose run --rm --no-deps -p 127.0.0.1:8004:8000 -e ORDER_SENT_ITEM_CANCELLATION_ENABLED=true web python manage.py runserver 0.0.0.0:8000
```

Usar un Administrador o Gerente y abrir una orden con una entrada cuya impresión ya se haya confirmado. La instancia habitual de desarrollo conserva el ajuste predeterminado.

Siguen pendientes la autorización definitiva, el catálogo de motivos, el tratamiento de comandas pendientes o inciertas, el aviso a cocina y la liberación de órdenes abandonadas. Antes de habilitar cobros, PR 3 debe integrar el bloqueo de retiros cuando existan reservas y probarlo junto con las liquidaciones. [Plan de Excepciones](../../plans/fase-4/feature-orders-excepciones-y-auditoria.md).
