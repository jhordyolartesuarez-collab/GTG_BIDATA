# Migración global de columnas calculadas (CJ / CK / CL)

Fase 2026-08-24. Convierte AVANCE, VIGENTE y FT. WEB de **fórmula heredada** a
**valor calculado por GTG.BIDATA**, para las 7.622 filas de `BD_PRODUCTOS`, de
forma auditable y reversible.

Documentos hermanos: [GLOBAL_CJ_CK_CL_AUDIT.md](GLOBAL_CJ_CK_CL_AUDIT.md)
(cifras de la auditoría real) y
[GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md](GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md)
(qué revisar en Excel).

---

## 1. Qué resuelve

El libro productivo mezclaba dos regímenes en las mismas tres columnas:

- **fórmulas heredadas** (22.555 celdas), incluidas 262 grupos de fórmula
  compartida y un `VLOOKUP` a un vínculo externo `[2]TOTAL_ZK` para CK;
- **valores puros** ya escritos por GTG.BIDATA en operaciones anteriores (una
  fila editada deja CJ/CK/CL como valor, ver
  `xlsm_xml_writer._recompute_calculated_cells_for_row`).

Esa mezcla tiene tres costos reales, todos medidos en el libro de hoy:

1. **La caché de la fórmula puede quedar atrás.** CK guardaba el resultado del
   último recálculo de Excel: 3 productos decían `DESCONTINUADO` cuando ZK ya
   dice `VIGENTE`.
2. **La fórmula legacy solo revisaba `Campo1`/`Valor1`.** `avance_service`
   revisa las 31 parejas: 15 productos que la fórmula daba por completos tienen
   una pareja incompleta más adelante.
3. **La redacción diverge.** La fórmula produce `"Falta medidas, "`; la regla
   aprobada produce `"Faltan medidas."`. Cada edición que hace la aplicación ya
   escribe la segunda, así que el archivo se vuelve heterogéneo con el uso.

Después de migrar, las tres columnas son **datos**, no caché: no dependen de
`BUSCARV`, ni de un vínculo entre archivos, ni de que Excel recalcule.

## 2. Reglas aplicadas

Ninguna se define aquí. La migración **invoca los mismos servicios** que ya usa
el guardado de una sola fila; si esas reglas cambian, la migración cambia con
ellas sin tocar su propio código.

| Columna | Encabezado | Servicio | Regla |
|---|---|---|---|
| CJ | `AVANCE` | `avance_service.calcular_avance_propuesto` | K/L/M + las 31 parejas Campo/Valor + BY/CA/CC/CE. Vacío = sin pendientes. |
| CK | `VIGENTE` | `vigente_service.consultar_vigente` | Consulta `ZK_ORDENAMIENTO.xlsx!TOTAL_ZK`, clave `CODIGO`, resultado `ESTADO`. Se escribe el texto tal cual está en ZK. |
| CL | `FT. WEB` | `ft_web_service.calcular_ft_web_propuesto` | AUTOPARTES/MAQUINARIA: `SI` si CJ quedó vacío, `NO` si tiene pendientes. MERCHANDISING/OTROS/REPUESTOS: siempre `SI`. Línea inesperada: vacío + advertencia. `DESCONTINUADO` **no** fuerza `NO`. |
| CI | `Nº ORDEN` | — | **No se toca.** Se verifica antes y después, celda por celda. |

**No se replica la fórmula legacy.** Las diferencias que eso produce son mejoras
intencionales de regla y la auditoría las clasifica como tales, nunca como
errores (ver §5).

**No se inventa un valor.** Si un Modelo no aparece en ZK, es ambiguo o la
fuente no responde, la fila queda `BLOCKED_BY_ZK`, CK sale como
`UNDETERMINED` y **no se genera copia candidata**.

## 3. Alcance resuelto dinámicamente

Nada está codificado por posición. `resolve_layout()` obtiene, en este orden:

1. la parte de la hoja `BD_PRODUCTOS` **por relación** en `xl/workbook.xml` +
   `xl/_rels/workbook.xml.rels` — nunca `sheet1.xml` por nombre;
