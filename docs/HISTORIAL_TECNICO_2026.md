# Historial tecnico GTG.BIDATA (fases 2026-08-24 a 2026-09-04)

Archivo de contexto extenso movido fuera de CLAUDE.md el 2026-09-07 para
mantener CLAUDE.md por debajo de 40.0k caracteres. No cargar completo salvo
necesidad puntual; consultar solo la fase relevante. El resumen operativo
vigente (reglas inmutables, estado productivo actual, decisiones activas y
pendientes) vive en CLAUDE.md; este archivo es el detalle historico que lo
respalda, fase por fase, en orden cronologico.

## Conciliacion administrativa (fase 2026-08-24)

Un guardado que no puede confirmar el estado del archivo queda en
UNCERTAIN_REQUIRES_RECONCILIATION y bloquea los commits siguientes.
Se resuelve desde /administracion/conciliacion, tambien desde celular.

Nunca implementar ni exponer: forzar, ignorar, desbloquear, marcar
completada, cerrar Excel, terminar procesos, restaurar automaticamente
un estado incierto ni editar SQLite a mano.
Un diagnostico INDETERMINATE no se puede resolver desde ninguna interfaz.

diagnose() es de solo lectura e idempotente; resolve() solo escribe en la
base auxiliar, nunca en un Excel.
Toda conciliacion exige reautenticacion, token de un solo uso, la palabra
exacta CONCILIAR y un motivo.

La interfaz nunca muestra rutas del servidor, hashes completos por
defecto, tokens ni texto de excepciones. La traduccion de errores vive en
save_error_catalog.py, fuente unica; no duplicarla en TypeScript.

Antes de cualquier reemplazo real corre file_availability_service en tres
puntos (inicio, antes del respaldo, antes del reemplazo). WinError 5 en
os.replace NO significa falta de permisos: significa destino abierto sin
compartir borrado. No afirmar causas que no se puedan demostrar.

Detalle: docs/ADMINISTRATIVE_RECONCILIATION.md, docs/FILE_LOCK_PRECHECK.md,
docs/SMART_ERROR_HANDLING.md, docs/RECONCILIATION_USER_GUIDE.md,
docs/RECONCILIATION_INCIDENT_RUNBOOK.md.

## Saneamiento de calcChain (fase 2026-08-24)

xl/calcChain.xml es cache, no datos. Su eliminacion del paquete de salida
es incondicional al modo de la operacion: se elimina siempre que exista
en el origen, no solo al agregar filas. No podar entradas sueltas de la
cadena -- el atributo i se hereda, podar produce cadenas incorrectas.
Eliminar SIEMPRE la parte completa junto con su relacion en
workbook.xml.rels y su Override en Content_Types.xml, nunca por separado.

Antes de reemplazar cualquier temporal, calc_chain.audit() debe confirmar
consistent=True. Si no, TEMP_VERIFICATION_FAILED, nunca reemplazar.

Bloqueo de mantenimiento (MAINTENANCE_LOCK) es un candado distinto del de
reconciliacion: se usa cuando el estado del archivo se conoce con
exactitud y se esta corrigiendo, nunca cuando es incierto. No reutilizar
el marcador de reconciliacion para esto.

Hash productivo verificado tras el saneamiento del 2026-08-24:
17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299

Detalle: docs/CALCCHAIN_SANITIZATION.md, docs/CALCCHAIN_INCIDENT_20260824.md.

## Migracion global CJ/CK/CL (fase 2026-08-24)

CJ (AVANCE), CK (VIGENTE) y CL (FT. WEB) migran de formula heredada a
valor calculado por GTG.BIDATA, para las 7,622 filas. CI (N ORDEN) NO se
toca nunca; se verifica antes y despues.

Las reglas no se redefinen: CJ sale de avance_service, CK de
vigente_service y CL de ft_web_service -- los mismos modulos que ya usa
el guardado de una fila. No replicar la formula legacy: solo revisaba
Campo1/Valor1 y la regla aprobada revisa las 31 parejas. Las diferencias
que eso produce son mejoras intencionales, no errores, y la auditoria las
clasifica por naturaleza.

Nunca inventar un valor. Modelo ausente, ambiguo o fuente ZK caida ->
fila BLOCKED_BY_ZK, CK UNDETERMINED y NO se genera copia candidata.

Nada codificado por posicion: hoja y tabla por relacion, columnas por
encabezado, ultima fila leida de la hoja. 7623 no es un limite fijo.

Antes de escribir se comprueba que ningun grupo de formula compartida
cruce la frontera del rango. Despues, si queda UNA sola formula en CJ:CL
o un grupo sin maestra, la candidata no se publica.

APLICADA A PRODUCCION el 2026-08-25 (operacion
49f509c37cb24791a35def13788c7798, estado COMPLETED), tras la validacion
manual en Excel de la candidata 2 y con autorizacion explicita del usuario.

Sigue sin existir endpoint ni boton que reemplace produccion: la interfaz
no ofrece commit productivo y la prueba que enumera el esquema OpenAPI
sigue en verde. La unica ruta es el script de consola
backend/scripts/aplicar_candidata_a_produccion.py, que exige la palabra
exacta CONFIRMAR, comprueba disponibilidad en tres puntos, respalda antes
de tocar nada y restaura desde el respaldo si la verificacion posterior
falla. No ejecutarlo de nuevo sin autorizacion explicita.

Estado real del libro: UNA sola hoja (BD_PRODUCTOS) desde el 2026-08-07,
no 9. Tabla data A1:CL7623, 90 columnas. 17 entradas ZIP tras aplicar la
candidata 2 (eran 21: se fueron los dos externalLinkN.xml y sus .rels).
Verificado el 2026-08-25: sin calcChain, sin externalLinks, 0 formulas en la
hoja, 0 calculatedColumnFormula, VBA presente.

El hash productivo CAMBIA con cada guardado normal: no es una constante del
proyecto. El del libro migrado (E48E12A1...1BC1D7C8) duro 66 minutos; dos
ediciones ordinarias de una sola celda lo movieron el mismo dia. Verificar
siempre contra el historial (operations.source_hash_after de la ultima
operacion con replacement_performed=1), nunca contra un valor escrito en un
documento. Un hash que no coincide con la documentacion NO significa que la
produccion este en estado desconocido: significa que hay que reconstruir la
cadena antes de afirmar nada.

Hash productivo al cierre del 2026-08-25:
B9C843FFA1F39C1E9BD3C5FC38963B4F822CED7D116D30C26F2FFA93D722C29F
Cadena verificada: 17720BEC...2A7299 -> [49f509c3, migracion CJ/CK/CL]
E48E12A1...1BC1D7C8 -> [f6206abe, EDIT fila 7584 col U] 12F32A2A...0834809E
-> [a42f9a04, EDIT fila 7584 col C] B9C843FF...D722C29F. Cada hash_before
coincide con el hash_after anterior; los tres respaldos existen y su hash lo
confirma. ZK intacto: 3AECCC5C...C436776.
Estado previo a la migracion (17720BEC...2A7299) respaldado y verificado en
backups/migracion_cjckcl_20260825_125846/.
Candidata 1, evidencia historica:
CE92488527EA1FCE1F9BED9BAFFCC1501F3139AA3415951DA15CBC7FB8DBE506

Detalle: docs/GLOBAL_CALCULATED_COLUMNS_MIGRATION.md,
docs/GLOBAL_CJ_CK_CL_AUDIT.md, docs/GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md,
docs/EXCEL_EXPORT_IMPORT_FUTURO.md.

## Vinculos externos del libro (fase 2026-08-25)

