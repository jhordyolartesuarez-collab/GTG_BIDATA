# XML_WRITER_PROTOTYPE.md

Prototipo de edición quirúrgica del XML interno del `.xlsm`, ejecutado en la Etapa 4 (2026-08-04). Responde a la pregunta que dejó abierta la Etapa 3: **si `openpyxl.save()` está rechazado (ver `docs/ROUNDTRIP_XLSM.md`), ¿es viable modificar `BD_PRODUCTOS` sustituyendo texto XML dentro del paquete ZIP, sin reconstruir el libro completo?** Respuesta corta: **SÍ, viable — clasificación APROBADO** para las operaciones probadas (UPDATE, CLEAR, edición de fila, alta de fila, lote mixto).

El **original nunca fue tocado**. Toda prueba trabajó sobre copias binarias nuevas dentro de `temp/`, nunca sobre artefactos de la Etapa 3.

## 0. Actualización (2026-08-04, mismo día): AVANCE/VIGENTE/FT.WEB migran a valor calculado — decisión confirmada e implementada

La limitación documentada originalmente en la sección 13 (inconsistencia fórmula↔caché al editar una fila, porque no existía un replicador de la fórmula legacy) quedó **resuelta por decisión explícita del usuario**, no por un hallazgo técnico nuevo: CJ (AVANCE), CK (VIGENTE) y CL (FT.WEB) migran a ser **columnas calculadas por la aplicación y almacenadas como valor de texto puro**, sin fórmula ni dependencia de caché de Excel. Regla exacta confirmada:

1. **CJ (AVANCE):** calculado por `avance_service` (31 parejas Campo/Valor + Aplicación/Recomendaciones/Observaciones/Accesorios/Medidas/Peso/Empaque, ya implementado desde la Etapa 2) — valor de texto, nunca fórmula.
2. **CK (VIGENTE):** consultado siempre contra `ZK_ORDENAMIENTO.xlsx` — valor de texto; si no se puede determinar, **la operación completa se bloquea** (no se escribe nada).
3. **CL (FT. WEB):** calculado por `ft_web_service` con la regla ya confirmada (sin condición por VIGENTE) — valor de texto.
4. Al editar o agregar un producto, la aplicación **recalcula siempre** CJ/CK/CL de esa fila; cualquier valor de CI:CL recibido del usuario se ignora/rechaza. Nº ORDEN (CI) solo se calcula para productos nuevos (máximo+1); en productos existentes se conserva sin tocar.
5. **No se implementa ningún replicador de la fórmula legacy** — decisión explícita, no una limitación técnica.
6. **Transición controlada:** solo se recalculan CJ:CL de las filas tocadas (editadas o agregadas) en esta etapa; las filas no tocadas conservan su fórmula legacy intacta hasta una migración global futura, que será una **etapa independiente, auditable y reversible** (no ejecutada aquí).
7. Sigue sin habilitarse escritura sobre el Excel original ni ningún endpoint real; todas las pruebas siguen exclusivamente sobre copias temporales.

**Cambios de implementación:** `worksheet_xml.build_formula_cell_xml` se eliminó del código (ya no hay ningún caso de uso — nunca más se escribe una fórmula nueva para CJ/CK/CL); toda escritura de estas 3 columnas usa `worksheet_xml.build_value_cell_xml` (la misma función usada para cualquier celda de texto). `_recompute_calculated_cells_for_row` (UPDATE/CLEAR) ahora también consulta VIGENTE vía `vigente_service` (antes lo dejaba intacto) y **bloquea la escritura completa** (`XmlWriterError`, antes de tocar el paquete de salida) si no puede determinarse. Las 5 pruebas del script y toda la suite pytest se reejecutaron contra este comportamiento nuevo — ver secciones 15-16 actualizadas.

## 1. Objetivo

Determinar si `BD_PRODUCTOS` puede editarse (actualizar celdas, borrar celdas, editar una fila completa, agregar una fila) modificando solo el XML de la hoja y de la tabla estructurada dentro del ZIP del `.xlsm`, preservando byte a byte todo lo demás: VBA, el botón "FILTRAR", los 6 gráficos, `customXml`, `printerSettings`, `calcChain.xml` (cuando no aplica), los vínculos externos, `sharedStrings.xml` y las demás 8 hojas.

## 2. Motivación

La Etapa 3 (`docs/ROUNDTRIP_XLSM.md`) demostró que `openpyxl.load_workbook(...).save(...)` no es seguro: pierde el botón "FILTRAR" y todo valor cacheado de fórmula (1,132,254 diferencias de celda en el libro completo). Se necesitaba una alternativa que preservara la integridad del paquete con mucho mayor fidelidad antes de considerar cualquier escritura real.

## 3. Limitaciones de `openpyxl.save()` (recordatorio, detalle completo en `docs/ROUNDTRIP_XLSM.md`)

Pérdida del objeto de dibujo del botón "FILTRAR"; pérdida sistemática de valores cacheados de fórmula (CJ/CK/CL de las 7,571 filas, indicadores de dashboard); expansión de fórmulas compartidas a texto literal por fila; reconstrucción completa de `styles.xml` (463,751 diferencias de índice de estilo); conversión de `sharedStrings` a `inlineStr`; pérdida de `calcChain.xml`, `printerSettings*.bin` y 3 componentes `customXml`.

## 4. Arquitectura del escritor XML

`openpyxl` se usa **exclusivamente como oráculo de solo lectura** (`read_only=True`): para obtener encabezados → `ColumnMap`, el máximo Nº ORDEN actual, y los índices Modelo/Sku → fila (para detectar EXISTENTE/CONFLICTIVO al agregar). **Nunca** se usa para escribir el resultado.

