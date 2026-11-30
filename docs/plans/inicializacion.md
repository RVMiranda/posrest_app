# Plan de inicialización

1. **[Completado]** Preparar el repositorio local, documentar las decisiones del PM y añadir el arranque de desarrollo y producción con Django 5.2 LTS, PostgreSQL 17 y Docker Compose (`America/Mexico_City`). Verificar configuración de Compose, comprobaciones de Django y `/health/`.
2. **[En progreso — base implementada en `develop`]** Modelo de usuario personalizado con `pin_hash` opcional, migración inicial, `sync_roles` y 12 pruebas aprobadas en PostgreSQL. Pendientes el [plan de corrección](fix-fase-1-fundamentos.md), la validación final de permisos y la configuración de CI autorizada por el PM. Ver [Plan Fase 1](fase-1-fundamentos.md) y [reporte](../reports/fase-1-accounts.md).
3. **[Pendiente]** Validar el despliegue en Windows según su edición. Comprobar reinicio desatendido, acceso de estaciones autorizadas por HTTPS en LAN, operación sin Internet y restauración de un respaldo de prueba.
4. **[Pendiente]** Implementar `mesa → orden → comanda` tras confirmar alcances, permisos, cambios posteriores al envío y dispositivos de cocina. Comprobar los [criterios de integridad](../requirements/roles-e-integridad.md) con PostgreSQL.