Cero formulas en CJ:CL NO demuestra que un vinculo externo este sin uso.
Excel muestra "Modificar vinculos" porque el paquete lo DECLARA, no porque
una celda lo use. Auditar siempre el paquete completo: celdas, tabla,
nombres definidos, validaciones, formatos condicionales, conexiones y el
VBA DESCOMPRIMIDO (oletools), nunca un barrido de bytes del .bin.

xl/tables/table1.xml guarda una calculatedColumnFormula por columna: la
formula que Excel reescribe al agregar una fila. Vive en la tabla, no en la
hoja, y sobrevive a migrar las celdas a valor. Si queda, la migracion no es
duradera: la primera fila nueva reinyecta la formula heredada.

Clasificacion de un vinculo: STILL_REQUIRED (lo usa una celda),
PARTIALLY_REFERENCED (lo usa una columna calculada, un nombre definido, una
validacion), OBSOLETE_AFTER_MIGRATION (nadie), INDETERMINATE.

Solo se elimina OBSOLETE_AFTER_MIGRATION. No existe parametro ni bandera
que lo relaje -- hubo uno (permitir_parcial) y se elimino por contradecir
la regla. Para eliminar uno parcialmente referenciado: quitar antes sus
referencias y VOLVER A AUDITAR. La clasificacion se gana resolviendo
referencias, nunca declarandola.

Al quitar un vinculo van SIEMPRE juntos: la parte externalLinkN.xml, su
.rels, su Override en Content_Types, su Relationship en workbook.xml.rels y
su externalReference en workbook.xml (y el contenedor externalReferences si
queda vacio). Todo por corte de bytes, nunca reserializando.

x15ac:absPath NO es un vinculo: es la carpeta donde Excel guardo el libro.
Se conserva.

temp_verification_service protege xl/externalLinks/ a proposito: un
guardado normal jamas debe tirar un vinculo. No debilitar esa comprobacion;
cuando la eliminacion sea el objetivo, demostrar que es la unica diferencia.

La candidata 2 se APLICO a produccion el 2026-08-25: ese hash es ahora el
del libro productivo. El libro ya no tiene vinculos externos ni formulas
de columna calculada.

Detalle: docs/EXTERNAL_LINKS_REMOVAL.md.

## Catalogo de pendientes y filtros del dashboard (fase 2026-08-25)

La definicion de cada filtro de pendientes vive en pending_flags.py y en
ningun otro sitio. evaluar() es una funcion pura sin E/S: solo LEE lo que ya
calcularon validation_service, avance_service y las columnas CK/CL
almacenadas. No reimplementa ninguna regla; si una regla cambia, cambia en su
servicio.

La consumen los DOS lados: dashboard_service cuenta con ella y
listing_service filtra con ella. Por eso la cifra de una tarjeta y el total
del listado al pulsarla son el mismo numero por construccion, no por una
prueba que los compare.

Toda fila de "Pendientes por seccion" abre el listado YA FILTRADO. El tipo de
PendingRow exige el id del filtro: no se puede construir una fila sin el.

Los subtipos de Campo/Valor (campo_sin_valor, valor_sin_campo,
sin_especificaciones, hueco_intermedio) existen como FILTRO pero llevan
grupo="campo_valor" y NO vuelven al dashboard como fila: la unificacion del
2026-08-13 los retiro porque contaban dos veces el mismo producto junto a
"Errores Campo/Valor". Su desglose sigue en su panel propio.

incompleto == con_errores y especificaciones == sin_especificaciones son
sinonimos EXACTOS. El alias se copia del canonico, nunca se evalua aparte.

VIGENTE/DESCONTINUADO/FT.WEB se leen de las columnas ALMACENADAS, que desde
la migracion SON el valor calculado. DashboardSummary.vigente sigue saliendo
de la consulta en vivo a ZK: es otro indicador, no el mismo con otra
implementacion. Pueden separarse si ZK cambia y no se ha corrido el refresco
global.

Un id de filtro desconocido es 422 (FILTRO_PENDIENTE_DESCONOCIDO), nunca un
filtro ignorado en silencio que devuelva el catalogo entero.

Los pendientes por grupo NO viajan en /complete: 688 grupos de subfamilia por
20 contadores son ~410 KB y desharian la optimizacion remota del 2026-08-06.
Van en /api/dashboard/pendientes, derivados de la misma pasada cacheada.

En el frontend nadie construye "/productos?..." a mano: todo pasa por
utils/productFilters.ts.

Detalle: docs/DASHBOARD_PENDING_FILTERS.md.

## Reimportacion XLSX y comparacion de tres vias (fase 2026-08-26)

El analisis de un archivo reimportado NO escribe nada: ni el XLSM, ni ZK, ni
SQLite, ni marca la exportacion como reimportada. Devuelve una propuesta.

Cada celda se compara con TRES valores: A el exportado (sale de export_rows,
NUNCA del archivo), B el productivo de ahora, C el importado. Con dos vias un
archivo editado hace horas pisaria en silencio lo guardado mientras tanto.

Un hash global distinto NO bloquea nada: el hash del XLSM cambia con cada
guardado normal. Se informa y su procedencia se reconstruye encadenando
operations.source_hash_before con el source_hash_after anterior. Si el hash de
partida no aparece en la cadena, procedencia_reconstruida es false y se dice.

Un borrado exige la evidencia del valor exportado. Sin A, una celda vaciada
conserva lo productivo y pide decision explicita; nunca se propone el borrado.

Columna ausente = no modificar. fila_propuesta arranca con el valor PRODUCTIVO
de las 86 editables; sin eso una columna que el archivo no trae llegaria vacia
al detector de cambios y se leeria como borrado masivo.

La identidad manda sobre el numero de fila: cada fila busca su exportada por
Modelo+SKU y solo despues por posicion. IDENTITY_CHANGED y
SOURCE_PRODUCT_MISSING bloquean y exigen resolucion explicita -- ninguna
identidad se reasigna sola, y no hay coincidencias aproximadas.

CI:CL importadas se muestran como CALCULADAS_IGNORADAS junto al valor confiable
y NUNCA entran en fila_propuesta. El valor definitivo lo calculan
avance_service, vigente_service (contra ZK) y ft_web_service en el pipeline
comun; no se reimplementan aqui.

TSV y XLSX comparten pipeline: los dos entran por
tsv_parser_service.parse_matriz y salen por /api/audit/preview-hybrid. No
existe un segundo Modo Hibrido ni una segunda via de escritura; el unico POST
nuevo es /api/exports/import/xlsx y esta declarado en la lista blanca.

Una formula REAL (<f> o calculatedColumnFormula) bloquea el archivo. Un texto
que empieza por =, +, - o @ es texto y se importa intacto: la diferencia es de
formato en el XML, no de apariencia.

xlsx_import_guard corre ANTES que openpyxl, siempre. Rechaza por codigo estable
(ZIP_BOMB, PATH_TRAVERSAL, ARCHIVO_CIFRADO, XML_CON_DOCTYPE...), nunca con el
texto de una excepcion de Python.

Detalle: docs/PRODUCT_XLSX_IMPORT.md.

## ACTUALIZAR DATA: modos, plan inmutable e interfaz (fase 2026-08-27, Fase 4)

Referencia viva verificada el 2026-08-27 al reanudar Fase 4: XLSM
D6ED5A48CE9F6D9CF385FEDC523D35FB84F8E48B7C9F3E45C679562A2905A6A4, ZK
3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776. Ambos
coinciden exactamente con lo documentado al cierre de Fase 3: no hubo cambio
externo que reconciliar y no se detuvo la fase.

