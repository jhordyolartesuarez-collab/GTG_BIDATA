# GTG.BIDATA

Proyecto productivo funcional localmente y desde internet por Netlify -> Cloudflare Tunnel (`api.gtgbidata.org`,
desde 2026-11-07). El Tailscale Funnel ya no se usa: no atribuirle latencias ni caidas.

**ANTES DE CUALQUIER PROMPT/TAREA: leer `docs/REGLAS_ANTES_DE_CADA_PROMPT.md` y cumplirlo.** Nace de 5 caidas en
produccion (carpeta de produccion intocable, verificar por la entrada publica Netlify -> Cloudflare Tunnel, nada de reiniciar sin
autorizacion, cambios chicos y reversibles).

El detalle historico fase por fase (2026-08-24 a 2026-09-05) esta en
docs/HISTORIAL_TECNICO_2026.md y el contexto previo en
CLAUDE_HISTORICO_20260819.md. No cargarlos completos; consultar solo el
fragmento necesario. Este archivo (CLAUDE.md) es el resumen operativo
vigente: reglas inmutables, arquitectura, estado productivo, decisiones
activas y pendientes. Antes de continuar cualquier trabajo, reconstruir el
avance real con `git status`/`git diff`/`git log`, nunca asumir el estado
por lo escrito aqui.

## 1. Reglas inmutables

Conservar intactos el XLSM productivo y su proyecto VBA. No agregar
formulas al Excel original. No escribir ni desplegar en produccion
automaticamente: todo reemplazo productivo real exige un paso explicito
autorizado por el usuario (boton de guardado real, o el script de consola
`aplicar_candidata_a_produccion.py` con la palabra exacta CONFIRMAR).
No usar `git reset --hard`, `git clean` ni otros comandos destructivos.
No editar SQLite a mano.

**Conciliacion administrativa** (`UNCERTAIN_REQUIRES_RECONCILIACION`,
`/administracion/conciliacion`): nunca implementar ni exponer forzar,
ignorar, desbloquear, marcar completada, cerrar Excel, terminar procesos,
ni restaurar automaticamente un estado incierto. Un diagnostico
INDETERMINATE no se resuelve desde ninguna interfaz. `diagnose()` es de
solo lectura e idempotente; `resolve()` solo escribe en la base auxiliar,
nunca en un Excel. Toda conciliacion exige reautenticacion, token de un
solo uso, la palabra exacta CONCILIAR y un motivo. La interfaz nunca
muestra rutas del servidor, hashes completos por defecto, tokens ni texto
de excepciones (traduccion unica en `save_error_catalog.py`, no
duplicarla en TypeScript).

**Vinculos externos**: solo se elimina un vinculo clasificado
OBSOLETE_AFTER_MIGRATION. No existe (ni debe existir) parametro que
relaje esto -- hubo uno (`permitir_parcial`) y se elimino por contradecir
la regla. Para eliminar uno parcialmente referenciado, primero quitar sus
referencias y volver a auditar.

**CI:CL (columnas calculadas)**: CI (N ORDEN) NO se toca nunca; se
verifica antes y despues de cualquier operacion masiva. CJ/AVANCE,
CK/VIGENTE, CL/FT.WEB salen siempre de `avance_service`, `vigente_service`
y `ft_web_service` -- nunca se reimplementa la regla en otro lugar. Nunca
inventar un valor: modelo ausente/ambiguo o ZK caida -> fila
`BLOCKED_BY_ZK`, CK `UNDETERMINED`, sin copia candidata.

**Respaldo, verificacion y rollback**: antes de cualquier reemplazo real
corre `file_availability_service` en tres puntos (inicio, antes del
respaldo, antes del reemplazo). Antes de reemplazar cualquier temporal,
`calc_chain.audit()` debe confirmar `consistent=True`; si no,
`TEMP_VERIFICATION_FAILED` y nunca se reemplaza. WinError 5 en
`os.replace` NO significa falta de permisos: significa destino abierto
sin compartir borrado -- no afirmar causas que no se puedan demostrar.
`xl/calcChain.xml` se elimina SIEMPRE que exista en el origen (parte +
relacion en `.rels` + Override en Content_Types juntos, nunca por
separado, nunca podando entradas sueltas). El script de reemplazo a
produccion respalda antes de tocar nada y restaura desde el respaldo si
la verificacion posterior falla.

**Candados**: tres candados distintos, nunca intercambiables. (1) marca de
conciliacion (`UNCERTAIN_REQUIRES_RECONCILIACION`) -- estado incierto, se
resuelve por `/administracion/conciliacion`. (2) `MAINTENANCE_LOCK` --
estado conocido con exactitud que se esta corrigiendo. (3) candado
interproceso de Copilot (`app.core.copilot_process_lock`, Fase 2C,
detalle en seccion 4) -- exclusion real de sistema operativo sobre la
sesion de Copilot, distinto del `threading.Lock()` `_driver_lock` que solo
protege hilos del mismo proceso.

