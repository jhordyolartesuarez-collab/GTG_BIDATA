# Escritor XML por lote (`write_plan_batch`)

Fase 2026-08-27. Complementa `docs/XML_WRITER_PROTOTYPE.md` (escritor
quirúrgico original) y `docs/UPDATE_DATA_DRYRUN.md` (quién lo usa).

## 1. Por qué existe

`xlsm_xml_writer.write_plan` aplica **cada celda contra el texto completo de la
hoja**. Por cada celda:

- `worksheet_xml.get_cell(sheet_xml, ref)` → un `re.search` sobre ~14 MB.
- `_set_cell_global(...)` → otro `re.search` sobre ~14 MB **y** una
  reconstrucción completa de la cadena (`sheet[:a] + nuevo + sheet[b:]`), que
  copia los 14 MB porque las cadenas de Python son inmutables.

Y por cada **fila** tocada, `_recompute_calculated_cells_for_row` reconstruye el
producto con `_build_product_from_row_cells`, que lee ~90 celdas **una por una,
cada una con su propio barrido de 14 MB**, más 3 lecturas y 3 escrituras de
CJ/CK/CL.

Coste real medido sobre el libro productivo: **~100 barridos de 14 MB por fila
tocada**. Para las 426 filas del modo sustantivo son del orden de 600 GB de
texto recorrido — los 506 s observados. Para las ~14.143 normalizaciones
(7.216 filas) el mismo diseño es impracticable.

El cuello **no** es el disco, ni el ZIP, ni la red: es la estrategia de
aplicación. La hoja se carga una vez y se escribe una vez en los dos casos.

## 2. Qué cambia y qué no

Cambia **dónde** se aplica cada edición. No cambia **ninguna regla**.

`write_plan_batch` reutiliza, sin duplicar:

| Pieza | Aporta |
|---|---|
| `XmlWritePlan` / `CellChange` | modelo de entrada y sus validaciones |
| `worksheet_xml.build_value_cell_xml` / `build_empty_cell_xml` | política de tipos, escapado XML, vacíos |
| `logical_column_is_identifier` | ceros iniciales (identificadores siempre `inlineStr`) |
| `_validate_change_against_columns` | columna conocida, editable, no calculada |
| `_read_source_index` + `build_column_map` | encabezados reales y Nº ORDEN máximo |
| `avance_service` / `vigente_service` / `ft_web_service` | CJ, CK y CL |
| `audit_service._build_synthetic_product` | construcción del producto en memoria |
| `_prepare_row_for_append` / `_finalize_row_xml` | altas |
| `xlsx_package.build_package_with_replacements` | ensamblado binario y cascada OPC |
| `temp_verification_service` | verificación posterior (la hace el llamador) |

No es una vía de guardado nueva: no reemplaza producción, no abre lock ni
respaldo por su cuenta, no llega nunca a `os.replace()` y escribe siempre un
archivo **nuevo** dentro de `allowed_output_dir`.

`write_plan` se conserva **intacto** a propósito: es el oráculo de las pruebas
de equivalencia y la medición «antes» del informe de rendimiento.

## 3. Algoritmo

1. Verificar origen (existe, `.xlsm`, hash coincide con el plan).
2. Verificar salida (dentro del directorio permitido, no existe).
3. Resolver la hoja **por relación** Open XML (`resolve_bd_productos_sheet_path`)
   y la tabla `data` por la relación de la hoja — nunca por nombre de archivo.
4. Leer encabezados reales y validar cada cambio contra el `ColumnMap`.
5. **Deduplicar el plan**: una entrada por celda. Dos valores finales distintos
   para la misma celda → rechazo (§4).
6. Leer la hoja, la tabla y `sharedStrings` una sola vez.
7. Disolver los grupos de fórmula compartida afectados (única operación que
   necesita ver la hoja entera; en el libro migrado no hay ninguna).
8. Medir el estilo predominante de CJ/CK/CL una vez.
9. **Indexar la hoja** (`_BatchSheet`): separa las filas del texto que las
   rodea.
10. Por fila: aplicar sus cambios sobre el texto **local** de la fila y
    recalcular CJ/CK/CL.