La escritura real ocurre por **sustitución quirúrgica de texto** dentro de `xl/worksheets/sheet1.xml` (y, solo si se agregan filas, también en `xl/tables/table1.xml` y `xl/workbook.xml`), localizando substrings exactos (`<c r="REF">...</c>`, `<row r="N">...</row>`) con expresiones regulares ancladas por referencia exacta — nunca se parsea el archivo completo con `xml.etree`/`lxml` y se vuelve a serializar entero (eso es justo lo que causó el rechazo de `openpyxl.save()`).

Componentes nuevos:

| Archivo | Responsabilidad |
|---|---|
| `backend/app/utils/xlsx_package.py` | Copia el ZIP origen al ZIP de salida, sustituyendo solo las entradas indicadas (`replacements`) y omitiendo las indicadas (`removals`); todo lo demás se copia byte a byte (`ZipFile.read()` → `ZipFile.writestr()` con el mismo `ZipInfo` de fecha/compresión). |
| `backend/app/utils/worksheet_xml.py` | Localizar/reemplazar/insertar celdas y filas dentro del texto de una hoja; construir el XML de celdas UPDATE/CLEAR/fórmula; construir filas nuevas; actualizar `<dimension>`. |
| `backend/app/utils/shared_strings.py` | Solo lectura de `sharedStrings.xml` (resolución de `t="s"` para validar `expected_old_value`); documenta por qué nunca se escribe (sección 8). |
| `backend/app/utils/table_xml.py` | Actualizar `ref`/`autoFilter` de `xl/tables/table1.xml` y el nombre definido `_xlnm._FilterDatabase` de BD_PRODUCTOS en `xl/workbook.xml`. |
| `backend/app/models/xml_write_plan.py` | `XmlWritePlan`/`CellChange`/`RowAppend`/`WriteManifest` — modelo Pydantic estricto (sección 11 del encargo), con rechazos ya a nivel de validación (columna calculada de origen USER, salida = origen, extensión inválida, modo inconsistente, plan vacío). |
| `backend/app/services/xlsm_xml_writer.py` | Orquestador: valida hash/rutas, aplica cambios, recalcula AVANCE/FT.WEB (política A) o AVANCE/VIGENTE/FT.WEB completos para filas nuevas (política B), ensambla el paquete de salida, devuelve un `WriteManifest`. |

Reutiliza sin duplicar: `column_mapping`, `editable_columns`, `validation_service`, `avance_service`, `ft_web_service`, `vigente_service`, `hybrid_service.classify_entry` (vía un objeto ligero con solo `.index_modelo`/`.index_sku`, sin necesitar un `BDProductosCache` completo), y `audit_service._build_synthetic_product`.

## 5. Resolución de BD_PRODUCTOS y tabla `data` (investigación de Fase 1, con evidencia)

- BD_PRODUCTOS se resuelve **por relación**, no por nombre de archivo asumido: `xl/workbook.xml` (`<sheet name="BD_PRODUCTOS" r:id="rId1">`) → `xl/_rels/workbook.xml.rels` (`rId1` → `worksheets/sheet1.xml`) → `xl/worksheets/sheet1.xml`. Coincide con `sheet1.xml`, pero **nunca se asume** — `resolve_bd_productos_sheet_path()` falla explícito si el nombre de hoja no aparece en `workbook.xml`.
- La tabla `data` se resuelve igual: `xl/worksheets/_rels/sheet1.xml.rels` → relación `Type=".../table"` → `xl/tables/table1.xml`.
- `sharedStrings.xml` presente: 238,669 referencias totales, 49,045 entradas `<si>` únicas (`uniqueCount` coincide exactamente).
- `<dimension ref="A1:CO7572"/>` (93 columnas lógicas, aunque CM:CN:CO nunca tienen celdas). `<sheetData>` contiene exactamente 7,572 elementos `<row>` (1 encabezado + 7,571 datos) — ninguna fila se omite, pero **las celdas sí son dispersas**: la fila 2 (primer producto) solo tiene 37 nodos `<c>` de un máximo posible de 90 — las columnas vacías para ese producto **no tienen nodo `<c>` en absoluto**. Esta es la convención de "vacío" que el escritor reproduce para celdas nuevas sin contenido.
- Sin embargo, 12,987 celdas del archivo real SÍ son autocontenidas con estilo (`<c r="CA700" s="9"/>`), sin valor — concentradas justamente en BY/CA/CC/CE (Accesorio/Medida/Peso/Empaque), donde el estilo "vacío" (`s="9"`) es distinto del estilo "lleno" (`s="10"`). Ver política de CLEAR, sección 9.
- `spans="1:90"` en la fila de encabezado y en el 97.5% de las filas de datos (7,379/7,571); un bloque final de ~192 filas (hacia el final del archivo, con `spans="1:93"`) no sigue el mismo patrón — un remanente histórico de ediciones, no introducido por este escritor.
- `xl/tables/table1.xml`: `name="data"`, `ref="A1:CL7572"` (90 columnas, A:CL — **no** incluye CM:CN:CO, coincide exactamente con la regla de negocio), `<autoFilter ref="A1:CL7572"/>` interno a la tabla (no hay `autoFilter` a nivel de hoja).
- `xl/workbook.xml` tiene 2 nombres `_xlnm._FilterDatabase` (uno para BD_PRODUCTOS, `$A$1:$CL$7572`; otro para AUX_DASHBOARD) + `Tabla1` (vínculo externo roto, ya documentado en la Etapa 1). Al agregar una fila, el escritor actualiza **solo** el de BD_PRODUCTOS (pertenece directamente a la hoja editada, no es una hoja auxiliar) — el de AUX_DASHBOARD y `Tabla1` quedan intactos, según la instrucción de no tocar hojas auxiliares en esta etapa.
- `xl/calcChain.xml` presente: 235,822 entradas. Su ausencia es benigna **solo si se eliminan también sus dos referencias** (`Override` en `[Content_Types].xml` y `Relationship` en `xl/_rels/workbook.xml.rels`); eliminar únicamente la parte rompe el paquete para Power Query — ver política corregida en sección 14.

