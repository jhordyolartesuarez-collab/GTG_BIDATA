# Saneamiento de calcChain

Fase 2026-08-24. Código:
`backend/app/utils/calc_chain.py` (auditoría),
`backend/app/services/xlsm_xml_writer.py` (política del escritor),
`backend/app/services/temp_verification_service.py` (red de seguridad),
`backend/app/services/calcchain_sanitization_service.py` (operación
administrativa), `backend/app/services/safe_save_service.py` (bloqueo de
mantenimiento). Pruebas: `test_calc_chain.py`,
`test_xlsm_xml_writer_calcchain.py`. Incidente que lo motivó:
[CALCCHAIN_INCIDENT_20260824.md](CALCCHAIN_INCIDENT_20260824.md).

## Qué es `calcChain.xml`

Una **caché** del orden de recálculo de fórmulas, no datos de negocio. Excel
la reconstruye sola al abrir el libro. Pero si una entrada apunta a una celda
que ya no tiene `<f>` (fórmula convertida a valor), Excel considera el
paquete inconsistente, muestra *"Excel pudo abrir el archivo reparando o
quitando el contenido que no se podía leer"* y descarta la parte entera.

## Tres cosas distintas que no deben confundirse

1. **Las 3 referencias inválidas** (`CJ4060`/`CK4060`/`CL4060`) — entradas
   dentro de `calcChain.xml` que apuntaban a celdas sin fórmula. Son el
   SÍNTOMA: la evidencia de que la cadena estaba desactualizada.
2. **La eliminación completa de `xl/calcChain.xml`** — la parte entera del
   paquete OPC, no un filtrado de las 3 entradas. Es la CORRECCIÓN: nunca se
   podan entradas sueltas (ver "Por qué no se podan" más abajo).
3. **La eliminación de su relación y su declaración de tipo** —
   `xl/_rels/workbook.xml.rels` (el `<Relationship>` que apunta a la parte) y
   `[Content_Types].xml` (el `<Override>` que declara su tipo MIME). Son
   CONSECUENCIA obligatoria de (2): un paquete OPC válido no puede declarar
   ni relacionar una parte que no existe. Dejarlas sin retirar produce
   `orphan_relationship`/`orphan_content_type` — el mismo tipo de
   inconsistencia que originó el incidente, solo que en una parte distinta.

## Por qué no se podan las entradas obsoletas

El atributo `i` (índice de hoja) de una entrada de `calcChain.xml` se
**hereda** de la entrada anterior cuando se omite. Retirar solo las tres
entradas obsoletas exige reconstruir esa herencia para todas las que quedan
detrás — propenso a producir una cadena sutilmente incorrecta, que Excel
podría interpretar mal sin necesariamente avisar. Eliminar la parte entera y
dejar que Excel la reconstruya es más simple y más seguro, y es la política
que el proyecto ya tenía decidida desde
`docs/MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md` §3.5.

## Política del escritor (corrección permanente)

Antes:

```python
if appended_rows_xml:                    # solo ADD/MIXED
    removals.add("xl/calcChain.xml")
```

Ahora, en `write_plan` (`xlsm_xml_writer.py`):

```python
with zipfile.ZipFile(plan.source_path) as zf_src:
    if "xl/calcChain.xml" in zf_src.namelist():
        removals.add("xl/calcChain.xml")
```

**Incondicional respecto al modo de la operación.** Se elimina siempre que
exista en el origen, sin importar si la operación es `UPDATE_CELLS`,
`APPEND_ROWS`, `MIXED` o una futura variante. La justificación es que no
existe en este libro una escritura que no reemplace CJ/CK/CL de las filas que
toca, así que cualquier operación puede volver obsoleta la cadena — y una
caché regenerable de sobra es inofensiva, mientras que una caché obsoleta
marca el libro entero como reparado.

La eliminación real (parte + relación + Content-Type, en cascada) la ejecuta
`xlsx_package.build_package_with_replacements(..., removals={"xl/calcChain.xml"})`
— la misma función, sin variante especial para este caso.

## Auditoría (`app/utils/calc_chain.py`)

`calc_chain.audit(path) -> CalcChainAudit` valida cada entrada de la cadena
contra la hoja real a la que apunta, resolviendo el `sheetId` por relación
(nunca por posición) y respetando la herencia del atributo `i`.

```python
@dataclass
class CalcChainAudit:
    present: bool
    total_entries: int
    valid_entries: int
    invalid_entries: list[tuple[str, str | None, str]]  # (ref, sheetId, motivo)
    duplicated_entries: int
    well_formed: bool
    formulas_missing_from_chain: int
    orphan_relationship: bool
    orphan_content_type: bool

    @property
    def consistent(self) -> bool: ...   # True = Excel no la reparará por esta causa
```

