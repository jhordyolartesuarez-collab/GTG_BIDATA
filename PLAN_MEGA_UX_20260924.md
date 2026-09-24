# Plan mega actualizacion UX/UI -- 2026-09-24

Autorizado por Jhordy (2026-09-24) en la sesion orquestadora bd-mejorada-f4:
plan completo de diseno de interfaz + facilidad de uso, pruebas intensivas,
commit + despliegue por la sesion implementadora. Estado de partida:
`master` limpio en `eb52f7f`.

Reglas que NO cambian con este plan: CLAUDE.md seccion 1 completa (cero
escrituras al XLSM/ZK productivo, cero envios reales a Copilot, conciliacion
intacta, nada de `git reset --hard`/`git clean`). Todo el plan es frontend +
permisos de lectura; ninguna tanda toca `save`, `xlsm_xml_writer`,
`calc_chain`, `copilot_*` ni `reconciliation`.

## Flujo por tanda

1. Implementadora hace la tanda, corre las pruebas de la tanda, reporta a
   bd-mejorada-f4: lista EXACTA de archivos + resultado de pruebas.
2. Orquestadora verifica contra el repo (`git diff --stat`, archivos
   sensibles) y responde `APROBADO` + lista exacta (excepcion permanente del
   2026-09-22).
3. Implementadora: `git add <lista>` + commit en `master`. El `npm run build`
   (despliegue) se hace UNA sola vez al final (Tanda 7), no por tanda, salvo
   la Tanda 1 que es un bug productivo y se despliega apenas se apruebe.
4. Backend: solo la Tanda 1 cambia Python. Reinicio = `DETENER_GTG_BIDATA_REMOTO.cmd`
   por la implementadora; `INICIAR_GTG_BIDATA_REMOTO.cmd` NUNCA se replica a
   mano desde Bash/PowerShell (memoria `nunca_replicar_iniciar_a_mano`: el
   uvicorn queda colgado del sandbox y puede romper el guardado real al SMB).
   Avisar a la orquestadora y a Jhordy para que lo corra el
   (`! INICIAR_GTG_BIDATA_REMOTO.cmd` o doble clic). Mantener el backend
   detenido el menor tiempo posible: preparar todo antes de DETENER.

Clases compartidas: se usan "peladas" (sin overrides de color/padding); se
permiten utilidades de layout (`w-full`, `mt-*`, `flex-1`, `self-*`).

---

## Tanda 0 -- Linea base verde (tests)

Tres tests que ya fallaban antes de `1f274d3` (memoria
`rol_control_calidad_20260924`):
- `backend/tests/test_api.py::test_solo_los_post_no_destructivos_conocidos_existen`
  -- la allowlist no incluye promover-principal ni los POST de `/api/drafts`.
  Agregarlos a la allowlist (son rutas legitimas ya commiteadas).
- `test_audit_api.py` / `test_save_api.py` `::test_no_aparece_xlsm_nuevo_fuera_de_temp`
  -- falta `ZK_ORDENAMIENTO_LOCAL_INVALIDO_20260819.xlsx` en la raiz.
  Investigar causa raiz (que asume el test sobre la raiz del repo). NO
  fabricar un archivo con forma de productivo para que pase; si el test
  depende de un artefacto local no versionado, corregir el test para que no
  dependa de el. Si no se puede sin ambiguedad, reportar y seguir.

Pruebas: suite backend completa UNA vez (`pytest` en `backend/`), suite
frontend completa (`npm test`, `npm run typecheck`, `npm run lint` en
`frontend/`). Anotar tiempos y conteos: es la linea base del plan.
Incluir este archivo (`PLAN_MEGA_UX_20260924.md`) en el commit de esta tanda.

## Tanda 1 -- P0: rol CONTROL_CALIDAD roto en produccion (verificado en vivo)

Evidencia (2026-09-24, Chrome logueado como MLUIS, backend productivo):
- `/buscar`, escribir `MS160` -> "No se pudo completar la operacion / No
  tienes permiso". `GET /api/products?page=1&page_size=25&q=MS160&q_campo=modelo`
  -> 403. Causa: `backend/app/api/routes/products.py:69` `listar` declara
  `Depends(require_admin)` aunque el router se monta con
  `require_calidad_o_admin`. `SearchPage.tsx:75` usa `listarProductos`, asi
  que la unica via de calidad a la ficha (`App` router, comentario de
  `/buscar`) esta muerta.
- `GET /api/drafts` -> 403 cada 5 s (`useDraftsSync`, montado en AppShell
  para todos los roles, `refetchIntervalInBackground: true`).
