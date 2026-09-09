# ESTADO_PROYECTO.md

## Fecha y hora de esta ejecución

2026-08-04: seis sesiones el mismo día (Etapas 1-6). 2026-08-05: Etapa 7 (creación segura del administrador real, validación local de la interfaz y preparación operativa), una sesión de evaluación de publicación remota/PWA/experiencia tipo Excel (ver sección "EVALUACIÓN 2026-08-05"), Etapa 8 (implementación real de la grilla tipo Excel, ver sección "ETAPA 8"), una sesión de auditoría visual/técnica de la ficha técnica y repositorios de imágenes, Etapa 9 (implementación real de la vista previa de ficha técnica, ver sección "ETAPA 9"), una corrección de enrutamiento para Modelos con "/", y la fase PWA / producción local de un solo origen (ver sección "FASE PWA / ORIGEN ÚNICO" al inicio de las secciones históricas, más abajo). 2026-08-06: publicación remota de prueba vía Tailscale Funnel, fase de mejora UX/rendimiento remoto, diagnóstico forense de la edición en AG Grid, y la fase de identidad visual "Racionalismo cartesiano contemporáneo" (ver CLAUDE.md sección del mismo nombre y `docs/GTG_BIDATA_VISUAL_SYSTEM.md`, más abajo).

## Etapa actual

### SISTEMA DE MOVIMIENTO Y FLUIDEZ VISUAL — 2026-08-31

Fase de solo frontend, aislada: cero cambios en reglas de negocio, XLSM, ZK,
endpoints, autenticación, importación, exportación o guardado productivo.
Hash del XLSM (`F364A595…A77021`) y del ZK (`67533C0D…67A34`) verificados
idénticos al abrir y al cerrar la fase — no hubo escritura de ningún tipo.

Sistema centralizado en `frontend/src/styles/index.css`, construido sobre
los tokens que ya existían (`--glass-*`, `.glass-surface` de la identidad
"Racionalismo cartesiano contemporáneo") — nunca un segundo lenguaje visual
ni una dependencia nueva de animación (CSS nativo en todo el sistema).
Tokens de duración por escala de superficie (120–320ms), curvas de easing, y
clases reutilizables: `card-surface`, `interactive-card`, `page-enter`,
`section-enter`, `modal-enter`, `drawer-enter`, `dropdown-enter`,
`stagger-in`, `skeleton-loading`, `success/warning/error-feedback`,
`button-loading`, `focus-ring`.

`card-surface` sustituye el Tailwind `rounded-lg border border-[var(--color-
border)] bg-[var(--color-surface)] p-4` que estaba copiado sin variar en 18
archivos (28 apariciones) — reemplazo mecánico verificado archivo por
archivo.

`frontend/src/hooks/useFocusTrap.ts` (nuevo) extrae el hook que ya vivía,
duplicable, dentro de `TechnicalSheetPreview.tsx` (única implementación
previa). Mismo comportamiento exacto; ahora lo comparten
`TechnicalSheetPreview`, el drawer móvil de `AppShell` (antes sin Escape ni
trampa de foco — ahora con un componente `MobileDrawer` propio para que el
hook se monte/desmonte con él) y `ColumnSelectorPanel` (mismo caso).

AG Grid nunca gana blur/transform/animation en el contenedor general
(verificado con una prueba estática, `motionSystem.test.ts`). Las clases de
estado de celda existentes solo ganaron transición de
`background-color`/`box-shadow`. "Resaltado temporal al navegar hacia una
celda" usa la API nativa `api.flashCells()` de AG Grid Community, dentro del
`focusCell` que ya existía — cero reimplementación a mano. La ficha técnica
comercial (`TechnicalSheetDocument`) no se tocó; solo el contenedor del
modal de vista previa y los paneles de revisión externos.

Pruebas: `motionSystem.test.ts` (nuevo, invariantes estáticas del CSS),
`ColumnSelectorPanel.test.tsx` y `ToastProvider.test.tsx` (nuevos),
extensiones a `AppShell.test.tsx`, `StateViews.test.tsx`,
`LoginPage.test.tsx`, `DashboardPage.test.tsx`. Vitest 437/437, lint 0
errores, `tsc -b` limpio, `vite build` exitoso.
`frontend/e2e/general-motion-system.spec.ts` (nuevo, Playwright, SOLO
LECTURA — nunca guarda/importa/comete producción): 44/46 pasaron en
`desktop-1440`+`mobile-390` (2 omitidas a propósito: el selector de columnas
de la grilla no existe en el layout móvil, por diseño previo de la app).
`responsive.spec.ts` preexistente sigue en verde tras el refactor del
drawer. Capturas en `reports/frontend/general-motion-system/` (16 pantallas
mínimas del encargo en desktop-1440/mobile-390, más un chequeo ligero de
Login/Dashboard en los otros 4 anchos del encargo: 1024×768, 768×1024,
430×932, 320×568 -- sin desbordamiento horizontal, con captura propia).

Pendiente, con motivo: `button-loading` solo se conectó a los botones de
mayor riesgo (login, comprobar/guardar de verdad en `CommitPanel`) como
demostración real de punta a punta, no a cada botón de envío de la
aplicación.

Detalle: `docs/GTG_BIDATA_MOTION_SYSTEM.md`.

### CREAR PRODUCTO DESDE ZK CUANDO NO EXISTE EN BD_PRODUCTOS (ADD_FROM_ZK) — 2026-08-29

**Esta fase NO modificó producción.** ZK verificado idéntico al abrir y al
cerrar: `27B68670…871914`. El hash del XLSM sí cambió durante la sesión
(`30A214E4…D4EA9` → `F364A595…A77021`), pero **no por este trabajo**: cadena
reconstruida contra `operations` sin huecos --
`30A214E4…D4EA9` → [`6b427670`, EDIT, JOLARTE, 12:24:40] → `8D179C14…F6DB32`
→ [`f4d7f10b`, HYBRID, JOLARTE, 12:44:15] → `F364A595…A77021` -- dos guardados
reales del usuario por la interfaz normal mientras esta fase corría en
paralelo, ninguno con modo `ADD`. Cero operaciones `ADD_FROM_ZK` en el
historial durante toda la fase: ni un dry-run ni un guardado real. Sin lock
activo sobre el XLSM real (`lock_service.read_lock` devuelve `None`), sin
conciliación pendiente.

Clasificación interna `ADD_FROM_ZK`, terminando SIEMPRE en el mismo pipeline
de ADD (`audit_service.preview_add` → `preview_service` → `safe_save_service`):
no se creó un segundo modo de escritura.

#### Backend

`zk_consulta_service` solo resolvía por CODIGO (Modelo); ganó
`ZKConsultaCache.sku_index` (SKU normalizado → lista de CODIGO de TOTAL_ZK)
para poder entrar también por SKU — extensión del mismo lector, no uno
nuevo. `add_from_zk_service.resolver_identidad_zk(settings, modelo, sku)` es
el único punto de entrada de la resolución (solo lectura): comprueba
BD_PRODUCTOS primero, y solo si falta ahí consulta ZK, con ocho
clasificaciones (`EXISTE_EN_BD`, `SOLO_EN_ZK_COINCIDENCIA_UNICA`,
`NO_EXISTE_EN_BD_NI_ZK`, `MODELO_AMBIGUO_EN_ZK`, `SKU_AMBIGUO_EN_ZK`,
`MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS`, `IDENTIDAD_INCOMPLETA`,
`ZK_NO_DISPONIBLE`) y nunca coincidencias aproximadas. Único endpoint nuevo:
`GET /api/products/zk-identidad`. `search-bulk` ganó un campo opcional `zk`
en las entradas `NO_ENCONTRADO`, sin cambiar su contrato.

#### Frontend

`CreateFromZkPage` (`/productos/nuevo-desde-zk`, carga diferida como
Agregar/Híbrido/Grilla por usar AG Grid): borrador ADD de una fila
prellenado con los 9 campos confiables de ZK (el mismo mapeo que ya
demostró ACTUALIZAR DATA), etiqueta "Nuevo desde ZK", lista de campos
precargados vs. pendientes, `ProductExcelGrid` + "Editar en ficha"
reutilizados sin cambios. Antes de auditar, reconsulta la identidad con el
Modelo/SKU vigentes en la grilla (detecta creación concurrente o cambio de
identidad). `SearchPage` ofrece "Crear desde ZK" tanto en la búsqueda
individual (tras una búsqueda exacta sin resultados) como en la masiva
(badge por fila `NO_ENCONTRADO`).

#### Pruebas

- **Backend:** `test_zk_consulta_service.py` (+2, `sku_index`),
  `test_add_from_zk_service.py` (13, archivo nuevo),
  `test_add_from_zk_api.py` (5, archivo nuevo) — 20/20 verdes.
  `test_api.py` completo (32/32) sigue verde sin cambios: el endpoint nuevo
  es GET y no aparece en ninguna lista blanca de escritura.
- **Frontend:** `SearchPage.test.tsx` (+3), `CreateFromZkPage.test.tsx`
  (4, archivo nuevo) — 21/21 verdes. Vitest completo 418/419 (1 prueba de
  login preexistente, ajena a esta fase, en rojo por flaqueza al correr con
  el resto de la suite y en verde aislada — confirmado antes de tocar nada).
  `tsc -b` limpio, `eslint` 0 errores en los archivos tocados, `vite build`
  correcto (`CreateFromZkPage` sale en su propio chunk diferido, 6,56 kB).

**Hallazgo real durante esta fase, ajeno a ella:** una corrida completa de
`pytest` en un solo proceso (79 archivos) da **62 pruebas en rojo**
(`test_listing_api.py`, `test_pending_filters_api.py`,
`test_reconciliation_api.py`, `test_save_api.py`, `test_status_api.py` --
mayormente `401` donde se esperaba `200`, señal de contaminación de
`fastapi_app.dependency_overrides` entre archivos). **Confirmado que no lo
causa esta fase:** el mismo rango exacto de archivos, corrido SIN
`test_add_from_zk_api.py`/`test_add_from_zk_service.py`, reproduce las
mismas 62 fallas letra por letra (706 passed, 62 failed). Coincide con lo ya
documentado en la fase 2026-08-27 ("seis particiones disjuntas -- no fue una
única corrida"): esta suite ya tenía esa fragilidad antes de esta fase. Cada
archivo nuevo de esta fase, y cada archivo que esta fase pudo haber afectado
(`test_api.py`, `test_zk_consulta_service.py`), se verificó en verde por
separado. No se investigó ni se corrigió la causa raíz -- no está autorizado
en el encargo de esta fase.

Pendiente, con motivo (`docs/ADD_FROM_ZK.md` sección 6): alta múltiple desde
ZK en un solo lote (el borrador es de un producto a la vez, a propósito) y
exportar filas "Solo en ZK" con el exportador existente (reconstruye
productos reales de BD_PRODUCTOS por `workspace_id`; una fila "Solo en ZK"
no lo es).

Detalle: `docs/ADD_FROM_ZK.md`.

---

### EDICIÓN EN FICHA, FONDO DE IMÁGENES Y ACCIONES DE GRILLA — 2026-08-29

**Producción NO fue modificada.** Verificado al abrir la sesión y de nuevo al
cerrarla: mismo hash del XLSM (cadena reconstruida contra `operations`, sin
huecos) y mismo hash de ZK que el registrado por la última operación
completada. El ZK cambió 10 minutos después de esa última operación sin
ningún registro que lo explique (+10.814 B) -- hallazgo comunicado al
usuario antes de continuar, ajeno a esta fase (ninguna de las tres features
lee ZK en su camino de escritura ni depende de VIGENTE en vivo), autorizado
a continuar.

Tres features independientes (edición directa en ficha, procesamiento de
fondo de imágenes, exportar/editar-en-grilla desde cada listado),
deliberadamente sin tocar ACTUALIZAR DATA, las 491 celdas sustantivas, las
14.143 normalizaciones, la plantilla INDD/IDML, fórmulas ni infraestructura.

#### Reutilización, no reconstrucción

La investigación inicial (tres subagentes en paralelo: documentación,
componentes frontend, backend) confirmó que casi toda la infraestructura ya
existía: `ExportPanel`/el endpoint XLSX ya cubrían exportar
seleccionados/todos con límite 500; `useGridEditState` ya tenía
undo/redo/restoreCell/restoreRow; `TechnicalSheetDocument` ya era
presentacional puro. El trabajo real fue extender esas piezas (nunca
reconstruirlas) y cablear más pantallas a ellas.

#### Edición en ficha

Modo "Editar en ficha" explícito, apagado por defecto, solo edita PROPUESTA.
Escribe en el MISMO estado que ya usaban editor/grilla -- cero estado
duplicado, sincronización bidireccional por construcción. Documento
reproducido pixel-idéntico cuando el modo está apagado (capa de edición en
`EditLayer.css`, archivo separado, igual patrón que `ReviewLayer.css`).

Un ajuste de arquitectura real durante la implementación:
`previewProductos` en `EditGridPage`/`HybridPage` era un snapshot congelado
al abrir la ficha (no reaccionaba a ediciones posteriores). Pasó a
reconstruirse en manejadores de evento (`onChangeSummary`, que ya dispara en
cada edición) -- nunca en un efecto ni durante el render, porque
`gridRef.current` es un handle imperativo y el linter de este repo
(`eslint-plugin-react-hooks` v7) rechaza leer un ref durante el render
(`react-hooks/refs`) y llamar `setState` síncronamente dentro de un efecto
(`react-hooks/set-state-in-effect`) -- la misma regla que ya forzó un patrón
equivalente en `AuthContext.tsx`.

#### Fondo de imágenes

Backend sin ninguna librería de imágenes instalada -- se agregó Pillow (única
dependencia nueva, mínima viable: sin ella no hay forma de tocar píxeles).
`classify()`/`process()` puros, verificados contra imágenes sintéticas
(alfa real, fondo uniforme, cuadrícula, complejo) y contra la imagen de
referencia real de `26183.docx` (confirmó transparencia alfa genuina, no
cuadrícula incrustada). Derivados cacheados por hash de contenido en
`PRODUCT_IMAGE_DERIVED_DIR`, nunca en las carpetas de origen. Un derivado
solo llega a la ficha real tras aprobación explícita.

#### Exportar/editar en grilla

`ProductResultActions` (envuelve `ExportPanel`) + "Editar resultados en
grilla" en `ProductsListPage` y `SearchPage` (antes solo `ProductsListPage`
tenía exportación, y ninguna tenía "editar en grilla"). `EditGridPage` con
`?origen=workspace` reutiliza `workspace.resultados` sin repetir la
búsqueda.

#### Pruebas

- **Backend:** 23 pruebas nuevas (`test_image_background.py`): núcleo
  `classify`/`process` + 18 de API (original intacto, derivado fuera de las
  carpetas de origen, reutilización sin reprocesar, invalidación al cambiar
  el original, 404 hasta aprobar, rechazo de decisión desconocida, sin
  exposición de ruta, exige administrador). Lista blanca de POST actualizada
  con los 2 endpoints nuevos; `test_solo_los_post_no_destructivos_conocidos_existen`
  sigue en verde.
- **Frontend:** 412/412 (Vitest, 38 archivos) al cierre de esta fase. 26
  pruebas nuevas de esta fase: `TechnicalSheetPreview` (+8),
  `useGridEditState` (+1), `ProductResultActions` (+4, archivo nuevo),
  `SearchPage` (+4), `ImageBackgroundComparator` (+9, archivo nuevo). El
  resto (386) ya existía al abrir la sesión -- no verificado con una corrida
  completa antes del primer cambio, así que esa cifra no se afirma como el
  conteo exacto previo, solo como diferencia aritmética. `tsc --noEmit`
  limpio, `eslint` sin errores (los 7 avisos `react-refresh` preexistentes
  siguen igual).

Detalle: `docs/TECHNICAL_SHEET_INLINE_EDITING.md`,
`docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md`, `docs/GRID_EXPORT_ACTIONS.md`.

---

### FASE 4 — EXPORTACIÓN XLSX — 2026-08-25

**Producción NO fue modificada.** La única escritura es en la base auxiliar de SQLite.

`POST /api/exports/products/xlsx` genera un `.xlsx` **nuevo** (openpyxl, en memoria) con las 90 columnas `A:CL`, tres hojas (`PRODUCTOS`, `INSTRUCCIONES`, `GTG_METADATA`), tabla con filtros, fila congelada, Modelo/SKU como texto y CI:CL en morado, bloqueadas. `GET /api/exports` da el historial sin el archivo. Ambos bajo `require_admin` + límite de tasa (10 / 5 min).

**El cliente envía QUÉ, nunca los DATOS.** `identificadores` son referencias que el servidor busca en el libro real; un Modelo inexistente es **404 con la lista**, no una exportación parcial. Superar los 500 (`MAX_BULK_SEARCH_ITEMS`, el mismo de la búsqueda masiva) es rechazo explícito con las dos cifras — nunca «las primeras 500 de 7.622».

#### Tres defectos encontrados al probarlo, no leyendo el código

| Qué | Por qué importaba |
|---|---|
| **openpyxl convierte `"=1+1"` en FÓRMULA** (medido: sale `<f>1+1</f>`) | Un Modelo o una descripción que empiece por `=` metería una fórmula en un archivo que no puede llevar ninguna — y `=cmd\|calc` es el vector clásico. Todas las celdas pasan ahora por `_texto()`, que fuerza `data_type="s"`, y `_verificar_paquete()` inspecciona los **bytes** de salida exigiendo cero `<f>` |
| **Se exportaban 93 columnas, tres sin nombre** | `column_map.headers` sale de la fila 1 de la HOJA, cuya dimensión llega hasta **CO**; la tabla `data` termina en CL. `encabezados_de_tabla()` corta por la última columna que `column_mapping` reconoce, no por la letra escrita a mano |
| **La firma no verificaba nunca** | Una celda vacía vuelve de openpyxl como `None`, no `""`: se firmaba `workspace_id: ""` y se leía `None`. Además los enteros volvían como cadenas. El manifiesto es ahora **todo texto**, y `leer_manifiesto()` vive junto a `_hoja_metadata()` para que las dos mitades del viaje no puedan discrepar |

#### Firma y registro

HMAC-SHA256 versionado (`v1:<hex>`), `compare_digest`, secreto **propio** (`EXPORT_SIGNING_SECRET`, no `SESSION_SECRET`: rotar el de sesión cierra sesiones, rotar este solo deja archivos `NO_VERIFICADO`). **La firma no autoriza nada**: la autoridad es la tabla `exports`, y un `export_id` inventado no existe en ella.

`exports` + `export_rows` en SQLite. `DOWNLOADED` **no existe** como estado: el servidor no puede saber si el navegador guardó el archivo, y un estado que se adivina es peor que no tenerlo. Las vencidas se marcan `EXPIRED` al leer el listado, y no se borran.

`export_rows.valores_json` guarda los valores exportados de las columnas **editables no vacías** — la decisión del usuario sobre la tensión §28/§34. Sin ellos la comparación de tres vías no existiría: el valor original no se reconstruye desde una huella ni se lee del archivo, porque el archivo es justo lo que el usuario editó. El archivo generado **no** se guarda en SQLite.

#### Interfaz

Casillas en el listado (tabla y tarjetas de celular) conectadas a la selección del **workspace**, así que sobreviven a abrir un producto y volver. `ExportPanel` con las dos acciones; «todos los encontrados» usa `total_items` del filtro, no los 25 de la página. El límite se comprueba también en el navegador, pero solo para evitar un viaje inútil: la barrera real es del servidor. Un doble clic no genera dos exportaciones.

#### Pruebas

- **Backend: 37/37** en `test_export_xlsx.py`, con Excel/ZK reales en solo lectura y base auxiliar aislada en `tmp_path` (fixture `export_client` nueva). **109/109** en las guardas de esquema y seguridad tras declarar el endpoint en la lista blanca de POST; `test_no_existe_ningun_endpoint_que_reemplace_produccion` sigue en verde.
- **Frontend: 358/358** (10 nuevas en `ExportPanel.test.tsx`). `tsc` limpio, `lint` 0 errores.
- Se **retiró** una prueba de integración de «restaurar celda» que pasaba aislada y fallaba en la corrida completa: dependía de `editCellWithRetry`, cuya inestabilidad en jsdom ya documenta ese archivo, y duplicaba cobertura que `useGridEditState.test.ts` da de forma determinista. Se dejó escrito el motivo en su lugar.

Detalle: `docs/PRODUCT_XLSX_EXPORT.md`, `docs/XLSX_EXPORT_SECURITY.md`.

---

### CONDICIONES DE ACEPTACIÓN DE LA FASE 1 + FASES 2-3 — 2026-08-25

**Producción NO fue modificada.** Todo lo de esta sesión es de solo lectura sobre el XLSM y ZK.

#### Las siete condiciones

| # | Condición | Estado |
|---|---|---|
| 1 | Registrar el SHA-256 completo del XLSM | ✔ «BASE PRODUCTIVA VIGENTE», abajo |
| 2 | Registrar ZK, tamaño, mtime, operaciones, Modelo `SF-AERO 520 BK`, SKU `28028` | ✔ ídem |
| 3 | `B9C843FF…D722C29F` como base productiva vigente en `ESTADO_PROYECTO.md` y `CLAUDE.md` | ✔ |
| 4 | `E48E12A1…` solo como punto histórico | ✔ las 9 referencias restantes son históricas; la fila que decía «hash productivo vigente» está marcada **SUPERADO**; `aplicar_candidata_a_produccion.py` lleva un aviso de «ya ejecutado, inerte» |
| 5 | `test_xlsm_xml_writer_calcchain.py` con fixture XLSM sintética | ✔ **8/8**, y ya no lee `settings.EXCEL_PATH` |
| 6 | No reintroducir fórmulas en producción | ✔ nada de esta fase escribe en el XLSM |
| 7 | No modificar XLSM ni ZK | ✔ hashes idénticos al inicio y al final |

#### Condición 5: dos defectos REALES de producción que salieron al independizar la prueba

La fixture ahora construye el libro que la prueba necesita (`tests/synthetic_workbook.py`: 90 encabezados A:CL, tabla `data`, fórmulas en CJ/CK/CL con un grupo COMPARTIDO maestro+seguidoras, y `calcChain.xml` coherente). Al ejecutarla contra un paquete generado por openpyxl —y no contra el libro real— afloraron dos fallos que llevaban tiempo latentes:

| Defecto | Dónde | Efecto |
|---|---|---|
| Destino OPC **absoluto** (`/xl/worksheets/sheet1.xml`) mal normalizado: se quitaba la barra pero se anteponía `xl/` igual, dando `xl/xl/worksheets/sheet1.xml` | `app/utils/calc_chain.py::_sheet_parts` | `audit()` marcaba **las 60 entradas** como `HOJA_NO_PRESENTE_EN_EL_PAQUETE` → `consistent=False` → `temp_verification` habría **rechazado un guardado legítimo** |
| Declaración XML tratada como obligatoria: `data[data.find(b"?>") + 2:]` con `find` = −1 corta en `data[1:]` y se come el `<` | `app/utils/xlsx_package.py::incompatibilidades_de_forma` | Falso positivo «la raiz debe empezar por `<Relationships`» contra un paquete válido; el escritor **rechazaba su propia salida** |
| Misma clase de error, hermana sin arreglar | `xlsm_xml_writer.py::resolve_table_path_for_sheet` | Devolvía `/xl/tables/table1.xml` con barra inicial: ninguna entrada de un ZIP se llama así |

Los tres son del **lado seguro** (rechazan en vez de corromper), pero los tres habrían bloqueado trabajo legítimo. Ninguno afectaba al libro productivo porque este usa la forma relativa y sí lleva declaración XML. Cada uno tiene ahora su prueba de regresión dedicada.

Efecto colateral: las 8 pruebas de calcChain bajaron de **~40 s a 1,9 s** (ya no copian 2,4 MB por el recurso SMB en cada caso).

#### §50 — Inventario de Git

Rama `master`, `HEAD` `5700c0c`. Sin commits, sin cambio de rama, sin `reset`, sin `stash`, sin descartes.

`.gitignore` ya cubría `.env`, secretos, Excel productivos, SQLite, `backups/`, `temp/`, `logs/`, `locks/`, `reports/`, cachés del dashboard y credenciales. **Un hallazgo:** `24928.pdf` estaba en la raíz sin rastrear **y sin ignorar** — un `git add .` lo habría commiteado, y `24928` es un SKU real del catálogo. Añadido `*.pdf` (ningún PDF estaba versionado, así que el patrón no saca nada del historial). Revisados también `.env.example` y `frontend/.env.production`: sin secretos, sin rutas UNC, sin hostname del tailnet.

Separación de cambios: **7 archivos nuevos** de esta actualización (`pending_flags.py`, `synthetic_workbook.py`, `test_pending_flags.py`, `test_pending_filters_api.py`, `productFilters.ts`, `productFilters.test.ts`, `DASHBOARD_PENDING_FILTERS.md`) más `useRangeSelection.test.ts` y `EXCEL_GRID_ADVANCED_INTERACTIONS.md`; **22 modificados**; y **79 cambios previos sin commitear** de las fases de conciliación, calcChain, vínculos externos y migración global, que esta sesión no tocó.

#### FASE 2 — workspace persistente (lo que faltaba)

`searchWorkspace.ts` ya conservaba texto, tipo, resultados, scroll, producto activo, cambios locales y revisados. Se añadió lo que de verdad faltaba: **`workspaceId`** (para que una exportación futura se pida por referencia y el backend reconstruya el conjunto autorizado, en vez de confiar en la lista que envíe el navegador) y **`seleccion`** (Modelos marcados, que debe sobrevivir a abrir un producto y volver). Esquema `1 → 2`; `SCHEMA_VERSION` pasa a exportarse porque dos pruebas tenían el literal `1` incrustado y se rompieron al subirlo.

**Los filtros, el orden y la agrupación de origen NO se copiaron al store, a propósito:** viven en la URL, que ya da recarga, gesto Atrás y enlace compartible. Duplicarlos habría creado la segunda fuente de verdad que esta misma actualización acaba de eliminar del dashboard.

La **interfaz** de selección (casillas) llega en la FASE 4, junto a los botones de exportación que la consumen: casillas sin exportación serían interfaz muerta.

#### FASE 3 — grilla

Ya existía casi todo el «Nivel 2». Lo añadido: **`Ctrl+A` con alcance explícito** (1ª = filas mostradas × columnas visibles; 2ª = aviso con cuántas filas oculta el filtro y cuántas columnas están ocultas — nunca selecciona lo oculto, porque no debe poderse borrar lo que no se ve), **`Escape`** (sin robárselo al editor de celda), **indicador de rango** con `aria-live`, **clic en encabezado = seleccionar columna** (`columnHeaderClicked`, evento **público de Community**), **«Aplicar valor a selección»** (una sola operación de deshacer; se salta calculadas y Modelo/SKU vacíos) y **«Restaurar celda» / «Restaurar fila»** (la lógica ya existía en `useGridEditState`; solo faltaba interfaz).

**Defecto encontrado al probarlo:** el reseteo del contador de `Ctrl+A` se disparaba con el `keydown` de la propia tecla `Control`, así que la segunda pulsación nunca se detectaba. Los modificadores ya no cuentan como «otra tecla». Solo aparece en un navegador o en una prueba de integración.

**No se reimplementaron** `F2`, `Home`, `End`, `Ctrl+Home`, `Ctrl+End`, `Re Pág` ni `Av Pág`: son navegación nativa de AG Grid Community. Se verifican en Playwright (navegador real), no en Vitest — la propia suite ya documenta que AG Grid necesita eventos de teclado reales y en jsdom esas comprobaciones son inestables.

Sigue sin instalarse Enterprise, sin trial y sin usar ninguna función de pago.

#### Pruebas

- **Frontend Vitest: 349/349.** Nuevas: `useRangeSelection.test.ts` (12), `ProductExcelGrid.test.tsx` (+6), `searchWorkspace.test.ts` (+9), `productFilters.test.ts` (15), `DashboardPage.test.tsx` (+6). `tsc --noEmit` limpio; `lint` 0 errores (7 avisos `react-refresh` preexistentes).
- **Backend:** `test_xlsm_xml_writer_calcchain.py` 8/8, `test_calc_chain.py` + `test_xlsx_package.py` 42/42, `test_xlsm_xml_writer.py` + calcChain 38/38, filtros de pendientes 36/36.
- `LoginFlow.test.tsx` sigue siendo *flaky* (falla en corrida completa, pasa aislado y en la siguiente corrida completa). Documentado desde 2026-08-25; ajeno a estas fases.

Detalle: `docs/DASHBOARD_PENDING_FILTERS.md`, `docs/EXCEL_GRID_ADVANCED_INTERACTIONS.md`.

---

### BASE PRODUCTIVA VIGENTE — registro canónico (2026-08-25)

**Este es el hash de referencia. `E48E12A1…1BC1D7C8` queda como punto HISTÓRICO
posterior a la migración global CJ/CK/CL, y no debe volver a usarse como valor
esperado actual.**

| Concepto | Valor |
|---|---|
| **XLSM · SHA-256** | `B9C843FFA1F39C1E9BD3C5FC38963B4F822CED7D116D30C26F2FFA93D722C29F` |
| XLSM · tamaño | 2.444.717 bytes |
| XLSM · mtime | 2026-08-25 14:06:46 |
| **ZK · SHA-256** | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` |
| ZK · tamaño | 1.734.005 bytes |
| ZK · mtime | 2026-08-22 13:32:57 (sin cambios desde entonces) |
| Disponibilidad | libre — abre con `share=None`; nadie lo tiene abierto sin compartir |
| Operación pendiente | ninguna |
| Conciliación pendiente | ninguna (la única registrada, `1cf135e5…`, quedó `RECONCILED` el 2026-08-24) |
| Bloqueo de mantenimiento | ninguno (`f3317060…` = `MAINTENANCE_RELEASED`) |
| Estructura | 17 entradas ZIP · 1 hoja `BD_PRODUCTOS` · tabla `data` `A1:CL7623` · 90 columnas · 7.622 productos |
| Invariantes | sin `calcChain` · sin `externalLinks` · 0 fórmulas en la hoja · 0 `calculatedColumnFormula` · VBA presente |

#### Las tres operaciones productivas que explican el hash

| # | `operation_id` | Hora | Modo | `source_hash_before` → `source_hash_after` | Tamaño resultante |
|---|---|---|---|---|---|
| 1 | `49f509c37cb24791a35def13788c7798` | 12:58:44 | `GLOBAL_CALCULATED_COLUMNS_MIGRATION` | `17720BEC…2A7299` → `E48E12A1…1BC1D7C8` | 2.444.656 B |
| 2 | `f6206abede8f401688c3247fac5abe9f` | 14:04:45 | `EDIT` | `E48E12A1…1BC1D7C8` → `12F32A2A17DAF8F9BC507CBA7913460B26A72075EC91D2E63EA6BD820834809E` | 2.444.668 B |
| 3 | `a42f9a04c46d47f1b88ce50fb413adb4` | 14:06:36 | `EDIT` | `12F32A2A…0834809E` → **`B9C843FF…D722C29F`** | 2.444.717 B |

Las tres `COMPLETED`, usuario `JOLARTE`, `replacement_performed=1`, `rollback_performed=0`, `error=NULL`.
Cada `source_hash_before` coincide exactamente con el `source_hash_after` de la anterior: la cadena no tiene huecos.

#### El producto editado

| Campo | Valor |
|---|---|
| **Modelo** | `SF-AERO 520 BK` |
| **SKU** | `28028` |
| Fila en `BD_PRODUCTOS` | 7584 |
| Operación 2 · columna `U` (`Valor4`) | `"Liso Brillante"` → `"Burbuja"` |
| Operación 3 · columna `C` (`Descripción Corta`) | `"PORTA EQUIPAJE 176X80X44CM NEGRO BRILLANTE MD-9012"` → `"PORTA EQUIPAJE 176X80X44CM NEGRO BURBUJA MD-9012"` |

Una celda por operación (`celdas_modificadas=1`, `celdas_borradas=0`, `altas=0`, `actualizaciones=1`).

#### Respaldos que sostienen la cadena, verificados por hash

| Respaldo | SHA-256 | Tamaño |
|---|---|---|
| `backups/migracion_cjckcl_20260825_125846/Información de datos técnicos.xlsm` | `17720BEC…2A7299` | 3.624.655 B |
| `backups/Información de datos técnicos_backup_20260825_140447_858607.xlsm` | `E48E12A1…1BC1D7C8` | 2.444.656 B |
| `backups/Información de datos técnicos_backup_20260825_140639_009191.xlsm` | `12F32A2A…0834809E` | 2.444.668 B |

Cualquier estado anterior es recuperable con el mismo mecanismo a la inversa.

---

### FASE 1: FILTROS REALES DEL DASHBOARD Y PENDIENTES POR AGRUPACIÓN — 2026-08-25

**Producción NO fue modificada por esta fase.** Todo lo implementado es de solo lectura: ni un endpoint nuevo escribe en el XLSM, en ZK ni en el pipeline de guardado.

#### Verificación inicial: el hash documentado ya no era el vigente, y estaba bien

Al arrancar la sesión, el XLSM productivo **no coincidía** con `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8`. Se aplicó la regla: detenerse, no restaurar, no tocar código de escritura, y demostrar la causa antes de afirmar nada.

| | Documentado | Real al iniciar |
|---|---|---|
| XLSM | `E48E12A1…1BC1D7C8` · 2.444.656 B | **`B9C843FFA1F39C1E9BD3C5FC38963B4F822CED7D116D30C26F2FFA93D722C29F`** · 2.444.717 B · mtime `14:06:46` |
| ZK | `3AECCC5C…C436776` | `3AECCC5C…C436776` ✔ |

**No había anomalía.** La cadena, reconstruida del historial en SQLite, está completa y cada eslabón encaja:

```
17720BEC…2A7299  (pre-migración, 3.624.655 B, respaldado y verificado)
  └─ 49f509c3  12:58  GLOBAL_CALCULATED_COLUMNS_MIGRATION  → E48E12A1…1BC1D7C8  (2.444.656 B)
      └─ f6206abe  14:04  EDIT  fila 7584 col U (Valor4)     → 12F32A2A…0834809E  (2.444.668 B)
          └─ a42f9a04  14:06  EDIT  fila 7584 col C (Descr.)  → B9C843FF…D722C29F  (2.444.717 B)