El backend de Fase 3 (`update_data_fields.py` catalogo, `update_data_plan_service.py`
plan + revalidacion de tres vias) ya existia y estaba probado (88 pruebas
verdes) pero sin exponer por HTTP. Fase 4 lo expone extendiendo
`api/routes/actualizar_data.py` -- nunca un router paralelo:

  - `GET /{analisis_id}/modos`: conteo REAL de cada modo contra el analisis
    vigente (nunca una cifra codificada).
  - `GET /{analisis_id}/candidatas`: celdas seleccionables filtradas
    (clasificacion, campo, marca/familia/subfamilia/lnegocio, cambio
    sustantivo, normalizacion, destino vacio, incluido/excluido).
  - `GET /{analisis_id}/productos` gano filtros de marca/familia/subfamilia/
    lnegocio/ck_cambia/cl_cambia, reutilizando `_filtrar` -- CK/CL son
    proyecciones por PRODUCTO, no candidatas por celda, y viven en la vista
    de productos que ya existia.
  - `POST /{analisis_id}/plan`: congela el plan inmutable. El `plan_id`
    devuelto ES un `preview_id` real de `preview_service` -- se arma
    reutilizando `build_rows_from_selection` + `audit_service.preview_edit`
    (el MISMO pipeline de `/preview`), y se le pasa a
    `update_data_plan_service.crear_plan(..., preview_id=...)`. Sin esa
    union, `DryRunPanel`/`CommitPanel` no podrian usar el plan.
  - `GET /plan/{plan_id}` y `POST /plan/{plan_id}/revalidar`: lectura del
    plan y su auditoria final de tres vias (procedencia, bloqueantes,
    aplicables, `puede_continuar`).

Frontend: `/actualizar-data` se renombro a `/administracion/actualizar-data`
(mismo patron que conciliacion y migracion CJ/CK/CL: `ProtectedRoute` solo
exige sesion, `require_admin` en el backend es la barrera real). La pagina
existente (analisis -> seleccion manual campo a campo -> preview/dry-run/
commit) se conserva intacta y se le agrego `PlanPanel` como flujo primario
basado en modos: elegir modo con conteo en vivo, filtrar candidatas por
clasificacion, incluir/excluir productos, crear el plan, ejecutar su
auditoria final (muestra si hay tramo `CAMBIO_EXTERNO_NO_REGISTRADO`, nunca
confundido con una operacion COMPLETED) y, si `puede_continuar`, reutilizar
`DryRunPanel`/`CommitPanel` con `plan.plan_id` como `previewId`.

Pendiente de Fase 4 (deliberadamente no construido en esta pasada): chips
removibles para el resto de filtros (duplicado/colision/solo-ZK, que
reutilizan las secciones de `/productos` ya existentes en vez de una vista
nueva), un panel de detalle por producto con navegacion anterior/siguiente,
tarjetas moviles dedicadas para el asistente de planes (hoy usa el mismo
layout responsive que el resto de la pagina) y el enlace directo desde
Historial al detalle de un plan. Fases 5 (dry-run aislado en los tres modos
por separado) y 6 (Playwright, documentacion completa de los 4 documentos
nuevos, rendimiento, reporte de 56 puntos) quedan para continuar la
siguiente sesion sobre esta base.

## ACTUALIZAR DATA: dry-run aislado y cierre (fase 2026-08-27, Fases 5-6)

`update_data_dryrun_service.ejecutar()` es el ensayo, uno por modo. Copia
`settings.EXCEL_PATH` a un temporal descartable y opera SOLO ahi: nunca abre
lock ni respaldo sobre el productivo (no pasa por `safe_save_service`), nunca
reutiliza la copia entre modos ni entre ejecuciones. Revalida de tres vias
contra produccion real (solo lectura, mismo motor que `revalidar()`) y
escribe las celdas aplicables con el MISMO `xlsm_xml_writer.write_plan` de
todo guardado real -- nunca una segunda logica de escritura.

Invariantes propias, reutilizando los analizadores de texto de la auditoria
CJ/CK/CL (`resolve_layout`/`iter_raw_rows`/`formula_inventory`): Nº ORDEN y
AVANCE identicos en TODAS las filas, Modelo/Sku intactos, 90 columnas, cero
formulas, sin calcChain/externalLinks/connections, VBA por paridad con el
origen (no presencia fija), y ninguna diferencia fuera de las celdas del plan
salvo VIGENTE/FT. WEB en filas que el plan si toco. Historial propio
(`update_data_dryruns`): hashes de la COPIA (nunca de produccion),
procedencia, contadores por naturaleza, invariantes, resultado.

Benchmark real (7.622 productos, XLSM y ZK productivos): `analizar()` 6,64s,
`crear_plan()` en aislado 0,33s (SOLO_CAMBIOS_SUSTANTIVOS, 426 productos, 491
celdas), `ejecutar()` **506,3s (~8,4 min)** [HISTORICO: superado el 2026-08-27,
hoy son 76,5 s], resultado OK, invariantes en
verde. El boton real "Crear plan inmutable" arma antes un preview completo
(~9,7s en Python puro) pero de punta a punta por el navegador vario entre
6,8s y mas de 90s sin cambios de codigo -- latencia variable del recurso de
red donde vive el XLSM, no un defecto. Hash del XLSM real identico antes y
despues. Causa verificada, no un defecto de
esta fase: `write_plan` reasigna la hoja completa (~14 MB) por celda
(strings inmutables) y recalcula CJ/CK/CL por fila tocada -- correcto para
el modo por defecto, impracticable sin un escritor de lote optimizado (como
el de la migracion CJ/CK/CL) para normalizaciones a escala (~14.143 celdas).
No se corrio esa medicion hasta el final: a este ritmo son horas, no minutos.

Playwright real (`e2e/actualizar-data.spec.ts`, 12 escenarios,
`desktop-1440` + `mobile-390`, backend real, WRITE_ENABLED sigue en su valor
de siempre): analisis, modos, candidatas, exclusion, plan, auditoria final,
ensayo aislado (nunca reclama "COMPLETED", hash sin cambios), repetirlo
dispara una ejecucion nueva, seleccion manual independiente. El backend en
vivo del puerto 8000 llevaba corriendo desde antes de esta sesion sin las
rutas de Fase 4/5 (sin `--reload`); se reinicio con autorizacion explicita
del usuario para poder verificarlas.

Filtros: "Errores de fuente" completado (ya estaba en el backend, faltaba el
chip). "Solo en ZK" investigado y descartado a proposito: `analizar()` nunca
crea un `ProductoComparado` para una clave que solo esta en ZK -- agregarlo
seria una vista nueva disfrazada de chip.

Diferido, con motivo (`docs/UPDATE_DATA_REPORTE_FINAL.md`): detalle de
producto con navegacion anterior/siguiente (vista nueva, no una a medias) y
el enlace Historial → plan (Historial lista reemplazos reales; un plan/ensayo
nunca crea esa fila, y hoy no existe ningun plan aplicado que enlazar).

Detalle: docs/UPDATE_DATA_DRYRUN.md, docs/UPDATE_DATA_USER_GUIDE.md,
docs/UPDATE_DATA_REPORTE_FINAL.md.

## Escritor XML por lote y cierre de advertencias (fase 2026-08-27)

