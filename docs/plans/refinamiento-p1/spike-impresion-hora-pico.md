# Plan técnico — Estrategia de impresión en hora pico

- **Fecha:** 16 de diciembre de 2026
- **Plan maestro:** [Refinamiento Prioridad 1](../refinamiento-p1.md) (Guía técnica, bloqueada hasta confirmar hardware del cliente)
- **Referencias:** [Requisitos operativos](../../requirements/ordenes-y-comandas.md) · [Ajuste de impresiones](../fix-impresiones/fix-orders-impresion-de-tickets.md) · [Runbook operativo](../../operations/README.md)

## 1. Situación actual

POSRest ya genera comandas de cocina y comprobantes de pago formateados a **58 mm y 80 mm**, 100 % offline, usando `window.print()` y retorno automático a Mesas tras el evento `afterprint`.
- **Ventaja actual:** funciona en cualquier estación sin drivers propietarios ni servicios extra, ideal para la demostración.
- **Fricción en hora pico:** el diálogo de impresión del navegador obliga al mesero a dar 1–2 clics extra en cada comanda y comprobante, y permite que accidentalmente elija otra impresora o escale mal el papel.

## 2. Opciones evaluadas (de menor a mayor complejidad)

| Nivel | Enfoque | Cuándo conviene | Ventajas | Limitaciones |
| --- | --- | --- | --- | --- |
| **Nivel 1 (Recomendado como primer paso en producción)** | **Impresión silenciosa del navegador** (`--kiosk-printing` en acceso directo de Chrome/Edge en la estación Windows + impresora térmica 58/80 mm como predeterminada del sistema) | 1 sola impresora por estación (ej. estación de salón imprime comandas/tickets en su térmica local o compartida en Windows) | Cero código nuevo de backend, cero dependencias, mantiene 100 % del diseño HTML/CSS actual y el retorno automático con `afterprint`. | Si una misma estación necesita enviar comandas a **cocina** y tickets de cobro a **caja** (2 impresoras distintas), el modo silencioso del navegador solo imprime a la predeterminada. |
| **Nivel 2 (Solo si hay múltiples destinos o control ESC/POS)** | **Puente local ligero de impresión ESC/POS** (pequeño demonio local en el servidor Windows en red LAN que recibe un payload estructurado de Django y envía bytes ESC/POS a impresoras por IP/USB: cocina, barra, caja) | Múltiples impresoras simultáneas desde una misma estación, o necesidad de abrir cajón de dinero y corte automático por comando directo. | Enrutamiento automático (comanda → cocina, recibo → caja), impresión instantánea sin abrir pestañas, detección real de impresora sin papel/desconectada (cuando el hardware lo reporta). | Mayor esfuerzo de implementación, mantenimiento de servicio Windows adicional, dependencia del dialecto ESC/POS y codificación de acentos (`CP858`/`UTF-8`) del modelo físico. |

## 3. Preguntas necesarias al cliente antes de escribir código

1. **Modelo exacto e interfaz** de la(s) impresora(s) térmica(s) (USB, Ethernet/IP, Bluetooth) y ancho de rollo real (`58 mm` u `80 mm`).
2. **Topología de impresión:** ¿habrá una sola impresora para todo o impresoras separadas (por ejemplo, una en cocina para comandas y otra en caja para tickets de cliente)?
3. **Cajón de dinero:** ¿la impresora de caja dispara un cajón de efectivo por puerto RJ11?
4. **Contingencia:** si la impresora falla o se queda sin papel, ¿el mesero puede reimprimir en otra impresora o pasar comanda manual confirmando el fallo en el sistema?

## 4. Plan de ejecución cuando se confirme el hardware

1. **Si basta Nivel 1:** documentar un runbook en `docs/operations/impresion-estaciones-windows.md` con:
   - Configuración del tamaño de papel continuo 58/80 mm y márgenes `0` en Windows.
   - Acceso directo de Microsoft Edge/Chrome con `--kiosk-printing` (y perfil dedicado para la estación del restaurante).
   - Prueba física de 10 comandas consecutivas + 10 comprobantes (verificando corte, legibilidad de tildes/ñ y retorno automático a Mesas).
2. **Si el cliente requiere Nivel 2:** abrir un ADR específico (`docs/adr/0005-puente-impresion-local.md`) definiendo el contrato HTTP interno autenticado entre Django y el puente local, cola de reintentos con idempotencia sobre `KitchenPrintAttempt` y respaldo manual vía `window.print()` si el puente no responde.
