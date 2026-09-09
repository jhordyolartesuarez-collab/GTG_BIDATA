# FRONTEND_ARCHITECTURE.md — Arquitectura del frontend (Etapa 6, 2026-08-04)

## 1. Alcance y filosofía

El frontend **nunca duplica reglas de negocio**. Toda validación final (Campo/Valor, AVANCE, VIGENTE, FT.WEB, clasificación híbrida, bloqueo por ZK) la calcula el backend; el cliente solo ofrece retroalimentación temprana (campos vacíos, indicador visual de pareja Campo/Valor incompleta) y siempre etiquetada como no autoritativa. Ver `CLAUDE.md` y `docs/REGLAS_NEGOCIO.md` para las reglas en sí.

## 2. Tecnologías (con la razón de cada elección)

| Pieza | Elección | Por qué |
|---|---|---|
| Bundler/dev server | Vite 8 | Pedido explícitamente; arranque y HMR rápidos. |
| UI | React 19 + TypeScript | Pedido explícitamente. |
| Enrutamiento | React Router 7 (`createBrowserRouter`) | Estándar de facto, soporta rutas anidadas y `loader`/`state` de navegación (usado para volver a la página de origen tras el login). |
| Datos remotos/caché | TanStack Query 5 | Pedido explícitamente; maneja caché, reintentos, estados de carga/error sin Redux. |
| Formularios | React Hook Form + Zod (`@hookform/resolvers`) | Pedido explícitamente; usado en el login. El resto de la app usa `useState` simple porque no son formularios con reglas de validación complejas del lado cliente (la validación real es del servidor). |
| Estilos | Tailwind CSS v4 (`@tailwindcss/vite`, sin PostCSS aparte -- la v4 lo integra) | Pedido explícitamente (Tailwind u otra arquitectura CSS moderna, una sola solución). Variables CSS (`--color-*`) para el tema claro/oscuro y la paleta semántica de estado, con clases de Tailwind sobre esas variables. |
| Pruebas unitarias/integración | Vitest + React Testing Library | Pedido explícitamente; mismo motor que Vite, sin config duplicada. |
| Pruebas E2E | Playwright | Pedido explícitamente. |
| Lint/formato | ESLint (flat config) + Prettier | Pedido explícitamente. |

## 3. Grilla de datos: decisión documentada (actualizado en la Etapa 8, ver sección 7-bis)

**Hasta la Etapa 7, no se había agregado ninguna librería de grilla de terceros** (AG Grid, TanStack Table, etc.) -- razones históricas, siguen aplicando al listado de solo lectura (`ProductsListPage`):

1. `docs/ARQUITECTURA_PROPUESTA.md` sección 19 ya había decidido esto mismo para el "Editar productos" del Excel, antes de esta etapa: *"no se agrega en esta etapa (ladder: primero cubrir con parseo de pegado + tabla HTML propia; evaluar librería solo si la necesidad de UX supera lo que un `<table>`/grid CSS nativo puede dar)"*.
2. El listado de productos (`ProductsListPage`) pagina en el servidor (`GET /api/products`, máximo 500 por página) -- no hay miles de filas en el DOM a la vez, así que la virtualización de cliente no resuelve un problema real todavía.
3. La edición es **de un producto a la vez** (ver sección 7 para el alcance exacto de esta decisión), no una grilla editable de N filas simultáneas -- una tabla HTML nativa con `overflow-x: auto`, encabezados `position: sticky` y una columna fija (`.table-sticky-col`) cubre el caso de uso real sin traer ~200-500 KB de una librería de grilla.

Ese momento llegó en la Etapa 8 (2026-08-05): se agregó AG Grid Community para la edición multi-fila -- ver sección 7-bis. `ProductsListPage` (solo lectura, paginada en servidor) no cambió y sigue sin necesitar una librería de grilla.

## 4. Estructura de carpetas

```
frontend/src/
  app/            providers.tsx (QueryClient+Auth+Toast), router.tsx, queryClient.ts
  api/            cliente HTTP centralizado (client.ts, authEvents.ts) + un módulo por dominio
                  (auth.ts, products.ts, dashboard.ts, audit.ts, history.ts, save.ts, status.ts)
  components/
    common/       StatusBadge (paleta semántica reutilizable)
    layout/       AppShell (sidebar/drawer/header), navItems.ts
    feedback/     ToastProvider, StateViews (Loading/Empty/Error, describeApiError)
    audit/        AuditPreviewPanel, DryRunPanel, TsvPasteForm -- reutilizados por
                  Editar/Agregar/Híbrido (una sola implementación de la UI de auditoría)
    grid/         ProductExcelGrid (AG Grid Community, Etapa 8) -- grilla tipo Excel
                  reutilizada por EditGridPage/AddProductsPage/HybridPage
  features/       una carpeta por dominio de negocio: auth, dashboard, products, add,
                  hybrid, history, help, settings -- cada una con su(s) página(s)
  pages/          páginas que no pertenecen a un dominio (NotFoundPage)
  types/api.ts    tipos TypeScript alineados 1:1 con los modelos Pydantic del backend
  tests/          setup.ts (Vitest + jest-dom)
frontend/e2e/     specs de Playwright + global-setup/teardown (usuario E2E desechable)
```