Referencia viva verificada al abrir la fase: XLSM
EB62673A25BADC97BEA657A75B7867D527163FE9307EFA3452EF98A865302F1D (2.413.554
bytes, mtime 2026-08-27 15:11:13), ZK 3AECCC5C...C436776 (sin cambios). El hash
"EB62673A...D722C29F" del encargo NO existe: empalma el prefijo actual con el
sufijo del cierre del 2026-08-25 (B9C843FF...D722C29F). Son dos hashes
distintos, no una contradiccion de estado.

Cadena reconstruida desde el cierre del 2026-08-25:
B9C843FF...D722C29F -> [07119c05, EDIT] 82BC23C3...B43047C ->
**[CAMBIO EXTERNO NO REGISTRADO, entre el 25/08 17:33 y el 27/08 09:55]** ->
EA1C4E7A...4C879A48 -> [6b62cc86, EDIT] D6ED5A48...05A6A4 ->
[0c583c56, HYBRID] EB62673A...65302F1D = vivo. El tramo externo es real: ningun
`operations` lo explica. El E51DB86F que aparece en el historial de esa ventana
NO es produccion -- sale de una fixture de pytest; comprobarlo exige mirar
`source_path` y `usuario`, no solo el hash.

`xlsm_xml_writer.write_plan_batch` es el escritor por lote. Carga la hoja una
vez, la indexa por filas (`_BatchSheet`), aplica cada celda sobre el texto
LOCAL de su fila (~2 KB) y serializa una vez. NO cambia ninguna regla:
reutiliza build_value_cell_xml/build_empty_cell_xml, la politica de
identificadores, `_validate_change_against_columns`, avance/vigente/ft_web y
xlsx_package. Medido: 119,03 s -> 10,37 s (11,5x) con los dos paquetes byte a
byte identicos entrada por entrada.

`write_plan` (celda a celda) se conserva INTACTO: sigue siendo el escritor de
todo reemplazo productivo real -- un guardado normal toca una fila y cuesta
~1 s -- y es el oraculo de las pruebas de equivalencia. Solo el dry-run de
ACTUALIZAR DATA usa el de lote.

El coste del escritor viejo lo manda el numero de FILAS, no de celdas (~90
lecturas de la hoja entera por fila para reconstruir el producto). Por eso 491
celdas en 164 filas costaban 119 s y las mismas 491 en 426 filas costaban
~506 s: no son cifras en conflicto.

Los TRES modos corren completos a escala real, cada uno con su plan,
operation_id, copia descartable y hash final propios, 0 conflictos y 0
invariantes rotas: sustantivo 491 celdas/426 filas en **76,5 s** (era 506,3 s,
**6,6x**), normalizaciones 14.143/7.216 en **353,4 s**, combinado 14.634/7.257
en **361,4 s**. Ya no hay ningun modo impracticable.

Se midieron DOS veces: la primera version del escritor por lote tenia un
defecto propio -- el pre-paso de formulas compartidas barria la hoja entera una
vez por celda (~218 s de los 608 s del combinado). Corregido con un solo
barrido. El hash final de cada copia es IDENTICO entre las dos corridas: la
correccion fue puramente de rendimiento.

Particion demostrada por IDENTIDAD DE CELDA (clave, Modelo, SKU, fila, campo,
valor anterior, valor propuesto, clasificacion), no por conteos: interseccion
vacia y union exacta. 491 + 14.143 = 14.634, tambien en las celdas realmente
escritas. Es una propiedad de la definicion: CLASIFICACIONES_SUSTANTIVAS y
CLASIFICACIONES_NORMALIZACION son frozenset disjuntos y el combinado es su
union.

Las cifras historicas se reconfirmaron contra las fuentes vivas: 482
ACTUALIZAR_DESDE_ZK + 9 DESTINO_VACIO_FUENTE_CON_VALOR = 491. "482" y "491" no
compiten: uno es una clasificacion, el otro el total del modo.

`test_dashboard_service.py::test_detalle_reporta_pareja_y_columnas_afectadas`
fallaba en HEAD por DATO LIMPIO, no por regresion: exigia que produccion
contuviera incidencias con pareja concreta y hoy quedan 7, todas
NO_TECHNICAL_SPECIFICATIONS (codigo de PRODUCTO, `numero_pareja=None` por
definicion). Se reemplazo por fixture sintetica que conserva la garantia real
(el mapeo numero de pareja -> CampoN/ValorN); la asercion NO se relajo.

`tracemalloc`, que `ejecutar()` mantiene encendido durante todo el ensayo para
registrar `memoria_pico_kb`, cuesta 1,63x en tiempo. Se conserva a proposito;
es la siguiente optimizacion obvia si algun dia estorba.

Produccion y ZK intactos durante toda la fase: mismo hash antes y despues,
cero replacement_performed, cero commits productivos. Sigue sin existir
endpoint que reemplace produccion desde ACTUALIZAR DATA -- y eso NO depende de
WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT, que estan en `true` desde el
2026-08-07. Varios documentos afirmaban que estaban en `false`; se corrigio.

Detalle: docs/UPDATE_DATA_BATCH_XML_WRITER.md, docs/UPDATE_DATA_PERFORMANCE.md,
docs/UPDATE_DATA_ARCHITECTURE.md, docs/UPDATE_DATA_SECURITY.md.

## Edicion en ficha, fondo de imagenes y acciones de grilla (fase 2026-08-29)

Tres features independientes, ninguna toca ACTUALIZAR DATA, las 491 celdas
sustantivas, las 14.143 normalizaciones, la plantilla INDD/IDML, formulas ni
infraestructura. Cero cambios en el XLSM ni en ZK durante toda la fase.

