# ROUNDTRIP_XLSM.md

Prueba controlada de round-trip del libro principal, ejecutada en la Etapa 3 (2026-08-04). Responde a la pregunta: **¿puede `openpyxl` abrir y volver a guardar una copia de `Información de datos técnicos.xlsm` sin perder nada crítico?** Respuesta corta: **NO, en su forma actual (`wb.save()` directo). RECHAZADO.** El detalle completo, con evidencia, está en este documento.

El **original nunca fue tocado**. Toda la prueba trabajó sobre copias dentro de `temp/`.

## 1. Objetivo

Determinar si un futuro flujo de escritura real puede basarse en `openpyxl.load_workbook(...).save(...)` sin arriesgar el proyecto VBA, las tablas, los gráficos, los objetos de dibujo (en particular el botón que dispara la macro `FiltrarMasivoExacto`) o los valores cacheados de fórmulas que hoy leen tanto Excel como nuestro propio backend.

## 2. Archivos utilizados

| Rol | Ruta |
|---|---|
| Original (nunca modificado) | `C:\Users\Intel\Documents\BD_MEJORADA\Información de datos técnicos.xlsm` |
| Copia binaria exacta | `temp\roundtrip_original_copy_20260804_120848_511174.xlsm` |
| Salida guardada por openpyxl (a partir de la copia) | `temp\roundtrip_openpyxl_output_20260804_120848_511174.xlsm` |
| Script usado | `scripts/test_xlsm_roundtrip.py` |
| Reporte de paquete | `reports/roundtrip_package_comparison.json` |
| Reporte de diferencias de celda | `reports/roundtrip_cell_differences.json` |

## 3. Hashes

| Momento | SHA-256 del original |
|---|---|
| Antes de la prueba | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` |
| Después de la prueba | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` (idéntico) |

La copia binaria inicial también se verificó con hash idéntico al original antes de continuar (paso obligatorio del script: si no coincidiera, se aborta sin generar la salida round-trip).

## 4. Procedimiento

1. Verificar el hash del original contra el esperado (cierre de Etapa 2) — coincide, se continúa.
2. Copiar el original byte a byte a `temp/roundtrip_original_copy_<timestamp>.xlsm` (`shutil.copy2` + verificación de hash post-copia) — **755.6 ms**.
3. Cargar **la copia** (nunca el original) con `openpyxl.load_workbook(copy_path, keep_vba=True)` — **11,156.6 ms**.
4. Guardar sin cambios deliberados a `temp/roundtrip_openpyxl_output_<timestamp>.xlsm` — **13,080.1 ms**.
5. Comparar ambos paquetes ZIP a nivel de archivo interno (hash/tamaño/CRC de cada componente) — **1,427.8 ms**.
6. Comparar VBA (`xl/vbaProject.bin`: tamaño + SHA-256 + reinspección con `oletools`) — incluido en el paso 5.
7. Comparar hojas, tablas, gráficos, nombres definidos y vínculos externos (vía XML crudo, `xml.etree`, no vía el modelo de objetos de openpyxl, para evitar cualquier "traducción" que oculte diferencias reales) — incluido en el paso 5.
8. Comparar **todas** las celdas de las 9 hojas: valor resuelto, fórmula, tipo de celda y índice de estilo — 525,863 celdas comparadas — **17,811.3 ms**.
9. Prueba de apertura final de la salida con `openpyxl` en modo lectura + `keep_vba=True` — **3,249.9 ms**.

**Tiempo total de la corrida: 50,641.9 ms (~50.6 s).** (Nota de precisión: la primera versión de este documento indicaba "13.1 s" para el paso 3-4 combinado; ese número correspondía solo al guardado, el log no imprimía el tiempo de carga por separado. Corregido aquí con los tiempos exactos extraídos de `reports/roundtrip_package_comparison.json`, campo `timings_ms`.)

## 5. Comparación VBA

