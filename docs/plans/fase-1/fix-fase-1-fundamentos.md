# Plan de corrección de Fase 1

- **Fecha** 28 de noviembre de 2026
- **Estado** Correcciones locales verificadas. Integración y validación de despliegue pendientes.
- **Base revisada** `develop` en `2f371dd`

La revisión ejecutó en PostgreSQL 17 las 12 pruebas existentes de `accounts`, `ruff check .` y `makemigrations --check --dry-run` con resultados satisfactorios. `check --deploy` informó `security.W004` por HSTS. Los trabajos de este plan requieren su propia evidencia de cierre.

## Responsables y coordinación

| Responsable | Rama propuesta desde `develop` | Archivos de trabajo |
| --- | --- | --- |
| Codex | `fix/accounts-role-consistency` | `backend/apps/accounts/`, sus pruebas y su evidencia técnica. |
| Codex, después de la rama anterior | `fix/accounts-write-integrity` | Servicios, formularios, vistas y pruebas de `accounts`. |
| Antigravity | `fix/infra-environment-isolation` | `compose*.yaml`, `.env.example`, `infra/`, configuración de base de datos en `backend/config/settings/` y runbooks de entornos y respaldos. |
| Antigravity, después del aislamiento | `fix/deploy-validation` | Proxy y estáticos, comprobaciones de producción y runbooks asociados. |
| Antigravity, con autorización del PM | `feat/ci-postgres-checks` | `.github/workflows/`. El PM autoriza y coordina la configuración de las reglas remotas. |

Cada agente trabajará en su checkout y proyecto Compose, con puerto, credenciales y datos de prueba propios. Codex verificará `accounts` en Windows y Antigravity contrastará reproducibilidad y restauración desde su entorno. Si Antigravity dispone de macOS, también validará allí los comandos compatibles. El otro agente revisará la evidencia y una persona distinta del autor aprobará cada PR.

Las primeras ramas pueden avanzar en paralelo. Cada responsable conserva los archivos de su bloque. Si una comprobación de `accounts` requiere tocar ajustes compartidos, Antigravity coordina ese cambio antes de que Codex lo consuma. `README.md`, el índice de operaciones y la guía del primer administrador tienen cambios locales en curso. Cualquier ajuste de esos archivos se coordina con su autor antes de editar. El PM autoriza commits, merges y publicaciones conforme a las reglas del repositorio.

## Codex · `accounts`

| Prioridad | Trabajo | Evidencia de cierre |
| --- | --- | --- |
| Alta | Alinear el rol y los permisos efectivos en Django Admin y en los servicios. El PM debe decidir si las mutaciones sensibles se hacen solo desde el panel operativo o si Django Admin también puede ejecutarlas mediante la misma lógica. Revisar rol, perfiles privilegiados, grupos, permisos directos y altas y bajas. Inspeccionar inconsistencias existentes y preparar una reconciliación revisable si aparecen. | En PostgreSQL, un gerente convertido en mesero pierde el permiso de gestionar usuarios. Solo un administrador puede asignar el rol de administrador. Las pruebas cubren cada vía de escritura habilitada, un administrador creado desde la aplicación, el acceso de gerente y mesero, y la conservación de permisos legítimos durante la reconciliación. |
| Media | Gestionar la colisión esperada de nombre de usuario entre `full_clean()` y el guardado. Mantener la restricción de unicidad y tratar el error fuera del bloque que quedó en rollback. Revisar el manejo HTTP si el usuario objetivo desaparece antes de una baja. | Con conexiones independientes, dos altas simultáneas producen una sola cuenta. La otra solicitud recibe una respuesta controlada, sin HTTP 500 ni datos parciales. Un fallo de integridad ajeno a la colisión conserva su manejo de error y la ausencia del usuario se maneja de forma controlada. |
| Media | Emitir eventos de éxito en `posrest.audit` después del commit e incluir la vía de escritura de Admin que se apruebe. Mantener el registro de intentos denegados y aclarar con el PM si se necesita auditoría persistente en la misma transacción. | Alta, baja o cambio de rol confirmado genera el evento correspondiente. Un rollback carece de evento de éxito. Los intentos denegados conservan su registro y los eventos excluyen contraseñas, PIN y hashes. |
| Media | Validar `accounts.0001` para instalaciones limpias y revisar si algún entorno usó `auth_user` desde `main`. Si hay datos que preservar, acordar con el PM una transferencia ensayada en una copia antes de promover `develop`. | La migración limpia y `makemigrations --check --dry-run` pasan. Se registra el resultado del inventario. Si hay usuarios que conservar, una copia de prueba acredita la conservación de cuentas, relaciones y permisos necesarios mediante el procedimiento aprobado. |
| Baja | Decidir si conviene retirar la sincronización global de permisos de cada alta o cambio de rol y simplificar el POST especial de administrador. Mantener `sync_roles` como operación explícita si se adopta ese ajuste. | Pruebas que comparan grupos y permisos efectivos antes y después de repetir `sync_roles`. Se verifica el comportamiento de una instalación nueva y de una existente, además de ambos `CheckConstraint` con escrituras que lleguen a PostgreSQL. Cualquier ajuste opcional omitido queda registrado. |

