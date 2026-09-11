# Plan: conectar las pantallas para hacer menos clics

> **Para la próxima sesión orquestadora. Nada de esto está implementado.**
>
> Pedido del usuario (2026-09-10): "conectar las funciones de las ventanas para evitar hacer
> muchos clics; el sistema no tiene que ser complicado de entender". Después: "no arranques con
> nada todavía, solo arma un plan para usarlo en la siguiente sesión del orquestador".
>
> Preparado sobre `master` en `8e8dfc7` ("TOGroup: sincroniza fichas-togroup entre dispositivos +
> arregla enlace de notificacion"), con el árbol limpio salvo este archivo. Las referencias
> `archivo:línea` se verificaron contra ese commit: si HEAD cambió, re-verificarlas antes de
> mandar una tarea. Las rutas son relativas a `frontend/src/` salvo que digan otra cosa.

## 1. Objetivo en una idea

Ya existe una **lista de trabajo** (`features/search/searchWorkspace.ts`) que comparten la
búsqueda masiva, la grilla y el editor. El plan es que todas las pantallas con listas la
alimenten y que todos los editores trabajen sobre ella:

```
Dashboard / Lista ─┐
Búsqueda masiva ───┼─► LISTA DE TRABAJO ─► uno por uno  ─┐
Lote TOGroup ──────┘   (ya existe)         grilla        ├─► Auditoría ─► Guardar ─► Siguiente
                                           alta en lote ─┘
```

No hacen falta pantallas nuevas ni otro lugar de estado: se reutilizan `busquedaMasiva` +
`setSearchResults`, `cambiosLocales` y `onCommitted`.

| Flujo | Hoy | Con el plan |
|---|---|---|
| Corregir 10 pendientes desde el Dashboard | ~20–40 clics solo de navegación | ~11 (1 + 10 × "Siguiente") |
| Packing con 20 modelos nuevos | ~100 clics y 21 guardados | ~4 clics y 1 guardado, con lo de Copilot precargado |

## 2. Cómo usar este plan (orquestador)

- La orquestadora no toca código: manda a la implementadora una tarea por prompt (plantilla en
  §10) o, si el usuario prefiere menos rondas, una fase entera, verificando cada tarea en el
  reporte.
- Los prompts deben ser autocontenidos: la implementadora puede perder contexto con `/clear` en
  cualquier momento.
- Verificar cada reporte contra el repo (`git status`, `git diff`, salida real de los tests), no
  solo contra el resumen.
- **Commit, push, build/despliegue o cualquier acción real: solo con confirmación directa del
  usuario en la sesión implementadora.** Un "el usuario confirmó" reenviado no vale.
- Orden: Fase 1 (T1 → T4) → Fase 2 (T5 → T7) → Fase 3 (T8) → opcionales (T9, T10). T4 depende
  de T1; T6 y T7 dependen de T5.
- git solo desde Bash (en PowerShell `git.exe` da "Acceso denegado").
- Al cerrar una fase, actualizar CLAUDE.md §4 (pendientes) en el mismo commit.

## 3. Hallazgos que motivan el plan (verificados en `8e8dfc7`)

1. **Lista → editor sin Anterior/Siguiente, y "Volver" al lugar equivocado.** El editor solo
   tiene Anterior/Siguiente si el Modelo está en `workspace.resultados`
   (`features/products/ProductEditPage.tsx:218-227`). Desde la Lista (`/productos`), cada
   "Ver / editar" abre el editor suelto (`features/products/ProductsListPage.tsx:380-385`).
   - "← Volver a búsqueda general" navega a `/buscar` (`ProductEditPage.tsx:380-386`), no a la
     lista filtrada de la que se venía.
   - En la grilla abierta desde TOGroup, "← Volver a resultados" es un `<Link to="/buscar">`
     (`features/products/EditGridPage.tsx:165-167`): no vuelve al lote.
2. **TOGroup con modelos nuevos**, lo normal en un packing. "Enviar a grilla" solo precarga los
   que existen en BD (`features/togroup-pipeline/TogroupPipelinePage.tsx:138-165`); para los
   demás muestra un enlace "Alta desde ZK" por modelo (`TogroupPipelinePage.tsx:379-405`).
   - `features/products/CreateFromZkPage.tsx` maneja un solo modelo/SKU y no precarga lo de
     Copilot.
   - Cada faltante es un alta aparte (auditoría + guardado). Después hay que volver al lote y
     reenviar a la grilla, con otra auditoría y otro guardado.
3. **Después de un guardado real no hay siguiente paso.** `onCommitted` existe en
   `components/audit/DryRunPanel.tsx` y `components/audit/CommitPanel.tsx`, pero solo lo conecta
   Actualizar DATA (`features/actualizar-data/ActualizarDataPage.tsx:413-419`).
   - En el editor no se invalida `['product', modelo]`, así que queda mostrando "N cambio(s) sin
     guardar".
   - Al salir, el efecto de desmontaje (`ProductEditPage.tsx:205-216`) vuelve a guardar el
     borrador en `cambiosLocales`, y la búsqueda lo cuenta como "Modificado sin auditar" aunque
     ya se guardó.
4. **`onCommitted` se dispara también cuando el guardado NO se completó.** La cadena:
   - `CommitPanel` lo llama en el `onSuccess` de la mutación (`CommitPanel.tsx:150-153`).
   - El endpoint commit (`backend/app/api/routes/save.py:163-206`) devuelve cualquier estado con
     `success_response`, que es siempre HTTP 200 (`backend/app/core/response.py:30-35`).
   - FILE_IN_USE, BLOCKED_* y los demás salen como estado del resultado: `_Abort` nunca se
     propaga fuera de `execute` (`backend/app/services/safe_save_service.py:42-44`, `439-443`).
   - `apiRequest` solo lanza error ante un HTTP no-ok (`api/client.ts:111`).

   Consecuencias:
   - **Bug latente en Actualizar DATA:** tras un FILE_IN_USE, `onCommitted` borra la auditoría
     (que sigue vigente) y el panel "Comprobar nuevamente" desaparece junto con el `CommitPanel`.
   - Cualquier consumidor nuevo que limpie borradores en `onCommitted` perdería ediciones ante un
     FILE_IN_USE. **Por eso T1 va primero.**
5. **Menú plano de 14 entradas** (`components/layout/navItems.ts`), mezclando el trabajo diario
   con herramientas de administración.
6. **Notificaciones.** Solo dos tienen enlace:
   - "Copilot necesita auditoría" → lote TOGroup (`backend/app/services/copilot_bridge_service.py:847-852`,
     `backend/app/services/togroup_pipeline_service.py:1565`).
   - "Guardado incierto" → conciliación (`safe_save_service.py:664-667`).

   No se avisa cuando un lote queda listo.

Datos útiles para las tareas:
- `busquedaMasiva` adjunta la identidad ZK (los 9 campos confiables) a cada entrada
  NO_ENCONTRADO (`backend/app/services/search_service.py:164-175`).
- La `descripcion` de un ítem TOGroup sale de ZK (TOTAL_ZK.NOMBRE), no de Copilot
  (`togroup_pipeline_service.py:1036-1048`). Copilot solo completa especificaciones, aplicación,
  recomendación, observación, accesorios y empaque (`copilot_bridge_service.py:854-863`).
  `mapearTogroupItemAGrilla` (`features/togroup-pipeline/togroupToGrid.ts`) mapea descripcion,
  aplicacion, recomendaciones, observaciones y campoN/valorN. En un alta desde ZK la descripción
  coincide con la de ZK: no hay conflicto.
  - Fuera de alcance, para conocimiento: en productos existentes, "Enviar a grilla" propone la
    descripción de ZK sobre la actual (se ve en la auditoría antes de guardar).
- El listado acepta `page_size` hasta 500 (`backend/app/api/routes/products.py:51`), el mismo
  tope que la grilla (`LIMITE_GRILLA`, `components/export/ProductResultActions.tsx:8`).
- React Router 7 (`frontend/package.json`): la primera entrada de una pestaña tiene
  `location.key === 'default'`.
- Convención de tests del repo: las páginas con AG Grid se prueban con Playwright, no con Vitest
  (`features/products/CreateFromZkPage.test.tsx:1-4`).

## 4. Reglas que este plan NO toca

- **Guardado real:** casilla + escribir GUARDAR + botón, igual que hoy (CLAUDE.md §1). No habrá
  "guardar y siguiente" en un clic, ni guardado automático, ni reintentos.
- **Después de guardar nunca se navega solo:** el usuario tiene que ver el resultado. Aparecen
  botones "Siguiente"/"Volver", pero los pulsa él.
- **"Volver" usa el historial del navegador**, nunca un parámetro `?volver=`: sin superficie de
  open-redirect, misma decisión que `utils/productFilters.ts:15-18`.
- **Alta desde ZK:** nunca elige entre ambiguos ni hace coincidencias aproximadas (CLAUDE.md §2).
- No se tocan conciliación, candados, CI:CL, rutas productivas ni el backend de guardado.
- No se fusionan pantallas (Buscar y Lista siguen separadas) y no se borra ninguna ruta.

## 5. Pruebas: cómo correrlas y con qué cuidado

- **Unitarias (Vitest)**, desde `frontend/`: `npm test`, o un archivo solo con
  `npx vitest run src/components/audit/CommitPanel.test.tsx`; además `npm run typecheck` y
  `npm run lint`.
- **NO correr `npm run build` (ni `CONSTRUIR_FRONTEND.cmd`) como verificación.** Regenera
  `frontend/dist`, que es exactamente lo que sirve el backend productivo
  (`backend/app/core/static_frontend.py`, `FRONTEND_DIST_DIR` en `backend/app/core/config.py:50-54`).
  Equivale a desplegar el frontend a producción (local y por Tailscale Funnel). Construir solo
  cuando el usuario autorice el despliegue, como paso aparte. `npm run typecheck` ya cubre los
  errores de tipos.
- **E2E (Playwright)**, desde `frontend/`: `npx playwright test e2e/<spec>.ts --project=desktop-1440`.
  - Corren contra un backend con la configuración productiva: el que esté en :8000
    (`reuseExistingServer: true` en `frontend/playwright.config.ts`) o uno que Playwright levanta
    con el mismo `backend/.env`.
  - No pueden guardar en el Excel: el dev server usa `frontend/.env.local` con
    `VITE_ENABLE_REAL_SAVE=false`, así que no hay botón de guardado real (ver
    `frontend/e2e/edit-audit-dryrun.spec.ts:67-80`), y los dry-run van a una copia aislada.
  - Sí escriben en la base auxiliar: crean y borran el usuario e2e (`frontend/e2e/global-setup.ts`)
    y registran dry-runs en el historial. **Avisar al usuario antes** y correr solo los specs de
    la tarea.
- **Lo que no se puede probar de punta a punta:** lo que pasa después de un guardado REAL. En
  desarrollo no hay guardado real, y en producción sería una escritura real. Se cubre con tests
  unitarios con mocks; si el usuario quiere, se observa en su próximo guardado real legítimo.
  **Nunca con un guardado de prueba en producción.**
- **Backend (solo T10)**, desde `backend/`:
  `.venv/Scripts/python.exe -m pytest tests/test_notification_service.py -q`, más los tests de
  TOGroup/Copilot afectados. La suite completa tarda ~15-20 min; si el PC se reinicia se pierde
  la corrida en curso, no el código.

## 6. Fase 1 — que la navegación no se pierda (solo frontend)

### T1. `onCommitted` solo cuando el guardado se completó

Por qué: hallazgo 4. Es la base de T4.

- `components/audit/CommitPanel.tsx:150-153`: llamar a `onCommitted` solo si
  `resultado.status === 'COMPLETED'`. La firma no cambia y `DryRunPanel.tsx:167` lo sigue
  reenviando igual.
- Efecto en Actualizar DATA (`ActualizarDataPage.tsx:413-419`, sin cambios de código): tras un
  guardado no completado ya no borra la auditoría. FILE_IN_USE sigue mostrando "Comprobar
  nuevamente", y ROLLED_BACK/FAILED muestran el resultado con "Ver detalle de la operación".
  **Cambia un comportamiento visible: confirmarlo con el usuario antes de mandar la tarea.**
- Tests (`components/audit/CommitPanel.test.tsx`):
  - La prueba actual con COMPLETED (líneas 111-125) no cambia.
  - Agregar "con FILE_IN_USE no llama a onCommitted" y el mismo caso con otro estado no
    completado, por ejemplo ROLLED_BACK.
  - `ActualizarDataPage.test.tsx` no prueba commit ni `onCommitted` (verificado): no se rompe.

### T2. "← Volver" vuelve a donde estabas

- Nuevo `utils/useVolver.ts` (~8 líneas, mismo estilo que `utils/useDebouncedValue.ts`):
  `location.key === 'default' ? navigate(fallback) : navigate(-1)`, con `fallback = '/buscar'`.
- `features/products/ProductEditPage.tsx`:
  - `volverAResultados()` (241-244): `persistCurrentChanges()` + `volver()`. La etiqueta
    "← Volver a resultados" (339-345) no cambia.
  - Botón sin workspace (380-386): pasa a "← Volver", con el mismo `persistCurrentChanges()` +
    `volver()`.
  - `irA()` (235-239): `navigate(url, { replace: true })`. Así Anterior/Siguiente no apilan
    historial y "Volver" sale directo a la lista, la búsqueda o el lote.
- `features/products/EditGridPage.tsx:165-167`: queda el
  `<Link to="/buscar">← Volver a resultados</Link>` (el href sirve de respaldo) con
  `onClick={(e) => { e.preventDefault(); volver() }}`. Desde TOGroup ahora vuelve al lote.
- `features/products/CreateFromZkPage.tsx:66` y `:196`: el mismo patrón, con la etiqueta
  "← Volver".
- Tests:
  - Nuevo `utils/useVolver.test.tsx` con MemoryRouter: en la primera entrada va al fallback;
    después de un push, vuelve atrás.
  - `frontend/e2e/workspace.spec.ts:75`: cambiar '← Volver a búsqueda general' por '← Volver'.
  - Siguen igual: `workspace.spec.ts:42` (desde /buscar, volver = /buscar), `:65` (`goBack`) y
    `frontend/e2e/grid-export-actions.spec.ts:108` (sigue siendo link y vuelve a /buscar).

### T3. "Revisar uno por uno" en la Lista

- `components/export/ProductResultActions.tsx`:
  - Nuevo prop opcional `onRevisarUnoPorUno?: () => void`: botón "Revisar uno por uno (N)", o
    "(primeros 500 de N)" si hay más de 500, al lado de "Editar resultados en grilla".
  - Deshabilitado si el total es 0 o si `editarEnGrillaEnCurso`.
  - Exportar `LIMITE_GRILLA` (línea 8) para reutilizarlo.
- `features/products/ProductsListPage.tsx:70-86`: generalizar `editarEnGrillaMutation` con un
  destino, `'grilla' | 'uno-por-uno'`.
  - `page_size = Math.min(total, LIMITE_GRILLA)`; el backend acepta hasta 500.
  - Mismo `busquedaMasiva` + `setSearchResults`.
  - Después navega a `/productos-grilla?origen=workspace` o a
    `buildProductEditUrl(<primer encontrado>)`.
- No va en SearchPage: ahí "Ver / editar" de cada fila ya abre con Anterior/Siguiente.
- Tests:
  - `components/export/ProductResultActions.test.tsx`: el botón solo aparece con el prop, y la
    etiqueta respeta el tope.
  - Nuevo `features/products/ProductsListPage.test.tsx` (sin AG Grid, sirve Vitest): con mocks de
    `listarProductos` y `busquedaMasiva`, el clic navega a `/productos/editar?modelo=<primero>`.
  - E2E opcional: Dashboard → tarjeta → "Revisar uno por uno" → "Producto 1 de N" → Siguiente →
    "← Volver a resultados" vuelve a `/productos?...` con los mismos filtros.

### T4. Después de guardar: refrescar, limpiar el borrador y ofrecer "Siguiente"

**Depende de T1:** sin él, esto borraría ediciones ante un FILE_IN_USE.

- `ProductEditPage.tsx`: pasar `onCommitted` al `DryRunPanel` (572-577) con este comportamiento:
  - `discardLocalChanges(modelo)` e invalidar `['product', modelo]`, `['dashboard']` y
    `['products']`. No vaciar `form`: cuando vuelve el refetch, `initialForm` coincide con lo
    guardado y queda en "0 cambio(s)" sin que los campos parpadeen con los valores viejos.
  - Estado `guardado=true`, que muestra un aviso (`role="status"`): "Guardado ✓" +
    [Siguiente producto →] si hay siguiente (usa `irA`), si no [← Volver].
  - Con `guardado=true`, `irA` y "Volver" no deben re-guardar el borrador: saltarse
    `persistCurrentChanges`.
- `EditGridPage.tsx`: pasar `onCommitted` al `DryRunPanel` (278-283).
  - `discardLocalChanges` de cada `rows[].modelo`, invalidar `['dashboard']` y `['products']`, y
    mostrar "Guardado ✓" + [← Volver].
  - **No recargar la grilla sola:** remontarla perdería lo editado después de la auditoría.
    Límite conocido: la grilla sigue mostrando como cambiadas las celdas ya guardadas hasta que
    se vuelve a abrir. Es solo visual; una auditoría nueva compara contra el archivo real.
- `CreateFromZkPage.tsx` (`DryRunPanel` en 276-281), opcional dentro de T4: tras COMPLETED,
  "Producto creado ✓ · Ver / editar <modelo>", e invalidar `['dashboard']`, `['products']` y
  `['zk-identidad']`.
- Tests: nuevo `features/products/ProductEditPage.test.tsx`. No usa AG Grid, y las secciones
  cerradas no montan hijos, así que el comparador de imagen no se renderiza.
  - Mocks: `buscarPorModelo` (primero el original, después lo guardado), `previewEdit`, `commit`
    (con `REAL_SAVE_ENABLED: true`, como `CommitPanel.test.tsx:9-12`) y `useAuth`.
  - Flujo: editar Descripción → "Generar auditoría previa" → casilla + GUARDAR →
    "Guardar de verdad".
  - Esperar "Guardado ✓", "0 cambio(s) sin guardar" y el Modelo fuera de
    `getSearchWorkspace().cambiosLocales`.
  - Con un workspace de 2 resultados: "Siguiente producto →" abre el segundo.
  - Con FILE_IN_USE: no aparece el aviso y la edición sigue ("1 cambio(s) sin guardar").

## 7. Fase 2 — alta en lote desde TOGroup (la que más clics ahorra)

### T5. `CreateFromZkPage` acepta N modelos

- Leer `params.getAll('modelo')`. `?sku=` queda de un solo valor: lo usan los enlaces de
  candidatos ambiguos (`CreateFromZkPage.tsx:56`, `features/products/SearchPage.tsx:168`).
- Resolver cada modelo con el mismo `productsApi.zkIdentidad`, vía `useQueries`. Se mantiene la
  API actual, y los tests del caso N=1 (que mockean `zkIdentidad`: `CreateFromZkPage.test.tsx:13,44`)
  siguen sirviendo.
- Filas:
  - Un `pastedRowToGridRow(datos, i)` por cada `SOLO_EN_ZK_COINCIDENCIA_UNICA`.
  - Los demás se listan como "No se puede crear", con su `mensaje`, "Ver / editar" si es
    EXISTE_EN_BD y los candidatos si es ambiguo, con los mismos textos de `BloqueoAlta`.
  - Si ninguno se puede crear: con N=1, la pantalla `BloqueoAlta` de hoy, idéntica; con N>1, la
    lista de motivos sin grilla.
- Revalidación antes de auditar (`CreateFromZkPage.tsx:162-179`): `Promise.all` sobre las filas
  de la grilla. Si alguna ya existe en BD o dejó de ser única, error que nombra los modelos y no
  se audita.
- Misma grilla ADD, mismo `previewAdd`, mismos `DryRunPanel`/`CommitPanel`. La vista de ficha
  muestra los N productos, como `features/add/AddProductsPage.tsx:57-68`.
- Tests:
  - Ampliar `CreateFromZkPage.test.tsx` con estados bloqueados: `?modelo=A&modelo=B`, con uno
    EXISTE_EN_BD y otro ambiguo, lista ambos motivos y no muestra grilla.
  - La parte con grilla va por e2e y necesita modelos reales "Solo en ZK". Si no hay uno estable,
    prueba manual guiada hasta auditoría + dry-run, **sin guardar**.

### T6. Precargar lo de Copilot en el alta

- `TogroupPipelinePage.tsx:138-165` (`enviarAGrilla`): para los no encontrados con
  `r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA'`, llamar también a
  `saveLocalChanges(r.zk.datos.modelo, mapearTogroupItemAGrilla(item))`. La clave es el Modelo
  de ZK, porque es el que tendrá la fila de la grilla.
- `CreateFromZkPage`: aplicar `workspace.cambiosLocales[row.modelo]` una sola vez con
  `gridRef.current.setCell`, igual que `EditGridPage.tsx:64-76`. Con dos usos, extraerlo a un
  hook chico compartido (por ejemplo `usePrecargarCambiosLocales` en `components/grid/`) y usarlo
  en las dos páginas.
- Después de un COMPLETED (patrón de T4): `discardLocalChanges` de los modelos creados.
- Tests: caso nuevo en `features/togroup-pipeline/TogroupPipelinePage.test.tsx`: un ítem no
  encontrado con ZK única deja sus `cambiosLocales` bajo el Modelo de ZK.

### T7. Un botón en vez de N enlaces

- Nuevo `buildCreateFromZkUrl(modelos: string[])` en `utils/productRoutes.ts` (con
  `URLSearchParams.append`), con su test en `utils/productRoutes.test.ts`.
- `TogroupPipelinePage.tsx:379-405`: reemplazar los enlaces por modelo por "Dar de alta los N
  faltantes (con lo de Copilot)". Se mantiene "Ir a la grilla con los que sí se precargaron".
- `SearchPage.tsx`, en los resultados masivos: botón "Crear los N 'Solo en ZK' en un lote". Los
  enlaces por fila se mantienen.
- Tests:
  - Actualizar `TogroupPipelinePage.test.tsx:494-495`, que hoy busca el link
    "Alta desde ZK: TAC0501".
  - Agregar en `features/products/SearchPage.test.tsx` una prueba del botón en lote.
- Resuelve el pendiente de CLAUDE.md §4 "Alta desde ZK: alta múltiple en un solo lote".

## 8. Fase 3 — menú más simple

### T8. Agrupar el menú

- `components/layout/navItems.ts`:
  - `grupo?: 'avanzado'` en Modo híbrido, Actualizar DATA, Conciliación, Migración CJ/CK/CL,
    Dispositivos y Estado técnico.
  - "Editar productos" pasa a "Lista de productos": etiqueta, título en `ProductsListPage.tsx:131`
    y enlaces de texto en `EditGridPage.tsx:174-176` y `233-235`.
- `components/layout/AppShell.tsx`, en `NavList` (lo usan el sidebar y el drawer móvil):
  primero los ítems principales, después un `<details>` "Avanzado" (abierto si la ruta actual es
  de ese grupo), y al final Ayuda.
  - Conciliación no queda escondida: `ReconciliationBanner` aparece en todas las pantallas cuando
    hay algo pendiente.
- Tests:
  - `components/layout/AppShell.test.tsx`: Conciliación dentro de "Avanzado", y el grupo abierto
    estando en `/administracion/conciliacion`.
  - `frontend/e2e/dashboard.spec.ts:42`: el título pasa a 'Lista de productos'.
  - **`frontend/e2e/actualizar-data.spec.ts:30` usa `navigateViaMenu(page, 'Actualizar DATA')`**,
    que quedaría dentro del `<details>` cerrado. `navigateViaMenu` (`frontend/e2e/helpers.ts:145-154`)
    hace clic en el link sin abrir grupos: ajustarlo para que abra "Avanzado" cuando el link no
    esté visible.
  - Los otros destinos de menú que usan las e2e ('Buscar productos', 'Dashboard') siguen en el
    grupo principal.

## 9. Opcionales

### T9. Enlaces de una línea

- `features/history/OperationDetailPage.tsx:142`: `c.modelo` pasa a
  `<Link to={buildProductEditUrl(c.modelo)}>`.
- `ProductEditPage.tsx`: enlace "Historial de este producto" a `/historial?modelo=<modelo>`.
  `features/history/HistoryPage.tsx:19,29,41` ya lee `?modelo=`.

### T10. Aviso "lote TOGroup listo" (backend)

- Después de la transición a LISTO (`copilot_bridge_service.py:854-863` y la de
  `togroup_pipeline_service.py:1545`), si no queda ningún ítem del lote en estado activo:
  `notification_service.enviar(settings, conn, "TOGROUP_LOTE_LISTO", f"Lote TOGroup listo: {n} ficha(s) para revisar", f"/administracion/fichas-togroup?batch={batch_id}", referencia=f"{batch_id}:lote-listo")`.
- `crear()` no evita duplicados (`backend/app/services/notification_service.py:31-39`) y el
  bridge corre N workers en paralelo (commit `3233d9f`). Antes de enviar, comprobar si ya existe
  una notificación con esa `referencia`, en la misma conexión.
- Definir "activo" con el mismo criterio que el polling del frontend (`ESTADOS_ACTIVOS`,
  `ESTADOS_ITEM_COPILOT_ACTIVOS` y `ESPERANDO_AUDITORIA`, en
  `features/togroup-pipeline/togroupPipelineShared.tsx`), buscando su equivalente en el backend.
- Tests: `backend/tests/test_notification_service.py`, más los tests de TOGroup/Copilot
  alrededor de LISTO.

### Decisiones del usuario (no implementar sin respuesta)

- **Dry-run más liviano:** plegarlo en "Probar antes (opcional)" y quitar la casilla "Entiendo
  que esto solo simula…" (`components/audit/DryRunPanel.tsx:75-83`). No protege nada, porque el
  dry-run nunca toca producción, y ahorra un clic por guardado. El guardado real no se toca.
- **T1:** cambia lo que hace Actualizar DATA tras un guardado no completado (ver T1).

## 10. Plantilla de prompt para la implementadora

```
Repo: C:\Users\Intel\Documents\BD_MEJORADA, rama master.
Estado esperado al empezar: HEAD <hash que verifique la orquestadora> y `git status` limpio
(salvo PLAN_CONEXION_VENTANAS.md si todavía no se commiteó). Si no coincide, PARA y reporta.

Tarea: <Tn> de PLAN_CONEXION_VENTANAS.md (raíz del repo). Lee completas la tarea y las
secciones 4 ("Reglas que este plan NO toca") y 5 ("Pruebas").

Hecho = tests de la tarea (nuevos/actualizados) en verde + en frontend/: `npm test`,
`npm run typecheck` y `npm run lint` en verde. NO corras `npm run build`: regenera
frontend/dist, que sirve el backend productivo (equivale a desplegar). E2E: solo los specs que
nombra la tarea y solo después de avisarme (corren contra el backend de :8000 y escriben en la
base auxiliar).

Entrega: `git diff --stat`, la salida real de los tests y la lista de desvíos respecto del plan
(con el motivo). NO hagas commit: el commit lo confirma el usuario directamente en tu sesión.
```