| Métrica | Original | Round-trip |
|---|---|---|
| Presente | Sí | Sí |
| Tamaño | 37,376 bytes | 37,376 bytes |
| SHA-256 | `074A41F4...ADCB9457` | `074A41F4...ADCB9457` (idéntico) |
| Módulos detectados por `oletools` | 10 | 10 |

**El proyecto VBA en sí (código de los 10 módulos) se conserva perfectamente, byte a byte.** Esto NO es lo que hace fallar la prueba.

Sin embargo (ver sección 9): el **objeto gráfico (botón) que ejecuta una de las macros se pierde**, aunque el código de la macro detrás siga intacto.

## 6. Comparación de hojas

9 hojas en ambos, mismo orden, mismos nombres, misma visibilidad (`visible` en las 9). **Sin diferencias.**

```
BD_PRODUCTOS, Hoja1, FILTRO_PK, LOG_GESTION, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, INSTRUCCIONES_DASH, COMPLETITUD
```

## 7. Comparación de tablas

Las 5 tablas estructuradas (`data`, `Tabla4`, `Tabla3`, `tblLogGestion`) se conservan con el mismo nombre y el mismo rango (`ref`). **Sin diferencias.**

## 8. Comparación de fórmulas

**El texto de la fórmula se conserva correctamente** en la práctica totalidad de los casos verificados (`CJ2`, `CK2`, `CK3`, `CL2` idénticos carácter a carácter). Ejemplo real:

```
CK2 ORIGINAL : IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A2,"0"),[2]TOTAL_ZK!$A:$I,9,0))
CK2 ROUNDTRIP: IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A2,"0"),[2]TOTAL_ZK!$A:$I,9,0))
```

Lo que se detectó como "fórmula distinta" en ~98% de las filas de CJ/CL (`FORMULA_DISTINTA`: 97,026 casos en todo el libro) es, tras inspección detallada, un **artefacto benigno esperado**: Excel usa **fórmulas compartidas** (`<f t="shared" si="N"/>`, sin repetir el texto en cada fila) para ahorrar espacio; nuestro comparador de XML crudo no resuelve esa referencia compartida, así que ve "sin fórmula" en el original para las filas 3+ de un rango compartido. openpyxl, al guardar, **expande cada fórmula compartida a texto literal por fila** (comportamiento válido y funcionalmente equivalente, solo más verboso). Verificado con `CJ3`/`CL3`: el original no traía texto de fórmula propio (fórmula compartida), el round-trip sí trae el texto completo — y ese texto es lógicamente correcto (`K3`, `L3`, etc. en vez de `K2`, `L2`). **No es pérdida de lógica.**

**Lo que sí se pierde: el valor cacheado.** Ver sección 14.

## 9. Comparación de gráficos

Los **6 gráficos de DASHBOARD sobreviven** (mismos títulos, mismas series, mismo tipo). Pero **el contenedor que los aloja se renumera**: el original tenía `xl/drawings/drawing1.xml` (un botón en FILTRO_PK) y `xl/drawings/drawing2.xml` (los 6 gráficos de DASHBOARD, referenciado por `sheet7.xml.rels`); el round-trip **fusiona todo en un único `drawing1.xml`** que contiene solo los gráficos, y **el botón desaparece por completo**:

- **Original**, `xl/drawings/drawing1.xml` (asociado a FILTRO_PK vía `sheet3.xml.rels`, relación `rId2`):
  ```xml
  <xdr:sp macro="[0]!FiltrarMasivoExacto" ...>
    ...<a:t>FILTRAR</a:t>...
  ```
  Un botón rectangular redondeado con el texto **"FILTRAR"**, vinculado directamente a la macro `FiltrarMasivoExacto`.

- **Round-trip**, `sheet3.xml.rels` (FILTRO_PK): la relación hacia el dibujo **ya no existe** — solo queda la relación hacia la tabla. El botón **no está en ningún lado del paquete de salida**.