11. **Serializar una vez** (`serialize()`).
12. Altas (si las hay) por el camino ya existente.
13. Eliminar `calcChain.xml` si existe en el origen (incondicional).
14. **Ensamblar el ZIP una vez** y construir el manifiesto.

### `_BatchSheet`

Guarda tres cosas: los textos **entre** filas, la lista de filas y un índice
`número de fila → posición`. Editar una celda toca sólo la cadena de su fila
(~2 KB); `serialize()` vuelve a unir todo.

Además cachea por fila un diccionario `ref → ParsedCell`, construido con un
único `finditer` sobre el texto de la fila y mantenido al día por `set_cell`.
Eso elimina los ~90 barridos por fila de la construcción del producto.

> **Detalle que importa.** Los patrones de fila y de celda usan alternancia en
> el nivel superior (forma autocontenida primero), igual que
> `worksheet_xml._row_pattern`. Un patrón «combinado» del tipo
> `<row r="(\d+)"(?:\s[^>]*)?(?:/>|>.*?</row>)` **es incorrecto**: ante
> `<row r="5" spans="1:90"/>` el motor retrocede, deja que `[^>]*` se coma la
> `/`, entra por la rama `>.*?</row>` y salta hasta el cierre de **otra** fila,
> tragándose las filas intermedias. Está cubierto por
> `test_batchsheet_no_confunde_filas_autocontenidas_con_las_siguientes`.

### Fórmulas compartidas: un solo barrido

Disolver un grupo de fórmula compartida es la **única** operación que necesita
ver la hoja entera: la maestra y sus seguidoras pueden vivir en filas
distintas. Se localizan **todas** las maestras con un `finditer` y después se
cruza con el conjunto de celdas a escribir.

> **Defecto propio, encontrado y corregido dentro de la fase.** La primera
> versión preguntaba `get_cell(sheet_xml, ref)` por **cada** celda a escribir:
> 6,1 ms de media sobre el libro real (medido en filas aleatorias, no sólo en
> las primeras), o sea **~218 s de los 608 s** del modo combinado — reintroducía
> exactamente el patrón «un barrido de la hoja por celda» que este escritor
> existe para eliminar, y encima para no encontrar nada, porque el libro
> migrado tiene 0 fórmulas.
>
> Y un segundo defecto encima: al escribir ese bloque, las secuencias de frontera
> de palabra (barra invertida + `b`) del patrón acabaron en el archivo como **bytes de retroceso literales (0x08)**,
> invisibles al leer el código. La expresión no podía casar nunca, así que las
> seguidoras quedaban huérfanas — el mismo estado que hace que Excel pida
> reparar el libro (incidente real del 2026-08-07). No lo detectó ninguna
> prueba existente porque el libro productivo tiene **cero** fórmulas: ese
> camino no se ejercitaba. Se añadieron
> `test_equivalencia_al_reescribir_la_maestra_de_una_formula_compartida` y
> `test_una_formula_compartida_ajena_al_plan_no_se_toca`, que inyectan un grupo
> compartido en una copia del libro real, y el patrón se reescribió **sin
> esa secuencia** (exige un espacio real tras `<f`/`<c`, que es como el formato los
> escribe siempre) para que ninguna secuencia de escape se pueda corromper al
> editar este archivo.

Sólo se disuelven los grupos cuya **maestra** está entre las celdas a escribir.
Un grupo ajeno al plan se conserva intacto, con su maestra y su `ref`.

## 4. Garantía propia del lote: plan inequívoco

Secciones 5.6/5.7 del encargo. Una celda repetida:

- **con el mismo valor** → idempotente, se aplica una sola vez;
- **con valores finales distintos** → `XmlWriterError`. El resultado dependería
  del orden de la lista, así que no hay respuesta correcta que elegir.

Esto es un endurecimiento **deliberado** respecto de `write_plan`, que no
deduplica: allí la segunda escritura de la misma celda falla más tarde y con un
mensaje engañoso (su `expected_old_value` ya no coincide con lo que el propio
escritor acaba de escribir). Es la única diferencia de comportamiento conocida
entre los dos escritores, y sólo se manifiesta con planes que ya eran
ambiguos.

