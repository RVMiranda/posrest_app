# Verificación de Refinamiento P1 · Armonía visual y escala de espaciado global

- **Fecha:** 17 de diciembre de 2026
- **Rama:** `fix/ui-spacing-harmony` desde `develop` (`b6b8641`, PR #18)
- **Plan de referencia:** [Armonía visual y escala de espaciado global](../../plans/refinamiento-p1/fix-ui-espaciado-y-armonia.md)

## 1. Cambios implementados

- **Cascada y sistema de espaciado en `backend/static/css/app.css`:**
  - Reorganizado en 4 bloques en orden natural de cascada: `1) Tokens globales y escala --space-1..--space-6`, `2) Reglas base`, `3) Componentes compartidos` y `4) Área de Servicio (.workspace-page)` al final para eliminar colisiones de especificidad.
  - Estilizado consistente de `input`, `select`, `textarea`, `table` (`padding: 0.7rem 0.75rem`, encabezados diferenciados, `vertical-align: middle`), `.errorlist`, `.messages`, `.card`, `.card-header`, `.actions`, `.catalog-actions` y `.table-actions` (`flex-wrap: wrap` + `gap` uniforme y margen `0` en formularios inline).
  - Panel de cobros y orden: `.payment-preview` siempre alineado en dos columnas (`Pendiente de cobro` + importe en una sola línea con borde y fondo equilibrados), botón primario `.payment-primary` a ancho completo con margen inferior explícito, cuadrícula simétrica **2×2** en `.payment-option-grid` (`Dividir cuenta`) colapsando a 1 columna bajo `24rem`, y espacio limpio en `Emitir comanda (N)`.
  - Se conserva la densidad de productos (**5 tarjetas por fila a 1280 px y 6 a 1440 px**), controles táctiles mínimos de `44 px` en Servicio y cero recursos externos (100 % offline).
- **Plantillas actualizadas:**
  - `accounts/user_list.html`: tabla envuelta en `.catalog-table`, acciones en `.table-actions` y botón de alta en `.actions`.
  - `tables/table_manage.html`: botón de alta envuelto en `.actions`.
  - `menu/menu_manage.html` y `orders/payment_history.html`: encabezado de tarjeta con `.card-header` alineando título y botón secundario.
  - `audit/event_list.html`: filtros en cuadrícula responsiva `.audit-filters`, tabla en `.catalog-table` y metadatos en `.audit-metadata`.
  - `orders/payment_panel.html`: acciones de subpagos (`Liquidar`, `Cancelar apartado`, `Imprimir comprobante`, `Anular pago`) envueltas en `.table-actions`.

## 2. Evidencia de verificación

Ejecutado en `posrest-dev-web-1` (Python 3.13, Django 5.2 LTS, PostgreSQL 17.12):

| Comprobación | Resultado |
| --- | --- |
| `python manage.py check` | `0` incidencias |
| `python manage.py makemigrations --check --dry-run` | `No changes detected` (sin migraciones) |
| `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test --noinput` | **113 pruebas OK** (`11.400s`, PostgreSQL 17.12) |
| `ruff check .` | `All checks passed!` |
| `DJANGO_SETTINGS_MODULE=config.settings.production ... python manage.py check --deploy` | Solo aviso esperado `security.W004` (HSTS pendiente de TLS definitivo) |
| `node --check backend/static/orders/workspace.js` y `git diff --check` | Aprobadas |
| Verificación de cero URLs externas / `@import` en `app.css` | Confirmado (0 coincidencias) |

## 3. Pendientes / limitaciones

- Revisión visual directa por el PM en `posrest-dev` (recargar con `Ctrl+F5` para refrescar la caché del navegador sobre `app.css`) antes de autorizar commit y PR.
- CI remota en GitHub al publicar la rama.