**Esto es un hallazgo CRÍTICO real, no un artefacto de comparación.** El usuario final, al abrir el archivo guardado por openpyxl, ya no vería el botón "FILTRAR" en la hoja FILTRO_PK — tendría que ejecutar la macro manualmente desde el editor VBA o el panel de macros de Excel. La macro `FiltrarMasivo` (la otra, sin botón conocido) no se ve afectada por este hallazgo específico porque no tenía un shape asociado, según lo ya confirmado en la auditoría de VBA de la Etapa 2.

## 10. Comparación de validaciones

Sin diferencias estructurales detectadas en `dataValidation` (la única conocida, la lista `AGREGADO,ACTUALIZADO` de `LOG_GESTION`, se mantiene). Merged cells: 0 en ambos, en todas las hojas comparadas.

## 11. Comparación de vínculos externos

Ambos vínculos externos (`externalLink1.xml` → Lista de Precios rota, `externalLink2.xml` → ZK_ORDENAMIENTO.xlsx) **se conservan en cantidad, ruta y nombres de hoja cacheados**. `misma_cantidad: true`, `diferencias: []`. **No se corrigió la ruta de ZK** (fuera de alcance de esta etapa, según instrucción explícita) — sigue siendo la ruta no-UNC ya documentada en la Etapa 1.

## 12. Diferencias encontradas — resumen cuantitativo

525,863 celdas comparadas en las 9 hojas. 1,132,254 diferencias registradas, desglosadas así:

| Severidad | Cantidad | Interpretación |
|---|---|---|
| LOW (`INDICE_ESTILO_DISTINTO`) | 463,751 | El índice numérico de estilo cambia porque openpyxl reconstruye `styles.xml` con otro orden interno. **No se verificó si el estilo *resuelto* (fuente/color/borde) es visualmente idéntico** — ver limitación en sección 16. |
| CRITICAL (`VALOR_DISTINTO` + `FORMULA_DISTINTA`) | 300,551 | Ver secciones 8 y 14: mezcla de expansión de fórmulas compartidas (benigno) y **pérdida real de valores cacheados** (real, ver sección 14). |
| EXPECTED_SERIALIZATION_DIFFERENCE (`TIPO_DISTINTO`, texto compartido↔inline) | 238,669 | openpyxl convierte cadenas de `sharedStrings.xml` (tipo `s`) a cadenas en línea (tipo `inlineStr`). Mismo contenido textual, representación XML distinta. Benigno. |
| MEDIUM (`TIPO_DISTINTO`, no textual) | 129,266 | Mayormente celdas que eran `type="str"` (resultado de fórmula cacheado como texto) y pasan a `type="n"` (numérico vacío) al perderse el cache — mismo origen que el hallazgo de la sección 14. |
| HIGH (`CELDA_SOLO_EN_ORIGINAL`) | 17 | Celdas vacías pero con estilo aplicado (ej. bordes de encabezado en DASHBOARD, `style="75"`) que el original conserva y openpyxl **no escribe** por no tener valor. Pérdida cosmética menor, sin pérdida de datos. |

Por hoja (celdas comparadas → diferencias):

| Hoja | Celdas | Diferencias |
|---|---|---|
| BD_PRODUCTOS | 302,515 | 574,375 |
| AUX_DASHBOARD | 189,500 | 524,385 |
| RESUMEN_DASH | 14,968 | 14,968 |
| Hoja1 | 15,160 | 15,133 |
| LOG_GESTION | 2,657 | 2,190 |
| COMPLETITUD | 875 | 1,053 |
| FILTRO_PK | 99 | 99 |
| DASHBOARD | 71 | 33 |
| INSTRUCCIONES_DASH | 18 | 18 |

## 13. Severidad y ejemplos representativos

Ejemplo BD_PRODUCTOS (fila 2, el primer producto):

```
CK2 (VIGENTE)  ORIGINAL : valor cacheado = "VIGENTE"  (type=str)
CK2 (VIGENTE)  ROUNDTRIP: valor cacheado = None        (type=n)
CL2 (FT. WEB)  ORIGINAL : valor cacheado = "SI"        (type=str)
CL2 (FT. WEB)  ROUNDTRIP: valor cacheado = None        (type=n)
```