Motivos de invalidez detectados: `CELDA_SIN_FORMULA` (el caso real),
`CELDA_INEXISTENTE`, `HOJA_NO_PRESENTE_EN_EL_PAQUETE`,
`INDICE_DE_HOJA_INEXISTENTE`. Un paquete **sin** `calcChain.xml` es
consistente por definición: no hay caché que pueda contradecir nada.

## Red de seguridad: verificación del temporal

`temp_verification_service.verify_temp` incorpora un paso F: audita
`calc_chain.audit(temp_path)` antes de dar por bueno el temporal. Si la
cadena resultante fuera inconsistente (por ejemplo, si la política del
escritor fallara en el futuro), el resultado es `TEMP_VERIFICATION_FAILED` —
**no reemplaza**, conserva la evidencia. Esto es lo que exige la sección 8 del
encargo: "verificar que ninguna entrada de calcChain apunte a una celda sin
fórmula; si ocurre, `TEMP_VERIFICATION_FAILED`; no reemplazar."

## Operación administrativa: `CALCCHAIN_SANITIZATION`

Para el archivo que **ya** tenía la cadena obsoleta (no se puede corregir
retroactivamente con la política del escritor: esa solo protege guardados
futuros). Deliberadamente separada de `EDIT`/`ADD`/`HYBRID`: no representa
ningún cambio de datos de producto, así que forzarla por
`safe_save_service.execute` habría exigido inventar un preview y un plan de
cambios falsos solo para viajar por el mismo camino.

`backend/app/services/calcchain_sanitization_service.py::run()`:

1. **Exige** un `MAINTENANCE_LOCK` vigente sobre `EXCEL_PATH` — salvaguarda
   adicional: esta operación nunca corre mientras la interfaz sigue
   ofreciendo guardados normales.
2. Precheck de disponibilidad (no destructivo, mismo mecanismo que
   `safe_save_service`).
3. Hash del origen + lock exclusivo (`lock_service`).
4. Auditoría de la cadena ANTES de tocar nada (evidencia en el historial).
5. Backup verificado (`backup_service.create_backup`).
6. Segundo precheck + revalidación de hash.
7. Saneamiento quirúrgico: `xlsx_package.build_package_with_replacements`
   con `removals={"xl/calcChain.xml"}` — **nunca `openpyxl.save()`**.
8. Verificación exhaustiva y PROPIA de esta operación (no reutiliza
   `verify_temp`, que asume un plan de cambios de celdas): solo se permite
   que difieran las tres partes de la lista blanca
   (`xl/calcChain.xml`, `xl/_rels/workbook.xml.rels`,
   `[Content_Types].xml`); todo lo demás —VBA, tabla, estilos,
   sharedStrings, externalLinks, tema, la propia hoja— debe quedar CRC32
   idéntico. Cualquier otra diferencia es `TEMP_VERIFICATION_FAILED`.
9. Tercer precheck + revalidación de hash, justo antes del reemplazo.
10. Reemplazo atómico (`replace_service.atomic_replace`).
11. Verificación posterior: hash coincide, `calc_chain.audit` confirma
    ausencia de la parte en el archivo YA reemplazado (no en el temporal).
12. Rollback automático (`replace_service.rollback_from_backup`) si cualquier
    paso falla después de crear el respaldo — mismo criterio de
    `UNCERTAIN_REQUIRES_RECONCILIATION` que `safe_save_service` si el
    resultado del reemplazo o del rollback no puede confirmarse.

Registrada en `operations.modo = "CALCCHAIN_SANITIZATION"`, con sus propios
eventos (`STARTED`, `PRECHECK_PASSED`, `LOCK_ACQUIRED`, `AUDIT_BEFORE`,
`BACKUP_CREATED`, `TEMP_CREATED`, `TEMP_VERIFIED`, `REPLACED`,
`POST_VALIDATION_PASSED`, `COMPLETED`) — nunca aparece como `EDIT`/`ADD`/
`HYBRID` en el historial ni en `EXTERNAL_AUDIT_LOG.md`.

## Bloqueo de mantenimiento

Segundo candado, independiente del de reconciliación
(`UNCERTAIN_REQUIRES_RECONCILIATION` / `BLOCKED_PENDING_RECONCILIATION`):

- **Reconciliación**: el estado del archivo es INCIERTO, hay que investigarlo.
- **Mantenimiento**: el estado del archivo se conoce con exactitud, se está
  corrigiendo deliberadamente.

