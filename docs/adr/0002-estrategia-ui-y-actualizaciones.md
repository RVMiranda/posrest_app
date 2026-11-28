# ADR-0002: Estrategia de interfaz operativa y actualizaciones

- **Fecha:** 2026-11-27
- **Estado:** Aprobado

## Problema

El sistema debe operar en estaciones ligeras por navegador dentro de una LAN sin depender de Internet, mantenido por un equipo de tres desarrolladores, y mostrar cambios de mesas y órdenes de forma ágil.

## Alternativas consideradas

1. **SPA independiente (React/Vue) + API REST:** duplica proyectos, despliegues y complejidad de autenticación/estado.
2. **Django Templates + HTMX + Alpine.js local + polling ligero:** una sola aplicación Django, cero dependencias de CDN y actualizaciones parciales rápidas.
3. **Django Channels + Redis (WebSockets) desde el inicio:** añade ASGI, contenedor Redis y manejo de reconexiones sin evidencia de necesitar latencia sub-segundo.

## Decisión

- Usar **Django Templates** con **HTMX**, **Alpine.js** puntual y CSS moderno servidos localmente (sin CDN).
- Iniciar la actualización de mesas y órdenes con **polling ligero**.
- Evaluar WebSockets únicamente si un requisito medido del cliente demuestra que el polling no es suficiente.

## Justificación

Maximiza simplicidad, velocidad de desarrollo y resiliencia sin Internet para un equipo pequeño.

## Consecuencias

- Todos los archivos JS, CSS y fuentes se versionan y sirven desde el servidor local.
- Los endpoints de polling deben ser livianos y seguros (solo lectura con verificación de permisos).
