# Sistema visual GTG.BIDATA -- glassmorphism moderado (fase UX 2026-08-06)

Continuación de `docs/VISUAL_IDENTITY_PROPOSAL.md` (Etapa 8): esa fase aplicó la paleta a las variables CSS
existentes; esta fase agrega **superficies translúcidas moderadas** (login, header, sidebar, drawer móvil)
sin tocar AG Grid, la ficha técnica comercial ni bloques de texto denso.

## Tokens nuevos (`frontend/src/styles/index.css`)

```css
--glass-bg: rgba(254, 253, 251, 0.72);   /* oscuro: rgba(28, 36, 40, 0.68) */
--glass-border: rgba(216, 212, 204, 0.55);
--glass-blur: 14px;
--glass-shadow: 0 8px 32px rgba(43, 43, 43, 0.10);
--gradient-app: radial-gradient(...), radial-gradient(...), radial-gradient(...), var(--color-bg);
```

Clase única `.glass-surface` (background + border + shadow + `backdrop-filter: blur(14px)`, con prefijo
`-webkit-` para Safari). Nunca se repiten estos valores sueltos en componentes -- todo pasa por la clase o
las variables.

### Compatibilidad

- **Sin `backdrop-filter`** (`@supports not (...)`): `.glass-surface` cae a `background: var(--color-surface)`
  (opaco, mismo que antes de esta fase) -- nunca queda un fondo con gradiente sin desenfocar detrás de texto.
- **`prefers-reduced-motion: reduce`**: regla global que fuerza `animation-duration`/`transition-duration` a
  ~0 en todo el árbol (incluye el resaltado temporal de la ficha técnica, que además tiene su propio
  fallback estático en `ReviewLayer.css`).
- **Modo oscuro**: `--glass-*` tiene su propio juego de valores bajo `@media (prefers-color-scheme: dark)`,
  mismo patrón que el resto de la paleta desde Etapa 8.

## Dónde se aplicó

| Superficie | Cambio |
|---|---|
| `LoginPage.tsx` | Fondo con `--gradient-app` (radial-gradients sutiles, sin imágenes ni JS); tarjeta central con `.glass-surface` en vez de `bg-[var(--color-surface)]` sólido; se agregó la línea secundaria "GTG — Glory To God" (antes solo aparecía en el pie del sidebar). |
| `AppShell.tsx` (header) | `.glass-surface` en vez de fondo sólido, sigue `sticky top-0`. |
| `AppShell.tsx` (sidebar escritorio) | `.glass-surface`, `sticky` bajo el header; pie ahora incluye "Cogito, ergo sum" **y** "Glory To God" en dos líneas (antes solo la primera). |
| `AppShell.tsx` (drawer móvil) | `.glass-surface` en vez de fondo sólido. |
| `DashboardPage.tsx` (tarjetas) | `rounded-xl` + `shadow-sm`/`hover:shadow-md` (profundidad ligera, sin blur -- las tarjetas de datos densos no llevan `backdrop-filter`, solo el chrome de navegación). |

## Dónde deliberadamente NO se aplicó

- **AG Grid** (`ProductExcelGrid`, `/productos-grilla`, "Corregir en grilla" de Agregar/Híbrido): cero
  cambios. Blur sobre una grilla de 90 columnas con miles de filas perjudicaría legibilidad y rendimiento de
  scroll -- exactamente lo que el encargo pedía evitar.
- **Ficha técnica comercial** (`TechnicalSheetDocument.css`): cero cambios, ni un byte. Reproduce un
  documento ajeno a la identidad de la app (regla ya vigente desde Etapa 9).
- **Texto denso** (formularios de edición, paneles de auditoría, historial): sin blur -- solo superficies de
  navegación/identidad lo llevan.

## Por qué "moderado" y no más

- Un solo valor de blur (`14px`) reutilizado en todas partes -- no hay una escala de intensidades distintas
  por componente (evita que cada superficie se vea con un desenfoque distinto sin motivo).