2. la parte de la tabla **por relación** de la hoja;
3. la primera fila de datos (encabezado + 1) y la última fila real (`<row r=…>`);
4. las columnas CJ/CK/CL/CI **por encabezado**, vía `build_column_map`.

`validate_layout()` rechaza la operación si los encabezados esperados no están,
si hay encabezados duplicados, si la tabla no llega hasta FT. WEB, si su última
fila no coincide con la de la hoja, si las tres columnas no son contiguas en ese
orden o si Nº ORDEN no las precede.

Valores medidos el 2026-08-24: hoja `xl/worksheets/sheet1.xml`, tabla
`xl/tables/table1.xml` (`data`, `A1:CL7623`), `dimension A1:CO7623`, 90
encabezados, filas 2..7623, rango migrado `CJ2:CL7623`. `CM:CO` existen en la
dimensión pero **fuera** de la tabla y sin encabezado: no se tocan.

## 4. Escritura quirúrgica

Se parte de una **copia binaria verificada** del origen (`shutil.copy2` + hash
comparado). Sobre ella se reescribe únicamente `xl/worksheets/sheetN.xml`.

Para cada celda del rango:

- se elimina `<f>` y cualquier atributo de fórmula compartida (`t="shared"`,
  `ref`, `si`);
- se escribe una celda de valor puro con `worksheet_xml.build_value_cell_xml`
  (la misma función que usa el escritor de una fila);
- se conserva el **estilo actual** de la celda; si la celda no existía, se usa
  el estilo predominante de su columna (`_column_style`);
- un valor vacío legítimo queda como `<c r="CJ5" s="10"/>` — celda presente sin
  valor. **No desaparece**: un AVANCE vacío significa "sin pendientes", que es
  el caso de 4.822 productos, y perderlo se leería como "nunca se calculó";
- no se crean nodos duplicados, no se altera el orden de celdas de la fila, no
  se toca CI, ninguna otra columna, ningún encabezado ni ninguna fila ajena.

No se usa `openpyxl.save()`, ni COM, ni Excel. El paquete final se ensambla con
`xlsx_package.build_package_with_replacements`, que copia byte a byte todas las
entradas no sustituidas.

### Por qué una sola pasada lineal

El escritor de una fila busca cada celda con `worksheet_xml.find_cell_span`
sobre el documento **completo**. Aplicado a 7.622 filas × ~90 columnas eso son
~686.000 barridos de un texto de 14 MB. Aquí se recorren los bloques `<row>`
una vez con `finditer` y las celdas se buscan solo dentro de su propia fila.
Coste real medido: **auditoría 15 s, escritura + verificación 66 s** sobre SMB.

### Fórmulas compartidas

Antes de escribir se comprueba que **ningún grupo `si` cruce la frontera del
rango**. Medición del 2026-08-24: 262 grupos, todos contenidos en una sola
columna (CJ o CL), todos con maestra viva, y **cero `<f>` fuera de CJ/CK/CL en
toda la hoja**. Es decir, migrar el rango elimina todas las fórmulas del libro y
no puede dejar seguidoras huérfanas. La comprobación se mantiene porque el día
que eso deje de ser cierto la operación debe **fallar**, no adivinar.

Tras escribir, si quedara **una sola** fórmula en el rango o un grupo sin
maestra, `create_candidate` lanza `GlobalMigrationError` y no publica nada.

### Fórmulas de columna calculada de la tabla (2026-08-25)

Migrar las celdas a valor **no basta**. `xl/tables/table1.xml` guarda, por
columna, una `<calculatedColumnFormula>`: la fórmula que Excel vuelve a escribir
al agregar una fila a la tabla. Vive en la definición de la tabla, no en la
hoja, así que sobrevive a una migración que solo toca `sheet1.xml`.

Las tres columnas la tenían. La de `VIGENTE` referenciaba además `[2]TOTAL_ZK`,
es decir el vínculo externo a ZK. Efectos, ambos reales:

1. el vínculo a ZK seguía teniendo un usuario y **no podía eliminarse**;
2. la primera fila nueva de la tabla habría **reintroducido la fórmula
   heredada** en CJ, CK y CL, revirtiendo la migración para esa fila y
   reactivando el `VLOOKUP` al vínculo.