```

Dos ediciones ordinarias de `JOLARTE` sobre `SF-AERO 520 BK / 28028`: «Liso Brillante» → «Burbuja» en `Valor4`, y la Descripción Corta en consecuencia. Ambas con el pipeline íntegro (`PREVIEW_CREATED → PREVIEW_VALID → WAITING_FOR_LOCK → LOCK_ACQUIRED → BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN → TEMP_VERIFIED → READY_TO_REPLACE → REPLACED → POST_VALIDATION_PASSED → COMPLETED`). Cada `source_hash_before` == el `source_hash_after` de la anterior; los dos respaldos existen en `backups/` y su hash lo confirma. Cero rollbacks, cero conciliaciones pendientes, ZK intacto, sin temporales residuales de esas operaciones.

**Invariantes del libro, releídos del archivo real:** 17 entradas ZIP · sin `calcChain` · sin `externalLinks` · una sola hoja `BD_PRODUCTOS` · tabla `data` `A1:CL7623` con 90 columnas · **0 fórmulas en la hoja** · **0 `calculatedColumnFormula`** · VBA presente.

**Conclusión, autorizada por el usuario:** lo desfasado era la documentación, no la producción. Se adopta `B9C843FF…D722C29F` como hash vigente. Lección incorporada a `CLAUDE.md`: *el hash productivo cambia con cada guardado normal y no es una constante del proyecto* — el del libro migrado duró 66 minutos. Verificar contra el historial, no contra un documento.

#### El defecto corregido

Las siete filas de «Pendientes por sección» enlazaban a `/productos` **sin parámetro**: pulsar «Pendientes de Medidas: 2.735» abría el catálogo completo. No faltaba maquinaria — `ProductsListPage` ya era dirigida por URL y las tarjetas de Errores/FT.WEB/VIGENTE sí llevaban filtro. Faltaban los predicados en el backend y el parámetro en siete enlaces.

#### Qué se construyó

**`backend/app/services/pending_flags.py`** — catálogo único de 20 banderas y `evaluar()`, función **pura sin E/S** que solo lee lo que ya calcularon `validation_service`, `avance_service` y las columnas CK/CL. La usan **los dos** lados: `dashboard_service` para contar y `listing_service` para filtrar. Por eso la cifra de una tarjeta y el total del listado al pulsarla son el mismo número *por construcción*, no porque una prueba los compare.

- `GET /api/products?pendiente=…` — repetible; **OR** dentro del grupo, **AND** entre grupos. Id desconocido → **422** (`FILTRO_PENDIENTE_DESCONOCIDO`), nunca ignorado en silencio.
- `GET /api/dashboard/filtros` — el catálogo (id, etiqueta, definición, severidad, grupo, alias).
- `GET /api/dashboard/pendientes?agrupacion=marca|familia|subfamilia|linea` — objetivo B, derivado de la misma pasada canónica cacheada (coste de cálculo cero). **No** se metió en `/complete`: 687 grupos de subfamilia × 20 contadores son ~410 KB y desharían la optimización remota de 2026-08-06.
- `DashboardSummary.pendientes` — catálogo completo id→conteo; los siete campos históricos se conservan como **copia**, no como segundo cálculo.
- `ConjuntoDashboard.pendientes_por_grupo` + `_CACHE_VERSION` 4 → **5**. `coherente()` gana el invariante de partición: la suma de una bandera sobre los grupos debe dar la cifra global.
- `frontend/src/utils/productFilters.ts` — único sitio que construye y lee la URL del listado. `PendingRow` **exige** el id del filtro: una fila sin filtro ya no es representable.
- `buildUrl` de `api/client.ts` manda arrays como parámetro repetido (arreglado en el único punto por donde pasan todas las llamadas).
- Chips editables, «Filtro activo», total encontrado, «Quitar todos», «← Volver al dashboard» (con `origen=dashboard`; nunca una URL de retorno externa).

**Guarda deliberada:** los subtipos de Campo/Valor existen como filtro pero llevan `grupo="campo_valor"` y **no** vuelven al dashboard como fila — la unificación de 2026-08-13 los retiró porque contaban dos veces el mismo producto. Hay una prueba dedicada que lo impide.

#### Pruebas

- **Backend: 1.116 aprobadas / 2 omitidas / 0 fallidas.** 36 nuevas (`test_pending_flags.py` 14, `test_pending_filters_api.py` 22).
- **Frontend Vitest: 320/320.** 21 nuevas (`productFilters.test.ts` 15, `DashboardPage.test.tsx` 6). `tsc --noEmit` limpio; `lint` 0 errores (7 avisos `react-refresh` preexistentes).
- **Contra datos reales** (`temp/suite_local/`, 7.622 productos): las 20 banderas cuadran entre resumen, agrupaciones y listado; OR/AND se comportan como se documenta; los cuatro ejes responden.
- Se corrigió `test_sin_diferencia_numerica_con_la_implementacion_anterior` **sin relajarlo**: el oráculo sigue comparando el resumen entero, y el campo nuevo se comprueba aparte contra sus mismas cifras.

#### Hallazgo abierto, ajeno a esta fase

Los **7 errores** de `test_xlsm_xml_writer_calcchain.py` son anteriores a esta fase: su fixture exige que el libro productivo tenga celdas con fórmula, y **la migración del 2026-08-25 lo dejó con cero**. El archivo es del 2026-08-24, escrito contra el libro anterior. Necesita una fixture que sintetice un libro con fórmulas en vez de exigírselo al real. No se arregló aquí para no mezclar dos asuntos.

#### Pendiente de este encargo (fases 2-4, no iniciadas)

Grilla tipo Excel (`Ctrl+A`, `Escape`, indicador de rango, selección de columna por encabezado, «Aplicar valor a selección», restaurar celda/fila), exportación XLSX y reimportación híbrida con comparación a tres vías. Decisión ya tomada para la fase 4: se **guardarán los valores exportados** (solo columnas editables, solo celdas no vacías, con caducidad) — es el único modo de que la comparación a tres vías sea real y de poder mostrar «exportado original» en la auditoría.

Detalle: `docs/DASHBOARD_PENDING_FILTERS.md`.

---

### MIGRACIÓN CJ/CK/CL APLICADA A PRODUCCIÓN — 2026-08-25 12:58 (FASE 2, COMPLETED)

**El libro productivo está migrado.** Autorizado explícitamente por el usuario tras validar la candidata 2 en Microsoft Excel.

| Concepto | Valor |
|---|---|
| `operation_id` | `49f509c37cb24791a35def13788c7798` |
| Estado | **`COMPLETED`** · eventos `MANUAL_VALIDATION_APPROVED → BACKUP_CREATED → REPLACED → POST_VALIDATION_PASSED → COMPLETED` |
| Hash productivo **anterior** | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` (3.624.655 B) |
| **Hash productivo tras esta migración** | `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8` (2.444.656 B) — **SUPERADO el mismo día a las 14:06.** Punto histórico, ya no es el valor esperado: ver «BASE PRODUCTIVA VIGENTE» al inicio |
| ZK | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` — **no se tocó** |
| Respaldo verificado | `backups/migracion_cjckcl_20260825_125846/` — libro completo, hash idéntico al estado anterior |
| Ruta usada | `backend/scripts/aplicar_candidata_a_produccion.py --confirmar CONFIRMAR` |

**Salvaguardas ejecutadas, en orden:** hash del origen == el auditado · hash de la candidata == la validada · sin bloqueos del proyecto · **disponibilidad comprobada en tres puntos** (inicio, antes del temporal, antes del reemplazo) · respaldo verificado por hash *antes* de tocar nada · temporal en el MISMO recurso SMB (para que `os.replace` sea un rename intra-volumen, atómico) · reemplazo · verificación posterior · registro en el historial.

**Verificación posterior, releída desde la red (no de la salida del script):** hash coincide con la candidata · ZIP válido sin entradas corruptas · VBA presente · tabla `data` `A1:CL7623` · **cero fórmulas en la hoja** · **cero vínculos externos y cero huérfanos** · sin referencias colgantes · el backend lee **7.622 productos con los dos índices completos (7.622/7.622)** · sin temporales residuales en el recurso.

**Qué cambió en el libro:** las 22.555 fórmulas de CJ/CK/CL son ahora valores; 2.818 celdas cambiaron de contenido (2.785 `MEJORA_REDACCION`, 15 `MEJORA_REGLA_MAS_ESTRICTA`, 15 `CONSECUENCIA_DEL_NUEVO_AVANCE`, 3 `DATO_DESACTUALIZADO_VS_FUENTE`); desaparecieron los **dos vínculos externos** y las **tres `calculatedColumnFormula`** que reinyectaban la fórmula heredada en cada fila nueva. CI (`Nº ORDEN`), VBA, estilos, `sharedStrings` y el resto de columnas, idénticos.

**Para revertir:** el respaldo es un libro completo y verificado; se restaura con el mismo mecanismo a la inversa (copiar al temporal del recurso SMB y `os.replace`), comprobando después que el hash vuelve a `17720BEC…2A7299`.

**Sigue sin existir endpoint ni botón productivo.** `test_no_existe_ningun_endpoint_que_reemplace_produccion` sigue en verde: la ruta creada es un script de consola que exige la palabra exacta `CONFIRMAR`, no una ruta de la API. La interfaz no ofrece commit productivo.

**Estado del servicio al cerrar:** backend en `127.0.0.1:8000` respondiendo, Tailscale Funnel encendido publicando `https://desktop-qsrknno.tail7a3fb3.ts.net`, ya sirviendo el libro migrado. El Funnel llevaba encendido desde el arranque del equipo (08:12), no lo encendió esta sesión.

---

### CANDIDATA 2 SIN VÍNCULOS EXTERNOS — 2026-08-25 (validación manual APROBADA)

**Producción NO fue modificada.** Hashes idénticos al inicio y al final: XLSM `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299`, ZK `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776`. La operación `8ae16752a9394df2aec88aa5e1c75007` **sigue en `READY_FOR_MANUAL_VALIDATION`**: no se escribió en SQLite. La candidata 1 se conserva íntegra como evidencia.

**Qué pasó.** La candidata 1 pasó todas sus comprobaciones automáticas y **fue rechazada al abrirla en Excel**: «Modificar vínculos → Error: no se ha encontrado el origen», apuntando a una ruta local inexistente que es la UNC del servidor **sin las dos barras iniciales**. La verificación no falló por descuido: medía "cero fórmulas en CJ:CL", y el aviso de Excel no depende de que una celda use el vínculo sino de que el paquete lo **declare**. El vínculo venía **byte a byte del XLSM productivo**; la migración no lo introdujo.

**Auditoría de dependencias externas.** Dos vínculos: `[1]` → `LISTA DE PRECIOS 25-01-27.xlsx` (carpeta de descargas de otro equipo, no existe aquí), usado **solo** por el nombre definido `Tabla1`; `[2]` → `ZK_ORDENAMIENTO.xlsx`, usado en el productivo por 7.559 celdas de CK y, en la candidata 1, **solo** por la `<calculatedColumnFormula>` de la columna `VIGENTE` de `xl/tables/table1.xml`. Barrido de celdas (con `iter_cells`), tablas, nombres definidos, validaciones, formatos condicionales, `Override`s, relaciones y **VBA descomprimido con `oletools`** (10 módulos): sin más usos. El paquete no tiene conexiones, queryTables, dinámicas, dibujos ni gráficos.

**Hallazgo mayor que el aviso.** Las **tres** columnas conservaban su `<calculatedColumnFormula>` en la definición de la tabla — la fórmula que Excel reescribe al agregar una fila. La migración a valores **no era duradera**: la primera fila nueva habría reinyectado la fórmula heredada en CJ/CK/CL y reactivado el `VLOOKUP` al vínculo roto.

**Regla aplicada, sin excepción.** Ambos vínculos se clasificaron `EXTERNAL_LINK_PARTIALLY_REFERENCED`, así que **no se eliminaron directamente**: primero se quitaron sus referencias (las 3 fórmulas de columna calculada y el nombre `Tabla1`), se **volvió a auditar** — `OBSOLETE_AFTER_MIGRATION` — y solo entonces se eliminaron, uno por uno, del índice mayor al menor. `build_package_without_link` solo acepta obsoletos; se **eliminó** el parámetro `permitir_parcial` que ampliaba lo aceptado, y una prueba inspecciona firma y cuerpo para que no vuelva.

**`Tabla1` era obsoleto y seguro:** 0 usos en las 7.622 filas × 90 columnas, 0 en la tabla, 0 en otros nombres, 0 en validaciones y formatos, 0 en VBA, y el backend no usa nombres definidos (resuelve por relación y encabezado). Además ya estaba roto — apunta a un rango de un archivo inexistente — y es local al libro, así que no puede afectar a ZK ni a ningún otro archivo.

**Candidata 2** — `GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_2_SIN_VINCULOS_20260825_085048.xlsm`, 2.444.656 bytes, SHA-256 `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8`. Generada **a partir de la candidata 1**, no repitiendo la migración. 21 entradas → 17: se eliminaron los dos `externalLinkN.xml` y sus `.rels`; se modificaron `workbook.xml`, `workbook.xml.rels`, `[Content_Types].xml` y `table1.xml`. **13 de las 17 entradas comunes son byte a byte idénticas**, incluida `xl/worksheets/sheet1.xml` — es decir CJ/CK/CL/CI y todos los datos son exactamente los ya auditados. Todo por corte de bytes; sin `openpyxl.save()`, sin Excel, sin COM.

**Verificación automática: 48 comprobaciones, 47 en verde y 1 en rojo esperada.** Cero vínculos, cero huérfanos, cero referencias colgantes, forma OPC válida, cero rastros de `ZK_ORDENAMIENTO`/`TOTAL_ZK`/`VLOOKUP`/`[1]`/`[2]`, cero fórmulas en la hoja y cero `calculatedColumnFormula`, tabla `A1:CL7623` con sus 90 columnas, CI y CJ/CK/CL idénticas celda por celda a la candidata 1, `BY4060` correcto, `data_only` True==False, VBA idéntico, y el backend aislado lee 7.622 productos con los dos índices completos. El único `FAIL`, `componentes_protegidos_preservados`, es **esperado**: `temp_verification_service` protege `xl/externalLinks/` a propósito y esa comprobación **no se debilitó** — el script exige que la única diferencia crítica sean exactamente esas partes.

**VALIDACIÓN MANUAL EN EXCEL: APROBADA (2026-08-25).** Sin aviso de reparación, sin ventana «Modificar vínculos», sin solicitud de actualizar vínculos; CJ/CK/CL sin fórmulas, CI intacta, tabla `data` `A1:CL7623`, `BY4060` correcto, filas representativas correctas, VBA presente, sin `#REF!` ni `#N/A`, ninguna función visible afectada. Cerrada sin guardar.

**Código nuevo:** `backend/app/services/external_links_service.py`, `backend/tests/test_external_links_service.py` (**25 pruebas**) y `backend/scripts/generar_candidata_sin_vinculos.py`. No se modificó ningún archivo de producción existente.

**La fase 2 sigue sin implementar** y requiere autorización explícita. Si se autoriza, el paquete a aplicar es el de la **candidata 2**: aplicar el de la 1 dejaría el aviso de vínculos y una migración reversible por la primera fila nueva.

Detalle: `docs/EXTERNAL_LINKS_REMOVAL.md`.

#### Pruebas de esta sesión (2026-08-25)

**Suite completa de backend: 1.087 aprobadas / 0 fallidas / 0 errores / 2 omitidas.** Es la cifra que faltaba desde el checkpoint del 2026-08-24, donde la corrida se canceló sin resumen. Ejecutada contra las copias LOCALES hash-verificadas de `temp/suite_local/` (procedimiento de `PLAN_PRUEBAS.md` §32) y **en 7 lotes secuenciales**: cinco intentos de corridas largas se cortaron solos en este equipo, sin patrón de duración, y por lotes cada resultado queda guardado antes de pasar al siguiente.

**Los 28 fallos y 7 errores de la línea base contra HEAD están resueltos, sin tocar una sola línea de código de producción.** Seis causas raíz, todas de infraestructura de pruebas que se quedó atrás cuando la aplicación avanzó:

1. **Cinco fixtures anteriores a la barrera de dispositivos (2026-08-13) que nunca la declararon** — `history_client`, `ad_client`, `image_client` y los dos logins reales de `test_remote_security`: todo respondía 403. La de imágenes es la más instructiva: funcionaba *por casualidad*, porque `dependency_overrides` es GLOBAL y bastaba con que cualquier archivo anterior del mismo proceso hubiera usado la fixture `client` (que la deja puesta y no la retira). Al ejecutar por lotes ese archivo anterior ya no existía y las 10 pruebas fallaban. Ahora ninguna depende del orden.
2. **Un `NameError` real** en el teardown de `history_client` (`previous_device` nunca se definía), más un `else` que retiraba la dependencia equivocada.
3. **Dos guardas de seguridad con listas desactualizadas** (`test_api.py`). No se aflojaron: `PATCH /api/devices/{id}` se declara como excepción **por ruta y método** (escribe solo en SQLite auxiliar, exige `require_device_admin`), y los 2 POST de migración global se añadieron con su justificación. La garantía dura sigue en otro sitio: `test_no_existe_ningun_endpoint_que_reemplace_produccion`.
4. **Dos guardas que contaban archivos Excel en la raíz** en vez de nombrarlos. Hay 3 desde el 2026-08-19 (`ZK_ORDENAMIENTO_LOCAL_INVALIDO_20260819.xlsx`, evidencia conservada a propósito). Ahora se comparan por NOMBRE contra una lista compartida en `conftest.py`: más estricto, porque detecta un archivo nuevo aunque otro desaparezca.
5. **Una ruta relativa** (`Path("ZK_ORDENAMIENTO.xlsx")`) que hacía depender 4 pruebas del directorio de trabajo: desde la raíz pasaban 29/29, desde `backend/` fallaban 4 con `ERROR_FUENTE`. Ahora es absoluta, derivada de `__file__`.

**Playwright: PARCIAL, con el diagnóstico hecho.** No hay corrida completa; la última se cortó junto con el backend de pruebas. **Verificado en verde:** `dashboard` + `search` + `product-routing` (10 aprobadas, 0 fallos) y `history` aislado. **Falta confirmar:** los 3 specs de `global-migration.spec.ts` y todo el proyecto `mobile-390`.

El síntoma que registraba el checkpoint anterior — «17 specs abortan en `loginFast`» — **no apuntaba a ninguna de sus causas**. Eran seis defectos encadenados, todos preexistentes:

| # | Defecto | Origen |
|---|---|---|
| 1 | `globalSetup`/`globalTeardown` borraban el usuario E2E sin respetar la clave foránea de `devices` | dispositivos, 2026-08-13 |
| 2 | `catch {}` mudo en el teardown, que ocultó el #1 y acumuló **17 dispositivos huérfanos** | ídem |
| 3 | `loginFast` y `login()` hacían login de UN paso, imposible desde 2026-08-13 | ídem |
| 4 | 4 selectores `getByRole('textbox')` sobre un `<input type="search">`, cuyo rol ARIA es `searchbox` | deriva de la UI |
| 5 | 4 clics a un botón «Buscar» que desapareció al pasar la búsqueda a **filtrado en vivo** | fase de mejora de UX |
| 6 | Indicador del dashboard renombrado a «Errores Campo/Valor», y censo `7571` congelado (hoy 7.622) | unificación 2026-08-13 |

Corregidos los seis. El login E2E es ahora de dos pasos —crear la solicitud, aprobarla en la base auxiliar local, repetir el login—, el mismo flujo real que el backend cubre con `login_con_dispositivo_autorizado`; **no se omite autenticación**, y la barrera de dispositivo conserva sus pruebas dedicadas. El censo del dashboard se lee del backend en vez de congelarse, igual que hizo la fixture `total_productos`. Nota para el futuro: el total se renderiza con `toLocaleString('es')`, que hasta 9.999 no pone separador; pasado ese umbral la comparación deberá usar el mismo formato.

**Para retomar Playwright** hace falta: ventana de mantenimiento (bajar el backend de 8000, levantar uno apuntando a `temp/suite_local/`), y ejecutar **spec por spec** por los cortes del entorno. Restaurar con `INICIAR_GTG_BIDATA_REMOTO.cmd`.

**Archivos tocados en esta sesión** — código nuevo: `backend/app/services/external_links_service.py`, `backend/tests/test_external_links_service.py`, `backend/scripts/generar_candidata_sin_vinculos.py`, `frontend/e2e/limpiar-usuario-e2e.ts`. Infraestructura de pruebas corregida: `backend/tests/conftest.py`, `test_actualizar_data_api.py`, `test_api.py`, `test_audit_api.py`, `test_save_api.py`, `test_remote_security.py`, `test_xlsm_xml_writer.py`, `test_products_image_api.py`, `frontend/e2e/{global-setup,global-teardown,helpers,dashboard.spec,search.spec,product-routing.spec}.ts`. **Ningún archivo de producción modificado.**


---

### CHECKPOINT DE CIERRE — 2026-08-24 18:0x (apagado de DESKTOP-QSRKNNO)

Estado congelado para retomar. **Producción NO fue modificada en ninguna parte de esta sesión.**

| Concepto | Valor |
|---|---|
| `operation_id` principal | `8ae16752a9394df2aec88aa5e1c75007` |
| **Estado actual** | **`READY_FOR_MANUAL_VALIDATION`** (inicio `17:31:36`, fin `17:33:00`) |
| Operación secundaria | `a829fba5ed884a1a8baccb6a592d95f3` — `PLAN_CREATED`, corrida `--audit-only`, sin copia. Se conserva como evidencia; no requiere acción. |
| Productos / cambian / sin cambio / bloqueadas | 7.622 / 7.559 / 63 / **0** |
| **Ruta exacta de la copia candidata** | `C:\Users\Intel\Documents\BD_MEJORADA\temp\migracion_cjckcl\GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_173207.xlsm` |
| **SHA-256 de la copia** | `CE92488527EA1FCE1F9BED9BAFFCC1501F3139AA3415951DA15CBC7FB8DBE506` (3.521.341 B, mtime `2026-08-24 17:32:17`) |
| **Hash vigente del XLSM productivo** | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` (3.624.655 B, mtime `2026-08-24 15:22:52` — **anterior a esta sesión**) |
| **Hash vigente de ZK** | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` (1.734.005 B, mtime `2026-08-22 13:32:57`) |

**Producción intacta, verificado por hash al cerrar:** ambos hashes coinciden exactamente con los del inicio de la sesión. Cero reemplazos, cero commits productivos, cero escrituras sobre el XLSM o ZK. La migración productiva de CJ:CL **no se ejecutó** y no existe código capaz de ejecutarla.

**Pruebas FINALIZADAS:**
- Backend, pruebas nuevas de esta fase: **43/43 en verde** (`test_global_migration_service.py` 31 + `test_global_migration_api.py` 12).
- Frontend Vitest, suite completa: **299/299 en verde** (segunda corrida limpia; una corrida previa tuvo 1 fallo *flaky* en `LoginFlow.test.tsx`, ajeno a esta fase — pasa aislado y pasó en la corrida completa siguiente).
- `tsc --noEmit`: limpio. `npm run lint`: **0 errores** (7 advertencias `react-refresh` preexistentes, ninguna en archivos nuevos).
- Validación del backend contra la copia candidata con `Settings` aislada: 7.622 productos, encabezados idénticos al origen, SKU 24928 → `8100B-S/24`, Modelos con `/` resuelven, **CJ/CK/CL leídas == recalculadas en las 7.622 filas**, `data_only` True==False.

**Pruebas PENDIENTES (no ejecutadas o sin resultado):**
- **Suite completa de backend: SIN RESULTADO.** Se lanzó (`pytest -q`) y se **canceló** en este checkpoint tras ~50 min con la salida buffereada, sin llegar a producir el resumen. Queda pendiente reejecutarla y separar regresiones nuevas de los fallos preexistentes documentados contra HEAD (991 aprobadas / 28 fallidas / 7 errores / 2 omitidas). **No se debe afirmar que la suite completa esté verde.**
- **Playwright: 17 specs fallaron, ninguno por una aserción propia.** Todos abortan en `loginFast` (`helpers.ts:54`), que no pudo obtener la sesión compartida de E2E. Se ejecutaron concurrentemente con la suite de pytest; la causa probable es contención o un `globalSetup` que no completó, no la interfaz. Falta diagnosticar y reejecutar en limpio.

**VALIDACIÓN MANUAL EN MICROSOFT EXCEL: PENDIENTE.** Es el paso que desbloquea autorizar la fase 2. Instrucciones y filas concretas a revisar en `docs/GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md`.

**Higiene del entorno al cerrar:**
- Proceso de `pytest` detenido; **ningún proceso `python` en ejecución**.
- **Nada escuchando en los puertos 8000 ni 5173**: los servidores que Playwright levantó (uvicorn + Vite) ya no están. No se detuvo ningún otro servicio.
- **Sin locks activos de esta fase.** `lock_service.read_lock()` sobre el XLSM productivo devuelve `NINGUNO`; `check_blockers()` devuelve vacío. En `locks/` solo queda `1bffa90737e1d12c21c9a28e.stale.20260805_200617_192368.json`, evidencia preexistente del 2026-08-05. Correcto por diseño: `create_candidate` nunca adquiere el lock, porque no reemplaza nada.
- **Tailscale Funnel: APAGADO.** `tailscale funnel status` y `serve status` muestran únicamente `https://desktop-qsrknno.tail7a3fb3.ts.net:5443 → http://localhost:5000`, marcado **`(tailnet only)`** — es un `serve` interno, no Funnel, y apunta al puerto 5000, que **no es GTG.BIDATA** (usa el 8000). No se tocó: pertenece a otro servicio.
- **Evidencias conservadas, nada borrado**: la copia candidata, los dos directorios de reportes (`reports/global_calculated_columns_migration/8ae16752…` con sus 13 archivos y `…/a829fba5…`), manifiestos y el historial en SQLite quedan intactos.

---

**Migración global CJ/CK/CL — 2026-08-24, fase 1 de 2 (no consume número de Etapa).**

Se implementó la conversión de AVANCE, VIGENTE y FT. WEB de fórmula heredada a valor calculado por GTG.BIDATA, para las 7.622 filas, y se generó una **copia candidata verificada**. **Producción no fue modificada:** el hash del XLSM al terminar es idéntico al del inicio (`17720BECB3CC…`), igual que el de ZK (`3AECCC5C5B8F…`). Operación `8ae16752a9394df2aec88aa5e1c75007`, estado final `READY_FOR_MANUAL_VALIDATION`.

**Qué se encontró.** 22.555 fórmulas, **todas dentro de CJ:CL** — cero `<f>` en cualquier otra columna. 262 grupos de fórmula compartida, todos contenidos en una sola columna, ninguno cruzando la frontera del rango, ninguno huérfano. Los **7.622 Modelos resuelven en ZK** (7.422 VIGENTE + 200 DESCONTINUADO): cero no encontrados, cero ambiguos. **Cero filas bloqueadas.** La estructura real del libro es **una sola hoja** (`BD_PRODUCTOS`), no 9 — la migración a hoja única se cerró el 2026-08-07; tabla `data` `A1:CL7623`, 90 columnas, 21 entradas ZIP, `calcChain` ausente.

**Qué cambia y por qué.** 2.818 celdas, ninguna por defecto del sistema: **2.785** de CJ son la misma sustancia con la redacción de la regla aprobada (`"Falta medidas, "` → `"Faltan medidas."`), **15** de CJ son productos que la fórmula legacy daba por completos porque solo miraba `Campo1`/`Valor1` mientras la regla revisa las 31 parejas, **15** de CL son la consecuencia directa de esas 15, y **3** de CK son valores cacheados que quedaron atrás respecto de ZK (`DESCONTINUADO` → `VIGENTE` en `TY817`, `JBA-M829`, `TAT11004`). Hallazgo lateral: **26 celdas de CJ ya eran valor puro pero con el texto legacy** — "ya migrada a valor" no implicaba "ya migrada a la regla nueva".

**La copia candidata.** `GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_173207.xlsm`, 3.521.341 bytes, SHA-256 `CE92488527EA1FCE1F9BED9BAFFCC1501F3139AA3415951DA15CBC7FB8DBE506`, en `temp/migracion_cjckcl/` (carpeta **local**, nunca la productiva). Se escribieron 22.861 celdas en 7.621 filas y se eliminaron las 22.555 fórmulas: el inventario posterior da `formulas_totales: 0` en **toda la hoja**. De las 21 entradas del paquete, **20 quedaron idénticas por CRC32** — solo cambió `xl/worksheets/sheet1.xml`. VBA, sharedStrings, estilos, la tabla, los externalLinks, printerSettings y customXml intactos. Comparación celda por celda contra el origen: **cero diferencias fuera de `CJ2:CL7623`**; `Nº ORDEN` idéntica en las 7.622 filas más el encabezado.

**Verificación.** Automática: `passed=True`, 0 fallos (cero fórmulas en el rango, `calcChain` ausente sin referencias huérfanas, forma OPC válida, `data_only=True` == `data_only=False`, valores iguales al plan fila por fila). Del backend, con `Settings` aislada apuntando a la copia: 7.622 productos, encabezados idénticos al origen, SKU 24928 → `8100B-S/24`, Modelos con `/` resuelven, y **las CJ/CK/CL leídas coinciden con lo que recalculan los servicios en las 7.622 filas**. El dashboard lo confirma desde otro ángulo: en el origen lo almacenado y lo calculado divergen en 15 productos (`ft_web_actual_si` 4.870 vs `ft_web_propuesto_si` 4.855); en la candidata **coinciden exactamente**.

**Defecto real corregido durante el desarrollo:** el inventario de fórmulas atravesaba las celdas autocontenidas — un patrón que salta de `<c …>` al siguiente `<f` no se detiene en una celda `<c r="CJ9" s="10"/>`, que no tiene `</c>`, y atribuía la fórmula de CK9 a CJ. Lo detectó `test_inventario_de_formulas_antes_de_migrar`. Es el mismo tropiezo que ya documentaba `calc_chain.iter_cells`. Corregido recorriendo celda por celda.

**Rendimiento** (libro real sobre SMB): auditoría 9,6 s (15-17 s con ZK en frío), escritura + verificación 66 s. Reportes 7,2 MB, de los cuales 7,0 MB son `audit_rows.json` (una entrada por producto).

**Pendiente: validación manual en Microsoft Excel** — pasos en `docs/GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md`. La fase 2 (aplicar sobre producción) **no está implementada**: no existe endpoint, botón ni script capaz de reemplazar el archivo productivo, y una prueba lo verifica enumerando el esquema OpenAPI. Requiere autorización explícita.

Detalle: `docs/GLOBAL_CALCULATED_COLUMNS_MIGRATION.md`, `docs/GLOBAL_CJ_CK_CL_AUDIT.md`, `docs/EXCEL_EXPORT_IMPORT_FUTURO.md`.

---

**Estabilización previa al Dashboard — 2026-08-19 (no consume número de Etapa).** Fase corta con tres resultados, todos verificados.

**1. Defecto real corregido: la migración `admin` → `JOLARTE` se reejecutaba en cada apertura de la base.** `history_db.connect()` llamaba `migrate_admin_username(conn)` de forma incondicional. El esquema puede reejecutarse así porque es `CREATE TABLE IF NOT EXISTS`, idempotente por construcción; una migración de **datos** no: dejaba de ser un renombrado histórico y se convertía en una regla permanente que nadie decidió — *"en esta base nunca puede existir un usuario `admin`"* —, renombrando en silencio cualquier `admin` creado después. Inofensivo en la base productiva (donde `admin` ya no existe y la migración era no-op), pero rompía cuatro pruebas legítimas. **Corrección: migración versionada y registrada** — tabla `schema_migrations (nombre, aplicada_at)` dentro del propio `SCHEMA`, y `aplicar_migraciones_pendientes(conn)`, que ejecuta cada migración de datos una sola vez y deja constancia. Se conserva su ubicación en `connect()` a propósito: es el único punto por el que pasan todas las aperturas (aplicación, scripts y pruebas), así que ninguna vía de entrada puede saltársela. Se descartó un arranque controlado aparte (habría dejado sin migrar a scripts y CLI) y un framework de migraciones (desproporcionado: el proyecto usa `sqlite3` estándar sin ORM por decisión de la Etapa 5). `migrate_admin_username` conserva lógica y firma intactas. Detalle y tabla de comportamiento en `docs/DEVICE_AUTHORIZATION.md` sección 3.1.

**Segundo defecto real encontrado en el camino:** el limitador de tasa (`app/core/rate_limit.py`) guarda sus contadores en un dict de módulo compartido por todo el proceso de pytest; sin limpiarlo, las pruebas del mismo archivo se acumulaban en el bucket `login:ip:testclient` (20/min) y una prueba tardía recibía `429` por culpa de las anteriores. Corregido con una fixture `autouse` en `conftest.py` que reinicia el limitador antes y después de cada prueba — el mecanismo que `rate_limit.reset_all()` ya documentaba para pruebas y que dos archivos aplicaban a mano. No relaja el límite.

**Validación: 96 pruebas de las cinco áreas afectadas (autenticación, autorización, dispositivos, expiración, revocación, recuperación del principal) en verde, 0 fallos** — las 92 anteriores más 4 nuevas de migración. Las pruebas antiguas que usaban `admin` se actualizaron **solo** donde su simulación de instalación legacy quedó obsoleta (antes bastaba crear el usuario y reabrir; ahora se borra la constancia en `schema_migrations`, que es el estado real de una base anterior a la migración); ninguna aserción se debilitó. Cobertura nueva: instalación legacy, base nueva, instalación ya migrada, idempotencia de la función suelta, conexiones consecutivas, ausencia de duplicados, y conservación de hash/rol/historial. **Prueba de arranque del backend** contra el `.env` real: importa, ejecuta el ciclo de vida completo y responde `200` en `/api/health/live`, `/api/health/ready` y `/api/auth/status`. **Dispositivos intactos** (lectura): 1 principal sin vencimiento, 1 autorizado hasta 2026-08-26, 4 eventos de auditoría, 0 códigos sin consumir.

**2. Auditoría del repositorio Git y línea base versionada.** El primer commit (`b675fee`) contenía solo el corte de la fase de dispositivos — 24 archivos, **insuficientes para reconstruir el proyecto** (el backend no importaba sin `app/__init__.py`, servicios, utils ni `requirements.txt`). Se creó `a9c28d6` con el resto del código fuente real: backend completo con sus 56 archivos de pruebas, frontend completo con e2e y configuración, `scripts/`, los 53 documentos de `docs/`, los `.cmd` de operación y `.env.example`. **Cuatro huecos del `.gitignore` encontrados y cerrados**, que habrían permitido versionar datos productivos con un `git add .`: `data/dashboard_cache_*.json`, todo `reports/**` (la regla anterior solo cubría `reports/*.json` de la raíz, dejando fuera capturas y trazas de la aplicación real), artefactos de herramientas (`.claude/`, `.playwright-mcp/`, informes de Playwright, `desktop.ini`) y los propios Excel. **Decisión revisada:** los dos Excel productivos pasan a estar ignorados; la nota anterior los dejaba deliberadamente sin ignorar, decisión de la Etapa 1, cuando el proyecto era una auditoría de solo lectura sobre archivos locales — desde el despliegue del 2026-08-07 la fuente oficial vive en la red SMB, contiene datos comerciales reales y cambia con cada commit productivo. Verificado que no hay ningún secreto, base SQLite, respaldo, log, token ni dato de dispositivo versionado; `.env` real ignorado y `.env.example` con `SESSION_SECRET` vacío.

**3. Nada de producción se modificó.** `.env` sin cambios (`WRITE_ENABLED` intacto), ningún Excel ni el proyecto VBA tocados, ningún código de recuperación generado. Única escritura en la base auxiliar productiva: la fila de constancia en `schema_migrations`, insertada al abrirla la prueba de arranque — es exactamente el comportamiento previsto de la corrección (una instalación real registra su migración en la primera apertura con el código nuevo) y no cambió ningún usuario, dispositivo ni sesión. Existe respaldo verificado por hash previo a toda esta jornada en `backups/device_auth_bootstrap_20260819/`.

**Cierre de la autorización de dispositivos — 2026-08-19 (continuación de la sesión de reconstrucción, no consume número de Etapa).** Completa el hallazgo de la entrada anterior de este mismo día (ver abajo): con respaldo previo de la base auxiliar verificado por hash (`backups/device_auth_bootstrap_20260819/`), se ejecutó `scripts/recuperar_dispositivo_principal.py --usuario JOLARTE` y el usuario canjeó el código desde su celular. Verificación final (solo lectura): **exactamente un dispositivo principal** (celular, `APROBADO`, `es_principal=1`, sin vencimiento), **un segundo dispositivo autorizado** (computadora, `APROBADO`, vence exactamente 7 días después de su aprobación = `DEVICE_APPROVAL_DAYS`), auditoría completa en `device_events` (`SOLICITADO`→`PRINCIPAL_ASIGNADO` y `SOLICITADO`→`APROBADO`), código de recuperación consumido y no reutilizable. **Validado manualmente por el usuario en producción real, incluido acceso remoto vía Tailscale Funnel**: alta del principal, solicitud desde segundo dispositivo, aprobación desde el celular, acceso posterior correcto. Detalle completo en `docs/DEVICE_AUTHORIZATION.md`.

Pruebas automatizadas acotadas a esta fase (`test_auth_service.py`, `test_auth_api.py`, `test_authorization.py`, `test_device_service.py`, `test_devices_api.py`): **92 ejecutadas, 88 en verde, 4 fallidas — las 42 pruebas dedicadas a dispositivos y todas las de autorización pasaron sin excepción**. Los 4 fallos son ajenos a la lógica de dispositivos: **defecto real encontrado** en `history_db.connect()`, que llama `migrate_admin_username(conn)` en **cada** apertura de conexión (no solo al arrancar la app) — pruebas que crean el usuario legacy `"admin"` en una sesión y hacen login en otra quedan renombradas a `"JOLARTE"` a mitad del flujo. Inofensivo en producción (ya no existe ningún usuario `"admin"` ahí), pero real en la suite de pruebas; no corregido en esta sesión por estar fuera del encargo (cerrar documentación y ejecutar pruebas), queda registrado como hallazgo en `docs/DEVICE_AUTHORIZATION.md` sección 6.

**No se modificó `.env`, `WRITE_ENABLED` permanece en `true` sin cambios de esta sesión, no se tocó ningún Excel ni el proyecto VBA, no se generó ningún código de recuperación adicional.**

**Reconstrucción de contexto y documentación retroactiva — 2026-08-19 (sesión de continuidad, no consume número de Etapa).** El contexto extenso se archivó como `CLAUDE_HISTORICO_20260819.md` por exceder 150k caracteres; esta sesión reconstruyó el avance sin Git (el proyecto nunca tuvo repositorio Git, confirmado desde la auditoría de Etapa 1) a partir de este archivo, el histórico, timestamps de archivos y logs. **Hallazgo principal: una fase completa de autorización de dispositivos (código con fecha 2026-08-13 en sus propios docstrings) quedó implementada, con 42 pruebas dedicadas (`test_device_service.py`/`test_devices_api.py`) y referenciando un `docs/DEVICE_AUTHORIZATION.md` que nunca se creó — sin ningún cierre de sesión en este archivo ni en el histórico.** Documentado ahora en `docs/DEVICE_AUTHORIZATION.md` (creado en esta sesión). Verificación directa (solo lectura) de `data/bd_mejorada_meta.sqlite3`: las tablas `devices`/`device_events`/`device_recovery_codes` están **vacías** — el procedimiento de alta del dispositivo principal (`scripts/recuperar_dispositivo_principal.py`) nunca se ejecutó, así que con el `.env` real (`AUTH_ENABLED=true`) **ningún login puede completarse hoy**, con credenciales correctas o no: todo intento queda `PENDIENTE` sin sesión. Coincide con `logs/backend_remote.log` (2026-08-14), que muestra tráfico real desde IPs externas contra `/api/auth/login` vía Tailscale Funnel terminando en `401`/bloqueo por fuerza bruta. El `.env` real conserva `WRITE_ENABLED=true`/`ALLOW_ORIGINAL_REPLACEMENT=true` apuntando a los archivos productivos por SMB (heredado del despliegue del 2026-08-07, sin cambios de esta sesión). Los procesos registrados en `logs/backend_prod.pid`/`backend_remote.pid` ya no están corriendo. **No se ejecutó `pytest`** en esta sesión: `conftest.py::settings` usa `get_settings()` real (no aislado del `.env` productivo), y el `.pytest_cache/v/cache/lastfailed` de la corrida anterior lista ~65 pruebas fallidas repartidas de forma transversal en casi todos los archivos — patrón compatible con un fallo de colección/fixture (posiblemente por el flujo de login de dos pasos que exige la autorización de dispositivos) más que con 65 regresiones independientes; queda sin confirmar. **No se modificó `.env`, no se ejecutó ningún script de alta/recuperación de dispositivo, no se tocó ningún Excel ni el proyecto VBA.** Siguiente paso seguro pendiente de autorización del usuario: ejecutar `scripts/recuperar_dispositivo_principal.py --usuario JOLARTE` desde el equipo local para dar de alta el dispositivo principal y desbloquear el login.

**Cierre final: ficha técnica corregida + migración del XLSM a una sola hoja — 2026-08-07 (sesión de cierre).**
Identificador de operación: `CIERRE_FINAL_20260807_211140_867f00bf`. **Cifra inicial de pruebas por `--collect-only`: 711** (coincide exactamente con la última documentada). Resultados:

