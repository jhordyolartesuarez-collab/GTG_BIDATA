# ACTUALIZAR DATA — dry-run aislado por modo (Fase 5, 2026-08-27)

Este documento describe `update_data_dryrun_service`: el ensayo aislado de un
plan de ACTUALIZAR DATA, uno por modo (`SOLO_CAMBIOS_SUSTANTIVOS`,
`SOLO_NORMALIZACIONES`, `CAMBIOS_Y_NORMALIZACIONES`). No sustituye a
`/api/save/dry-run`/`/api/save/commit` (esos siguen siendo el único camino a
un reemplazo productivo real); es un ensayo repetible, más barato y más
seguro, pensado para validar el plan antes de siquiera llegar a esos dos
endpoints.

## Por qué es "aislado"

Cada llamada a `ejecutar(settings, plan_id, usuario=...)`:

1. Copia `settings.EXCEL_PATH` a un archivo nuevo en `TEMP_DIR`
   (`dryrun_{modo}_{operation_id}.xlsm`).
2. Revalida el plan (`update_data_plan_service.revalidar`) contra producción
   real — **solo lectura**, la misma comparación de tres vías que ya usa
   `POST /plan/{id}/revalidar`.
3. Construye un `XmlWritePlan` con las celdas APLICABLES (incluidas, no
   bloqueantes, con cambio real) y lo escribe con
   `xlsm_xml_writer.write_plan_batch` sobre la copia, nunca sobre
   `settings.EXCEL_PATH`. Aplica el MISMO plan y las MISMAS reglas que
   `write_plan` (CJ/CK/CL salen de `avance_service`/`vigente_service`/
   `ft_web_service`); lo único que cambia es que carga la hoja una vez en vez
   de barrer los ~12 MB por celda. La equivalencia entre los dos escritores
   está probada entrada por entrada del paquete
   (`tests/test_xlsm_xml_writer_batch.py`); ver
   `docs/UPDATE_DATA_BATCH_XML_WRITER.md`.
4. Verifica el resultado (`temp_verification_service.verify_temp` + las
   invariantes propias de la sección siguiente).
5. Borra la copia y la salida antes de devolver el resultado.

No hay lock ni respaldo sobre el archivo productivo en ningún punto: el único
archivo que `lock_service`/`backup_service` podrían tocar es la copia, y no
se les llama en absoluto (el ensayo no pasa por `safe_save_service.execute`,
que sí bloquea/respalda el `source_path` que se le indique).

Cada llamada usa una copia propia — nunca se reutiliza una entre modos ni
entre ejecuciones del mismo modo.

## Qué celdas se escriben

Las que `revalidar()` marca aplicables: incluidas en el plan, sin conflicto
bloqueante, y con una clasificación de tres vías distinta de `NO_CHANGE` /
`SOURCE_CHANGED_PROPOSAL_SAME`. Un conflicto real
(`SOURCE_CHANGED_PROPOSAL_DIFFERENT` / `CONFLICT`) dejaría a la celda fuera
del ensayo — no rechaza el plan entero: si no queda ninguna aplicable,
`resultado` es `BLOQUEADO` (había conflictos) o `SIN_CAMBIOS_APLICABLES`
(producción ya llegó al valor propuesto).

## Invariantes verificadas

`temp_verification_service.verify_temp` ya cubre: integridad del ZIP,
componentes protegidos preservados, hojas iguales al origen, tabla `data`
presente, lectura con/sin fórmula, cadena de cálculo coherente.

`update_data_dryrun_service._verificar_invariantes` agrega lo específico de
este ensayo, reutilizando los mismos analizadores de texto de la auditoría
CJ/CK/CL (`resolve_layout`, `iter_raw_rows`, `formula_inventory` de
`global_calculated_columns_migration_service` — no se escribe un segundo
parser de XML de hoja):

| Invariante | Qué comprueba |
|---|---|
| `columnas_90` | La salida sigue teniendo 90 columnas. |
| `productos_intactos` | La cantidad de filas de datos no cambió. |
| `tabla_ref_intacta` | El rango de la tabla `data` no cambió. |
| `calcchain_ausente` | La salida no trae `xl/calcChain.xml`. |
| `externallinks_ausentes` | La salida no trae `xl/externalLinks/*`. |
| `connections_ausentes` | La salida no trae `xl/connections.xml`. |
| `vba_presente` | Paridad con el origen (si el origen traía VBA, la salida también). |
| `cero_formulas` | Ninguna celda de la hoja quedó con `<f>`. |
| `n_orden_intacta` | Nº ORDEN (CI) idéntico en TODAS las filas. |
| `avance_no_reescrito` | AVANCE (CJ) idéntico en TODAS las filas — ninguno de los 9 campos sincronizados es entrada de `avance_service`. |
| `modelo_sku_intactos` | Modelo/Sku idénticos en TODAS las filas. |
| `sin_diferencias_fuera_del_catalogo` | Cualquier otra diferencia debe ser una celda del plan, o VIGENTE/FT. WEB en una fila que el plan sí tocó (lo que el escritor recalcula). |

`resultado` es `OK` solo si ninguna invariante (incluidas las de
`verify_temp`) falla.

## Historial