La copia definitiva las elimina. Ver
[EXTERNAL_LINKS_REMOVAL.md](EXTERNAL_LINKS_REMOVAL.md).

### Vínculos externos (2026-08-25)

El libro arrastraba **dos** vínculos externos (`ZK_ORDENAMIENTO.xlsx` y
`LISTA DE PRECIOS 25-01-27.xlsx`), ambos con rutas que no existen en este
equipo. Excel muestra «Modificar vínculos» por el hecho de que el paquete los
**declare**, use o no alguna celda su contenido — por eso la verificación de
"cero fórmulas en CJ:CL" los pasaba por alto.

`external_links_service` los audita, los clasifica y solo elimina los que
**nadie** usa. Un vínculo con usuarios no bloqueantes (una fórmula de columna
calculada, un nombre definido) es `PARTIALLY_REFERENCED` y **no se puede
eliminar**: primero se quitan sus referencias y se vuelve a auditar.

### calcChain

`xl/calcChain.xml` es caché, no datos. Si existe en el origen se elimina
completa, junto con su relación en `workbook.xml.rels` y su `Override` en
`[Content_Types].xml` — nunca por separado, y **nunca podando entradas
sueltas** (el atributo `i` se hereda; podar produce cadenas incorrectas). Ver
[CALCCHAIN_SANITIZATION.md](CALCCHAIN_SANITIZATION.md).

El productivo del 2026-08-24 ya está saneado: no la trae, y la candidata
tampoco. `calc_chain.audit()` confirma `consistent=True` antes de entregarla.

## 5. Clasificación de la auditoría

**Por celda:** `FORMULA_MATCHES_PROPOSED`, `FORMULA_DIFFERS_FROM_PROPOSED`,
`VALUE_MATCHES_PROPOSED`, `VALUE_DIFFERS_FROM_PROPOSED`,
`EMPTY_MATCHES_PROPOSED`, `EMPTY_DIFFERS_FROM_PROPOSED`, `UNDETERMINED`,
`ERROR`.

**Por fila:** `READY`/`ALREADY_MIGRATED`, `WILL_CHANGE`, `WARNING_ONLY`,
`BLOCKED_BY_ZK`, `BLOCKED_BY_DATA_ERROR`, `INDETERMINATE`.

**Naturaleza de la diferencia** — una diferencia *no* es un error por defecto:

| Naturaleza | Significa |
|---|---|
| `MEJORA_REDACCION` | Misma sustancia, texto normalizado por la regla aprobada. |
| `MEJORA_REGLA_MAS_ESTRICTA` | La regla mejorada ve un pendiente que la fórmula no veía (Campo2-31). |
| `MEJORA_REGLA_MAS_LAXA` | La regla mejorada ya no lo considera pendiente. |
| `DATO_DESACTUALIZADO_VS_FUENTE` | El valor guardado quedó atrás respecto de ZK. |
| `CONSECUENCIA_DEL_NUEVO_AVANCE` | FT. WEB cambia porque cambió AVANCE. |
| `INDETERMINADA` | No se pudo determinar; la fila queda bloqueada. |

## 6. Operación administrativa

Modo `GLOBAL_CALCULATED_COLUMNS_MIGRATION`, registrada en la tabla
`operations` con sus eventos en `operation_events`.

```
AUDIT_STARTED → AUDIT_COMPLETED → PLAN_CREATED → TEMP_CREATED
              → VALUES_WRITTEN → TEMP_VERIFIED → READY_FOR_MANUAL_VALIDATION
```

Estados de salida alternativos: `BLOCKED` (bloqueantes de datos),
`SOURCE_CHANGED`, `ZK_CHANGED`, `RECONCILIATION_REQUIRED`, `FAILED`.

**Fase 1 terminó en `READY_FOR_MANUAL_VALIDATION`** (operación
`8ae16752a9394df2aec88aa5e1c75007`).

