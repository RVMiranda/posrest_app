# ADR-0003: Entornos de desarrollo/producción, zona horaria y servidor Windows

- **Fecha:** 2026-11-27
- **Estado:** Aprobado (sujeto a validación final en hardware del cliente)

## Problema

El proyecto necesita separar claramente desarrollo y producción sin perder compatibilidad entre fases, fijar la zona horaria operativa en Ciudad de México, permitir migraciones controladas durante el desarrollo y contemplar la operación continua en un servidor físico Windows.

## Alternativas consideradas

1. **Un solo archivo de dependencias y un solo `compose.yaml`:** mezcla `runserver` y herramientas de desarrollo con producción.
2. **Base común + archivos por entorno (`requirements/{base,dev,prod}.txt` y `compose.yaml` + `compose.override.yaml` + `compose.prod.yaml`):** garantiza que ambos entornos compartan exactamente las mismas versiones base de Django y PostgreSQL.
3. **Servidor físico Windows vs. VM Linux en Windows vs. Linux dedicado:** Linux dedicado ofrece la mayor estabilidad para Docker, pero hoy el cliente contempla Windows.

## Decisión

- Fijar `TIME_ZONE = "America/Mexico_City"` con `USE_TZ = True` en Django, `DATABASES["default"]["TIME_ZONE"] = TIME_ZONE` para que la sesión de PostgreSQL opere en la misma zona horaria sin opciones redundantes, y `TZ` / `PGTZ` en `America/Mexico_City` en los contenedores.
- Separar dependencias en `requirements/base.txt`, `requirements/dev.txt` y `requirements/prod.txt` (heredando de `base.txt`).
- Mantener un `compose.yaml` base con `compose.override.yaml` (desarrollo con `runserver`/recarga automática y código montado con escritura para permitir `makemigrations`) y `compose.prod.yaml` (producción con `gunicorn`, `restart: unless-stopped` y `config.settings.production`).
- Continuar el enfoque en servidor Windows para esta etapa, dejando documentada la evaluación de arranque desatendido y las alternativas (VM Linux o servidor dedicado Linux) para la etapa de despliegue.

## Justificación

Evita divergencias entre desarrollo y producción, asegura cortes de caja y registros en hora de Ciudad de México y mantiene el despliegue comprensible para el equipo.

## Consecuencias

- En producción se requerirá proxy inverso con HTTPS en LAN, separación de usuario DB de ejecución vs. migraciones y procedimiento validado de arranque desatendido en Windows.
- Los logs de Docker quedan acotados con rotación (`10m`, 3 archivos) para proteger el disco del servidor.
