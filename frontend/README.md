# Frontend BD_MEJORADA (Etapas 6-9 + fase PWA)

> **Historia por etapas (agosto de 2026), no el estado de hoy.** Donde diga que la escritura real está
> deshabilitada, ya no es así. Estado actual: `../README.md`, `../CLAUDE.md` y
> `../docs/MANUAL_TECNICO_GTG_BIDATA.md`.

**PWA + build de producción (2026-08-05):** el frontend es ahora instalable (manifest, service worker restringido al cascarón vía `vite-plugin-pwa`, `NetworkOnly` para toda `/api/*`, aviso de actualización controlada, aviso de "servidor no disponible" que distingue sin-internet de backend-caído). `npm run build` genera `dist/` con `VITE_API_BASE_URL` vacío (`.env.production`) -- en producción la API es siempre relativa al mismo origen (`window.location.origin`), nunca una URL de desarrollo codificada. Ver `../docs/PWA_IMPLEMENTATION.md`, `../docs/SINGLE_ORIGIN_ARCHITECTURE.md` y `../docs/LOCAL_PRODUCTION_BUILD.md`.

Interfaz web responsive (React + TypeScript + Vite) para BD_MEJORADA. Consume exclusivamente el backend FastAPI de `../backend` -- nunca duplica reglas de negocio (validación, AVANCE, VIGENTE, FT.WEB, clasificación híbrida siguen siendo autoridad exclusiva del servidor). Ver `../docs/FRONTEND_ARCHITECTURE.md` para el detalle de arquitectura, `../docs/AUTHENTICATION.md` para la autenticación real, `../docs/EXCEL_GRID_USER_GUIDE.md` para la grilla tipo Excel (Etapa 8, `/productos-grilla`, y dentro de Agregar/Híbrido) construida con **AG Grid Community** (MIT, sin funciones de pago), y `../docs/TECHNICAL_SHEET_PREVIEW_USER_GUIDE.md` para la vista previa de ficha técnica (Etapa 9) disponible desde Editar, la grilla, Agregar, Híbrido y Auditoría previa.

## Requisitos

- Node.js 20+ (probado con Node 24).
- El backend (`../backend`) corriendo en `http://127.0.0.1:8000` (ver `../backend/README.md`).
- Un usuario administrador creado con `../scripts/create_admin.py` (ver más abajo).

## Instalación

```
cd frontend
npm install
cp .env.example .env.local   # o edítalo, ya trae los valores por defecto correctos para desarrollo local
```

## Desarrollo

**Importante:** ejecuta el frontend con el mismo host (`127.0.0.1`) que usa `VITE_API_BASE_URL` -- si el frontend corre en `localhost` y el backend en `127.0.0.1` (o viceversa), el navegador los trata como sitios distintos para efectos de la cookie de sesión (`SameSite`) y el login parecerá fallar silenciosamente (la sesión nunca llega al backend en las peticiones siguientes). Ver `../docs/AUTHENTICATION.md` sección 3.

```
npm run dev -- --host 127.0.0.1 --port 5173
```

Abre `http://127.0.0.1:5173`.

## Crear el administrador inicial

No hay pantalla de registro (por diseño). Desde la raíz del proyecto:

```
backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin
```

Pide la contraseña de forma oculta (nunca se pasa por línea de comandos). Ver `../docs/AUTHENTICATION.md` sección 8 y `../docs/ADMIN_MANAGEMENT.md` (Etapa 7) para el resto de subcomandos (`status`/`reset-password`/`deactivate`/`activate`).

## Iniciar todo con un solo comando (Etapa 7)

Desde la raíz del proyecto, en vez de levantar backend y frontend por separado:

```
.\scripts\start_development.ps1
.\scripts\check_status.ps1
.\scripts\stop_development.ps1
```

Ver `../docs/LOCAL_RUN_GUIDE.md` para la guía completa paso a paso y `../docs/LOCAL_ACCEPTANCE_CHECKLIST.md` para la checklist de aceptación manual.

## Pruebas

```
npm test           # Vitest + React Testing Library (unitarias/integración)
npm run test:watch # Vitest en modo watch
npm run test:e2e   # Playwright -- requiere backend y frontend accesibles (ver playwright.config.ts)
```

La suite E2E crea y destruye su propio usuario administrador desechable (`e2e_playwright_admin`, ver `e2e/global-setup.ts`/`global-teardown.ts`) contra la base auxiliar local -- nunca usa ni modifica el Excel real. `playwright.config.ts` declara `webServer` para frontend y backend con `reuseExistingServer: true`: si ya los tienes corriendo (como en desarrollo), los reutiliza; si no, los arranca.

## Calidad

```
npm run lint          # ESLint
npm run format        # Prettier (escribe)
npm run format:check  # Prettier (solo verifica)
npm run typecheck     # tsc --noEmit
npm run build         # tsc -b && vite build -- build de producción a dist/
```