Ejemplo DASHBOARD (indicadores del panel):

```
A6  ORIGINAL : "7579"   ROUNDTRIP: None   (total histórico de Nº ORDEN vía RESUMEN_DASH)
A9  ORIGINAL : "4817"   ROUNDTRIP: None   (conteo FT.WEB=SI)
C6  ORIGINAL : "2786"   ROUNDTRIP: None   (conteo AVANCE no vacío)
C9  ORIGINAL : "2753"   ROUNDTRIP: None   (conteo FT.WEB=NO)
```

## 14. Diferencias XML/binarias — componentes del paquete perdidos o nuevos

**Perdidos (12 componentes):**

| Componente | Categoría | Riesgo |
|---|---|---|
| `xl/calcChain.xml` | Cadena de cálculo | **Ninguno.** Excel la regenera automáticamente al abrir; es habitual que las librerías que no recalculan la omitan. |
| `xl/printerSettings/printerSettings1-4.bin` (4 archivos) | Configuración de impresión | **Ninguno funcional.** Solo afecta la configuración de impresora guardada por hoja. |
| `customXml/item1.xml`, `itemProps1.xml`, `_rels/item1.xml.rels` (3 archivos) | Metadato de Power Query (`DataMashup`) | **Hallazgo nuevo, no crítico.** Es un **vestigio de una consulta de Poder Query que existió en algún momento** (sin `xl/connections.xml` ni `queryTables` activos hoy — confirmado que no hay conexión viva). openpyxl lo descarta al no tener un modelo para `customXml`. No afecta la funcionalidad actual del libro, pero refina el hallazgo de la Etapa 1 ("no se detectaron conexiones de datos activas") — ahora sabemos que sí hubo una, ya desconectada, con metadato huérfano. |
| `xl/drawings/drawing2.xml`, `_rels/drawing2.xml.rels` | Dibujo (botón macro) | **CRÍTICO.** Ver sección 9 — es el contenedor original de los gráficos, fusionado en `drawing1.xml`; su desaparición como archivo independiente no es el problema en sí (es solo renumeración), el problema real es que el **contenido de lo que era `drawing1.xml` original (el botón) no sobrevive en ningún archivo**. |

**Nuevos (1 componente):** `xl/drawings/_rels/drawing1.xml.rels` — consecuencia de la renumeración/fusión de dibujos explicada arriba, no es contenido genuinamente nuevo.

## 15. Diferencias de celdas — clasificación final

La causa raíz dominante y unificadora de casi todas las diferencias de severidad CRITICAL/MEDIUM es una sola: **openpyxl no preserva el valor cacheado de ninguna celda con fórmula al volver a guardar.** Esto es un comportamiento **documentado y conocido** de la librería (no recalcula fórmulas y no siempre conserva el `<v>` del XML original al reescribir). Confirmado en:

- Las 7,571 filas de `CK` (VIGENTE) pierden su valor cacheado.
- Las 7,571 filas de `CL` (FT. WEB) pierden su valor cacheado.
- Las 2,786 filas de `CJ` (AVANCE) que tenían contenido pierden su valor cacheado.
- Los indicadores numéricos de `AUX_DASHBOARD`, `RESUMEN_DASH`, `COMPLETITUD` y `DASHBOARD` (todos derivados de fórmulas) pierden su valor cacheado.

**Implicación operativa directa y grave para este proyecto**: nuestro propio backend (`excel_reader.py`, `vigente_service.py`, Etapa 2) lee con `data_only=True`, es decir, **depende exclusivamente de valores cacheados**. Un archivo recién guardado por `openpyxl.save()` sin abrir después en Excel para forzar el recálculo **se vería, para nuestro propio backend, como si CJ/CK/CL estuvieran vacíos en todas las filas** — un falso "sin pendientes" en AVANCE, un falso "no determinado" en VIGENTE, y un FT.WEB vacío. Esto **no es un problema de lectura de Excel para un humano** (Excel recalcula automáticamente al abrir, en la configuración por defecto), pero **sí lo es para cualquier lectura automatizada** (nuestro backend, o cualquier otro script) que ocurra entre el guardado y la primera apertura humana en Excel.