"Editar en ficha": modo explicito, apagado por defecto, que edita
directamente la representacion visual de la ficha. Solo PROPUESTA es
editable, ACTUAL sigue de solo lectura siempre. No crea estado nuevo: escribe
en el MISMO overlay/form que ya usan ProductEditPage/ProductExcelGrid, asi
que editor, grilla, PROPUESTA, errores y auditoria quedan sincronizados por
construccion. `ProductExcelGridHandle` gano `setCell/restoreCell/restoreCells
/undo/redo/getRowChangeCount` para que la ficha pueda escribir en el overlay
de la grilla desde fuera; `useGridEditState` gano `restoreCells` ("restaurar
seccion"). En `EditGridPage`/`HybridPage`, `previewProductos` se reconstruye
en manejadores de evento (nunca en un efecto ni durante el render:
`gridRef.current` es un handle imperativo, reglas `react-hooks/refs` /
`react-hooks/set-state-in-effect` del linter de este repo).

Procesamiento de fondo de imagenes: `classify()`/`process()`
(`image_background_service.py`) son puros, sobre bytes en memoria, con
Pillow (unica dependencia nueva del backend -- no existia ninguna libreria de
imagenes antes; sin ella no hay forma de tocar pixeles). Seis
clasificaciones exactas. Nunca escribe el original; los derivados van a
`PRODUCT_IMAGE_DERIVED_DIR` (carpeta propia, nunca dentro de las carpetas de
origen), cacheados por hash de contenido. Registro en SQLite auxiliar
(`image_background_derivatives`, nunca en el Excel): una fila nueva por
analisis, nunca se sobreescribe `hash_original` de una fila existente. Un
derivado solo llega a la ficha real si esta APROBADA explicitamente
(`GET /api/products/{sku}/image?variant=derived` responde 404 si no) -- nunca
se convierte automaticamente un candidato en la imagen oficial. Fondo
complejo o imagen no decodificable: nunca se finge una eliminacion, queda
pendiente de revision manual.

Acciones de exportar/editar-en-grilla: `ProductResultActions` (envuelve
`ExportPanel`, sin tocarlo) reutilizable desde cualquier listado.
`ProductsListPage` reconstruye el conjunto FILTRADO completo (acotado a 500)
pasandolo por `search-bulk`, el mismo camino que un pegado manual -- nunca
una segunda via de escritura del workspace. `SearchPage` gano casillas de
seleccion (mismo `workspace.seleccion` de siempre) y "Editar resultados en
grilla"; su boton "Exportar todos" queda deshabilitado a proposito -- una
lista pegada no es un ProductFilters real, y tratarla como tal exportaria
potencialmente el catalogo completo. `EditGridPage` con `?origen=workspace`
usa directamente `workspace.resultados`, sin repetir la busqueda.

Detalle: docs/TECHNICAL_SHEET_INLINE_EDITING.md,
docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md, docs/GRID_EXPORT_ACTIONS.md.

## Crear producto desde ZK cuando no existe en BD_PRODUCTOS (fase 2026-08-29)

Clasificacion interna ADD_FROM_ZK. Termina usando el MISMO pipeline de ADD
(audit_service.preview_add -> preview_service -> safe_save_service): no se
creo un segundo modo de escritura ni un segundo lector de ZK.

zk_consulta_service solo resolvia por CODIGO (Modelo). Se le agrego
ZKConsultaCache.sku_index (SKU normalizado -> lista de CODIGO de TOTAL_ZK)
para poder entrar tambien por SKU -- es una extension del mismo lector, no
uno nuevo.

add_from_zk_service.resolver_identidad_zk(settings, modelo, sku) es el unico
punto de entrada de la resolucion, de solo lectura. Comprueba BD primero
(EXISTE_EN_BD sin tocar ZK), y solo si falta ahi consulta ZK. Ocho
clasificaciones: EXISTE_EN_BD, SOLO_EN_ZK_COINCIDENCIA_UNICA,
NO_EXISTE_EN_BD_NI_ZK, MODELO_AMBIGUO_EN_ZK, SKU_AMBIGUO_EN_ZK,
MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS, IDENTIDAD_INCOMPLETA,
ZK_NO_DISPONIBLE. Nunca elige entre duplicados ni hace coincidencias
aproximadas; cuando no puede decidir, bloquea. resolver_identidad_zk_auto
(para busqueda masiva con tipo "auto") prueba Modelo y despues SKU por
separado -- nunca los combina en una sola llamada para una entrada de lote,
porque esa combinacion esta reservada para confirmar que un Modelo y un SKU
YA IDENTIFICADOS pertenecen al mismo registro (paso previo a auditar un
borrador), y usarla en el lote generaria falsos conflictos por coincidencias
de columnas sin relacion.

Precarga SOLO los 9 campos confiables de ZK (el mismo mapeo que ya demostro
ACTUALIZAR DATA: Modelo, SKU, Descripcion, Marca, Codigo familia, Familia,
Codigo subfamilia, Subfamilia, L.Negocio, Orden). Nunca de ZK: Aplicacion,
Recomendaciones, Observaciones, Campo/Valor, Caracteristicas, CI, CJ, CL.
CI/CJ/CK/CL se calculan siempre en el servidor, igual que cualquier alta.

Unico endpoint nuevo: GET /api/products/zk-identidad?modelo=&sku=, solo
lectura, reconstruye la identidad SIEMPRE en el servidor -- el frontend
nunca envia un `datos` de ZK como autoridad. search-bulk gano un campo
opcional `zk` en las entradas NO_ENCONTRADO, sin cambiar su contrato.

CreateFromZkPage (/productos/nuevo-desde-zk, carga diferida como Agregar/
Hibrido/Grilla por usar AG Grid) arma un borrador ADD de una fila con
ProductExcelGrid + "Editar en ficha" (mismo overlay que las demas paginas de
grilla) y, antes de auditar, vuelve a llamar zk-identidad con el Modelo/SKU
VIGENTES en la grilla -- asi se detecta tanto una creacion concurrente como
un cambio de identidad, sin confiar en la consulta inicial.

Pendiente, con motivo (docs/ADD_FROM_ZK.md seccion 6): alta multiple desde ZK
en un solo lote (el borrador es de un producto a la vez, a proposito) y
exportar filas "Solo en ZK" con el exportador existente (ese exportador
reconstruye productos reales de BD_PRODUCTOS por workspace_id; una fila
"Solo en ZK" no lo es).

Hash de ZK verificado al abrir y al cerrar: 27B6867040FA70829D10F58E2AD0AC811
E1A07FAF6997D89335E236492871914, sin cambios. El hash del XLSM SI cambio
durante la fase (30A214E4...D4EA9 -> F364A595...A77021): NO por esta fase --
cadena reconstruida contra `operations` sin huecos, dos guardados reales de
JOLARTE por la interfaz normal (EDIT a las 12:24:40, HYBRID a las 12:44:15),
ninguno con modo ADD. ADD_FROM_ZK nunca escribio: cero operaciones de este
tipo en el historial durante la fase. Sin lock activo sobre el XLSM real,
sin conciliacion pendiente.

Detalle: docs/ADD_FROM_ZK.md.

## Sistema de movimiento y fluidez visual (fase 2026-08-31)

Solo frontend. Cero cambios en reglas de negocio, XLSM, ZK, endpoints,
autenticacion, importacion, exportacion o guardado productivo. Hash del
XLSM (F364A595...A77021) y del ZK (67533C0D...67A34) identicos al abrir y
al cerrar la fase.

Sistema centralizado en frontend/src/styles/index.css, sobre los MISMOS
tokens que ya existian (--glass-*, .glass-surface, .cartesian-grid-bg de la
identidad "Racionalismo cartesiano contemporaneo") -- nunca un segundo
lenguaje visual ni una dependencia nueva de animacion. Tokens de duracion
(120-320ms segun escala de superficie), curvas de easing y clases
reutilizables: card-surface, interactive-card, page-enter, section-enter,
modal-enter, drawer-enter, dropdown-enter, stagger-in, skeleton-loading,
success/warning/error-feedback, button-loading, focus-ring.

card-surface sustituye el Tailwind "rounded-lg border border-[var(--color-
border)] bg-[var(--color-surface)] p-4" que estaba copiado sin variar en 18
archivos (28 apariciones) -- reemplazo mecanico verificado archivo por
archivo, nunca reescrito a mano.

frontend/src/hooks/useFocusTrap.ts es un hook nuevo, extraido del
useFocusTrap que ya vivia duplicable dentro de TechnicalSheetPreview.tsx
(unica implementacion previa). Mismo comportamiento exacto (foco inicial,
trampa Tab/Shift+Tab, cierre con Escape, restauracion de foco); ahora lo
comparten TechnicalSheetPreview, el drawer movil de AppShell (antes sin
Escape ni trampa de foco, ahora con un componente MobileDrawer propio para
que el hook se monte/desmonte con el) y ColumnSelectorPanel (mismo caso).

AG Grid nunca gana blur/transform/animation en el contenedor general
(.bd-grid-container, verificado con una prueba estatica). Las clases de
estado de celda que YA EXISTIAN (bd-grid-cell-modificado/-borrado/-nuevo/...)
solo ganaron transicion de background-color/box-shadow. "Resaltado temporal
al navegar hacia una celda" usa la API NATIVA de AG Grid Community,
api.flashCells(), dentro del focusCell que ya existia -- cero
reimplementacion a mano. La ficha tecnica comercial (TechnicalSheetDocument)
no se toco; solo el contenedor del modal de vista previa (.modal-enter) y
los paneles de revision externos.

