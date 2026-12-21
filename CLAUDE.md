# GTG.BIDATA

Proyecto productivo funcional localmente y desde internet por Cloudflare: `app.gtgbidata.org` entrega las pantallas
y el tunel lleva `/api` a la PC (desde 2026-12-12, docs/ENTRADA_CLOUDFLARE.md). Netlify (`gtg-bidata.netlify.app`) solo
muestra una página que lleva a la nueva y ofrece el APK (desde 2026-12-18). El Tailscale Funnel ya no se usa: no atribuirle latencias ni caidas.

**ANTES DE CUALQUIER PROMPT/TAREA: leer `docs/REGLAS_ANTES_DE_CADA_PROMPT.md` y cumplirlo.** Nace de 5 caidas en
produccion (carpeta de produccion intocable, verificar por la entrada publica `app.gtgbidata.org`, nada de reiniciar sin
autorizacion, cambios chicos y reversibles).

El detalle historico fase por fase (2026-08-24 a 2026-09-05) esta en
docs/HISTORIAL_TECNICO_2026.md y el contexto previo en
CLAUDE_HISTORICO_20260819.md. No cargarlos completos; consultar solo el
fragmento necesario. Este archivo (CLAUDE.md) es el resumen operativo
vigente: reglas inmutables, arquitectura, estado productivo, decisiones
activas y pendientes. Antes de continuar cualquier trabajo, reconstruir el
avance real con `git status`/`git diff`/`git log`, nunca asumir el estado
por lo escrito aqui.

## Cómo buscar y recordar (Obsidian + graphify)

**Obsidian (`docs/`) es el cerebro: el porqué, las decisiones, lo pendiente. graphify es el mapa del código: dónde está y
quién lo usa.** El mapa incluye también los documentos, así que une los dos.

1. **Al empezar:** las 10 primeras líneas de `docs/BITACORA_CAMBIOS.md` y, en `docs/INDEX.md`, el documento del área. Leer
   solo el fragmento necesario.
2. **Código:** graphify antes que grep (`~/.local/bin/graphify query "..." --budget 1200`, `explain`, `path`), desde
   `Documents/GTG_GRAPHIFY`, que es un clon de `master`. Si su `HEAD` no es el de `origin/master`: `git pull --ff-only &&
   GRAPHIFY_BACKEND=none ~/.local/bin/graphify update .`. Una rama sin fusionar no está en el mapa.
3. **Antes de cambiar algo compartido:** `graphify affected "ruta/archivo.py" --depth 1` (o `"funcion()"` si el
   nombre es único), para ver qué más se rompe.
4. **Al cerrar:** una línea ARRIBA en la bitácora. La decisión, en el documento del área, con los nombres de función entre
   comillas invertidas (así graphify une nota y código) y `[[DOCUMENTO]]` para enlazar notas. Documento nuevo: su línea en
   `docs/INDEX.md`. Lo que solo le sirve a Claude va a su memoria.
5. **Límites:** graphify no ve los textos de pantalla (eso se busca con grep). Si una nota contradice al código, manda el
   código y se corrige la nota en el mismo PR.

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
detalle en docs/DECISIONES_ACTIVAS.md) -- exclusion real de sistema operativo sobre la
sesion de Copilot, distinto del `threading.Lock()` `_driver_lock` que solo
protege hilos del mismo proceso.

**Reintentos automaticos**: el coordinador de Copilot nunca reintenta en
bucle un item que ya fallo por el mismo motivo en el tick anterior (ver
incidente TG10911576, docs/DECISIONES_ACTIVAS.md). Nunca reintentar automaticamente un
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
  `app.core.copilot_process_lock` (Fase 2C, ver docs/DECISIONES_ACTIVAS.md) +
  `togroup_prompt_templates.py` / `togroup_response_normalizer.py`.

