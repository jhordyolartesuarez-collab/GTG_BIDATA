# Sistema de movimiento y fluidez visual (GTG.BIDATA)

## Nivel «Llamativa» (2026-12-03, lo que vale hoy)

Jhordy pidió más animaciones, vio una vista previa con tres niveles y eligió **Llamativa** con las 17. Donde lo de más
abajo (2026-08-31) diga algo distinto —duraciones de menos de 320 ms, nada que rebote—, manda esta sección.

**Ajuste «Animaciones»** (Cuenta y tema, y Estado técnico; se guarda en el dispositivo): *Siempre* (de fábrica), *Como el
equipo* y *Apagadas*. De fábrica no mira `prefers-reduced-motion` a propósito: el Windows de la oficina trae las animaciones
apagadas y el sistema se veía sin ninguna. `ponerAnimaciones()` pone `data-movimiento="completo|reducido"` en `<html>`, y
todo el CSS mira ese atributo: **no volver a escribir `@media (prefers-reduced-motion)`** (lo revisa `motionSystem.test.ts`).

| # | Animación | Dónde |
|---|---|---|
| 1 | Cambio de pantalla: desliza según se avance o se vuelva | `anotarRuta()`, `entrarPagina()`, `alIrse()`; `Pagina` en AppShell |
| 2, 15 | Listas en cascada; lo quitado sale de costado y lo demás se acomoda | `ListaViva` |
| 3 | Botones y tarjetas se hunden y rebotan | `index.css` |
| 4 | Números que cuentan | `Numero`, `useContador()` |
| 5 | ✓ con chispas sobre el botón que guardó | `celebrar()`, `meta.visto` en `queryClient.ts` |
| 6, 7, 8 | Ventanas, hojas y menús entran y salen | `useAlIrse()` (lo trae `useFocusTrap()`), `<dialog>` en `index.css` |
| 9 | La marca viaja de una pestaña a otra | `deslizarPestana()` |
| 10 | Avisos de costado, con barra de tiempo | `ToastProvider` |
| 11 | Chat: entra el mensaje, ✓✓ y reacción | `useVidaDelChat()` |
| 12 | La campana se sacude cuando sube el número | `useSacude()` |
| 13 | La foto crece desde su miniatura | `crecerFoto()` |
| 14, 16 | Brillo al cargar; el campo con error se sacude | `index.css` |
| 17 | El tema se abre en círculo | `abrirEnCirculo()` |

Reglas:

- **Nada espera a una animación.** Lo cerrado ya está cerrado: lo que se ve irse es el nodo que React quitó, vuelto a poner
  con `inert` y `aria-hidden` hasta que termina. Si no hay Web Animations (las pruebas) o están apagadas, no se pone nada.
- **El ✓ solo sale con el guardado confirmado.** Se pide en la mutación con `meta: { visto: true }`, o con una función que
  mira la respuesta (el guardado del Excel exige `status === 'COMPLETED'`: un resultado incierto nunca celebra).
- **Quietas:** la grilla de productos, Agregar, Híbrido, Alta desde ZK y la ficha (`quieta()`), y en el celular los chats, que
  tienen partes fijas. Más de 60 filas o un cambio de toda la lista (un filtro) tampoco se animan. `data-quieto` deja
  fuera un elemento.
- Las fotos de fuentes no usan `ListaViva`: se ordenan arrastrando y el arrastre mira qué hay bajo el dedo.
- `ListaViva` es `position: relative`: así mide sus filas desde ella misma aunque lo de afuera se esté moviendo.
- La rueda de Mahoraga gira siempre, como ya era.

**Al hacer una pantalla nueva.** Salen solas: entrar y salir, botones, pestañas (`role="tab"`), `<dialog>`, lo que usa
`useFocusTrap()`, el campo con error y el brillo al cargar. Hay que ponerlas: `ListaViva` en vez de `<ul>`, `Numero`,
`meta: { visto }` en lo que guarda, `modal-enter` en una ventana propia, y `PantallaInterna` cuando la pantalla cambia sin
cambiar de dirección (en packing: abrir un packing, un modelo o una pestaña). El visor en ventana propia queda quieto al
pasar de hoja: es para leer e imprimir.

