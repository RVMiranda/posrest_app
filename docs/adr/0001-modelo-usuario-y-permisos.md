# ADR-0001: Modelo de usuario, permisos y acceso a Django Admin

- **Fecha:** 2026-11-27
- **Estado:** Aprobado (con subpuntos operativos pendientes de confirmar con el cliente)

## Problema

Django recomienda definir el modelo de usuario personalizado (`AUTH_USER_MODEL`) antes de aplicar las primeras migraciones. Además, el sistema requiere control de acceso por roles en servidor, restricción estricta sobre Django Admin y prevención de suplantación en estaciones compartidas.

## Alternativas consideradas

1. **Modelo `User` por defecto de Django:** rápido al inicio, pero difícil de migrar posteriormente si se requieren campos de personal o clave operativa.
2. **`AbstractUser` personalizado en una app dedicada:** aprovecha toda la autenticación, permisos y grupos nativos de Django permitiendo evolucionar el modelo sin migraciones traumáticas.

## Decisión

- Iniciar la primera app funcional `apps/accounts` (nombres de apps y modelos en inglés; interfaz y documentación en español) utilizando `AbstractUser` personalizado, grupos y permisos nativos de Django.
- Incluir desde la migración inicial el campo opcional `pin_hash` (nulo/vacío por defecto, 4 a 6 dígitos con hash) para soportar identificación rápida por operación en estaciones compartidas si el cliente lo confirma.
- Restringir el acceso al panel de **Django Admin** exclusivamente al rol `Administrador`, reforzado tanto en `admin.site.has_permission` como mediante restricción `CheckConstraint` en PostgreSQL.
- Las operaciones diarias del restaurante se atenderán desde interfaces operativas propias con validación de permisos en servidor.

## Justificación

Aprovecha la seguridad probada de Django (`django.contrib.auth`), reduce sobreingeniería y protege el esquema desde la primera migración.

## Consecuencias

- Ninguna migración de dominio se aplicará antes de crear el modelo de usuario personalizado.
- Las rutas de gestión de usuarios por parte del `Gerente` deben impedir explícitamente otorgar rol `Administrador` o privilegios de superusuario.
- Pendiente confirmar con el cliente: flujo exacto de PIN por operación en estaciones compartidas y convención de nombres de apps.