Detalle completo de cada pieza en docs/*.md referenciados en la seccion 5.

## 3. Estado productivo actual

Verificado por hash real de archivo (no solo por documento) el 2026-12-02:

- XLSM productivo: `29B913E06E202086C886880FB22119F6FCFAEE8A0FEFCA98E693A7681040105C`.
  Coincide con `operations.source_hash_after` de la ultima operacion con
  `replacement_performed=1` (`02b5f0a9`, 2026-12-01T10:04). Cadena sin huecos
  desde el `D887BF1F...A7F1` documentado el 2026-09-25 (`dc759d41`): 81
  operaciones, cada `source_hash_before` igual al `source_hash_after` anterior.
- ZK productivo: `A5D6DEDDD951EB7C19DAF247B4D4B11CEB2FF20605EA5FF11ACB4C0BAE70B12C`
  (igual a `operations.zk_hash` de esa misma operacion).
- Libro (dato del 2026-09-25): una sola hoja (BD_PRODUCTOS), tabla A1:CL7623, 90 columnas, sin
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
(`C:\GTG_BIDATA_DATOS` en la PC servidora, ya no la carpeta de red;
`TEMP_DIR` debe vivir en el mismo disco para que `os.replace()` sea atomico). `LEGACY_EXCEL_PATH` + `PRODUCTION_ROOT`
son el fallo-cerrado que exige que `EXCEL_PATH` no sea el legado. Rutas de
la interfaz que ya reemplazan flujos previos:
`/administracion/conciliacion`, `/administracion/actualizar-data`,
`/productos/nuevo-desde-zk`. La interfaz misma nunca muestra estas rutas
de servidor al usuario (regla de la seccion 1); esta lista es solo para
quien mantiene el proyecto.

## 4. Decisiones activas y pendientes

Una línea por tema. El detalle está en Obsidian: docs/DECISIONES_ACTIVAS.md (buscar el título y leer solo ese párrafo)
y en el documento que cada línea nombra.

**En producción (comprobado el 2026-12-02):**
- **Guía de repuestos** (`/almacen/guia`): solo `ALMACEN_REPUESTOS`; RUC, razón social y técnico de Garantías, única
  excepción a «nunca datos del cliente». docs/ALMACEN_REPUESTOS.md.
- **OT en Garantías**: reemplaza a los Casos (quitados; sus tablas siguen). Nunca reintenta: una OT INCIERTA se revisa en
  Garantías, no en GTG. `GARANTIAS_CLAVE_CIFRADO` vacía = apagado. Control `/ot-garantias` (2026-12-04, comprobado por
  Jhordy): menciones al crearla y estado LEÍDO de Garantías cada `OT_ESTADO_CADA_MIN` (solo lee la página de detalle;
  Terminado avisa a Importaciones; Anulado deja pedir otra OT). docs/OT_GARANTIAS.md.
- **Cerebro de IA de Fichas TOGroup**: se elige en Estado técnico; una conversación se reanuda con el cerebro de su URL.
  Nunca disfrazar la automatización. Texto visible con la IA elegida (`useNombreIa()`, `_nombre_modelo_ia()`); graphify
  no ve cadenas: al agregar una opción, buscar también los textos. docs/AISTUDIO_CEREBRO.md.
- **Roles MARKETING y GARANTIAS**: solo ven packings; `deps.require_ver_packing` rechaza toda escritura salvo los dos POST
  del informe de marketing, que no guardan nada, y el chat del packing (todas las áreas, 2026-12-19). IMPORTACIONES y
  OPERACIONES además buscan productos (solo GET); sin almacén.
- **Operaciones sin PC** (2026-12-21): con la PC apagada registran en Supabase y la PC lo recoge y lo borra al encender
  (`SUPABASE_OPERACIONES`). Solo Operaciones y el administrador; Calidad ya no. docs/OPERACIONES.md, «Sin PC».
- **Excel DESCARGA CONTENEDORES**: se importa desde la web; el Excel de importaciones nunca se escribe.
  docs/DESCARGA_CONTENEDORES.md.
- **Usuarios** (`/usuarios`): rol, acceso y permisos desde la web; reglas solo en `usuarios_service`, registro en
  `usuario_eventos`. Siempre queda un administrador activo; JOLARTE no se cambia desde la web. Manual §11.
- **Ver como** (botón en `/usuarios`, 2026-12-19): el administrador mira con los permisos de otro rol; lo aplica el
  servidor (`deps._ver_como`), solo baja permisos y toda escritura da 423. Manual §11.
- **Dispositivos**: `DEVICE_APPROVAL_REQUIRED=false`; credenciales correctas aprueban el dispositivo. «Es mi celular»
  (2026-12-12): opcional por persona, se suma a la contraseña y nunca la reemplaza. docs/DEVICE_AUTHORIZATION.md.
- **Mascota**: nunca guarda, envía ni borra (`FINALES` en `pantalla.ts` + candado de `api/client.ts`, 423
  `MASCOTA_NO_GUARDA`). No decide qué es un error ni reimplementa reglas. Lotes solo como borradores y solo para el
  administrador. Al sumar una pantalla o filtro, agregar su frase en `SINONIMOS`. docs/MASCOTA.md.
- **Almacén de repuestos**: todo en la base auxiliar, nunca XLSM ni ZK. Stock = suma del kardex; kardex, chat y código
  protegidos por triggers. docs/ALMACEN_REPUESTOS.md.
- **Informes con vista previa**: sin edición, PDF idéntico byte a byte; lo editado nunca se guarda ni toca
  `observaciones.json`. `ACTUALIZAR_DESDE_GITHUB.cmd` usa solo `git merge --ff-only`. docs/GUIA_ACTUALIZAR_PC.md.
- **EVENTURA / contraseña temporal**: `users.debe_cambiar_password` hace que el BACKEND responda 403 a todo salvo /me,
  /change-password y /logout (`require_sesion` vs `require_authenticated_user`). docs/USUARIO_EVENTURA.md.
- **Rendimiento Fase 2**: una petición autenticada no espera escrituras; cachés con renovación anticipada, nunca con un
  guardado en curso. docs/RENDIMIENTO_FASE2.md.
- **Fotos de fuentes**: cámara propia (nada de `<input capture>`), foto a tamaño original, informes sin descartar ni
  recomprimir fotos. docs/CAPTURA_FUENTES_EQUIPO.md.
- **Borradores en el servidor** (`product_drafts`): por usuario, no compartidos; sondeo de 5 s a propósito.
- **Repuestos TOTAL**: el recolector solo lee; nunca escribir en un input dentro de `.r-table-row` (son cantidades de
  pedido). docs/REPUESTOS_TOTAL_FICHA.md.
- **Candado de Copilot (Fase 2C)**: `copilot_process_lock`, lo libera el sistema operativo; nunca TTL ni PID.
  docs/COPILOT_PROCESS_LOCK_2C.md.

**Cerrado, solo historia:** plan mega UX, auditoría visual, ficha en celular, conexión de ventanas, TG10911576, preview
`32387a88` (huérfano, sin acción).

**Pendiente:** rol OPERACIONES (docs/OPERACIONES.md): que Jhordy diga qué datos escribe operaciones;
flujo completo cola -> varios ítems reales de Copilot con el candado; notificación inmediata al fallar un
ítem; detalle con anterior/siguiente en ACTUALIZAR DATA; exportar «Solo en ZK»; pruebas intermitentes
`AppShell.test.tsx` (aviso de modo de prueba) y `test_dashboard_service.py` (fixture `bd.xlsm`).

**Subagentes de solo lectura** (`.claude/agents/`): `verificador`, `revisor`, `auditor-hash`.

## 5. Referencias

Manual tecnico del sistema (TI y Claude: arquitectura, encendido, caidas, errores, emergencias, pantallas, API, flujos, riesgos; anexo A para Claude): docs/MANUAL_TECNICO_GTG_BIDATA.md -- leer solo la seccion necesaria.

Historial tecnico completo (fase por fase, con hashes, benchmarks y
evidencia): docs/HISTORIAL_TECNICO_2026.md.
Contexto anterior a 2026-08-19: CLAUDE_HISTORICO_20260819.md.

Documentos por area: docs/INDEX.md (una linea por documento, agrupado por area).