- Opacidad de fondo ~0.7 (no 0.3-0.4): a esa opacidad el contraste de texto sobre `--glass-bg` se mantiene
  prácticamente igual al de `--color-surface` sólido -- el gradiente detrás es muy sutil (colores pasteles
  cercanos a `--color-bg`), así que la legibilidad no se resiente.

## Qué NO se hizo (deliberado)

- No se agregó una librería de iconos (lucide/heroicons/react-icons) para "iconos sobrios" en las tarjetas
  del dashboard -- ninguna estaba instalada, y agregar una dependencia nueva solo para esto no se justificaba
  frente al problema real reportado (velocidad, no estética de iconografía). Se puede agregar si se pide
  explícitamente.
- No se ejecutó una auditoría automatizada con axe-core -- no estaba instalado en el proyecto y agregarlo
  (dependencia nueva + wiring en 7 páginas) es una pieza de trabajo aparte de las 4 correcciones pedidas. Se
  mantuvieron los patrones de accesibilidad ya existentes (`role`, `aria-label`, `:focus-visible` global,
  focus trap del modal de ficha técnica) intactos; ningún atributo de accesibilidad existente se removió.

---

# Fase "Racionalismo cartesiano contemporáneo" (2026-08-06, continuación)

Renovación completa de la paleta y tipografía sobre la misma arquitectura de tokens de las fases
anteriores -- **ningún componente cambió su código de color/fondo/borde**, solo el *valor* de los tokens en
`frontend/src/styles/index.css`, así que el reskin cascadeó automáticamente a botones, tarjetas, inputs,
badges, foco visible y estados de AG Grid sin tocarlos uno por uno. Inspiración: Europa científica de ~1637
(método, geometría, grabado científico) reinterpretada de forma contemporánea y sobria -- nunca un museo, ni
una interfaz religiosa/medieval/académica anticuada.

## Paleta nueva (sustituye "marfil/azul petróleo" de la fase anterior)

| Token | Claro | Oscuro | Uso |
|---|---|---|---|
| `--color-bg` / `--color-surface` | `#f7f2e7` / `#fffcf5` | `#17191c` / `#1e2124` | Papel cálido / superficie |
| `--color-text` / `--color-text-muted` | `#2a2823` / `#6d6656` | `#e9e5da` / `#a6a094` | Tinta / tinta atenuada |
| `--color-info` (acción/identidad, "tinta azul profunda") | `#1c3c5e` | `#7ea3c7` | Botones primarios, enlaces, foco |
| `--color-success` (verde azulado=válido) | `#29796a` | `#4fb39f` | Estados válidos/completos |
| `--color-warning` (ámbar=pendiente) | `#b9812a` | `#e4b568` | Advertencias/pendientes |
| `--color-danger` (borgoña=error) | `#8f2f34` | `#d98a80` | Errores bloqueantes |
| `--color-calculated` (morado discreto) | `#6a5a7a` | `#ab9bc4` | Columnas calculadas (Nº ORDEN/AVANCE/VIGENTE/FT.WEB) |
| `--color-accent-gold` (dorado envejecido, **nuevo**) | `#a3812f` | `#c9a44f` | Uso muy limitado: trazo del logotipo, nunca un color de estado ni un fondo extenso |

Contraste verificado a ojo contra WCAG AA para texto normal sobre `--color-bg`/`--color-surface` en ambos
modos (tinta/borgoña/verde/azul cumplen; el dorado se reserva para elementos gráficos, no para texto de
cuerpo, precisamente porque su contraste es más ajustado).

## Tipografía (nueva, tokens `--font-serif`/`--font-sans`)

Pilas de **sistema únicamente** (sección "Tipografía" del encargo: nunca una fuente remota que pueda
fallar):

```css
--font-serif: ui-serif, Georgia, 'Iowan Old Style', 'Palatino Linotype', 'Book Antiqua', Palatino,
  'Times New Roman', serif;
--font-sans: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
```

- Regla global `h1 { font-family: var(--font-serif); }` -- todo título de página (Dashboard, Ayuda, Estado
  técnico, 404, login) hereda el tono editorial sin tocar cada archivo individualmente.
