# RESPONSIVE_DESIGN.md — Diseño responsive (Etapa 6, 2026-08-04)

## 1. Enfoque

Un único árbol de componentes por página (no hay una versión "móvil" y otra "escritorio" del mismo código) -- el responsive se logra con Tailwind (`sm:`/`md:`/`lg:`) y con layouts alternativos condicionados por CSS (`hidden md:block` / `md:hidden`), nunca con dos componentes React separados que dupliquen lógica. La única excepción deliberada es la grilla de resultados (`ProductsListPage`): en escritorio es una tabla, en celular son tarjetas -- son estructuras semánticamente distintas (una tabla de 12 columnas no tiene traducción razonable a una tarjeta salvo reorganizando la información), así que ahí sí hay dos bloques JSX, ambos alimentados por los mismos datos de React Query.

## 2. Puntos de referencia verificados

Probados manualmente (capturas en `reports/frontend/`) y en la suite E2E (`frontend/e2e/responsive.spec.ts`, proyectos `desktop-1440` y `mobile-390` de `playwright.config.ts`):

| Ancho | Rol en la prueba |
|---|---|
| 390 px | Celular pequeño -- proyecto `mobile-390` de Playwright, capturas `14-dashboard-mobile-390px.png`, `15-drawer-navegacion-mobile-390px.png`, `16-editor-producto-mobile-390px.png`. |
| 1440 px | Escritorio ancho -- proyecto `desktop-1440`, todas las capturas `*-desktop.png`. |

360 px y 768 px/1024 px (tablet) no se probaron con una captura dedicada en esta etapa -- el layout usa unidades relativas y los mismos puntos de quiebre de Tailwind (`sm`=640px, `md`=768px, `lg`=1024px) en todas las páginas, por lo que el comportamiento en esos anchos intermedios es una interpolación continua entre 390 y 1440, no un salto brusco -- pero no hay evidencia visual capturada específicamente en 360/768/1024. Queda como verificación pendiente si se necesita evidencia formal en esos anchos exactos.

## 3. Layout principal (`AppShell`)

- **Escritorio (`md:` en adelante, ≥768px):** barra lateral fija de 256px (`w-64`) siempre visible, encabezado superior con el nombre de usuario visible.
- **Celular (`<768px`):** la barra lateral se reemplaza por un botón de hamburguesa (`aria-expanded`, `aria-label="Abrir menú de navegación"`) que abre un drawer superpuesto (`role="dialog"`, `aria-modal="true"`, cierre por click en el fondo semitransparente o por el botón ×) -- mismo `<nav>` con los mismos enlaces que la barra lateral de escritorio, no una lista duplicada.
- El aviso **"MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO"** vive en el encabezado en escritorio (`hidden sm:inline`) y se repite como una franja propia debajo del encabezado en celular (`sm:hidden`) para que nunca quede cortado por falta de espacio horizontal.

## 4. Grillas y tablas

- **Dashboard:** tarjetas en `grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4` -- 2 columnas en celular, hasta 4 en escritorio ancho. Las tablas "Por marca/familia/línea" usan `overflow-y-auto` con altura máxima, nunca desbordan la página.
- **Listado de productos:** tabla con `overflow-auto`, `table-sticky-header` (encabezados fijos al hacer scroll vertical) y `table-sticky-col` (columna Modelo fija al hacer scroll horizontal) en escritorio; lista de tarjetas en celular (`md:hidden`), cada tarjeta con Modelo/descripción/badges de estado y un botón "Ver / editar" de altura táctil completa (`min-h-11`, ~44px, tamaño mínimo recomendado para objetivos táctiles).
- **Historial:** tabla con `overflow-x-auto` y ancho mínimo (`min-w-[820px]`) -- se desplaza horizontalmente en celular en vez de comprimir columnas hasta ser ilegibles (sección 17/19 del encargo: "permitir desplazamiento horizontal en la vista de grilla cuando sea necesario").

## 5. Editor de producto

Mismo componente en ambos tamaños (`ProductEditPage`), con secciones colapsables (`<button aria-expanded>` + contenido condicional) -- en celular esto evita presentar el formulario completo (~90 campos) de una sola vez; en escritorio las mismas secciones se pueden expandir todas si el usuario lo prefiere. El botón "Generar auditoría previa" es `sticky bottom-0`, quedando accesible sin desplazarse hasta el final del formulario en cualquier tamaño de pantalla (sección 19: "barra de acciones fija o fácilmente accesible").

