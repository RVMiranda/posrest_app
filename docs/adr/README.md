# Registros de Decisiones Arquitectónicas (ADR)

Esta carpeta almacena los **ADR (Architecture Decision Records)**: documentos cortos e inmutables que registran *qué* se decidió en arquitectura, seguridad o infraestructura, *qué alternativas* se evaluaron y *por qué* se tomó esa decisión.

Permiten que cualquier desarrollador o agente comprenda el historial técnico sin revisar chats antiguos ni repetir debates cerrados.

## Convención

- Numeración secuencial: `NNNN-titulo-corto.md`.
- Usar [0000-plantilla.md](0000-plantilla.md) al crear un nuevo ADR.
- Si una decisión cambia, no se borra el ADR anterior: se crea uno nuevo que lo sustituye (`Sustituido por ADR-NNNN`).

## Índice

- [ADR-0001: Modelo de usuario, permisos y acceso a Django Admin](0001-modelo-usuario-y-permisos.md)
- [ADR-0002: Estrategia de interfaz operativa y actualizaciones](0002-estrategia-ui-y-actualizaciones.md)
- [ADR-0003: Entornos de desarrollo/producción, zona horaria y servidor Windows](0003-despliegue-windows-y-entornos.md)
- [ADR-0004: Auditoría persistente y fecha operativa compartida](0004-auditoria-persistente.md)
- [ADR-0005: Inventario con kardex inmutable, vínculo 1:1 y dependencias acíclicas](0005-inventario-kardex-y-acoplamiento.md)
- [ADR-0006: Recetario con fichas internas y vínculo opcional a Menú](0006-recetario-desacoplado-de-inventario.md)
- [ADR-0007: Ajustes pre-demostración — Paquetes y Comida del día, turnos de meseros y cierre de Recetario para Mesero](0007-ajustes-pre-demo-paquetes-turnos-y-recetario.md)