## 6. Representación de cadenas y tipos (investigación con evidencia real)

- Texto: `t="s"` (índice a `sharedStrings.xml`) para casi todo el contenido textual original.
- Números: sin atributo `t` (implícito `"n"`), `<v>` con el literal. Confirmado: **Modelo puede ser `t="n"` incluso siendo un identificador** (35 de 7,571 filas, ej. `A2` = `241208` como `t="n"`) — la fórmula VIGENTE ya compensa esto con `TEXT(A2,"0")`.
- Fórmulas: **CK (VIGENTE) nunca usa fórmula compartida** — cada fila trae el texto completo de la fórmula (`<f>IFERROR(VLOOKUP(A2,...`). **CJ (AVANCE) y CL (FT.WEB) sí usan fórmulas compartidas**, pero no como un único grupo por columna: son **132 grupos independientes** por columna (`CJ2:CJ65` si=0, `CJ66:CJ129` si=2, ..., hasta `CJ7570` si=262), cada uno con su propia celda maestra (con el texto completo) y celdas seguidoras (solo `si`, sin texto). Esto es un hallazgo real del historial de edición del archivo, no un artefacto de esta etapa.
- Valores cacheados: `t="str"` con `<v>` para el resultado de texto de una fórmula; puede faltar `<v>` (o venir `<v/>` vacío) cuando el resultado es cadena vacía (confirmado en `CJ2`).
- Estilos: `s="10"` es, por un amplio margen, el estilo dominante de **todas** las columnas de datos (7,083–7,571 de 7,571 filas según columna, incluida CI/CJ/CK/CL al 99%+). La **última fila del archivo** (7572) usa estilos de "cierre" distintos (`49`/`50`/`42`) que **no** son representativos — confirmando exactamente la advertencia del encargo de no copiar ciegamente la última fila.

## 7. Política de tipos de celda (decisión y evidencia)

- Vacío (`None`/cadena en blanco) → celda autocontenida sin valor (`<c r="REF" s="N"/>`), replicando la convención ya presente en 12,987 celdas del archivo real.
- Entero "limpio" (sin ceros a la izquierda salvo `"0"`, sin `-0`) **y** columna no identificadora → `t` implícito numérico, `<v>` literal.
- Cualquier otro texto (incluye enteros con ceros a la izquierda, decimales, texto libre) → `t="inlineStr"`, `<is><t xml:space="preserve">...</t></is>`.
- **Modelo, Sku, CODIGO FAMILIA, CODIGO SUB-FAMILIA y ORDEN se escriben SIEMPRE como texto** (`force_text=True`), incluso si el valor parece un entero limpio — decisión deliberada para nunca arriesgar ceros iniciales/guiones/espacios en columnas de identificación, tal como pide el encargo. Esto diverge de la convención original del archivo (que sí guarda 35 Modelos como `t="n"`), pero es seguro: la fórmula VIGENTE ya tolera ambas representaciones vía `TEXT(A2,"0")`, y Excel trata el contenido "241208" como texto sin problema en comparaciones `VLOOKUP` con la conversión ya presente.
- Caracteres especiales (`&`, `<`, `>`, comillas, acentos, saltos de línea) se escapan/preservan correctamente — verificado con una prueba dedicada (`test_update_texto_con_acentos_y_caracteres_especiales`) que compara el valor exacto leído por `openpyxl` contra el original.

## 8. Estrategia sharedStrings vs. inlineStr (decisión documentada)

**Decisión: el escritor NUNCA escribe en `sharedStrings.xml`.** Toda celda de texto nueva o modificada usa `t="inlineStr"`. Motivo:

1. `sharedStrings.xml` es una tabla ÚNICA para las 9 hojas del libro (49,045 entradas, 238,669 referencias). Mutar sus contadores o reindexar mal corrompería referencias de hojas que este escritor ni siquiera valida (AUX_DASHBOARD, RESUMEN_DASH, etc.) — el radio de impacto de un error ahí es mucho mayor que el de la celda que se pretende editar.
2. `t="inlineStr"` es un tipo de celda 100% válido del estándar OOXML. Excel lo lee sin problema mezclado con `t="s"` en la misma hoja — confirmado abriendo cada salida de prueba con `openpyxl` (`read_only=True`, `data_only=True` y `data_only=False`) sin errores, y con una apertura completa (`keep_vba=True`, sin `read_only`) que también tuvo éxito (~11.6 s, ver sección 31).
3. El costo (crecimiento marginal del archivo por no reutilizar cadenas repetidas) es aceptable para el volumen de un solo administrador editando productos uno por uno o en lotes moderados — no para cargas masivas de miles de filas, donde sí valdría la pena implementar la mutación completa de `sharedStrings` (fuera de alcance de este prototipo).

Confirmado empíricamente: en las 5 pruebas ejecutadas, `sharedStrings.xml` permaneció **byte a byte idéntico** (49,045 = 49,045 entradas antes y después, en todas las pruebas).

## 9. Estrategia para CLEAR (decisión y evidencia)