Usar el marcador de reconciliación para esto habría fabricado una "operación
incierta" falsa en el Centro de conciliación, afirmando una duda sobre los
datos que no existía. `safe_save_service.lock_for_maintenance` /
`check_maintenance_lock` / `release_maintenance` siguen exactamente el mismo
patrón que su equivalente de reconciliación (operación-marcador +
`get_latest_maintenance_marker`, que filtra solo `MAINTENANCE_LOCK`/
`MAINTENANCE_RELEASED`), reutilizado a propósito para no abrir un segundo
camino de bloqueo que pudiera divergir del ya probado.

**No toca ninguna variable de configuración.** `WRITE_ENABLED` y
`ALLOW_ORIGINAL_REPLACEMENT` permanecen exactamente como estaban durante todo
el mantenimiento.

Estados nuevos en `OperationStatus`: `FILE_IN_USE`, `MAINTENANCE_LOCK`,
`MAINTENANCE_RELEASED`, `BLOCKED_FOR_MAINTENANCE`. `safe_save_service.execute`
comprueba el bloqueo de mantenimiento ANTES que el de reconciliación (es el
candado más externo) y aborta con `BLOCKED_FOR_MAINTENANCE` sin crear ningún
artefacto.

## Interfaz durante el mantenimiento

Banner global: *"Mantenimiento de integridad en curso. Los guardados reales
están temporalmente bloqueados."* — con prioridad sobre el banner de
conciliación (evitar mostrar dos avisos a la vez sobre causas distintas).
Lectura, búsqueda, dashboard, ficha técnica e historial siguen disponibles.
El panel de guardado (`CommitPanel`) muestra el mismo mensaje humano si el
backend responde `BLOCKED_FOR_MAINTENANCE`.

## Diagnóstico preventivo (integrado en el flujo normal)

Antes de un commit que vaya a tocar fórmulas o columnas calculadas, y con
`calcChain.xml` presente, el saneamiento de la cadena es un **cambio técnico
esperado**, no un motivo de bloqueo: el commit sigue adelante con la política
incondicional descrita arriba. Lo que SÍ bloquea (vía `TEMP_VERIFICATION_FAILED`
en el paso F de `verify_temp`) es producir una salida cuya cadena de cálculo
quede inconsistente — es decir, que la política de eliminación fallara.

## Resultado de la aplicación real (2026-08-24)

| | |
|---|---|
| Operación | `35a3153cb1f742e49dcf2ffe96d76041` — **COMPLETED** |
| Hash antes | `43EFC5F529D25C3D7FC45D494C3EBCCFDCAACCAA25D5195E80325F866D91A0AA` |
| **Hash productivo verificado** | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` |
| Backup | `Información de datos técnicos_backup_20260824_152249_732654.xlsm` |
| Bloqueo | `b3782bc2a4634a13a18166cefb136a84` (`MAINTENANCE_LOCK`) → `f3317060d99d4a5b97d6d731bf0eb722` (`MAINTENANCE_RELEASED`) |
| Rollback | No hizo falta |
| Revisión manual en Excel | Confirmada: abre sin aviso de reparación |

Cronología completa: [CALCCHAIN_INCIDENT_20260824.md](CALCCHAIN_INCIDENT_20260824.md).

---

## La migración global CJ/CK/CL y la cadena de cálculo (2026-08-24)

La migración global elimina **las 22.555 fórmulas del libro** (todas viven en
CJ:CL). Si el paquete conservara `xl/calcChain.xml`, cada una de sus entradas
apuntaría a una celda sin `<f>` y Excel abriría el libro con «Registros
quitados: Fórmula de /xl/calcChain.xml parte» — exactamente el incidente del
2026-08-24, multiplicado por 22.555.

`create_candidate` aplica la misma política ya fijada, sin excepciones:

- si `xl/calcChain.xml` existe en el origen, se elimina **completa**;
- `xlsx_package.build_package_with_replacements` arrastra en cascada su
  relación en `xl/_rels/workbook.xml.rels` y su `<Override>` en
  `[Content_Types].xml`;
- **no se podan entradas sueltas** — el atributo `i` se hereda;
- `verify_candidate` comprueba, sobre la salida, que la parte, la relación y el
  Content Type estén los tres ausentes, y que `calc_chain.audit()` devuelva
  `consistent=True`. Si no, la candidata no se entrega.

En la ejecución real del 2026-08-24 el productivo ya estaba saneado: no traía
la cadena, `calcchain_removed` salió `False` y la candidata tampoco la tiene.
Que la política sea incondicional al modo de la operación es lo que hace que
esto siga siendo cierto el día que alguien abra y guarde el libro en Excel, que
la regenera.

La prueba `test_calcchain_no_reaparece_si_el_origen_no_la_tenia` cubre ese
segundo caso: sin cadena en el origen, no se inventa ninguna en la salida.