## 6. Controles táctiles

Botones de acción primaria (Ingresar, Buscar, Filtrar, Ver/editar en tarjetas, paginación) usan `min-h-11` (~44px) como mínimo -- cumple la recomendación general de un objetivo táctil de al menos 44×44 px. Los inputs de texto usan `py-2` a `py-2.5` con `text-base` (nunca `text-sm` en un campo editable) para evitar que iOS Safari haga zoom automático al enfocar un input con fuente menor a 16px.

## 7. Hallazgo de rendimiento real (Etapa 6, no un problema de diseño responsive en sí, pero afecta la percepción en cualquier tamaño de pantalla)

Al ejercitar el dashboard desde el frontend real (primero manualmente, luego con la suite E2E) se encontraron y corrigieron **dos problemas reales de concurrencia del backend**, no del frontend:

1. `excel_reader.get_bd_productos_cache` no tenía lock -- 4 llamadas concurrentes (las 4 tarjetas del dashboard) con la caché fría disparaban hasta 8 recargas completas de BD_PRODUCTOS en paralelo.
2. `vigente_service.get_zk_cache` (ya con lock desde la Etapa 5) hacía la lectura del archivo **fuera** del lock a propósito -- el mismo problema, para ZK_ORDENAMIENTO.xlsx.

Ambos corregidos con "double-checked locking" (solo la primera hebra que detecta caché vencida recarga; las demás esperan y reciben la misma caché ya fresca) -- ver `backend/app/services/excel_reader.py`, `backend/app/services/vigente_service.py`, y las pruebas de regresión `backend/tests/test_excel_reader_concurrency.py` y la sección nueva de `backend/tests/test_vigente_service_concurrency.py`. Además se subió `EXCEL_CACHE_TTL_SECONDS` de 300 a 1800 (ver `.env`) porque una sesión de uso normal de varios minutos agotaba la caché a mitad de camino, causando recargas frías perceptibles sin que el archivo hubiera cambiado.

**Consecuencia para la UX responsive:** con estas correcciones, la primera carga del dashboard tras iniciar sesión (caché fría) toma unos segundos (documentado desde la Etapa 2: ~3.5-5.7s para BD_PRODUCTOS + ~2s para ZK en esta máquina) -- se muestra un estado de carga (`Skeleton`/`LoadingBlock`) mientras tanto, nunca una pantalla en blanco. Navegaciones posteriores dentro de la ventana de caché son casi instantáneas.

## 8. Grilla tipo Excel y celular (Etapa 8, 2026-08-05)

`ProductExcelGrid` (Editar en grilla, Agregar, Híbrido -- ver `docs/FRONTEND_ARCHITECTURE.md` sección 7-bis) sigue el mismo principio de esta sección: **nunca se fuerza una tabla de 90 columnas en una pantalla angosta**. Por debajo de 768px (el punto de quiebre `md` de Tailwind, el mismo usado en todo el proyecto), las 3 páginas que integran la grilla ocultan el componente (`hidden md:block`) y muestran en su lugar una tarjeta explicando que se necesita una pantalla más ancha, con enlaces al editor de un producto (`ProductEditPage`, sin cambios) y a la búsqueda -- verificado con capturas a 390px en `reports/frontend/excel-grid/` y con la suite Playwright (`e2e/grid.spec.ts`, proyecto `mobile-390`). El resto de la página (formulario de pegado TSV, análisis de encabezados) sigue funcionando igual en celular.

## 9. Vista previa de ficha técnica y celular (Etapa 9, 2026-08-05)