**Decisión: CLEAR reemplaza la celda por un nodo autocontenido que conserva el índice de estilo actual** (`<c r="REF" s="N"/>`), eliminando únicamente `t`/`v`/`f`/`is`. Evidencia que sustenta esta elección: el archivo real ya usa exactamente este patrón 12,987 veces para representar "vacío pero con estilo" (más notablemente en BY/CA/CC/CE, donde el estilo "vacío" a veces difiere del "lleno" -- `s="9"` vs `s="10"` -- un matiz cosmético que este prototipo NO reproduce automáticamente, ver sección 21). La alternativa (eliminar el nodo `<c>` por completo) también es válida y usada por el archivo para la mayoría de columnas dispersas (Campo/Valor tardíos), pero se descartó como política general de CLEAR porque perdería el estilo sin necesidad, mientras que conservar el nodo autocontenido con estilo es estrictamente más informativo y no tiene ningún costo. Prueba dedicada: `test_clear_deja_celda_vacia_y_conserva_estilo` confirma que el índice de estilo antes y después de un CLEAR es idéntico.

## 10. Estrategia de estilos para APPEND

Se investigó la distribución real de índices de estilo por columna sobre las 7,571 filas de datos (no solo una muestra): `s="10"` domina de forma abrumadora en **todas** las columnas pobladas, incluidas CI/CJ/CK/CL. La última fila del archivo (y un bloque de ~192 filas finales) usa estilos de cierre atípicos (`49`/`50`/`42` para celdas, sin `s`/`customFormat` a nivel de fila) que **no** se usaron como plantilla, exactamente por la advertencia del encargo. Fila nueva: nivel de fila `s="10" customFormat="1" ht="25.5" customHeight="1"` (el patrón de 7,379/7,571 filas reales); cada celda con contenido usa `s="10"`; las columnas sin contenido para ese producto no llevan nodo `<c>` (misma convención de "vacío" que domina el archivo).

## 11. Estrategia para la tabla `data` (APPEND)

Al agregar N filas se actualizan quirúrgicamente, sin reserializar el árbol completo:

- `ref` de `<table>` en `xl/tables/table1.xml`: `A1:CL7572` → `A1:CL{7572+N}`.
- `<autoFilter ref="...">` dentro del mismo archivo (mismo rango que la tabla).
- `<dimension ref="...">` de `xl/worksheets/sheet1.xml`: `A1:CO7572` → `A1:CO{7572+N}`.
- Nombre definido `_xlnm._FilterDatabase` de BD_PRODUCTOS en `xl/workbook.xml`.

No se tocan `tableColumns` (agregar filas no agrega columnas) ni ninguna hoja auxiliar (AUX_DASHBOARD, RESUMEN_DASH, COMPLETITUD, DASHBOARD) — quedan **desactualizadas** respecto a la nueva fila mientras existan (ver sección 20).

## 12. Estrategia para fórmulas (histórico Etapa 4 inicial, SUPERADA — ver sección 0)

**Este apartado documenta el diseño inicial de la Etapa 4, ya reemplazado.** En su primera versión, el escritor usaba dos políticas de fórmula: preservar `<f>` en UPDATE (solo reemplazando `<v>`) y escribir fórmula completa no compartida en APPEND. Tras la decisión confirmada el mismo día (sección 0), **ninguna de las dos escribe fórmula**: tanto UPDATE/CLEAR como APPEND ahora reemplazan CJ/CK/CL por una celda de **valor de texto puro**, sin `<f>` en ningún caso, usando la misma función (`worksheet_xml.build_value_cell_xml`) para ambos flujos. Se conserva esta sección por trazabilidad histórica del prototipo, no describe el comportamiento actual.

## 13. Estrategia para valores cacheados — RESUELTA por decisión de arquitectura (2026-08-04)

**Historial:** esta sección documentaba originalmente una limitación real: al editar una fila, el escritor cacheaba AVANCE/FT.WEB con la regla PROPUESTA de 31 parejas mientras la fórmula `<f>` que quedaba en la celda seguía siendo la LEGACY (solo primer par) — una inconsistencia fórmula↔caché genuina si Excel recalculaba después.

**Resolución (decisión confirmada por el usuario, mismo día):** AVANCE, VIGENTE y FT.WEB migran a ser **columnas calculadas por la aplicación y almacenadas como valor de texto**, sin fórmula. No se implementa ningún replicador de la fórmula legacy (descartado explícitamente). Con esto, la pregunta "¿qué caché va con qué fórmula?" deja de existir para las filas tocadas: **no hay fórmula que pueda desviarse del valor almacenado**, porque no hay fórmula. Verificado con pruebas dedicadas: `openpyxl` con `data_only=True` y `data_only=False` devuelve exactamente el mismo valor para CJ/CK/CL en las 5 pruebas del script y en las pruebas pytest nuevas (`test_append_valores_calculados_son_iguales_con_y_sin_data_only`, verificación equivalente inline en Pruebas 1/3/4 del script).

**Lo que NO cambia en esta etapa:** las filas **no tocadas** (la inmensa mayoría, ~7,571 de 7,573+ tras las pruebas) conservan su fórmula legacy intacta — es una transición deliberada y controlada (regla 6 de la decisión confirmada), no un descuido. La migración global de CJ:CL para todos los productos existentes queda explícitamente fuera de alcance de esta etapa: **debe ser una etapa independiente, auditable y reversible**.

## 14. Estrategia para `calcChain.xml`

**Eliminado por completo** del paquete de salida en TODA operación, si la parte
existe en el origen — corrección del 2026-08-24, ver el recuadro justo abajo.
(Redacción original, superada por esa corrección: preservado byte a byte en
UPDATE/CLEAR, eliminado solo al agregar filas en APPEND/MIXED.)

