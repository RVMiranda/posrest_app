# Plan de módulo — Armonía visual y escala de espaciado global

- **Fecha:** 16 de diciembre de 2026
- **Plan maestro:** [Refinamiento Prioridad 1](../refinamiento-p1.md) (Entrega 3 de 3)
- **Rama sugerida:** `fix/ui-spacing-harmony` desde `develop` (después de integrar PR 1 y PR 2)
- **Módulos afectados:** `backend/static/css/app.css` y plantillas de `accounts`, `tables`, `menu`, `audit` y `orders`
- **Migraciones requeridas:** Ninguna.

## 1. Diagnóstico visual (evidencia real en pantalla)

A partir de las capturas revisadas y la inspección de [app.css](file:///c:/Users/MACHENIKE/Projects/posrest-app/backend/static/css/app.css):
1. **Botones pegados en tablas administrativas:** en [user_list.html](file:///c:/Users/MACHENIKE/Projects/posrest-app/backend/templates/accounts/user_list.html#L26-L38), los controles de la columna `Acciones` no están dentro de un contenedor flex con `gap`, por lo que `Cambiar rol` y `Dar de baja` se tocan verticalmente (`0 px` de separación).
2. **Orden invertido en la cascada CSS:** en `app.css`, las reglas específicas de `.workspace-page` están en las líneas 23–215 **antes** de las reglas globales (`*`, `body`, `.card`, `.btn`, `table`, `form`, líneas 217–359). Esto provoca colisiones de especificidad y comportamientos inesperados en `.btn`, `input`, `select`, `textarea` y `.payment-primary`.
3. **Panel de cobros apretado y desalineado:** en [payment_panel.html](file:///c:/Users/MACHENIKE/Projects/posrest-app/backend/templates/orders/payment_panel.html), la transición entre `Pendiente de cobro`, `Cobrar importe`, `Dividir cuenta` (cuadrícula de 4 botones con longitudes desiguales) y `Gestionar orden` carece de respiro vertical uniforme y de un ancho consistente para las acciones.
4. **Falta de ritmo visual común entre vistas administrativas y Servicio:**
   - `textarea` no hereda estilos base de `input, select`.
   - `form p` no define separación consistente entre grupos de campos ni margen antes del botón principal.
   - Tablas en `accounts`, `tables`, `menu` y `audit` tienen padding ajustado (`0.5rem`) y celdas de acciones sin alineación vertical uniforme.
   - `.actions` no tiene `flex-wrap: wrap`, lo que puede apretar botones en pantallas de 390 px o al 200 % de zoom.

## 2. Sistema de diseño y correcciones planificadas

### 2.1 Reorganización de `backend/static/css/app.css`
Establecer una estructura limpia en 4 bloques en orden natural de cascada:
1. **Tokens globales (`:root`):**
   - Paleta consistente (superficies, bordes, texto principal/secundario, acento operativo y peligro, todos cumpliendo contraste WCAG AA).
   - Escala única de espaciado: `--space-1: 0.25rem`, `--space-2: 0.5rem`, `--space-3: 0.75rem`, `--space-4: 1rem`, `--space-5: 1.5rem`, `--space-6: 2rem`.
   - Radios (`--radius-sm`, `--radius-md`, `--radius-lg`) y tipografía tabular para cifras (`.workspace-price`, totales y montos).
2. **Elementos base:** `body`, encabezados (`h1`, `h2`, `h3` con márgenes limpios), `table`/`th`/`td` (padding vertical generoso `0.7rem 0.75rem`, alineación `vertical-align: middle`), `form p` (`margin: 0 0 var(--space-3)`, `gap: var(--space-1)`), `input, select, textarea` con altura mínima cómoda (`44 px` en controles táctiles/operativos), `.btn` (`inline-flex`, `align-items: center`, `justify-content: center`, `gap: var(--space-2)`).
3. **Componentes compartidos:** `.card` (`padding: var(--space-5)`, `margin-top: var(--space-4)`), `.actions` y `.catalog-actions` (`display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2)`), `.table-actions` para columnas de acciones en tablas (asegurando que `<form>` inline no rompa el alineado ni agregue márgenes extra), `.messages` y badges de estado reutilizables.
4. **Área de Servicio (`.workspace-page`):** ubicada al final de la hoja para que sus overrides siempre ganen limpiamente sin hacks de especificidad.

### 2.2 Ajustes por pantalla
- **`accounts/user_list.html` y `accounts/user_edit.html`:** envolver los controles de `Acciones` (`Editar`, `Dar de baja` / `Reactivar`, con el cambio de rol consolidado dentro de `Editar`) en `<div class="table-actions">` con separación horizontal/vertical uniforme; dar respiro entre la tabla y el formulario `Nuevo usuario`.
- **`orders/payment_panel.html` y `orders/payment_preview.html`:**
  - Garantizar que `Pendiente de cobro` y su importe queden siempre en una sola fila alineada (`grid-template-columns: minmax(0, 1fr) auto`), con padding y fondo suave equilibrado.
  - Botón primario `Cobrar importe` a ancho completo (`display: flex; width: 100%`) con margen inferior explícito (`var(--space-3)`) antes de `Dividir cuenta`.
  - Dentro de `Dividir cuenta`, usar una cuadrícula limpia de **2 columnas iguales en escritorio y 1 columna en anchos muy estrechos**, con altura igualada por fila y `gap: var(--space-2)` para que los 4 botones formen un bloque armónico 2×2 sin huecos escalonados.
  - Separación clara entre `Dividir cuenta`, tabla de `Subpagos`, `Gestionar orden` y el pie fijo `Total`.
- **`orders/workspace_panel.html`:** espaciado respirable entre entradas (`padding: var(--space-3) 0`), entre el enlace `Comanda N` y los botones `Entregar`/`Retirar`, y espacio correcto entre texto y contador en `Emitir comanda (N)`.
- **`tables/`, `menu/` y `audit/`:** revisar `table_manage.html`, `menu_manage.html`, `event_list.html` y `dashboard.html` para que tarjetas, filtros, paginación y botones de acción compartan exactamente la misma escala `--space-*` sin elementos pegados.

## 3. Matriz de verificación visual y accesibilidad

Comprobar en navegador (Edge/Chromium con orígenes externos bloqueados):
1. **Pantallas revisadas:** `/accounts/users/`, `/accounts/users/<id>/edit/`, `/tables/manage/`, `/menu/manage/`, `/audit/`, `/orders/tables/` (Mesas, Productos, Comandas, Panel de orden, Cobros y formularios de acción).
2. **Resoluciones:** `1440 × 900`, `1280 × 800`, `768 × 1024`, `390 × 844` y ampliación al `200 %`.
3. **Criterios de aprobación:**
   - Cero botones o controles tocándose entre sí (`gap >= 8 px` en todas las agrupaciones de acciones).
   - Se conserva la densidad de productos (**5 tarjetas/fila a 1280 px y 6 a 1440 px**) y cero desbordamiento horizontal en todos los tamaños.
   - Todos los controles interactivos mantienen tamaño mínimo táctil (`44 × 44 px` en Servicio) y contraste WCAG AA (`>= 4.5:1`).
   - Navegación por teclado y degradación sin JavaScript sin regresiones.
4. Registrar capturas y hallazgos en `docs/reports/refinamiento-p1/verificacion-espaciado-y-armonia.md`.
