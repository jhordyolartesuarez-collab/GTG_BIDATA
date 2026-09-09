# Arquitectura de ACTUALIZAR DATA

> **Nota de origen.** Este documento se crea el 2026-08-27. El encargo de esta
> fase lo daba por existente, pero nunca se había escrito: las fases 1-6
> documentaron la auditoría (`UPDATE_DATA_AUDIT.md`), el mapeo de campos
> (`UPDATE_DATA_FIELD_MAPPING.md`), el ensayo (`UPDATE_DATA_DRYRUN.md`) y la
> guía de usuario, pero no la vista de conjunto. Aquí sólo se describe lo que
> está verificado en el código, no un diseño pretendido.

## 1. Qué es

ACTUALIZAR DATA compara BD_PRODUCTOS (el XLSM productivo) contra ZK
(`ZK_ORDENAMIENTO.xlsx`) y propone escribir en BD_PRODUCTOS los valores que ZK
tiene y BD_PRODUCTOS no. Nunca al revés: **ZK es fuente, BD_PRODUCTOS es
destino, y ZK jamás se escribe.**

## 2. Las capas, en orden de dependencia

```
update_data_fields.py        catálogo de campos: qué se sincroniza, política
                             de vacío, cómo se clasifica cada diferencia
        │
actualizar_data_service.py   analizar(): una pasada de solo lectura sobre
                             XLSM + ZK -> Analisis (ProductoComparado[])
        │
update_data_plan_service.py  celdas_candidatas() por modo · crear_plan()
                             congela un plan INMUTABLE · revalidar() hace la
                             auditoría final de tres vías
        │
update_data_dryrun_service.py  ejecutar(): ensayo aislado sobre una copia
        │
xlsm_xml_writer.write_plan_batch   escritura XML real, sobre la copia
        │
temp_verification_service + _verificar_invariantes   verificación
        │
history_db (update_data_plans / _plan_cells / _dryruns)   evidencia
```

Ninguna capa reimplementa una regla de la anterior. En particular, CJ (AVANCE),
CK (VIGENTE) y CL (FT. WEB) salen SIEMPRE de `avance_service`,
`vigente_service` y `ft_web_service` — los mismos módulos que usa el guardado
de una sola fila.

## 3. Los tres modos

Definidos por dos conjuntos **disjuntos** de clasificaciones en
`update_data_plan_service`:

| Modo | Clasificaciones |
|---|---|
| `SOLO_CAMBIOS_SUSTANTIVOS` | `ACTUALIZAR_DESDE_ZK`, `DESTINO_VACIO_FUENTE_CON_VALOR`, `CAMBIO_SENSIBLE` |
| `SOLO_NORMALIZACIONES` | `VALORES_EQUIVALENTES_NORMALIZADOS` |
| `CAMBIOS_Y_NORMALIZACIONES` | la unión de las dos |

La partición (`combinado = sustantivo ∪ normalización`,
`sustantivo ∩ normalización = ∅`) es una propiedad de la **definición**, no una
coincidencia del dato: son `frozenset` disjuntos y el combinado es literalmente
su unión. Se comprueba además por identidad de celda sobre el dato real en
`tests/test_update_data_particion_modos.py`.

El modo por defecto es `SOLO_CAMBIOS_SUSTANTIVOS`: las normalizaciones cambian
la forma y no el contenido, así que exigen selección administrativa explícita.

## 4. El plan es inmutable

`crear_plan()` congela: las celdas, el hash del XLSM, el del ZK, el tamaño y
`mtime` del origen, la versión de reglas, la versión de código y una
`plan_fingerprint` determinista (ordena el contenido, así que dos planes
iguales en distinto orden comparten huella).

Antes de congelar revalida los dos hashes contra las fuentes: un plan armado
sobre un estado que ya no existe no es un plan.

## 5. La comparación de tres vías

`revalidar()` es la auditoría final. Para cada celda compara:

- **A** el valor que tenía al auditar (guardado en el plan),
- **B** el valor productivo AHORA,
- **C** el valor que propone ZK.

Con sólo dos vías, un plan creado hace horas pisaría en silencio lo que alguien
guardó mientras tanto. Un conflicto real (B se movió a un valor distinto de C)
es **bloqueante** y nunca entra en el ensayo.

Además reconstruye la **procedencia** encadenando
`operations.source_hash_before` con el `source_hash_after` anterior. Si el hash
de partida no aparece en la cadena, aparece un tramo
`CAMBIO_EXTERNO_NO_REGISTRADO` — un guardado hecho fuera de GTG.BIDATA. Se
informa; **no** equivale a una operación `COMPLETED` y la interfaz no los
confunde.

## 6. El ensayo aislado

`update_data_dryrun_service.ejecutar()` copia `settings.EXCEL_PATH` a un
temporal descartable y opera **sólo ahí**: no abre lock ni respaldo sobre el
productivo, no pasa por `safe_save_service`, no llega nunca a `os.replace()` y
no reutiliza la copia entre modos ni entre ejecuciones.

Escribe con `xlsm_xml_writer.write_plan_batch` (ver
`docs/UPDATE_DATA_BATCH_XML_WRITER.md`) y verifica con
`temp_verification_service.verify_temp` más sus invariantes propias.

## 7. Dónde NO hay una vía de escritura

No existe endpoint ni botón que reemplace producción desde ACTUALIZAR DATA. El
plan, la auditoría final y el ensayo son todo lo que la interfaz ofrece. La
única ruta a producción sigue siendo el script de consola
`backend/scripts/aplicar_candidata_a_produccion.py`, que exige la palabra
exacta `CONFIRMAR`.

## 8. Superficie HTTP

Todo cuelga de `api/routes/actualizar_data.py` — nunca un router paralelo:

| Endpoint | Para qué |
|---|---|
| `POST /analizar` | ejecuta el análisis (solo lectura) |
| `GET /{id}/resumen`, `/productos`, `/seleccionables` | vistas del análisis |
| `GET /{id}/modos` | conteo REAL por modo, nunca una cifra codificada |
| `GET /{id}/candidatas` | celdas seleccionables, filtradas |
| `POST /{id}/plan` | congela el plan inmutable |
| `GET /plan/{id}`, `POST /plan/{id}/revalidar` | lectura y auditoría final |
| `POST /plan/{id}/dry-run`, `GET /plan/{id}/dry-runs`, `GET /dry-run/{id}` | ensayo e historial |
| `GET /{id}/exportar` | CSV de evidencia |

`require_admin` es la barrera real; `ProtectedRoute` en el frontend sólo exige
sesión.

## 9. Frontend

`/administracion/actualizar-data` (`ActualizarDataPage`). Dos flujos que
conviven:

- **`PlanPanel`** — flujo primario por modos: elegir modo con conteo en vivo,
  filtrar candidatas, ver el detalle de un producto con navegación
  anterior/siguiente (`DetalleProductoPlan`), incluir/excluir, crear el plan,
  ejecutar la auditoría final y el ensayo aislado.
- **Selección manual campo a campo** — el flujo original, intacto.

`plan.plan_id` **es** un `preview_id` real, así que `DryRunPanel`/`CommitPanel`
se reutilizan tal cual: no hay una segunda vía de escritura en el frontend.