- `GET /api/notifications` -> 403 cada 15 s (`NotificationBell`).
- Banner rojo "PRODUCCION -- ESCRITURA REAL HABILITADA" visible para
  calidad: `useWriteModeBanner` consulta `/api/status/technical`
  (admin-only) -> 403 -> cae al texto de produccion. Mensaje falso para un
  rol de solo lectura.

Cambios:
1. `products.py` `listar`: quitar `_=Depends(require_admin)` (la barrera de
   router ya exige calidad o admin; es lectura pura). `facets`, `by-sku`,
   `zk-identidad`, `search-bulk`, `vigente`, `preview-calculations` quedan
   como estan.
2. `test_control_calidad_authorization.py`: agregar
   `("GET", "/api/products?q=241208&q_campo=modelo")` a `RUTAS_PERMITIDAS`.
3. `AppShell.tsx`: `useWriteModeBanner`, `useDraftsSync` y
   `NotificationBell` solo para `ADMINISTRADOR` (query con `enabled`, o no
   montarlos). Calidad no ve banner de escritura (a lo sumo una pastilla
   neutra "Solo lectura").
4. Un test en `AppShell.test.tsx`: con rol CONTROL_CALIDAD no aparece el
   banner de produccion ni se llama a drafts/notifications/status.

Pruebas: `test_control_calidad_authorization.py`, `test_api.py`, tests de
AppShell/SearchPage, typecheck + lint.
Despliegue inmediato tras APROBADO: commit, `npm run build`, DETENER, pedir
INICIAR a Jhordy. Verificacion post-reinicio: sin sesion
`GET /api/products` -> 401 (no 404); Jhordy o la orquestadora repiten la
busqueda `MS160` como MLUIS en Chrome y ven resultados + abren `/ficha`.

## Tanda 2 -- Sistema de controles compartido (`frontend/src/styles/index.css`)

Hallazgos: solo existe `.btn-secondary`. Botones primarios escritos a mano
en ~31 sitios con 8 variantes distintas de `bg-[var(--color-info)] ...`
(padding, altura, opacidad disabled distintas); 38 `input/select/textarea`
con `rounded-md border border-[var(--color-border)]` a mano; ~58 botones
secundarios ad-hoc con `rounded-md border`.

Cambios:
1. `.btn-primary`: mismo alto que `.btn-secondary` (`min-h-11`), fondo
   `--color-info`, texto blanco, `hover:opacity-90`, `disabled:opacity-60`.
   `.btn-danger` solo si ya hay botones destructivos escritos a mano
   (`--color-danger`); si hay menos de 3, no crearlo.
2. `.input-field` para input/select/textarea (borde, radio, padding, fondo
   transparente, `focus-ring` existente).
3. Estado de carga sin tocar cada boton: `.btn-primary[aria-busy="true"]`
   reutiliza la animacion de `.button-loading`; en cada boton de envio con
   mutation poner `aria-busy={mutation.isPending}`. Esto cierra el pendiente
   de CLAUDE.md "Motion system: button-loading solo conectado a login y
   CommitPanel".
4. Migrar todos los sitios (primarios, inputs, secundarios ad-hoc que sean
   `<button>`). No tocar AG Grid ni `technical-sheet/*.css` (la ficha es un
   documento imprimible con su propio estilo).

Pruebas: `npm test` completo (hay tests que buscan por rol/texto, no por
clase; si alguno busca por clase, ajustarlo), typecheck, lint. Grep final:
cero `bg-[var(--color-info)] px-` en `<button>` fuera de `index.css`.

## Tanda 3 -- Estructura de pagina homogenea

Hallazgos: ancho de pagina distinto en cada pantalla (`/buscar` a todo el
ancho, `/fotos-fuentes` `max-w-6xl`, ActualizarData `max-w-3xl`, migracion
`max-w-5xl`, el resto sin limite). 22 h1 con `text-xl font-semibold` pero 5
variantes sueltas. Ninguna pagina fija `document.title`: todas las pestanas
dicen "GTG.BIDATA", y hay pantallas pensadas para abrirse en pestana/ventana
propia (ficha, fotos-fuentes).

Cambios:
1. `.page-shell` (`mx-auto w-full max-w-6xl`) para paginas de contenido/
   formulario. Paginas de tabla/grilla quedan a ancho completo a proposito:
   EditGrid, Agregar, Hibrido, Lista de productos, resultados de Fichas
   TOGroup (ya decidido en `84defc8`), comparacion de ACTUALIZAR DATA.
   Documentar la regla en el comentario de la clase.
2. `.page-title` para el h1 (unificar las 5 variantes; LoginPage y la ficha
   `ts-title` quedan fuera). Debajo, una linea `text-sm text-muted` que diga
   para que sirve la pantalla, solo donde hoy no hay ninguna.