**Reintentos automaticos**: el coordinador de Copilot nunca reintenta en
bucle un item que ya fallo por el mismo motivo en el tick anterior (ver
incidente TG10911576, seccion 4). Nunca reintentar automaticamente un
guardado en estado incierto ni una candidata que no supero
`calc_chain.audit()`.

## 2. Arquitectura vigente (resumen)

- Escritura productiva real: `xlsm_xml_writer.write_plan_batch` (por lote)
  desde 2026-10-31, autorizado por Jhordy: el plan real de 7.589 filas tardaba
  ~3 h celda a celda y 28 s por lote, mismo archivo byte a byte. Tambien la
  usa el dry-run aislado de ACTUALIZAR DATA.
- `xlsm_xml_writer.write_plan` (celda a celda) queda solo como oraculo de las
  pruebas de equivalencia (`test_xlsm_xml_writer_batch.py`); no se borra.
- El guardado seguro confirma la base auxiliar en cada paso
  (`_Recorder.transition`): nunca deja una transaccion abierta durante los
  pasos lentos, que bloquearia al resto del equipo.
- Filtros de pendientes: unica fuente `pending_flags.py`, funcion pura
  `evaluar()` sin E/S, consumida por `dashboard_service` y
  `listing_service` por igual.
- Reimportacion XLSX/TSV: comparacion de tres vias (exportado / productivo
  actual / importado), pipeline unico via `tsv_parser_service.parse_matriz`
  + `/api/audit/preview-hybrid`.
- ACTUALIZAR DATA: `update_data_fields.py` (catalogo) +
  `update_data_plan_service.py` (plan inmutable, `plan_id` = `preview_id`
  real) + `update_data_dryrun_service.py` (ensayo aislado sobre copia
  descartable, nunca toca produccion).
- Alta desde ZK: `add_from_zk_service.resolver_identidad_zk`, mismo
  pipeline de ADD; nunca elige entre duplicados ni hace coincidencias
  aproximadas.
- Notificaciones: `notification_service.enviar()`, unico punto de entrada,
  in-app siempre + push mejor esfuerzo (nunca cola de reintentos).
- Bridge de Copilot: `copilot_bridge_service.py` +
  `app.core.copilot_process_lock` (Fase 2C, ver seccion 4) +
  `togroup_prompt_templates.py` / `togroup_response_normalizer.py`.