**Fase 2 ejecutada el 2026-08-25** (operación
`49f509c37cb24791a35def13788c7798`, `COMPLETED`), tras la validación manual en
Excel de la candidata 2 y con autorización explícita del usuario:
`MANUAL_VALIDATION_APPROVED → BACKUP_CREATED → REPLACED →
POST_VALIDATION_PASSED → COMPLETED`.

**Sigue sin existir endpoint ni botón productivo**, y
`test_no_existe_ningun_endpoint_que_reemplace_produccion` sigue en verde: la
única ruta es `backend/scripts/aplicar_candidata_a_produccion.py`, un script de
consola que exige `--confirmar CONFIRMAR`, comprueba disponibilidad en tres
puntos, respalda antes de tocar nada y **restaura desde el respaldo** si la
verificación posterior falla. Si ni el rollback puede confirmarse, deja la
operación en `UNCERTAIN_REQUIRES_RECONCILIATION`.

Se registra: `operation_id`, `source_hash`, `zk_hash`, archivo temporal y su
hash, conteos, diferencias, bloqueantes, advertencias, usuario, fecha, versión
de reglas (`RULES_VERSION`) y versión del código (hash del propio módulo). No
se registran contraseñas ni se duplican las 90 columnas por producto: solo
CJ/CK/CL y los identificadores.

## 7. Concurrencia y precheck

`create_candidate` hace, en este orden:

1. `file_availability_service.check_availability` — sonda `O_RDWR` sin escribir
   un byte, que distingue "abierto en Excel" de "sin permiso" de "share caído"
   (ver [FILE_LOCK_PRECHECK.md](FILE_LOCK_PRECHECK.md));
2. hash del origen y de ZK, comparados con los de la auditoría;
3. copia binaria y verificación del hash de la copia;
4. escritura y verificación de la salida;
5. **re-comprobación del origen al terminar** — si cambió durante la
   generación, la candidata se descarta y se marca `SOURCE_CHANGED`.

`run_candidate_operation` **vuelve a auditar** en vez de reutilizar un
resultado en memoria: cuesta ~15 s, menos que cualquier caché entre peticiones,
y convierte "¿el archivo sigue igual?" en una comprobación real.

Además consulta los dos candados ya existentes del proyecto
(`check_pending_reconciliation` y `check_maintenance_lock`) antes de generar
nada. **La auditoría no se bloquea por ellos**: diagnosticar durante un
incidente es precisamente lo que hace falta.

## 8. Verificación automática de la copia

`verify_candidate` reutiliza `temp_verification_service.verify_temp` (paquete,
componentes protegidos, hojas, tabla, `data_only` True/False, calcChain) y
añade lo específico:

- cero `<f>` y cero grupos compartidos sobre el rango migrado;
- `calcChain` ausente, sin relación ni Content Type huérfanos;
- sin referencias colgantes ni forma OPC incompatible (Power Query);
- sin rutas inseguras en el ZIP;
- rango de la tabla y `dimension` intactos;
- CJ/CK/CL leídas de la candidata **iguales al plan**, fila por fila;
- CI byte a byte idéntica, fila por fila;
- `data_only=True` y `data_only=False` devuelven lo mismo en CJ/CK/CL;
- comparación celda por celda contra el origen: **cero diferencias fuera del
  rango migrado**;
- comparación de componentes por CRC32: solo la hoja (y, si había cadena de
  cálculo, sus dos referencias) pueden haber cambiado.

Una diferencia de bytes **comprimidos** no es un cambio funcional: se compara
el contenido descomprimido y se informa aparte en
`solo_cambio_de_compresion`.

## 9. Reportes

`reports/global_calculated_columns_migration/<operation_id>/`:

`audit_summary.json`, `audit_rows.json` (una entrada por producto, con las tres
celdas antes y después), `blocked_rows.json`, `value_differences.json`
(conteos + muestra; el detalle no se duplica), `formula_inventory_before.json`,
`formula_inventory_after.json`, `zk_resolution_summary.json`,
`migration_plan.json`, `package_manifest.json`, `temp_verification.json`,
`component_comparison.json`, `cell_comparison.json`,
`performance_metrics.json`.

## 10. Interfaz

`/administracion/migracion-columnas-calculadas`, solo ADMINISTRADOR.