> **Tercera corrección, del 2026-08-24 — la afirmación "nunca un error" de
> esta sección era falsa, y causó una incidencia real en producción.**
>
> El párrafo original decía: *"una entrada de `calcChain.xml` que apunta a una
> celda que ya no tiene fórmula es, en el peor caso, ignorada por Excel al
> recalcular, nunca un error"*. Es incorrecto. El 2026-08-24, un `EDIT` que
> convirtió CJ4060/CK4060/CL4060 de fórmula a valor (política ya vigente:
> "AVANCE/VIGENTE/FT.WEB migran a ser columnas calculadas por la aplicación
> misma, no por Excel") dejó esas tres referencias colgando en una
> `calcChain.xml` que el escritor NO eliminó (porque la operación no agregaba
> filas). Al abrir el libro, Microsoft Excel detectó la inconsistencia y
> reparó el archivo: *"Excel pudo abrir el archivo reparando o quitando el
> contenido que no se podía leer… Registros quitados: Fórmula de
> /xl/calcChain.xml parte"*. Ningún dato se perdió (Excel solo descarta la
> caché, no las celdas), pero el archivo quedó marcado como reparado — un
> resultado que el proyecto nunca debe producir.
>
> Detalle forense completo, causa raíz exacta (línea de código) y resolución:
> `docs/CALCCHAIN_INCIDENT_20260824.md`. Mecanismo de saneamiento y política
> corregida: `docs/CALCCHAIN_SANITIZATION.md`.
>
> **Regla vigente:** la eliminación de `calcChain.xml` ya NO depende del modo
> de la operación (`if appended_rows_xml:`). Se elimina siempre que la parte
> exista en el origen, sin condición — porque no existe en este libro una
> escritura que no pueda alterar CJ/CK/CL de las filas que toca. Además,
> `temp_verification_service.verify_temp` audita ahora la coherencia de la
> cadena de cálculo (`app/utils/calc_chain.py`) antes de aprobar cualquier
> temporal: una cadena con entradas apuntando a celdas sin fórmula produce
> `TEMP_VERIFICATION_FAILED`, nunca se reemplaza el destino con ella.

> **Corrección del 2026-08-19 — la afirmación original de esta sección era incompleta y causó una incidencia en producción.**
>
> Esta sección decía que "su ausencia total es benigna", respaldándose en el hallazgo de la Etapa 3. Ese hallazgo venía de `openpyxl.save()`, que al perder `calcChain.xml` **también reescribe** `[Content_Types].xml` y los `.rels`, de modo que nunca dejaba referencias colgantes. El escritor quirúrgico no reescribe esas partes: eliminaba solo la entrada del ZIP y dejaba intactas sus dos referencias:
>
> 1. `<Override PartName="/xl/calcChain.xml"/>` en `[Content_Types].xml`;
> 2. `<Relationship Id="rId7" Type=".../calcChain" Target="calcChain.xml"/>` en `xl/_rels/workbook.xml.rels`.
>
> Excel tolera ese paquete y lo abre sin avisar. **Power Query no**: rechaza el libro entero antes de poder elegir hoja, con `[DataFormat.Error] No se puede reconocer la entrada como documento de Excel válido. Detalles: Binary`. El defecto quedó latente 12 días (los paquetes de origen ya no traían `calcChain.xml`, así que no había nada que eliminar) y se disparó el 2026-08-19, cuando un guardado manual con Excel reintrodujo la parte y la siguiente alta por GTG.BIDATA la eliminó dejando las referencias.
>
> Confirmado a mano contra dos sondas idénticas salvo por esas dos referencias: la sonda con referencias colgantes reproduce el error; la sonda sin ellas abre correctamente en Power Query.
>
> **Regla vigente, general y no específica de `calcChain.xml`:** tras aplicar `replacements` y `removals`, ningún `Override` ni relación interna puede apuntar fuera del conjunto final de partes. Se implementa una sola vez, en `app/utils/xlsx_package.build_package_with_replacements()`, que además elimina en cascada el `.rels` propio de cada parte eliminada, sanea las referencias colgantes que ya vinieran del origen, y **falla en vez de publicar** si el resultado quedara incoherente. Regresión cubierta por `backend/tests/test_xlsx_package.py` y por `test_append_no_deja_referencias_colgantes_ni_toca_el_vba`.