Tabla `update_data_dryruns` (`history_db.py`), una fila por ensayo:
`operation_id`, `plan_id`, `modo`, `usuario`, `hash_inicial`/`hash_final` (de
la copia, nunca de producción), `procedencia_json`, contadores de
productos/celdas/conflictos/naturaleza, `invariantes_json`, `resultado`,
`duracion_ms`, `memoria_pico_kb`. No guarda ninguna ruta física — la
interfaz nunca las expone (regla general de la conciliación administrativa,
ver CLAUDE.md).

## Endpoints

- `POST /api/actualizar-data/plan/{plan_id}/dry-run` — ejecuta un ensayo.
- `GET /api/actualizar-data/plan/{plan_id}/dry-runs` — lista los ensayos de un plan.
- `GET /api/actualizar-data/dry-run/{operation_id}` — detalle de uno.

Los tres exigen sesión de administrador (mismo `require_admin` que el resto
del router). Ninguno reemplaza producción.

## Límites conocidos

- Las pruebas (`test_update_data_dryrun.py`) usan un libro sintético de 3
  filas; el benchmark a escala real (7.622 productos) se corrió aparte, ver
  abajo.
- No hay todavía un enlace directo desde la página Historial al detalle de un
  plan/ensayo (Fase 6, "Enlace Historial → plan"); el backend ya expone lo
  necesario (`GET /plan/{id}`, `GET /dry-run/{id}`).

## Benchmark real (Fase 6, 2026-08-27)

Ejecutado contra el XLSM y el ZK productivos reales (solo lectura; el ensayo
en sí opera sobre una copia descartable, como siempre). Hash del XLSM antes y
después: idéntico (`EB62673A...D722C29F` — no cambió). `META_DB_PATH`/
`TEMP_DIR` se redirigieron a un directorio aislado para no contaminar el
historial real.

| Paso | Modo | Resultado |
|---|---|---|
| `analizar()` | — | 6,64 s – 9,84 s para 7.622 productos (dos corridas) |
| `plan_service.crear_plan()` en aislado | SOLO_CAMBIOS_SUSTANTIVOS | 0,33 s – 0,37 s — 426 productos, 491 celdas |
| `ejecutar()` (dry-run aislado) — **cifra HISTÓRICA de la Fase 5, superada: hoy son 76,5 s** | SOLO_CAMBIOS_SUSTANTIVOS | **506,3 s (~8,4 min)** — `resultado=OK`, 491/491 celdas escritas, 0 conflictos, todas las invariantes en verde, pico de memoria ~396 MB |

**El botón "Crear plan inmutable" cuesta más que solo `crear_plan()`.** La
ruta HTTP arma antes un preview real
(`build_rows_from_selection` → `audit_service.preview_edit` →
`preview_service.create_preview`), el mismo pipeline que `/preview`. Medido
por separado contra el archivo real:

| Paso de la ruta completa | Medido |
|---|---|
| `build_rows_from_selection()` | 0,34 s |
| `audit_service.preview_edit()` | 8,75 s |
| `preview_service.create_preview()` | 0,23 s |
| `plan_service.crear_plan()` | 0,37 s |
| **Total en Python puro** | **~9,7 s** |

Sin embargo, el mismo clic medido de punta a punta por Playwright contra el
navegador real varió entre **6,8 s y más de 90 s** en corridas distintas, sin
ningún cambio de código entre medio. La causa no es la lógica de la ruta (ya
medida en ~9,7 s): `settings.EXCEL_PATH` vive en un recurso de red
(`\\192.168.2.30\...`), y la latencia real de esa red compartida varía —
mismo patrón ya documentado en `history.spec.ts`/`edit-audit-dryrun.spec.ts`
("el pipeline real de dry-run mide 27-47s bajo carga real"). No es un defecto
de esta fase; es una característica del recurso de red, no del código.

**RESUELTO en la fase 2026-08-27.** El diagnóstico de arriba era correcto y su
recomendación se implementó: `write_plan_batch` carga la hoja una vez, la
indexa por filas, aplica todas las celdas sobre el texto local de cada fila y
serializa una sola vez. Cargar + indexar + serializar los 11,9 MB cuesta 0,2 s;
todo lo demás es trabajo por fila, que es irreducible sin cambiar reglas.

Medido sobre el mismo plan y las mismas condiciones: **119,03 s → 10,37 s
(11,5×)**, con los dos paquetes byte a byte idénticos entrada por entrada. El
ensayo real de `SOLO_CAMBIOS_SUSTANTIVOS` pasó de **506,3 s a 76,5 s (6,6×)**;
los dos modos grandes, que la Fase 5 declaró impracticables sin correrlos,
terminan hoy en **353,4 s** y **361,4 s**.

Los tres modos ya se corren completos a escala real; las cifras y el desglose
por fase están en `docs/UPDATE_DATA_PERFORMANCE.md`. El detalle del escritor,
su algoritmo y sus pruebas de equivalencia, en
`docs/UPDATE_DATA_BATCH_XML_WRITER.md`.

`write_plan` (celda a celda) se conserva **sin tocar**: sigue siendo el
escritor de todo reemplazo productivo real —donde una sola fila cuesta ~1 s y
no había nada que optimizar— y es el oráculo contra el que se prueba la
equivalencia del escritor por lote.
