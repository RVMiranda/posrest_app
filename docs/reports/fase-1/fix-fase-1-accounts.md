# Verificación de las correcciones de cuentas

- **Fecha** 28 de noviembre de 2026
- **Rama local** `fix/accounts-role-consistency`, basada en `develop` (`2f371dd`)

## Cambios verificados

- Por decisión del PM, las altas, bajas y cambios de rol se gestionan en el panel operativo. Django Admin ofrece consulta de usuarios y grupos a los administradores. El servicio de cambio de rol actualiza los grupos de rol y los privilegios asociados en una transacción, conservando los grupos que corresponden a otras funciones.
- La colisión de nombre de usuario se presenta como error de formulario. Dos solicitudes simultáneas de alta en PostgreSQL dejan una sola cuenta. Los demás fallos de integridad conservan su manejo habitual. Solicitar la baja de una cuenta inexistente devuelve HTTP 404.
- Los eventos de alta, baja y cambio de rol se escriben en `posrest.audit` después del commit y los intentos denegados conservan su registro. Las pruebas comprueban que un rollback omite los eventos de éxito. El PM confirmó el uso de este logger en Fase 1 y dejó la definición de auditoría persistente para antes de implementar cobros.
- Se simplificó la comprobación de permisos al recibir un alta de administrador. Se conservó la sincronización automática de los grupos de rol para mantener la preparación anterior del catálogo durante altas y cambios de rol. La regresión de `sync_roles` verifica permisos, identidad de los grupos y conservación de grupos ajenos a los roles.

## Comprobaciones

| Comprobación | Resultado |
| --- | --- |
| `ruff check .` | Sin incidencias. |
| `python manage.py check` | Sin incidencias. |
| `python manage.py makemigrations --check --dry-run` | Django no detectó cambios de esquema. |
| `python manage.py test --noinput --verbosity=1 --buffer` | 21 pruebas aprobadas en una base temporal limpia de PostgreSQL 17.12. La suite aplicó las migraciones desde cero y cubrió las dos restricciones del modelo, permisos efectivos, rutas de escritura, concurrencia y auditoría. |
| Inventario en solo lectura en PostgreSQL de desarrollo | `auth_user` ausente. Cero cuentas en grupos de rol ajenos, administradores sin `is_staff` o permisos directos de gestión de usuarios asignados a meseros. |

La reconciliación de datos fue innecesaria en la base local inspeccionada. Si otro entorno se inicializó desde `main`, debe verificarse si contiene usuarios heredados antes de promover la versión. Las comprobaciones de infraestructura y producción pertenecen al bloque de Antigravity, y el PIN operativo continúa sujeto a validación con el cliente.

El 30 de noviembre se repitieron las 21 pruebas y las comprobaciones de Django y Ruff con las correcciones de infraestructura y cuentas juntas en dos proyectos de prueba. Pasaron todas las comprobaciones. La integración de las ramas en `develop` sigue pendiente.
