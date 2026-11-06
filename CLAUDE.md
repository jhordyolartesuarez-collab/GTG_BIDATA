# GTG.BIDATA

Proyecto productivo funcional localmente y mediante Tailscale Funnel.

**ANTES DE CUALQUIER PROMPT/TAREA: leer `docs/REGLAS_ANTES_DE_CADA_PROMPT.md` y cumplirlo.** Nace de 5 caidas en
produccion (carpeta de produccion intocable, verificar por la entrada publica del Funnel, nada de reiniciar sin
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

Una linea por tema; el texto completo anterior (archivado 2026-11-06) esta en docs/HISTORIAL_TECNICO_2026.md,
seccion "CLAUDE.md seccion 4 archivada". Estados tal como estaban escritos: reconstruir con git antes de afirmarlos.

**Sin desplegar (segun lo ultimo escrito):**
- DESCARGA CONTENEDORES (2026-11-03): se importa desde la web a `DATA_DIR/importaciones/`; el Excel de importaciones
  nunca se escribe. docs/DESCARGA_CONTENEDORES.md.
- Aprobacion de dispositivos desactivada (2026-10-29): `DEVICE_APPROVAL_REQUIRED=false` por defecto, `true` vuelve
  al flujo anterior. docs/DEVICE_AUTHORIZATION.md.
- Mascota (2026-10-23): fases 1-2 mergeadas, 3A en rama. Solo LEE y PROPONE (al borrador del editor); 3B/3C =
  excepcion de Jhordy, siempre un clic suyo por cada cambio real. docs/MASCOTA.md.
- Almacen de repuestos (2026-10-22): todo en la base auxiliar, nunca XLSM ni ZK; carga inicial bloqueada hasta
  resolver el Excel de errores. docs/ALMACEN_REPUESTOS.md.
- Vista previa editable de informes + `ACTUALIZAR_DESDE_GITHUB.cmd` (2026-10-07): lo editado nunca se guarda en el
  servidor. docs/CAPTURA_FUENTES_EQUIPO.md (Fase 9), docs/GUIA_ACTUALIZAR_PC.md.
- Casos de Fotos de fuentes, Fase 4 (2026-10-06): fuente unica `ACCIONES`/`CAMPOS` en `casos_service.py`; JOLARTE
  NO tiene la autoridad final (`AUTORIDAD_CASOS` = EVENTURA). docs/CASOS_FOTOS_FUENTES.md.
- Usuario EVENTURA, Fase 3 (2026-10-06): contrasena temporal + 403 `CAMBIO_DE_CONTRASENA_REQUERIDO`.
  docs/USUARIO_EVENTURA.md.
- Rendimiento, Fase 2 (2026-10-06); pendiente medir Funnel desde celulares. docs/RENDIMIENTO_FASE2.md.
- Fotos de fuentes, reglas por tipo / camara propia (2026-10-05); pendiente prueba en celular real.
  docs/CAPTURA_FUENTES_EQUIPO.md (Fase 8).

**Hecho (solo referencia):** Plan mega UX (`PLAN_MEGA_UX_20260924.md`), auditoria visual 2026-09-16, ficha tecnica
en celular (`e7ff935`), conexion de ventanas T1-T10 (`PLAN_CONEXION_VENTANAS.md`), borradores en servidor
(`ffe4d1b`, sin probar con 2 dispositivos), repuestos TOTAL (docs/REPUESTOS_TOTAL_FICHA.md -- nunca escribir en un
input dentro de `.r-table-row`: son cantidades de pedido), TG10911576 (con prueba de regresion), preview `32387a88`
(expirado, sin accion posible).

**Subagentes de solo lectura** en `.claude/agents/`: `verificador`, `revisor`, `auditor-hash`.

**Fase 2C, candado interproceso de Copilot:** commiteada (`40a4803`). docs/COPILOT_PROCESS_LOCK_2C.md.

**Bridge de Copilot, falta para produccion real:** (a) nunca se probo cola -> varios items reales -> respuesta
aplicada con el candado 2C de por medio; (b) los casos de error solo se dispararon contra dobles; (c) un proceso
colgado con el candado lo retiene sin recuperacion automatica (a proposito). Falta notificar en el momento del
fallo (hoy `avisar_si_lote_listo` solo avisa al terminar el lote).

**Pendientes sin resolver:**
- ACTUALIZAR DATA: detalle de producto con anterior/siguiente; tarjetas moviles del asistente de planes.
- Alta desde ZK: exportar filas "Solo en ZK" con el exportador existente.
- Flake `AppShell.test.tsx::"muestra el aviso de modo de prueba..."` (preexistente, causa sin investigar).
- Falso positivo ~5,7% en `test_dashboard_service.py::test_la_cache_no_lleva_la_ruta_del_excel_en_el_nombre`:
  renombrar el Excel del fixture `swr_settings` (`bd.xlsm`) a un stem no hexadecimal.

## 5. Referencias

Historial tecnico completo (fase por fase, con hashes, benchmarks y
evidencia): docs/HISTORIAL_TECNICO_2026.md.
Contexto anterior a 2026-08-19: CLAUDE_HISTORICO_20260819.md.

Documentos por area: docs/INDEX.md (una linea por documento, agrupado por area).