## Estructura

Ver `../docs/FRONTEND_ARCHITECTURE.md` sección 4 para el árbol completo comentado. Resumen: `src/app` (providers/router), `src/api` (cliente HTTP + un módulo por dominio), `src/components` (reutilizables: layout, feedback, audit, common), `src/features` (una carpeta por dominio de negocio), `e2e/` (Playwright).

## Variables de entorno

`.env.local` (desarrollo, ver `.env.example`) y `.env.production` (build de producción, ya versionado -- Vite lo aplica automáticamente en `npm run build`):

| Variable | Uso |
|---|---|
| `VITE_API_BASE_URL` | URL base del backend. `http://127.0.0.1:8000` en desarrollo; **vacío a propósito** en `.env.production` (origen único, ver `../docs/SINGLE_ORIGIN_ARCHITECTURE.md`). |
| `VITE_APP_NAME` | Nombre mostrado en la interfaz (Estado técnico). |
| `VITE_ENABLE_DRY_RUN` | Reservada para una futura bandera de features -- hoy el dry-run siempre está disponible si el backend lo permite (`APP_ENV` development/test + `WRITE_ENABLED=false`). |
| `VITE_ENABLE_REAL_SAVE` | Reservada -- el guardado real está deshabilitado incondicionalmente en el backend en esta etapa (`POST /api/save/commit` siempre 503), esta variable no habilita nada por sí sola. |

## Build de producción y PWA

```
npm run build          # tsc -b && vite build -- dist/, con manifest.webmanifest, sw.js, iconos
```

Ver `../docs/PWA_IMPLEMENTATION.md` para la configuración de `vite-plugin-pwa`, y `../CONSTRUIR_FRONTEND.cmd`/`../INICIAR_BD_MEJORADA_PRODUCCION.cmd` (raíz del proyecto) para construir y levantar el build servido por el backend bajo un solo origen, sin Vite dev server.

## Restricción vigente

Igual que el backend: nada en este frontend puede activar `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` ni el guardado real -- esas son variables de servidor, no hay ninguna ruta de la UI que las exponga como configurables (sección 15 del encargo de Etapa 6).

## Identidad visible

`VITE_APP_NAME=GTG.BIDATA` (antes `BD_MEJORADA`) -- el nombre técnico interno del proyecto/carpetas/módulos sigue siendo `BD_MEJORADA`, sin cambios (ver `CLAUDE.md`). Cuando se publica vía Tailscale Funnel (`docs/TAILSCALE_FUNNEL_DEPLOYMENT.md`), la identidad visible es la misma -- no hay una marca distinta para local vs. remoto.

## Fase de mejora UX/rendimiento remoto (2026-08-06)

- `DashboardPage` consulta `GET /api/dashboard/complete` (una sola petición) en vez de 4 endpoints separados -- ver `../docs/DASHBOARD_REMOTE_OPTIMIZATION.md`.
- `src/features/search/searchWorkspace.ts` -- workspace de búsqueda masiva + edición persistente en memoria de sesión (`useSyncExternalStore` + `sessionStorage` versionado, nunca `localStorage`) -- ver `../docs/SEARCH_EDIT_WORKSPACE.md`.
- Capa de revisión de errores Campo/Valor exactos dentro de la ficha técnica propuesta -- ver `../docs/TECHNICAL_SHEET_ERROR_REVIEW.md`.
- Glassmorphism moderado en login/AppShell (`--glass-*`, `.glass-surface`, `src/styles/index.css`) -- ver `../docs/GTG_BIDATA_VISUAL_SYSTEM.md`.
- Nuevo `e2e/workspace.spec.ts`; `e2e/technical-sheet-preview.spec.ts` ampliado.

## Migración de columnas calculadas (2026-08-24)

- `features/global-migration/GlobalMigrationPage.tsx` —
  `/administracion/migracion-columnas-calculadas`. Auditar → ver resumen y la
  **naturaleza** de cada diferencia → filtrar (coinciden / cambiarán /
  bloqueados / no están en ZK / errores Campo/Valor / ya migrados /
  advertencias) → buscar por Modelo, SKU o fila → ver el antes y el después de
  CJ, CK y CL por producto → generar la copia para validar.
- `api/globalMigration.ts` — cliente de `/api/admin/global-migration/*`.

Decisiones de la pantalla:

- **No hay tabla de 90 columnas.** Una tarjeta por producto con «Ver detalle»:
  a 390 px una tabla así sería ilegible y en escritorio tampoco aporta — lo que
  importa son las tres columnas calculadas, antes y después.
- Un AVANCE vacío se dice explícitamente («*(vacío — sin pendientes)*»). Dejar
  el hueco en blanco se lee como «no se calculó», y vacío es el resultado
  correcto de 4.822 productos.
- Cada estado lleva **ícono + texto**, nunca solo color.
- La pantalla declara «Producción no ha sido modificada» y, al terminar,
  «Copia lista para validación manual» con los pasos para revisarla en Excel.
