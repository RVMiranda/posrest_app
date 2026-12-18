# Verificación de catálogo y movimientos de Inventario

- Fecha de verificación: 18 de diciembre de 2026.
- Rama: `feat/inventory-catalog-movements`, desde `develop` en `c3ca2f7`.
- Alcance: [PR 1 de Fase 5](../../plans/fase-5/feature-inventory-catalogo-y-movimientos.md). La integración con comandas y la resolución de mermas corresponden al [PR 2](../../plans/fase-5/feature-inventory-integracion-ordenes.md).

## Entrega

- `Supplier` mantiene un catálogo independiente. `InventoryItem` referencia al proveedor vigente y reserva un vínculo único y opcional con Menú. `InventoryBalance` materializa el saldo por artículo y su revisión. `InventoryMovement` conserva el historial inmutable con costo, saldo, unidad, actor e instante de cada operación.
- PostgreSQL inicializa el saldo en cero y serializa las operaciones manuales sobre el artículo y su saldo. La operación valida signos, precisión, cotas, versión e identidad. El servicio escribe la auditoría con el mismo instante y en la misma transacción. Una repetición idéntica recupera el movimiento guardado.
- Entradas, mermas y ajustes se registran mediante formularios HTML. La merma y el ajuste que reduce stock requieren el PIN propio. La verificación compartida pasó a `apps/accounts` mediante migraciones de estado que conservan `orders_operatorpinattempt`.
- Administrador y Gerente cuentan con los permisos operativos. Se comprobó que Mesero recibe `403` incluso con permisos residuales. Django Admin conserva la consulta para Administrador. Se incluyeron filtros, contadores de stock, proveedores y kardex paginado.

## Comprobaciones locales

| Comprobación | Resultado |
| --- | --- |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | 127 pruebas aprobadas sobre PostgreSQL 17.12. Incluye códigos duplicados y mermas concurrentes con conexiones independientes, cambio de revisión entre validación y escritura, reintentos, PIN compartido, permisos, consultas sin N+1 y rollback conjunto al fallar la auditoría. |
| `python manage.py check` y `python manage.py makemigrations --check --dry-run` | Correctos. El estado de las migraciones coincide con los modelos. |
| `ruff check backend infra/postgres` y `git diff --check` | Correctos. |
| `python manage.py check --deploy` con configuración de producción | Aviso `security.W004` por HSTS, ya identificado en el [plan de despliegue](../../operations/entornos-y-despliegue.md). Su activación depende de validar HTTPS en la LAN. |
| Instalación limpia y actualización desde `c3ca2f7` | `migrate` como migrador y `sync_roles` correctos con roles separados. La base incremental se creó con el código y el script originales de `c3ca2f7`. El contador de cinco intentos se conserva y bloquea un PIN correcto durante la ventana. En una copia restaurada se revirtieron y reaplicaron las migraciones de estado del contador. |
| Rol cotidiano y reejecución de `init-roles.sh` | Lectura de saldo y kardex y registro desde el servicio correctos. PostgreSQL rechazó `INSERT`, `UPDATE`, `DELETE` y `TRUNCATE` directos con `42501` sobre ambas tablas. Se comprobó el dueño `NOLOGIN` de la función, su `search_path` y la ausencia de ejecución para `PUBLIC`. |
| `pg_dump -Fc` y `pg_restore --exit-on-error` en copia aislada | Con propietarios y ACL preservados, se validaron el kardex, el trigger, la bitácora, el bloqueo de PIN y el saldo `3.625` con revisión `2`. Se revirtió y reaplicó `inventory.0002` como migrador, y se repitieron las comprobaciones. |
| Edge mediante Playwright | A 1440, 1280 y 390 px, el filtro se envió con Enter y el foco avanzó al Kardex con Tab. A 390 px el desplazamiento horizontal quedó contenido en la tabla. Con JavaScript desactivado y acceso limitado al servidor local se verificaron el alta de proveedor y artículo, edición, baja y reactivación, entrada, merma con PIN y ajuste. |

La prueba de restauración mostró que preparar los privilegios por defecto en la base destino antes de `pg_restore` puede reintroducir DML sobre tablas protegidas. El [procedimiento de recuperación](../../operations/respaldos-y-restauracion.md#ensayo-de-recuperación-con-roles-separados) establece restaurar en una base vacía, sincronizar los roles después y comprobar las ACL antes de habilitar la aplicación. Para actualizar un volumen existente, el [procedimiento de despliegue](../../operations/entornos-y-despliegue.md#2-producción-posrest-prod-con-separación-de-credenciales-postgresql) establece preparar el rol interno antes de migrar.

## Traspaso a Antigravity

- Revisar `backend/apps/inventory/migrations/0002_stock_operations.py` junto con `infra/postgres/init-roles.sh`. Verificar que los privilegios del rol interno y los rechazos del rol cotidiano coincidan tras una instalación y tras una restauración.
- Contrastar `apps/inventory/services.py` con el contrato de idempotencia. El ajuste primero reconoce su intención previa, y una operación nueva exige la revisión presentada incluso si la existencia cambió después de validar el formulario. El saldo, el kardex y `AuditEvent` confirman o revierten juntos.
- Verificar que las dos migraciones de estado conservan la tabla del PIN y que el contador se comparte con Órdenes. Revisar el flujo HTML de proveedor, artículo y movimientos con teclado.
- La entrega queda en la rama local para auditoría. Se usaron bases y cuentas desechables para las pruebas.