Ningún componente de `components/` importa de `features/` (dependencia en un solo sentido); `features/` sí importa de `components/` y `api/`.

## 5. Cliente HTTP (`api/client.ts`)

Único punto de llamada a `fetch` en todo el frontend. Responsabilidades:

- URL base configurable (`VITE_API_BASE_URL`), nunca hardcodeada en un componente.
- `credentials: 'include'` en toda petición (envía/recibe la cookie de sesión HttpOnly).
- Normaliza toda respuesta al envoltorio `{success, data, errors, warnings, metadata, request_id}` del backend.
- Un solo tipo de error (`ApiClientError`, con subclases `NotAuthenticatedError`/`ForbiddenError`) que lleva `status`, `codigo` y `requestId` -- el código que llama decide qué hacer según `status` (ver `describeApiError` en `components/feedback/StateViews.tsx`), sin una subclase por cada código HTTP.
- Distingue un 401 de **sesión** (dispara `authEvents.emitUnauthenticated()`, ver `docs/AUTHENTICATION.md` sección 7) de un 401 de **credenciales de login** (no dispara nada global -- lo maneja el propio formulario).
- Soporta cancelación (`AbortSignal` propagado desde `useQuery({ queryFn: ({ signal }) => ... })`).
- Nunca registra en consola contraseñas ni el cuerpo completo de una petición (sección 32 del encargo).

## 6. Autenticación y protección de rutas

Ver `docs/AUTHENTICATION.md` secciones 7-8. Resumen: `AuthContext` (estado `user`/`loading` + `login`/`logout`) envuelve toda la app; `ProtectedRoute` redirige a `/login` si no hay sesión.

## 7. Alcance real de "Editar productos" -- desviación documentada del encargo (histórico, ver sección 7-bis)

El encargo describe un flujo de edición **multi-producto tipo grilla** en escritorio ("seleccionar uno o varios", "grilla editable con virtualización", "indicadores visuales de celdas modificadas" a través de múltiples filas). Lo implementado en la Etapa 6 fue un **editor de un producto a la vez** (`ProductEditPage`, misma pantalla en escritorio y celular, con secciones colapsables), alcanzado desde el listado (`ProductsListPage`) o la búsqueda (`SearchPage`) vía "Ver / editar".

**Por qué esta reducción de alcance en su momento:** una grilla editable multi-fila con deshacer por celda, selección múltiple y diffing entre docenas de productos simultáneos es, en la práctica, su propio proyecto (equivalente a reconstruir una hoja de cálculo editable) -- desproporcionado frente al resto de esa etapa (autenticación real + 9 páginas + backend nuevo + E2E) en el tiempo disponible. `ProductEditPage` se mantiene sin cambios y sigue siendo la experiencia recomendada para editar un solo producto -- ver sección 7-bis para el flujo multi-fila, ya implementado.

## 7-bis. Grilla tipo Excel multi-fila (Etapa 8, 2026-08-05) -- resuelve la desviación de la sección 7

Se implementó el flujo multi-producto pendiente, con **AG Grid Community 36.1.0** (MIT, `ag-grid-community` + `ag-grid-react`) como base -- ver `docs/EXCEL_LIKE_EDITING_PLAN.md` para la evaluación de licencia/alternativas y `docs/EXCEL_GRID_USER_GUIDE.md` para el manual de uso.