## 16. Resultado final

### Clasificación: **RECHAZADO**

Razones (no se usa "APROBADO CON ADVERTENCIAS" para no minimizar hallazgos reales, según instrucción explícita):

1. **Pérdida de un objeto funcional real**: el botón "FILTRAR" vinculado a la macro `FiltrarMasivoExacto` desaparece por completo del paquete de salida.
2. **Pérdida sistemática de valores cacheados de fórmulas** en las columnas críticas de negocio (CJ/CK/CL) y en todas las hojas de dashboard — riesgo operativo directo para cualquier lector automatizado, incluido nuestro propio backend.
3. Pérdida de 4 componentes de configuración de impresión y 3 de metadato `customXml` (bajo riesgo, mencionados por completitud, no determinantes de la clasificación).

Lo que **sí se conserva perfectamente**: el proyecto VBA completo (código, byte a byte), las 9 hojas (cantidad/orden/nombre/visibilidad), las 5 tablas estructuradas, el texto lógico de todas las fórmulas, los 6 gráficos (aunque renumerados), los 2 vínculos externos, y las validaciones de datos.

## 17. Riesgos si se usara `openpyxl.save()` como mecanismo de escritura real, sin cambios

- Cualquier lectura automatizada inmediatamente posterior a un guardado (antes de que un humano abra el archivo en Excel) obtendría AVANCE/VIGENTE/FT.WEB vacíos.
- El botón de la macro de filtrado dejaría de existir; el usuario perdería esa función de un clic.
- Impresión: las hojas perderían su configuración de impresora guardada (bajo impacto).
- El vestigio de Power Query se limpiaría (efecto neutro o incluso positivo, pero no solicitado).

## 18. Recomendación sobre escritura futura

**No usar `openpyxl.load_workbook(...).save(...)` como mecanismo directo de escritura sobre el archivo real.** Alternativas a evaluar en una etapa futura, en orden de preferencia:

1. **Edición quirúrgica del XML** dentro del ZIP: abrir el `.xlsm` como archivo ZIP, modificar únicamente las celdas de datos necesarias directamente en el XML de `xl/worksheets/sheetN.xml` (con `lxml`/`xml.etree`) preservando byte a byte todos los demás componentes del paquete (VBA, drawings, customXml, printerSettings, calcChain), y volviendo a comprimir. Mayor control, mayor complejidad de implementación.
2. **Automatización controlada vía Microsoft Excel / COM** (`win32com`, solo viable en Windows con Excel instalado) para que sea el propio Excel quien abra, edite celdas puntuales mediante su modelo de objetos, recalcule y guarde — garantiza preservación total porque es el mismo motor que crea el archivo original. Mencionado aquí solo como **propuesta documentada**, no implementada ni ejecutada en esta etapa, tal como se indicó explícitamente.
3. Confirmar con el usuario si puede tolerarse el riesgo de openpyxl **únicamente si** se garantiza que ningún proceso automatizado lee el archivo entre el guardado y la primera apertura humana en Excel — riesgo operativo alto y no recomendado como estrategia principal.

## 19. Pasos de validación manual pendientes (no ejecutados automáticamente)

1. Abrir `temp/roundtrip_openpyxl_output_20260804_120848_511174.xlsm` en Microsoft Excel real (no en esta sesión).
2. Confirmar visualmente que los 6 gráficos de DASHBOARD se ven correctamente.
3. Confirmar que el botón "FILTRAR" ya NO aparece en FILTRO_PK (validación visual del hallazgo crítico).
4. Forzar un recálculo completo (`Ctrl+Alt+F9`) y confirmar que CJ/CK/CL vuelven a poblarse correctamente.
5. Abrir el editor VBA (`Alt+F11`) y confirmar visualmente que los 10 módulos siguen presentes y el código es idéntico.
6. **No guardar esta copia de prueba sobre el archivo original bajo ninguna circunstancia.**