3. `useDocumentTitle(titulo)` (hook de 3 lineas en `hooks/`) en cada pagina:
   `"<Pantalla> · GTG.BIDATA"`; en ficha y fotos-fuentes incluir el modelo o
   packing.

Pruebas: `npm test`, typecheck, lint.

## Tanda 4 -- Confirmaciones con dialogo propio

Hallazgo: 7 `window.confirm` (DevicesPage:233, FotosFuentesPage:257,
CopilotCard:172, ReprocesarModal:95, TogroupPipelinePage:405,
TogroupResultadosLista:175 y :252). Rompen la estetica, no respetan tema
Terra/oscuro y bloquean la automatizacion de navegador usada para verificar.

Cambio: `components/feedback/ConfirmDialog.tsx` sobre `<dialog>` nativo
(`showModal()`, Escape nativo) + un hook `useConfirm()` que devuelve una
Promise<boolean>, para reemplazar cada `window.confirm(x)` casi 1:1.
Mismo texto exacto de cada confirmacion. Boton de confirmar en
`.btn-danger`/rojo cuando la accion es destructiva o toca Copilot. Un test
del componente (acepta / cancela / Escape) y ajustar los tests existentes
que mockeaban `window.confirm`.

## Tanda 5 -- Facilidad de uso (flujos diarios)

1. Autofoco en el campo de busqueda de `/buscar` y en la busqueda de
   fotos-fuentes (nada de `autoFocus` hoy en todo el frontend).
2. `/buscar`: con un solo resultado, Enter abre ese producto (editor para
   admin, `/ficha` para calidad); flechas + Enter para elegir en la lista si
   ya existe la lista de resultados con id (`resultados-busqueda-individual`).
3. Estados vacios: toda lista/tabla sin datos usa el `EmptyState`
   compartido (ya existe, `a4e999b`); grep de textos sueltos tipo "No hay"
   en `<p>` y unificarlos.
4. Mensajes de error: revisar que ninguna pantalla muestre "No tienes
   permiso" por una llamada que ese rol no deberia hacer (lo de Tanda 1 era
   un caso; barrer el resto de pantallas de calidad: `/fotos-fuentes`,
   plantilla, `/ficha`, `/ayuda`).
5. Ayuda (`HelpPage.tsx`): una entrada por cambio visible de este plan
   (dialogos, Enter en busqueda, titulo de pestana).

Pruebas: tests puntuales de SearchPage (Enter con un resultado), npm test,
typecheck, lint.

## Tanda 6 -- Movil y apaisado

Barrida visual a 390x844, 844x390 y 1280x800 de cada pantalla. Buscar:
desbordes horizontales, toolbars sin `flex-wrap` (caso real de
`copilot_workers_pausa_cierre_chat_20260917`), botones < 44px de alto
(los nuevos `.btn-*` ya fijan `min-h-11`), tablas sin `table-shell` +
scroll horizontal propio. Corregir con utilidades existentes, sin
componentes nuevos.

Verificacion visual: Chrome ya tiene sesion de MLUIS (pantallas de
calidad). Para pantallas de admin hace falta que Jhordy inicie sesion como
JOLARTE en la pestana de Chrome -- la implementadora NUNCA escribe
contrasenas. Si no hay sesion admin disponible, verificar esas pantallas
solo por codigo y reportarlo como no verificado visualmente.

## Tanda 7 -- Pruebas intensivas finales + despliegue

1. Suite backend completa + frontend completa (`npm test`, typecheck,
   lint) -- comparar contra la linea base de Tanda 0: cero regresiones.
2. Subagentes de solo lectura: `revisor` sobre el diff acumulado desde
   `eb52f7f` contra CLAUDE.md seccion 1; `auditor-hash` confirma que el
   XLSM/ZK productivos no cambiaron durante todo el plan.
3. Reporte a la orquestadora -> `APROBADO` -> `npm run build`.
4. Verificar despliegue por hash de bundle cambiado (no solo por el comando
   sin error) y `curl http://127.0.0.1:8000/sw.js` sirviendo la version
   nueva. Si algo rompe: `git revert` + rebuild (autorizado por la
   excepcion del 2026-09-22).
5. Actualizar CLAUDE.md seccion 4 (una entrada breve con los commits) y
   quitar de "Pendientes" el de `button-loading`.

## Fuera de este plan (a proposito)

- Pendientes de CLAUDE.md que son funcionalidad nueva, no UX transversal:
  panel anterior/siguiente de ACTUALIZAR DATA, exportar "Solo en ZK",
  notificacion inmediata de fallo de Copilot. Tanda aparte si Jhordy lo pide.
- Reemplazar los emojis del menu por una libreria de iconos (sin pedido,
  agrega dependencia).
- Todo lo que requiera probar contra Copilot real o guardar en produccion.