Fase "optimización visual y fluidez general", 2026-08-31. Frontend
exclusivamente: cero cambios en reglas de negocio, XLSM, ZK, endpoints,
autenticación, importación, exportación o guardado productivo. Verificado:
hash del XLSM (`F364A595…A77021`) y del ZK (`67533C0D…67A34`) idénticos al
abrir y al cerrar la fase.

## Objetivo y principio rector

Un sistema COHERENTE de superficies, transiciones y animaciones, construido
sobre los tokens y componentes que ya existían (`--glass-*`,
`.glass-surface`, `.cartesian-grid-bg` de la identidad "Racionalismo
cartesiano contemporáneo", `docs/GTG_BIDATA_VISUAL_SYSTEM.md`) — nunca un
segundo lenguaje visual. CSS nativo antes que dependencias: no se agregó
ninguna librería de animación (ni framer-motion, ni gsap). Todo vive en
`frontend/src/styles/index.css`, con tres excepciones deliberadas descritas
más abajo (AG Grid, la ficha técnica comercial, y `ReviewLayer.css`, que ya
existía antes de esta fase).

## Tokens (`frontend/src/styles/index.css`, bloque "Sistema de fluidez y movimiento")

```
--motion-duration-micro    120ms   microinteracción
--motion-duration-control  160ms   botones/controles
--motion-duration-card     200ms   tarjetas/desplegables
--motion-duration-page     260ms   navegación de página
--motion-duration-modal    280ms   modales/drawers

--motion-ease-standard     cubic-bezier(0.2, 0, 0, 1)   hover/estado
--motion-ease-decelerate   cubic-bezier(0, 0, 0, 1)     entradas
--motion-ease-accelerate   cubic-bezier(0.3, 0, 1, 1)   salidas

--motion-shift-sm / --motion-shift-md    desplazamientos (4px / 8px)
--motion-scale-sm                        0.98 (nunca "salto")
--card-shadow-rest / --card-shadow-hover sombra de tarjeta (clara y oscura)
```

Ninguna animación de este sistema supera 320ms; solo el flash de navegación
preexistente en la ficha técnica (`ts-review-flash`, 1.6s) excede el rango
"micro/control/card/page/modal" — es un caso previo a esta fase, ya
documentado y ya con su propio manejo de `prefers-reduced-motion` (ver
sección "Ficha técnica" más abajo), y el propio encargo permite duraciones
mayores "en casos justificados": necesita tiempo suficiente para notarse
después de un `scrollIntoView`.

## Clases reutilizables

| Clase | Uso | Dónde se define |
|---|---|---|
| `.card-surface` | Tarjeta central: borde, radio, fondo, sombra ligera, transición de sombra/borde. Sustituye el Tailwind `rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4` que estaba copiado en 18 archivos (28 apariciones). | `index.css` |
| `.interactive-card` | Variante cuando la tarjeta ES un control (enlace/botón): elevación sutil en hover/focus-visible, nunca en tarjetas puramente informativas. | `index.css` |
| `.card-surface--selected/--error/--success/--warning` | Variantes de borde por tono, sin duplicar la tarjeta base. | `index.css` |
| `.page-enter` | Entrada de página completa. La aplica `AppShell` con `key={location.pathname}` — solo en navegación real, nunca por cambios de query string/filtros/paginación (la key no incluye la query). | `AppShell.tsx` |
| `.section-enter` | Entrada de un bloque ya montado en una página existente (panel de errores, banner, tarjeta que aparece/desaparece). Una sola vez, nunca por fila. | `StateViews.tsx`, `PreviewReviewOverlay.tsx`, `DashboardPage.tsx`, `ToastProvider.tsx` |
| `.modal-enter` | Contenedor de un diálogo (nunca su contenido denso). | `TechnicalSheetPreview.tsx` |
| `.overlay-enter` / `.drawer-enter` | Fondo oscurecido y panel del drawer móvil. | `AppShell.tsx` (`MobileDrawer`) |
| `.dropdown-enter` | Popovers pequeños (selector de columnas). | `ColumnSelectorPanel.tsx` |
| `.stagger-in` | Entrada escalonada ACOTADA a los primeros 8 hijos directos (`nth-child`, puro CSS, sin JS ni claves inestables); del 9º en adelante no hay retraso adicional. | `DashboardPage.tsx` (tarjetas de estado) |
| `.success-feedback` / `.warning-feedback` / `.error-feedback` | Destello de anillo, una sola vez (`state-flash`), nunca continuo. | `StateViews.tsx` (`ErrorBanner`), `ToastProvider.tsx` |
| `.button-loading` | Oculta el texto del botón (`opacity`, el texto SIGUE en el DOM así que el ancho no cambia) y centra un spinner. Se combina con `disabled` (React) para el doble-clic. | `LoginPage.tsx`, `CommitPanel.tsx` |
| `.skeleton-loading` | Pulso de carga con tamaño fijo desde el propio elemento — nunca causa layout shift al reemplazarse. | `StateViews.tsx` (`Skeleton`) |
| `.focus-ring` | Foco visible explícito para elementos que no son controles nativos (los nativos ya lo heredan de `:focus-visible` global). | `DashboardPage.tsx` |

## Hook compartido: `useFocusTrap`

`frontend/src/hooks/useFocusTrap.ts` — extraído del `useFocusTrap` que ya
vivía, duplicable, dentro de `TechnicalSheetPreview.tsx` (única
implementación previa del repo). Mismo comportamiento exacto: enfoca el
primer control al montar, atrapa Tab/Shift+Tab dentro del contenedor, cierra
con Escape, y restaura el foco al elemento que lo tenía justo antes de
abrirse. Ahora lo comparten tres superficies:

- `TechnicalSheetPreview` (ficha técnica en modal) — sin cambio de
  comportamiento, solo de ubicación del código.
- `AppShell` → `MobileDrawer` (drawer de navegación en celular) — antes NO
  tenía focus trap ni Escape; ahora sí, con un componente propio
  (`MobileDrawer`) para que el hook se monte/desmonte junto con el drawer
  (un hook con dependencias vacías solo corre en el montaje de quien lo
  llama).
- `ColumnSelectorPanel` (selector de columnas de la grilla) — mismo caso:
  antes no tenía Escape ni trap.

Un cuarto punto (`AuditPreviewPanel`/paneles de auditoría) no lo necesitó:
son secciones en línea (`role="region"`), no diálogos modales.

## AG Grid — nunca blur/transform/animation en el contenedor

`frontend/src/components/grid/ProductExcelGrid.css`:

- `.bd-grid-container` (el contenedor general) no lleva `transform` ni
  `animation` en su bloque — verificado con una prueba estática
  (`motionSystem.test.ts`).
- Las clases de estado de celda que YA EXISTÍAN (`bd-grid-cell-modificado`,
  `-borrado`, `-nuevo`, `-calculada`, `-error`, `-advertencia`, `-en-rango`,
  `-requerido-vacio`) ganaron una transición de `background-color`/
  `box-shadow` únicamente — nunca `transform`, nunca aplicada al
  contenedor, nunca disparada en bloque sobre cientos de filas (son reglas
  CSS por clase, AG Grid decide cuándo aplicarlas exactamente igual que
  antes).
- `frontend/src/styles/index.css` anula explícitamente la transición
  genérica de botón/input/enlace DENTRO de `.ag-root-wrapper`
  (`transition: none`) — la grilla nunca hereda sin querer la fluidez
  global de controles nativos.
- "Resaltado temporal al navegar hacia una celda": se implementó con la
  API NATIVA de AG Grid Community, `api.flashCells({ rowNodes, columns })`,
  llamada una sola vez dentro de `focusCell` (el método que ya existía en
  `ProductExcelGridHandle`, usado por "ir al campo" desde la ficha técnica).
  Cero reimplementación a mano — es exactamente el caso "capacidad nativa
  de la plataforma antes que código propio".

No se tocó AG Grid durante filtrado, ordenamiento, pegado ni importación:
esas rutas no pasan por ninguna clase nueva.

## Ficha técnica comercial — sin alterar

`TechnicalSheetDocument.css`/`TechnicalSheetDocument.tsx` (el documento A4)
no se tocaron. Lo único animado es el CONTENEDOR del modal
(`TechnicalSheetPreview`, clase `.modal-enter`, una vez al montar) y los
paneles de revisión externos (`PreviewReviewOverlay`, `.section-enter`).
`ReviewLayer.css` (capa de revisión sobre las filas de especificaciones,
`ts-espec-row--flash`/`--issue-blocking`/`--issue-warning`) ya existía antes
de esta fase, ya vivía deliberadamente separada de
`TechnicalSheetDocument.css`, y ya tenía su propio bloque
`prefers-reduced-motion` — no se modificó.

## Notificaciones (`ToastProvider`)

Antes desaparecían de golpe al vencer o al cerrarse. Ahora: al cerrar, se
marca `leaving` (dispara `opacity-0`/`translate-x` vía transición) y el nodo
se quita del DOM recién después de `EXIT_MS` (280ms, igual a
`--motion-duration-modal`) — nunca un salto visual. Cada tipo
(éxito/advertencia/error) lleva su clase `*-feedback` correspondiente;
`info` no destella (no tiene tono de estado en el sistema).

## Accesibilidad

- `prefers-reduced-motion: reduce` sigue neutralizando duración/desplazamiento
  globalmente (regla ya existente, ahora cubre también las clases nuevas
  porque todas dependen de los mismos tokens de duración). Los CAMBIOS DE
  ESTADO se conservan siempre — reducir movimiento nunca oculta un mensaje
  ni un resultado, solo la animación que lo acompaña.
- Los tres puntos con focus trap comparten `useFocusTrap`: Tab/Shift+Tab
  encerrado, Escape cierra, foco restaurado al controlador.
- Los controles táctiles nuevos (drawer, dropdown) no redujeron ningún área
  de toque existente.
- El drawer móvil dejó de usar `.glass-surface` (que aplica
  `backdrop-filter: blur(14px)`) y pasó a una superficie opaca — es un panel
  a pantalla completa en celular, y desenfocar esa área es exactamente el
  costo que la sección "RESPONSIVE" del encargo pide evitar en dispositivos
  pequeños. El encabezado superior (franja delgada) conserva su
  `glass-surface` sin cambios.

## Rendimiento

- Todas las animaciones nuevas animan `opacity`/`transform` (y, en las
  clases de estado de celda de la grilla, `background-color`/`box-shadow`
  puntual por celda) — nunca `width`/`height`/`top`/`left`. Ninguna dispara
  layout.
- `.stagger-in` es CSS puro (`nth-child` + `animation-delay`), sin `setTimeout`
  ni reordenamientos en React — cero renders adicionales.
- `will-change` no se usa en ningún punto de este sistema (no se detectó
  ninguna animación que lo justificara).
- No se detectaron callbacks inestables ni efectos en bucle NUEVOS
  introducidos por esta fase (los componentes tocados — `AppShell`,
  `StateViews`, `ToastProvider`, `DashboardPage`, `ColumnSelectorPanel`,
  `ProductExcelGrid`, `TechnicalSheetPreview` — se auditaron al tocarlos;
  ninguno ganó un `useEffect` nuevo salvo el `useFocusTrap` compartido, que
  ya tenía dependencias vacías intencionalmente documentadas).

## Pruebas

- `frontend/src/styles/motionSystem.test.ts` (nuevo): invariantes ESTÁTICAS
  sobre el CSS — reduced-motion sigue presente, `.ag-root-wrapper` anula la
  transición genérica, `ProductExcelGrid.css` sin blur/transform en el
  contenedor, `TechnicalSheetDocument.css` sin blur, `.card-surface`
  definida una sola vez.
- `AppShell.test.tsx`: nueva prueba — Escape cierra el drawer y devuelve el
  foco al botón hamburguesa.
- `ColumnSelectorPanel.test.tsx` (nuevo): `dropdown-enter`, Escape, foco
  inicial dentro del panel.
- `ToastProvider.test.tsx` (nuevo): clase de destello por tipo, salida sin
  desaparecer de golpe.
- `StateViews.test.tsx`: `Skeleton` conserva tamaño fijo, `ErrorBanner` lleva
  `error-feedback`.
- `LoginPage.test.tsx`: nueva prueba — botón deshabilitado + `button-loading`
  durante el envío, y un segundo click NO dispara un segundo `login`.
- `DashboardPage.test.tsx`: nuevas pruebas — tarjetas `card-surface`
  `interactive-card` dentro de `.stagger-in`; panel de desglose de errores
  con `card-surface--error` + `section-enter`.
- `frontend/e2e/general-motion-system.spec.ts` (nuevo, Playwright, SOLO
  LECTURA): 23 escenarios × 2 proyectos (`desktop-1440`, `mobile-390`) — 44
  pasaron, 2 se omiten a propósito (el selector de columnas de la grilla no
  aplica en celular, donde AG Grid no se ofrece por diseño). Cubre las 16
  capturas mínimas del encargo, `prefers-reduced-motion` real vía
  `page.emulateMedia`, el ciclo Escape/foco del drawer, y el chequeo ligero
  de los 4 viewports adicionales (1024×768, 768×1024, 430×932, 320×568).
- Se ejecutó también `responsive.spec.ts` (preexistente) para confirmar que
  el nuevo `MobileDrawer` no rompió la adaptación sidebar/drawer — sigue en
  verde.
- Deliberadamente NO se ejecutó el resto de la suite Playwright (specs que
  guardan, importan o comprometen datos reales) — el backend de este
  entorno apunta al XLSM/ZK productivos vía UNC, y esta fase es de solo
  lectura por regla explícita del encargo.

## Alcance NO cubierto en esta pasada (con motivo)

- `card-surface`/`interactive-card` no se retrofitearon a mano en CADA
  tarjeta de la aplicación — el reemplazo mecánico cubrió el patrón EXACTO
  repetido (18 archivos, 28 apariciones); tarjetas con variantes de borde
  por color ya distintas (p. ej. algunas de tono advertencia) se dejaron
  como estaban salvo las tocadas explícitamente (`DashboardPage`).
- `.button-loading` se conectó a los botones de mayor riesgo (login,
  comprobar/guardar de verdad en `CommitPanel`) como demostración real de
  punta a punta, no a cada botón de envío de la aplicación (docenas). El
  patrón queda listo para adopción incremental.
- Capturas: 16 pantallas mínimas, un viewport representativo por captura
  (desktop-1440 y mobile-390 corrieron completos, las 16). Los otros 4
  tamaños del encargo — 1024×768, 768×1024, 430×932, 320×568 — se
  verificaron con un chequeo ligero (`describe` "viewports adicionales" en
  el mismo spec): sin desbordamiento horizontal, con captura, solo en
  Login y Dashboard (las dos páginas de mayor tráfico) -- no una segunda
  tanda de las 16 capturas en cada uno de los 4 tamaños.
- Gráficos/agrupaciones del dashboard que se cargan "al entrar en su
  sección" ya era el comportamiento existente antes de esta fase (React
  Query con carga bajo demanda) — no se modificó.

## Referencias

`docs/GTG_BIDATA_VISUAL_SYSTEM.md` (identidad visual base, tokens de
color/tipografía/glass), `docs/RESPONSIVE_DESIGN.md`,
`docs/FRONTEND_ARCHITECTURE.md`, `docs/PLAN_PRUEBAS.md`.