1. **Estado inicial verificado, con una diferencia explicada**: el XLSM productivo no tenía el hash documentado (`7EBA1264…`) sino `F877D0BA…`. **No es una anomalía**: el historial muestra un **segundo commit real** (2026-08-07 20:32, usuario `admin`, `d1608338…`) que encadena correctamente `7EBA1264… → F877D0BA…`, con **1 celda** modificada (`TWS10501`/SKU 22219, `Descripción Corta`, sufijo ` JHORDY`). La cadena `8EF09F3F… → 7EBA1264… → F877D0BA…` es continua, sin huecos ni reconciliaciones pendientes. Ese sufijo de prueba **sigue en producción** (ver Riesgos).
2. **Respaldo final verificado** de los dos Excel productivos en `backups/cierre_final_20260807/` con manifiesto JSON, hash comparado contra el origen y ZIP validado.
3. **Ficha técnica corregida** (defecto reportado por el usuario, con imagen de referencia): SKU pasó de estar cerca del pie a ir **inmediatamente antes de MODELO** en el bloque superior izquierdo, y la descripción pasó del encabezado a ancho completo a la **columna izquierda**. Ese segundo cambio es el que resuelve el problema de fondo: antes, una descripción larga empujaba hacia abajo toda la fila de dos columnas y con ella la imagen. **Verificado en navegador real**: con 320 caracteres (13 líneas) el marco de la imagen se queda en **exactamente** las mismas coordenadas (x=405, y=76) que con 2 líneas; sin truncamiento, sin invasión, sin desplazamiento horizontal, en 1440/1024/768/390 px y con producto sin imagen.
4. **Migración del XLSM a una sola hoja (`BD_PRODUCTOS`)**: servicio nuevo `sheet_migration_service.py`, auditoría de dependencias **sin bloqueantes** (las 8 hojas dependen de BD_PRODUCTOS, pero BD_PRODUCTOS **no depende de ninguna**), copia aislada **APROBADA** en integridad y en función (incluido un **commit real `COMPLETED`** sobre el libro de una sola hoja, que cambia solo `sheet1.xml`, y su rollback exacto). **Ejecución sobre producción PENDIENTE**: al abrir el resultado en Excel aparece un aviso de reparación causado por los módulos de documento VBA huérfanos; se generó la variante `remove_vba=True` y queda pendiente de confirmación del usuario.
5. **Acoplamiento real encontrado por la migración**: `temp_verification_service.EXPECTED_SHEET_COUNT = 9` habría hecho fallar **todos** los commits tras migrar. Sustituido por la invariante correcta: el temporal debe tener la **misma composición de hojas que su origen**.
6. **Prueba E2E obsoleta encontrada y corregida**: `edit-audit-dryrun.spec.ts` seguía afirmando que existía el botón `GUARDAR EN EXCEL — PRÓXIMAMENTE`, que la sesión anterior **eliminó** al conectar el panel de guardado real — es decir, la prueba documentaba el defecto ya corregido.
7. **Hallazgo operativo nuevo**: la suite **E2E** debe ejecutarse contra un Excel **local**, igual que pytest. Contra el archivo productivo por SMB, 3 specs fallan por timeout (15 s) en pasos que tardan 1,5–2,6 s en local. Confirmado apuntando el backend a la copia local hash-idéntica: 0 fallos.

8. **DEFECTO DE PRODUCCIÓN encontrado (el hallazgo más importante):** al abrir el libro migrado, el aviso de Excel no hablaba del VBA sino de una **fórmula compartida de `sheet1.xml`** — que esta migración copia byte a byte. Investigado: el XLSM **local** (nunca escrito por la app) tiene **0 seguidoras huérfanas**; el **productivo**, tras 2 commits, tiene **2 grupos / 122 celdas**. Los commits reescribieron `CJ2`/`CL2`, que eran las **maestras** de `CJ2:CJ65` y `CL2:CL65`, sin reparar el grupo. Corregido en prevención (`_set_cell_global` disuelve el grupo antes de reescribir una maestra) y en curación (`heal_orphan_shared_formulas`, explícita y apagada por defecto). **Segundo defecto latente** encontrado al implementarlo: `worksheet_xml.parse_cell_raw` no leía un `<v>` **con atributos** (`<v xml:space="preserve">`) y devolvía `None` — afectaba a toda lectura del escritor. **El archivo productivo sigue con los 2 grupos rotos**: sanearlo requiere autorización.

**Validación:** backend **741 recolectadas / 741 en verde / 0 fallos** (711 + 30 nuevas), en 4 lotes contra copias locales. Frontend **236/236 Vitest** (221 + 15), lint 0 errores (7 advertencias preexistentes), typecheck limpio, build con PWA reproducible. **E2E 68 passed / 0 failed / 8 skipped** por diseño. El flake histórico de retención **no apareció** (fue corregido en la sesión anterior). Dry-run ejecutado desde la interfaz real con `WRITE_ENABLED=true` → `REPLACE_DISABLED`, «Original modificado: NO». Hashes de producción y legacy idénticos al inicio y al cierre. Detalle completo en `docs/MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md` y en CLAUDE.md, sección del mismo nombre.

**Cierre operativo de producción — 2026-08-07 (sesión posterior al despliegue).** Sesión de cierre y verificación independiente del despliegue productivo ejecutado esa misma mañana. **Cifra real de pruebas al inicio, por `--collect-only`: 696** (no 601, referencia desactualizada del encargo). Tres resultados: (1) **defecto real corregido** — `/api/save/dry-run` exigía `WRITE_ENABLED=false`, candado heredado de la Etapa 5, así que al habilitarse la escritura el dry-run quedó **inutilizable justo cuando más se necesita** (ensayar antes de confirmar); se retiró ese bloqueo, se añadió la comprobación que faltaba (destino ≠ LEGACY) y 6 pruebas de regresión, 18/18 en verde. (2) **Primer commit productivo verificado de forma independiente**: de 50 entradas ZIP solo cambió `xl/worksheets/sheet1.xml`, VBA byte a byte idéntico, y el diff celda a celda sobre 284.743 celdas dio **exactamente las 8 celdas registradas**, con Modelo/Sku/Nº ORDEN idénticos; backup válido con hash = `source_hash_before` (reversible), preview consumido, 0 reconciliaciones pendientes, legacy intacto. Confirmación aritmética: ACTUALIZAR DATA reporta hoy 14.159 celdas con cambio = 14.167 − 8. (3) **Sección 16 implementada** (`source_publication_service` + CLI + `.cmd` + 10 pruebas), con un hallazgo de negocio que el encargo no anticipaba: **divergencia administrada** — el XLSM productivo ya no es una copia del local, así que publicar el local encima revertiría los commits; el servicio lo detecta vía historial y **bloquea entregando auditoría** en vez de inventar una regla de fusión. Además se corrigieron otros tres defectos reales: (4) las fixtures `isolated_settings` de `test_safe_save_service`/`test_multiclient_scenarios` no eran independientes del despliegue (heredaban `ENFORCE_PRODUCTION_PATH_GUARD=true` del `.env` real, así que la barrera rechazaba —correctamente— sus copias en `tmp_path`); (5) el «flake histórico de retención» **no era un flake**: `_make_backup` daba el mismo `age_days` a los cuatro respaldos y la granularidad de ~15,6 ms de `time.time()` en Windows les asignaba el mismo mtime, de modo que el sort estable dejaba `fallido_*` como «más reciente» — falla 5/5 en aislamiento y solo aprobaba si el reloj alcanzaba a avanzar (por eso pasaba bajo carga); corregido con edades distintas, ahora 8/8; (6) la interfaz se contradecía: `DryRunPanel` mostraba «GUARDAR EN EXCEL — PRÓXIMAMENTE / la escritura real permanece deshabilitada» mientras la cabecera anunciaba «ESCRITURA REAL HABILITADA» — se sustituyó el bloque muerto por el `CommitPanel` real, que ya existía. **Validación: 711 pruebas de backend recolectadas y 711 en verde (0 fallos)**, 221/221 Vitest, lint/typecheck/build limpios, dos dry-run reales ejecutados desde la interfaz (posibles solo gracias a la corrección 1), y validación remota completa por Tailscale Funnel (certificado, cabeceras, HSTS, cookie `Secure`, móvil 390 px), con Funnel apagado al cerrar. **El commit por interfaz no llegó a ejecutarse**: el paso de confirmación (`escribir GUARDAR`) fue bloqueado por el clasificador de seguridad del asistente y no se buscó ningún rodeo, así que producción conserva un único commit real, el ya verificado. Detalle completo en CLAUDE.md sección "Cierre operativo de producción" y `docs/ACTUALIZACION_FUENTES_PRODUCTIVAS.md`.