- **Componente reutilizable:** `frontend/src/components/grid/ProductExcelGrid.tsx` -- un solo componente para los tres modos (`EDIT`/`ADD`/`HYBRID`), configurado por props (`mode`, `rows`, `columnHeaders`, `serverIssues`, `onChangeSummary`) y un `ref` imperativo (`focusCell`, `getPayloadRows`). Nunca se duplicó la grilla por módulo.
- **Mapeo de columnas por encabezado real:** `frontend/src/utils/gridColumnMapping.ts` deriva el nombre lógico y el grupo visual de cada columna a partir de `GET /api/metadata/workbook` (`encabezados`, en el orden real A:CL) -- replica (solo para presentación) la misma convención de nombres que `backend/app/utils/column_mapping.py`, nunca decide qué es válido.
- **Estado de edición local:** `frontend/src/components/grid/useGridEditState.ts` -- overlay de valores propuestos + pila de deshacer/rehacer por lote (una edición de celda o un pegado completo = una entrada), completamente en memoria del navegador, nunca mezclado con el historial externo de operaciones.
- **Selección de rango y portapapeles:** `frontend/src/components/grid/useRangeSelection.ts` + `useGridClipboard.ts` -- implementados a mano sobre eventos nativos (mousedown/mouseover/keydown/copy/paste), porque AG Grid Community **no incluye** Range Selection ni Clipboard avanzado (son Enterprise). El pegado nunca interpreta `=`/`+`/`-`/`@` como fórmula.
- **Filtros y selector de columnas:** dentro del propio componente, sobre `isExternalFilterPresent`/`doesExternalFilterPass` de AG Grid -- los filtros solo afectan qué se ve, `getPayloadRows()` siempre recorre las filas completas recibidas, nunca lo filtrado en pantalla. Las preferencias de columnas visibles/ancho/fijado se guardan en `localStorage` (`frontend/src/components/grid/gridPreferences.ts`), nunca datos de producto.
- **Páginas nuevas/integradas:** `EditGridPage` (`/productos-grilla`, nueva), `AddProductsPage` y `HybridPage` (extendidas con una sección "Corregir en grilla" tras analizar el TSV pegado, conservando el flujo de texto original). Todas reutilizan `AuditPreviewPanel`/`DryRunPanel` sin cambios de comportamiento; `AuditPreviewPanel` ganó un prop opcional `onFocusChange` (no rompe a quien no lo pasa) para "ir a la celda con error".
- **Code-splitting:** las 3 páginas que importan AG Grid se cargan con `React.lazy` en `router.tsx` -- el bundle principal (login/dashboard/búsqueda/historial) bajó de ~462 KB a ~142 KB gzip; AG Grid (~316 KB gzip) solo se descarga si el usuario entra a una de esas 3 páginas.
- **Celular:** sin cambios en el patrón (formulario por producto sigue siendo la experiencia principal); las 3 páginas nuevas ocultan la grilla bajo 768px y muestran un mensaje con enlaces al editor de un producto y a la búsqueda, en vez de forzar 90 columnas en una pantalla angosta.

## 7-ter. Vista previa de ficha técnica (Etapa 9, 2026-08-05)

`frontend/src/components/technical-sheet/` -- `TechnicalSheetPreview` (orquestador: selector actual/propuesta, zoom, selector de producto, capa de revisión) + `TechnicalSheetDocument` (reproducción visual pura, sin lógica de negocio) + subcomponentes (`ProductImage`, `TechnicalSpecificationList`, `TechnicalSheetDescriptionSections`, `TechnicalSheetFooterCharacteristics`, `PreviewReviewOverlay`, `PreviewToolbar`, `PreviewProductSelector`). Un único componente reutilizado por Editar, `ProductExcelGrid` (botón de barra de herramientas, prop `onOpenTechnicalSheet`), Agregar, Híbrido y `AuditPreviewPanel` (prop opcional `onViewTechnicalSheet`) -- nunca una copia por página.

`frontend/src/utils/technicalSheetMapping.ts` es el único adaptador de datos: `buildTechnicalSheetData(getValue: (logical) => string)` construye el view-model de la ficha a partir de un getter en el mismo vocabulario de nombres lógicos que ya usan `GridRow.original`/`useGridEditState.getEffectiveValue` y `ProductEditPage.effectiveForm` -- cada página provee su propio getter, ninguna reimplementa el mapeo ni mantiene una copia de estado divergente de la edición real.

Especificación visual completa en `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md`, plan/detalle de implementación en `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`, guía de uso en `docs/TECHNICAL_SHEET_PREVIEW_USER_GUIDE.md`.

## 7-quater. Corrección de enrutamiento para Modelos con caracteres reservados de URL (2026-08-05)

**Causa:** el editor individual vivía en `/productos/:modelo` (Modelo como segmento de path). Un Modelo real como `8100B-S/24` (SKU 24928, TILER, fila 4743) se codificaba con `encodeURIComponent` antes de insertarlo en el path (`%2F`), pero eso no resuelve el problema: tanto el navegador en una recarga directa como Starlette en el backend (`GET /api/products/by-model/{modelo}`) decodifican `%2F` a `/` **antes** de resolver la ruta -- el segmento se parte en dos y ni el router de React ni el de FastAPI lo reconocen como un único `{modelo}`. Esta limitación ya estaba documentada como hallazgo conocido en la Etapa 9 (ver el comentario en `frontend/e2e/technical-sheet-preview.spec.ts`), fuera de alcance en ese momento.