## 5. Equivalencia con `write_plan`

`tests/test_xlsm_xml_writer_batch.py`. Criterio: para el **mismo plan**, los dos
escritores producen paquetes con la **misma lista de entradas** y el contenido
de **cada entrada byte a byte idéntico**.

No se compara el SHA-256 del `.xlsm` completo a propósito: el ZIP guarda marcas
de tiempo por entrada, así que dos paquetes funcionalmente idénticos pueden
tener hashes distintos sin que eso signifique nada. Comparar entrada por entrada
cubre de una vez hoja, tabla, workbook, estilos, `sharedStrings`, dibujos,
imágenes, `printerSettings` y el proyecto VBA — y además compara los
manifiestos campo a campo.

Escenarios cubiertos:

| Escenario | Prueba |
|---|---|
| Una celda | `test_equivalencia_una_celda` |
| Varias celdas de una fila | `test_equivalencia_varias_celdas_de_una_fila` |
| Varias filas y columnas distintas | `test_equivalencia_varias_filas_y_columnas_distintas` |
| Acentos y caracteres XML (`&`, `<`, `>`, comillas) | `test_equivalencia_acentos_y_caracteres_xml` |
| Ceros iniciales / números como texto | `test_equivalencia_ceros_iniciales_y_numeros_como_texto` |
| Valores que empiezan por `=`, `+`, `-`, `@` | `test_equivalencia_valores_que_empiezan_como_formula` |
| Vacíos y `CLEAR` | `test_equivalencia_vacios_y_clear` |
| Celda calculada inexistente que debe crearse | `test_equivalencia_celda_calculada_ausente_se_crea_igual` |
| Plan combinado (mezcla de todo lo anterior) | `test_equivalencia_plan_combinado` |
| Celdas con estilo | cubierto en todas: el estilo se conserva y se compara byte a byte |
| Orden físico de celdas distinto del alfabético | `test_batchsheet_preserva_el_orden_fisico_de_celdas_desordenadas` |
| Ida y vuelta sin cambios | `test_batchsheet_serializa_sin_cambios_byte_a_byte` (hoja real de 14 MB) |

**Limitación honesta.** La equivalencia se prueba a escala pequeña (decenas de
celdas). A 491 celdas se comprueba en el banco de pruebas
(`scripts/benchmark_escritores.py`, que compara los dos paquetes entrada por
entrada al final). A 14.143 celdas **no** se comprueba contra `write_plan`:
esa ejecución tardaría horas y es exactamente la que esta fase declara
impracticable. A esa escala la garantía es de invariantes
(`update_data_dryrun_service._verificar_invariantes` +
`temp_verification_service`), no de comparación con el escritor anterior.

## 6. Diferencia conocida y aceptada

`_column_style` se mide **una vez** sobre la hoja de partida en vez de
recalcularse por celda. Es equivalente en la práctica: la moda de una columna de
7.622 filas no se mueve por escribir ~400 celdas (CJ tiene 7.473 celdas con
`s="10"` frente a 29/24/22/27 del resto). Las pruebas de equivalencia lo
verifican sobre el libro real, incluido el caso de la celda calculada ausente.

## 7. Quién lo usa

- `update_data_dryrun_service.ejecutar()` — los tres modos de ACTUALIZAR DATA.
- **No** el guardado normal de una fila: ahí sigue `write_plan`. Con una sola
  fila tocada el coste es ~1 s y cambiar el camino de escritura productivo sin
  necesidad no aporta nada. `write_plan` sigue siendo el escritor de todo
  reemplazo real.

## 8. Qué NO hace

- No añade fórmulas ni `calculatedColumnFormula`.
- No crea `calcChain.xml`, `externalLinks` ni `connections`.
- No toca celdas fuera del plan (salvo CJ/CK/CL de las filas que el plan sí
  toca, por regla ya existente).
- No usa `openpyxl.save()` ni COM, y no ejecuta macros.
- No reordena filas ni celdas, no reserializa XML y no altera estilos.