Permite ejecutar la auditoría, ver el progreso y el resumen, filtrar
(coinciden / cambiarán / bloqueados / no encontrados en ZK / errores
Campo/Valor / ya migrados / con advertencias), buscar por Modelo, SKU o fila,
ver la comparación por producto, consultar los reportes y generar la copia.

Nunca muestra rutas del servidor, hashes completos, tokens ni trazas de Python.
Declara explícitamente **"Producción no ha sido modificada"** — cierto para
todo lo que la interfaz puede hacer: auditar y generar una copia. La
aplicación a producción del 2026-08-25 se hizo desde consola, nunca desde la
interfaz. Y, al terminar,
**"Copia lista para validación manual"**. No existe botón productivo.

A 390 × 844 la página no desborda: tarjetas resumidas, contadores, filtros y
"Ver detalle" por producto. **No hay ninguna tabla de 90 columnas.**

## 11. API

| Método | Ruta | Qué hace |
|---|---|---|
| `GET` | `/api/admin/global-migration` | Operaciones anteriores y bloqueos. No abre ningún Excel. |
| `POST` | `/api/admin/global-migration/audit` | Auditoría global de solo lectura. |
| `GET` | `/api/admin/global-migration/{id}` | Estado, resumen, verificación y eventos. |
| `GET` | `/api/admin/global-migration/{id}/rows` | Filas filtradas y paginadas. |
| `GET` | `/api/admin/global-migration/{id}/report/{nombre}` | Reporte de la **lista blanca**. |
| `POST` | `/api/admin/global-migration/{id}/candidate` | Genera y verifica la copia. **No toca producción.** |

Ningún endpoint acepta una ruta, una fórmula ni un valor calculado del usuario.

`POST .../candidate` es **síncrono** (~66 s sobre el libro real). No hay cola de
trabajos: una ruta `def` de FastAPI corre en el threadpool y no se cancela si el
cliente se desconecta, así que el trabajo termina y queda en el historial; el
celular puede volver a `GET /{id}` para ver dónde quedó. Si algún día hace falta
avance en vivo, el camino es publicar por SSE los eventos que ya se registran.

## 12. Fases futuras (documentadas, no implementadas)

1. **Exportación XLSX** desde búsqueda masiva — ver
   [EXCEL_EXPORT_IMPORT_FUTURO.md](EXCEL_EXPORT_IMPORT_FUTURO.md).
2. **Reimportación en Modo Híbrido** — mismo documento.
3. **Actualizar DATA** — mismo documento.
4. **Eliminación final de hojas** — ya no aplica en el estado actual (el libro
   tiene una sola hoja desde el 2026-08-07,
   [MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md](MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md)).

## 13. Archivos

| Archivo | Rol |
|---|---|
| `backend/app/services/global_calculated_columns_migration_service.py` | Todo el servicio: layout, auditoría, escritura, verificación, reportes, orquestación. |
| `backend/app/api/routes/global_migration.py` | Los 6 endpoints. |
| `backend/app/models/global_migration.py` | Modelos de la API y catálogo de estados. |
| `backend/scripts/run_global_cjckcl_migration.py` | Ejecución desde consola contra las rutas reales. |
| `backend/tests/conftest_global_migration.py` | Constructor de XLSM sintéticos con fórmulas compartidas, calcChain y VBA. |
| `backend/tests/test_global_migration_service.py` | 31 pruebas del servicio. |
| `backend/tests/test_global_migration_api.py` | 12 pruebas de la API. |
| `backend/app/services/external_links_service.py` | Auditoría, clasificación y eliminación quirúrgica de vínculos externos. |
| `backend/tests/test_external_links_service.py` | 25 pruebas de vínculos externos. |
| `backend/scripts/generar_candidata_sin_vinculos.py` | Genera la candidata 2 (sin vínculos) a partir de la 1 y la verifica. |
| `frontend/src/features/global-migration/GlobalMigrationPage.tsx` | Pantalla administrativa. |
| `frontend/src/api/globalMigration.ts` | Cliente. |
| `frontend/e2e/global-migration.spec.ts` | Specs de Playwright (escritorio y 390 px). |