**Ruta nueva:** `/productos/editar?modelo=...` -- Modelo viaja como query parameter (`URLSearchParams`), donde `/` no tiene significado estructural y nunca se decodifica antes de que la app lo lea. `ProductEditPage` ahora usa `useSearchParams` en vez de `useParams`.

**Utilidad centralizada:** `frontend/src/utils/productRoutes.ts` -- `buildProductEditUrl(modelo)` (construye la URL) y `parseProductEditSearch(searchParams)` (la interpreta, `null` si falta o está vacío). Los 4 sitios que generaban el enlace directamente (`ProductsListPage` x2, `SearchPage` x2) se migraron a esta utilidad; ningún componente concatena Modelo en un pathname.

**Backend:** `GET /api/products/by-model?modelo=...` (nuevo, el que usa el frontend) junto al `GET /api/products/by-model/{modelo}` original (legado, se mantiene para compatibilidad pero sigue sin soportar `/` en Modelo -- documentado como limitación conocida en el propio docstring de la ruta). `frontend/src/api/products.ts` (`buscarPorModelo`) ya solo llama a la variante por query.

**Compatibilidad con enlaces antiguos:** `/productos/:modelo` se conserva como ruta de redirección (`LegacyProductRedirect`) hacia `/productos/editar?modelo=...` -- solo alcanzable para Modelos sin `/` (uno con `/` nunca produce esa única ruta desde el navegador, cae en `NotFoundPage` antes de esta corrección). No se implementó ningún intento de recomponer un Modelo partido en varios segmentos.

**Identidad Modelo vs. SKU:** se mantiene Modelo como identificador de navegación (ya era la identidad usada en toda la app -- historial, auditoría, `ProductsListPage`). No se migró a SKU: aunque SKU es único y sin caracteres reservados, cambiar la identidad de navegación de toda la app no estaba justificado por este defecto puntual, que query parameters ya resuelven sin ese cambio de alcance mayor.

**No afectado por esta corrección (fuera de alcance, sin llamadas desde el frontend hoy):** `GET /api/products/{modelo}/vigente` y `GET /api/products/{modelo}/preview-calculations` siguen usando Modelo como segmento de path y comparten la misma limitación con `/` -- ninguna página los invoca actualmente (confirmado por búsqueda en todo `frontend/src`), así que quedan documentados como deuda conocida, no corregidos en esta sesión.

Pruebas: `frontend/src/utils/productRoutes.test.ts` (Vitest, caracteres reservados), `backend/tests/test_api.py` (nuevas pruebas de `/by-model` por query, incluida la reproducción del 404 de la variante de path con `/`), `frontend/e2e/product-routing.spec.ts` (flujo completo con el Modelo real `8100B-S/24`). Detalle de cifras en `ESTADO_PROYECTO.md`.

## 8. Estado de servidor vs. estado de cliente

TanStack Query es la única fuente de estado remoto (nunca se copian datos del servidor a Redux/Zustand/Context). El único estado de cliente "real" son: `AuthContext` (usuario actual), `ToastProvider` (notificaciones), y el formulario de edición de un producto (`useState` local en `ProductEditPage`, deliberadamente no persistido -- recargar la página descarta cambios no guardados, igual que el propio backend nunca los persiste hasta un guardado real).

## 9. Seguridad del frontend (sección 32 del encargo)

- Ningún `dangerouslySetInnerHTML` en toda la base de código -- todo contenido de Excel se renderiza como texto React (auto-escapado).
- El contenido pegado (TSV) nunca se interpreta como fórmula ni se ejecuta -- se manda tal cual al backend, que lo trata como texto.
- No hay exportación a CSV/XLSM implementada en esta etapa (la sección 18 la permitía condicionalmente; no se implementó por no ser parte del flujo crítico de esta etapa -- si se agrega, debe neutralizar el primer carácter `=`/`+`/`-`/`@` antes de exportar, inyección de fórmula CSV).
- No se guarda contraseña ni contenido completo de productos en `localStorage`/`sessionStorage`.
- No se registran en consola cargas completas de request/response (solo mensajes de error ya traducidos por `describeApiError`).

## Fase PWA / origen único (2026-08-05)