> **Segunda corrección del 2026-08-19 — la FORMA textual importa tanto como la coherencia.**
>
> La primera corrección quitaba los nodos colgantes reserializando la parte con `ElementTree`. El resultado era XML válido, coherente y aceptado tanto por `ElementTree` como por `System.IO.Packaging`… pero con la raíz movida a un prefijo:
>
> ```xml
> <ns0:Types xmlns:ns0="http://schemas.openxmlformats.org/package/2006/content-types">
> ```
>
> en vez de `<Types xmlns="…content-types">`. Power Query rechaza esa forma con `DataFormat.Error: No se encuentra la etiqueta Types requerida. línea 2, posición 2`, que es exactamente donde empieza `<ns0:` tras el `\r\n` de la declaración.
>
> Causa: `ET.register_namespace(prefix, uri)` **borra cualquier mapeo que ya use ese prefijo** (`if k == uri or v == prefix: del _namespace_map[k]`). Registrar `""` para los dos namespaces OPC dejaba solo el último; el otro caía en `ns0`. Por eso `workbook.xml.rels` salió bien y `[Content_Types].xml` no.
>
> **Regla vigente:** las partes OPC se editan **cortando bytes**, nunca reserializando. `_quitar_nodos()` recorta el tramo exacto de cada `<Override>` / `<Relationship>` que sobra y deja intacto todo lo demás — declaración, saltos de línea, raíz, namespace por defecto, orden y comillas de los atributos. `_quitar_prefijo_opc()` repara además un origen que ya venga prefijado, traduciendo el prefijo y verificando que el árbol no cambia. `incompatibilidades_de_forma()` comprueba la forma **sobre los bytes** y `build_package_with_replacements()` no publica si falla.
>
> **No basta con que el XML sea válido para ElementTree o para `System.IO.Packaging`: debe ser aceptado por Power Query.** Las pruebas correspondientes son textuales, no sobre el árbol: raíz `<Types`, `xmlns` por defecto, ausencia de `ns0:`, raíz `<Relationships`, recorte quirúrgico byte a byte y VBA intacto.
>
> El XLSM productivo quedó con `<ns0:Types>` tras la operación `4a48b51837904a57b10023e129ce1936`. Se corrigió con `scripts/reparar_referencias_opc.py --reponer-forma` (operación `97740028f7ef4b6c89191b338578915e`, 2026-08-19 17:48), que repone los bytes originales de Excel de `[Content_Types].xml` desde un respaldo con forma aceptable y no toca ninguna otra parte.
>
> **Incidente cerrado.** Cronología completa, hashes, sondas, operaciones productivas y verificación final en [`INCIDENTE_POWER_QUERY_20260819.md`](INCIDENTE_POWER_QUERY_20260819.md).

## 15. Pruebas ejecutadas

Ver secciones 7-11 del reporte final para el detalle completo de las 5 pruebas (`scripts/test_xlsm_xml_writer.py`, reejecutadas contra el comportamiento de valor calculado) y la sección de pruebas automatizadas para el detalle de la suite pytest (incluye 3 pruebas nuevas específicas de esta migración: recálculo de VIGENTE como valor con valor idéntico si el Modelo no cambia, bloqueo si VIGENTE no se determina al editar, e igualdad `data_only=True`/`False` en un alta).

## 16. Resultados

Las 5 pruebas (UPDATE, CLEAR, edición de fila, alta de producto, lote mixto) clasificaron **PASS** tras la migración a valor calculado, sin diferencias CRITICAL. CJ/CK/CL de las filas tocadas ya no tienen `<f>` en ningún caso (verificado). Detalle completo en el reporte final.

## 17. Diferencias del paquete

En las 5 pruebas, los únicos componentes ZIP modificados fueron `xl/worksheets/sheet1.xml` (siempre) y, solo en las pruebas con altas, `xl/tables/table1.xml`, `xl/workbook.xml` y la eliminación de `xl/calcChain.xml`. Cero componentes eliminados fuera de `calcChain.xml` en esos casos; cero componentes nuevos no esperados.

## 18. Integridad VBA

`xl/vbaProject.bin` **byte a byte idéntico** (mismo SHA-256) en las 5 pruebas — confirmado por comparación binaria y, adicionalmente, por reinspección completa con `oletools` (`olevba -c`) sobre la salida de la Prueba 4, que decompiló correctamente los 10 módulos, incluida `FiltrarMasivoExacto`.

## 19. Integridad del botón

`xl/drawings/drawing1.xml` (el botón "FILTRAR" ligado a `FiltrarMasivoExacto`) **byte a byte idéntico** en las 5 pruebas — nunca se toca porque el escritor nunca modifica `xl/worksheets/sheet3.xml` (FILTRO_PK) ni sus relaciones.

## 20. Riesgos

- **Filas no tocadas quedan en estado "legacy" (fórmula) mientras las tocadas quedan en estado "valor calculado"** — es la transición deliberada de la regla 6 de la decisión confirmada, no un defecto, pero significa que el archivo queda en un estado MIXTO durante toda esta etapa: dos representaciones distintas de CJ/CK/CL conviven en el mismo libro hasta la migración global futura (etapa independiente, todavía no planificada en detalle).
- **Hojas auxiliares desactualizadas tras un APPEND**: AUX_DASHBOARD, RESUMEN_DASH, COMPLETITUD y DASHBOARD no reflejarán la fila nueva hasta que un humano las recalcule/edite en Excel o hasta que se migren a la aplicación (Fase futura, ya prevista en `docs/ARQUITECTURA_PROPUESTA.md`). No se actualizan automáticamente en este prototipo, según instrucción explícita.
- **Estilo "vacío" no replicado para BY/CA/CC/CE**: CLEAR conserva el estilo ACTUAL de la celda, no el estilo "vacío" específico (`s="9"`) que el archivo real usa a veces para esas 4 columnas — diferencia cosmética, no de datos.
- **`_xlnm._FilterDatabase` de AUX_DASHBOARD queda desactualizado** si se agrega una fila a BD_PRODUCTOS (nunca se tocó, es de otra hoja) — riesgo bajo, ya existía un desfase similar documentado en la Etapa 1 (rango fijo de COMPLETITUD).
- **Estado global de `vigente_service`**: cada fila tocada (editada o agregada) ahora consulta VIGENTE, lo que fuerza una recarga del caché GLOBAL de `vigente_service` y su invalidación inmediata (`_consultar_vigente_aislado`) en cada llamada. Es seguro para este script/pruebas (proceso corto, siempre se invalida al terminar), pero sería un riesgo de concurrencia real si este escritor se conectara a un servidor en vivo que atendiera múltiples solicitudes simultáneas — no resuelto aquí, coherente con que "manejo de concurrencia" ya está documentado como pendiente en `docs/ARQUITECTURA_PROPUESTA.md` sección 12. Con la nueva regla, este riesgo es más frecuente que antes (antes solo aplicaba a altas; ahora aplica a cada edición de fila también).
- **Costo de recálculo por fila editada**: cada UPDATE/CLEAR que toca una fila ahora dispara una carga de ZK (antes solo las altas lo hacían) — impacto de rendimiento medido en la sección de métricas del reporte.