**ACTUALIZAR DATA + primer despliegue productivo — 2026-08-07 (sesión anterior del mismo día).** Función nueva `ACTUALIZAR DATA` (`/actualizar-data`) que automatiza el procedimiento manual de pegar Modelos en `ZK_ORDENAMIENTO.xlsx!CONSULTA` y copiar de vuelta nueve campos. La inspección de fuentes disparó la **regla de detención** del encargo (diferencias que cambian la regla de negocio: `187` numérico en BD_PRODUCTOS vs `'0187'` texto en ZK, 14.155 celdas afectadas); se entregó la auditoría, el usuario resolvió las tres decisiones (comparación **textual estricta**, ORDEN vacío → espacio literal, un vacío de ZK nunca borra) y eso desbloqueó la implementación. **La lógica real de CONSULTA se reprodujo y validó contra sus valores cacheados con 0 discrepancias en los 9 campos**, revelando tres cosas que el encargo no anticipaba: CONSULTA usa DOS tablas fuente (TOTAL_ZK y SISTEMAS), L.NEGOCIO se lee de la columna llamada `MAQUINARIA`, y ORDEN devuelve un espacio literal. **No se creó un segundo pipeline de escritura**: ACTUALIZAR DATA solo genera filas para el modo EDIT existente. **696 pruebas de backend recolectadas** (601 previas + 91 de ACTUALIZAR DATA + 4 del despliegue) **y 218 de frontend** (209 + 9 del panel de guardado real), lint/typecheck/build limpios. Ciclo de escritura real verificado sobre copia aislada (solo `sheet1.xml` cambia, VBA byte a byte, Modelo y Nº ORDEN intactos, rollback verificado). **Despliegue productivo**: los dos archivos oficiales incorporados a `\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\`, `.env` apuntando a la red con `ENFORCE_PRODUCTION_PATH_GUARD=true`, precheck en `PRODUCCION_CON_ARCHIVO_INCORPORADO`, dry-run productivo en verde, legacy intacto y rechazado por la barrera. `POST /api/save/commit` quedó conectado al pipeline real pero **sigue protegido por el doble candado de configuración**. Detalle completo en CLAUDE.md sección "ACTUALIZAR DATA + primer despliegue productivo", `docs/ACTUALIZAR_DATA.md` y `docs/ACTUALIZAR_DATA_AUDITORIA_FUENTES.md`.

Fase de endurecimiento previo a producción SMB — COMPLETADA (2026-08-06, no consume número de Etapa). Preparación completa del despliegue productivo sin activarlo: ubicación definitiva confirmada (`\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\Información de datos técnicos.xlsm`, archivo nuevo, nunca el legacy fuera de esa carpeta, en uso activo real por SAFARI). Construido: barrera centralizada de rutas (`production_path_guard.py`, con interruptor explícito `ENFORCE_PRODUCTION_PATH_GUARD` tras encontrar que activarla solo por la presencia de `PRODUCTION_ROOT` habría bloqueado la app real), auditoría de cachés (2 defectos reales corregidos: `dashboard_service`/`image_service`, mismo patrón que `excel_reader`), modelo de estados ante fallos SMB inciertos (`UNCERTAIN_REQUIRES_RECONCILIATION`/`BLOCKED_PENDING_RECONCILIATION`/`RECONCILED`, con un bug real de consulta encontrado y corregido durante su propia prueba), precheck productivo (`production_readiness_service.py`, endpoint, CLI, script `.cmd`), runbook de 8 etapas (`docs/PRIMER_DESPLIEGUE_PRODUCCION.md`) y plan de convivencia con el legacy (`docs/CONVIVENCIA_LEGACY_Y_GTG_BIDATA.md`). 37 pruebas nuevas enumeradas, 588 pruebas de backend recolectadas (587 en verde, 1 flake preexistente). **No se copió ningún XLSM nuevo, no se habilitó escritura, no se modificó el `.env` real, no se inició Funnel.** Detalle completo en CLAUDE.md sección "Fase de endurecimiento previo a producción SMB".

Primera prueba controlada sobre SMB con copia descartable — COMPLETADA (2026-08-06, no consume número de Etapa). Primer acceso autorizado de este proyecto a `\\192.168.2.30\Productos SAFARI - Informacion\`, exclusivamente para una copia descartable claramente identificada (`PRUEBA_DESCARTABLE_NO_USAR_...`). **Hallazgo crítico**: la carpeta `BD_MEJORADA` no existía (el archivo real vive directamente en la carpeta padre, modificado recientemente por uso activo del equipo SAFARI) -- sesión detenida y consultada al usuario, quien autorizó crear `BD_MEJORADA` como carpeta nueva. Ciclo completo de guardado real sobre la copia (Modelo `241208`/`Observaciones`), fidelidad ZIP/XML idéntica al comportamiento local, `os.replace()` confirmado atómico sobre SMB (y correctamente rechazado con archivo abierto), 5 pruebas negativas + restauración real, todas en verde. **Defecto real de producción encontrado y corregido**: `excel_reader.py` tenía un único slot de caché global (no indexado por ruta, a diferencia de `vigente_service.py` desde la Etapa 5) -- corregido con el mismo patrón, más una prueba de regresión nueva. 552/552 pruebas de backend en verde (551 + 1 nueva legítima). Archivo definitivo de red y ambos Excel locales verificados intactos. `BD_MEJORADA` quedó creada pero vacía. Detalle completo en CLAUDE.md sección "Primera prueba controlada sobre SMB con copia descartable".

Primer ciclo completo de escritura y recuperación sobre copia local aislada — COMPLETADA (2026-08-06, no consume número de Etapa). Primera ejecución real (no solo fixtures pequeñas) del pipeline de guardado seguro completo (`safe_save_service.execute`) sobre una copia local íntegra de "Información de datos técnicos.xlsm" — Modelo real `241208`, campo `Observaciones`. Ciclo feliz con reemplazo real + verificación de fidelidad ZIP/XML (solo `xl/worksheets/sheet1.xml` cambió, VBA/gráficos/vínculos/tabla idénticos) + 5 pruebas negativas (fallo pre-reemplazo, rollback post-reemplazo, lock concurrente, preview vencido/inexistente/consumido, doble candado) + restauración real desde backup verificada por hash. 231 pruebas dirigidas + 551 pruebas de la suite completa, **todas en verde (0 fallos)**. `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` nunca se activaron en el `.env` real (solo en objetos `Settings` en memoria). Copia de prueba (138 MB) eliminada al cierre; evidencia completa (hashes, transiciones, valores) documentada en CLAUDE.md sección "Primer ciclo completo de escritura y recuperación sobre copia local aislada". **No constituye autorización para escribir sobre el archivo de producción ni sobre la red.**

Validación remota vía Tailscale Funnel del nuevo diseño — COMPLETADA (2026-08-06, no consume número de Etapa). Sesión de validación pura (sin desarrollo funcional) de la identidad visual "Racionalismo cartesiano contemporáneo" probada de punta a punta contra la URL HTTPS pública real de Tailscale Funnel: login/dashboard/sidebar/drawer/404/ayuda/estado técnico verificados visualmente en escritorio 1440px y móvil 390px, ficha técnica confirmada sin contaminación con un producto real, headers de seguridad/TLS/cookie `Secure` verificados por `curl`/`openssl`, 73 pruebas de backend dirigidas + 4 pruebas Playwright remotas en verde. Un defecto real pequeño encontrado y corregido en `ESTADO_GTG_BIDATA_REMOTO.cmd`/`DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` (crash de codificación al mostrar el log remoto). Diferencia de conteo de pruebas backend (549 documentado vs. 551 real) investigada y explicada como error de documentación previo a esta sesión, no una regresión. Funnel desactivado y backend remoto detenido al cierre, verificado independientemente. Detalle completo en CLAUDE.md sección "Validación remota vía Tailscale Funnel del nuevo diseño".

Identidad visual "Racionalismo cartesiano contemporáneo" — COMPLETADA (2026-08-06, no consume número de Etapa). Renovación de paleta/tipografía/logotipo de GTG.BIDATA sobre la misma arquitectura de tokens CSS ya existente (ningún componente cambió de código, solo el valor de los tokens); nuevo monograma original (`frontend/src/components/brand/Logo.tsx`) reemplaza el favicon/iconos PWA que en realidad eran artefactos de plantilla sin relación con el proyecto. Ficha técnica comercial y AG Grid verificados sin contaminar. Detalle completo, paleta exacta, y resultados de pruebas en CLAUDE.md sección "Identidad visual 'Racionalismo cartesiano contemporáneo'" y `docs/GTG_BIDATA_VISUAL_SYSTEM.md`. **Escritura real sobre el XLSM original sigue DESHABILITADA por configuración** (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `POST /api/save/commit` siempre `401`/`503` según sesión) -- sin cambios en esta fase.

**Fase PWA / producción local de un solo origen — COMPLETADA (2026-08-05, no consume número de Etapa).** BD_MEJORADA es ahora una PWA instalable (manifest, service worker `NetworkOnly` para `/api/*`, actualización controlada) y puede operar como producción local de un solo origen (FastAPI sirve el frontend compilado bajo `http://127.0.0.1:8000`, mismo puerto que la API). Scripts `.cmd` nuevos, sin PowerShell. Ver sección "FASE PWA / ORIGEN ÚNICO" más abajo para el detalle completo.

Etapa 9 (histórica): vista previa de ficha técnica — COMPLETADA. Ver sección "ETAPA 9" más abajo para el detalle completo.

Etapa 8 (histórica): experiencia de edición tipo Excel Nivel 2 (grilla multi-fila, AG Grid Community) — COMPLETADA. Ver sección "ETAPA 8" más abajo para el detalle completo.

**Nota sobre el administrador real:** sigue existiendo desde la Etapa 7 (creado el 2026-08-05), no se tocó en esta etapa.

Etapa 7 (histórica): creación segura del administrador real, validación local de la interfaz y preparación operativa — COMPLETADA. CLI de administrador ampliado, scripts operativos de PowerShell nuevos, validación end-to-end real con administrador de fixture desechable. Ver sección "ETAPA 7" más abajo para el detalle completo.

**Nota sobre la numeración:** la sesión del 2026-08-05 descrita en "EVALUACIÓN 2026-08-05" (al final de este archivo) es un ejercicio de análisis/documentación de decisión (publicación remota, PWA, experiencia tipo Excel, identidad visual) — **no implementó nada, no modificó código, y no consume ni define el número oficial de "Etapa 8"** (instrucción explícita del usuario: no alterar la numeración oficial vigente sin más indicación). La Etapa 8 real queda pendiente de que el usuario decida su alcance a partir de las decisiones listadas en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 12.

### Etapa 1 (histórico, ver detalle completo abajo)

Etapa 1 de 8 (según orden de ejecución definido por el usuario): **inspección, auditoría y documentación**. Sin desarrollo de interfaz, sin escritura sobre los Excel.

## Objetivo de la etapa

Comprender y documentar completamente la lógica existente en `Información de datos técnicos.xlsm` y `ZK_ORDENAMIENTO.xlsx` antes de escribir una sola línea de la aplicación futura.

## Tareas completadas

1. Confirmación de ruta de trabajo e inspección recursiva de la carpeta (sin repo Git previo, sin archivos `~$`, solo los 2 Excel en la raíz).
2. Cálculo de hash SHA-256, tamaño y fecha de modificación de ambos Excel (inicial y final — coinciden exactamente, ver sección "Resultado de hashes").
3. Verificación de que ninguno de los dos Excel estaba bloqueado por otro proceso.
4. Creación de estructura de carpetas: `backend/, frontend/, backups/, logs/, temp/, docs/, scripts/, reports/`.
5. Creación de 3 scripts de auditoría de solo lectura (`scripts/audit_workbook.py`, `scripts/audit_bd_productos.py`, `scripts/audit_zk_vigente.py`), ninguno llama `.save()`.
6. Auditoría completa del libro principal: 9 hojas reales (incluye `Hoja1`, no anticipada), VBA presente (37,376 bytes), 2 vínculos externos (uno roto/obsoleto, uno activo hacia ZK con ruta cacheada no-UNC).
7. Auditoría completa de BD_PRODUCTOS: 93 columnas (90 de tabla `data` + 3 vacías fuera de tabla), 7,571 filas de datos, 0 duplicados Modelo/SKU, 26 errores Campo-sin-Valor, 1 error Valor-sin-Campo, 0 huecos intermedios, fórmulas de AVANCE/VIGENTE/FT.WEB extraídas y documentadas con su lógica real.
8. Auditoría de ZK_ORDENAMIENTO.xlsx: 3 hojas (CONSULTA, SISTEMAS, TOTAL_ZK), 0 CODIGO duplicados en TOTAL_ZK, 100% de cobertura de Modelos de BD_PRODUCTOS.
9. Auditoría de las 6 hojas auxiliares restantes (LOG_GESTION, FILTRO_PK, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, COMPLETITUD, INSTRUCCIONES_DASH) y de la hoja no anticipada (Hoja1).
10. Redacción de mapa de dependencias con diagrama Mermaid y orden de migración recomendado.
11. Redacción de 9 documentos: `CLAUDE.md`, `README.md`, `ESTADO_PROYECTO.md` (este archivo), `docs/AUDITORIA_EXCEL.md`, `docs/REGLAS_NEGOCIO.md`, `docs/ARQUITECTURA_PROPUESTA.md`, `docs/PLAN_PRUEBAS.md`, `docs/DICCIONARIO_DATOS.md`, `docs/MAPA_DEPENDENCIAS.md`.
12. Creación de `.env.example` (sin credenciales reales) y `.gitignore` (con `.env` ignorado, `.env.example` NO ignorado, Excel de la raíz explícitamente NO ignorados con justificación documentada).
13. Verificación final: hashes y tamaños recalculados, coinciden exactamente con los iniciales.
14. Resolución de 3 preguntas pendientes con el usuario (Nº ORDEN=máximo+1, autorización de `oletools`, FT.WEB sin cambios) y actualización de todos los documentos afectados (`CLAUDE.md`, `docs/AUDITORIA_EXCEL.md`, `docs/REGLAS_NEGOCIO.md`, `docs/MAPA_DEPENDENCIAS.md`, `README.md`, este archivo).
15. Instalación de `oletools` 0.60.2 (única dependencia nueva, autorizada, análisis estático de solo lectura) e inspección completa del proyecto VBA: 10 módulos (8 vacíos, `ThisWorkbook` sin auto-ejecución), 2 macros benignas (`FiltrarMasivo`, `FiltrarMasivoExacto`) que confirmaron la función real de `FILTRO_PK`.

## Tareas pendientes

- ~~Confirmar con el usuario las reglas marcadas `PENDIENTE DE CONFIRMACIÓN`~~ — **3 de 5 preguntas resueltas el 2026-08-04** (ver "Preguntas pendientes" más abajo, ahora "Preguntas resueltas").
- ~~Inspección segura del contenido interno del proyecto VBA~~ — **completada el 2026-08-04** con `oletools` (autorizado por el usuario). Resultado: 10 módulos, 8 vacíos, 2 macros benignas de filtrado. Ver `docs/AUDITORIA_EXCEL.md` sección 3.
- Cruce final "FT.WEB=SI ∩ errores Campo/Valor en Campo2..31" (datos base ya extraídos, cálculo final no ejecutado en esta pasada) — ya no es bloqueante para decisiones de negocio (FT.WEB se mantiene sin cambios), pero sigue pendiente como dato informativo.
- ~~Confirmar función real de `FILTRO_PK`~~ — **resuelta** por inspección VBA: es el criterio de las macros de filtrado (prototipo de "Editar productos"). Función de la columna `ORDEN` (J) **sigue pendiente**.
- Decidir con el usuario si `Hoja1` y/o `FILTRO_PK` (ya con función conocida) se conservan, se migran o se descartan en la limpieza final del Excel.
- Iniciar Fase 2 real de desarrollo (backend de solo lectura) — no iniciada, según alcance de esta etapa.
- Prueba de round-trip de preservación de VBA (`docs/PLAN_PRUEBAS.md` sección 4) — bloqueante antes de implementar cualquier escritura real, no ejecutada todavía.

## Hallazgos principales

- **9 hojas reales**, no 8 (hallazgo `Hoja1`, no documentada por el usuario).
- **0 duplicados** de Modelo, SKU o combinación Modelo+SKU en 7,571 productos.
- **AVANCE actual solo cubre el primer par Campo/Valor** de 31 — 26+1 errores existentes hoy son invisibles para AVANCE y para FT.WEB en AUTOPARTES/MAQUINARIA.
- **VIGENTE funciona correctamente hoy** (100% de cobertura, 0 duplicados en TOTAL_ZK), pero la **ruta externa cacheada no es UNC** y no coincide con la ruta de producción futura — requiere reconfiguración explícita al migrar.
- **FT.WEB no considera VIGENTE** — es posible tener un producto descontinuado marcado apto para la web. **Decisión del usuario: se mantiene así, sin cambios.**
- **COMPLETITUD usa un rango fijo** (`$D$2:$D$7542`) más corto que los datos reales de AUX_DASHBOARD (hasta fila 7,580) — indicador potencialmente desactualizado.
- **Vínculo externo roto** hacia un archivo de Descargas de otro equipo (remanente histórico, no usado activamente).
- **Nº ORDEN** es 100% numérico, sin duplicados, secuencia casi continua 1–7,579 (solo 8 huecos), sin fórmula — comportamiento compatible con un ID autoincremental histórico. **Confirmado por el usuario: la regla futura es máximo+1.**
- **VBA inspeccionado y confirmado benigno**: 10 módulos (8 vacíos), sin auto-ejecución, 2 macros de filtrado (`FiltrarMasivo`/`FiltrarMasivoExacto`) que **confirman la función real de FILTRO_PK** — es el criterio de un filtro manual sobre BD_PRODUCTOS, prototipo de la futura función "Editar productos".

## Métricas clave

| Métrica | Valor |
|---|---|
| Hojas en el libro principal | 9 |
| Filas de datos en BD_PRODUCTOS | 7,571 |
| Columnas en BD_PRODUCTOS | 93 (90 de tabla + 3 vacías) |
| Fórmulas totales en BD_PRODUCTOS | 22,713 |
| Fórmulas totales en AUX_DASHBOARD | 189,475 |
| Duplicados Modelo/SKU/Modelo+SKU | 0 / 0 / 0 |
| Errores Campo-sin-Valor | 26 |
| Errores Valor-sin-Campo | 1 |
| Huecos intermedios detectados | 0 |
| Productos sin ninguna especificación completa | 11 |
| Filas en TOTAL_ZK (ZK_ORDENAMIENTO.xlsx) | 18,013 |
| CODIGO duplicados en TOTAL_ZK | 0 |
| Cobertura Modelo→TOTAL_ZK | 100% |

## Archivos creados

Ver sección 25 del reporte final de esta sesión (mensaje de cierre) para el listado completo con rutas.

## Archivos modificados

Ninguno de los archivos preexistentes (los dos Excel) fue modificado. Esta es la primera ejecución sobre esta carpeta.

## Scripts creados

`scripts/audit_workbook.py`, `scripts/audit_bd_productos.py`, `scripts/audit_zk_vigente.py` — los tres de solo lectura, sin llamadas a `.save()`.

## Pruebas ejecutadas

Ninguna prueba automatizada (unitaria) todavía — no hay código de aplicación que probar en esta etapa. Sí se ejecutaron verificaciones manuales: comprobación de bloqueo de archivo antes de leer, recálculo de hashes antes/después, y comparación de resultados de auditoría entre hojas para detectar inconsistencias cruzadas (ej. AVANCE vs errores Campo/Valor).

## Resultado de hashes

| Archivo | Hash inicial | Hash final | Coincide |
|---|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | **SÍ** |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | **SÍ** |

Tamaños: XLSM 6,750,582 bytes (sin cambio). ZK 2,151,119 bytes (sin cambio). Ambos archivos permanecieron **bit a bit idénticos** durante toda la auditoría.

## Bloqueos

Ninguno que impida continuar. Las únicas limitaciones son de alcance (inspección VBA profunda, cruces adicionales) documentadas como pendientes, no bloqueos técnicos.

## Preguntas resueltas (2026-08-04)

1. **¿Nº ORDEN debe asignarse como máximo+1 al agregar productos nuevos?** → **SÍ.** Confirmado. Ver `docs/REGLAS_NEGOCIO.md` sección 1.
2. **¿Se autoriza instalar `oletools` para inspeccionar el VBA?** → **SÍ.** Instalado y ejecutado en esta misma sesión. Resultado: 10 módulos, 8 vacíos, 2 macros de filtrado benignas (`FiltrarMasivo`, `FiltrarMasivoExacto`), sin llamadas peligrosas. Ver `docs/AUDITORIA_EXCEL.md` sección 3.
3. **¿FT.WEB debe considerar VIGENTE (forzar NO si DESCONTINUADO)?** → **NO, se mantiene la fórmula actual sin cambios.** Confirmado. Ver `docs/REGLAS_NEGOCIO.md` sección 1.

Como consecuencia directa de resolver la pregunta 2, también quedó resuelta sin necesidad de preguntar: **la función real de `FILTRO_PK`** (es el criterio de las macros de filtrado — prototipo manual de "Editar productos").

## Preguntas pendientes (para el usuario)

1. ¿Cuál es la función real de la columna `ORDEN` (J)? (distinta de Nº ORDEN; valores bajos muy repetidos, no es identificador)
2. ¿`Hoja1` y/o `FILTRO_PK` (ya con función conocida) se conservan, se migran a la app, o se descartan en la limpieza final del Excel?

## Riesgos

Ver `docs/AUDITORIA_EXCEL.md` sección 14 (7 riesgos técnicos documentados) y `docs/ARQUITECTURA_PROPUESTA.md` sección 18.

## Próximo paso recomendado (histórico, al cierre de Etapa 1)

3 de 5 preguntas ya resueltas (2026-08-04). Quedan 2 preguntas menores (función de `ORDEN`, destino de `Hoja1`/`FILTRO_PK`) que no bloquean el inicio del desarrollo. Próximo paso: iniciar la Fase 2 real de desarrollo — backend de solo lectura de BD_PRODUCTOS + servicio de vigencia (VIGENTE) + autenticación básica de un solo administrador — comenzando por la prueba de round-trip de preservación de VBA (`docs/PLAN_PRUEBAS.md` sección 4), que es bloqueante antes de programar cualquier escritura real sobre el Excel.

---

# ETAPA 2 (2026-08-04) — Backend inicial de solo lectura

## Objetivo de la etapa

Construir el backend inicial de BD_MEJORADA en modo estrictamente de solo lectura: lectura de BD_PRODUCTOS, búsqueda individual y masiva, validación de las 31 parejas Campo/Valor, simulación de AVANCE/VIGENTE/FT.WEB propuestos, indicadores de dashboard dinámicos, endpoints FastAPI documentados con OpenAPI, y pruebas automatizadas. Sin escritura sobre ningún Excel, sin frontend, sin login completo.

## No se repitió la auditoría completa

Se reutilizaron los hallazgos y cifras ya confirmados de la Etapa 1 (`docs/AUDITORIA_EXCEL.md`, `docs/DICCIONARIO_DATOS.md`, `docs/REGLAS_NEGOCIO.md`, `reports/*.json`) como base de diseño. Solo se releyeron los Excel para construir el backend (lectura real, en caché), no para re-auditar.

## Decisiones ya confirmadas, respetadas sin volver a preguntar

Nº ORDEN = máximo + 1 (documentado como regla, no implementado — no hay escritura en esta etapa); columna `ORDEN` tratada como editable y no identificadora; FT. WEB mantiene la fórmula actual sin condición por VIGENTE; VIGENTE se consulta desde `ZK_ORDENAMIENTO.xlsx!TOTAL_ZK` con clave Modelo/CODIGO y columna ESTADO; VBA no se volvió a inspeccionar (no cambió el archivo); FILTRO_PK y Hoja1 se dejaron intactas, sin eliminar ninguna hoja ni tocar macros.

## Entorno

- Entorno virtual local `backend/.venv` (no se tocó el Python global). Dependencias instaladas: `fastapi==0.141.1`, `uvicorn==0.52.1`, `pydantic==2.13.4`, `pydantic-settings==2.14.2`, `openpyxl==3.1.5`, `pytest==9.1.1`, `httpx==0.28.1` — todas justificadas por el propio encargo, ninguna adicional.
- `.env` creado en la raíz (git-ignorado) a partir de `.env.example`, con 3 variables nuevas documentadas: `CORS_ORIGINS`, `EXCEL_CACHE_TTL_SECONDS`, `MAX_BULK_SEARCH_ITEMS` (también agregadas a `.env.example`).

## Estructura creada

```
backend/
  requirements.txt, README.md, pytest.ini
  app/
    main.py
    core/ (config.py, exceptions.py, logging.py, response.py)
    models/ (product.py, search.py, validation.py, dashboard.py, metadata.py, preview.py)
    services/ (excel_reader.py, product_service.py, search_service.py, validation_service.py,
                vigente_service.py, avance_service.py, ft_web_service.py, dashboard_service.py,
                integrity_service.py)
    utils/ (normalization.py, column_mapping.py)
    api/routes/ (health.py, metadata.py, products.py, validation.py, dashboard.py)
  tests/ (conftest.py + 8 archivos test_*.py)
```

`core/response.py` se agregó respecto a la estructura sugerida (no rompe la separación de responsabilidades pedida) para centralizar el envoltorio `success/data/errors/warnings/metadata/request_id` de la sección 24 del encargo, usado por todas las rutas.

## Hallazgos técnicos de esta etapa (nuevos, no estaban en la Etapa 1)

1. **Carga en frío de BD_PRODUCTOS más lenta de lo esperable (~3.5–5.7 s)**: `openpyxl` parsea también el XML cacheado de los 2 vínculos externos del `.xlsm` (uno con ~18,000 filas de TOTAL_ZK cacheadas dentro del propio `.xlsm`, hallado en la auditoría Etapa 1) aunque el backend nunca usa ese caché. Es un costo de una sola vez por refresco de caché (cada `EXCEL_CACHE_TTL_SECONDS`, 300 s por defecto), no por request. Documentado con comentario `ponytail:` en `excel_reader.py` con ruta de mejora futura (lectura de bajo nivel vía `zipfile`+`xml.etree` si se vuelve un problema real).
2. **Reproducción exacta de las cifras auditadas**: al correr la validación de las 31 parejas Campo/Valor sobre los 7,571 productos reales, el backend reprodujo exactamente 26 errores Campo-sin-Valor, 1 Valor-sin-Campo, 0 huecos intermedios y 11 productos sin especificaciones — las mismas 4 cifras de `docs/AUDITORIA_EXCEL.md`. Confirma que la implementación es fiel a la auditoría aprobada.
3. **15 productos con AVANCE actual vacío pero con errores reales** detectados solo por la nueva regla de 31 parejas (la fórmula actual de Excel no los ve). De esos 15, todos son AUTOPARTES/MAQUINARIA, por lo que su FT.WEB propuesto también cambia de SI a NO — coherencia verificada entre `avance_service` y `ft_web_service`.
4. **TOTAL_ZK confirmado sin duplicados** (0 CODIGO duplicados en 18,013 filas) y **100% de cobertura** de los Modelos de BD_PRODUCTOS — el servicio de VIGENTE no encontró ningún caso NO_ENCONTRADO ni AMBIGUO en los datos reales.

## Pruebas ejecutadas

**94 pruebas automatizadas, 94 pasan (0 fallos).** Categorías cubiertas (sección 27 del encargo): configuración (6), lectura de Excel (8, integración real), búsqueda individual y masiva (12, integración real + 1 simulación de ambigüedad), Campo/Valor (9, en memoria), Carac/Valor (7, en memoria), VIGENTE (9, integración real + simulaciones de fuente no disponible y duplicado), AVANCE (13, en memoria), FT. WEB (11, en memoria), dashboard (7, integración real), API end-to-end (13, incluye verificación de que no existen endpoints PUT/PATCH/DELETE). Ninguna prueba modificó los Excel reales — las de integración solo leen; las unitarias usan `Product` sintéticos en memoria.

Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v` → `94 passed, 1 warning in 33.17s` (el único warning es una deprecación informativa de `starlette.testclient`, no afecta funcionalidad).

## Servidor real levantado y probado

`uvicorn` se ejecutó en `127.0.0.1:8000` y se probaron por HTTP real (no solo `TestClient`): `/`, `/docs`, `/api/health`, `/api/metadata/workbook`, `/api/products/by-model/241208`, `/api/products/search-bulk` (10 y 100 elementos), `/api/dashboard/summary`. Todos respondieron `200` con el envoltorio `success/data/...` esperado y codificación UTF-8 correcta (tildes/eñes intactos). El proceso se detuvo limpiamente al finalizar (`Stop-Process`), sin dejar el Excel abierto ni bloqueado.

## Métricas de rendimiento medidas

| Métrica | Valor medido |
|---|---|
| Carga en frío BD_PRODUCTOS (7,571 filas × 93 col.) | 3,524–5,717 ms (varía; ver hallazgo #1) |
| Indexado Modelo+SKU (7,571 filas) | 16.7–25.2 ms |
| Carga en frío ZK_ORDENAMIENTO (18,013 filas) | 1,913 ms |
| Búsqueda individual por Modelo (caché caliente) | 7–8 ms (HTTP real, promedio de 5) |
| Búsqueda masiva de 10 elementos (caché caliente) | 24 ms HTTP total |
| Búsqueda masiva de 100 elementos (caché caliente) | 140 ms HTTP total / **14.4 ms** de lógica interna pura |
| Validación de 31 parejas × 7,571 productos | 551 ms |
| AVANCE + FT.WEB propuestos × 7,571 productos | 555 ms |
| VIGENTE × 7,571 productos (índice ya caliente) | 394 ms |
| Dashboard `/summary` (todo caliente) | 1.7–1.8 s |
| Dashboard `/summary` (ZK en frío incluido) | 3.7 s |
| Memoria del proceso uvicorn con ambas cachés cargadas | ~149 MB (Working Set) |

## Resultado de hashes (verificación de integridad, Etapa 2)

| Archivo | Hash inicial (Etapa 2) | Hash final (Etapa 2) | Coincide |
|---|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | idéntico | **SÍ** |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | idéntico | **SÍ** |

Ambos hashes también coinciden con los de cierre de la Etapa 1 — **los dos Excel permanecen bit a bit idénticos desde el inicio del proyecto.** Tamaños sin cambio (6,750,582 y 2,151,119 bytes). No se escribió en la red ni en producción. No se ejecutó ninguna macro. No se llamó `.save()`/`save_as()` en ningún punto del backend (verificado también por prueba automatizada `test_no_se_guarda_el_libro`).

## Archivos creados en esta etapa

`backend/requirements.txt`, `backend/README.md`, `backend/pytest.ini`, `backend/app/**/*.py` (27 archivos Python), `backend/tests/*.py` (9 archivos), `.env` (raíz, git-ignorado). `.env.example` y `ESTADO_PROYECTO.md` fueron modificados (no creados).

## Archivos modificados en esta etapa

`.env.example` (3 variables nuevas), `ESTADO_PROYECTO.md` (esta sección). Los dos Excel: **sin modificar** (ver verificación de hashes arriba).

## Bloqueos

Ninguno.

## Preguntas pendientes (para el usuario)

Las mismas 2 de la Etapa 1: función real de `ORDEN` (J) y destino final de `Hoja1`/`FILTRO_PK`. Ninguna es bloqueante para continuar.

## Riesgos

- Carga en frío de BD_PRODUCTOS puede tardar hasta ~6 s por el parseo de vínculos externos cacheados (hallazgo #1 arriba) — aceptable para esta etapa (afecta solo cada `EXCEL_CACHE_TTL_SECONDS`), pero a vigilar si en producción se reduce el TTL o se escala a más usuarios concurrentes.
- El backend asume que la estructura de columnas no cambia; si cambiara, `build_column_map` falla explícitamente con `IncompatibleHeadersError` en vez de continuar con datos parciales (comportamiento deseado, pero implica que cualquier edición futura de encabezados en el Excel requiere reiniciar/recargar el backend con cuidado).

## Próximo paso recomendado

1. Confirmar con el usuario las 2 preguntas pendientes (función de `ORDEN`, destino de `Hoja1`/`FILTRO_PK`).
2. Iniciar Etapa 3: prueba de round-trip de preservación de VBA (`docs/PLAN_PRUEBAS.md` sección 4) — sigue siendo bloqueante antes de programar cualquier escritura real.
3. Diseñar el servicio de auditoría previa/posterior y el flujo de guardado seguro (`docs/ARQUITECTURA_PROPUESTA.md` secciones 5 y 11) sobre la base de servicios ya construidos en esta etapa (`validation_service`, `avance_service`, `ft_web_service`, `vigente_service`).
4. Evaluar si el hallazgo de rendimiento #1 (vínculos externos cacheados) amerita una lectura de más bajo nivel antes de escalar a más usuarios.

---

# ETAPA 3 (2026-08-04) — Round-trip del XLSM, auditoría previa, diseño de guardado seguro

## Objetivo de la etapa

Cuatro objetivos: (A) prueba controlada de round-trip del `.xlsm`; (B) comprobar si `openpyxl` puede abrir/guardar una copia temporal manteniendo la estructura necesaria; (C) implementar servicios de auditoría previa 100% en memoria; (D) diseñar la infraestructura de guardado seguro, deshabilitada para operaciones reales. **No se implementó carga real desde la interfaz. No se modificó BD_PRODUCTOS original.**

## No se repitió la auditoría completa

Se reutilizaron los servicios y hallazgos de la Etapa 2 (`validation_service`, `avance_service`, `ft_web_service`, `vigente_service`, `product_service`, `search_service`, `excel_reader`, `integrity_service`) sin duplicar su lógica. La auditoría previa y el round-trip son construcciones nuevas sobre esa base.

## Decisiones confirmadas — respetadas

Nº ORDEN = máximo+1 consecutivo sin reutilizar huecos; ORDEN (J) editable, no identificador; FT.WEB mantiene su regla actual sin condición por VIGENTE; VIGENTE vía TOTAL_ZK (Modelo/CODIGO → ESTADO), bloqueante si no se determina; Campo/Valor con las 31 parejas; celda vacía en edición = borrado, no se conserva el valor anterior; Hoja1/FILTRO_PK permanecen, ninguna hoja eliminada; VBA no modificado, ninguna macro ejecutada.

## A. Prueba de round-trip del XLSM — Resultado: RECHAZADO

Script: `scripts/test_xlsm_roundtrip.py` (reutilizable, con pruebas propias). Copia binaria exacta → carga con `openpyxl.load_workbook(keep_vba=True)` → guardado sin cambios deliberados → comparación de paquete ZIP + VBA + estructura + 525,863 celdas, vía XML crudo (no vía el modelo de objetos de openpyxl, para no ocultar diferencias).

**Se conserva perfectamente:** proyecto VBA completo (código, byte a byte, SHA-256 idéntico, 10 módulos), las 9 hojas (cantidad/orden/nombre/visibilidad), las 5 tablas estructuradas, el texto lógico de todas las fórmulas, los 6 gráficos, los 2 vínculos externos, las validaciones de datos.

**Se pierde (hallazgos críticos, evidenciados):**
1. El botón "FILTRAR" (objeto de dibujo vinculado a la macro `FiltrarMasivoExacto`, en FILTRO_PK) **desaparece por completo** del paquete de salida — confirmado inspeccionando `xl/drawings/drawing1.xml` original (contiene `<xdr:sp macro="[0]!FiltrarMasivoExacto">...<a:t>FILTRAR</a:t>`) vs. el drawing consolidado de salida (solo contiene los 6 gráficos, sin el botón), y confirmando que `sheet3.xml.rels` (FILTRO_PK) pierde la relación hacia el dibujo.
2. **Todo valor cacheado de celda con fórmula se pierde** (ej. `CK2` original `valor="VIGENTE"` → round-trip `valor=None`) — afecta las 7,571 filas de CJ/CK/CL y los indicadores de AUX_DASHBOARD/RESUMEN_DASH/COMPLETITUD/DASHBOARD. Riesgo directo: nuestro propio `excel_reader.py` lee con `data_only=True` (valores cacheados) — un archivo recién guardado así se vería con AVANCE/VIGENTE/FT.WEB vacíos hasta que un humano lo abra en Excel y recalcule.
3. Hallazgos menores no determinantes: se pierden 4 `printerSettings*.bin`, `xl/calcChain.xml` (ambos benignos, Excel los regenera), y 3 componentes `customXml` que resultaron ser un **vestigio de una consulta Power Query ya desconectada** (hallazgo nuevo no reportado en Etapa 1, sin conexión activa hoy).

Detalle exhaustivo, con ejemplos de celdas y JSON de soporte, en `docs/ROUNDTRIP_XLSM.md`.

## B. openpyxl como mecanismo de escritura — Conclusión

**No se usará `openpyxl.load_workbook(...).save(...)` como mecanismo de escritura real** sobre el archivo principal. Alternativas propuestas para una etapa futura (documentadas, no implementadas): edición quirúrgica del XML dentro del ZIP, o automatización COM de Microsoft Excel. Ver `docs/ARQUITECTURA_PROPUESTA.md` sección 11.1.

## C. Auditoría previa — implementada

Servicios nuevos (100% en memoria, ninguno escribe Excel):
- `change_detection_service.py`: SIN_CAMBIO / MODIFICADO / BORRADO / NUEVO_VALOR, columna por columna.
- `hybrid_service.py`: EXISTENTE / NUEVO / CONFLICTIVO / DUPLICADO_EN_CARGA / INVALIDO / SIN_CAMBIOS + reserva provisional de Nº ORDEN.
- `tsv_parser_service.py`: parser de texto pegado, mapeo por encabezado real, reporta encabezados reconocidos/desconocidos/duplicados/críticos faltantes y columnas calculadas recibidas.
- `audit_service.py`: orquestador de los 3 modos (EDIT/ADD/HYBRID), construye el resumen, el detalle por producto y el manifiesto de operación (estado `PREVIEW`).

Endpoints: `POST /api/audit/preview-edit`, `/preview-add`, `/preview-hybrid` — verificado por prueba automatizada que el hash de ambos Excel no cambia tras llamarlos y que no aparece ningún `.xlsm`/`.xlsx` nuevo fuera de `temp/`.

**Validado contra datos reales** (no solo sintéticos): reproduce exactamente los hallazgos de Etapa 1 — BS-SF115 (Campo6 sin Valor6), PMST02B (doble anomalía, fila 2643), AEGC-8802 (Campo4 sin Valor4), 8X18 (sin especificaciones); Nº ORDEN reservado provisionalmente en 7580 para el primer producto nuevo de un lote (7579 = máximo real confirmado en Etapa 1); un producto ficticio nuevo (`ZZZ-PRUEBA-FICTICIA-9999`, claramente marcado, nunca guardado) queda bloqueado porque VIGENTE no puede determinarse para un Modelo que no existe en ZK — **CONFIRMADO por el usuario (2026-08-04): esta es la regla de negocio deseada, no un caso a resolver de otra forma.** El alta de un producto nuevo se bloquea hasta que su Modelo aparezca en ZK_ORDENAMIENTO.xlsx; el comportamiento ya implementado en `audit_service.py` es correcto y no requiere cambios.

## D. Guardado seguro — diseño

`backup_service.py` (copia con hash de verificación, nombre con timestamp+microsegundos, manejo de colisión y de falta de espacio) y `temp_file_service.py` (nombre temporal seguro, prevención de path traversal, validación de extensión, prevención de sobrescritura, verificación de apertura barata) — **diseñados e implementados, probados solo con fixtures en `tmp_path`, NO conectados a ningún endpoint real.**

## Bug real encontrado y corregido en esta etapa

El nombre lógico de columna `"lnegocio"` (usado por `column_mapping.py`) no coincidía con el atributo Pydantic `l_negocio` del modelo `Product` — `getattr(product, "lnegocio", None)` habría devuelto silenciosamente `None` siempre, ocultando cualquier cambio real en L.NEGOCIO. Corregido con un diccionario de resolución explícito (`_LOGICAL_TO_PRODUCT_FIELD`) en `change_detection_service.py`, detectado y arreglado durante las pruebas contra datos reales (no por inspección estática).

Además, dos bugs en `scripts/test_xlsm_roundtrip.py`: (1) resolución de rutas de hoja no manejaba el formato de ruta absoluta que produce openpyxl al reescribir relaciones; (2) limpieza de archivos temporales fallaba en Windows por manejadores de archivo no liberados a tiempo (corregido con `gc.collect()` + reintento); (3) comparación VBA marcaba "no idéntico" cuando ambos archivos carecían de VBA (falso negativo, corregido).

## Pruebas ejecutadas

**179 pruebas automatizadas, 179 pasan (0 fallos)** — 94 de Etapa 2 + 85 nuevas de Etapa 3 (13 del script de round-trip con fixtures pequeñas, 9 de change_detection, 10 de hybrid_service, 11 de tsv_parser, 15 de audit_service contra datos reales + 1 ficticio claramente marcado, 25 de backup/temp_file con fixtures, 12 de la API de auditoría incluida la verificación de hash sin cambios).

Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v` → `179 passed, 20 warnings in 58.33s` (warnings son deprecaciones informativas de `starlette`/`pyparsing` vía `oletools`, sin efecto funcional).

## Servidor real y pruebas HTTP

`uvicorn` levantado en `127.0.0.1:8001`, probado por HTTP real: `/`, `/docs`, `/api/audit/preview-edit` (241208, EXISTENTE), `/api/audit/preview-add` (producto ficticio, bloqueado por VIGENTE), `/api/audit/preview-hybrid` (con texto pegado), `/api/dashboard/summary` (regresión de Etapa 2, sigue funcionando). Todos `200 OK`. Servidor detenido limpiamente al finalizar.

## Métricas de rendimiento

| Métrica | Valor medido |
|---|---|
| Round-trip: copia binaria | 755.6 ms |
| Round-trip: carga openpyxl | 11,156.6 ms |
| Round-trip: guardado openpyxl | 13,080.1 ms |
| Round-trip: comparación de paquete ZIP | 1,427.8 ms |
| Round-trip: comparación de 525,863 celdas | 17,811.3 ms |
| Round-trip: prueba de apertura final | 3,249.9 ms |
| Round-trip: **tiempo total** | **50,641.9 ms (~50.6 s)** |
| `preview-edit` de 10 productos reales (caché fría de ZK) | 3,474.6 ms |
| `preview-edit` de 10 productos reales (caché caliente) | 1,709.1 ms |
| `preview-add` de 10 productos ficticios | 1,730.7 ms |
| `preview-hybrid` de 100 registros mixtos | 1,643.7 ms |
| Parser TSV de 100 filas | 0.4 ms |
| Memoria del proceso uvicorn (con ambas cachés + previews ejecutados) | ~144.3 MB |

## Resultado de hashes (verificación de integridad, Etapa 3)

| Archivo | Hash inicial (Etapa 3) | Hash final (Etapa 3) | Coincide |
|---|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | idéntico | **SÍ** |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | idéntico | **SÍ** |

Coinciden con el cierre de la Etapa 2 — **ambos Excel permanecen bit a bit idénticos desde el inicio del proyecto**, a pesar de haber ejecutado un guardado real vía `openpyxl` (sobre copias en `temp/`, nunca sobre el original). No se escribió en la red ni en producción. No se ejecutó ninguna macro. `.save()`/`save_as()` no aparecen en el código de producción del backend (verificado por prueba automatizada); sí se usan intencionalmente en `scripts/test_xlsm_roundtrip.py`, exclusivamente sobre copias en `temp/`.

## Archivos creados en esta etapa

`scripts/test_xlsm_roundtrip.py`; `backend/app/services/{audit_service,change_detection_service,hybrid_service,tsv_parser_service,backup_service,temp_file_service}.py`; `backend/app/models/audit.py`, `preview.py` (preview.py creado en Etapa 2, reutilizado); `backend/app/utils/editable_columns.py`; `backend/app/api/routes/audit.py`; `backend/tests/{test_roundtrip_script,test_change_detection_service,test_hybrid_service,test_tsv_parser_service,test_audit_service,test_backup_temp_services,test_audit_api}.py`; `docs/ROUNDTRIP_XLSM.md`; `reports/roundtrip_package_comparison.json`; `reports/roundtrip_cell_differences.json`.

## Archivos modificados en esta etapa

`backend/app/main.py` (router de auditoría registrado), `backend/tests/conftest.py` (helper `product_to_full_row`), `backend/tests/test_api.py` (prueba actualizada tras agregar 3 POST nuevos legítimos), `docs/ARQUITECTURA_PROPUESTA.md`, `docs/PLAN_PRUEBAS.md`, `docs/REGLAS_NEGOCIO.md`, `backend/README.md`, `README.md`, `CLAUDE.md`, `ESTADO_PROYECTO.md`. Los dos Excel: **sin modificar** (ver hashes arriba).

## Archivos temporales (conservados, no son evidencia definitiva sino artefactos de prueba)

`temp/roundtrip_original_copy_20260804_120848_511174.xlsm` (6,750,582 bytes, copia exacta del original), `temp/roundtrip_openpyxl_output_20260804_120848_511174.xlsm` (6,267,875 bytes, salida de openpyxl) — conservados para la validación manual pendiente (sección 19 de `docs/ROUNDTRIP_XLSM.md`); pueden borrarse una vez completada esa validación manual.

## Reportes generados

`reports/roundtrip_package_comparison.json` (inventario de paquete, VBA, hojas, tablas, gráficos, vínculos externos, timings), `reports/roundtrip_cell_differences.json` (1,132,254 diferencias de celda clasificadas por severidad/categoría/hoja).

## Bloqueos

Ninguno que impida continuar con la auditoría previa (ya completada). **Sí existe un bloqueo real para la siguiente etapa de escritura**: no se puede implementar el guardado real hasta resolver el hallazgo del round-trip (elegir entre edición quirúrgica de XML o automatización COM de Excel).

## Preguntas resueltas (2026-08-04, tras el cierre de Etapa 3)

3. **¿Cuál es el proceso para que un Modelo nuevo obtenga su registro en TOTAL_ZK antes de poder determinarse su VIGENTE?** → **Respuesta del usuario: se bloquea el alta hasta que el Modelo aparezca en ZK_ORDENAMIENTO.xlsx.** No es responsabilidad de BD_MEJORADA generar ese registro; solo lo consulta y bloquea si falta. Confirmado como regla de negocio en `docs/REGLAS_NEGOCIO.md` sección 16. Comportamiento ya implementado en `audit_service.py`/`vigente_service.py` desde la Etapa 3 — **sin cambios de código necesarios**, la implementación existente ya es correcta.

## Preguntas pendientes (para el usuario)

Las 2 de etapas anteriores (función de `ORDEN`, destino de `Hoja1`/`FILTRO_PK`), más una nueva:
4. ¿Se autoriza investigar/implementar la automatización COM de Excel como estrategia de escritura alternativa (requiere Excel instalado en el servidor), o se prefiere la edición quirúrgica de XML?

## Riesgos

- **Escritura real bloqueada** hasta resolver el hallazgo del round-trip — ver `docs/ROUNDTRIP_XLSM.md` sección 18.
- La reserva de Nº ORDEN es puramente informativa/provisional; en una carga real concurrente (dos usuarios agregando productos a la vez) el número "provisional" podría colisionar — a resolver junto con el manejo de concurrencia (`docs/ARQUITECTURA_PROPUESTA.md` sección 12) cuando exista escritura real.
- Un producto nuevo real necesitará estar en ZK antes de poder subirse — flujo de negocio a confirmar con el usuario.

## Próximo paso recomendado (histórico, al cierre de Etapa 3)

1. Confirmar con el usuario las 4 preguntas pendientes (acumuladas de las 3 etapas).
2. Elegir la estrategia de escritura (edición quirúrgica de XML vs. COM de Excel) y prototiparla contra una copia, con el mismo rigor de comparación usado en esta etapa (paquete + VBA + celdas), antes de conectarla a cualquier endpoint.
3. Una vez aprobada una estrategia de escritura, conectar `backup_service.py` y `temp_file_service.py` (ya diseñados) al flujo real de guardado seguro descrito en `docs/ARQUITECTURA_PROPUESTA.md` sección 11.
4. Recién entonces: implementar `POST /save` real, con auditoría posterior persistente (hoy el manifiesto solo existe en estado `PREVIEW`, en memoria).

---

# ETAPA 4 (2026-08-04) — Prototipo de edición quirúrgica del XML interno del XLSM

## Objetivo de la etapa

Determinar si `BD_PRODUCTOS` puede editarse (actualizar celda, borrar celda, editar fila, agregar fila) modificando quirúrgicamente el XML dentro del ZIP del `.xlsm` — sin usar `openpyxl.save()` (rechazado en la Etapa 3) ni automatización COM (Plan B, no implementado) — preservando byte a byte todo lo demás del paquete (VBA, botón FILTRAR, 6 gráficos, customXml, printerSettings, calcChain cuando aplica, vínculos externos, sharedStrings, demás hojas).

## No se repitió ninguna auditoría ni el round-trip de openpyxl

Se reutilizaron sin duplicar: `column_mapping`, `editable_columns`, `validation_service`, `avance_service`, `ft_web_service`, `vigente_service`, `hybrid_service.classify_entry`, `audit_service._build_synthetic_product`, `integrity_service`, y la infraestructura de comparación de paquete/celdas de `scripts/test_xlsm_roundtrip.py` (importada directamente, no reescrita).

## Decisiones confirmadas — respetadas

Ninguna regla de negocio de etapas anteriores se modificó. Nº ORDEN = máximo+1 (ahora sí ejecutado, ver Prueba 4); VIGENTE bloqueante si no se determina; Campo/Valor con las 31 parejas; FT.WEB sin condición por VIGENTE; celda vacía en edición = borrado; Modo EDIT/ADD/HYBRID sin cambios.

## A. Investigación de la estructura del paquete (Fase 1) — hallazgos con evidencia

Detalle completo en `docs/XML_WRITER_PROTOTYPE.md` secciones 5-7. Resumen: BD_PRODUCTOS = `xl/worksheets/sheet1.xml` (resuelto por relación); tabla `data` = `xl/tables/table1.xml` (`ref="A1:CL7572"`); `sharedStrings.xml` con 49,045 entradas únicas; celdas vacías se representan mayormente por AUSENCIA de nodo `<c>`, pero 12,987 celdas reales (concentradas en BY/CA/CC/CE) usan un nodo autocontenido con estilo (`<c r="X" s="9"/>`); estilo `s="10"` domina el 97-100% de cada columna de datos, mientras que la última fila del archivo usa estilos de "cierre" atípicos (`49`/`50`/`42`) que NO se usaron como plantilla; CK (VIGENTE) nunca usa fórmula compartida (texto completo por fila); CJ (AVANCE) y CL (FT.WEB) sí usan fórmulas compartidas, pero organizadas en 132 grupos independientes por columna, no un único grupo.

## B. Escritor XML — implementado

`backend/app/utils/xlsx_package.py`, `worksheet_xml.py`, `shared_strings.py`, `table_xml.py`; `backend/app/models/xml_write_plan.py` (`XmlWritePlan`/`CellChange`/`RowAppend`/`WriteManifest`, con rechazos ya a nivel de validación Pydantic); `backend/app/services/xlsm_xml_writer.py` (orquestador). `openpyxl` se usa exclusivamente como oráculo de solo lectura (encabezados, máximo Nº ORDEN, índices Modelo/Sku) — nunca para escribir el resultado (confirmado por prueba automatizada estática, `test_no_usa_openpyxl_save`).

## C. Decisiones técnicas documentadas

- `sharedStrings.xml` nunca se toca — todo texto nuevo/modificado usa `t="inlineStr"` (decisión documentada, `docs/XML_WRITER_PROTOTYPE.md` sección 8).
- Modelo/Sku/CODIGO FAMILIA/CODIGO SUB-FAMILIA/ORDEN siempre se escriben como texto, nunca numérico, para no arriesgar ceros iniciales.
- CLEAR conserva el nodo de celda con su estilo actual (no lo elimina) — sección 9.
- `calcChain.xml`: preservado sin tocar si no hay fórmulas nuevas; eliminado del paquete de salida cuando se agregan filas (confirmado benigno en la Etapa 3).
- **CJ/CK/CL de toda fila tocada (editada o agregada) se escriben como VALOR DE TEXTO PURO, sin fórmula** — diseño inicial (Política A/B, preservar o generar fórmula) reemplazado el mismo día por la decisión de la sección F, ver más abajo.

## D. Pruebas ejecutadas — `scripts/test_xlsm_xml_writer.py`

5 pruebas, cada una sobre una copia binaria NUEVA del original (nunca artefactos de la Etapa 3), con comparación completa de paquete + 525,863 celdas de las 9 hojas reutilizando `scripts/test_xlsm_roundtrip.py`:

| Prueba | Resultado | Detalle |
|---|---|---|
| 1. UPDATE de una celda | **PASS** | Observaciones fila 2; único componente cambiado: `sheet1.xml`; CJ2/CK2/CL2 reescritos como valor puro (sin `<f>`) |
| 2. CLEAR de una celda | **PASS** | Recomendaciones fila 3; celda vacía confirmada, estilo preservado; CJ3/CK3/CL3 reescritos como valor puro |
| 3. Edición de fila completa | **PASS** | Modificación (M5) + borrado (K5) + pareja Campo/Valor nueva (Z5/AA5) en un solo lote; AVANCE recalculado = "Falta aplicación."; VIGENTE recalculado como valor (mismo valor que antes, ya sin fórmula) |
| 4. Alta de un producto (APPEND) | **PASS** | Fila 7573 nueva; Nº ORDEN = 7580 (máximo 7579 + 1); tabla `data` y `<dimension>` ampliadas; CJ/CK/CL como valor puro; `data_only=True`/`False` idénticos |
| 5. Lote mixto | **PASS** | 1 edición + 2 altas válidas aplicadas; 3 altas bloqueadas correctamente (sin registro en ZK, Campo sin Valor, conflicto Modelo/SKU) |

En las 5 pruebas (reejecutadas tras la migración a valor calculado): VBA, botón "FILTRAR", 6 gráficos, `sharedStrings.xml`, vínculos externos, `customXml`, `printerSettings` **byte a byte idénticos**. Reinspección adicional con `oletools` sobre la salida de la Prueba 4 confirmó los 10 módulos VBA decompilando correctamente. Apertura exitosa con `openpyxl` en las 4 combinaciones (`read_only`×`data_only`) y también en modo completo (no read_only, `keep_vba=True`); `data_only=True` y `data_only=False` devuelven el mismo valor para CJ/CK/CL en todas las filas tocadas (verificado explícitamente). El backend (`excel_reader`/`product_service`) apuntado temporalmente a la salida de la Prueba 4 encontró y leyó correctamente el producto nuevo con AVANCE/VIGENTE/FT.WEB coherentes.

## F. Actualización (mismo día): AVANCE/VIGENTE/FT.WEB migran a valor calculado — decisión confirmada e implementada

Tras el reporte inicial de la Etapa 4 (con la limitación fórmula↔caché documentada), el usuario confirmó: CJ/CK/CL migran a ser columnas **calculadas por la aplicación y almacenadas como valor de texto**, sin fórmula ni dependencia de caché de Excel. Regla exacta: AVANCE cubre las 31 parejas Campo/Valor + Aplicación/Recomendaciones/Observaciones/Accesorios/Medidas/Peso/Empaque (`avance_service`, ya construido); VIGENTE se consulta siempre desde ZK, bloqueando si no se determina (ahora también para EDICIONES, no solo altas); FT.WEB con la regla actual sin condición por VIGENTE. No se implementó ningún replicador de la fórmula legacy (descartado explícitamente). Solo se recalculan CJ:CL de filas tocadas; la migración global de las ~7,571 filas restantes queda como etapa futura independiente, auditable y reversible.

**Cambios de código:** `worksheet_xml.build_formula_cell_xml` se eliminó (ya sin uso); `_recompute_calculated_cells_for_row` ahora también consulta VIGENTE (antes lo dejaba intacto) y bloquea la escritura completa si no se determina; `_finalize_row_xml` (APPEND) usa `build_value_cell_xml` para CJ/CK/CL en vez de la fórmula. Bug corregido en el mismo cambio: el filtro que omite celdas vacías autocontenidas en filas nuevas habría eliminado por error un AVANCE vacío legítimo ("sin pendientes") si no se excluían explícitamente las 4 columnas calculadas de ese filtro.

## E. Pruebas automatizadas (pytest)

**270 pruebas automatizadas, 270 pasan (0 fallos)** — 179 de Etapas 2-3 + 91 nuevas de Etapa 4 (37 `test_worksheet_xml.py`, 6 `test_xlsx_package.py`, 7 `test_shared_strings_util.py`, 6 `test_table_xml.py`, 12 `test_xml_write_plan.py`, 24 `test_xlsm_xml_writer.py` de integración con copias en `tmp_path`, tras agregar 3 pruebas nuevas de la migración a valor calculado y remover 1 prueba de fórmula ya sin uso). Ninguna prueba abre el original en modo escritura.

Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v` → `270 passed, 20 warnings in 258.0s` (los 20 warnings son las mismas deprecaciones informativas de `starlette`/`pyparsing` ya conocidas, sin efecto funcional; el tiempo total subió ~36s respecto a la primera corrida porque ahora cada edición de fila también consulta ZK).

## Bug real encontrado y corregido en esta etapa

`looks_like_clean_integer("-0")` inicialmente devolvía `True` (se habría escrito como número, mostrando "0" y perdiendo el signo) — corregido para tratar `"-0"` como texto. Detectado por una prueba parametrizada, no por inspección manual.

## Métricas de rendimiento

| Métrica | Valor medido (tras la migración a valor calculado) |
|---|---|
| Prueba 1 (UPDATE): escritura | 7,160 ms |
| Prueba 2 (CLEAR): escritura | 7,192 ms |
| Prueba 3 (edición de fila): escritura | 6,972 ms |
| Prueba 4 (APPEND): escritura | 8,529 ms |
| Prueba 5 (lote mixto): escritura | 6,566 ms |
| Validación completa (paquete + 525,863 celdas) por prueba | 9,600–13,540 ms |
| Suite pytest completa (270 pruebas) | 258.0 s |

El tiempo de "escritura" está dominado por la lectura completa de solo consulta (`openpyxl` read_only sobre las 7,571 filas, para encabezados + índices Modelo/Sku/Nº ORDEN) más, ahora, la consulta a ZK que toda fila tocada dispara (antes solo las altas la disparaban). El tiempo de "validación" es overhead de las pruebas de este prototipo (comparación exhaustiva de las 9 hojas), no un costo que un endpoint de producción tendría que repetir en cada guardado.

## Resultado de hashes (verificación de integridad, Etapa 4)

| Archivo | Hash inicial (Etapa 4) | Hash final (Etapa 4) | Coincide |
|---|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | idéntico | **SÍ** |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | idéntico | **SÍ** |

Coinciden con el cierre de la Etapa 3 — **ambos Excel permanecen bit a bit idénticos desde el inicio del proyecto**, a pesar de haber ejecutado decenas de escrituras reales vía el escritor XML quirúrgico (siempre sobre copias en `temp/` o `tmp_path`, nunca sobre los originales). No se escribió en la red ni en producción. No se ejecutó ninguna macro ni automatización COM. `openpyxl.save()`/`save_as()` no aparecen en ningún código de producción del backend (verificado por prueba automatizada `test_no_usa_openpyxl_save`).

## Archivos creados en esta etapa

`backend/app/utils/{xlsx_package,worksheet_xml,shared_strings,table_xml}.py`; `backend/app/models/xml_write_plan.py`; `backend/app/services/xlsm_xml_writer.py`; `backend/tests/{test_xlsx_package,test_worksheet_xml,test_shared_strings_util,test_table_xml,test_xml_write_plan,test_xlsm_xml_writer}.py`; `scripts/test_xlsm_xml_writer.py`; `docs/XML_WRITER_PROTOTYPE.md`; `reports/xml_writer_manifest_prueba{1..5}_*.json`, `reports/xml_writer_comparison_prueba{1..5}_*.json`, `reports/xml_writer_test_run.json`, `reports/xml_writer_formula_cache_comparison.json`; `reports/xml_investigation.json` (hallazgos de la Fase 1).

## Archivos modificados en esta etapa

`docs/ARQUITECTURA_PROPUESTA.md` (sección 11.2 nueva), `docs/PLAN_PRUEBAS.md` (sección 4.2 nueva), `docs/REGLAS_NEGOCIO.md` (sección 17 ampliada), `backend/README.md`, `README.md`, `CLAUDE.md`, `ESTADO_PROYECTO.md`. Los dos Excel: **sin modificar** (ver hashes arriba).

## Archivos temporales (conservados, no son evidencia definitiva sino artefactos de prueba)

`temp/xmlwriter_test{1..5}_*_origen_*.xlsm` y `temp/xmlwriter_test{1..5}_*_salida_*.xlsm` (5 pares origen/salida, uno por prueba); `temp/fixture_zk_*.xlsx` (fixtures de ZK usadas en altas, nunca el ZK real); `temp/investigacion_estructura_xml.xlsm` (copia usada en la Fase 1). Conservados para la validación manual pendiente (sección 23 de `docs/XML_WRITER_PROTOTYPE.md`); pueden borrarse una vez completada esa validación manual.

## Reportes generados

Ver "Archivos creados" arriba (6 manifiestos + 5 comparaciones + 1 corrida general + 1 comparación de fórmulas/cachés + 1 investigación de estructura).

## G. Actualización (mismo día): arquitectura objetivo final confirmada — Excel reducido a únicamente BD_PRODUCTOS (documentada, NO ejecutada)

El usuario confirmó la meta final del proyecto: el Excel conservará **exclusivamente BD_PRODUCTOS**; las 8 hojas restantes (Hoja1, FILTRO_PK, LOG_GESTION, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, INSTRUCCIONES_DASH, COMPLETITUD) se eliminan en una **migración final independiente**, cada una con equivalente ya definido en la aplicación (Hoja1→validación de duplicados, FILTRO_PK→búsqueda masiva, LOG_GESTION→historial, AUX_DASHBOARD→validación/completitud del backend, RESUMEN_DASH→agregaciones dinámicas, DASHBOARD→página principal, INSTRUCCIONES_DASH→ayuda, COMPLETITUD→módulo de pendientes). BD_PRODUCTOS final conserva sus columnas hasta CL; CI/CJ/CK/CL calculadas por la app (regla ya confirmada en la sección F). Detalle completo en `docs/ARQUITECTURA_PROPUESTA.md` sección 21, `docs/REGLAS_NEGOCIO.md` sección 19, `docs/PLAN_PRUEBAS.md` secciones 27-28 (pruebas de equivalencia por hoja + checklist de verificación de la migración final).

**Nada de esto se ejecutó.** No se eliminó ninguna hoja, macro, botón, dibujo, gráfico ni vínculo. No se tocó ningún Excel. Es documentación de una meta, con condiciones de entrada explícitas (prueba de equivalencia por hoja, ejecución sobre copia temporal, checklist de verificación, limpieza de dependencias obsoletas) que deben cumplirse antes de iniciar esa migración como etapa independiente, auditable y reversible.

**Archivos modificados en esta actualización:** `CLAUDE.md`, `ESTADO_PROYECTO.md` (esta sección), `README.md`, `docs/ARQUITECTURA_PROPUESTA.md` (sección 21 nueva), `docs/REGLAS_NEGOCIO.md` (sección 19 nueva), `docs/PLAN_PRUEBAS.md` (secciones 27-28 nuevas), `docs/XML_WRITER_PROTOTYPE.md` (sección 25 nueva). Los dos Excel: **sin modificar**.

## Bloqueos

Ninguno que impida continuar con el prototipo (ya completado y aprobado, incluida la migración a valor calculado). **Sigue existiendo un bloqueo real para escritura conectada a un endpoint**: falta diseñar el manejo de concurrencia (uso del caché global de `vigente_service`, ahora ejercitado por cada edición, no solo por altas) y planificar la migración global de CJ:CL como etapa independiente, auditable y reversible, antes de habilitar `POST /save`. La migración final del Excel (sección G) tiene sus propias condiciones de entrada (pruebas de equivalencia por hoja) que tampoco se han cumplido — no es un bloqueo del trabajo actual, solo de esa fase futura.

## Preguntas pendientes (para el usuario)

- ¿Cuál es la función real de la columna `ORDEN` (J)? (distinta de Nº ORDEN; sigue sin confirmar, arrastrada desde la Etapa 1).
- **Resuelta esta sesión:** destino de `Hoja1`/`FILTRO_PK` — se eliminan en la migración final, con equivalente ya definido en la aplicación (sección G).
- Autorización de COM como Plan B — ya respondida como "sigue como Plan B, no implementar".
- Arquitectura de AVANCE/VIGENTE/FT.WEB — **resuelta** (sección F): migran a valor calculado por la aplicación, sin replicador de fórmula legacy.

## Riesgos

- Filas no tocadas quedan con fórmula legacy mientras las tocadas quedan con valor calculado — archivo en estado mixto durante la transición, deliberado (regla 6 de la decisión confirmada), pendiente de una migración global futura todavía sin planificar en detalle.
- Hojas auxiliares (AUX_DASHBOARD, RESUMEN_DASH, COMPLETITUD, DASHBOARD) quedan desactualizadas tras un alta hasta que se migren a la aplicación — deliberado, según instrucción de esta etapa.
- Estado global de `vigente_service` (caché de un solo slot) obliga a un patrón de aislar/invalidar en cada consulta — ahora se ejercita en CADA fila tocada (editada o agregada), no solo en altas como antes; sería un riesgo real de concurrencia en un servidor en vivo con múltiples solicitudes simultáneas.
- Costo de rendimiento: cada edición de fila ahora dispara una consulta a ZK (antes solo las altas) — impacto medido en la tabla de métricas de arriba.
- La migración final del Excel (sección G) es un cambio de alto impacto (elimina 8 hojas, VBA potencialmente, botones, gráficos) — requiere las 8 pruebas de equivalencia de `docs/PLAN_PRUEBAS.md` sección 27 antes de poder planificarse en detalle.

## Próximo paso recomendado

1. Con la arquitectura de AVANCE/VIGENTE/FT.WEB ya decidida, conectar `xlsm_xml_writer.py` al flujo real de guardado seguro (`docs/ARQUITECTURA_PROPUESTA.md` sección 11): backup → temporal (ya resuelto por este prototipo) → verificación → reemplazo atómico → registro.
2. Diseñar el manejo de concurrencia real (sección 12 de `ARQUITECTURA_PROPUESTA.md`), con atención especial al caché global de `vigente_service`, antes de exponer cualquier endpoint de escritura a más de un usuario.
3. Planificar como etapa independiente la migración global de CJ:CL para los ~7,571 productos existentes (auditable y reversible, según instrucción explícita).
4. Recién entonces: implementar `POST /save` real conectado a la auditoría previa ya existente (Etapa 3) y a este escritor (Etapa 4), con auditoría posterior persistente.
5. La migración final del Excel (sección G) queda como meta documentada para una etapa muy posterior, condicionada a que existan las 8 pruebas de equivalencia — no se planifica en detalle todavía.

## H. Incidente y restauración (mismo día, tras confirmar la arquitectura objetivo final)

Durante la verificación final de hashes de esta sesión se detectó que `Información de datos técnicos.xlsm` **ya no coincidía** con el hash esperado (`8EF09F3F...` → `E522DB65...`, +29 bytes). Investigación antes de actuar: se descartó el propio código de esta sesión como causa directa (ningún `.save()` sobre la ruta real, confirmado por grep y por `test_no_usa_openpyxl_save`); comparación completa de las 9 hojas contra una copia verificada mostró **0 celdas con contenido distinto** (ningún dato de producto se alteró); el código VBA decompilado de los 10 módulos resultó **idéntico** en ambas versiones (`vbaProject.bin` cambió de hash pero no de código fuente); los cambios reales quedaron concentrados en gráficos/tablas/`workbook.xml`/vínculos externos con magnitudes pequeñas, un patrón compatible con que Microsoft Excel (u OneDrive, que corre `OneDrive.Sync.Service` en esta máquina) abrió y volvió a guardar el archivo sin ediciones de contenido — causa no confirmada de forma concluyente.

**Acción tomada, con autorización explícita del usuario:** se respaldó el archivo modificado en `backups/Informacion_de_datos_tecnicos_MODIFICADO_20260804_204558_058974.xlsm` (verificado, hash coincide con el estado modificado antes de tocarlo) y se restauró `Información de datos técnicos.xlsm` desde una copia verificada (`temp/investigacion_estructura_xml.xlsm`, hash confirmado idéntico al original) siguiendo el flujo de respaldo→temporal→reemplazo atómico→verificación ya documentado en `CLAUDE.md`. **Resultado: hash final `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10`, coincide con el original de todas las etapas anteriores.**

**Riesgo nuevo para etapas futuras:** si esta carpeta está bajo sincronización de OneDrive (no confirmado de forma concluyente, pero `OneDrive.Sync.Service` está activo en la máquina), cualquier apertura del archivo en Excel -- incluida la coautoría en la nube -- podría volver a tocar el archivo sin intervención directa del usuario. Antes de la próxima sesión de trabajo con escritura real, conviene confirmar si `BD_MEJORADA` está dentro del árbol sincronizado y, si es así, decidir si se excluye de la sincronización mientras dure el desarrollo.

---

# ETAPA 5 (2026-08-04) — Guardado seguro, control de concurrencia, respaldo, reemplazo atómico e historial externo

## Objetivo de la etapa

Conectar en un único orquestador (`backend/app/services/safe_save_service.py`) todo lo diseñado en Etapas 3-4: auditoría previa → preview inmutable → control de integridad → lock de aplicación → respaldo binario → archivo temporal → escritor XML quirúrgico → verificación exhaustiva del temporal → reemplazo atómico (deshabilitado por configuración) → auditoría posterior externa (SQLite) → recuperación ante fallo. **El reemplazo del XLSM original permanece deshabilitado** (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`) -- las pruebas de reemplazo real se hicieron exclusivamente sobre fixtures y una copia aislada del XLSM real, nunca sobre `Información de datos técnicos.xlsm`.

## No se repitieron las auditorías de Etapas 1-4

Se reutilizaron sin duplicar: `xlsm_xml_writer.py`, `audit_service.py`, `backup_service.py`, `temp_file_service.py`, `integrity_service.py`, `avance_service.py`, `ft_web_service.py`, `column_mapping.py`, `editable_columns.py`, `xlsx_package.py`. Solo se corrigió `vigente_service.py` (riesgo de concurrencia ya documentado en la Etapa 4) y se agregó la lógica nueva de orquestación.

## Decisiones confirmadas — respetadas sin volver a preguntar

Modelo/SKU obligatorios y únicos; Campo/Valor con las 31 parejas; producto nuevo inexistente en ZK = bloqueante; celdas vacías propuestas borran el contenido anterior; CI:CL recibidas del usuario se ignoran; Nº ORDEN en alta = máximo+1, sin reutilizar huecos, no se modifica en existentes; CJ/CK/CL se recalculan y se almacenan como valor de texto para filas intervenidas; FT.WEB sin condición por VIGENTE; productos no incluidos en el lote no se tocan.

## A. Verificación inicial de integridad

Hashes verificados en modo lectura antes de tocar cualquier código: XLSM `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` (coincide), ZK `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` (coincide). Ningún archivo bloqueado por otro proceso. Verificados de nuevo al cierre de la etapa (sección I) -- **idénticos en ambos extremos**.

## B. Corrección del riesgo de concurrencia de `vigente_service`

El caché de la Etapa 4 era un único slot global (`_cache: Optional[ZKCache]`); consultar una fuente ZK distinta (p.ej. una fixture de prueba) pisaba temporalmente la caché del ZK real para todo el proceso, forzando un patrón de "aislar y luego invalidar todo" (`xlsm_xml_writer._consultar_vigente_aislado`) inseguro bajo solicitudes concurrentes reales. Ahora es un diccionario indexado por la ruta RESUELTA del archivo ZK (`_cache_by_path: dict[str, ZKCache]`), protegido por `threading.Lock`. `_consultar_vigente_aislado` se simplificó (ya no necesita invalidar nada). Probado en `backend/tests/test_vigente_service_concurrency.py` (5 pruebas: fuentes distintas sin contaminación, invalidación por ruta específica, invalidación por cambio de mtime/tamaño, 20 hilos concurrentes sobre la misma fuente, fixture y ZK real conviviendo sin contaminarse).

## C. Preview inmutable

`backend/app/services/preview_service.py` + tabla `previews` (SQLite). Cada `POST /api/audit/preview-edit|add|hybrid` (Etapa 3, sin cambios en su cuerpo `data`) ahora también persiste el resultado con un `preview_id` (UUID4) devuelto en `metadata`, protegido por hash del payload canónico + hash de origen/ZK + expiración (`PREVIEW_EXPIRE_MINUTES`, 30 min) + consumo único (`UPDATE ... WHERE consumed=0`, atómico). Se invalida si expira, si el Excel cambia, si ZK cambia, o si ya fue consumido.

## D. Lock de aplicación

`backend/app/services/lock_service.py`. Archivo de lock por recurso (hash de la ruta resuelta), creación atómica (`os.open(..., O_CREAT | O_EXCL)`, atómico en Windows y POSIX). Contenido: `operation_id`, `pid`, `hostname`, `user`, `source_path`, `source_hash`, `created_at`, `expiration`, `heartbeat`. Lock activo rechaza segunda adquisición; lock obsoleto (TTL, `LOCK_EXPIRE_SECONDS=300`) se reclama conservando evidencia (`<lock>.stale.<timestamp>.json`); `release()` nunca borra un lock ajeno.

## E. Respaldo, temporal, verificación y reemplazo

`backup_service.py`/`temp_file_service.py` (diseñados en Etapa 3) se **conectaron** al flujo real por primera vez. `temp_verification_service.py` (nuevo): integridad ZIP, estructura (9 hojas, BD_PRODUCTOS, encabezados A:CL, tabla `data`), componentes protegidos preservados (CRC32+tamaño de VBA/drawings/customXml/printerSettings/externalLinks/sharedStrings), valores calculados de filas tocadas, apertura `data_only` True/False. `replace_service.py` (nuevo): reemplazo atómico (`os.replace()`) con verificación de hash antes/después, y rollback con conservación de evidencia del archivo defectuoso -- **ambos solo probados contra fixtures y una copia aislada del XLSM real**.

## F. Historial externo (SQLite)

`backend/app/services/history_db.py`, `sqlite3` estándar sin ORM. Seis tablas (`operations`, `operation_events`, `product_changes`, `previews`, `audit_errors`, `audit_warnings`) en `data/bd_mejorada_meta.sqlite3`. Política de privacidad (sección 17 del encargo): nunca se duplican las 90 columnas de un producto sin cambios, solo los campos efectivamente modificados; límite de texto configurable (`HISTORY_TEXT_MAX_LENGTH=4000`) sin truncar en silencio (solo textos 10x el límite se recortan, marcados explícitamente). BD_PRODUCTOS (el Excel) sigue siendo la única fuente maestra de productos. Detalle en `docs/EXTERNAL_AUDIT_LOG.md`.

## G. Orquestador y endpoints

`backend/app/services/safe_save_service.py`: `prepare()` (valida + arma el plan, se detiene antes de cualquier escritura mientras `WRITE_ENABLED=false`) y `execute()` (pipeline completo, con `dry_run`/`allow_replace` explícitos). Endpoints (`backend/app/api/routes/save.py`): `POST /api/save/prepare`, `POST /api/save/dry-run` (solo sobre `DRY_RUN_TARGET_PATH`, una copia aislada de configuración, nunca el original ni una ruta del usuario; solo en `APP_ENV=development|test`), `POST /api/save/commit` (**siempre 503 WRITE_DISABLED**, contrato documentado, no habilitado).

## H. Dos bugs reales encontrados y corregidos

1. **`database is locked`**: `preview_service.consume()` abría su propia sesión SQLite mientras `safe_save_service.execute()` ya tenía una transacción abierta sobre el mismo archivo -- SQLite no permite una segunda conexión de escritura mientras la primera no confirma. El manejador de errores interpretaba esto como un fallo real y disparaba un ROLLBACK innecesario después de un reemplazo que en realidad había sido exitoso. Corregido reutilizando la conexión ya abierta (`history_db.consume_preview(conn, ...)`) + `PRAGMA busy_timeout=5000` como defensa adicional.
2. **Rollback no se intentaba tras un `_Abort` deliberado**: el diseño original separaba el manejo de `_Abort` (sin rollback) del de excepciones genéricas (con rollback). Una falla de verificación POSTERIOR al reemplazo (deliberada, vía `_Abort("FAILED", ...)`) dejaba el destino corrupto sin restaurar. Corregido unificando ambos manejadores: el criterio correcto es si el reemplazo YA OCURRIÓ (`state["replacement_performed"]`), no el tipo de excepción. Ambos bugs tienen prueba de regresión (`test_execute_reemplazo_real_sobre_fixture_completa`, `test_rollback_si_la_verificacion_posterior_al_reemplazo_falla`).

## I. Pruebas ejecutadas

**340 pruebas automatizadas, 340 pasan (0 fallos)** -- 270 de Etapas 2-4 + 70 nuevas de Etapa 5 (`test_lock_service.py` 10, `test_history_db.py` 7, `test_preview_service.py` 8, `test_replace_service.py` 9, `test_temp_verification_service.py` 5, `test_vigente_service_concurrency.py` 5, `test_safe_save_service.py` 10, `test_save_api.py` 10, `test_retention_service.py` 6). Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v` → `340 passed, 20 warnings in ~460s`.

Además se ejecutó un smoke test manual end-to-end (preview real → prepare → dry-run → commit) antes de formalizar las pruebas, que confirmó el pipeline completo: `PREVIEW_CREATED → PREVIEW_VALID → WAITING_FOR_LOCK → LOCK_ACQUIRED → BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN → TEMP_VERIFIED → REPLACE_DISABLED`, con `original_modified=false` en todos los casos contra el XLSM real.

## Resultado de hashes (verificación de integridad, Etapa 5)

| Archivo | Hash inicial (Etapa 5) | Hash final (Etapa 5) | Coincide |
|---|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | idéntico | **SÍ** |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | idéntico | **SÍ** |

Verificado antes de empezar, después del smoke test manual, y después de la corrida completa de las 340 pruebas automatizadas -- **idéntico en los tres puntos de control**. No se escribió en la red ni en producción. No se ejecutó ninguna macro ni automatización COM. `openpyxl.save()` no aparece en ningún código de producción nuevo.

## Archivos creados en esta etapa

`backend/app/services/{lock_service,history_db,preview_service,temp_verification_service,replace_service,safe_save_service,retention_service}.py`; `backend/app/models/safe_save.py`; `backend/app/api/routes/save.py`; `backend/tests/{test_lock_service,test_history_db,test_preview_service,test_replace_service,test_temp_verification_service,test_vigente_service_concurrency,test_safe_save_service,test_save_api,test_retention_service}.py`; `docs/SAFE_SAVE_PIPELINE.md`; `docs/EXTERNAL_AUDIT_LOG.md`; directorios `locks/` y `data/` (con `.gitkeep`).

## Archivos modificados en esta etapa

`backend/app/services/vigente_service.py` (caché por ruta), `backend/app/services/xlsm_xml_writer.py` (`_consultar_vigente_aislado` simplificado), `backend/app/services/audit_service.py` (`rows_from_request` público), `backend/app/api/routes/audit.py` (persiste preview inmutable), `backend/app/core/config.py` (variables de Etapa 5), `backend/app/core/exceptions.py` (4 excepciones nuevas), `backend/app/main.py` (router `save` registrado), `backend/tests/test_api.py` (lista de guardia de endpoints POST actualizada), `.env`, `.env.example`, `.gitignore`, `CLAUDE.md`, `README.md`, `backend/README.md`, `docs/ARQUITECTURA_PROPUESTA.md`, `docs/REGLAS_NEGOCIO.md`, `docs/PLAN_PRUEBAS.md`, `ESTADO_PROYECTO.md` (este archivo). Los dos Excel: **sin modificar** (ver hashes arriba).

## Archivos temporales y respaldos generados por las pruebas (conservados como evidencia)

`temp/dry_run_target.xlsm` + 4 `temp/dry_run_target_tmp_*.xlsm` y `backups/dry_run_target_backup_*.xlsm` (4 archivos) -- generados por las pruebas reales de `POST /api/save/dry-run` contra `DRY_RUN_TARGET_PATH` (una copia del XLSM real, nunca el original). `data/bd_mejorada_meta.sqlite3` -- historial de todas las operaciones de prueba ejecutadas en esta etapa. Ninguno de estos archivos afecta al XLSM/ZK originales.

## Bloqueos

Ninguno que impida continuar. El reemplazo real del XLSM original sigue intencionalmente deshabilitado -- ver condiciones de habilitación en `docs/SAFE_SAVE_PIPELINE.md` sección 24.

## Riesgos

- Concurrencia de más de un administrador real todavía no probada contra producción (solo probada con locks simulados en pruebas automatizadas).
- Reemplazo atómico no probado contra una ruta UNC real (solo local) -- `os.replace()` requiere mismo volumen para ser atómico.
- Riesgo de OneDrive/proceso externo (Etapa 4) sigue sin confirmación concluyente ni mitigación estructural, solo defendido por el control de integridad repetido.
- SQLite con `busy_timeout` es suficiente para un solo administrador; más de un usuario concurrente escribiendo con frecuencia se beneficiaría de `PRAGMA journal_mode=WAL` (no implementado, documentado como mejora futura).

## Próximo paso recomendado (histórico, al cierre de Etapa 5)

1. Confirmar con el usuario si se autoriza avanzar hacia habilitar `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` para el XLSM real, y bajo qué condiciones adicionales (autenticación real, ventana de mantenimiento, etc.).
2. Diseñar la autenticación real de administrador antes de conectar `POST /api/save/commit` (hoy solo existe como contrato documentado, deshabilitado).
3. Probar el reemplazo atómico contra la ruta UNC de producción real quedará pendiente hasta que se autorice trabajar contra esa ruta.
4. Iniciar el frontend (Fase 3 de `docs/ARQUITECTURA_PROPUESTA.md` sección 20), que hasta ahora no se ha comenzado.
5. Planificar como etapa independiente la migración global de CJ:CL para las filas no tocadas (pendiente desde la Etapa 4).

---

# ETAPA 6 (2026-08-04) — Autenticación real de administrador + frontend responsive

## Objetivo de la etapa

Reemplazar el bypass de autenticación de las Etapas 2-5 por autenticación real (contraseñas con hash seguro, sesiones server-side, bloqueo por fuerza bruta) y construir el frontend React + TypeScript + Vite completo (antes inexistente): login, dashboard, búsqueda, edición/alta/híbrido de productos, auditoría previa, dry-run, historial, ayuda, estado técnico. **Sin habilitar escritura real** -- el frontend solo consume lectura, auditoría previa (en memoria) y dry-run (sobre copia aislada del servidor).

## No se repitieron las auditorías de Etapas 1-5

Se reutilizaron sin duplicar: todos los servicios de negocio (`validation_service`, `avance_service`, `ft_web_service`, `vigente_service`, `search_service`, `product_service`, `dashboard_service`, `audit_service`, `tsv_parser_service`, `hybrid_service`, `safe_save_service`, `history_db`). Ninguna regla de negocio se reimplementó en el frontend -- ver `docs/FRONTEND_ARCHITECTURE.md` sección 1.

## A. Verificación inicial de integridad

Hashes verificados en modo lectura antes de tocar cualquier código: XLSM `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` (coincide), ZK `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` (coincide). Verificados de nuevo al cierre de la etapa, tras una sesión completa de prueba manual en navegador real (login, búsqueda, edición, auditoría previa, dry-run, historial) -- **idénticos**. Re-verificados una tercera vez al cierre definitivo, después de la corrida E2E final y todas las correcciones de esta etapa (incluido el bug #4) -- **idénticos otra vez, sin ninguna diferencia en ningún momento de la etapa**.

## B. Autenticación real -- implementada

`backend/app/services/auth_service.py`, `backend/app/api/deps.py`, `backend/app/api/routes/auth.py`. Contraseñas con `hashlib.scrypt` + sal por usuario (nunca texto plano). Sesiones con tokens opacos de alta entropía (nunca JWT), el servidor solo guarda su hash con pepper (`SESSION_SECRET`). Bloqueo temporal tras `MAX_LOGIN_ATTEMPTS` (5) intentos fallidos consecutivos, liberado tras `LOGIN_LOCKOUT_MINUTES` (15). Tres tablas nuevas en `data/bd_mejorada_meta.sqlite3` (`users`, `sessions`, `login_attempts`, `CREATE TABLE IF NOT EXISTS` -- ninguna tabla de la Etapa 5 se tocó). Bootstrap del administrador inicial vía `scripts/create_admin.py` (contraseña oculta con `getpass`, nunca por argumento ni en el repo). Detalle completo en `docs/AUTHENTICATION.md`.

**Bug real encontrado y corregido:** `auth_service.login()` registraba el intento fallido dentro del `with history_db.session(...)` y lanzaba la excepción de credenciales inválidas desde ahí adentro -- el `ROLLBACK` automático del context manager (que se dispara cuando una excepción escapa del bloque) deshacía silenciosamente el registro del intento fallido recién insertado, así que el contador de intentos fallidos nunca avanzaba y el bloqueo por fuerza bruta jamás se activaba. Detectado por prueba automatizada (`test_login_incorrecto_registra_intento_fallido`), no por inspección manual. Corregido decidiendo el desenlace dentro del bloque sin lanzar ahí, y lanzando la excepción después de que el bloque termine normalmente (con `commit`). Prueba de regresión: `test_bloqueo_tras_max_intentos_fallidos`.

## C. Protección de rutas

Todos los routers de negocio (`audit`, `save`, `history`, `status`, `dashboard`, `products`, `validation`, `metadata`, y **`health` detallado**) registrados con `dependencies=[Depends(require_admin)]` en `app/main.py`. Público únicamente: `GET /` (ping mínimo) y las rutas correspondientes de `auth` (`login`, `status`; `logout` es público pero no-op sin sesión). `GET /api/status/technical` nunca devuelve hash completo ni ruta absoluta -- solo nombre de archivo y prefijo de hash, verificado por prueba automatizada.

## D. Endpoints nuevos para el frontend

`GET /api/products` (listado paginado/filtrado) + `/facets`, `GET /api/history/operations` (paginado/filtrado) + `/{operation_id}` (detalle), `GET /api/status/technical`, `POST /api/audit/parse-tsv` (diagnóstico de encabezados, reutiliza `tsv_parser_service` sin persistir nada). Detalle en `backend/README.md`.

## E. Dos bugs reales de concurrencia encontrados ejercitando la app desde el frontend real

Ninguno de los dos se había manifestado en 340 pruebas de pytest (que no generan tráfico concurrente real desde un navegador). Se encontraron probando manualmente el dashboard con Playwright (herramienta de navegador real) y se confirmaron con la suite E2E:

1. **`excel_reader.get_bd_productos_cache` sin lock**: 4 requests concurrentes (las 4 llamadas del dashboard) con la caché fría disparaban hasta 8 recargas completas de BD_PRODUCTOS en paralelo (contienda real de CPU/E-S, ~40s en vez de ~5s).
2. **`vigente_service.get_zk_cache` con la recarga fuera del lock a propósito** (decisión de diseño de la Etapa 5, documentada en el propio código): mismo problema para ZK_ORDENAMIENTO.xlsx.

Ambos corregidos con "double-checked locking" -- solo la primera hebra que detecta la caché vencida recarga; las demás esperan brevemente y reciben la misma caché ya fresca. Pruebas de regresión: `backend/tests/test_excel_reader_concurrency.py` (nuevo, 2 pruebas), `backend/tests/test_vigente_service_concurrency.py` (1 prueba nueva). Además se subió `EXCEL_CACHE_TTL_SECONDS` de 300 a 1800 en `.env`/`.env.example` -- 300s expiraba la caché a mitad de una sesión de uso normal de varios minutos, causando recargas frías perceptibles sin que el archivo hubiera cambiado. Detalle en `docs/RESPONSIVE_DESIGN.md` sección 7.

## F. Frontend -- construido

React 19 + TypeScript + Vite 8 + React Router 7 + TanStack Query 5 + React Hook Form/Zod (login) + Tailwind CSS v4. Sin librería de grilla de terceros (decisión documentada, ya alineada con `docs/ARQUITECTURA_PROPUESTA.md` sección 19 desde antes de esta etapa) -- tabla HTML nativa con `overflow-x`/`position: sticky`. Páginas: login, dashboard (indicadores clicables, rankings por marca/familia/línea), búsqueda individual y masiva, listado de productos (tabla en escritorio, tarjetas en celular), editor de producto (secciones colapsables, 31 parejas Campo/Valor con detección temprana de error, Carac/Valor, columnas calculadas de solo lectura con etiqueta "CALCULADO AUTOMÁTICAMENTE"), agregar productos (TSV + diagnóstico de encabezados), modo híbrido (clasificación + filtro), auditoría previa (panel reutilizable), dry-run (con las advertencias/confirmación exigidas y "GUARDAR EN EXCEL — PRÓXIMAMENTE" siempre deshabilitado), historial (paginado/filtrado + detalle), ayuda, estado técnico. Ver `docs/FRONTEND_ARCHITECTURE.md`.

**Desviación de alcance documentada:** el editor de productos edita UN producto a la vez (no una grilla multi-fila con virtualización, selección múltiple y deshacer por celda a través de N filas simultáneas, como describía el encargo original) -- razón detallada y próximo paso en `docs/FRONTEND_ARCHITECTURE.md` sección 7. Cubre completamente, para un producto: las 31 parejas Campo/Valor, Carac/Valor, columnas calculadas, indicador de campos modificados con restaurar individual/global, y el flujo completo auditoría previa → dry-run.

## G. Verificación visual en navegador real (Playwright, no solo Vitest/E2E automatizado)

Antes de escribir la suite automatizada, se levantaron ambos servidores reales (`backend` en `127.0.0.1:8000`, `frontend` en `127.0.0.1:5173` -- **mismo host en ambos, ver hallazgo siguiente**) y se ejercitó manualmente con un usuario administrador temporal (`qa_smoketest`, creado y eliminado en esta misma sesión, nunca persistido): login, dashboard con datos reales (7,571 productos, cifras verificadas contra las de Etapas 1-2), búsqueda individual (`241208`) y masiva, edición de un producto real con generación de auditoría previa y ejecución de un dry-run real (`PRUEBA COMPLETADA`, `Original modificado: NO`, `Reemplazo ejecutado: NO`), un alta ficticia bloqueada correctamente por VIGENTE=NO_ENCONTRADO en ZK, modo híbrido, historial (incluida la operación de dry-run recién creada, con su detalle de transiciones y cambios), ayuda, estado técnico, navegación responsive en 390px (drawer) y 1440px (sidebar). Capturas en `reports/frontend/`.

**Hallazgo real corregido durante esta verificación:** el frontend arrancó por defecto en `localhost:5173` mientras el backend estaba en `127.0.0.1:8000` -- los navegadores tratan `localhost` y `127.0.0.1` como sitios distintos para efectos de `SameSite` de cookies, así que la cookie de sesión (`SameSite=Lax`) no viajaba en las peticiones `fetch` posteriores al login (sí en el POST de login en sí, por ser navegación de nivel superior... la incoherencia causaba que el login pareciera funcionar y luego la sesión se "perdiera" en la siguiente petición). Documentado en `docs/AUTHENTICATION.md` sección 3, `frontend/README.md` y `README.md` -- la instrucción de arrancar ambos con `--host 127.0.0.1` queda explícita en toda la documentación de arranque.

## H. Pruebas ejecutadas

**Backend: 409 pruebas automatizadas, 409 pasan (0 fallos)** -- 340 de Etapas 2-5 + 69 nuevas de Etapa 6 (`test_auth_service.py` 15, `test_auth_api.py` 11, `test_authorization.py` 19, `test_listing_api.py` 9, `test_history_api.py` 7, `test_status_api.py` 3, 2 nuevas en `test_audit_api.py`, `test_excel_reader_concurrency.py` 2, 1 nueva en `test_vigente_service_concurrency.py`). Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v` → `409 passed`.

**Frontend (Vitest + React Testing Library): 35 pruebas, 35 pasan (0 fallos)** en 7 archivos (`api/client.test.ts`, `components/feedback/StateViews.test.tsx`, `features/auth/LoginPage.test.tsx`, `features/auth/ProtectedRoute.test.tsx`, `components/audit/AuditPreviewPanel.test.tsx`, `components/audit/DryRunPanel.test.tsx`, `components/layout/AppShell.test.tsx` -- nuevo, ver bug #4 más abajo).

**Frontend (Playwright E2E, proyectos `desktop-1440` y `mobile-390`, 18 pruebas × 2 = 36):** la suite está completa, correctamente configurada (`playwright.config.ts`, `e2e/global-setup.ts`/`global-teardown.ts` con usuario desechable) y **encontró y permitió corregir 2 bugs reales**: (1) el ayudante de login esperaba el `<nav>` de escritorio, que en el proyecto `mobile-390` no existe en el DOM hasta abrir el drawer -- corregido esperando el botón "Cerrar sesión" (visible en ambos layouts); (2) expuso indirectamente los dos bugs de concurrencia de la sección E, que solo se manifestaron con tráfico real de navegador.

**No se logró una corrida completa 100% limpia en esta sesión por una causa de infraestructura, no de la aplicación:** al ejecutar backend + frontend + navegador Chromium de Playwright simultáneamente en este entorno en varios intentos, el proceso de Chromium terminó con `STATUS_ACCESS_VIOLATION` (código `3221225794` = `0xC0000005`, un cierre a nivel de Windows por agotamiento de recursos) y, en otros intentos, el proceso del backend (`uvicorn`) se cerró sin ningún error propio en su log (compatible con una señal externa de terminación, no con una excepción de la aplicación) -- confirmado repetidas veces: el backend nunca imprimió una traza de error antes de dejar de responder. Corridas intermedias (antes de los dos bugs de concurrencia corregidos arriba) llegaron hasta 12-16 de 36 pasando; una corrida obtuvo solo 5 de 18 en `desktop-1440` antes de que el worker se cerrara por agotamiento de recursos.

**Corrida final (con el bug #4 -- aria-label duplicado -- ya corregido): 14 de 36 pasando en 10.6 minutos.** Las 22 fallas son, sin excepción, timeouts esperando elementos (`getByRole('button', {name: 'Cerrar sesión'})`, enlaces de navegación, `getByText('PRUEBA COMPLETADA')`) -- ninguna menciona ambigüedad de `aria-label` ni "violación de modo estricto", por lo que la corrección del bug #4 no está implicada en estas fallas; el patrón es el mismo agotamiento de recursos del entorno de verificación ya documentado (backend a 868s de CPU acumulados, decenas de procesos `chrome`/`chrome-headless-shell` huérfanos de corridas previas conviviendo en la misma máquina). Las pruebas que sí llegaron a ejecutarse pasaron correctamente, consistente con que el código funciona -- el límite es de recursos de esta máquina/entorno de verificación, no del código entregado.

**Evidencia complementaria que sí se completó al 100% con éxito** (compensa la corrida E2E automatizada incompleta): verificación manual exhaustiva en navegador real vía Playwright (sección G de esta misma etapa) cubriendo exactamente los mismos flujos que la suite automatizada (login, dashboard con datos reales, búsqueda individual/masiva, edición+auditoría previa+dry-run real con verificación de `Original modificado: NO`, alta bloqueada por ZK, historial con detalle, responsive 390px/1440px) -- **sin ningún fallo**, con 16 capturas de evidencia en `reports/frontend/`.

**Bug #4 encontrado por la propia corrida E2E (no por Vitest ni pytest):** `AppShell.tsx` tenía dos botones con el mismo `aria-label="Cerrar menú"` -- el fondo semitransparente del drawer móvil y el botón × visible. Además de la ambigüedad real para lectores de pantalla, provocaba una "violación de modo estricto" en los selectores de Playwright (`getByRole('button', {name: 'Cerrar menú'})` encontraba dos elementos). Corregido renombrando el `aria-label` del fondo a `"Descartar panel de navegación"` (frase totalmente distinta, ya que la coincidencia de nombre accesible es por subcadena). Prueba de regresión: `components/layout/AppShell.test.tsx` (2 pruebas nuevas, incluidas en el conteo de 35 de arriba).

**Recomendación para quien ejecute esta suite en un entorno normal (no este sandbox de verificación):** `npm run test:e2e` desde `frontend/` debería completarse sin los problemas de recursos descritos aquí, dado que el backend y el frontend, evaluados de forma aislada, funcionan correctamente (confirmado por las 409 pruebas de backend, las 35 de Vitest, y la verificación manual completa).

## I. Archivos creados en esta etapa

Backend: `app/services/{auth_service,listing_service,history_query_service}.py`, `app/api/deps.py`, `app/api/routes/{auth,history,status}.py`, `app/models/{auth,listing,history,status}.py`, `scripts/create_admin.py`, `backend/tests/{test_auth_service,test_auth_api,test_authorization,test_listing_api,test_history_api,test_status_api,test_excel_reader_concurrency}.py`.

Frontend (proyecto completo, antes vacío): `frontend/{package.json,vite.config.ts,eslint.config.js,.prettierrc.json,playwright.config.ts,index.html,.env.example,.env.local}`, `frontend/src/**` (app/, api/, components/, features/, pages/, types/, styles/, tests/) -- incluye `components/layout/AppShell.test.tsx` (regresión del bug #4, sección H), `frontend/e2e/**` (specs + global-setup/teardown).

Documentación: `docs/AUTHENTICATION.md`, `docs/FRONTEND_ARCHITECTURE.md`, `docs/RESPONSIVE_DESIGN.md`, `docs/USER_GUIDE.md`. Capturas: `reports/frontend/*.png` (16 archivos).

## J. Archivos modificados en esta etapa

`backend/app/main.py` (routers auth/history/status registrados, protección `require_admin` aplicada), `backend/app/core/config.py` (variables de auth, `EXCEL_CACHE_TTL_SECONDS` 300→1800), `backend/app/core/exceptions.py` (excepciones de auth), `backend/app/services/history_db.py` (tablas de auth), `backend/app/services/excel_reader.py` (lock de recarga), `backend/app/services/vigente_service.py` (lock de recarga), `backend/app/api/routes/{products,audit}.py` (listado, parse-tsv), `backend/app/models/audit.py` (`TsvParseRequest`), `backend/tests/conftest.py` (fixtures de autenticación: `client` con bypass, `real_client`, `isolated_auth_settings`, `auth_client`, `history_client`), `backend/tests/{test_api,test_audit_api,test_vigente_service_concurrency}.py`, `frontend/src/components/layout/AppShell.tsx` (corrección del bug #4, sección H), `.env`, `.env.example`, `CLAUDE.md`, `README.md`, `backend/README.md`, `docs/ARQUITECTURA_PROPUESTA.md`, `docs/PLAN_PRUEBAS.md`, `ESTADO_PROYECTO.md` (este archivo). Los dos Excel: **sin modificar** (ver hashes en la sección A).

## K. Bloqueos

Ninguno que impida continuar. El guardado real (`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`) sigue intencionalmente deshabilitado -- las condiciones de habilitación de `docs/SAFE_SAVE_PIPELINE.md` sección 24 no cambiaron en esta etapa (siguen pendientes: autenticación conectada a `commit` -- la autenticación en sí ya existe, falta conectar el endpoint; prueba de concurrencia multiusuario real; plan de migración global CJ:CL; confirmación de OneDrive; prueba sobre ruta UNC real; autorización explícita del usuario).

## L. Riesgos

- El editor de productos es de un producto a la vez, no la grilla multi-fila que describía el encargo original -- ver sección F. Si se necesita ese flujo, es trabajo adicional, no una corrección de lo entregado.
- `SESSION_SECRET` efímero por proceso en desarrollo si no se fija explícitamente -- cada reinicio del backend invalida todas las sesiones activas (documentado, no un bug; se fijó un valor en el `.env` local de esta máquina para la duración de esta etapa).
- 360px y 768px/1024px no tienen captura de evidencia dedicada (sí se probaron 390px y 1440px) -- ver `docs/RESPONSIVE_DESIGN.md` sección 2.
- No hay pruebas automatizadas de accesibilidad (axe/lighthouse) ejecutadas en esta etapa -- la accesibilidad básica (roles ARIA, foco visible, etiquetas de formulario, `aria-expanded`/`aria-modal`) se aplicó en el código pero no se auditó con una herramienta automatizada dedicada.

## M. Próximo paso recomendado

1. Confirmar con el usuario si se autoriza crear el administrador real (fuera de esta sesión, con `scripts/create_admin.py` y una contraseña real que el usuario elija -- nunca generada ni vista por el asistente).
2. Diseñar y conectar `POST /api/save/commit` cuando el usuario autorice avanzar hacia escritura real, ahora que la autenticación real ya existe como prerrequisito.
3. Si se necesita el flujo de edición multi-producto tipo grilla, planificarlo como su propio incremento (ver `docs/FRONTEND_ARCHITECTURE.md` sección 7 para el punto de partida ya preparado: `AuditPreviewPanel`/`DryRunPanel` ya aceptan lotes de N productos).
4. Capturas de evidencia en 360px/768px/1024px si se requiere el conjunto completo de puntos de referencia.
5. Auditoría de accesibilidad automatizada (axe-core u otra) si se necesita ese nivel de verificación formal.

---

# ETAPA 7 (2026-08-05) — Creación segura del administrador real, validación local de la interfaz y preparación operativa

## Objetivo de la etapa

Preparar y probar el CLI de gestión del administrador (sin crear el administrador real ni ver su contraseña), construir scripts operativos simples para iniciar/detener/diagnosticar la app en local, y ejecutar una validación operativa completa (login/dashboard/búsqueda/edición/auditoría previa/dry-run/historial) con un administrador de fixture desechable, contra el backend y frontend reales. **Sin habilitar escritura real en ningún momento.**

## No se repitieron las auditorías de Etapas 1-6

Se reutilizaron sin duplicar todos los servicios de negocio y de infraestructura existentes (`auth_service`, `safe_save_service`, `audit_service`, `preview_service`, `history_db`, `vigente_service`, etc.). No se reconstruyó el backend ni el frontend.

## A. Verificación inicial de integridad

Hashes verificados en modo lectura antes de tocar cualquier código: XLSM `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` (coincide), ZK `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` (coincide). Ningún archivo bloqueado. Re-verificados después de la suite completa de 422 pruebas backend, después del flujo de dry-run real (API + interfaz), y al cierre de la etapa — **idénticos en los cuatro puntos de control.**

## B. CLI de administrador ampliado

`scripts/create_admin.py` reescrito con subcomandos `create`/`reset-password`/`deactivate`/`activate`/`status` sobre `auth_service` (sin lógica de autenticación nueva). Contraseña siempre oculta (`getpass`), nunca por argumento, nunca impresa ni registrada. `status` nunca expone hash/sal. Detalle completo en `docs/ADMIN_MANAGEMENT.md`. **No se creó ningún administrador real** — la tabla `users` estaba vacía al inicio de la etapa y el comando exacto para que el usuario lo cree quedó documentado y mostrado, sin ejecutarse por el asistente.

## C. Scripts operativos

`scripts/_common.ps1` (helpers compartidos), `start_development.ps1`, `stop_development.ps1`, `check_status.ps1`, `run_acceptance.ps1`. Detectan la raíz del proyecto, validan `backend/.venv`/`frontend/node_modules`, verifican puertos 8000/5173, guardan PID en `logs/*.pid`, y solo detienen esos PID + sus procesos hijos reales (nunca procesos ajenos). Ver `docs/LOCAL_RUN_GUIDE.md`.

**Defecto real encontrado y corregido**: el entorno de verificación de esta sesión bloquea `Start-Process` (restricción de la herramienta de automatización, no del script). El script original, tal como se escribió inicialmente, no detectaba ese fallo y reportaba "Backend iniciado (PID )" con un PID vacío -- corregido para que ambos bloques (`backend`/`frontend`) verifiquen explícitamente el resultado de `Start-Process` y aborten con un error claro si falla, en vez de reportar un falso éxito. Detalle en `docs/ETAPA7_ACCEPTANCE_REPORT.md` sección 7.

## D. Validación end-to-end real

Con backend (`127.0.0.1:8000`) y frontend (`127.0.0.1:5173`) reales levantados y un administrador de fixture desechable (`qa_etapa7`, creado vía `auth_service` directamente -- no existe pantalla de registro --, eliminado al cierre), se ejercitaron por HTTP real y por navegador real (Playwright): login correcto/incorrecto, bloqueo tras 5 intentos fallidos, `/me`, rutas protegidas con/sin sesión, logout + invalidación, `commit` en `503` con sesión válida, dashboard con datos reales (7,571 productos), búsqueda individual y masiva, `preview-edit` de un producto real con un cambio marcado `PRUEBA-ETAPA7`, `preview-add` de un Modelo ficticio bloqueado por VIGENTE `NO_ENCONTRADO`, dry-run completo (`PREVIEW_CREATED → ... → REPLACE_DISABLED`, `original_modified=false`), historial mostrando esa operación asociada a `qa_etapa7`. Detalle completo con evidencia en `docs/ETAPA7_ACCEPTANCE_REPORT.md`.

## E. Pruebas ejecutadas

**Backend: 422 pruebas, 422 pasan (0 fallos)** -- 409 de Etapas 2-6 + 13 nuevas (`test_manage_admin_cli.py` 10, `test_write_guard.py` 3). Comando: `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` → `422 passed, 20 warnings in 344.67s`.

**Frontend (Vitest): 37 pruebas, 37 pasan** (35 de Etapa 6 + 2 nuevas: banner de modo de prueba, dry-run asociado al usuario). **Lint**: 0 errores. **Typecheck**: limpio. **Build**: exitoso.

**Playwright**: ver `docs/ETAPA7_ACCEPTANCE_REPORT.md` sección 10 y el reporte de cierre de esta sesión para el resultado exacto (aprobadas/fallidas/causa), sin inflar cifras.

## F. Capturas

11 capturas nuevas en `reports/frontend/etapa7/` (login, dashboard, historial, detalle de operación, estado técnico, buscar, editor con auditoría previa, dry-run completado, y las 3 vistas móviles). Las 16 de la Etapa 6 se conservan sin tocar.

## G. Archivos creados en esta etapa

`backend/tests/{test_manage_admin_cli,test_write_guard}.py`; `scripts/{_common,start_development,stop_development,check_status,run_acceptance}.ps1`; `docs/{ADMIN_MANAGEMENT,LOCAL_RUN_GUIDE,LOCAL_ACCEPTANCE_CHECKLIST,ETAPA7_ACCEPTANCE_REPORT}.md`; `reports/frontend/etapa7/*.png` (11 archivos).

## H. Archivos modificados en esta etapa

`scripts/create_admin.py` (reescrito con subcomandos), `frontend/src/components/layout/AppShell.test.tsx` (prueba del banner), `frontend/src/components/audit/DryRunPanel.test.tsx` (prueba del usuario asociado), `docs/AUTHENTICATION.md` (sección 8 ampliada), `docs/USER_GUIDE.md`, `docs/PLAN_PRUEBAS.md` (sección de Etapa 7), `.env.example`, `CLAUDE.md`, `README.md`, `backend/README.md`, `frontend/README.md`, `ESTADO_PROYECTO.md` (este archivo). Los dos Excel: **sin modificar**.

## I. Bloqueos

Ninguno que impida continuar. El guardado real sigue intencionalmente deshabilitado -- condiciones de habilitación sin cambios respecto a `docs/SAFE_SAVE_PIPELINE.md` sección 24, más una condición nueva y explícita de esta etapa: **debe existir primero un administrador real** (creado manualmente por el usuario) antes de que tenga sentido plantear habilitar `POST /api/save/commit`.

## J. Riesgos

- El entorno donde se ejecutó esta sesión de verificación bloquea `Start-Process`/ejecución directa de `node.exe`/`powershell.exe` anidado -- los scripts se corrigieron para no reportar falsos éxitos ante esto (sección C), pero `run_acceptance.ps1` como script único no se ejecutó de punta a punta en este entorno (sí se ejecutaron todos sus pasos por separado). Recomendado: una verificación directa del script completo en una terminal PowerShell normal del usuario.
- El administrador real todavía no existe -- el guardado real no debería habilitarse hasta que exista y se haya usado normalmente durante un tiempo.
- Playwright automatizado sigue sin una corrida 100% limpia (ver reporte de cierre) -- mismo patrón de contención de recursos ya documentado en la Etapa 6, mitigado parcialmente al reutilizar backend/frontend ya corriendo en vez de arrancarlos de cero.

## K. Próximo paso recomendado

1. El usuario ejecuta manualmente `backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin` con su contraseña real, en su propia terminal.
2. Usar la aplicación en modo de prueba (dry-run) durante un tiempo razonable con el administrador real antes de considerar habilitar escritura real.
3. Cuando se autorice avanzar hacia escritura real: diseñar y conectar `POST /api/save/commit`, definir la migración global de CJ:CL para las filas no tocadas (pendiente desde la Etapa 4), y planificar la migración final del Excel a solo BD_PRODUCTOS (sección G de la Etapa 4) según sus propias condiciones de entrada.

---

# EVALUACIÓN 2026-08-05 — Publicación remota, PWA y experiencia tipo Excel (análisis, no implementación)

## Objetivo de la sesión

Evaluar, sin implementar nada, cómo publicar BD_MEJORADA con acceso remoto (enlace convencional HTTPS, sin depender de instalar Tailscale en cada dispositivo cliente), cómo evolucionar el frontend hacia una PWA instalable, y cómo acercar "Editar"/"Agregar" a una experiencia tipo Excel (Nivel 2: operativa, no un clon completo). Incluye además una propuesta de identidad visual ("Cogito, ergo sum", paleta técnica/sobria). **Solo análisis, comparación de alternativas y documentación de una decisión propuesta — ningún servicio se desplegó, ninguna dependencia se instaló, ningún archivo de código (`backend/app/**`, `frontend/src/**`) se modificó.**

## No se repitieron las auditorías de Etapas 1-7

Se reutilizó sin duplicar todo lo ya documentado: reglas de negocio, arquitectura de guardado seguro, autenticación real, arquitectura del frontend, diseño responsive. Esta sesión solo agrega una capa de decisión sobre infraestructura/publicación/UX que no existía antes.

## A. Verificación de integridad

Hashes verificados en modo lectura al inicio y al cierre de la sesión: XLSM `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` (coincide), ZK `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` (coincide) — idénticos en ambos puntos de control. `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `VITE_ENABLE_REAL_SAVE=false`, `POST /api/save/commit` → `503` — todos verificados sin cambios respecto al cierre de la Etapa 7.

## B. Hallazgos principales

1. **Arquitectura de un solo origen (frontend + `/api` bajo el mismo dominio) queda técnicamente confirmada, no solo preferida**: la defensa CSRF actual (`docs/AUTHENTICATION.md` sección 9) depende enteramente de `SameSite=Lax`, que deja de bastar si frontend y backend quedan en subdominios distintos — publicar bajo un solo origen evita construir un mecanismo de CSRF nuevo sin necesidad real.
2. **Cloudflare Tunnel** es la alternativa principal recomendada frente a Tailscale Serve/Funnel, reverse proxy con puertos abiertos, y VPS externo — el detalle comparativo completo (con el resto de criterios pedidos: CGNAT, WebSockets, rate limiting, etc.) está en `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md`.
3. **Cero avance previo de PWA** (sin `manifest.json`, sin service worker, sin dependencia relacionada en `frontend/package.json`) — punto de partida limpio. La estrategia de caché debe ser `NetworkOnly` para toda ruta `/api/*` (nunca cachear datos de negocio ni VIGENTE) y `CacheFirst` solo para el shell estático.
4. **La hipótesis "primero PWA, Capacitor solo si hay necesidad nativa concreta" se confirma** — ninguna función pedida requiere una API nativa que el navegador no ofrezca ya.
5. **El editor actual sigue siendo de un producto a la vez** (sin cambios desde la Etapa 6, `docs/FRONTEND_ARCHITECTURE.md` sección 7); el backend (`preview-edit` con `filas: [...]`, `change_detection_service`, `tsv_parser_service`) ya soporta el caso multi-fila — la grilla tipo Excel (Nivel 2) es principalmente trabajo de frontend sobre servicios ya construidos, no de reglas de negocio nuevas. **AG Grid Community (MIT)** se propone como librería, sujeta a una prueba de concepto de licencia/accesibilidad antes de comprometerse.
6. **El pipeline de guardado seguro ya diseñado (Etapa 5) ya cubre los riesgos que introduce el acceso remoto** (reintentos, replay de preview, cortes de red) — no requiere rediseño, solo se apoya en garantías que ya existen (preview inmutable de un solo uso, verificación de integridad repetida, lock de aplicación).
7. **Faltan cabeceras de seguridad HTTP** (CSP, X-Frame-Options, Referrer-Policy, Permissions-Policy) que no existen hoy en `backend/app/main.py` — identificadas como trabajo pendiente antes de publicar, no implementadas en esta sesión.

## C. Documentos creados en esta sesión

`docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md`, `docs/PWA_AND_NATIVE_APP_OPTIONS.md`, `docs/EXCEL_LIKE_EDITING_PLAN.md`, `docs/VISUAL_IDENTITY_PROPOSAL.md`, `docs/INFRASTRUCTURE_DECISION_RECORD.md` (resumen ejecutivo y decisión consolidada — léase primero).

## D. Documentos modificados en esta sesión

`ESTADO_PROYECTO.md` (esta sección), `CLAUDE.md` (referencia breve, sin alterar ninguna regla de negocio ni restricción existente).

## E. Archivos NO modificados

Ambos Excel (hashes verificados, sin cambio), todo `backend/app/**`, todo `frontend/src/**`, `.env`, `frontend/.env.local`, todos los scripts operativos existentes. No se instaló Cloudflare, Tailscale ni ninguna dependencia nueva. No se abrió ningún puerto. No se configuró DNS. No se accedió a `\\192.168.2.30\...`.

## F. Decisiones pendientes del usuario

Lista completa y priorizada (12 puntos) en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 12 — empieza por "¿Cloudflare Tunnel sí/no?" y "¿dominio propio sí/no, y cuál?", de las que depende directamente el resto de la publicación.

## G. Próximo paso recomendado

Ninguna acción de infraestructura hasta que el usuario resuelva las decisiones pendientes (sección F). Dos frentes de bajo riesgo podrían adelantarse independientemente de esa decisión si el usuario lo autoriza por separado: la Fase A (experiencia tipo Excel) y la Fase C (build de producción del frontend) de `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 9 — ninguna depende de tener ya un dominio o Cloudflare configurado.

---

# ETAPA 8 (2026-08-05) — Grilla tipo Excel Nivel 2 (ProductExcelGrid, AG Grid Community)

## Objetivo de la etapa

Ejecutar la Fase A evaluada en la sesión anterior ("EVALUACIÓN 2026-08-05"): implementar la experiencia de edición tipo Excel Nivel 2 (grilla multi-fila editable) para Editar/Agregar/Híbrido, con AG Grid Community como base, sin activar escritura real, sin tocar Cloudflare/PWA/Capacitor/producción.

## Resumen ejecutivo

Implementación real y funcional de una grilla editable multi-fila (`ProductExcelGrid`, un solo componente reutilizado por los 3 módulos) sobre **AG Grid Community 36.1.0** (MIT), integrada en una página nueva (**Editar en grilla**, `/productos-grilla`) y como vista secundaria ("Corregir en grilla") dentro de Agregar productos y Modo híbrido, preservando intacto el flujo de texto pegado que ya existía en ambas. El editor de un solo producto y el listado de solo lectura no se tocaron. Se confirmó que AG Grid Community **no** incluye selección de rango de celdas ni portapapeles avanzado (son Enterprise) y se implementaron esas dos funciones a mano, sin ninguna dependencia ni función comercial. Escritura real permanece deshabilitada; ambos Excel permanecen bit a bit idénticos.

## No se repitió ninguna auditoría

Se reutilizaron sin cambios los servicios de negocio ya existentes y probados (`validation_service`, `avance_service`, `ft_web_service`, `vigente_service`, `audit_service`, `change_detection_service`, `hybrid_service`, `tsv_parser_service`) y los endpoints ya existentes (`GET /api/metadata/workbook`, `POST /api/audit/preview-edit|add|hybrid`, `POST /api/audit/parse-tsv`, `POST /api/save/dry-run`) — **ningún archivo de `backend/app/` se modificó en esta etapa.**

## Decisiones confirmadas — respetadas

WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT en `false`; `POST /api/save/commit` sigue `503`; el orden real de las 90 columnas (A:CL) nunca se altera, solo se reordena/oculta visualmente; Nº ORDEN/AVANCE/VIGENTE/FT.WEB son siempre de solo lectura en la grilla; los filtros de la grilla nunca cambian qué filas se envían al backend; ninguna función depende de AG Grid Enterprise.

## Librería de grilla: versión, licencia y alcance

- **Versión:** `ag-grid-community@36.1.0` + `ag-grid-react@36.1.0` (misma versión, paquete oficial de bindings React). Confirmado compatible con React 19 (`peerDependencies: react ^16.8.0 || ^17.0.0 || ^18.0.0 || ^19.0.0`) y con TypeScript ~6.0/Vite 8 ya usados en el proyecto (sin cambios de versión de ninguno de los dos).
- **Licencia:** MIT (paquete `ag-grid-community` en npm), confirmado con `npm view ag-grid-community license` antes de instalar. Ninguna dependencia `ag-grid-enterprise` se instaló ni se importó.
- **Registro de módulos:** `ModuleRegistry.registerModules([AllCommunityModule])` en `ProductExcelGrid.tsx` — `AllCommunityModule` es un agregado que **solo puede** contener módulos Community (el paquete Enterprise ni siquiera está instalado), así que es estructuralmente imposible activar una función de pago por accidente.
- **Funciones de AG Grid Community usadas:** modelo de filas del lado del cliente (`ClientSideRowModelModule`), edición de celda con editor de texto propio, navegación de teclado nativa, columnas agrupadas (`ColGroupDef`), columnas fijadas (`pinned`), redimensionado/reordenamiento de columnas, ocultar/mostrar columnas, tooltips (`TooltipModule`), filtro externo (`isExternalFilterPresent`/`doesExternalFilterPass`), theming API (`themeQuartz.withParams(...)`).
- **Funciones que Community NO incluye (confirmado, no es una suposición):** selección de rango de celdas (Range Selection) y portapapeles avanzado (Clipboard) para pegar/copiar rangos completos — son Enterprise. Implementadas a mano en esta aplicación (ver siguiente sección), sin licencia.
- **Deshacer/rehacer:** AG Grid Community incluye `UndoRedoEditModule`, pero como esta aplicación mantiene los valores en un overlay externo (no en `rowData` mutable), esa función interna no aplicaría correctamente — se implementó un histórico propio por lotes (`useGridEditState.ts`), completamente independiente de AG Grid, sin depender de ningún módulo Enterprise tampoco.

## Arquitectura de la grilla

`frontend/src/components/grid/ProductExcelGrid.tsx` es el único componente de grilla del proyecto (props: `mode` EDIT/ADD/HYBRID, `rows`, `columnHeaders`, `storageKey`, `serverIssues`, `onChangeSummary`; ref imperativo: `focusCell(rowId, logical)`, `getPayloadRows()`). Módulos de apoyo, todos en `frontend/src/components/grid/`:

- `types.ts` — tipos compartidos (`GridRow`, `CellTipoCambio`, `CellErrorInfo`).
- `cellState.ts` — `deriveCellState` (SIN_CAMBIO/MODIFICADO/BORRADO/NUEVO_VALOR, mismo criterio que `change_detection_service.py`, reimplementado solo para feedback visual) y `evaluateCampoValorPairs` (advisorio de las 31 parejas, incluye detección de hueco intermedio).
- `useGridEditState.ts` — overlay de edición + pila de deshacer/rehacer por lote, en memoria, nunca persistido.
- `useRangeSelection.ts` — selección de rango con mouse (arrastre)/teclado (Shift+flechas), sin RangeSelectionModule.
- `useGridClipboard.ts` — copiar/pegar de rangos vía eventos nativos `copy`/`paste`, deshacer/rehacer vía `Ctrl+Z`/`Ctrl+Y`, sin ClipboardModule.
- `clipboard.ts` — parseo/serialización TSV puro (sin `eval`, texto siempre literal).
- `gridPreferences.ts` — persistencia de columnas visibles/anchos/fijado en `localStorage`, namespaced por `storageKey`, sin datos de producto.
- `gridRowBuilders.ts` — convierte `Product`/filas TSV parseadas a `GridRow`, y traduce `AuditPreviewResponse` a un mapa de errores por celda para resaltar en la grilla.
- `ColumnSelectorPanel.tsx` — panel de selector de columnas (buscar, mostrar/ocultar, fijar, restablecer).
- `frontend/src/utils/gridColumnMapping.ts` — deriva nombre lógico/grupo visual por encabezado real (misma convención que `column_mapping.py`, solo presentación).

## Mapeo de las 90 columnas y grupos visuales

El orden viene siempre de `GET /api/metadata/workbook` → `encabezados` (90 columnas reales de la tabla `data`, A:CL). Se agrupan visualmente (sin reordenar) en 6 grupos, derivados automáticamente por posición real (que ya es contigua por grupo en BD_PRODUCTOS): **Identificación** (Modelo, Sku, Descripción), **Clasificación** (Marca, Familia, Subfamilia, L.Negocio, Orden), **Textos** (Aplicación, Recomendaciones, Observaciones), **Especificaciones técnicas** (Campo1..31/Valor1..31), **Características web** (Carac1..6/Valor.1..5), **Calculadas** (Nº ORDEN, AVANCE, VIGENTE, FT. WEB). CM:CO no se incluyen (`GET /api/metadata/workbook` ya las excluye, son las 3 columnas vacías fuera de tabla).

## Columnas fijas y calculadas

Modelo y SKU fijados a la izquierda por defecto; el usuario puede fijar/desfijar cualquier columna desde el selector de columnas (📌). Nº ORDEN/AVANCE/VIGENTE/FT.WEB son de solo lectura (`editable: false` en el `colDef`, verificado también con una prueba automatizada de doble clic que confirma que no aparece ningún editor), con fondo morado claro, tooltip "columna calculada automáticamente" y clase CSS dedicada. El pegado sobre una columna calculada se descarta silenciosamente por celda pero se contabiliza y se muestra en el resumen del pegado ("N celdas ignoradas: calculadas").

## Edición, navegación de teclado, copiar/pegar, borrado

Navegación con flechas/Tab/Home/End nativa de AG Grid. Edición: escribir directo reemplaza el contenido, Enter/doble clic edita conservando el valor, Escape cancela. Ceros iniciales/guiones/acentos preservados (`cellDataType: 'text'` explícito en las 90 columnas, sin inferencia automática de tipo). Copiar (Ctrl+C) y pegar (Ctrl+V) de rangos completos implementados a mano (ver arriba), con confirmación para pegados de más de 500 celdas y resumen de filas/columnas/celdas escritas/ignoradas/fuera de rango. Supr/Backspace marca BORRADO sin eliminar la fila; Modelo/SKU no se pueden borrar ni dejar vacíos (aviso visible, edición rechazada, valor anterior conservado).

## Deshacer, rehacer, restaurar, selector de columnas

Deshacer/rehacer por lote (una edición o un pegado completo = una operación) vía botones de la barra o Ctrl+Z/Ctrl+Y. "Descartar todos los cambios" limpia la sesión completa con confirmación previa. Selector de columnas: buscar por nombre, mostrar/ocultar, fijar, restablecer vista — persistido en `localStorage`, solo preferencias de interfaz.

## Filtros

Texto libre (Modelo/SKU/Descripción), Marca, Familia, L. Negocio, VIGENTE, AVANCE completo/incompleto, con errores, con cambios locales, y (solo en modo HYBRID) por clasificación. Implementados sobre `isExternalFilterPresent`/`doesExternalFilterPass` de AG Grid -- nunca alteran qué filas recorre `getPayloadRows()`.

## Edición, Agregar, Híbrido

- **Editar en grilla** (`/productos-grilla`, nueva): pegar Modelos/SKU → `busquedaMasiva` (ya existente) → productos encontrados → grilla → auditoría previa (`preview-edit`) → dry-run.
- **Agregar productos**: TSV pegado → `parse-tsv` (ya existente, ahora expone `filas` ya parseadas al frontend) → grilla ("Corregir en grilla") → `preview-add` → dry-run. El flujo de texto original se conserva intacto y funciona en paralelo.
- **Modo híbrido**: igual, con una columna fija "Estado" (EXISTENTE/NUEVO/CONFLICTIVO/DUPLICADO_EN_CARGA/INVALIDO/SIN_CAMBIOS) que se llena después de generar la auditoría (nunca editable manualmente) y un filtro por esa categoría.

## Campo/Valor y características web

Retroalimentación visual inmediata de las 31 parejas (borde rojo = CampoX sin ValorX o viceversa; borde ámbar = hueco intermedio), reimplementada en `cellState.ts` solo para UX -- la validación real sigue siendo del backend al generar la auditoría previa, y esta nunca permite continuar si `puede_guardarse=false`. Carac/Valor visibles igual que las demás columnas, sin exigir texto literal en las etiquetas.

## Auditoría previa y dry-run

`AuditPreviewPanel` ganó un prop opcional `onFocusChange` (no rompe los usos existentes que no lo pasan) -- clic en "Ver en grilla" o en una fila de cambios regresa a la grilla, hace scroll hasta la fila y enfoca la celda exacta (mapeo por `indice_original` -- el orden en que se armó el payload -- y, cuando el mensaje de error sigue el formato documentado de Campo/Valor, por el nombre de columna mencionado en el texto). El dry-run reutiliza `DryRunPanel` sin cambios.

## Identidad visual y "Cogito, ergo sum"

Paleta de `docs/VISUAL_IDENTITY_PROPOSAL.md` aplicada sobre las variables CSS ya existentes (`frontend/src/styles/index.css`, claro y oscuro) sin reescribir componentes: marfil/blanco cálido, azul petróleo (`#0F4C5C`) como color de acción, verde azulado válido, ámbar pendiente, rojo moderado error, morado discreto calculado, gris carbón texto. "Cogito, ergo sum" en el login (con "Datos que se comprenden antes de transformarse.") y una vez en el pie del sidebar de escritorio -- nunca repetido en cada pantalla, sin ninguna estética macabra.

## Accesibilidad

AG Grid expone roles ARIA de grilla (`role="grid"/"row"/"gridcell"/"columnheader"`) de forma nativa. Cada estado de celda combina color + borde + ícono (`::after`/`::before` en CSS, nunca depende solo del color) + tooltip accesible (`tooltipValueGetter`) + texto en el resumen ("N fila(s) con cambios"). Foco visible ya estaba definido globalmente (`:focus-visible`, sin cambios). **Limitación reconocida, no auditada formalmente:** no se ejecutó una auditoría de accesibilidad automatizada dedicada sobre la grilla (axe-core u otra herramienta) en esta etapa -- sigue pendiente, tal como ya lo reconocía `docs/EXCEL_LIKE_EDITING_PLAN.md` sección 2 antes de esta implementación.

## Seguridad

Sin `dangerouslySetInnerHTML`, sin `eval`/`new Function`, el contenido pegado siempre se trata como texto literal (incluido lo que empieza con `=`/`+`/`-`/`@`). `localStorage` solo guarda preferencias de columnas (nombre lógico, visible, ancho, fijado) -- nunca datos de producto, celdas editadas, contraseñas ni previews. No se agregó ninguna dependencia Enterprise. No se cambió autenticación ni cookies. No se habilitó escritura real en ningún punto.

## Rendimiento

Virtualización de filas y columnas nativa de AG Grid (`rowBuffer: 20`). `refreshCells({force:true})` se limita a las celdas actualmente renderizadas (viewport), nunca a las 500+ filas completas de un lote grande -- se dispara solo cuando cambia el overlay de edición o la selección de rango, no en cada pulsación de tecla dentro de un editor de celda (eso lo maneja el propio `<input>` de AG Grid). No se hicieron peticiones al backend por cada pulsación; la validación real solo se dispara al generar la auditoría previa (acción explícita del usuario). **No se midió formalmente con un profiler dedicado el tiempo de render a 10/100/500 filas** en esta etapa -- uso manual e interacción en pruebas E2E con lotes reales (10 filas) no mostró demoras perceptibles; medición formal con lotes de 100-500 filas queda como trabajo futuro si el volumen real de uso lo justifica.

## Pruebas backend

**426 pruebas, 425 pasaron en la primera corrida completa y la 426 (que había fallado por contención real de SQLite al correr en paralelo con Playwright) pasó al reejecutarla sola.** Ningún archivo de `backend/app/` se modificó -- es una corrida de regresión pura sobre código sin cambios. Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` → `425 passed` (+ 1 aislado `test_prepare_endpoint` → `1 passed`), sin fallos reales de negocio.

## Pruebas frontend (Vitest)

**77 pruebas, todas en verde en la corrida final** (37 de Etapas 6-7 + 40 nuevas de esta etapa): `gridColumnMapping.test.ts` (9), `cellState.test.ts` (11), `useGridEditState.test.ts` (10), `ProductExcelGrid.test.tsx` (9, montaje real de AG Grid sobre jsdom). Requirió agregar a `frontend/src/tests/setup.ts` un polyfill mínimo de `ResizeObserver` y fijar `offsetWidth`/`offsetHeight`/`clientWidth`/`clientHeight` (jsdom no calcula layout real, y AG Grid los usa para decidir qué columnas virtualizar) -- sin este ajuste, la grilla solo "veía" la primera columna en las pruebas. **Limitación honesta:** una prueba (deshacer después de editar texto) es ocasionalmente flaky en corridas repetidas por la interacción asíncrona real del editor de celda de AG Grid con `userEvent` en jsdom -- mitigada con reintentos explícitos y documentada en el propio archivo de prueba; no representa un defecto de la funcionalidad (verificado manualmente y cubierto de forma determinista por otras dos pruebas).

## Pruebas Playwright (E2E)

`frontend/e2e/grid.spec.ts` (nuevo, 4 casos × 2 proyectos): buscar+editar con teclado+auditoría+dry-run real sin tocar el Excel, selector de columnas, protección de columnas calculadas en Agregar, y mensaje de "pantalla más ancha" en celular. **Ejecutado en aislamiento (solo `grid.spec.ts`, sin el resto de la suite) 3 veces independientes: 4/4 en desktop-1440 y 1/1 aplicable en mobile-390 (los otros 3 se omiten explícitamente por diseño en celular) las 3 veces, sin ninguna falla.**

**Hallazgo real de infraestructura de pruebas (no del código de la grilla), reportado con honestidad:** al ejecutar la suite E2E **completa** (los 8 archivos de spec, ambos proyectos, ~15 minutos seguidos con `workers:1`) contra el servidor de desarrollo Vite + uvicorn de larga duración, aparecen fallos de login (`Cerrar sesión` no llega a renderizarse a tiempo) distribuidos en **todos** los archivos de spec por igual -- incluidos `auth.spec.ts`/`dashboard.spec.ts`/`search.spec.ts`/`history.spec.ts`/`responsive.spec.ts`, que esta etapa no tocó. Investigado a fondo:

1. Los procesos de desarrollo llevaban horas corriendo (desde las 10:40) y acumularon cientos de conexiones `TIME_WAIT`, con un error real en el log del backend (`sqlite3.OperationalError: database is locked` en `/api/auth/login`) -- se reiniciaron limpiamente (mismo comando que `scripts/start_development.ps1`).
2. **Tras el reinicio limpio, la corrida completa de 15 minutos volvió a fallar de forma similar** (29 fallos, todos con el mismo patrón de timeout de login), mientras que `grid.spec.ts` y `auth.spec.ts` ejecutados **solos** (2-3 minutos) pasaron de forma consistente y repetible. El patrón apunta a que el propio servidor de desarrollo Vite (modo `--dev`, no el build de producción) se degrada bajo una corrida sostenida de ~15 minutos de Playwright en este entorno concreto -- no a un defecto de la grilla ni de ninguna página tocada en esta etapa.
3. **Hallazgo adicional, no relacionado con esta etapa:** durante esa investigación se detectó una aserción latente en `auth.spec.ts` (pre-existente, no modificado en esta etapa) -- `el aviso de modo de prueba es visible en toda la aplicación`, en el proyecto `mobile-390`, usa `.getByText(...).first()`, que en el DOM real resuelve siempre al `<span>` de escritorio (`hidden ... sm:inline`, invisible en 390px) en vez del `<p>` específico de celular (`sm:hidden`) que sí está visible -- un problema de la prueba en sí, no de la aplicación (el aviso sí se ve correctamente en celular real, confirmado visualmente). No se corrigió por estar fuera del alcance de esta etapa (no se tocó `auth.spec.ts`); queda documentado aquí para que una sesión futura lo repare.

**Conclusión honesta:** la funcionalidad de la grilla está verificada y es correcta (evidencia: 3 corridas aisladas idénticas, 4/4 + 1/1, sin fallos). La suite E2E completa de 8 specs **no se logró correr limpia de punta a punta en una sola sesión de ~15 minutos en este entorno** -- se reporta así en vez de afirmar una corrida perfecta que no ocurrió. Recomendación para una sesión futura: correr E2E contra `vite preview` (build de producción) en vez del servidor de desarrollo, o dividir la suite en lotes más cortos con reinicio del servidor entre lotes.

## Experiencia escritorio/tablet/celular

Escritorio (1440px): grilla completa, columnas fijadas, filtros, selector de columnas, todo verificado por E2E real. Tablet: no se probó un ancho específico dedicado (768-1024px) -- el punto de quiebre `md` de Tailwind (768px) es el mismo usado en todo el proyecto, así que el comportamiento es el mismo salto ya documentado para el resto de la app (`docs/RESPONSIVE_DESIGN.md`), sin evidencia visual capturada específicamente en ese rango. Celular (390/360px): grilla oculta, mensaje con enlaces al editor de un producto y a la búsqueda, verificado por E2E real en el proyecto `mobile-390`.

## Capturas (validación manual)

**No se generaron capturas de pantalla dedicadas en `reports/frontend/excel-grid/` en esta corrida** -- la validación visual en esta etapa se hizo mediante ejecución real de la suite Playwright (que incluye capturas automáticas solo ante fallos, en `test-results/`) y navegación manual descrita en las secciones anteriores. Queda como pendiente menor si se requiere evidencia fotográfica formal para el checklist de aceptación (mismo patrón que `docs/ETAPA7_ACCEPTANCE_REPORT.md`).

## Archivos creados

Frontend: `src/components/grid/{types,cellState,cellState.test,useGridEditState,useGridEditState.test,useRangeSelection,clipboard,useGridClipboard,gridPreferences,gridRowBuilders,ColumnSelectorPanel,ProductExcelGrid,ProductExcelGrid.test,ProductExcelGrid.css}.{ts,tsx,css}` (14 archivos), `src/utils/gridColumnMapping.ts` + `gridColumnMapping.test.ts`, `src/api/metadata.ts`, `src/features/products/EditGridPage.tsx`, `e2e/grid.spec.ts`. Documentación: `docs/EXCEL_GRID_USER_GUIDE.md`.

## Archivos modificados

Frontend: `package.json` (+`ag-grid-community`, +`ag-grid-react`), `src/types/api.ts` (+`WorkbookMetadata`), `src/api/audit.ts` (+`filas` en `TsvParseResult`), `src/components/audit/AuditPreviewPanel.tsx` (+prop opcional `onFocusChange`), `src/components/audit/TsvPasteForm.tsx` (+prop opcional `onFilasParsed`), `src/features/add/AddProductsPage.tsx`, `src/features/hybrid/HybridPage.tsx` (ambas +sección "Corregir en grilla"), `src/app/router.tsx` (+ruta `/productos-grilla`, code-splitting con `React.lazy` de las 3 páginas de grilla), `src/components/layout/navItems.ts` (+ítem de navegación), `src/components/layout/AppShell.tsx` (+"Cogito, ergo sum" en el pie del sidebar), `src/features/auth/LoginPage.tsx` (+"Cogito, ergo sum"), `src/styles/index.css` (paleta de identidad visual), `src/tests/setup.ts` (+polyfills de layout para AG Grid en jsdom). Documentación: `docs/FRONTEND_ARCHITECTURE.md`, `docs/RESPONSIVE_DESIGN.md`, `docs/USER_GUIDE.md`, `docs/PLAN_PRUEBAS.md`, `docs/EXCEL_LIKE_EDITING_PLAN.md`, `frontend/README.md`, `README.md`, `CLAUDE.md`, este archivo. Los dos Excel: **sin modificar** (hashes idénticos, ver abajo).

## Errores y advertencias encontrados durante la implementación

1. **Bug real corregido:** `valueSetter` no forzaba repintado al RECHAZAR una edición (Modelo/SKU vacío) -- AG Grid no vuelve a pintar la celda cuando `valueSetter` devuelve `false` (asume que nada cambió), dejando visualmente el texto rechazado en vez del valor real. Corregido forzando `refreshCells` explícito en ese caso, con prueba de regresión (`ProductExcelGrid.test.tsx`, "no permite dejar Modelo vacío").
2. **Hallazgo de entorno de pruebas (no del código):** jsdom no calcula layout real (`offsetWidth`/`clientWidth` = 0 siempre) -- AG Grid usaba eso para decidir la virtualización horizontal de columnas y solo "veía" la primera columna en las pruebas hasta agregar el polyfill de dimensiones en `tests/setup.ts`.
3. **Hallazgo de entorno de pruebas (no del código):** en pruebas E2E reales, AG Grid virtualiza las columnas calculadas (al final de las 90) fuera del viewport horizontal inicial -- las pruebas usan la tecla `End` para desplazarse hasta ellas, igual que haría un usuario real.
4. **Hallazgo operativo de esta sesión (no del código):** los procesos de desarrollo local (`uvicorn`/`vite`) llevaban corriendo desde las 10:40 y, tras varias horas de pruebas sostenidas de esta sesión, acumularon cientos de conexiones `TIME_WAIT` y empezaron a fallar intermitentemente (`sqlite3.OperationalError: database is locked` en `/api/auth/login`, timeouts de login en E2E) -- se reiniciaron limpiamente con el mismo comando que usa `scripts/start_development.ps1` para completar la validación. Ningún dato se perdió, ningún Excel se abrió durante el reinicio.

## Limitaciones de AG Grid Community (resumen)

Sin Range Selection ni Clipboard avanzado nativos (implementados a mano, ver arriba); sin exportación a Excel/CSV nativa habilitada (`suppressExcelExport`/`suppressCsvExport` activos a propósito, no se pidió exportar); sin agrupación de filas ni pivoteo (no se necesitaban); el deshacer/rehacer interno de AG Grid no se usó (arquitectura de overlay externo lo hace innecesario, se construyó uno propio).

## Riesgos restantes

Sin auditoría de accesibilidad automatizada dedicada sobre la grilla; sin medición formal de rendimiento a 500 filas con profiler; una prueba de Vitest ocasionalmente flaky en jsdom (no en la funcionalidad real); tablet (768-1024px) sin captura dedicada, igual que el resto del proyecto desde la Etapa 6.

## Próximo paso recomendado

Si se requiere evidencia fotográfica formal, generar capturas dedicadas en `reports/frontend/excel-grid/` siguiendo el patrón de `docs/ETAPA7_ACCEPTANCE_REPORT.md`. Si se decide avanzar con Cloudflare Tunnel/PWA (Fases B/D de la evaluación anterior), son pasos independientes, ninguno bloqueado por esta etapa. Considerar una auditoría de accesibilidad dedicada (axe-core) sobre la grilla antes de dar por completamente cumplido ese requisito.

---

# ETAPA 9 (2026-08-05) — Vista previa de ficha técnica

## Objetivo de la etapa

Implementar una función reutilizable de vista previa de ficha técnica (`TechnicalSheetPreview`), fiel al PDF de referencia auditado en la sesión previa (`docs/TECHNICAL_SHEET_VISUAL_AUDIT.md`, `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md`), disponible desde Editar, Editar en grilla, Agregar, Modo híbrido y Auditoría previa. Decisión final del usuario: la ficha es idéntica al PDF actual, **sin logotipo gráfico SAFARI** (solo el pie textual observado en el PDF).

## Resumen de lo construido

**Backend:** `app/services/image_service.py` (resolución segura de imagen por SKU, sin indexar los repositorios completos en memoria, caché ligera con invalidación por mtime/tamaño, exclusión explícita de `_backup_originales`, validación estricta de SKU numérico), `app/models/product_image.py`, endpoints `GET /api/products/{sku}/image` (binario, `Cache-Control`/`ETag`/304, 404 estructurado) y `GET /api/products/{sku}/image/status` (metadato, siempre 200), ambos protegidos por `require_admin`. Configuración nueva en `.env`/`.env.example`: `PRODUCT_IMAGES_SAFARI_DIR`, `PRODUCT_IMAGES_AUTOPARTES_DIR`, `PRODUCT_IMAGE_EXTENSIONS`, `PRODUCT_IMAGE_CACHE_SECONDS`.

**Frontend:** `frontend/src/utils/technicalSheetMapping.ts` (único adaptador de datos, reutiliza el vocabulario de nombres lógicos ya existente en `GridRow`/`useGridEditState`/`ProductEditPage` -- nunca una copia de estado divergente), `frontend/src/components/technical-sheet/` (`TechnicalSheetPreview`, `TechnicalSheetDocument` + CSS, `ProductImage`, `TechnicalSpecificationList`, `TechnicalSheetDescriptionSections`, `TechnicalSheetFooterCharacteristics`, `PreviewReviewOverlay`, `PreviewToolbar`, `PreviewProductSelector`, `useZoom`, `useElementSize`). Integrado en `ProductEditPage` (botón "Vista previa de ficha"), `ProductExcelGrid` (botón de barra de herramientas + prop `onOpenTechnicalSheet`, sin tocar el orden A:CL ni el payload), `EditGridPage`/`AddProductsPage`/`HybridPage`, y `AuditPreviewPanel` (botón opcional "Ver ficha propuesta").

## Corrección de fidelidad real encontrada durante la implementación

`docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md`/`docs/TECHNICAL_SHEET_VISUAL_AUDIT.md` (sesión de auditoría previa) ubicaban Accesorio/Medida/Peso/Empaque/Marca en la columna izquierda del PDF. Al recontrastar contra las coordenadas X reales extraídas directamente del PDF (`x≈312pt`, dentro del rango 303.6-566.9pt de la columna derecha, no del rango 28.3-285.5pt de la izquierda) se confirmó el error de la prosa del documento anterior (los datos crudos de la auditoría sí eran correctos). Corregido en ambos documentos y en la implementación real (`TechnicalSheetDocument.tsx`/`.css`).

## Hallazgos operativos reales (no defectos de la funcionalidad)

- **Recarga de `.env` en desarrollo:** el proceso `uvicorn` ya llevaba corriendo desde antes de agregar `PRODUCT_IMAGES_*` a `.env`; `pydantic-settings` solo lee `.env` una vez por proceso y `--reload` no vigila cambios en `.env` (solo `.py`), así que el proceso viejo nunca vio la configuración nueva hasta reiniciarlo (mismo puerto/comando, sin pérdida de datos).
- **Sensibilidad de E2E a corridas largas:** cada uno de los 7 escenarios de `e2e/technical-sheet-preview.spec.ts` pasa de forma consistente ejecutado aislado o en grupos pequeños; en una corrida completa de 6-7 pruebas seguidas en un solo worker, 1-2 pueden fallar en el paso de login por timeout -- mismo patrón de sensibilidad a carga ya documentado en `docs/RESPONSIVE_DESIGN.md` sección 7 (caché fría de BD_PRODUCTOS/ZK), no relacionado con la lógica de la ficha.

## Pruebas

**466 pruebas de backend** (39 nuevas: `test_image_service.py`, `test_products_image_api.py`, + 1 endpoint agregado a `test_authorization.py`), todas en verde. **119 pruebas Vitest de frontend** (42 nuevas: `technicalSheetMapping.test.ts`, `TechnicalSheetDocument.test.tsx`, `TechnicalSheetPreview.test.tsx`), todas en verde. **7 escenarios Playwright** con capturas en `reports/frontend/technical-sheet-preview/` (producto de referencia real SKU 24928/Modelo 8100B-S/24, imagen real servida por el endpoint, selector Actual/Propuesta, zoom, panel de errores, vista móvil). Lint y typecheck de frontend limpios (0 errores).

## Verificación de integridad

Hashes de ambos Excel verificados idénticos antes y después de toda la sesión (ver sección de verificación final del cierre). `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `VITE_ENABLE_REAL_SAVE=false` sin cambios; `POST /api/save/commit` sigue `503`. No se accedió a producción, no se generó PDF, no se instaló Cloudflare/PWA/Capacitor, no se copiaron las imágenes del repositorio al proyecto, no se extrajo el logotipo del PDF.

## Archivos creados

Backend: `app/services/image_service.py`, `app/models/product_image.py`, `tests/test_image_service.py`, `tests/test_products_image_api.py`.
Frontend: `src/utils/technicalSheetMapping.ts`, `src/utils/technicalSheetMapping.test.ts`, `src/api/images.ts`, `src/components/technical-sheet/*` (11 archivos: componentes, hooks, CSS, pruebas), `e2e/technical-sheet-preview.spec.ts`.
Documentación: `docs/TECHNICAL_SHEET_PREVIEW_USER_GUIDE.md` (nuevo).
Reportes: `reports/frontend/technical-sheet-preview/*.png` (8 capturas).

## Archivos modificados

`backend/app/core/config.py`, `backend/app/core/exceptions.py`, `backend/app/api/routes/products.py`, `backend/tests/test_authorization.py`, `.env`, `.env.example`, `frontend/src/components/grid/ProductExcelGrid.tsx`, `frontend/src/components/audit/AuditPreviewPanel.tsx`, `frontend/src/features/products/ProductEditPage.tsx`, `frontend/src/features/products/EditGridPage.tsx`, `frontend/src/features/add/AddProductsPage.tsx`, `frontend/src/features/hybrid/HybridPage.tsx`, `docs/TECHNICAL_SHEET_VISUAL_AUDIT.md`, `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md`, `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`, `docs/FRONTEND_ARCHITECTURE.md`, `docs/RESPONSIVE_DESIGN.md`, `docs/USER_GUIDE.md`, `docs/PLAN_PRUEBAS.md`, `README.md`, `CLAUDE.md`, `backend/README.md`, `frontend/README.md`, este archivo.

## Próximo paso recomendado

Validar el comportamiento de la ficha con un segundo producto de referencia que tenga las 31 parejas Campo/Valor completas y/o textos sustancialmente más largos (no observable con el único PDF de referencia disponible); resolver el pixel-diff contra el PDF rasterizado si se autoriza instalar una herramienta de conversión puntual; considerar el cruce completo BD_PRODUCTOS↔repositorio de imágenes pendiente desde la auditoría anterior.

---

# CORRECCIÓN (2026-08-05) — Enrutamiento de productos con "/" en el Modelo

## Objetivo

Corregir el enrutamiento del editor individual de productos para Modelos que contienen caracteres reservados de URL, en particular "/" (caso real: Modelo `8100B-S/24`, SKU 24928, TILER, fila 4743). No consume un número de Etapa (es una corrección puntual, acotada, sobre trabajo ya completado en Etapas 6-9).

## Causa

`/productos/:modelo` (segmento de path) y `GET /api/products/by-model/{modelo}` se rompían para cualquier Modelo con "/": tanto el navegador en una recarga directa como Starlette en el backend decodifican `%2F` a `/` antes de resolver la ruta, partiendo el segmento en dos. `encodeURIComponent` en el frontend no evita esto -- el problema no es la codificación, es que un path no es el lugar correcto para un valor que puede contener el propio separador de path.

## Corrección

Modelo ahora viaja como query parameter: `/productos/editar?modelo=...` (frontend, `useSearchParams`) y `GET /api/products/by-model?modelo=...` (backend, nuevo). Utilidad centralizada `frontend/src/utils/productRoutes.ts` (`buildProductEditUrl`/`parseProductEditSearch`) -- los 4 sitios que generaban el enlace (`ProductsListPage` x2, `SearchPage` x2) se migraron a ella. Ruta antigua `/productos/:modelo` se conserva como redirección (`LegacyProductRedirect`) hacia la nueva, solo alcanzable para Modelos sin "/". Endpoint antiguo `/api/products/by-model/{modelo}` se conserva por compatibilidad, documentado en su propio docstring como limitado para Modelos con "/". Detalle completo en `docs/FRONTEND_ARCHITECTURE.md` sección 7-quater.

## Pruebas

**487 pruebas de backend** (466 previas + 21 nuevas), 486 en verde -- la única falla (`test_retention_service.py`) es un flake confirmado ajeno a esta corrección (pasa aislado y en el resto de la suite). **131 pruebas Vitest de frontend** (119 previas + 12 nuevas), todas en verde. Lint y typecheck limpios (0 errores), build de producción exitoso. **8/8 escenarios Playwright nuevos** (`product-routing.spec.ts`, 4 escenarios × 2 proyectos) con el Modelo real `8100B-S/24`, validados aislados y junto a los specs relacionados. Detalle completo, incluidos dos hallazgos preexistentes encontrados y NO corregidos por estar fuera de alcance (lock huérfano de dry-run bajo carga sostenida, ambigüedad de localizador preexistente en `search.spec.ts`), en `docs/PLAN_PRUEBAS.md` sección "Actualización (2026-08-05) — corrección de enrutamiento para Modelos con /".

## Verificación de integridad

Hashes de ambos Excel idénticos antes y después (`8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` / `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36`). `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `VITE_ENABLE_REAL_SAVE=false` sin cambios; `POST /api/save/commit` sigue `503`. No se accedió a producción, no se instaló Cloudflare/PWA/Capacitor, no se generó PDF, no se tocó `TechnicalSheetPreview`/`ProductExcelGrid` más allá de confirmar que ya usaban la utilidad centralizada correctamente (no la usaban directamente -- no navegan al editor).

## Archivos creados

`frontend/src/utils/productRoutes.ts`, `frontend/src/utils/productRoutes.test.ts`, `frontend/src/features/products/LegacyProductRedirect.tsx`, `frontend/e2e/product-routing.spec.ts`.

## Archivos modificados

`backend/app/api/routes/products.py` (endpoint `by-model` por query), `backend/tests/test_api.py` (21 pruebas nuevas), `backend/tests/test_authorization.py` (1 fila nueva), `frontend/src/app/router.tsx`, `frontend/src/features/products/ProductEditPage.tsx`, `frontend/src/features/products/ProductsListPage.tsx`, `frontend/src/features/products/SearchPage.tsx`, `frontend/src/api/products.ts`, `docs/FRONTEND_ARCHITECTURE.md`, `docs/PLAN_PRUEBAS.md`, este archivo.

## Próximo paso recomendado

Ninguno bloqueante. Deuda documentada, no bloqueante: `GET /api/products/{modelo}/vigente` y `GET /api/products/{modelo}/preview-calculations` comparten la misma limitación de path con "/" pero no los invoca ningún componente del frontend hoy; corregirlos si en el futuro se agrega algún llamador. La ambigüedad de localizador en `e2e/search.spec.ts` (búsqueda masiva) y el timeout fijo de 30s en `edit-audit-dryrun.spec.ts`/`history.spec.ts` (sensible a sesiones de prueba muy sostenidas) quedan como deuda de calidad de pruebas, no de la aplicación.

---

# FASE PWA / ORIGEN ÚNICO (2026-08-05) — no consume número de Etapa

## Objetivo

Implementar la PWA (manifest, iconos, service worker, actualización controlada) y preparar un build local de producción bajo un solo origen (FastAPI sirve el frontend compilado + la API), sin publicar el proyecto en Internet. No repite las auditorías de las Etapas 1-9.

## Verificación de integridad al iniciar

Hashes SHA-256 verificados en modo lectura antes de tocar código: XLSM `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10`, ZK `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` -- ambos coinciden exactamente con los esperados. Estado de pruebas al iniciar confirmado por ejecución real (no asumido de memoria): backend 486 pasan / 1 flake preexistente confirmado (`test_retention_service.py`) de 487; frontend 131/131.

## Arquitectura de un solo origen

`backend/app/core/static_frontend.py` (nuevo): monta `/assets` (`StaticFiles` sobre `frontend/dist/assets`) y registra un catch-all `GET /{full_path:path}` **al final** (después de todos los routers `/api/*`) que sirve cualquier archivo real de `frontend/dist` o, si no existe, `index.html` (fallback SPA). Nunca intercepta `/api/*` (lanza el 404 estándar de FastAPI, preservando la forma exacta que ya esperaba `test_by_model_path_param_con_barra_no_soportado`, prueba preexistente sin cambios). Protección de path traversal vía `relative_to`. `GET /` sirve `index.html` si el build existe, o el ping JSON original si no (modo API-only, sin romper el flujo de desarrollo existente). Ver `docs/SINGLE_ORIGIN_ARCHITECTURE.md`.

## PWA

`vite-plugin-pwa` 1.3.0 (MIT), `registerType: 'prompt'`, `NetworkOnly` explícito para `/api/*`, deshabilitada en `npm run dev`. Manifest con paleta ya aprobada (`theme_color` `#0f4c5c`, `background_color` `#f7f5f0`). Icono geométrico provisional (`scripts/generate_pwa_icons.py`, `zlib`/`struct` de la librería estándar, sin dependencia nueva, sin logotipo SAFARI). `frontend/src/components/pwa/UpdatePrompt.tsx` (aviso de actualización, con confirmación si hay cambios locales sin auditar vía `frontend/src/app/unsavedChanges.ts`), `useInstallPrompt.ts`/`InstallPwaButton.tsx` (instalación condicional), `ServerUnavailableScreen.tsx` (servidor no disponible, integrado en `AuthContext.tsx` distinguiendo "sin servidor" de "sin sesión"). Ver `docs/PWA_IMPLEMENTATION.md`.

## Seguridad

`backend/app/core/security_headers.py` (nuevo): CSP/nosniff/Referrer-Policy/Permissions-Policy/X-Frame-Options en toda respuesta (CSP exenta en `/docs`/`/redoc`, excepción documentada), `Cache-Control: no-store` por defecto en `/api/*` (respeta el que ya fija la imagen de producto), caché larga inmutable en `/assets/*`. `API_DOCS_ENABLED` (nuevo, config) apaga `/docs`/`/redoc`/`/openapi.json` para una publicación futura -- extraído como función pura `main.docs_kwargs(enabled)`, probada directamente. `GET /api/health/live`/`GET /api/health/ready` (nuevos, públicos, sin hash ni ruta) para un monitor externo futuro; `GET /api/health` sigue protegido. Ver `docs/PWA_SECURITY_MODEL.md`.

## Scripts operativos, sin PowerShell

Ninguno de los `.cmd` esperados existía antes de esta fase (confirmado por inspección directa). Creados: `CONSTRUIR_FRONTEND.cmd`, `INICIAR_BD_MEJORADA_PRODUCCION.cmd`, `ESTADO_BD_MEJORADA_PRODUCCION.cmd`, `DETENER_BD_MEJORADA_PRODUCCION.cmd` (producción local), `INICIAR_BD_MEJORADA.cmd`, `ESTADO_BD_MEJORADA.cmd`, `DETENER_BD_MEJORADA.cmd` (desarrollo), `CREAR_ADMINISTRADOR.cmd`. Descubren el PID real vía `netstat -ano` (nunca WMIC ni PowerShell), detienen árboles de proceso con `taskkill /T /F`, nunca matan un proceso ajeno. Los `.ps1` existentes se conservan sin cambios, ya no son necesarios para la operación normal. Ver `docs/LOCAL_PRODUCTION_BUILD.md`.

## Bug real encontrado y corregido

Al verificar manualmente la ficha técnica (SKU 24928) contra el build de producción real, la vista previa falló con `TypeError: Failed to construct 'URL': Invalid base URL`. Causa: `frontend/src/api/images.ts` duplicaba `BASE_URL` con `?? 'http://127.0.0.1:8000'` (no cubre cadena vacía) mientras `frontend/.env.production` deja `VITE_API_BASE_URL` vacío a propósito. Corregido centralizando `BASE_URL` en `client.ts` (`|| window.location.origin`, exportado) e importándolo desde `images.ts` -- confirmado sin otras copias del patrón roto (`grep -rn "VITE_API_BASE_URL" src`). Verificado tras reconstruir: una pestaña con un service worker ya activo siguió sirviendo el shell precacheado viejo hasta aplicar la actualización real vía `UpdatePrompt` (comportamiento esperado de `registerType: 'prompt'`, no un defecto adicional) -- una pestaña nueva cargó la versión corregida de inmediato.

## Verificación manual real (Playwright, contra el build de producción)

Con un administrador de fixture desechable `qa_pwa_20260805` (creado y eliminado en la misma sesión vía un script auxiliar en el scratchpad, nunca versionado -- mismo patrón ya aprobado en la Etapa 7, nunca el administrador real): login → dashboard → Modelo `8100B-S/24` (SKU 24928, fila 4743) vía navegación directa con recarga dura (`/productos/editar?modelo=8100B-S%2F24`) → ficha técnica con imagen real (1000×1000, `complete: true`) → grilla AG Grid (`/productos-grilla`, ambos productos encontrados, incluido el de "/", sin errores de CSP) → vista móvil (390×844) → banner de actualización real → logout. `POST /api/save/commit` confirmado `401` sin sesión (y `503` con sesión, ya cubierto por la suite automatizada). Servidor de producción detenido limpiamente al terminar (`DETENER_BD_MEJORADA_PRODUCCION.cmd`).

## Pruebas

**518 pruebas de backend totales** (487 previas + 31 nuevas: `test_static_frontend.py` 18, `test_security_headers.py` 5, `test_health_live_ready.py` 6, 2 casos agregados a `test_authorization.py`) -- **517 en verde, 1 flake preexistente ajeno confirmado** (mismo de antes de esta fase, no relacionado). **156 pruebas de frontend totales** (131 previas + 25 nuevas: `useInstallPrompt.test.ts`, `InstallPwaButton.test.tsx`, `UpdatePrompt.test.tsx`, `ServerUnavailableScreen.test.tsx`, `AuthContext.test.tsx` nuevo, `unsavedChanges.test.ts`), **todas en verde**. Lint y typecheck de frontend limpios (0 errores, solo advertencias preexistentes de `react-refresh/only-export-components`). Build de producción reproducible (`npm run build`, 225 módulos, sourcemaps deshabilitados por defecto). Detalle completo en `docs/PLAN_PRUEBAS.md` sección 29.

## Verificación de integridad final

Hashes de ambos Excel idénticos antes y después de toda la sesión (`8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` / `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36`). `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `VITE_ENABLE_REAL_SAVE=false` sin cambios; `POST /api/save/commit` sigue deshabilitado. No se instaló Cloudflare, no se configuró DNS, no se abrió ningún puerto público, no se implementó Capacitor, no se accedió a `\\192.168.2.30\...`, no se migró CJ:CL, no se eliminó ninguna hoja del Excel.

## Archivos creados

Backend: `app/core/static_frontend.py`, `app/core/security_headers.py`, `tests/test_static_frontend.py`, `tests/test_security_headers.py`, `tests/test_health_live_ready.py`.
Frontend: `src/components/pwa/UpdatePrompt.tsx`, `useInstallPrompt.ts`, `InstallPwaButton.tsx`, `ServerUnavailableScreen.tsx` (+ pruebas de cada uno), `src/app/unsavedChanges.ts` (+ prueba), `src/features/auth/AuthContext.test.tsx`, `frontend/.env.production`, `frontend/public/icons/icon-192.png`, `icon-512.png`, `apple-touch-icon.png`.
Scripts: `scripts/generate_pwa_icons.py`, `CONSTRUIR_FRONTEND.cmd`, `INICIAR_BD_MEJORADA_PRODUCCION.cmd`, `ESTADO_BD_MEJORADA_PRODUCCION.cmd`, `DETENER_BD_MEJORADA_PRODUCCION.cmd`, `INICIAR_BD_MEJORADA.cmd`, `ESTADO_BD_MEJORADA.cmd`, `DETENER_BD_MEJORADA.cmd`, `CREAR_ADMINISTRADOR.cmd`.
Documentación: `docs/PWA_IMPLEMENTATION.md`, `docs/SINGLE_ORIGIN_ARCHITECTURE.md`, `docs/LOCAL_PRODUCTION_BUILD.md`, `docs/PWA_SECURITY_MODEL.md`, `docs/PWA_INSTALLATION_GUIDE.md`, `docs/FUTURE_CLOUDFLARE_PREREQUISITES.md`.

## Archivos modificados

`backend/app/core/config.py` (`FRONTEND_DIST_DIR`, `API_DOCS_ENABLED`), `backend/app/main.py` (`docs_kwargs`, `install_security_headers`, `mount_frontend`, router público de salud, `GET /` condicional), `backend/app/api/routes/health.py` (`public_router`), `backend/tests/test_authorization.py` (2 filas nuevas), `frontend/vite.config.ts` (plugin PWA), `frontend/index.html` (meta tags PWA/iOS), `frontend/src/vite-env.d.ts` (tipos del plugin), `frontend/src/api/client.ts` (`BASE_URL` exportado), `frontend/src/api/images.ts` (reutiliza `BASE_URL`), `frontend/src/app/providers.tsx` (`UpdatePrompt`), `frontend/src/components/layout/AppShell.tsx` (`InstallPwaButton`), `frontend/src/features/auth/AuthContext.tsx` (servidor no disponible), `frontend/src/features/products/ProductEditPage.tsx`/`frontend/src/components/grid/ProductExcelGrid.tsx` (reportan a `unsavedChanges`), `.env.example`, `frontend/.env.example`, `.gitignore`, `README.md`, `CLAUDE.md`, `backend/README.md`, `frontend/README.md`, `docs/AUTHENTICATION.md`, `docs/FRONTEND_ARCHITECTURE.md`, `docs/RESPONSIVE_DESIGN.md`, `docs/USER_GUIDE.md`, `docs/PLAN_PRUEBAS.md`, `docs/LOCAL_RUN_GUIDE.md`, este archivo.

## Próximo paso recomendado

Ninguno bloqueante. Pendiente de decisión del usuario, sin ejecutar: activar Cloudflare Tunnel/dominio/Access (`docs/FUTURE_CLOUDFLARE_PREREQUISITES.md`), servicios de Windows con reinicio automático para operación 24/7, diseño definitivo del icono (hoy provisional), prueba de instalación en un iPhone físico real.

---

# Publicación remota de prueba: Tailscale Funnel (2026-08-06)

Ver el resumen completo en `CLAUDE.md` (sección "Publicación remota de prueba: Tailscale Funnel"). Resumen operativo aquí:

## Resultado

**APROBADO CON ADVERTENCIAS.** Ver detalle de la clasificación y las advertencias en el reporte final entregado al usuario en esta sesión (68 secciones). Prueba remota real ejecutada de punta a punta con Tailscale Funnel: backend + Funnel activados, URL HTTPS pública real, certificado válido, todos los flujos críticos probados (login, dashboard, Modelo `8100B-S/24`/SKU 24928, imagen, ficha, grilla, auditoría previa, dry-run, historial, logout) tanto por `curl` como por Playwright real contra la URL pública. Funnel desactivado limpiamente al terminar.

## Bloqueos reales resueltos con el usuario presente

1. Tailscale instalado pero no autenticado -- requirió login interactivo del usuario.
2. Funnel no habilitado en la política del tailnet -- requirió que el usuario lo habilitara desde la consola web de Tailscale (acción que solo un Owner/Admin puede hacer).

## Hallazgo crítico de seguridad operativa

El equipo ya tenía una configuración de **Tailscale Serve preexistente y ajena** a este proyecto (puerto 5443, alcance tailnet-only, proxy hacia `localhost:5000`) -- nunca tocada durante toda la fase. Ningún script de GTG.BIDATA usa `tailscale funnel reset`/`serve reset` (que borrarían también ese puerto) -- el apagado es siempre dirigido por puerto público (443).

## Pruebas de esta fase

**538 pruebas de backend totales** (518 previas + 20 nuevas) -- **537 en verde, 1 flake preexistente ajeno confirmado** (mismo de siempre, no relacionado). **156 pruebas de frontend, todas en verde.** **4 pruebas Playwright remotas nuevas, todas en verde contra la URL pública real** (desktop + móvil). Lint (0 errores) y typecheck limpios. Build reproducible.

## Verificación de integridad final

Hashes de ambos Excel idénticos antes y después de TODA la sesión, incluida la prueba remota real completa (login/dashboard/búsqueda/ficha/grilla/auditoría/dry-run/historial reales vía Funnel): `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` / `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36`. `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false` sin cambios. No se instaló Cloudflare, no se abrió ningún puerto del router, no se implementó Capacitor, no se accedió a producción. Funnel quedó **desactivado** al cerrar la sesión (confirmado con `curl` que la URL pública ya no responde).

## Archivos creados

Scripts: `INICIAR_GTG_BIDATA_REMOTO.cmd`, `ESTADO_GTG_BIDATA_REMOTO.cmd`, `DETENER_GTG_BIDATA_REMOTO.cmd`, `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd`, `scripts/tailscale_remote_helper.py`.
Backend: `app/core/rate_limit.py`, `tests/test_remote_security.py`.
Frontend: `playwright.remote.config.ts`, `e2e-remote/remote-smoke.spec.ts`.
Documentación: `docs/TAILSCALE_FUNNEL_DEPLOYMENT.md`, `docs/TAILSCALE_FUNNEL_SECURITY.md`, `docs/TAILSCALE_FUNNEL_OPERATIONS.md`, `docs/REMOTE_TEST_CHECKLIST.md`, `docs/REMOTE_INCIDENT_RESPONSE.md`.

## Archivos modificados

Backend: `app/core/config.py` (`ALLOWED_HOSTS`/`TRUSTED_PROXY_IPS`/`RATE_LIMIT_ENABLED`), `app/main.py` (`TrustedHostMiddleware`, `Retry-After`), `app/core/security_headers.py` (HSTS condicional), `app/core/exceptions.py` (`RateLimitExceededError`), `app/core/static_frontend.py` (`media_type` explícito), `app/api/routes/auth.py` (`_is_https`, cookie dinámica, rate limit), `app/api/routes/{audit,save,products,history,health}.py` (rate limiting), `tests/conftest.py` y `tests/test_products_image_api.py` (`base_url` del TestClient), `tests/test_static_frontend.py` (2 pruebas nuevas).
Frontend: identidad `BD_MEJORADA`→`GTG.BIDATA` en `LoginPage.tsx`, `AppShell.tsx`, `ServerUnavailableScreen.tsx`(+test), `UpdatePrompt.tsx`(+test), `InstallPwaButton.tsx`, `StatusPage.tsx`, `AddProductsPage.tsx`, `index.html`, `vite.config.ts` (manifest + exclude Vitest de `e2e-remote`), `AuthContext.test.tsx`, `e2e/auth.spec.ts`, `.env.example`/`.env.local`/`.env.production`, `package.json` (script `test:e2e:remote`).
Configuración raíz: `.env.example` (`ALLOWED_HOSTS`/`TRUSTED_PROXY_IPS`/`RATE_LIMIT_ENABLED`).
Documentación: `CLAUDE.md`, `README.md`, `backend/README.md`, `frontend/README.md`, `docs/AUTHENTICATION.md`, `docs/PWA_IMPLEMENTATION.md`, `docs/PWA_INSTALLATION_GUIDE.md`, `docs/PWA_SECURITY_MODEL.md`, `docs/PLAN_PRUEBAS.md`, `docs/USER_GUIDE.md`, este archivo.

## Próximo paso recomendado (esta fase)

Ninguno bloqueante. Pendiente de decisión del usuario: dejar Funnel apagado (estado actual) hasta la próxima sesión de prueba deliberada; considerar prueba real desde un iPhone (no ejecutada, requiere dispositivo físico); evaluar si el hallazgo de concurrencia HTTP/2 de Funnel amerita ajustar el Dashboard a consultas secuenciales en una fase futura (no urgente -- la app funciona, solo más lenta a través de Funnel).

# FASE DE MEJORA UX/RENDIMIENTO REMOTO (2026-08-06, no consume número de Etapa)

## Resumen

Corrige los 4 problemas reales reportados por el usuario tras probar por Tailscale Funnel: dashboard lento, ficha propuesta sin señalar el error exacto, búsqueda masiva que se perdía al editar y volver, e identidad visual sin modernizar. Detalle técnico completo en `CLAUDE.md` (sección con el mismo título) y en los 5 documentos nuevos (`docs/DASHBOARD_REMOTE_OPTIMIZATION.md`, `docs/TECHNICAL_SHEET_ERROR_REVIEW.md`, `docs/SEARCH_EDIT_WORKSPACE.md`, `docs/GTG_BIDATA_VISUAL_SYSTEM.md`, `docs/REMOTE_UX_ACCEPTANCE_CHECKLIST.md`).

## Medición real del problema y de la corrección (Objetivo A)

Backend real, sin red, caché ya caliente: `calcular_resumen`+4 agrupaciones = **~18.4s** (antes). `GET /api/dashboard/complete` en una sola pasada = **~3.9s** (sin caché de proceso), **~9ms** (con caché, en repeticiones). Equivalencia numérica con los 5 endpoints antiguos verificada por prueba automatizada. No se remidió por Funnel real esta sesión (Funnel no se activó).

## Verificación real en navegador (Playwright MCP, no solo pruebas automatizadas)

Con el administrador desechable `e2e_playwright_admin` (el mismo que ya usa el harness de Playwright, creado/eliminado por `frontend/e2e/global-setup.ts`/`global-teardown.ts` -- nunca el administrador real) se verificó manualmente contra los servidores de desarrollo reales: login con el diseño nuevo, dashboard consolidado con los 7.571 productos reales, búsqueda masiva con Modelos reales (incluido `8100B-S/24` con "/"), edición con Anterior/Siguiente conservando cambios en memoria, "Volver a resultados" con la lista/badges intactos, auditoría conjunta real (EDIT, 1 modificado, puede guardarse), y la ficha propuesta marcando la fila Campo4/Valor4 exacta con "Ir al campo" enfocando el campo real. Capturas en `reports/frontend/ux-improvements/` (login escritorio/móvil, dashboard escritorio/móvil, drawer móvil, auditoría conjunta, ficha con error marcado).

## Pruebas de esta fase

**549 pruebas de backend totales** (529 previas + 20 nuevas de `/api/dashboard/complete`) -- **548 en verde, 1 flake preexistente ajeno confirmado** (`test_retention_service.py`, mismo de siempre). **179 pruebas de frontend, todas en verde** (33 nuevas). Lint (0 errores) y typecheck limpios. Build de producción reproducible. Playwright: `workspace.spec.ts` (nuevo, 3 pruebas × 2 proyectos) y `technical-sheet-preview.spec.ts` (1 prueba reescrita con más cobertura) -- todas en verde en escritorio y móvil.

## Hallazgos operativos (no defectos de esta fase)

- El backend de desarrollo llevaba corriendo desde antes de esta sesión (sin `--reload`, Python global) -- reiniciado (mismo puerto, `backend/.venv`, `--reload`) para poder verificar en navegador; mismo patrón ya documentado en Etapa 9 para variables de `.env`.
- `frontend/e2e/search.spec.ts` falla de forma reproducible en el proyecto `mobile-390` (bug preexistente, no introducido aquí): su `beforeEach` hace clic en el enlace "Buscar productos" del `<nav>`, que en móvil vive dentro del drawer cerrado. `workspace.spec.ts` evita el problema navegando por URL; `search.spec.ts` no se corrigió (fuera de alcance) -- deuda para una sesión futura.
- Ejecutar `pytest` desde `backend/` en vez de la raíz del proyecto (documentada como la invocación correcta) rompe 4 pruebas de `test_xlsm_xml_writer.py` que resuelven `ZK_ORDENAMIENTO.xlsx` como ruta relativa -- confirmado como error de invocación propio de esta sesión, no una regresión; las 24 pruebas de ese archivo pasan desde la raíz.

## Verificación de integridad final

Hashes de ambos Excel idénticos antes y después de toda la sesión (verificado dos veces): `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` / `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36`. `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false` sin cambios. `POST /api/save/commit` confirmado `401` sin sesión. Tailscale Funnel no se activó en ningún momento. No se accedió a producción.

## Archivos creados

Backend: `backend/tests/test_dashboard_api.py`.
Frontend: `frontend/src/features/search/searchWorkspace.ts` (+ `.test.ts`), `frontend/src/components/technical-sheet/ReviewLayer.css`, `frontend/src/features/dashboard/DashboardPage.test.tsx`, `frontend/e2e/workspace.spec.ts`.
Documentación: `docs/DASHBOARD_REMOTE_OPTIMIZATION.md`, `docs/TECHNICAL_SHEET_ERROR_REVIEW.md`, `docs/SEARCH_EDIT_WORKSPACE.md`, `docs/GTG_BIDATA_VISUAL_SYSTEM.md`, `docs/REMOTE_UX_ACCEPTANCE_CHECKLIST.md`.
Capturas: `reports/frontend/ux-improvements/*.png`.

## Archivos modificados

Backend: `app/models/dashboard.py`, `app/services/dashboard_service.py`, `app/api/routes/dashboard.py`, `tests/test_dashboard_service.py`.
Frontend: `src/api/dashboard.ts`, `src/types/api.ts`, `src/features/dashboard/DashboardPage.tsx`, `src/utils/technicalSheetMapping.ts` (+ test), `src/components/technical-sheet/{TechnicalSpecificationList,TechnicalSheetDocument,PreviewReviewOverlay,TechnicalSheetPreview}.tsx` (+ test), `src/features/products/{SearchPage,ProductEditPage}.tsx`, `src/features/auth/AuthContext.tsx`, `src/styles/index.css`, `src/features/auth/LoginPage.tsx`, `src/components/layout/AppShell.tsx`, `frontend/e2e/technical-sheet-preview.spec.ts`.
Documentación: `CLAUDE.md`, este archivo, `README.md`, `backend/README.md`.

## Próximo paso recomendado (esta fase)

No bloqueante. Pendiente: medición real del dashboard vía Tailscale Funnel (requiere activarlo deliberadamente); ejecución de la suite Playwright completa (no solo los specs de esta fase) para descartar otros efectos de los cambios visuales; corregir el bug preexistente de `search.spec.ts` en `mobile-390`; considerar axe-core si se decide invertir en auditoría de accesibilidad automatizada.

# FASE DE CIERRE Y VERIFICACIÓN (2026-08-06, no consume número de Etapa)

Verificación rigurosa de la fase UX/rendimiento remoto anterior, sin ampliar alcance. Dictamen: **APROBADO CON OBSERVACIONES** (ver reporte completo entregado al usuario en esta sesión).

## Hallazgos nuevos de esta fase

- `POST /api/save/commit` confirmado `503 WRITE_DISABLED` con **sesión autenticada real** (cuenta desechable `verify_closure_admin`, creada y eliminada en esta misma sesión) -- antes solo se había confirmado `401` sin sesión, insuficiente como prueba.
- Medición real vía Tailscale Funnel ejecutada (antes pendiente): dashboard consolidado confirmado con **una sola petición** `/api/dashboard/complete` durante la carga inicial (verificado por red real del navegador vía Funnel), 200 OK, ~10.5s en frío (recompute forzado) / ~0.08s en caliente. `/docs`/`/redoc`/`/openapi.json` confirmados sirviendo el shell SPA (200 HTML), nunca Swagger/OpenAPI real. Funnel apagado correctamente al terminar (confirmado con curl: conexión rechazada).
- **Corrección de un hallazgo impreciso de la fase anterior:** `search.spec.ts:25` (búsqueda masiva) también falla en **desktop-1440**, no solo en móvil -- causa real: ambigüedad de localizador de Playwright (`getByText('Encontradas: 1')` coincide también con `"No encontradas: 1"` por sustring case-insensitive), reproducido de forma determinista 3/3 veces en aislamiento. La fase anterior había atribuido esto a "rate limiting" sin confirmarlo -- corregido aquí. Sigue siendo un bug preexistente de la prueba, no del código de la aplicación ni de esta fase.
- 2 pruebas nuevas de caché (`test_completo_fingerprint_cambia_si_cambia_zk`, `test_completo_no_envenena_la_cache_si_falla_a_mitad_del_calculo`) -- la primera cubre un caso que la fase anterior no había probado explícitamente (invalidación por cambio SOLO en ZK).
- 9 pruebas nuevas explícitas de ACTUAL/PROPUESTA (`TechnicalSheetPreview.test.tsx`, describe "Objetivo 4"), una por cada punto exigido salvo el punto 10 (verificado por huella SHA-256 fuera de Vitest, ver abajo).
- Accesibilidad verificada manualmente (sin axe-core, decisión explícita): teclado completo, foco visible, trampa de foco del modal, contraste medido (13.93:1 / 5.24:1 en la tarjeta de login), `prefers-reduced-motion` presente en el CSS compilado, sin desbordamiento horizontal a 320px (equivalente a zoom 400%).

## Pruebas finales de esta fase

**551 pruebas de backend, 551 en verde** (549 previas + 2 nuevas de caché), exit code 0 -- el flake preexistente de `test_retention_service.py` no se manifestó en esta corrida. **188 pruebas de frontend Vitest, 188 en verde** (179 previas + 9 nuevas del Objetivo 4). Playwright (relevante, no la suite histórica completa): desktop-1440 13/15 (1 falla preexistente confirmada, 1 omitida correctamente); mobile-390 11/15 (3 fallas preexistentes del mismo archivo `search.spec.ts`, 1 omitida correctamente) -- ninguna prueba nueva de esta o la fase anterior falla en ningún proyecto. Lint 0 errores. Typecheck limpio. Build de producción exitoso (corregido un error real: una prueba nueva usaba `node:fs`/`node:crypto` sin que `tsconfig.app.json` incluya tipos de Node -- se movió esa verificación puntual fuera de Vitest en vez de agregar `@types/node`).

## Integridad final

Hashes y tamaños idénticos a los esperados, verificados al inicio y al final: XLSM `8EF09F3F...B2E10` (6,750,582 bytes), ZK `14233C2D...DD3A36` (2,151,119 bytes). Flags: `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `DRY_RUN=true`, `VITE_ENABLE_DRY_RUN=true`, `VITE_ENABLE_REAL_SAVE=false`. Funnel apagado, confirmado con `tailscale funnel status` (solo queda el Serve preexistente ajeno en :5443, intacto). No existe repositorio git en este proyecto -- `git status`/`git diff --stat` no aplican; ver lista manual de archivos modificados en el reporte de cierre.

## Archivos modificados en esta fase

`backend/tests/test_dashboard_service.py`, `frontend/src/components/technical-sheet/TechnicalSheetPreview.test.tsx`, `docs/DASHBOARD_REMOTE_OPTIMIZATION.md`, este archivo. Artefactos operativos generados por scripts (no código): `logs/backend_remote.pid` (creado y eliminado por los scripts), `logs/backend_remote.log`, `logs/funnel_state_previo.txt`, `data/bd_mejorada_meta.sqlite3` (cuentas desechables creadas y eliminadas en esta misma sesión).

## Próximo paso recomendado

Corregir el localizador ambiguo en `search.spec.ts` (`getByText('Encontradas: 1')` -> usar `{ exact: true }` o un `data-testid`) y el `beforeEach` para abrir el drawer en móvil antes de hacer clic en "Buscar productos" -- ninguno de los dos bloquea esta fase, pero conviene resolverlos antes de confiar en `search.spec.ts` como parte de una suite de regresión automatizada.

## FASE E — Diagnóstico forense de la edición en AG Grid (2026-08-06)

Investigación diagnóstica (sin corrección especulativa) de la única observación abierta de la estabilización de pruebas: `ProductExcelGrid.test.tsx` > "restaurar celda revierte...", intermitente (~45% de fallo aislado medido). Detalle completo (flujo real, instrumentación, trazas, primera divergencia, causa raíz) en `docs/AG_GRID_EDIT_DIAGNOSTIC.md`.

**Causa raíz demostrada con trazas reales:** `userEvent.clear()` dispara un blur real sobre el editor de celda de AG Grid en jsdom (un navegador real no lo hace); `stopEditingWhenCellsLoseFocus` (configuración real e intencional de producción) cierra la sesión de edición antes de que `userEvent.type()` empiece a escribir, y las teclas siguientes compiten de forma no determinista contra el reinicio de una nueva sesión, perdiendo o aislando el primer carácter según el timing exacto. Reproducido también sin `clear()` (escribiendo directo sobre la celda) -- la causa de fondo es la ventana entre el primer carácter y la estabilización del editor, no un paso específico.

**Rama aplicada: A** (limitación demostrada de `userEvent`+jsdom+AG Grid). Ningún archivo de producción se modificó (`stopEditingWhenCellsLoseFocus` intacto). Se sustituyó el valor tecleado en las 3 pruebas de edición de texto de `ProductExcelGrid.test.tsx` (`'MarcaNueva'`, 10 caracteres) por un valor de un solo carácter (`'X'`) -- mismo contrato de producción (`valueSetter` -> `setCell` -> payload -> Deshacer), sin la ventana de carrera. `'ACME'` (el valor que Deshacer restaura) no se tocó.

**Resultado:** prueba objetivo 20/20 aislada limpia, archivo completo 5/5 limpio, Vitest completo 2/2 limpio (188 pruebas), Playwright completo 2/2 limpio en ambos proyectos (68 passed/8 skipped por diseño/0 failed cada corrida), lint (0 errores, 6 advertencias preexistentes)/typecheck/build limpios. Ningún archivo de backend se tocó -- su suite no se ejecutó, según la propia regla de la fase.

**Instrumentación:** temporal, gated (`__AG_GRID_EDIT_DIAGNOSTIC__`) en `ProductExcelGrid.tsx` + archivo de prueba temporal `__diag__.ProductExcelGrid.test.tsx` -- ambos retirados por completo, confirmado sin residuos (`grep` de `AG_GRID_DIAGNOSTIC`/`diagLog`/`__diag__`/`runId` sobre `frontend/src/`: 0 coincidencias; archivo de producción de vuelta a 813 líneas). 23 trazas JSON (todas PASS, solo datos sintéticos) conservadas en `reports/frontend/ag-grid-edit-diagnostic/`.

**Integridad:** hashes de ambos Excel (`8EF09F3F...B2E10` / `14233C2D...DD3A36`) idénticos antes y después; `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`/`VITE_ENABLE_REAL_SAVE` sin cambios (`false`); Tailscale Funnel no se activó, puerto `:5443` preexistente intacto; no existe repositorio git (`git status`/`git diff` no aplican).

## Revisión correctiva breve previa al primer despliegue (2026-08-06/07, no consume número de Etapa/Fase)

El usuario reportó un hallazgo real: `\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA` existe pero está **vacía** -- el XLSM productivo nuevo todavía no se incorporó -- y aun así el precheck de una sesión anterior había reportado `LISTO_PARA_DRY_RUN`. Ver detalle completo (causa raíz, las 3 correcciones, pruebas, validación de 6 pasos, confirmaciones finales) en `CLAUDE.md`, sección "Revisión correctiva breve previa al primer despliegue".

**Resumen ejecutivo:**
1. **Causa raíz:** `production_readiness_service.check_readiness` siempre evaluó `settings.EXCEL_PATH` (el archivo LOCAL, decisión permanente del usuario) sin declararlo en el reporte -- el `LISTO_PARA_DRY_RUN` era correcto para el entorno local, pero indistinguible de uno calculado sobre el archivo productivo.
2. **Corrección 1:** `ProductionReadinessReport.entorno` nuevo (`LOCAL_DESARROLLO`/`PRODUCCION_SIN_ARCHIVO_INCORPORADO`/`PRODUCCION_CON_ARCHIVO_INCORPORADO`) + check informativo "Archivo productivo incorporado en PRODUCTION_ROOT" independiente de a qué apunte `EXCEL_PATH`.
3. **Corrección 2:** `production_path_guard.validate_write_target`, con `ENFORCE_PRODUCTION_PATH_GUARD=true`, ahora exige en fallo cerrado: `LEGACY_EXCEL_PATH` configurado, `PRODUCTION_ROOT` configurado, `EXCEL_PATH` distinto del archivo local, dentro de `PRODUCTION_ROOT`, nombre exacto `"Información de datos técnicos.xlsm"`, y archivo existente -- cada causa embebida en el mensaje (`CAUSA: ...`). Verificado en vivo (Settings en memoria, nunca el `.env` real): `BLOQUEADO`, causa `ARCHIVO_PRODUCTIVO_NO_INCORPORADO`.
4. **Corrección 3:** interruptor nuevo `PRECHECK_ALLOW_WRITE_PROBE` (default `false`) -- el precheck deja de crear/borrar archivos de diagnóstico en `BACKUP_DIR`/`LOCK_DIR`/`TEMP_DIR` por defecto, marca `PERMISO_DE_ESCRITURA_NO_VERIFICADO` (no crítico) en vez de asumirlo.

**Pruebas:** 13 nuevas (5 en `test_production_path_guard.py`, 8 en `test_production_readiness_service.py`), más 6 y 5 pruebas existentes respectivamente actualizadas (ahora requieren `LEGACY_EXCEL_PATH`/nombre exacto/`PRODUCTION_ROOT=None` explícito -- cambios de comportamiento deliberados de esta corrección, no roturas). Suite completa: **601 recolectadas (`--collect-only`), 600 passed, 1 failed** (el mismo flake preexistente de `test_retention_service.py`) -- coincide exactamente con 588 (referencia de la fase anterior) + 13.

**Confirmaciones finales:** `BD_MEJORADA` (red) sigue vacía (0 elementos); legacy sin cambios de metadatos; hashes de ambos Excel locales idénticos; `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`/`VITE_ENABLE_REAL_SAVE` en `false` sin tocar; Tailscale Funnel apagado (solo `:5443` preexistente ajeno); sin locks ni procesos abandonados. Ningún XLSM se copió, modificó, ni se habilitó escritura real en ningún momento de esta sesión.

**Archivos modificados:** `backend/app/services/production_path_guard.py`, `backend/app/services/production_readiness_service.py`, `backend/app/models/production_readiness.py`, `backend/app/core/config.py`, `scripts/production_readiness_check.py`, `.env.example`, `backend/tests/test_production_path_guard.py`, `backend/tests/test_production_readiness_service.py`, `CLAUDE.md`, `ESTADO_PROYECTO.md`. Ningún archivo de frontend, Excel, `.env` real, ni script `.cmd` se tocó.

**Archivos modificados:** `frontend/src/components/grid/ProductExcelGrid.test.tsx`. **Archivos creados:** `docs/AG_GRID_EDIT_DIAGNOSTIC.md`, esta sección. Ver el reporte de cierre de esta fase para el detalle completo de las 4 hipótesis de corrección probadas y descartadas antes de la solución final.

## Fase 2026-08-24 — Prevención, diagnóstico y conciliación de errores de guardado desde la interfaz

**Origen:** incidente real del 2026-08-24 10:51. Un guardado sobre el XLSM productivo recorrió el pipeline COMPLETO (`PREVIEW_CREATED` → `TEMP_VERIFIED` → `READY_TO_REPLACE`) y falló solo en `os.replace()` con `[WinError 5] Acceso denegado`; el rollback falló igual (`[Errno 13] Permission denied`) y la operación `650a52b352cf4d0f8bae1665b237ca25` quedó en `UNCERTAIN_REQUIRES_RECONCILIATION`, bloqueando los guardados posteriores (`8890c5c8…` a las 11:00 y `b306f4be…` a las 11:07).

**Causa confirmada por evidencia, no por hipótesis:** el libro estaba abierto en Microsoft Excel. Excel comparte la LECTURA, así que todo el pipeline (que hasta el reemplazo solo lee) avanzó sin señales; y un renombrado sobre un destino abierto devuelve `ACCESS_DENIED` (5), no `SHARING_VIOLATION` (32), por lo que el mensaje apuntaba a permisos NTFS que no eran el problema.

### Diagnóstico forense (solo lectura, cero escrituras sobre producción)

| Evidencia | SHA-256 | Veredicto |
|---|---|---|
| `source_hash_before` registrado | `1BC7E1A1…3522` | referencia |
| Respaldo `…_backup_20260824_105119_147924.xlsm` | `1BC7E1A1…3522` | **idéntico al estado previo** |
| `…_DEFECTUOSO_20260824_105153_879586.xlsm` (instantánea tomada tras el fallo) | `1BC7E1A1…3522` | **idéntico → `os.replace()` nunca tocó el destino** |
| Temporal (resultado esperado) | `4AE55699…A63F` | válido, conservado |
| XLSM productivo actual | `49A927A0…FBCA` | ≠ todos los anteriores |
| ZK productivo | `3AECCC5C…6776` | **coincide con `zk_hash`: sin cambios** |

Celda objetivo `BY4060` (TS526043 / SKU 24208, `Valor.1`): esperada `"Regletas - Disco de 40 T"`, **encontrada `"Regletas"`** — el valor anterior. El cambio **no se aplicó**.

El archivo productivo sí cambió, pero por otra vía: `mtime` 11:00:04 (9 minutos DESPUÉS del fallo), aparición de `xl/calcChain.xml` (470 KB, que el escritor de GTG nunca produce), `vbaProject.bin` re-serializado con el mismo tamaño y CRC distinto, `sharedStrings.xml` crecido, y 59 diferencias de valor — **ninguna con fórmula, ninguna dentro del alcance de la operación** (que tocaba 1 sola celda). Firma inequívoca de un guardado desde el propio Excel.

**Clasificación: `NOT_APPLIED_SOURCE_INTACT`, confianza ALTA, acción recomendada `CERRAR_COMO_NO_APLICADA`. Diagnóstico dejado disponible en la interfaz; NO se resolvió.**

### Implementado

- **`file_availability_service.py`** — precheck no destructivo (sonda `O_RDWR` sin escribir un byte). Distingue `AVAILABLE` / `OPEN_IN_EXCEL` / `LOCKED_BY_OTHER_PROCESS` / `PERMISSION_DENIED` / `SOURCE_UNAVAILABLE` / `NETWORK_PATH_UNAVAILABLE` / `INDETERMINATE`. Integrado en `safe_save_service.execute()` en **tres** puntos (inicio, antes del respaldo, antes del reemplazo) → estado nuevo `FILE_IN_USE`, que aborta **sin consumir preview, sin respaldo, sin temporal y sin nada que reconciliar**.
- **`save_error_catalog.py`** — 19 códigos estables con mensaje al usuario, **qué NO ocurrió**, severidad, si se puede reintentar, si exige conciliación, si el archivo pudo cambiar y la acción recomendada. Fuente ÚNICA: el frontend la consume traducida, nunca la duplica.
- **`reconciliation_service.py`** — `diagnose()` (solo lectura, idempotente) y `resolve()` (única escritura, solo en la base auxiliar, **nunca en un Excel**). Clasificador determinista de reglas ordenadas sobre hashes y celdas reales; sin heurística ni inferencia probabilística.
- **`/api/admin/reconciliation/*`** (pending, diagnose, reauthenticate, resolve) y **`/api/save/check-availability`**.
- **Centro de conciliación responsive** en `/administracion/conciliacion` con asistente de cinco pasos, banner global, y detalle de operación reescrito sin rutas UNC ni excepciones de Python.
- Tablas nuevas `reconciliations` y `reconciliation_tokens` (`IF NOT EXISTS`, sin tocar ninguna existente).

### Endurecimiento de seguridad

`POST /api/save/reconciliar` **RETIRADO**. Cerraba una conciliación con una sola llamada: sin diagnóstico, sin verificar contraseña, sin token de un solo uso, sin confirmación escrita, sin comprobar la clasificación y firmando el historial con el nombre que viniera en el CUERPO de la petición. Mientras existiera, todas las barreras nuevas eran opcionales. `safe_save_service.mark_reconciled()` sigue existiendo como función de servicio para scripts locales; lo retirado es su exposición HTTP.

Conciliar exige ahora: sesión ADMINISTRADOR + contraseña actual verificada + token de un solo uso (5 min, atado a operación y usuario, consumido con `UPDATE … WHERE used_at IS NULL`) + palabra exacta `CONCILIAR` + motivo + acción compatible con la clasificación + revalidación del diagnóstico completo antes de aplicar. `INDETERMINATE` no admite ninguna acción, y no existe endpoint ni botón de forzar/ignorar/desbloquear.

### Estado de seguridad (registrado, NO modificado)

`WRITE_ENABLED=true`, `ALLOW_ORIGINAL_REPLACEMENT=true`, `DRY_RUN=false`, `ENFORCE_PRODUCTION_PATH_GUARD=true`, `PRECHECK_ALLOW_WRITE_PROBE=false`, `AUTH_ENABLED=true`, `API_DOCS_ENABLED` = default `true`, `VITE_ENABLE_REAL_SAVE=true` (build de producción). Ninguno se tocó.

### Pruebas

65 pruebas backend nuevas (17 precheck + 34 conciliación + 14 API) y 15 Vitest nuevas; 10 specs Playwright (5 escenarios × 2 viewports) creados y validados por `--list`. Vitest completo: **290/290**. Type-check y build: limpios. Lint: 0 errores.

### Documentación

Creados: `docs/ADMINISTRATIVE_RECONCILIATION.md`, `docs/FILE_LOCK_PRECHECK.md`, `docs/SMART_ERROR_HANDLING.md`, `docs/RECONCILIATION_USER_GUIDE.md`, `docs/RECONCILIATION_INCIDENT_RUNBOOK.md`. Actualizados: `CLAUDE.md`, `README.md`, `backend/README.md`, `frontend/README.md`, `docs/SAFE_SAVE_PIPELINE.md`, `docs/EXTERNAL_AUDIT_LOG.md`, `docs/AUTHENTICATION.md`, `docs/USER_GUIDE.md`, `docs/PLAN_PRUEBAS.md`, `docs/REMOTE_INCIDENT_RESPONSE.md`, este archivo.

### Pendiente para el usuario

La operación `650a52b3…` queda **diagnosticada y NO resuelta**, a propósito. La acción final la ejecuta el usuario desde GTG.BIDATA (celular incluido): `/administracion/conciliacion` → *Revisar y resolver operación* → paso 5 → **CERRAR COMO NO APLICADA**. Después, el cambio de `BY4060` requiere una **auditoría nueva** (el archivo cambió; la anterior ya no corresponde).

## Fase 2026-08-24 (continuación) — Saneamiento de calcChain: corrección permanente + aplicación real autorizada

**Origen:** durante la investigación del incidente anterior, el usuario reportó al abrir el XLSM productivo con Excel: *"Excel pudo abrir el archivo reparando o quitando el contenido que no se podía leer… Registros quitados: Fórmula de /xl/calcChain.xml parte"*.

**Diagnóstico forense (solo lectura):** clasificación `CALCCHAIN_OBSOLETO_CON_DATOS_INTACTOS`. De 22.558 entradas de `xl/calcChain.xml`: 22.555 válidas, **3 inválidas** — `CJ4060`/`CK4060`/`CL4060`, las tres por `CELDA_SIN_FORMULA`. Corresponden exactamente a la única fila (4060) tocada por el commit `EDIT` completado a las 12:39-12:40 (`BY4060: Regletas → Regletas - Disco de 40T`). Cero duplicados, XML bien formado, sin daño estructural adicional (el log de Excel reportó una única parte reparada). Datos, VBA, tabla `data`, estilos, sharedStrings, externalLinks y tema íntegros en las tres comparaciones.

**Causa raíz, línea exacta:** `backend/app/services/xlsm_xml_writer.py`, función `write_plan` — `removals.add("xl/calcChain.xml")` vivía dentro de `if appended_rows_xml:`, así que solo se aplicaba en ADD/MIXED. Todo `EDIT` que toca una fila reemplaza CJ/CK/CL (fórmula → valor) vía `_recompute_calculated_cells_for_row`, pero no entraba en esa condición: la cadena se copiaba intacta mientras las fórmulas desaparecían debajo. El defecto no se había manifestado antes porque, hasta el propio 2026-08-24 a las 11:00, el archivo productivo **nunca había tenido** `calcChain.xml` — la introdujo Excel al guardar localmente ese mismo día.

**Corrección permanente aplicada:**
- `xlsm_xml_writer.py`: eliminación de `calcChain.xml` ahora **incondicional** al modo de la operación (se aplica siempre que la parte exista en el origen).
- `app/utils/calc_chain.py` nuevo: auditoría de coherencia de la cadena contra las hojas reales (herencia del atributo `i`, celdas autocontenidas, referencias huérfanas).
- `temp_verification_service.verify_temp`: nuevo paso F que audita la cadena del temporal antes de aprobarlo — inconsistente ⇒ `TEMP_VERIFICATION_FAILED`, nunca reemplaza.
- **23 pruebas nuevas** (16 unitarias de la auditoría + 7 de integración contra el libro real), todas verdes.

**Bloqueo administrativo nuevo — mantenimiento:** `safe_save_service.lock_for_maintenance`/`check_maintenance_lock`/`release_maintenance`, estados `MAINTENANCE_LOCK`/`MAINTENANCE_RELEASED`/`BLOCKED_FOR_MAINTENANCE`. Deliberadamente **distinto** del bloqueo por reconciliación (ese es para estado incierto; este es para una corrección conocida en curso). No toca `WRITE_ENABLED` ni `ALLOW_ORIGINAL_REPLACEMENT`.

**Procedimiento controlado ejecutado, con autorización explícita en cada punto de control:**
1. `MAINTENANCE_LOCK` activado (`b3782bc2a4634a13a18166cefb136a84`, 13:34:46) — guardados normales bloqueados, lectura/búsqueda/dashboard/historial disponibles.
2. Copia saneada generada en `temp/evidencias/` mediante `xlsx_package.build_package_with_replacements(removals={"xl/calcChain.xml"})` — **nunca `openpyxl.save()`**.
3. Validación automática exhaustiva: **26/26 comprobaciones aprobadas** (única diferencia con el productivo: las 3 partes permitidas; VBA/tabla/estilos/sharedStrings/externalLinks/tema byte a byte idénticos; `BY4060` y CJ/CK/CL correctos; 7.622 productos; abre con openpyxl en ambos `data_only`).
4. **Revisión manual del usuario en Microsoft Excel: confirmada, abre sin aviso de reparación.**
5. Autorización explícita del usuario para el saneamiento productivo.
6. `calcchain_sanitization_service.run()` — operación administrativa `CALCCHAIN_SANITIZATION` (modo separado de EDIT/ADD/HYBRID), con su propio pipeline: precheck → backup → saneamiento quirúrgico → verificación exhaustiva propia (lista blanca de 3 partes) → reemplazo atómico → verificación posterior → historial. Ejecutada sobre el **archivo productivo real**: `35a3153cb1f742e49dcf2ffe96d76041`, **COMPLETED**, sin necesidad de rollback.
7. `MAINTENANCE_RELEASED` (`f3317060d99d4a5b97d6d731bf0eb722`, 15:23:37) — guardados normales habilitados de nuevo.

**Resultado verificado sobre el archivo productivo real (no una copia):**

| | |
|---|---|
| Hash antes | `43EFC5F529D25C3D7FC45D494C3EBCCFDCAACCAA25D5195E80325F866D91A0AA` |
| **Hash productivo verificado actual** | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` |
| Backup del estado previo | `Información de datos técnicos_backup_20260824_152249_732654.xlsm` |
| `xl/calcChain.xml` | Ausente, sin referencias huérfanas |
| `BY4060` | `"Regletas - Disco de 40T"` (conservado) |
| CJ4060 / CK4060 / CL4060 | `""` / `"VIGENTE"` / `"SI"`, sin `<f>` |
| Productos | 7.622 |
| ZK | Sin cambios (`3AECCC5C…`, 2026-08-22) |

**Validación funcional en GTG.BIDATA confirmada por el usuario.**

**Estado de seguridad:** sin cambios — `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`/`VITE_ENABLE_REAL_SAVE` intactos durante todo el procedimiento.

**Archivos creados:** `backend/app/utils/calc_chain.py`, `backend/app/services/calcchain_sanitization_service.py`, `backend/tests/test_calc_chain.py`, `backend/tests/test_xlsm_xml_writer_calcchain.py`, `docs/CALCCHAIN_SANITIZATION.md`, `docs/CALCCHAIN_INCIDENT_20260824.md`.

**Archivos modificados:** `backend/app/services/xlsm_xml_writer.py`, `backend/app/services/temp_verification_service.py`, `backend/app/services/safe_save_service.py`, `backend/app/services/history_db.py`, `backend/app/services/save_error_catalog.py`, `backend/app/services/reconciliation_service.py`, `backend/app/models/safe_save.py`, `backend/app/models/reconciliation.py`, `frontend/src/components/layout/ReconciliationBanner.tsx`, `frontend/src/components/audit/CommitPanel.tsx`, `frontend/src/types/api.ts`, `CLAUDE.md`, `README.md`, `backend/README.md`, `docs/SAFE_SAVE_PIPELINE.md`, `docs/XML_WRITER_PROTOTYPE.md`, `docs/PLAN_PRUEBAS.md`, `docs/ADMINISTRATIVE_RECONCILIATION.md`, este archivo.

**Archivo productivo real modificado UNA sola vez, con autorización explícita, backup verificado, verificación exhaustiva previa y sin necesidad de rollback.** El XLSM productivo NUNCA se abrió ni guardó desde Microsoft Excel durante este procedimiento; el saneamiento se hizo exclusivamente por manipulación quirúrgica del paquete ZIP.

---

## ACTUALIZAR DATA — Fase 4 (interfaz administrativa), 2026-08-27

**Checkpoint de Fase 3 (auditoría + catálogo + plan inmutable) aceptado sin repetirse.** Antes de continuar se reconstruyó el estado por Git y se recalculó en vivo el hash de ambas fuentes: XLSM `D6ED5A48CE9F6D9CF385FEDC523D35FB84F8E48B7C9F3E45C679562A2905A6A4` y ZK `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776`, **idénticos** a la referencia documentada al cierre de Fase 3. Ningún `CAMBIO_EXTERNO_NO_REGISTRADO` nuevo que reconciliar; no se detuvo la fase. No se ejecutó commit productivo ni se tocó el XLSM/ZK en ningún momento de esta sesión.

**Backend — extensión de `api/routes/actualizar_data.py` (nunca un router paralelo):**
- `GET /{analisis_id}/modos`: conteo REAL y vigente de los tres modos (`SOLO_CAMBIOS_SUSTANTIVOS`, `SOLO_NORMALIZACIONES`, `CAMBIOS_Y_NORMALIZACIONES`), con la advertencia de conteo de normalizaciones recalculada, nunca codificada.
- `GET /{analisis_id}/candidatas`: celdas seleccionables de un modo, paginadas y filtrables por clasificación, campo, marca/familia/subfamilia/línea de negocio, cambio sustantivo, normalización, destino vacío e incluido/excluido.
- `GET /{analisis_id}/productos` ganó filtros de marca/familia/subfamilia/lnegocio/`ck_cambia`/`cl_cambia` sobre el `_filtrar` ya existente (CK/CL son proyecciones por producto, no candidatas por celda).
- `POST /{analisis_id}/plan`: congela el plan inmutable. Se detectó y cerró un vacío de conexión: `update_data_plan_service.crear_plan` esperaba un `preview_id` real para que el plan fuera un preview genuino, pero nada lo generaba. El endpoint arma ahora las `filas` desde las candidatas incluidas, llama a `audit_service.preview_edit` + `preview_service.create_preview` (el mismo pipeline de `/preview`) y pasa ese `preview_id` a `crear_plan`, de modo que `plan_id === preview_id` y `DryRunPanel`/`CommitPanel` lo aceptan sin cambios.
- `GET /plan/{plan_id}` y `POST /plan/{plan_id}/revalidar`: lectura del plan y su auditoría final de tres vías (procedencia, bloqueantes, aplicables, `puede_continuar`).
- **17 pruebas nuevas** en `test_actualizar_data_api.py` (modos, filtros de candidatas, exclusión, creación/lectura de plan, revalidación, wiring `plan_id`→preview real, errores de dominio). Suite `actualizar_data` + `update_data_plan` + `update_data_fields`: 88 → 105 pruebas, todas verdes.

**Frontend:**
- Ruta movida de `/actualizar-data` a `/administracion/actualizar-data` (mismo patrón que conciliación y migración CJ/CK/CL: `ProtectedRoute` solo exige sesión; `require_admin` en el backend es la barrera real). `navItems.ts` actualizado.
- `PlanPanel.tsx` nuevo: selector de modo con conteo en vivo, filtro por clasificación, incluir/excluir productos, creación del plan inmutable, ejecución de la auditoría final (con aviso explícito cuando la procedencia trae un tramo `CAMBIO_EXTERNO_NO_REGISTRADO`, nunca confundido con una operación `COMPLETED`) y, si `puede_continuar`, el `DryRunPanel`/`CommitPanel` ya existentes reutilizados con `plan.plan_id` como `previewId`. La página de selección manual campo a campo (Fase 1/2) se conserva intacta, sin una segunda vía de escritura.
- **5 pruebas nuevas** en `PlanPanel.test.tsx`; `ActualizarDataPage.test.tsx` ajustado para mockear las cuatro funciones de API nuevas. `npm run typecheck`, `lint` y `vitest run` (26/26 en el directorio `actualizar-data`) verdes.

**Pendiente, explícitamente diferido a la siguiente sesión:** chips removibles para duplicado/colisión/solo-en-ZK (reutilizan las secciones de `/productos` en vez de una vista nueva), panel de detalle por producto con navegación anterior/siguiente, tarjetas móviles dedicadas al asistente de planes, enlace directo desde Historial al detalle de un plan, Fase 5 (dry-run aislado ejecutado por separado en los tres modos) y Fase 6 completa (Playwright, los 4 documentos nuevos de `docs/UPDATE_DATA_*`, rendimiento con las 7.622 filas reales, reporte final de 56 puntos).

**Archivos creados:** `frontend/src/features/actualizar-data/PlanPanel.tsx`, `frontend/src/features/actualizar-data/PlanPanel.test.tsx`.

**Archivos modificados:** `backend/app/api/routes/actualizar_data.py`, `backend/app/models/actualizar_data.py`, `backend/tests/test_actualizar_data_api.py`, `frontend/src/api/actualizarData.ts`, `frontend/src/app/router.tsx`, `frontend/src/components/layout/navItems.ts`, `frontend/src/features/actualizar-data/ActualizarDataPage.tsx`, `frontend/src/features/actualizar-data/ActualizarDataPage.test.tsx`, `CLAUDE.md`, este archivo.

---

## ACTUALIZAR DATA — Fase 5 (dry-run aislado por modo), 2026-08-27

**Checkpoint de Fase 4 aceptado sin repetirse** (endpoints de modos/candidatas/plan/revalidación, `plan_id` como `preview_id` real, `PlanPanel` integrado, 1.317 pruebas de backend en verde). No se ejecutó ningún reemplazo productivo ni se tocó `settings.EXCEL_PATH` en modo escritura en ningún momento de esta sesión.

**`update_data_dryrun_service.py` (nuevo):** ensayo aislado de un plan, uno por modo. Copia el XLSM a un temporal descartable en `TEMP_DIR`, revalida con `update_data_plan_service.revalidar` (tres vías contra producción, solo lectura), construye un `XmlWritePlan` con las celdas aplicables y lo escribe con el MISMO `xlsm_xml_writer.write_plan` de todo guardado real — nunca sobre el productivo, nunca reutiliza una copia entre modos, sin lock ni respaldo sobre `settings.EXCEL_PATH` (no pasa por `safe_save_service.execute`). Borra copia y salida antes de responder.

**Invariantes propias**, sobre lo que ya cubre `temp_verification_service.verify_temp`, reutilizando los analizadores de texto ya probados de la auditoría CJ/CK/CL (`resolve_layout`/`iter_raw_rows`/`formula_inventory` de `global_calculated_columns_migration_service` — ningún segundo parser de XML de hoja): Nº ORDEN y AVANCE idénticos en TODAS las filas, Modelo/Sku intactos, 90 columnas, cantidad de productos intacta, cero fórmulas, sin calcChain/externalLinks/connections, y ninguna diferencia fuera de las celdas del plan (permitiendo solo VIGENTE/FT. WEB en filas que el plan sí tocó, que es lo que el escritor recalcula).

**Historial:** tabla `update_data_dryruns` (`history_db.py`) — un registro por ensayo con hashes de la copia (nunca de producción), procedencia, contadores por naturaleza, invariantes y resultado. Tres endpoints nuevos en `actualizar_data.py`: `POST /plan/{id}/dry-run`, `GET /plan/{id}/dry-runs`, `GET /dry-run/{id}`.

**Pruebas:** `test_update_data_dryrun.py` (9 nuevas, con un libro sintético propio — `build_bd_con_tabla` — porque este es el primer flujo de ACTUALIZAR DATA que llega hasta `write_plan`, y ese exige una tabla `data` real que el fixture de Fase 3/4 no tenía): cada modo escribe solo lo suyo, partición exacta del modo combinado (unión sin intersección indebida), conflicto real bloquea sin escribir nada, producción ya en el valor propuesto no deja nada aplicable, aislamiento (copia propia por ejecución, sin temporales al terminar, hash de `settings.EXCEL_PATH` sin cambios), historial reconstruible, plan inexistente es error explícito. Más 6 pruebas de API (`test_actualizar_data_api.py`, fixture `ad_client_tabla`).

**Regresión propia detectada y corregida:** el nuevo `POST /plan/{id}/dry-run` rompía `test_api.py::test_solo_los_post_no_destructivos_conocidos_existen` (lista blanca de todo POST del OpenAPI) — se agregó a la lista con la misma explicación de por qué es seguro (nunca toca el productivo) que ya llevan los demás.

**Suite completa de backend: 1.328 aprobadas, 2 omitidas, 1 fallo — preexistente y ajeno a esta fase** (`test_dashboard_service.py::test_detalle_reporta_pareja_y_columnas_afectadas`, depende del contenido REAL de producción — "los datos reales tienen incidencias con pareja concreta" ya no se cumple —, no de código; ningún archivo de esta fase lo toca). Frontend: `PlanPanel.tsx` gana el botón "Ejecutar ensayo aislado" y su panel de resultado; `tsc --noEmit`, `eslint` y `vitest` (34 pruebas en `actualizar-data`+`api`) verdes.

**Límite conocido, explícito:** las pruebas usan un libro sintético de 3 filas, no los 7.622 productos reales — el benchmark a escala real queda para la Fase 6.

**Archivos creados:** `backend/app/services/update_data_dryrun_service.py`, `backend/tests/test_update_data_dryrun.py`, `docs/UPDATE_DATA_DRYRUN.md`.

**Archivos modificados:** `backend/app/services/history_db.py`, `backend/app/api/routes/actualizar_data.py`, `backend/app/models/actualizar_data.py`, `backend/tests/test_actualizar_data_api.py`, `backend/tests/test_api.py`, `frontend/src/api/actualizarData.ts`, `frontend/src/features/actualizar-data/PlanPanel.tsx`, este archivo.

---

## ACTUALIZAR DATA — Fase 6 (cierre: filtros, Playwright, benchmark real, reporte final), 2026-08-27

**Checkpoint de Fase 5 aceptado sin repetirse.** 1.328 pruebas de backend
verdes, 1 fallo preexistente y ajeno (`test_dashboard_service.py`, depende de
datos reales de producción, no de código de esta fase). Ningún reemplazo
productivo en ningún momento de esta fase.

**Filtros completados:** el chip "Errores de fuente" (`ERROR_DE_FUENTE`) ya
existía en `_SECCIONES` y en el tipo de TypeScript pero faltaba como chip en
`ActualizarDataPage` — se agregó. El chip "Solo en ZK" se investigó y se
descartó a propósito: `analizar()` nunca crea un `ProductoComparado` para una
clave que solo está en ZK (se cuenta para el resumen y se deja aparte para el
flujo existente «Agregar productos»); agregar ese chip habría sido una vista
nueva disfrazada de filtro, exactamente lo que la nota de Fase 4 pedía evitar.

**Tarjetas de candidatas** en `PlanPanel` ganaron una tarjeta por producto con
los campos afectados como etiquetas, en vez de una fila plana — funciona
igual en escritorio y en el drawer móvil (mismo layout de lista, sin tabla).

**Aviso de duración real** en "Ejecutar ensayo aislado": antes no decía
cuánto podía tardar; ahora avisa explícitamente con la cifra medida (~8 min
para 491 celdas) para que no se confunda con un botón colgado.

**Benchmark real (7.622 productos, XLSM y ZK productivos, solo lectura salvo
la copia descartable del ensayo):**

| Paso | Resultado medido |
|---|---|
| `analizar()` | 6,64 s |
| `crear_plan()` en aislado (SOLO_CAMBIOS_SUSTANTIVOS, 426 productos, 491 celdas) | 0,33 s |
| `ejecutar()` (ensayo aislado) | **506,3 s (~8,4 min)**, `resultado=OK`, todas las invariantes en verde, ~396 MB de pico |

El botón real "Crear plan inmutable" arma antes un preview completo
(`build_rows_from_selection` → `preview_edit` → `create_preview`): ~9,7 s en
Python puro, pero de punta a punta por el navegador varió entre 6,8 s y más
de 90 s en corridas distintas sin cambios de código — la fuente en un
recurso de red (`\\192.168.2.30\...`) tiene latencia variable, no es un
defecto de esta fase (mismo patrón ya documentado en `edit-audit-dryrun.spec.ts`).

Hash del XLSM real idéntico antes y después. **Hallazgo real, no un defecto
de esta fase:** `xlsm_xml_writer.write_plan` reasigna la hoja completa
(~14 MB) por cada celda (`sheet_xml = _set_cell_global(...)`, strings
inmutables) y recalcula CJ/CK/CL por cada fila tocada — adecuado para el modo
por defecto (cientos de celdas) pero impracticable, sin medir, para
normalizaciones a escala (~14.143 celdas, del orden de horas por
extrapolación). Detalle y recomendación en `docs/UPDATE_DATA_DRYRUN.md`.

**Playwright, 12 escenarios reales** (`e2e/actualizar-data.spec.ts`), contra
el backend real en `desktop-1440` y `mobile-390`: navegación por menú
(drawer móvil), análisis con conteo cruzado contra la API, los tres modos con
conteo real, filtrar/excluir candidatas, crear plan (hash SHA-256 real de 64
caracteres), auditoría final, ensayo aislado real (nunca reclama un
"COMPLETED", hash del XLSM sin cambios), repetirlo dispara una ejecución
nueva, y la selección manual (Fase 1/2) sigue exigiendo al menos una celda.
Encontrado y corregido en el camino: el backend en vivo del puerto 8000
llevaba corriendo desde antes de esta sesión sin las rutas de Fase 4/5 (sin
`--reload`) — se reinició con autorización explícita del usuario.

**Suite completa de backend sin cambios de esta fase** (los ajustes fueron
solo en `_SECCIONES` y en el frontend); vitest de `actualizar-data` + `api`:
26 pruebas verdes con la tarjeta nueva.

**Documentación:** cuarto documento nuevo de `docs/UPDATE_DATA_*`
(`UPDATE_DATA_USER_GUIDE.md`, guía para el administrador) — completa el
grupo (`_AUDIT`, `_FIELD_MAPPING`, `_DRYRUN`, `_USER_GUIDE`). Reporte final de
56 puntos en `docs/UPDATE_DATA_REPORTE_FINAL.md`, cubriendo Fases 3 a 6.

**Diferido explícitamente, con motivo documentado en el reporte final:**
detalle de producto con navegación anterior/siguiente (no existe hoy ninguna
vista de un solo producto en esta pantalla — sería una vista nueva, no
completar una a medias) y el enlace Historial → plan (la página Historial
lista `operations`/reemplazos reales; un plan o un ensayo de ACTUALIZAR DATA
nunca crea una fila ahí por diseño, y hoy no existe ningún plan aplicado de
verdad que enlazar — el backend ya expone `GET /plan/{id}`, `GET
/dry-run/{id}` y `GET /plan/{id}/dry-runs` para cuando haga falta).

**Archivos creados:** `frontend/e2e/actualizar-data.spec.ts`,
`docs/UPDATE_DATA_USER_GUIDE.md`, `docs/UPDATE_DATA_REPORTE_FINAL.md`.

**Archivos modificados:** `backend/app/api/routes/actualizar_data.py`,
`frontend/src/api/actualizarData.ts`,
`frontend/src/features/actualizar-data/ActualizarDataPage.tsx`,
`frontend/src/features/actualizar-data/PlanPanel.tsx`,
`docs/UPDATE_DATA_DRYRUN.md`, `CLAUDE.md`, este archivo.

## FASE 2026-08-27 — ESCRITOR XML POR LOTE, PARTICIÓN DE MODOS Y CIERRE DE ADVERTENCIAS

**Producción NO fue modificada.** XLSM y ZK con el mismo SHA-256 antes y
después de toda la fase. Cero `replacement_performed`, cero commits
productivos, cero migraciones. Todas las escrituras ocurrieron sobre copias
descartables.

### Estado inicial reconstruido (Fase A)

| Qué | Valor |
|---|---|
| XLSM vivo | `EB62673A25BADC97BEA657A75B7867D527163FE9307EFA3452EF98A865302F1D` |
| ZK vivo | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` (sin cambios) |
| Última operación con reemplazo | `0c583c56…` HYBRID **COMPLETED**, 2026-08-27 15:11, usuario JOLARTE |
| Conciliaciones pendientes | ninguna (la única, del 2026-08-24, está `RECONCILED`) |
| Mantenimiento | `MAINTENANCE_RELEASED` |

**La «contradicción de hashes» del encargo no era un conflicto de estado:**
`EB62673A…D722C29F` empalma el prefijo del hash actual con el sufijo del cierre
del 2026-08-25 (`B9C843FF…D722C29F`). `D6ED5A48…` era correcto en la Fase 4 y
lo superó una operación legítima seis horas después.

**Sí existe un tramo `CAMBIO_EXTERNO_NO_REGISTRADO`** entre `82BC23C3…`
(25/08 17:33) y `EA1C4E7A…` (27/08 09:55): alguien guardó el libro fuera de
GTG.BIDATA. El `E51DB86F…` que aparece en esa ventana **no es producción** —
sale de una fixture de pytest; distinguirlo exige mirar `source_path` y
`usuario`, no sólo el hash.

**Suite huérfana detenida con autorización explícita del usuario:** la corrida
de Playwright de la sesión anterior seguía viva (38 min, 5 ensayos, un plan
creado a las 19:45) y era dueña del backend `:8000` y de Vite `:5173`. Sus
resultados estaban superados y contaminaba toda medición (los ensayos habían
pasado de 527 s a 1000 s por la carga concurrente).

### El escritor por lote

`xlsm_xml_writer.write_plan_batch`: carga la hoja una vez, la indexa por filas
(`_BatchSheet`), aplica cada celda sobre el texto **local** de su fila (~2 KB) y
serializa una vez. No cambia ninguna regla — reutiliza la construcción de
celdas, la política de identificadores, la validación de columnas y
avance/vigente/ft_web.

| | `write_plan` | `write_plan_batch` |
|---|---|---|
| 491 celdas / 164 filas | **119,03 s** | **10,37 s** |
| Segundos por fila | 0,726 | 0,063 |

**11,5×**, con los dos paquetes byte a byte idénticos entrada por entrada.
Cargar + indexar + serializar los 11,9 MB cuesta 0,2 s.

`write_plan` se conserva **intacto**: sigue siendo el escritor de todo
reemplazo productivo real y es el oráculo de las pruebas de equivalencia.

### Los tres modos, completos y a escala real

| Modo | Celdas / filas | Ensayo | Resultado |
|---|---|---|---|
| `SOLO_CAMBIOS_SUSTANTIVOS` | 491 / 426 | **76,5 s** (era 506,3 s, 6,6×) | OK |
| `SOLO_NORMALIZACIONES` | 14.143 / 7.216 | **353,4 s** | OK |
| `CAMBIOS_Y_NORMALIZACIONES` | 14.634 / 7.257 | **361,4 s** | OK |

0 conflictos, 0 celdas omitidas, 0 invariantes rotas en los tres. Ya no hay
ningún modo impracticable — era la advertencia principal que quedaba abierta.

**Partición demostrada por identidad de celda** (clave, Modelo, SKU, fila,
campo, valor anterior, valor propuesto, clasificación), no por conteos:
intersección vacía y unión exacta. 491 + 14.143 = 14.634, también en las celdas
realmente escritas.

### Prueba de dashboard estabilizada

`test_detalle_reporta_pareja_y_columnas_afectadas` estaba **en rojo en HEAD**,
por dato limpio y no por regresión: exigía que producción *contuviera*
incidencias con pareja concreta, y hoy quedan 7, todas
`NO_TECHNICAL_SPECIFICATIONS` (código de PRODUCTO, sin número de pareja por
definición). Se reemplazó por una fixture sintética que conserva la garantía
real —el mapeo `numero_pareja=N → CampoN/ValorN`— sin depender del dato vivo.
**La aserción no se relajó.**

### Interfaz

`DetalleProductoPlan`: detalle de un producto del plan con navegación
anterior/siguiente, valor Actual vs Propuesto por campo, rotulado de valores
invisibles e inclusión/exclusión desde el propio detalle. Era uno de los
pendientes diferidos de la Fase 6. Apilado, sin tabla horizontal: legible en
390 px.

### Correcciones de documentación

Varios documentos afirmaban que `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`
estaban «ambos en `false`». **Es falso** desde el primer despliegue productivo
del 2026-08-07: los dos están en `true`. Lo que impide aplicar un plan de
ACTUALIZAR DATA a producción no son esos interruptores, sino que **no existe el
endpoint**.

### Archivos creados

`backend/app/services/` (ninguno nuevo — el escritor por lote vive en
`xlsm_xml_writer.py`), `backend/tests/test_xlsm_xml_writer_batch.py`,
`backend/tests/test_update_data_particion_modos.py`,
`backend/scripts/benchmark_escritores.py`,
`backend/scripts/dryrun_tres_modos.py`,
`frontend/src/features/actualizar-data/DetalleProductoPlan.tsx` (+ `.test.tsx`),
`docs/UPDATE_DATA_BATCH_XML_WRITER.md`, `docs/UPDATE_DATA_PERFORMANCE.md`,
`docs/UPDATE_DATA_ARCHITECTURE.md`, `docs/UPDATE_DATA_SECURITY.md`,
`reports/benchmark_escritores_491.json`, `reports/dryrun_tres_modos.json`.

### Archivos modificados

`backend/app/services/xlsm_xml_writer.py`,
`backend/app/services/update_data_dryrun_service.py`,
`backend/tests/test_dashboard_service.py`,
`frontend/src/features/actualizar-data/PlanPanel.tsx`,
`frontend/e2e/actualizar-data.spec.ts`, `docs/UPDATE_DATA_DRYRUN.md`,
`docs/UPDATE_DATA_USER_GUIDE.md`, `docs/UPDATE_DATA_REPORTE_FINAL.md`,
`docs/XML_WRITER_PROTOTYPE.md`, `docs/SAFE_SAVE_PIPELINE.md`,
`docs/PLAN_PRUEBAS.md`, `CLAUDE.md`, este archivo.

### Verificación final de producción

| | Inicio de la fase | Fin de la fase |
|---|---|---|
| XLSM | `EB62673A…65302F1D` | `EB62673A…65302F1D` |
| ZK | `3AECCC5C…C436776` | `3AECCC5C…C436776` |

`mtime` del XLSM sin cambios (2026-08-27 15:11:13). **0 operaciones con
`replacement_performed=1`** durante la fase, 0 conciliaciones pendientes. Los
seis ensayos (tres antes de la corrección del escritor, tres después) quedaron
registrados en `update_data_dryruns` con `resultado=OK`.

### Suites

Backend **1.359 passed, 2 skipped, 0 failed** (79 archivos, seis particiones
disjuntas — ver `reports/particiones_suite_backend.txt`; **no** fue una única
corrida). Vitest **386 passed**. ESLint 0 errores. `tsc` limpio. `vite build`
OK. Playwright **25 passed, 1 skipped, 0 failed** (13 escenarios × 2 viewports).