`vite-plugin-pwa` (`frontend/vite.config.ts`) agrega manifest + service worker (`registerType: 'prompt'`, `NetworkOnly` para `/api/*`, deshabilitado en `npm run dev`). Componentes nuevos en `frontend/src/components/pwa/`: `UpdatePrompt.tsx` (aviso de nueva versión, vía `virtual:pwa-register/react`), `useInstallPrompt.ts`/`InstallPwaButton.tsx` (instalación condicional), `ServerUnavailableScreen.tsx` (pantalla de cascarón cuando el backend es inalcanzable). `frontend/src/app/unsavedChanges.ts` (pub/sub mínimo, mismo patrón que `api/authEvents.ts`) permite que `ProductEditPage`/`ProductExcelGrid` reporten cambios locales sin auditar, consumido por `UpdatePrompt` para no perderlos en una actualización silenciosa. `frontend/src/features/auth/AuthContext.tsx` ahora distingue "sin servidor" (`ApiClientError.status === 0`) de "sin sesión" (401 normal) en la comprobación inicial, renderizando `ServerUnavailableScreen` en el primer caso. `frontend/src/api/client.ts` exporta `BASE_URL` (`VITE_API_BASE_URL || window.location.origin`) para que tanto `apiRequest` como `images.ts` (URL directa de `<img src>`) resuelvan siempre contra el mismo origen en producción -- ver `docs/LOCAL_PRODUCTION_BUILD.md` sección 7 para un bug real encontrado y corregido en esta fase por tener esa lógica duplicada. Ver `docs/PWA_IMPLEMENTATION.md` para el detalle completo.

## Fase de mejora UX/rendimiento remoto (2026-08-06)

- `frontend/src/features/search/searchWorkspace.ts` -- módulo de estado externo a React (mismo patrón pub/sub que `app/unsavedChanges.ts`/`api/authEvents.ts`), consumido con `useSyncExternalStore`, espejado en `sessionStorage` con esquema versionado. Comparte una única fuente de verdad entre `SearchPage` y `ProductEditPage` sin un Provider nuevo en el árbol. Detalle en `docs/SEARCH_EDIT_WORKSPACE.md`.
- `ProductEditPage.tsx` se dividió en un wrapper (resuelve `modelo`) y `ProductEditPageInner` remontado por `key={modelo}` -- Anterior/Siguiente reutiliza la misma ruta con distinto query param y react-router no remonta el componente por sí solo; el `key` fuerza ese remontaje sin necesitar un `useEffect` de reinicio (evita el lint `react-hooks/set-state-in-effect`).
- `DashboardPage.tsx` migrado de 4 `useQuery` independientes a una sola contra `GET /api/dashboard/complete` -- ver `docs/DASHBOARD_REMOTE_OPTIMIZATION.md`.
- Tokens de "glassmorphism moderado" (`--glass-*`, `--gradient-app`, clase `.glass-surface`) en `src/styles/index.css`, aplicados solo a login/AppShell -- nunca a AG Grid ni a la ficha técnica. Ver `docs/GTG_BIDATA_VISUAL_SYSTEM.md`.

## 10. Sistema de movimiento y fluidez visual (2026-08-31)

`src/styles/index.css` centraliza tokens de duración/easing/desplazamiento y
clases reutilizables (`card-surface`, `interactive-card`, `page-enter`,
`section-enter`, `modal-enter`, `drawer-enter`, `dropdown-enter`,
`stagger-in`, `skeleton-loading`, `success/warning/error-feedback`,
`button-loading`, `focus-ring`) sobre los mismos tokens `--glass-*` de la
sección 9/anterior -- ningún componente reescribe un valor de animación a
mano. `card-surface` sustituyó el Tailwind repetido
`rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]
p-4` que estaba copiado sin variar en 18 archivos.

`src/hooks/useFocusTrap.ts` (nuevo) es el ÚNICO focus trap del repo -- antes
vivía duplicable dentro de `TechnicalSheetPreview.tsx`. Lo comparten esa
misma vista previa, el drawer móvil de `AppShell` (extraído a su propio
componente `MobileDrawer` para que el hook se monte/desmonte con él) y
`ColumnSelectorPanel`.

AG Grid (`ProductExcelGrid.css`) y la ficha técnica comercial
(`TechnicalSheetDocument.css`) quedan explícitamente fuera de blur/transform/
animation de contenedor -- la grilla anula la transición genérica de
botón/input dentro de `.ag-root-wrapper`, y usa la API nativa
`api.flashCells()` (no una reimplementación) para el resaltado al navegar a
una celda. Detalle completo, incluidas las exclusiones deliberadas y el
alcance no cubierto, en `docs/GTG_BIDATA_MOTION_SYSTEM.md`.