## 21. Clasificación final

**APROBADO** para las 5 operaciones probadas (UPDATE de celda, CLEAR de celda, edición de fila con Campo/Valor, alta de producto con extensión de tabla, lote mixto con bloqueos), con AVANCE/VIGENTE/FT.WEB ya migrados a valor calculado (sin fórmula) para las filas tocadas, según decisión confirmada por el usuario.

## 22. Recomendación sobre escritura real

Esta estrategia (edición quirúrgica de XML, con CJ/CK/CL de filas tocadas como valor calculado) es **significativamente más segura** que `openpyxl.save()` y ya no tiene la tensión fórmula↔caché documentada originalmente. Sigue siendo un **prototipo, no conectado a ningún endpoint**: falta diseñar el manejo de concurrencia (uso del caché global de `vigente_service`) y planificar la migración global de CJ:CL como etapa independiente antes de considerar escritura real de producción.

## 23. Validación manual pendiente

1. Abrir cualquiera de las salidas de prueba conservadas en `temp/` (`--keep-files`) en Microsoft Excel real (no en esta sesión).
2. Confirmar ausencia de mensaje de reparación al abrir.
3. Confirmar que el botón "FILTRAR" sigue funcionando (ejecuta `FiltrarMasivoExacto`).
4. Confirmar visualmente los 6 gráficos de DASHBOARD.
5. Confirmar los valores de CJ/CK/CL de las filas tocadas (deben verse como texto plano, sin fórmula visible en la barra de fórmulas de Excel).
6. Forzar un recálculo completo (`Ctrl+Alt+F9`) en la salida de la Prueba 3 (edición de fila) y confirmar que **CJ/CK/CL de la fila tocada NO cambian** (no dependen de fórmula) mientras que las filas NO tocadas sí podrían recalcular su fórmula legacy sin problema.
7. Abrir el editor VBA (`Alt+F11`) y confirmar visualmente los 10 módulos.
8. **No guardar ninguna de estas copias de prueba sobre el archivo original bajo ninguna circunstancia.**

## 24. Próximo paso recomendado

Ver sección 44 del reporte final de esta etapa.

## 25. Relación con la arquitectura objetivo final (confirmada 2026-08-04, NO ejecutada)

El usuario confirmó la meta final del proyecto: el Excel conservará **exclusivamente BD_PRODUCTOS**, con las otras 8 hojas (Hoja1, FILTRO_PK, LOG_GESTION, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, INSTRUCCIONES_DASH, COMPLETITUD) eliminadas en una **migración final independiente**, solo después de que exista una prueba de equivalencia por hoja. Detalle completo en `docs/ARQUITECTURA_PROPUESTA.md` sección 21 y `docs/PLAN_PRUEBAS.md` secciones 27-28.

Este prototipo es la base técnica directa de esa migración futura: `xlsx_package.py` (copiar el ZIP sustituyendo/omitiendo entradas concretas) es exactamente el mecanismo que se necesitará para producir un `.xlsm` con solo una hoja, y `worksheet_xml.py`/`table_xml.py` ya resuelven la parte de "editar BD_PRODUCTOS sin tocar el resto". Lo que falta para esa migración (no construido aquí): eliminar entradas de hoja completas (`xl/worksheets/sheetN.xml` + sus relaciones), depurar `xl/workbook.xml` (lista de hojas, nombres definidos huérfanos), decidir si el proyecto VBA sigue siendo necesario, y decidir qué hacer con `xl/calcChain.xml`/`externalLinks` cuando ya no haya fórmulas entre hojas. **Nada de esto se ejecuta en esta etapa** — se documenta aquí únicamente para que la próxima sesión no tenga que redescubrir la relación entre este prototipo y la migración final.

## 15. Fórmulas compartidas: el escritor debe reparar el grupo al destruir su maestra (2026-08-07)

Defecto real detectado en el archivo **productivo**, no en una fixture.

Una fórmula compartida se reparte entre una celda **maestra**, que lleva el texto de la
fórmula más `ref` (el rango que cubre) y `si` (el índice del grupo), y N celdas
**seguidoras**, que solo llevan `<f t="shared" si="N"/>` y toman el texto de la maestra:

```xml
<c r="CJ2" t="str"><f t="shared" ref="CJ2:CJ65" si="0">IF(TRIM(K2)="",...)</f><v/></c>
<c r="CJ5" s="10" t="str"><f t="shared" si="0"/><v xml:space="preserve">Falta medidas, </v></c>
```

`_recompute_calculated_cells_for_row` reescribe CJ/CK/CL de cada fila tocada como valor puro
(sección 0: decisión confirmada de que esas columnas dejan de ser fórmula). Las filas tocadas
por el primer commit productivo fueron la 2, 3 y 4 — y **CJ2/CL2 eran las maestras** de
`CJ2:CJ65` y `CL2:CL65`. Al reemplazarlas, 122 celdas seguidoras quedaron apuntando a una
fórmula inexistente, y **Excel pide reparar el libro al abrirlo**: «Registros quitados:
Fórmula compartida de /xl/worksheets/sheet1.xml».

**Prevención.** `_set_cell_global` comprueba, antes de reemplazar una celda existente, si su
`<f>` es maestra de un grupo (`t="shared"` **con** `ref`). Si lo es, disuelve el grupo:
`_dissolve_shared_group` deja cada seguidora como celda autocontenida con **su valor cacheado
actual**, sin fórmula. Ningún valor visible cambia.