## Antigravity · infraestructura y operación

| Prioridad | Trabajo | Evidencia de cierre |
| --- | --- | --- |
| Alta | Separar proyectos, volúmenes, puertos y archivos de entorno. Identificar el volumen existente antes de cambiar nombres y acordar cómo conservar sus datos si corresponde. Mantener base común y configuración explícita de producción. | `docker compose config` muestra proyectos y volúmenes diferentes. Los dos entornos arrancan en un equipo de prueba con datos distinguibles. Detener uno deja al otro operativo. Los runbooks identifican el entorno en cada comando. |
| Alta | Separar la credencial de ejecución cotidiana de la de migraciones y la de inicialización de PostgreSQL. Documentar cómo proveer cada una y cómo validar sus permisos. | En PostgreSQL de prueba, la aplicación puede hacer sus operaciones previstas con su usuario habitual. El intento controlado de ejecutar DDL con esa cuenta es rechazado y las migraciones funcionan con la credencial dedicada. La evidencia excluye valores de secretos. |
| Media | Corregir el transporte binario del volcado en PowerShell y documentar respaldo fuera del volumen principal. Usar un destino temporal explícito para restaurar y gestionar fallos antes de anunciar éxito. | En Windows se genera un volcado válido, se restaura en una base de prueba y se verifica que esquema y datos de muestra coinciden. Probar un archivo inválido y comprobar que el procedimiento reporta el fallo. Registrar duración, versión de PowerShell y destino de prueba. La frecuencia, retención y destino externo siguen sujetos al RPO/RTO acordado. |
| Baja | Alinear las zonas horarias de Django, la sesión PostgreSQL y el ADR-0003. Proponer al PM mantener UTC en la sesión y convertir explícitamente los días operativos, o configurar la sesión en `America/Mexico_City` conforme al ADR vigente. | La alternativa aprobada queda reflejada en la configuración o en un ADR que actualice la decisión. `SHOW TIME ZONE` desde Django muestra lo esperado y las pruebas acreditan la asignación de operaciones alrededor de la medianoche local. |
| Previo a producción | Completar la publicación de estáticos y validar HTTPS por el proxy, el origen de `X-Forwarded-Proto` y el uso de HSTS cuando el certificado funcione. Verificar el Dockerfile y el arranque sin sesión interactiva en el Windows del establecimiento. | Con Gunicorn y `DEBUG=False`, `/health/`, el CSS de la aplicación y los estáticos de Admin funcionan. Una estación autorizada llega por HTTPS y el equipo recupera el servicio después de reiniciar sin Internet. Las pruebas de configuración local pueden adelantarse. La validación en hardware real permanece abierta hasta disponer del entorno. |

## Cobro y reglas que siguen pendientes

El cliente confirmó que **el mesero puede cobrar una cuenta abierta**. El alcance actual prescinde de un rol dedicado de caja. Esta definición actualiza la matriz de permisos y se aplicará cuando se implemente el flujo de cobro. La [especificación vigente](../../requirements/roles-e-integridad.md) recoge autorización en servidor y registro único ante reintentos.

La definición de Fase 2 requiere confirmar el alcance por mesa u orden, las modificaciones posteriores al envío de comanda, los permisos de cocina y el medio de entrega. Antes de implementar cobros, confirmar qué cuentas podrá cobrar cada mesero, su relación con el cierre de cuenta y el estado resultante. El uso de PIN en estaciones compartidas queda pendiente de decisión, incluida la longitud exacta, los dígitos permitidos, el cambio de operador y el límite de intentos. Estas decisiones pueden avanzar mientras se corrige Fase 1.

## Cierre y evidencia

1. En cada PR, registrar el resultado por hallazgo, comandos, versión o entorno, pruebas de regresión y pendientes. Usar la plantilla de PR y guardar el resumen integrado en `docs/reports/`.
2. Tras integrar las correcciones en `develop`, volver a ejecutar `ruff check .`, `manage.py check`, `makemigrations --check --dry-run`, toda la suite en PostgreSQL y la validación de ambos archivos de Compose resultantes. Registrar también `check --deploy`, las pruebas de aislamiento y el simulacro de restauración.
3. El PM confirma el cierre técnico de Fase 1 cuando los defectos de permisos, integridad y aislamiento tengan evidencia aceptada y cada punto restante tenga resolución o aplazamiento explícito. El informe de salida a producción conserva como pendientes las comprobaciones dependientes del cliente o de su hardware hasta que se ejecuten.