A diferencia del resto de la app, la vista previa de ficha técnica (`TechnicalSheetPreview`) **no se reorganiza** en celular -- conserva su composición A4 completa a cualquier ancho, con controles de zoom/"ajustar al ancho" (`useZoom`) y scroll vertical/horizontal, porque el objetivo es fidelidad visual con la ficha comercial real, no adaptar el layout. Es la única excepción deliberada al principio de "un único árbol de componentes por página" que además NO usa dos bloques JSX distintos por tamaño (a diferencia de `ProductsListPage`) -- usa el mismo `TechnicalSheetDocument` sin importar el viewport, solo cambia el factor de zoom aplicado. La grilla tipo Excel sigue sin estar disponible bajo 768px (sección 8), así que en celular la vista previa solo se abre desde el editor de un producto (`ProductEditPage`). Verificado con captura a 390px en `reports/frontend/technical-sheet-preview/14-celular-ajustar-ancho.png` y con `e2e/technical-sheet-preview.spec.ts` (proyecto `mobile-390`).

## 10. PWA en celular (fase 2026-08-05)

Verificado a 390×844 (viewport, emulación Chromium vía Playwright) contra el build de producción real: drawer de navegación, dashboard, editor de un producto y ficha técnica se comportan igual que antes de esta fase (la PWA no cambió ningún layout, solo agregó manifest/service worker). El botón "Instalar" del encabezado (`InstallPwaButton`) usa `hidden sm:inline-flex` -- en celular no ocupa espacio visual, la instalación en Android se ofrece por el propio banner nativo de Chrome, no por este botón. **Android/Chromium verificado por emulación en esta fase; iOS pendiente de prueba en un dispositivo físico real** -- ver `docs/PWA_INSTALLATION_GUIDE.md` sección 5 para la limitación documentada explícitamente.

## 11. Glassmorphism moderado (fase UX 2026-08-06; drawer móvil corregido 2026-08-31, ver sección 12)

Login, header y sidebar (escritorio) de `AppShell` usan `.glass-surface` (`backdrop-filter: blur(14px)`, fondo translúcido ~0.7 de opacidad) sobre un fondo con gradiente sutil (`--gradient-app`). Verificado en 1440×900 (sidebar fijo) vía Playwright MCP contra el build real -- el menú permanece legible con el contenido detrás visible pero desenfocado. AG Grid y la ficha técnica comercial no llevan ningún cambio visual de esta fase. Fallback sin `backdrop-filter` (`@supports not (...)`) cae a fondo opaco, y `prefers-reduced-motion: reduce` desactiva la animación de resaltado de la capa de revisión de la ficha técnica. Detalle en `docs/GTG_BIDATA_VISUAL_SYSTEM.md`.

**El drawer móvil (390×844) ya NO usa `.glass-surface`** desde la fase de la sección 12 -- ver ahí el motivo (blur sobre pantalla completa en celular).

## 12. Sistema de movimiento y fluidez visual (2026-08-31)

- **Drawer móvil sin blur:** era la única superficie de `.glass-surface` que cubre la pantalla completa en celular (`h-full`, ancho `w-72`); se cambió a una superficie opaca (`bg-[var(--color-surface)]` + borde) -- desenfocar un panel a pantalla completa es exactamente el costo que esta misma sección venía documentando evitar en dispositivos pequeños. El encabezado superior (franja delgada, no pantalla completa) conserva `.glass-surface` sin cambios.
- **Foco/Escape en el drawer:** antes no tenía focus trap ni cerraba con Escape (solo click en el fondo o en ×); ahora comparte `useFocusTrap` (`src/hooks/useFocusTrap.ts`) con `TechnicalSheetPreview` y `ColumnSelectorPanel` -- Escape cierra y el foco vuelve al botón hamburguesa. Verificado con `frontend/e2e/general-motion-system.spec.ts` en `mobile-390`.
- **La grilla tipo Excel sigue sin ofrecerse bajo 768px** (sección 8, sin cambios) -- por eso el escenario "Modal (selector de columnas)" de la nueva suite se omite a propósito en `mobile-390`: el botón "Columnas" nunca existe ahí.
- **Transiciones/animaciones nuevas** (`page-enter`, `card-surface`, etc.) usan solo `opacity`/`transform`, nunca disparan layout ni se aplican a AG Grid/ficha técnica -- verificado en los 6 anchos de referencia del encargo de esta fase solo para las páginas de Login y Dashboard (sin desbordamiento horizontal, sin blur/sombra excesiva); el resto de páginas se validó en `desktop-1440`/`mobile-390` como en fases anteriores, no en los 4 anchos intermedios adicionales. Detalle completo en `docs/GTG_BIDATA_MOTION_SYSTEM.md`.