- **No existe botón productivo.** Una prueba de Vitest y otra de Playwright
  comprueban que ningún botón coincida con *migrar producción*, *reemplazar*,
  *aplicar en producción*, *confirmar migración*, *commit* ni *forzar*.
- Nunca se muestran rutas del servidor ni hashes completos; hay pruebas que
  barren el DOM buscando `\\192.168…` y cadenas de 64 hex.

## Centro de conciliación (2026-08-24)

- `features/reconciliation/ReconciliationPage.tsx` — Centro
  (`/administracion/conciliacion`) y asistente de cinco pasos
  (`/administracion/conciliacion/:operationId`): Operación → Archivos →
  Comparación → Conclusión → Conciliación.
- `components/layout/ReconciliationBanner.tsx` — aviso global de bloqueo.
  Informa, no bloquea la navegación; comparte `queryKey` con el Centro, así
  que desaparece solo al resolver.
- `api/reconciliation.ts` — cliente de `/api/admin/reconciliation/*` y del
  botón **Comprobar nuevamente**.

`OperationDetailPage` se reescribió (sección 17 del encargo): encabezado
humano, **qué NO ocurrió**, reemplazo/rollback como *Sí/No/Indeterminado*, y
el detalle técnico plegado. El campo `errores` del backend —que trae rutas del
servidor y mensajes del sistema operativo— **ya no se renderiza**; la
traducción viene del backend en `diagnostico` para que exista una sola tabla
de mensajes.

Diseño móvil (390 × 844): una sección por pantalla, botones de ≥44 px, barra
de acciones fija al pie, tarjetas en vez de tablas anchas, sin scroll
horizontal. Estados con **icono y texto**, nunca solo color. Foco devuelto al
encabezado al cambiar de paso y `aria-live` durante el diagnóstico.

Nunca se muestran rutas UNC, hashes completos por defecto, tokens ni trazas de
Python — hay pruebas Vitest y Playwright que lo verifican.

## Detalle de producto en Actualizar DATA (2026-08-27)

`features/actualizar-data/DetalleProductoPlan.tsx`: abre un producto del plan y
muestra, campo por campo, el valor **Actual** y el **Propuesto** con su
clasificación, con navegación **Anterior/Siguiente** por los productos de la
página e inclusión/exclusión desde el propio detalle.

Deliberadamente **no** es una tabla de 90 columnas: sólo aparecen las celdas que
el modo propone tocar, apiladas, de modo que en 390 px se lee sin desplazamiento
horizontal.

Los valores invisibles van rotulados —`(vacío)`, `(espacio)` y
`(sin dato en ZK)` son tres cosas distintas—, misma convención que
`ComparacionTabla`.

## Edición en ficha, comparador de imagen y acciones de grilla (2026-08-29)

- **"Editar en ficha"**: `TechnicalSheetPreview`/`TechnicalSheetDocument`
  ganaron un modo de edición directa (apagado por defecto, solo PROPUESTA).
  Ver `../docs/TECHNICAL_SHEET_INLINE_EDITING.md`.
- **`components/images/ImageBackgroundComparator.tsx`**: revisión visual del
  fondo de una imagen (Original/Procesada, fondo claro/cuadriculado,
  Aprobar/Rechazar/Regenerar/Usar original), integrado en `ProductEditPage`.
  Ver `../docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md`.
- **`components/export/ProductResultActions.tsx`**: envuelve `ExportPanel`
  con "Editar resultados en grilla", ahora también en `SearchPage`
  (búsqueda masiva). `EditGridPage` acepta `?origen=workspace`. Ver
  `../docs/GRID_EXPORT_ACTIONS.md`.

El índice del detalle es **posicional sobre la página actual**, así que cambiar
de modo, de filtro o de página lo cierra: mantenerlo abierto mostraría un
producto distinto del que se eligió.

## Sistema de movimiento y fluidez visual (2026-08-31)

Tokens y clases reutilizables en `src/styles/index.css` (duraciones
120–320ms, curvas de easing, `card-surface`/`interactive-card`,
`page-enter`/`section-enter`/`modal-enter`/`drawer-enter`/`dropdown-enter`,
`stagger-in`, `skeleton-loading`, `success/warning/error-feedback`,
`button-loading`, `focus-ring`) -- CSS nativo, sin dependencia nueva, sobre
los mismos tokens `--glass-*` de la identidad visual existente. Hook
compartido `src/hooks/useFocusTrap.ts` (foco atrapado, Escape, restauración)
usado por `TechnicalSheetPreview`, el drawer móvil de `AppShell` y
`ColumnSelectorPanel`. AG Grid y la ficha técnica comercial quedan
explícitamente fuera del blur/transform/animation del contenedor -- ver
`../docs/GTG_BIDATA_MOTION_SYSTEM.md` para el detalle completo y las
exclusiones deliberadas.