Se descartó la alternativa de promover una seguidora a maestra: exigiría traducir las
referencias relativas de la fórmula a otra fila (`K2` → `K5`), un traductor nuevo cuyo error
sería silencioso sobre 7.571 filas. Materializar el valor, en cambio, es exactamente la
dirección ya confirmada para CJ/CK/CL; lo único que se adelanta es el momento en que esas
filas dejan de llevar la fórmula legacy.

**Curación.** `find_orphan_shared_groups` / `heal_orphan_shared_formulas` reparan los grupos
que un guardado anterior ya dejó rotos. Es una operación **aparte y explícita**, porque toca
celdas que el usuario no pidió cambiar.

**Defecto latente encontrado al implementar lo anterior.** `worksheet_xml.parse_cell_raw`
buscaba `<v>(.*?)</v>` con un patrón literal, así que **no leía un `<v>` con atributos**. El
archivo real usa `<v xml:space="preserve">` cuando el valor cacheado tiene espacios
significativos, de modo que esas celdas se leían como **vacías**. Se detectó porque el primer
saneo perdió 26 valores. Corregido a `<v[^>]*>(.*?)</v>`; `<v/>` sigue dando `None`, que es lo
correcto. Afectaba a toda lectura del escritor, incluida `_build_product_from_row_cells`, que
reconstruye el producto para recalcular AVANCE/FT.WEB.

Cubierto por `backend/tests/test_shared_formula_groups.py` (8) y 3 pruebas nuevas en
`test_worksheet_xml.py`.

---

## Escritura masiva: la pasada lineal de la migración global (2026-08-24)

`worksheet_xml.find_cell_span` busca la celda en **todo** el texto de la hoja.
Es lo correcto para editar una fila: los `r=` son únicos, no hay que mantener
un índice y el costo de un barrido de 14 MB es irrelevante cuando se hace unas
pocas veces.

Aplicado a las 7.622 filas × ~90 columnas de la migración global, eso serían
**~686.000 barridos de 14 MB** — cientos de gigabytes de escaneo. El
prototipo no está mal: está dimensionado para otro problema.

`global_calculated_columns_migration_service` usa el patrón complementario:

```python
_ROW_RE  = re.compile(r"<row\b[^>]*?(?:/>|>.*?</row>)", re.DOTALL)
_CELL_RE = re.compile(r"<c\b[^>]*?(?:/>|>.*?</c>)",   re.DOTALL)
```

Una pasada con `finditer` sobre los bloques `<row>`; dentro de cada bloque,
otra sobre sus `<c>`. Las celdas se buscan **solo dentro de su propia fila**.
La salida se arma concatenando tramos: `[prefijo] + Σ(fila nueva) + [sufijo]`,
sin volver a recorrer nada. Medido sobre el libro real: auditoría completa en
9,6 s, escritura + ensamblado + verificación exhaustiva en 66 s.

Las celdas individuales se siguen construyendo con
`worksheet_xml.build_value_cell_xml` y se insertan con
`replace_or_insert_cell_in_row` — la política de tipos, de estilos y de orden de
columnas es exactamente la misma, no una segunda implementación.

### Un patrón que cruza celdas autocontenidas

Defecto real cometido al escribir el inventario de fórmulas de la migración, y
detectado por su propia prueba:

```python
# MAL: salta de <c …> al siguiente <f, atravesando celdas sin </c>
_ANY_F_RE = re.compile(r'<c\b([^>]*?)>(?:(?!</c>).)*?<f\b', re.DOTALL)
```

Una celda vacía es `<c r="CJ9" s="10"/>`: **no tiene `</c>`** que detenga el
avance. Con CJ9 vacía y una fórmula en CK9, el patrón la atribuía a CJ. Sobre
el libro real daba CJ 7.500 / CK 5 en la fixture de prueba en vez de CJ 5 /
CK 7 — y en el productivo pasó desapercibido solo porque las celdas CJ vacías
no tienen una fórmula en CK justo al lado.

La forma correcta es recorrer **celda por celda** con un patrón que distinga
las dos formas (`/>` o `>…</c>`) y buscar `<f` dentro de cada una. Es el mismo
tropiezo que ya documentaba `calc_chain.iter_cells`; conviene tratarlo como una
regla del proyecto, no como una anécdota: **cualquier expresión que asuma que
una celda termina en `</c>` está mal**.

## Sucesor por lote (2026-08-27)

Este prototipo (`write_plan`) nació para ediciones manuales de pocas celdas y
sigue siendo el escritor de **todo reemplazo productivo real**. Su estrategia
—aplicar cada celda contra el texto completo de la hoja— es correcta pero
cuesta ~0,73 s por fila tocada sobre el libro real, así que un lote de cientos
de filas se vuelve impracticable.

Para eso existe `write_plan_batch`, en el mismo módulo: mismo modelo de
entrada, mismas reglas, mismas garantías del paquete, pero cargando la hoja una
vez, aplicando las ediciones sobre el texto local de cada fila y serializando
una sola vez (0,063 s por fila, **11,5×**). Los dos escritores producen paquetes
byte a byte idénticos entrada por entrada; está probado en
`backend/tests/test_xlsm_xml_writer_batch.py`.

`write_plan` se conserva intacto a propósito: es el oráculo de esas pruebas de
equivalencia y la medición «antes» del informe de rendimiento.

Detalle: `docs/UPDATE_DATA_BATCH_XML_WRITER.md` ·
`docs/UPDATE_DATA_PERFORMANCE.md`.