Alcance NO cubierto, con motivo: button-loading solo se conecto a los
botones de mayor riesgo (login, comprobar/guardar de verdad en CommitPanel)
como demostracion real, no a cada boton de envio de la aplicacion. Capturas
Playwright: 16 pantallas minimas en desktop-1440 y mobile-390 completos, mas
un chequeo ligero (sin desbordamiento horizontal, con captura) de Login y
Dashboard en los otros 4 anchos del encargo (1024x768, 768x1024, 430x932,
320x568) -- no una segunda tanda de las 16 capturas en cada uno.

Detalle: docs/GTG_BIDATA_MOTION_SYSTEM.md.

## Bridge de Copilot: primer envio real y plantilla por item (fase 2B.2, 2026-09-03)

Referencia viva verificada al abrir Y al cerrar la fase, identica en ambos
extremos: XLSM D7EE36F606F9904B1AABD9CE5633FCB2001F961AE5C586BC6533D0A12D8417A9
(2.421.164 bytes), ZK 7AA957BE244A2A6FCCCED1C68FD244B78B9D4D0CEB3F592A4E4209B977313B98.
Ese hash del XLSM coincide EXACTAMENTE con `source_hash_after` de la ultima
operacion real (4f727fbb, JOLARTE, modo ADD, 2026-09-01 15:43): la cadena esta
sin huecos, no hubo cambio externo. Cero reemplazos productivos en toda la
fase; las unicas 6 filas de `operations` del dia son de pytest/sistema, todas
con dry_run=1 y replacement_performed=0.

PMST02B (codigo ingresado 21850, lote bdef659a) se envio UNA sola vez y
devolvio AUDITORIA, no ficha: Copilot detecto la diferencia real entre las
especificaciones (900x350x6 mm) y la descripcion/imagen (90,5x35 cm) y
pregunto en vez de inventar. El item quedo en ESPERANDO_AUDITORIA con su
`copilot_chat_url` especifica (conversation/12ea9d91-...), la pregunta visible
en la grilla y el coordinador libre. Eso NO es un fallo de la fase.

TAC0501 intacto y demostrado por hash: la sha256 de su `respuesta_cruda_copilot`
(CAD4FE71...5CCAC) es identica antes y despues, sigue en ERROR con
copilot_intentos=1 y prompt_version v1.

`PROMPT_TEMPLATE_VERSION_ACTUAL` SIGUE EN v1 a proposito. La activacion de v2
es POR ITEM (`POST .../items/{codigo}/preparar`), nunca global: subir la global
cambiaria de golpe el prompt de todos los items historicos ya preparados. El
prompt v1 no se guarda ni hace falta -- `fuentes_json` + TEMPLATE_V1 (que nunca
se borra) lo reconstruyen byte a byte.

`PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA = "v2"` es una barrera DISTINTA de la
version activa: es la unica plantilla que se acepta para enviar, y la exigen
tanto la cola como el envio manual. Todo item historico esta en v1, asi que
queda excluido POR CONSTRUCCION, ademas del copilot_queue_enabled=0 que ya
tenia. Re-preparar un item que ya salio a Copilot es 409: reescribiria la
evidencia de que se le mando.

Cuatro rastros independientes bloquean un envio nuevo, y ninguno se limpia
jamas: copilot_intentos>0, copilot_execution_token (columna nueva),
copilot_chat_url, respuesta_cruda_copilot. El token y el incremento se
persisten JUNTOS y ANTES del clic -- al reves dejaria un envio real sin rastro.
La interfaz muestra solo la PRESENCIA del token, nunca su valor.

Adjuntos: los 4 selectores que la fase 2B.1 dejo NO CONFIRMADOS se verificaron
con una carga real de PMST02B_A.jpg (sin escribir en la caja, sin tocar
Enviar). "Carga completa" NO tiene indicador propio: se detecta por
DESAPARICION del `[role=progressbar]` dentro de un chip cuyo `aria-label` es el
nombre exacto. Todo por aria-label/role, nunca por las clases hash de Fluent UI.

`button[aria-label="Enviar"]` NO EXISTE mientras la caja de mensaje esta vacia,
ni con el adjunto ya cargado: Fluent UI lo monta recien con texto. Exigirlo
como senal de "adjunto listo" bloqueo el primer intento con el adjunto
perfectamente cargado (nada se envio: intentos=0, sin token). Se comprueba
donde corresponde: en `enviar_prompt`, tras escribir el texto y antes del clic.

La separacion por DOM del bloque de razonamiento es MEJOR ESFUERZO, no una
garantia: en el turno real capturado, `scc-ChainOfThought` estaba ANIDADO
dentro del unico hijo de `fai-CopilotMessage__content`, no como hermano, y
ningun selector de hijos directos puede separarlo. Quien garantiza el contrato
es `togroup_response_normalizer` (se aplico de verdad:
normalizacion_reasoning_aplicada=1). `respuesta_cruda_copilot` conserva SIEMPRE
el texto tal como se capturo, con la linea incluida.

El coordinador se encendio (COPILOT_COORDINATOR_ENABLED=true en .env) recien
tras demostrar que la cola elegible estaba VACIA, y con el vivo 40 s nada se
movio. Una auditoria pendiente no lo bloquea: libera el navegador y busca el
siguiente item habilitado; quedarse sin trabajo no es un error.

Detalle: docs/COPILOT_BRIDGE_2B2.md.

## Fuga de override de autenticacion en test_image_background.py (hallada 2026-09-03)

`test_endpoints_exigen_sesion_de_administrador` (backend/tests/test_image_background.py)
retiraba `get_current_user` de `fastapi_app.dependency_overrides` para simular
"sin sesion" y su `finally` original solo restauraba `get_settings` -- nunca
`get_current_user`. Como la fixture `client` (conftest.py) es session-scoped,
esa fuga dejaba a CUALQUIER prueba que corriera despues, en cualquier otro
archivo, sin la sesion de administrador simulada: sus peticiones autenticadas
empezaban a devolver 401. Solo se manifestaba corriendo la suite COMPLETA en
orden alfabetico (nunca en archivos sueltos ni en subconjuntos chicos) --
por eso paso inadvertida: 62-64 pruebas de test_listing_api.py,
test_pending_filters_api.py, test_reconciliation_api.py, test_save_api.py y
test_status_api.py fallaban con 401, sin relacion aparente con imagenes ni
con la fase que se estuviera trabajando.

Corregido capturando y restaurando tambien `previous_user`
(get_current_user), igual que ya hacian bg_client/image_real_client en el
mismo archivo. Prueba de regresion agregada en el mismo archivo
(`test_endpoints_exigen_sesion_no_deja_la_app_sin_override_de_autenticacion`)
que fija un override antes de invocar la prueba real y confirma que sigue en
pie despues -- verificada contra la version rota (falla) y la corregida
(pasa).

Si una prueba de la suite completa falla con 401/NO_AUTENTICADO sin motivo
aparente, sospechar primero de una fuga de `dependency_overrides` en un
archivo que corre ANTES en orden alfabetico, no del endpoint que falla.

## Notificaciones in-app + push real (fase 2026-09-04)

Aviso de dos eventos que antes no avisaban a nadie: guardado en
UNCERTAIN_REQUIRES_RECONCILIATION (safe_save_service.execute) y item de
Copilot en ESPERANDO_AUDITORIA (copilot_bridge_service._aplicar_respuesta,
togroup_pipeline_service.confirmar_reprocesamiento). Un unico punto de
entrada, notification_service.enviar(): escribe siempre la fila in-app y,
si hay suscripciones, intenta push real -- mejor esfuerzo, poda 404/410,
nunca cola de reintentos. Puramente aditivo: cero cambios de reglas de
negocio, cero escritura en el XLSM/ZK.