Detalle completo de cada pieza en docs/*.md referenciados en la seccion 5.

## 3. Estado productivo actual

Verificado por hash real de archivo (no solo por documento) el 2026-09-25:

- XLSM productivo: `D887BF1FE1EE018720997E0D5045A4CAC2EDF33DB0628D73A32B2F8471D4A7F1`.
  Coincide con `operations.source_hash_after` de la ultima operacion con
  `replacement_performed=1` (`dc759d41`, EDIT, 2026-09-24T08:39:41 UTC).
  Cadena sin huecos desde el `5DFCAD7F...AA5AC` documentado el 2026-09-19
  (`4b0ca5cb`): `5DFCAD7F...AA5AC` -> (`d85d3f52`, ADD, 2026-09-22)
  `5AD7E657D620...` -> (`4ac8707b`, EDIT, 2026-09-23T08:20) `3C4B798D360...`
  -> (`f6515a83`, EDIT, 2026-09-23T10:16) `FB61D2A522FE...` ->
  (`cf1efcc2`, EDIT, 2026-09-23T14:27) `BCE65A06658...` ->
  (`dc759d41`, EDIT, 2026-09-24T08:39) `D887BF1F...4A7F1`.
- ZK productivo: `824F2B458034FD407A442666403177046E0DB6ECCD6001F244F9D6F582D64B04`
  (igual a `operations.zk_hash` de las ultimas tres operaciones con
  `replacement_performed=1`: `f6515a83`, `cf1efcc2`, `dc759d41`). El valor
  documentado antes (`3EF47CC3...6E00`, 2026-09-19) ya no es el vigente.
- Libro: una sola hoja (BD_PRODUCTOS), tabla A1:CL7623, 90 columnas, sin
  calcChain, sin externalLinks, 0 formulas en la hoja, VBA presente.
- Verificar siempre contra `operations.source_hash_after`
  (`replacement_performed=1`), nunca contra un valor escrito en un
  documento. Un hash que no coincide con lo documentado no implica estado
  desconocido: implica reconstruir la cadena antes de afirmar nada.

**Driver de Copilot (`copilot_selenium_driver.py`, `copilot_url_utils.py`)
-- commiteado y validado contra Copilot real el 2026-09-08.** Sobre
`5700c0c`: `dde1074` reemplaza `execCommand('insertText')` por teclado
nativo (send_keys por linea + Shift+Enter) y agrega la barrera
estructural + precheck de composer vacio antes de cualquier clic en
Enviar; `8e88467` corrige dos bugs encontrados en la primera prueba de
envio real controlada (`backend/scripts/prueba_envio_real_controlada.py`,
conversacion `e92cca7b-9605-48eb-acaa-54fd909a68d7`): `enviar_prompt`
rechazaba el boton Enviar como deshabilitado sin esperar a que
Lexical/React lo habilitara, y `es_url_conversacion_especifica` rechazaba
toda URL de conversacion con query string aunque Copilot real agrega
`?es=SSR` del lado de la SPA (no transitorio). Fue un unico envio real,
aislado, con texto de prueba inocuo -- nunca toco datos de negocio ni
paso por `copilot_bridge_service`/la cola. Detalle completo en
docs/HISTORIAL_TECNICO_2026.md.

**Rutas productivas vigentes**: XLSM y ZK productivos definidos por
`EXCEL_PATH`/`ZK_PATH` en `.env`, ambos dentro de `PRODUCTION_ZK_PATH`
(recurso SMB compartido; `TEMP_DIR` debe vivir en el mismo recurso para
que `os.replace()` sea atomico). `LEGACY_EXCEL_PATH` + `PRODUCTION_ROOT`
son el fallo-cerrado que exige que `EXCEL_PATH` no sea el legado. Rutas de
la interfaz que ya reemplazan flujos previos:
`/administracion/conciliacion`, `/administracion/actualizar-data`,
`/productos/nuevo-desde-zk`. La interfaz misma nunca muestra estas rutas
de servidor al usuario (regla de la seccion 1); esta lista es solo para
quien mantiene el proyecto.

## 4. Decisiones activas y pendientes

**Guía de repuestos (2026-12-01): rama `claude/guia-repuestos`, SIN DESPLEGAR.** `/almacen/guia` exporta las salidas del kardex en la plantilla que el almacén llenaba a mano; RUC/razón social/técnico de Garantías con el usuario de quien exporta (excepción deliberada a «nunca datos del cliente»). Solo `ALMACEN_REPUESTOS`. Detalle: docs/ALMACEN_REPUESTOS.md.

**OT en Garantías desde Control Packing (2026-12-01): PR #150, DESPLEGADO y encendido el 2026-12-01; reemplaza a los casos
(quitados en `claude/quitar-casos`; sus tablas siguen en la base; el chat del packing se conserva).** Una observación se vuelve una OT real en Garantías con el usuario de Garantías de quien la crea (guardado cifrado, `GARANTIAS_CLAVE_CIFRADO`; vacía = apagado). Nunca reintenta: una OT INCIERTA se revisa en Garantías, no en GTG. Probado con OT3114 (anulada). Detalle: docs/OT_GARANTIAS.md.

**Cerebro de IA de Fichas TOGroup (2026-11-24): Copilot / Google AI Studio por API (Gemini) / AI Studio por navegador.**
Se elige en Estado técnico (`ia_cerebro`; sin fila = `AI_BRAIN`); una conversación se reanuda siempre con el cerebro de
su URL. AI Studio por navegador (PR #116/#117, desplegado) NO sirve: Google rechaza el Chrome de Selenium con
«Permiso denegado»; nunca disfrazar la automatización. Gemini por API (`GEMINI_API_KEY`, gratis: 20/día Hydrogen,
500/día Flash Lite, elegible en Estado técnico) probado con una ficha real; PDF > 13 MB se comprimen en memoria. Detalle: docs/AISTUDIO_CEREBRO.md.
Texto visible con la IA elegida: `useNombreIa()`/`textoEstadoItem()` (frontend), `_nombre_modelo_ia()` (backend);
quedan ~27 + ~31 textos con «Copilot» fijo (lista en ese doc). graphify NO ve el texto de las cadenas: al agregar un
cerebro, modelo u opción, buscar también las cadenas visibles.

**Rol MARKETING (2026-11-24), SIN DESPLEGAR.** Solo ve los packings de Control Packing UL (grilla, hojas con su
veredicto, fotos, informes, tablero, historial). `deps.require_ver_packing` (router de fotos-fuentes) le rechaza toda
escritura salvo los dos POST del informe de marketing, que no guardan nada; sin campana, casos, independiente ni chat.
Se crea con `crear_usuario.py NOMBRE --rol MARKETING --temporal` despues de desplegar y reiniciar el backend.

**Excel DESCARGA CONTENEDORES (2026-11-03), SIN DESPLEGAR.** Se IMPORTA desde la web (Control de packings, admin):
el sistema guarda su copia en `DATA_DIR/importaciones/` y todo lo que lee packings (visor, TOGroup, tablero) usa esa
copia; el Excel de importaciones nunca se escribe. Calidad ve GNRL por modelo + contenedores por packing + cambios de
cada importacion; medidas por modelo reutilizables; "GNRL corregido" se descarga. Detalle: docs/DESCARGA_CONTENEDORES.md.

**Aprobacion de dispositivos desactivada (2026-10-29), SIN DESPLEGAR.** `DEVICE_APPROVAL_REQUIRED=false` por defecto:
con credenciales correctas el dispositivo queda APROBADO solo y sin vencimiento (la solicitud a veces no le aparecia a
JOLARTE). Cookie, `/dispositivos` (revocar) y recuperacion del principal siguen igual; `true` en `.env` vuelve al flujo
anterior. Detalle: docs/DEVICE_AUTHORIZATION.md.

**Mascota (2026-10-23, fase 4 2026-11-27): para todos los usuarios activos desde el 2026-11-27 (permiso funcional
`MASCOTA`, `OTORGAR_PERMISO_MASCOTA.cmd`; `MASCOTA_ARCHIVOS` solo JOLARTE).** Revisa cada
pantalla y senala lo que la interfaz ya marca (`role="alert"`, `aria-invalid`, `data-mascota-aviso`) y los errores de
la API; nunca decide por su cuenta que es un error ni reimplementa reglas. "Llévame a corregirlo" lleva al campo del
editor que indica `campo_editor` del catálogo de pendientes. Fase 4: el modo Claude (API, `MASCOTA_CLAUDE`) se QUITO
y la excepcion 3B/3C que lo dejaba tocar produccion ya no existe; en su lugar, bot de texto «Escríbeme» con reglas, sin
IA (`comandos.ts`), que lleva, consulta y senala con el poder del rol de quien escribe y nunca guarda. Al sumar una
pantalla o filtro, agregar su frase en `SINONIMOS`. Fase 5: tecla «|», repuestos, fichas de un packing (deja el lote
listo, «Iniciar» lo pulsa la persona) y cerebro Gemini (`MASCOTA_GEMINI_API_KEY`, apagado sin clave): el servidor solo
piensa, las herramientas las corre el navegador con la sesion del usuario; leer codigo solo con `MASCOTA_ARCHIVOS`.
Fase 6: lee cualquier GET del catalogo (`catalogo_lecturas`, sin flujos/archivos/conciliacion), lee la pantalla,
escribe en campos y pulsa lo que no es final; NUNCA guarda: `FINALES` en `pantalla.ts` + candado de `api/client.ts`
(423 `MASCOTA_NO_GUARDA` tras un gesto suyo, lo abre un toque real). Fase 6.1: el chat pregunta primero a Gemini;
las reglas son el respaldo (sin clave, sin cuota o caido). Fase 7 (7A pasos en vivo + deshacer, 7B tablas +
`ofrecer_pantalla`, 7C modelo elegible en Estado técnico con respaldo `MASCOTA_GEMINI_MODEL`, 7D lotes como borradores solo para el
administrador, nunca guarda, 7E dictar por voz con el reconocimiento del navegador). Detalle: docs/MASCOTA.md.

**Almacén de repuestos (2026-10-22): rama `claude/almacen-repuestos`, SIN DESPLEGAR.** Consulta / Kardex / I/O /
solicitudes con chat, todo en la base auxiliar (nunca XLSM ni ZK). Stock = suma del kardex; kardex, chat y código
de repuesto protegidos por triggers. Rol nuevo `SOLICITANTE` (solo almacén) y permiso `ALMACEN_REPUESTOS` (JSERNA).
Carga inicial con ensayo (`CARGAR_ALMACEN_REPUESTOS.cmd`), bloqueada hasta resolver el Excel de errores. Detalle y
decisiones por defecto: docs/ALMACEN_REPUESTOS.md.

**Vista previa editable de informes (`fcbd006`) + actualizador de un clic (`7996118`) (2026-10-07): COMMITEADO, SIN DESPLEGAR.** Los tres
informes del boton de descarga del visor abren `VistaPreviaInforme`: misma maqueta que el PDF
(`informe_marketing_service._maquetar`/`_dibujar`), titulo/subtitulo y por modelo encabezado/etiqueta/notas
editables (`leer_textos`), `POST .../informe-marketing/vista-previa` y `POST .../informe-marketing` con `{textos}`.
Sin edicion, PDF identico byte a byte. Lo editado nunca se guarda en el servidor ni toca `observaciones.json`; pie y
INFORME PARCIAL no se editan. `ACTUALIZAR_DESDE_GITHUB.cmd`: despliegue de un doble clic, solo `git merge --ff-only`,
rama `respaldo-<commit>` + copia de la base auxiliar, vuelta automatica a la version anterior si el build falla.
Detalle: docs/CAPTURA_FUENTES_EQUIPO.md (Fase 9) y docs/GUIA_ACTUALIZAR_PC.md.

**[QUITADOS el 2026-12-01, ver OT en Garantías arriba; queda como historia] Casos de Fotos de fuentes, Fase 4 (2026-10-06): COMMITEADO (`53cb77f` backend, `6d47a23`, `cca6a51` frontend), SIN
DESPLEGAR.** Un caso nace SOLO de una observacion (veredicto OBSERVACION, boton "Abrir caso" de la hoja); uno abierto
por modelo y packing. Estados y decisiones: fuente unica `ACCIONES`/`CAMPOS` en `casos_service.py`; la interfaz solo
pinta lo que el servidor devuelve en `acciones`/`campos_editables` y el servidor revalida permiso funcional
(`AUTORIDAD_CASOS` = EVENTURA, `INFORMES_OT` = JSERNA; JOLARTE administrador NO tiene la autoridad final), estado,
datos y `version` (409 `CASO_CAMBIO_ENTRE_TANTO`). OT opcional por caso y manual (sin integracion: no hay API).
Auditoria en `caso_eventos` (nunca se edita ni borra); idempotencia por `(usuario, cliente_id)`. Tiempo real: SSE
`/api/casos/stream` con `id:`/`Last-Event-ID`, contador en memoria + respaldo en base cada 10 s, sin sondeo; la
campana (`/api/notifications`, ahora por `destinatario`) tambien para CONTROL_CALIDAD. Requiere
`OTORGAR_PERMISOS_CASOS.cmd`, reconstruir el frontend y reiniciar el backend. Sin probar todavia a traves de la entrada
publica ni en celulares reales. Detalle: docs/CASOS_FOTOS_FUENTES.md.

**Usuario EVENTURA, Fase 3 (2026-10-06): COMMITEADO, SIN DESPLEGAR.** Rol `CONTROL_CALIDAD` (mismos permisos que
MLUIS/QJOSEPH/JSERNA) + permiso funcional `AUTORIDAD_CASOS` (tabla `permisos_funcionales`, catalogo cerrado en
`permisos_service.PERMISOS`; no es rol administrativo; la Fase 4 lo exige con `deps.require_permiso`). `123456` incumple
el minimo de 8: se crea con contrasena TEMPORAL segura (`CREAR_USUARIO_EVENTURA.cmd`, se muestra una sola vez) y
`users.debe_cambiar_password` hace que el BACKEND responda 403 `CAMBIO_DE_CONTRASENA_REQUERIDO` a todo salvo
/me, /change-password y /logout (`deps.require_sesion` vs `require_authenticated_user`). El usuario no existe en la
base real hasta correr el .cmd en la PC servidora; su dispositivo lo aprueba JOLARTE. Detalle: docs/USUARIO_EVENTURA.md.

**Rendimiento, Fase 2 (2026-10-06): COMMITEADO en `claude/vibrant-thompson-tbsyw7`, SIN DESPLEGAR.** Causas medidas
en el backend, no en Funnel (que no se toco): cada peticion autenticada escribia en SQLite y esperaba detras de la
transaccion larga del guardado seguro (2,85 s -> 7 ms con una escritura de 3 s abierta); las cachés de XLSM/ZK se
recargaban enteras dentro de una peticion cada 30 min (peor espera 6 s -> 57 ms, ahora renovacion anticipada al 75 %
del TTL desde una copia local y nunca con un guardado en curso); el esquema SQLite se re-ejecutaba en cada apertura
(huella en `PRAGMA user_version`); campana sin limite y JSON sin comprimir (441 -> 44 KB y 209 -> 11 KB). Herramientas:
`Server-Timing`, `logs/tiempos_peticiones.log` + `backend/scripts/resumir_tiempos.py`, boton "Medir mi conexion" en
Ayuda, `scripts/medir_red.py`, `MEDIR_RENDIMIENTO_GTG.cmd`. Requiere reconstruir el frontend y REINICIAR el backend.
Pendiente: medir la entrada publica (hoy Cloudflare Tunnel) desde los celulares del equipo. Detalle en docs/RENDIMIENTO_FASE2.md.

**Fotos de fuentes -- reglas por tipo, camara propia, original en la web, informes completos (2026-10-05):
COMMITEADO en la rama `claude/vibrant-thompson-tbsyw7` (`f4f32e3`, `5d85271`, `0f82357`, `70ac3c2`, mas `30a74b7` que
quita la seccion "Imagen del producto" de la edicion de producto), SIN DESPLEGAR.** Manual solo con hoja entera y
legible (escaner guiado, `evaluarHoja`/`UMBRALES_HOJA`), Producto con foto o video grabado DENTRO de la app (nada de
`<input capture>`), Especificaciones recomienda la etiqueta, zoom/linterna/lente donde el celular los ofrezca, foto a
tamano original (`.../original`), informes de calidad y marketing sin descartar ninguna foto, captura del modelo en
pestanas. Requiere reconstruir el frontend y REINICIAR el backend (rutas `/original` e informes). Pendiente de prueba
en celular real (afinar nitidez); detalle en docs/CAPTURA_FUENTES_EQUIPO.md, Fase 8.

**Plan mega UX/UI (2026-09-24/25): COMMITEADO.** Diseno de interfaz +
facilidad de uso, planificado en la sesion orquestadora bd-mejorada-f4,
ejecutado tanda por tanda con aprobacion explicita de cada una antes de
commitear (detalle completo en `PLAN_MEGA_UX_20260924.md`, raiz del repo).
Commits sobre `master`: `b08add6` (Tanda 0, linea base verde), `872a8ae`
(Tanda 1, bug productivo real: CONTROL_CALIDAD no podia buscar por un
`require_admin` redundante en `products.py:listar`, mas el banner de
escritura/drafts/notificaciones/reconciliacion en bucle de 403 para ese
rol), `fe6eb88` (Tanda 2, `.btn-primary`/`.btn-danger`/`.input-field`
compartidos), `bbb9295` (Tanda 3, `.page-shell`/`.page-title`/
`useDocumentTitle`), `2fb3dd8` (Tanda 4, `ConfirmDialog`/`useConfirm` sobre
`<dialog>` nativo, reemplaza 8 `window.confirm`), `ae1efd7` (Tanda 5,
autofoco + Enter/flechas en busqueda, mas boton "Liberar como
administrador" que fallaba en silencio para cualquier rol), `1e1a865`
(Tanda 6, barrida de movil/apaisado por codigo -- sin navegador, el
`dist/` en vivo durante la sesion seguia siendo el build de la Tanda 1).
Tanda 7 (verificacion final: suite completa, `revisor` sin hallazgos
contra la seccion 1, `auditor-hash` confirma el estado productivo de la
seccion 3) cierra con el build y despliegue de todo lo anterior.

**Auditoria visual (2026-09-16): RESUELTA Y DESPLEGADA.** 8 hallazgos
raiz encontrados comparando todas las pantallas entre si (ninguno
especifico de una sola pantalla), resueltos en 3 tandas chicas verificadas
una por una: `8cd38ae` (tokens de color inexistentes que rompian botones
en produccion + hover hardcodeado), `92f4e1f` (`.btn-secondary` y
`.table-shell` nuevos en `index.css`, adoptados en 27 sitios), `a4e999b`
(sticky header en HistoryPage, `EmptyState` compartido en
ReconciliationPage, espaciado vertical homogeneizado, `Section` de
ProductEditPage a `<details>` nativo). Las 3 tandas desplegadas,
verificado por hash de bundle cambiando (no solo por el comando
terminando sin error).

**Ficha tecnica en celular (2026-09-16).** Pinch-zoom real + barra de
toolbar movil compacta + fix de zoom inicial: commiteado y desplegado en
`e7ff935`. Zoom real con dos dedos mapeado al estado `zoom` existente
(`usePinchZoom.ts`) en vez de depender del zoom nativo de pagina (no se
nota dentro de un modal `fixed inset-0` en celular real). La ficha
tambien arrancaba siempre a zoom fijo 100% -- en un celular angosto la
columna derecha (imagen del producto) quedaba fuera de pantalla; ahora se
ajusta al ancho automaticamente en el breakpoint movil
(`useInitialMobileFit.ts`). Layout de dos columnas para ventana apaisada
baja (celular en landscape O ventana de escritorio poco alta, disparado
por `(max-height: 500px) and (orientation: landscape)` sin tope de ancho,
`useVentanaApaisadaBaja.ts`) -- toolbar+avisos en columna izquierda de
256px, ficha a toda altura en la columna derecha. Efecto secundario
encontrado y corregido en el camino: `usePantallaAngosta` tenia la
polaridad invertida en su fallback sin `matchMedia`, rompia 5 tests de
TogroupPipelinePage. Tambien se agregaron 2 entradas a la Ayuda in-app
(`HelpPage.tsx`) sobre zoom/pinch y "Editar en ficha".

**Plan de conexion de ventanas (T1-T8): COMMITEADO.** Objetivo: que las
pantallas con listas alimenten la lista de trabajo compartida
(`features/search/searchWorkspace.ts`) y que los editores trabajen sobre
ella, para reducir clics de navegacion. Detalle completo (hallazgos,
archivo:linea, pruebas) en `PLAN_CONEXION_VENTANAS.md` (raiz del repo).
Dos commits sobre `master`: `77fe194` (Fase 1 T1-T4: `onCommitted` solo con
COMPLETED; "Volver" usa historial del navegador; "Revisar uno por uno" en
la Lista; tras guardar se refresca/limpia el borrador y ofrece
"Siguiente" -- y Fase 2 T5-T7: `CreateFromZkPage` acepta N modelos con
edicion inline por fila; TOGroup precarga lo de Copilot para altas
pendientes; un botón reemplaza los enlaces por modelo) y `81bb199` (Fase 3
T8: menu agrupado, herramientas de administracion plegadas bajo
"Avanzado", `ReconciliationBanner` sigue visible igual). Resuelve el
pendiente "Alta desde ZK: alta multiple en un solo lote" de mas abajo.
Los opcionales T9 (enlaces de una linea Historial<->producto, `7c62661`) y
T10 (aviso backend de lote TOGroup listo, `d835d7f`) tambien se
implementaron.

**Borradores de ficha en el servidor (2026-09-19): COMMITEADO Y DESPLEGADO
(`ffe4d1b`).** Antes vivian solo en `sessionStorage` de cada pestana. Ahora
`product_drafts(usuario, modelo, ...)` en la base auxiliar +
`/api/drafts` (`routes/drafts.py`, `product_draft_service.py`); el store
`searchWorkspace.ts` queda como cache y `useDraftsSync` (montado en
`AppShell`) sondea cada 5 s: hidrata los borradores y, si cambia el fin del
ultimo reemplazo productivo, invalida producto/lista/dashboard para que otro
dispositivo vea un guardado real. Por usuario, no compartidos. Sin verificar
todavia con dos dispositivos reales. Limites a proposito: sondeo en vez de
SSE; el servidor no limpia borradores ajenos cuando otro usuario guarda el
mismo modelo.

**Ficha de repuestos TOTAL en FICHAS TOGROUP (2026-09-30): tarjeta+servicio (`49b3eab`), Descripcion desde ZK (`b0805a7`), recolector AMS/togroup integrado al backend (`2021a8f`, frontend desplegado).**
Tarjeta `RepuestosTotalCard` + `POST /api/admin/togroup-pipeline/repuestos-total/generar` +
`repuestos_total_service.py` (servicio puro; el resultado se copia y se pega en el Excel del packing). Mismo
algoritmo con que se lleno PACKING 86 TOTAL de AVANCE_OLSU_P2026. La Descripcion vacia se completa desde TOTAL_ZK.
El recolector (`repuestos_total_recolector.py` + `repuestos_total_dom.js`) reemplaza a la extension de Chrome que
hubo en `b0805a7`: Selenium con perfil dedicado `REPUESTOS_CHROME_PROFILE_DIR` (login manual una vez), solo lee,
en segundo plano, estado en memoria. Validado en vivo el 2026-09-30 con TWLC1256-SP-55 (identico a PACKING 86
TOTAL) tras corregir selectores; en la pagina del equipo de togroup los campos de fila son CANTIDADES DE
PEDIDO -- nunca escribir en un input dentro de `.r-table-row`. Detalle en docs/REPUESTOS_TOTAL_FICHA.md.

**Subagentes de solo lectura** en `.claude/agents/` (versionados):
`verificador` (typecheck/lint/tests, nunca `npm run build`), `revisor`
(diff contra la seccion 1) y `auditor-hash` (hash real vs
`operations.source_hash_after`).

**Fase 2C -- candado interproceso de Copilot: COMMITEADA.**
`backend/app/core/copilot_process_lock.py` implementa un candado real de
sistema operativo (`msvcrt.locking`/`fcntl.flock`) sobre un archivo
estable, liberado por el sistema operativo aunque el proceso muera sin
pasar por ningun `finally` -- nunca depende de TTL, heartbeat ni PID. Se
integra en `copilot_bridge_service.py` en los mismos puntos donde ya se
adquiere `_driver_lock` (`abrir_perfil`, `iniciar_envio`,
`procesar_siguiente_de_cola`). Commiteada junto con el resto del bridge
2B/2B.1/2B.2 (`40a4803`, ninguno de esos archivos tenia historia previa en
git, asi que separarla habria sido historia artificial). Documentada en
docs/COPILOT_PROCESS_LOCK_2C.md.

**Bridge de Copilot -- lo que falta para produccion real, sin resolver.**
La prueba del 2026-09-08 (ver seccion 3) valido `enviar_prompt` de punta a
punta contra Copilot real, pero solo eso: (a) nunca se probo el flujo
completo cola -> varios items reales -> respuesta aplicada a un producto
con el candado interproceso (Fase 2C) de por medio, solo un envio aislado
de un solo item sin pasar por `copilot_bridge_service` ni la cola; (b) los
casos de error (adjunto rechazado, composer no vacio, estructura invalida)
nunca se dispararon contra Copilot real, solo contra dobles en tests --
se sabe que la excepcion correcta se lanza, no se sabe si el
mensaje/estado que ve el usuario final es el esperado cuando el rechazo es
real; (c) no se probo que pasa si el proceso que tiene el candado
interproceso queda colgado indefinidamente en vez de terminar o morir --
seguiria tomado hasta que ese proceso termine, muera, o alguien lo mate a
mano, sin ningun mecanismo de recuperacion distinto (a proposito, ver
docs/COPILOT_PROCESS_LOCK_2C.md).

**TG10911576 -- resuelto y con prueba de regresion.** El coordinador de
Copilot reintentaba en bucle un item que ya habia fallado por el mismo
adjunto rechazado en el tick anterior, tras un reinicio del backend con
`copilot_queue_enabled=1` heredado. Corregido en
`procesar_siguiente_de_cola`; prueba
`test_coordinador_no_reintenta_en_bucle_un_adjunto_rechazado_tras_reinicio`
en verde. Detalle en docs/HISTORIAL_TECNICO_2026.md.

**Preview `32387a88f945414da6fb9d5fb912e2a7` -- expirado, huerfano, sin
accion posible.** Preview EDIT de JOLARTE creado 2026-09-05T13:35:38,
expirado 2026-09-05T14:05:38, `consumed=0`. Es un borrador intermedio del
mismo guardado: dos previews mas sobre el mismo `source_hash`
(`7C8EF3CD...5C353`) se generaron en la misma ventana de 22 minutos, y el
tercero (`c54be5b8`, 13:53:41) SI se consumio a las 13:55:44 en la
operacion `8bdb4096` que hoy es el estado productivo (seccion 3). Este
preview no se puede aplicar ni recrear: esta expirado y su `source_hash`
ya no es el productivo. No requiere ninguna accion; se documenta solo
para que quede trazado en la auditoria. No es "urgente" en el sentido de
requerir intervencion -- fue superado por su propio sucesor antes de
expirar.

**Pendientes documentados de fases anteriores, sin resolver:**
- ACTUALIZAR DATA: panel de detalle de producto con navegacion
  anterior/siguiente, tarjetas moviles dedicadas para el asistente de
  planes. (Chips removibles de filtros duplicado/colision/solo-ZK, seccion
  de solo lectura "Solo en ZK" con detalle+paginacion, y enlace directo
  Historial -> detalle de plan ya se resolvieron en `9e9169f`.)
- Alta desde ZK: exportar filas "Solo en ZK" con el exportador existente
  (la alta multiple en un solo lote ya se resolvio, ver T1-T8 mas arriba).
- Bridge de Copilot: recuperacion manual de items varados -- RESUELTA en dos
  tandas (la primera no habia quedado documentada acá). `84defc8`
  (2026-09-16): `reintentar_manualmente_tras_revision`/boton "Reintentar
  manualmente", solo para `ERROR_REQUIERE_REVISION` (resultado incierto tras
  hacer clic en Enviar) -- limpia los 4 rastros de envio y arranca una
  conversacion NUEVA, riesgo de duplicado aceptado explicitamente. Falta
  todavia la notificacion inmediata en el momento del fallo (hoy
  `avisar_si_lote_listo` solo avisa cuando TODO el lote termina). Sesion
  2026-09-18: `enviar_correccion_manual`/boton "Enviar correccion" (
  `CorreccionForm.tsx`), para el otro caso -- item en `ERROR` porque Copilot
  SI respondio pero sin las seis etiquetas (`ResultadoInvalido`). A
  diferencia del anterior, reabre la MISMA conversacion (`copilot_chat_url`,
  que `_aplicar_respuesta` dejo de borrar en este caso especifico) con un
  mensaje escrito a mano, sin perder la discusion ya tenida; reusa el mismo
  mecanismo de reanudacion que responder una auditoria
  (`LISTA_PARA_REANUDAR` + fila en `togroup_item_audits`).
- Fichas TOGroup: la seccion de resultados (`TogroupResultadosLista` + su
  barra de acciones) ya usa el ancho completo desde `84defc8`
  (2026-09-16) -- el `max-w-6xl` de `TogroupPipelinePage.tsx` sigue aplicado
  solo al header/formulario/configuracion, a proposito.
- `AppShell.test.tsx::"muestra el aviso de modo de prueba..."`: flake
  intermitente ya presente en `master` sin ningun cambio de este plan
  (confirmado con `git stash` contra el commit limpio antes de la Tanda 2:
  2-4 fallos de 11 en corridas aisladas repetidas). No es una regresion;
  arreglo pendiente de investigar la causa real de fondo.
- `test_dashboard_service.py::test_la_cache_no_lleva_la_ruta_del_excel_en_el_nombre`:
  falso positivo aleatorio (~5,7% de las corridas) porque el fixture
  `swr_settings` (linea 457) nombra el Excel de prueba `bd.xlsm` -- su stem
  ("bd") son dos digitos hexadecimales validos, asi que a veces coincide
  por azar con una subcadena del hash de 16 caracteres que nombra el
  archivo de cache (`dashboard_cache_<hash>.json`). Preexistente desde
  `d34ca88`, no lo toco este plan. Arreglo de una linea: renombrar el
  fixture a un stem no-hexadecimal.

## 5. Referencias

Manual tecnico del sistema (TI y Claude: arquitectura, encendido, caidas, errores, emergencias, pantallas, API, flujos, riesgos; anexo A para Claude): docs/MANUAL_TECNICO_GTG_BIDATA.md -- leer solo la seccion necesaria.

Historial tecnico completo (fase por fase, con hashes, benchmarks y
evidencia): docs/HISTORIAL_TECNICO_2026.md.
Contexto anterior a 2026-08-19: CLAUDE_HISTORICO_20260819.md.

Documentos por area: docs/INDEX.md (una linea por documento, agrupado por area).
