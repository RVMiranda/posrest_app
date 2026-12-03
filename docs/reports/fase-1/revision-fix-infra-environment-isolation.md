# Revisión independiente del aislamiento de entornos

- **Fecha** 30 de noviembre de 2026
- **Commit revisado** `8cd8746` en `fix/infra-environment-isolation`
- **Resultado inicial** Pendiente de aprobación técnica por el arranque con archivos de modo `0644`.

## Verificación en Windows

Usé una copia del commit y dos proyectos Compose temporales con PostgreSQL 17.12, datos sintéticos y puertos y volúmenes propios.

| Prueba | Resultado |
| --- | --- |
| `docker compose config` y arranque simultáneo | Proyectos, puertos y volúmenes separados. Cada base contenía sus propios datos de muestra. Los dos endpoints `/health/` respondieron y desarrollo siguió sano al detener producción de prueba. |
| Servicio `migrate` y credencial de `web` | La tabla de cuentas quedó a nombre del usuario de migraciones. Django se conectó con el usuario de ejecución, pudo insertar, actualizar y consultar, y PostgreSQL rechazó crear una tabla en `public`. |
| Sesión SQL y fecha operativa | La conexión Django usó `America/Mexico_City`. Dos instantes a ambos lados de la medianoche local quedaron en fechas operativas distintas. |
| `backup-db.ps1` y `restore-db-test.ps1` | En PowerShell 7.6.9, el respaldo de prueba tardó 0.40 s y la restauración temporal 0.82 s. El script contó diez tablas públicas y una cuenta de muestra. Un archivo inválido produjo un error de restauración. |
| Prueba combinada de infraestructura y cuentas | Apliqué los cambios pendientes de cuentas en la copia temporal. Pasaron Ruff, `manage.py check`, `makemigrations --check --dry-run` y las 21 pruebas de Django. |
| `manage.py check --deploy` | Solo `security.W004` por HSTS. Proxy, archivos estáticos, HTTPS en LAN y reinicio en el hardware del cliente siguen en la etapa de despliegue. |

## Pendientes para aprobar la rama

1. **Arranque de desarrollo con permisos Unix.** Git registra `infra/postgres/init-roles.sh` con modo `100644`. Repetí una inicialización limpia con el entrypoint original de PostgreSQL usando ese modo. Al cargar el archivo, la ruta de desarrollo ejecutó `exit 0` y el contenedor terminó antes del arranque definitivo. Montar el script únicamente en producción y evitar que finalice el shell del entrypoint. Repetir una inicialización de ambos entornos con archivos de modo `0644`.
2. **Nombre de base de datos sin valor explícito.** Con `POSTGRES_DB` ausente y las demás variables de prueba definidas, Compose resolvió `posrest` para `db` y `web`, y `posrest_prod` para `migrate`. La plantilla completa evita el fallo. Unificar los valores o exigir el nombre en todos los servicios de producción y verificar con y sin esa variable.
3. **Transición del volumen anterior.** El runbook remite al script de respaldo de desarrollo, que por defecto selecciona `posrest-dev`, al hablar de conservar datos de `posrest-app`. Documentar la selección explícita del proyecto de origen y comprobar la copia en un entorno desechable.

## Verificación posterior a las correcciones

Desarrollo arrancó desde un volumen nuevo sin el inicializador de roles. La prueba separada de producción forzó el modo `0644` y confirmó que PostgreSQL completó el arranque y creó los roles. Compose exigió `POSTGRES_DB` y lo resolvió con el mismo valor para los tres servicios. El parámetro `-ProjectName` seleccionó el origen del respaldo aun con un proyecto diferente en la variable de entorno. Se verificó la restauración en PowerShell 7.6.9 y pasaron las 21 pruebas combinadas.

Los contenedores y volúmenes temporales se limpiaron tras las pruebas. Los datos de los entornos existentes se conservaron. La verificación cubre los tres hallazgos. Quedan pendientes la integración de las ramas y las comprobaciones de despliegue en el establecimiento.