- Clase `.font-editorial` para frases de identidad puntuales ("Cogito, ergo sum", el nombre de marca en el
  header/drawer, el pie del sidebar).
- **Nunca aplicado** dentro de AG Grid, formularios de edición, tablas de auditoría/historial ni la ficha
  técnica comercial -- todos siguen en `--font-sans` (ninguno de esos usa `<h1>` tampoco, así que la regla
  global no los toca).

## Logotipo: `frontend/src/components/brand/Logo.tsx`

Monograma original, geométrico, un solo recurso central reutilizado (nunca copiado) por
`LoginPage.tsx`, `AppShell.tsx` (header, sidebar móvil/drawer) y `NotFoundPage.tsx`.

Construcción: un círculo abierto trazado "a compás" (arco de 290°, hueco hacia la derecha) que se lee como
la letra **G** de GTG; el travesaño que cierra la abertura hacia el centro es a la vez el crossbar clásico
de la G y un eje/radio de construcción geométrica (dorado envejecido); dos ejes cartesianos muy tenues
(`--grid-line`) cruzan detrás; un punto dorado marca el origen. Sin retrato de Descartes, sin escudo
histórico, sin logotipo de terceros, sin el logo gráfico de SAFARI -- 100% original, vectorial, escalable
(favicon 16px hasta icono PWA 512px).

Réplicas de la misma geometría fuera de React (no pueden usar variables CSS de la app):

- `frontend/public/favicon.svg` -- colores fijos en modo claro (favicon de pestaña, contexto sin CSS de la
  app).
- `scripts/generate_pwa_icons.py` -- rasteriza la misma geometría a PNG (`icon-192.png`, `icon-512.png`,
  `apple-touch-icon.png`) con `zlib`/`struct` de la librería estándar, sin dependencia nueva (reemplaza el
  icono provisional de "anillos concéntricos" de la fase PWA 2026-08-05, documentado ahí como provisional).

**Hallazgo real corregido en esta fase:** `frontend/public/favicon.svg` y `frontend/public/icons.svg` eran
artefactos de la plantilla Vite/React por defecto (una marca morada sin relación con el proyecto, más un
sprite de iconos de Bluesky/Discord/GitHub/X) -- confirmado que `icons.svg` no se referenciaba en ningún
componente (`grep` sobre `frontend/src`, 0 coincidencias) antes de eliminarlo. `vite.config.ts`
(`includeAssets`) actualizado en consecuencia.

## Retícula cartesiana sutil: `.cartesian-grid-bg`

Utilidad nueva en `index.css` (`--grid-line`, dos `linear-gradient` de 1px a 32px, opacidad ~5-7%) --
aplicada solo en `LoginPage.tsx` y `NotFoundPage.tsx` (superficies de identidad de baja densidad), nunca en
AG Grid, formularios ni la ficha técnica.

## Manifest / favicon / theme-color

`theme_color`/`background_color` del manifest PWA (`vite.config.ts`) y `<meta name="theme-color">`
(`index.html`) actualizados a `#1c3c5e`/`#f7f2e7` (nuevos `--color-info`/`--color-bg`) -- coherencia entre la
barra de estado del navegador/PWA y la app.

## Qué NO cambió (deliberado)

- `TechnicalSheetDocument.css`/`TechnicalSheetDocument.tsx`/`ReviewLayer.css` -- **cero bytes tocados**.
  Confirmado por inspección antes y después: sin "GTG"/"Glory To God"/"Cogito, ergo sum"/"1637"/geometría
  decorativa dentro del documento reproducido.
- `ProductExcelGrid.css`/AG Grid -- sigue en `--font-sans`, sin blur, sin retícula decorativa; los colores de
  estado de celda (`bd-grid-cell-*`) siguen usando los mismos tokens `var(--color-*)`, así que heredan la
  nueva paleta automáticamente sin cambiar de archivo.
- Reglas de negocio, endpoints, `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`, autenticación, cachés,
  Tailscale Funnel -- ninguno tocado en esta fase (solo identidad visual).