Tabla `web_push_subscriptions`, NUNCA `push_subscriptions` -- ese nombre ya
existio (Fichas TOGroup, fase 2026-09-02, retirado en el corte 1.1) y
`history_db._ensure_togroup_recovery_columns` le sigue haciendo DROP TABLE
IF EXISTS en cada connect(). Encontrado y corregido en esta misma fase: los
tests fallaban con "no such table" hasta el cambio de nombre.

Claves VAPID (`VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`) siguen el mismo patron
que SESSION_SECRET: par efimero en development/test, obligatorio fuera de
ahi. Nueva dependencia backend: pywebpush==2.5.0.

Service worker: `generateSW` -> `injectManifest` (unico cambio posible para
poder inyectar un listener `push` propio). `frontend/src/sw.ts` es ahora la
fuente; la regla NetworkOnly para /api/* (invariante de seguridad de la fase
PWA original, 2026-08-05) se preservo EXPLICITAMENTE ahi y se verifico byte
a byte en dist/sw.js tras el build. `sw.ts` vive en su propio
tsconfig.sw.json (lib WebWorker, incompatible con el lib DOM del resto de
src/).

Referencia viva verificada al cerrar la fase: XLSM
30D9BC83C79F0C12013FD5B1BE43D1F80D9CA82EDED2DD65044CF41A247C47E5, cadena sin
huecos contra `operations` (ultimo `source_hash_after` con
replacement_performed=1: operacion f5eb31d5, JOLARTE, HYBRID, cierre normal
del 2026-09-03 -- anterior a esta fase, no causado por ella). ZK
7AA957BE244A2A6FCCCED1C68FD244B78B9D4D0CEB3F592A4E4209B977313B98, sin
cambios. Cero operaciones nuevas en `operations` durante esta fase: ningun
codigo de notificaciones abre ni toca el XLSM/ZK.

Detalle: docs/NOTIFICATIONS.md.

## Bridge de Copilot: 2026-09-05, guardados EDIT y previews huerfanas

Tres previews EDIT se generaron sobre el mismo `source_hash`
(`7C8EF3CD...5C353`) en una ventana de 22 minutos, todas de JOLARTE:
`5149c171` (13:31:46), `32387a88f945414da6fb9d5fb912e2a7` (13:35:38) y
`c54be5b8` (13:53:41). Solo la tercera se consumio (13:55:44, operacion
`8bdb4096`, `source_hash_after=FB1BF48F...79571`, `replacement_performed=1`).
Las dos primeras son borradores previos del mismo guardado, reemplazados por
una version mas reciente antes de comprometerse -- comportamiento normal del
preview (createa uno nuevo cada vez que se recalcula), no un error.
`32387a88` expiro a las 14:05:38 sin consumirse; no puede aplicarse ni
recrearse porque su `source_hash` ya no es el productivo. Ver seccion
"Decisiones activas y pendientes" de CLAUDE.md para el estado consolidado.

Cadena de hashes del 2026-09-05 (todas `EDIT`, `replacement_performed=1`,
JOLARTE): `30D9BC83...C47E5` -> [82609b6a, 10:10:39] `CFA0EACA...42A28` ->
[5d5a9967, 11:29:53] `05FE5E24...BCA8E` -> [6f270e7f, 12:50:13]
`7C8EF3CD...5C353` -> [8bdb4096, 13:53:47] `FB1BF48F...79571` = vivo el
2026-09-07 (verificado por hash real del archivo, no solo por `operations`).
ZK sin cambios: `7AA957BE...313B98`.

## Incidente TG10911576: reintento en bucle del coordinador tras reinicio (hallado 2026-09-05)

Un item (ejemplo real de prueba: SKU/Modelo `TG10911576`) quedo en
`ESPERANDO_COPILOT` con `copilot_queue_enabled=1` desde un `iniciar_envio`
manual anterior a un reinicio del backend -- ese flag nunca se apaga solo.
Al reiniciar, el coordinador lo retoma en su primer tick: eso es correcto
(`copilot_queue_enabled=1` significa "seguir intentando"). El bug real: tras
fallar por el mismo adjunto rechazado, un SEGUNDO tick volvia a tomar el
mismo item sin fin, porque el driver real corta la espera DENTRO de
`esperar_adjuntos_listos`, no en el chequeo posterior de
`_adjuntar_todo_o_nada`.

Corregido en `copilot_bridge_service.procesar_siguiente_de_cola` (unico punto
de entrada que llama el coordinador de fondo en cada tick -- nunca llama
directo a `iniciar_envio`). Prueba de regresion:
`test_coordinador_no_reintenta_en_bucle_un_adjunto_rechazado_tras_reinicio`
en `backend/tests/test_copilot_bridge_service.py`. Ver tambien "prohibicion
de reintentos automaticos inseguros" en CLAUDE.md.

## Bridge de Copilot: escritura Lexical nativa, barrera estructural y primera prueba de envio real (2026-09-08)

**Hallazgo de partida.** `enviar_prompt` escribia con
`execCommand('insertText')`, que aplanaba los saltos de linea del composer
Lexical real de Copilot (confirmado por inspeccion DOM de solo lectura,
`backend/scripts/diagnostico_composer_copilot.py`, Fase 5C) -- un prompt
multilinea llegaba como una sola linea. Ademas, `enviar_prompt` no tenia
ninguna verificacion estructural antes del clic en Enviar: escribia y
hacia clic sin confirmar que el composer estuviera vacio antes de tocar
el teclado ni que los parrafos realmente escritos coincidieran con el
prompt.

**Correccion (commit `dde1074`).** Reemplazo completo por teclado nativo:
`send_keys` por linea + Shift+Enter entre lineas, nunca
`execCommand`/`Keys.ENTER` sueltos. Modulo nuevo compartido,
`copilot_composer_verification.py`: `tres_lecturas_vacias` (precondicion,
ANTES de tocar el teclado -- Ctrl+A+Backspace solo es seguro sobre
contenido que esta misma operacion escribio, nunca sobre un borrador
ajeno) y `leer_parrafos_composer` + `comparar_parrafos_composer` (barrera
estructural, ANTES de buscar el boton Enviar -- los parrafos reales del
composer tienen que coincidir exacto con las lineas del prompt, nunca
solo "texto no vacio" aplanado). Excepciones nuevas en `app.core.exceptions`:
`TogroupCopilotComposerNoVacioError`, `TogroupCopilotComposerEstructuraInvalidaError`.
30 tests nuevos, todos contra dobles de Selenium -- cero envio real en
este commit.

**Primera prueba de envio real controlada (2026-09-08).** Con la Fase 2C
sin terminar (ver CLAUDE.md seccion 4) y el driver recien reescrito, se
diseno `backend/scripts/prueba_envio_real_controlada.py` -- script
temporal, de un solo uso, para ejercitar `enviar_prompt` de PRODUCCION de
punta a punta (incluido el clic real) sin pasar por
`copilot_bridge_service` ni la cola: instancia `SeleniumCopilotDriver`
directo, igual que ya hace `diagnostico_composer_copilot.py`, asi nunca
abre una conexion de escritura a `META_DB_PATH` ni puede tocar una fila
real de `togroup_batch_items`. Candados de seguridad: hash exacto exigido
del driver contra el commiteado en `dde1074` (`HASH_DRIVER_AUTORIZADO`,
para no correr nunca la prueba contra un driver no revisado), precheck de
RAM libre (>=2 GB), precheck de perfil de Chrome no en uso, candado
interproceso (`app.core.copilot_process_lock`), snapshot de huella de la
base auxiliar antes/despues (para confirmar que el script realmente no
escribio nada), texto de prueba inocuo y distinguible del de
`diagnostico_composer_copilot.py`, cero adjuntos, un solo intento -- nunca
reintenta solo, aborta y libera el candado.

Dos intentos con `--confirmar-envio-real` fallaron ANTES del clic real
(RAM y perfil en orden, pero `enviar_prompt` rechazaba el boton Enviar
como "deshabilitado" de inmediato -- bug #1, ver abajo). Tras corregirlo,
un tercer intento aborto limpio en `ABORTADO_SESION_NO_INICIADA` (la
caja de mensaje no aparecio dentro del timeout -- error de carga de
pagina real, ajeno al codigo). Un cuarto intento, con
`COPILOT_LOAD_TIMEOUT_SECONDS` ampliado a 300s por variable de entorno
(sin tocar el codigo ni el valor por defecto), si cargo: el envio se
completo de punta a punta -- clic real en Enviar, nueva conversacion de
Copilot creada (`e92cca7b-9605-48eb-acaa-54fd909a68d7`), y Copilot
respondio confirmando texto y tildes preservados sin corrupcion. La
excepcion de `esperar_url_conversacion_especifica` (bug #2, ver abajo)
impidio que este intento escribiera su propio `resultado.json`; la
respuesta real se recupero aparte, de solo lectura, con un script
descartable nuevo (`backend/scripts/leer_respuesta_conversacion_prueba.py`)
que reabre esa misma conversacion por URL y no envia nada. Evidencia en
`backend/scripts/respuesta_prueba_envio_real.txt` (sin trackear a
proposito, es evidencia de la prueba, no codigo).

**Dos bugs encontrados durante la prueba, corregidos en el commit
`8e88467`:**
1. `enviar_prompt` (`copilot_selenium_driver.py`) comprobaba
   `boton.is_enabled()`/`aria-disabled` inmediatamente despues de escribir,
   sin esperar a que Lexical/React lo habilitara -- rechazaba un boton que
   en realidad iba a habilitarse un instante despues. Corregido con
   `WebDriverWait` antes de decidir que esta realmente deshabilitado.
2. `es_url_conversacion_especifica` (`copilot_url_utils.py`) rechazaba
   cualquier URL de conversacion con query string, bajo el supuesto (nunca
   confirmado contra Copilot real hasta esta prueba) de que la URL final
   nunca lo trae. Copilot real agrega `?es=SSR` del lado de la SPA y no lo
   quita -- no es transitorio. Correccion puntual: se acepta ese unico
   valor conocido, cualquier otro query string sigue rechazado (dos tests
   de regresion nuevos en `test_copilot_url_utils.py` cubren ambos casos).

**Lo que esta prueba NO valida, sin resolver:** el flujo completo cola ->
varios items reales -> respuesta aplicada a un producto (esta prueba fue
un envio aislado de un solo item, sin pasar por
`copilot_bridge_service`/la cola); los casos de error reales (adjunto
rechazado, composer no vacio, estructura invalida) nunca se dispararon
contra Copilot real, solo contra dobles en tests; y la Fase 2C (candado
interproceso, ver CLAUDE.md seccion 4) sigue sin terminar ni commitear.

Detalle: docs/COPILOT_BRIDGE_2B2.md (fase anterior, sin actualizar
todavia con lo de hoy).

## CLAUDE.md seccion 4 archivada (2026-11-06)

Texto integro de la seccion 4 de CLAUDE.md antes de compactarla.


**Excel DESCARGA CONTENEDORES (2026-11-03), SIN DESPLEGAR.** Se IMPORTA desde la web (Control de packings, admin):
el sistema guarda su copia en `DATA_DIR/importaciones/` y todo lo que lee packings (visor, TOGroup, tablero) usa esa
copia; el Excel de importaciones nunca se escribe. Calidad ve GNRL por modelo + contenedores por packing + cambios de
cada importacion; medidas por modelo reutilizables; "GNRL corregido" se descarga. Detalle: docs/DESCARGA_CONTENEDORES.md.

**Aprobacion de dispositivos desactivada (2026-10-29), SIN DESPLEGAR.** `DEVICE_APPROVAL_REQUIRED=false` por defecto:
con credenciales correctas el dispositivo queda APROBADO solo y sin vencimiento (la solicitud a veces no le aparecia a
JOLARTE). Cookie, `/dispositivos` (revocar) y recuperacion del principal siguen igual; `true` en `.env` vuelve al flujo
anterior. Detalle: docs/DEVICE_AUTHORIZATION.md.

**Mascota (2026-10-23): fases 1 (PR #55) y 2 (PR #57) mergeadas; fase 3A en `claude/mascota-fase3a`. SIN DESPLEGAR.** Piloto solo JOLARTE (permiso funcional
`MASCOTA`). Revisa cada pantalla y senala lo que la interfaz ya marca (`role="alert"`, `aria-invalid`,
`data-mascota-aviso`) y los errores de la API; nunca decide por su cuenta que es un error ni reimplementa reglas, solo
lee. Fase 2: "Llévame a corregirlo" lleva al campo del editor que indica `campo_editor` del catálogo de
pendientes (backend, fuente única); solo navega o enfoca con un toque del usuario. Fase 3A: chat con Claude (permiso
`MASCOTA_CLAUDE`, `MASCOTA_CLAUDE=false` por defecto, contraseña al abrir) que LEE y PROPONE; las propuestas van al
borrador del editor de siempre, sin camino de escritura propio. Fases 3B/3C (pendientes) = excepcion autorizada por Jhordy: modo Claude solo para JOLARTE que puede tocar produccion,
pero siempre con un clic suyo por cada cambio real, via pipeline de guardado o PR + ACTUALIZAR_DESDE_GITHUB.cmd.
Detalle y limites: docs/MASCOTA.md.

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

**Casos de Fotos de fuentes, Fase 4 (2026-10-06): COMMITEADO (`53cb77f` backend, `6d47a23`, `cca6a51` frontend), SIN
DESPLEGAR.** Un caso nace SOLO de una observacion (veredicto OBSERVACION, boton "Abrir caso" de la hoja); uno abierto
por modelo y packing. Estados y decisiones: fuente unica `ACCIONES`/`CAMPOS` en `casos_service.py`; la interfaz solo
pinta lo que el servidor devuelve en `acciones`/`campos_editables` y el servidor revalida permiso funcional
(`AUTORIDAD_CASOS` = EVENTURA, `INFORMES_OT` = JSERNA; JOLARTE administrador NO tiene la autoridad final), estado,
datos y `version` (409 `CASO_CAMBIO_ENTRE_TANTO`). OT opcional por caso y manual (sin integracion: no hay API).
Auditoria en `caso_eventos` (nunca se edita ni borra); idempotencia por `(usuario, cliente_id)`. Tiempo real: SSE
`/api/casos/stream` con `id:`/`Last-Event-ID`, contador en memoria + respaldo en base cada 10 s, sin sondeo; la
campana (`/api/notifications`, ahora por `destinatario`) tambien para CONTROL_CALIDAD. Requiere
`OTORGAR_PERMISOS_CASOS.cmd`, reconstruir el frontend y reiniciar el backend. Sin probar todavia a traves de Funnel ni
en celulares reales. Detalle: docs/CASOS_FOTOS_FUENTES.md.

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
Pendiente: medir Funnel desde los celulares del equipo. Detalle en docs/RENDIMIENTO_FASE2.md.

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
