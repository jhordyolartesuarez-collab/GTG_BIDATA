# AUDITORÍA_EXCEL.md

Auditoría de solo lectura ejecutada el 2026-08-04. Ningún archivo fue modificado, guardado ni movido durante esta auditoría. Ver sección "Verificación de integridad" al final.

## 1. Identificación de los libros

| Archivo | Ruta completa | Tamaño (bytes) | Última modificación |
|---|---|---|---|
| Libro principal | `C:\Users\Intel\Documents\BD_MEJORADA\Información de datos técnicos.xlsm` | 6,750,582 | 2026-08-04 09:05:28 |
| Libro de ordenamiento | `C:\Users\Intel\Documents\BD_MEJORADA\ZK_ORDENAMIENTO.xlsx` | 2,151,119 | 2026-07-31 09:00:56 |

### Hash SHA-256 inicial

- XLSM: `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10`
- ZK: `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36`

### Hash SHA-256 final (recalculado al cerrar la auditoría)

Ver sección 20 "Verificación de integridad final" de este documento y la sección 4 de VERIFICACIONES del reporte final.

Ambos archivos se verificaron **sin bloqueo de escritura** (no estaban abiertos en Excel) al iniciar la auditoría. No se encontraron archivos temporales `~$*.xlsx` / `~$*.xlsm` en la carpeta.

## 2. Inventario de hojas — libro principal (.xlsm)

El libro contiene **9 hojas**, no 8 como sugería la lista de referencia del usuario. Se encontró una hoja adicional no documentada: `Hoja1`.

| # | Nombre | Visibilidad | Filas | Columnas | Fórmulas | Tablas |
|---|---|---|---|---|---|---|
| 1 | BD_PRODUCTOS | visible | 7,572 (7,571 datos + encabezado) | 93 | 22,713 | `data` (A1:CL7572) |
| 2 | Hoja1 (**no documentada por el usuario**) | visible | 7,580 | 2 | 7,579 | `Tabla4` (A1:B7580) |
| 3 | FILTRO_PK | visible | 99 | 1 | 0 | `Tabla3` (A1:A99) |
| 4 | LOG_GESTION | visible | 444 | 7 | 886 | `tblLogGestion` (A1:F444) |
| 5 | AUX_DASHBOARD | visible | 7,580 | 25 | 189,475 | ninguna (rango libre) |
| 6 | RESUMEN_DASH | visible | 7,139 | 31 | 14,475 | ninguna |
| 7 | DASHBOARD | visible | 12 | 10 | 10 | ninguna |
| 8 | INSTRUCCIONES_DASH | visible | 9 | 2 | 0 | ninguna |
| 9 | COMPLETITUD | visible | 177 | 5 | 684 | ninguna |

**Hallazgo:** ninguna hoja está oculta ni muy oculta. Todas son `visible`.

## 3. VBA y vínculos externos

- **VBA presente: SÍ.** El libro contiene `xl/vbaProject.bin` (37,376 bytes). El libro se abrió y cerró siempre con `keep_vba=True` para no arriesgar la pérdida del proyecto VBA (nunca se llamó `.save()`).
- **Inspección de VBA autorizada por el usuario el 2026-08-04.** Se instaló `oletools` 0.60.2 (única dependencia nueva de esta etapa, análisis estático de solo lectura, sin ejecutar ninguna macro) y se usó `olevba` para enumerar módulos y decompilar el código fuente VBA.

### 3.1 Inventario de módulos VBA

10 módulos en total, mapeados a su hoja real vía el atributo `codeName` de cada worksheet (`xl/worksheets/sheetN.xml`):

| Módulo VBA (stream) | Tipo | Hoja real asociada (por codeName) | Contenido |
|---|---|---|---|
| `ThisWorkbook.cls` | Documento del libro | — | **vacío** (sin `Workbook_Open` ni otro evento de auto-ejecución) |
| `Hoja1.cls` | Documento de hoja | Pestaña **"Hoja1"** (la hallada, no documentada por el usuario) — sin `codeName` explícito, coincide con su propio nombre de pestaña | **vacío** |
| `Hoja2.cls` | Documento de hoja | **BD_PRODUCTOS** | **vacío** |
| `Hoja3.cls` | Documento de hoja | **AUX_DASHBOARD** | **vacío** |
| `Hoja4.cls` | Documento de hoja | **RESUMEN_DASH** | **vacío** |
| `Hoja5.cls` | Documento de hoja | **DASHBOARD** | **vacío** |
| `Hoja6.cls` | Documento de hoja | **INSTRUCCIONES_DASH** | **vacío** |
| `Hoja7.cls` | Documento de hoja | **COMPLETITUD** | **vacío** |
| `Hoja8.cls` | Documento de hoja | **FILTRO_PK** | **Sub `FiltrarMasivo()`** — ver 3.2 |
| `Módulo1.bas` | Módulo estándar | (no ligado a una hoja) | **Sub `FiltrarMasivoExacto()`** — ver 3.2 |

Nota curiosa detectada: la hoja mostrada hoy como **LOG_GESTION** tiene `codeName` interno **"Hoja1"** (el codeName de una hoja no cambia automáticamente al renombrar la pestaña en Excel; es un comportamiento normal de Excel, no un error). Esto es distinto de la pestaña literalmente llamada "Hoja1", cuyo `codeName` no tiene override explícito. Ninguna macro usa codeNames — ambas macros referencian las hojas por su **nombre de pestaña actual** (`Sheets("BD_PRODUCTOS")`, `Sheets("FILTRO_PK")`), así que esta particularidad no afecta el funcionamiento observado.

### 3.2 Código fuente de las únicas 2 macros no vacías

**`FiltrarMasivo()` (módulo `Hoja8` = pestaña FILTRO_PK):**

```vba
Sub FiltrarMasivo()
    Dim wsBase As Worksheet
    Dim wsFiltro As Worksheet
    Dim rngBase As Range
    Dim rngCriterios As Range
    Dim ultimaFila As Long

    Set wsBase = ThisWorkbook.Sheets("BD_PRODUCTOS")
    Set wsFiltro = ThisWorkbook.Sheets("FILTRO_PK")

    On Error Resume Next
    wsBase.ShowAllData
    On Error GoTo 0

    ultimaFila = wsFiltro.Cells(wsFiltro.Rows.Count, "A").End(xlUp).Row

    If ultimaFila < 2 Then
        MsgBox "Pega al menos un modelo en la columna A de FILTRO_PK", vbExclamation
        Exit Sub
    End If

    Set rngBase = wsBase.Range("A1").CurrentRegion
    Set rngCriterios = wsFiltro.Range("A1:A" & ultimaFila)

    rngBase.AdvancedFilter Action:=xlFilterInPlace, CriteriaRange:=rngCriterios, Unique:=False

    MsgBox "¡Filtro aplicado con éxito en BD_PRODUCTOS!", vbInformation
End Sub
```

**`FiltrarMasivoExacto()` (módulo estándar `Módulo1`):** misma idea, pero antepone `="=" & valor` en una columna auxiliar `Z` de FILTRO_PK antes de aplicar el filtro, para forzar coincidencia **exacta** (evita que un `AdvancedFilter` estándar interprete el criterio como comodín/parcial), y limpia la columna `Z` al terminar.

### 3.3 Hallazgo — función real de FILTRO_PK: CONFIRMADA (ya no pendiente)

Las dos macros dejan sin ambigüedad que **FILTRO_PK es una herramienta de filtrado manual**: el usuario pega una lista de Modelos en `FILTRO_PK!A2:A...` y ejecuta uno de los dos botones/macros para filtrar `BD_PRODUCTOS` in-place (`AdvancedFilter`) y ver solo esas filas. **Es, en esencia, un prototipo manual exacto de la futura función "Editar productos"** (pegar modelos → filtrar → ver filas encontradas) descrita por el usuario en `ARQUITECTURA_PROPUESTA.md` sección 8. Se actualiza `REGLAS_NEGOCIO.md` para reflejar esta confirmación.

### 3.4 Evaluación de seguridad del VBA

- **Sin macros de auto-ejecución** (`ThisWorkbook` vacío: no hay `Workbook_Open`, `Auto_Open`, etc.).
- **Sin llamadas peligrosas** en ningún módulo: no se encontró `Shell`, `CreateObject`, `Environ`, descargas de red, ni escritura a archivos fuera del propio libro.
- El escáner heurístico de `oletools` marcó "Hex Strings" como `Suspicious` de forma genérica; al decodificar, son 3 secuencias binarias de 4-6 bytes (`00020819`, `000000000046...`, `00020820`) — metadatos/p-code de los módulos de clase vacíos, **no cadenas ofuscadas**. Confirmado benigno por lectura directa del código fuente completo (arriba).
- **Conclusión: el VBA de este libro es seguro y su alcance es exactamente el descrito — dos macros de filtrado, nada más.** No hay riesgo de macro oculta afectando otras hojas.

### 3.5 Vínculos externos

- **Vínculos externos encontrados: 2.**

  1. `externalLink1.xml` → `file:///C:\Users\COMPUTER\Downloads\LISTA DE PRECIOS 25-01-27.xlsx`, hojas cacheadas `Hoja1`, `Hoja2`. Referenciado por el nombre definido `Tabla1` (`[1]Hoja1!$C$5:$E$48`). **Este vínculo está roto/obsoleto**: apunta a la carpeta de Descargas de otro equipo/usuario (`COMPUTER`), no a una ruta del proyecto. Es un remanente de una edición anterior del archivo.
  2. `externalLink2.xml` → `file:///C:\Users\Intel\Documents\192.168.2.30\Productos%20SAFARI%20-%20Informacion\ZK_ORDENAMIENTO.xlsx`, hojas cacheadas `CONSULTA`, `SISTEMAS`, `TOTAL_ZK`. Usado por la fórmula de **VIGENTE**.

     **Hallazgo crítico de ruta:** la ruta externa almacenada **no es una ruta UNC válida** (`\\192.168.2.30\...`), sino una ruta local malformada (`C:\Users\Intel\Documents\192.168.2.30\...`, como si `192.168.2.30` fuera una subcarpeta de `Documents`). **No coincide** con la ruta de producción declarada por el usuario (`\\192.168.2.30\Productos SAFARI - Informacion\ZK_ORDENAMIENTO.xlsx`). El vínculo funciona hoy porque Excel usa el **valor cacheado** dentro del propio XLSM (ver más abajo), no porque la ruta sea alcanzable.

- **Nombres definidos:** 1 → `Tabla1` = `[1]Hoja1!$C$5:$E$48` (apunta al vínculo roto #1, no a BD_PRODUCTOS).
- No se detectaron conexiones de datos (Power Query). Las 2 macros existentes (`FiltrarMasivo`, `FiltrarMasivoExacto`, sección 3.2) son las únicas rutinas VBA del libro; no se confirmó si están además asignadas a un botón/forma visible en FILTRO_PK (detalle menor, no bloqueante — se ejecutan igualmente desde el editor VBA o el panel de macros).

## 4. BD_PRODUCTOS — estructura de columnas

Se leyeron 93 columnas (A:CO). La tabla estructurada `data` cubre A1:CL7572 (90 columnas, A:CL), que coincide exactamente con la estructura de 90 columnas descrita por el usuario. Las columnas **CM, CN, CO existen y están completamente vacías** (sin encabezado, sin ningún valor en 7,571 filas) — no forman parte de la tabla `data` y no deben eliminarse en esta etapa.

Encabezados confirmados en fila 1 (posición → letra → nombre), coinciden 1:1 con la estructura declarada por el usuario en la sección 11 de sus instrucciones: `Modelo, Sku, Descripción Corta, Marca, CODIGO FAMILIA, FAMILIA, CODIGO SUB-FAMILIA, SUB-FAMILIA, L.NEGOCIO, ORDEN, Aplicación, Recomendaciones, Observaciones, [Campo1..Campo31 / Valor1..Valor31], Carac1, Valor.1, Carac2, Valor.2, Carac3, Valor.3, Carac4, Valor.4, Carac5, Valor.5, Carac6, Nº ORDEN, AVANCE, VIGENTE, FT. WEB`. Ver `DICCIONARIO_DATOS.md` para el detalle columna por columna. **Estado: OBSERVADO EN EL EXCEL.**

- Encabezados duplicados: **ninguno.**
- Columnas con encabezado vacío: **CM, CN, CO** (posiciones 91, 92, 93).
- Columnas completamente vacías (0% de valores en todas las 7,571 filas): **CH (Carac6), CM, CN, CO.**
- Columnas parcialmente vacías más notables (BX:CG, zona de Carac/Valor extendida más allá de las 4 principales):

| Columna | Campo | % vacío |
|---|---|---|
| CF | Carac5 | 99.96% |
| CG | Valor.5 | 99.99% |
| BV/BW | Campo31/Valor31 | 99.8% |
| BX | Carac1 | 1.12% |
| BY | Valor.1 (accesorios) | 10.74% |
| BZ | Carac2 | 1.12% |
| CA | Valor.2 (medidas) | **36.12%** |
| CB | Carac3 | 1.12% |
| CC | Valor.3 (peso) | 12.56% |
| CD | Carac4 | 1.12% |
| CE | Valor.4 (empaque) | 8.19% |
| CI | Nº ORDEN | 0% |
| CJ | AVANCE | 63.2% (vacío = "sin pendientes" según fórmula actual) |
| CK | VIGENTE | 0% |
| CL | FT. WEB | 0% |

Los `Carac1..Carac4` (BX, BZ, CB, CD) tienen contenido en ~99% de las filas (solo 1.12% vacíos), consistente con que operan como etiquetas casi fijas de sección. `Carac5`/`Valor.5` casi no se usan (2 filas con contenido). `Carac6` (CH) no se usa en absoluto.

## 5. Modelo, SKU y Nº ORDEN — identificación

- **Modelo:** 0 vacíos, **0 duplicados**, tipos de dato mixtos: 35 filas con Modelo numérico (`int`), 7,536 con Modelo texto (`str`).
- **SKU:** 0 vacíos, **0 duplicados**.
- **Combinación Modelo+SKU:** **0 duplicados.**
- **Modelos con más de un SKU:** 0. **SKU con más de un Modelo:** 0.
- Conclusión: la identificación actual de BD_PRODUCTOS es **limpia** — no hay conflictos de identidad detectables por igualdad exacta (no se aplicó todavía normalización TRIM/case adicional a gran escala, pero dado que ya no hay duplicados exactos, el riesgo de duplicados "ocultos" por espacios es bajo; no se descarta sin una pasada dedicada — **PENDIENTE DE CONFIRMACIÓN** si se requiere un chequeo TRIM+case exhaustivo antes de producción).
- **Nº ORDEN (CI):** 7,571 valores, **todos numéricos, 0 nulos, 0 duplicados**. Rango 1–7,579. Solo **8 números faltantes** en la secuencia 1..7,579 (`2478, 3197, 3198, 3199, 3200, 3201, 3202, 7132`) — coherente con filas eliminadas en algún momento del historial del archivo. **Sin fórmula en ninguna fila** (es un valor manual/estático, no calculado). El comportamiento observado (secuencial, casi sin huecos, sin duplicados) es compatible con un identificador autoincremental histórico, pero **no hay evidencia directa (fórmula, VBA inspeccionado, o confirmación del usuario) de que la regla futura deba ser "máximo + 1"**. Se marca como **PENDIENTE DE CONFIRMACIÓN**.
- **ORDEN (J)** es una columna distinta y **no es un identificador**: valores enteros pequeños (1, 2, 3, 4, 5…) muy repetidos (el valor `1` aparece 606 veces), más 230 filas con el valor `" "` (un espacio). Tipos mixtos: 7,340 `int` + 231 `str`. Su función real: **PENDIENTE DE CONFIRMACIÓN** (aparenta ser un criterio de orden/prioridad de despliegue, no una clave).

## 6. Campo/Valor (columnas N:BW, 31 pares)

Analizado sobre las 7,571 filas de datos, aplicando exactamente las reglas confirmadas por el usuario (Campo+Valor ambos vacíos = válido; uno con contenido y el otro vacío = error bloqueante):

- **Errores "Campo con contenido, Valor vacío": 26**
- **Errores "Valor con contenido, Campo vacío": 1**
- **Huecos intermedios detectados: 0** (no se encontró ningún producto con el patrón completo→vacío→completo entre las 31 parejas)
- Productos con al menos una especificación completa: **7,560**
- Productos sin ninguna especificación completa: **11**
- Promedio de especificaciones completas por producto: **7.0**
- Máximo de especificaciones completas: **31**
- Productos que llegan hasta Campo31/Valor31: **14**
- Pares más afectados por "Campo sin Valor": Campo4 (6), Campo1 (4), Campo5 (4), Campo7 (3), Campo6 (2), Campo2 (2), Campo12 (2), Campo8 (1), Campo29 (1), Campo10 (1)
- Único caso de "Valor sin Campo": Valor3 (1 ocurrencia)

### Ejemplos representativos — Campo sin Valor (muestra de 26; se listan 10)

| Fila | Modelo | SKU | Columna | Contenido |
|---|---|---|---|---|
| 280 | AEGC-8802 | 11169 | Campo4 | "Si" |
| 1238 | BS-SF115 | 16521 | Campo6 | "30-300A" |
| 1665 | A51N6001 | 17844 | Campo4 | "Longitud de antena" |
| 2134 | W67010-PU | 19439 | Campo4 | "Modelo" |
| 2461 | TR111216 | 21051 | Campo7 | "Corte regulable" |
| 2643 | PMST02B | 21850 | Campo4 | "Plastico" |
| 2938 | TT328151 | 22478 | Campo1 | "Tipo" |
| 3113 | THTIP2181 | 22790 | Campo4 | "1000 V" |
| 3264 | X43005CH | 23012 | Campo5 | "Color" |
| 3543 | X43005BK | 23571 | Campo5 | "Color" |

### Ejemplo — Valor sin Campo (único caso)

| Fila | Modelo | SKU | Columna Campo | Columna Valor | Contenido Valor |
|---|---|---|---|---|---|
| 2643 | PMST02B | 21850 | Campo3 (vacío) | Valor3 | "Material" |

(Nótese que la fila 2643 tiene **dos** anomalías Campo/Valor simultáneas: Campo4 sin Valor4 y Valor3 sin Campo3.)

Listado completo (26 + 1 casos) disponible en `reports/audit_bd_productos_raw.json`, clave `campo_valor.ejemplos_campo_sin_valor` / `ejemplos_valor_sin_campo`.

## 7. Carac/Valor (características especiales de ficha web)

Regla confirmada aplicada: no se exige que BX/BZ/CB/CD contengan literalmente "Accesorio/Medida/Peso/Empaque"; solo se evalúan BY/CA/CC/CE.

- Productos con **Carac presente y Valor.N vacío** (posible dato incompleto), por columna:
  - Carac1 (BX) → Valor.1 (BY) vacío: **728**
  - Carac2 (BZ) → Valor.2 (CA) vacío: **2,650**
  - Carac3 (CB) → Valor.3 (CC) vacío: **866**
  - Carac4 (CD) → Valor.4 (CE) vacío: **535**
  - Carac5 (CF) → Valor.5 (CG) vacío: **2**
- Productos con **Valor.N presente y Carac vacío** (caso inverso): **0 en todas las columnas.** Es decir, cuando hay un valor, siempre existe la etiqueta Carac correspondiente; el problema es unidireccional (etiqueta sin valor).
- BY (accesorios) vacío: 10.74% de las filas. CA (medidas) vacío: **36.12%** (el mayor vacío de las 4 columnas principales). CC (peso) vacío: 12.56%. CE (empaque) vacío: 8.19%.
- Carac5/Valor.5: uso marginal (2 filas). Carac6 (CH): **sin uso, 0 filas.**
- Formatos y unidades observados en medidas/peso/empaque/accesorios: **no se tabularon patrones de texto libre en detalle en esta pasada** (serían cientos de formatos distintos de texto libre); **PENDIENTE DE CONFIRMACIÓN / análisis de texto libre adicional** si se requiere antes de definir validaciones de formato.

## 8. AVANCE (columna CJ)

- **Fórmula única en las 7,571 filas** (mismo patrón exacto, sin variaciones ni filas sin fórmula):

  ```
  =IF(TRIM(K2)="","Aplicación pendiente, ","")&IF(TRIM(L2)="","Recomendación vacio, ","")&IF(TRIM(M2)="","falta observaciones, ","")&IF(OR(TRIM(N2)="",TRIM(O2)=""),"falta especificaciones, ","")&IF(TRIM(BY2)="","falta accesorios, ","")&IF(TRIM(CA2)="","Falta medidas, ","")&IF(TRIM(CC2)="","falta peso, ","")&IF(TRIM(CE2)="","falta empaque, ","")
  ```

- **Confirmado por observación directa:** la fórmula actual solo revisa **N2/O2 (el primer par Campo/Valor)**, no las 31 parejas. Esto coincide exactamente con la limitación descrita por el usuario en la sección 16 de sus instrucciones.
- Inconsistencias de redacción observadas en los propios mensajes generados por la fórmula: mezcla de mayúsculas/minúsculas iniciales ("Aplicación pendiente" con mayúscula vs "falta observaciones" con minúscula vs "Falta medidas" con mayúscula), y la palabra "vacio" sin tilde.
- Distribución de valores (top 10 de 20+ patrones distintos):

  | Valor de AVANCE | Ocurrencias |
  |---|---|
  | (vacío, sin pendientes) | 4,785 |
  | "Falta medidas, " | 1,494 |
  | "Falta medidas, falta peso, " | 420 |
  | "falta accesorios, Falta medidas, falta peso, falta empaque, " | 411 |
  | "falta accesorios, Falta medidas, falta empaque, " | 174 |
  | "falta accesorios, Falta medidas, " | 128 |
  | "falta accesorios, Falta medidas, falta peso, " | 83 |
  | "falta peso, " | 23 |
  | "Falta medidas, falta empaque, " | 18 |
  | "falta accesorios, " | 8 |

- **Casos que la fórmula actual NO detecta** (confirmado cruzando con los hallazgos de la sección 6 de este documento): los 26 errores "Campo sin Valor" y el 1 error "Valor sin Campo" en Campo2..Campo31/Valor2..Valor31 **no generan ningún mensaje en AVANCE**, porque la fórmula solo mira N2/O2. Un producto puede tener AVANCE vacío ("sin pendientes") y aun así tener un error Campo/Valor bloqueante en, por ejemplo, Campo15. Este es el hallazgo más relevante para la futura regla de AVANCE.
- Falsos negativos: confirmado (errores Campo/Valor 2..31 invisibles). Falsos positivos: no se detectó ninguno con los datos actuales, pero la fórmula no distingue "Campo1 y Valor1 con contenido pero mal formateados" de "correctos" (no valida contenido, solo vacío/no vacío).

## 9. VIGENTE (columna CK)

- **Fórmula única en las 7,571 filas**, sin variaciones ni filas sin fórmula:

  ```
  =IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A2,"0"),[2]TOTAL_ZK!$A:$I,9,0))
  ```

- Clave de búsqueda: **Modelo (columna A de BD_PRODUCTOS)**.
- Libro externo `[2]` = `ZK_ORDENAMIENTO.xlsx` (ver sección 3). Hoja consultada: **TOTAL_ZK**. Rango: **$A:$I** (columnas A a I completas). Columna devuelta: **la 9ª (I)**, encabezado real: **"ESTADO"**.
- Manejo de tipos: primero intenta `VLOOKUP(A2, ...)` con el valor tal cual; si falla (`IFERROR`), reintenta convirtiendo A2 a texto con `TEXT(A2,"0")`. Esto cubre el caso de Modelos guardados como número.
- **TOTAL_ZK tiene 18,013 filas de datos, con 18,013 CODIGO únicos (0 duplicados)** → el VLOOKUP no tiene ambigüedad de múltiples coincidencias.
- **Verificación de cobertura:** los 7,571 Modelos de BD_PRODUCTOS se cruzaron contra los 18,013 CODIGO de TOTAL_ZK de forma insensible a mayúsculas/minúsculas y con `strip()` de espacios: **100% de los Modelos tienen coincidencia** en TOTAL_ZK. (Una primera pasada case-sensitive reportó 7 sin coincidencia, pero eran solo diferencias de mayúsculas/minúsculas — ver `reports/audit_zk_vigente_raw.json`.)
- Distribución de ESTADO en TOTAL_ZK: **DESCONTINUADO = 9,149**, **VIGENTE = 8,864** (de 18,013 filas totales — TOTAL_ZK contiene histórico de códigos, no solo el catálogo activo de 7,571 productos de BD_PRODUCTOS).
- Valores observados en VIGENTE (BD_PRODUCTOS): solo dos, **"VIGENTE" (7,368) y "DESCONTINUADO" (203)**. No se encontró ningún `#N/A` ni error almacenado en la columna CK — consistente con la cobertura del 100%.
- **Ruta externa almacenada vs. ruta de producción futura: NO COINCIDEN** (ver sección 3). Riesgo si se reconstruye el vínculo en el servidor de producción: la ruta cacheada no es UNC.
- Regla confirmada aplicada: la app deberá seguir consultando ZK_ORDENAMIENTO.xlsx para VIGENTE, y bloquear la carga si no puede determinarse. **Qué hacer si ZK no está disponible: no se implementa aún — debe bloquear, según instrucción del usuario.**

## 10. FT. WEB (columna CL)

- **Fórmula única en las 7,571 filas**, sin variaciones:

  ```
  =IF(OR(I2="AUTOPARTES", I2="MAQUINARIA"), IF(CJ2="", "SI", "NO"), IF(OR(I2="MERCHANDISING", I2="OTROS", I2="REPUESTOS"), "SI",""))
  ```

- Coincide con la lógica descrita por el usuario: para AUTOPARTES/MAQUINARIA depende de si AVANCE (CJ) está vacío; para MERCHANDISING/OTROS/REPUESTOS siempre "SI".
- Valores de L.NEGOCIO (columna I) realmente encontrados en los datos: `MAQUINARIA (3,929), AUTOPARTES (3,597), REPUESTOS (34), MERCHANDISING (9), OTROS (2)`. **No se encontraron valores fuera de las 5 categorías contempladas por la fórmula** — no hay rama "sin categoría" activada en los datos actuales, aunque la fórmula sí tiene una rama de resultado `""` (vacío) para L.NEGOCIO no contemplado, que no se está usando hoy pero existe como caso latente.
- Distribución de FT. WEB: **SI = 4,818, NO = 2,753.**
- **Relación FT.WEB / AVANCE:** dado que para AUTOPARTES/MAQUINARIA "SI" depende exclusivamente de que AVANCE esté vacío, y AVANCE actualmente **no** revisa Campo2..Campo31/Valor2..Valor31 (sección 8), existen productos marcados **FT.WEB = SI que pueden tener errores Campo/Valor sin detectar** en esas 30 parejas adicionales. Cruce exacto fila por fila: **PENDIENTE DE CONFIRMACIÓN** (no se materializó el cruce final FT.WEB=SI ∩ errores Campo/Valor 2..31 en esta pasada; los datos base para hacerlo ya están en `reports/audit_bd_productos_raw.json` y `reports/audit_zk_vigente_raw.json`).
- **Relación FT.WEB / VIGENTE:** la fórmula de FT.WEB **no consulta VIGENTE en absoluto.** Es matemáticamente posible tener `VIGENTE="DESCONTINUADO"` y `FT.WEB="SI"` simultáneamente. **Decisión del usuario (2026-08-04): se mantiene la fórmula actual tal cual.** La futura aplicación debe reproducir exactamente esta lógica (AUTOPARTES/MAQUINARIA según AVANCE; MERCHANDISING/OTROS/REPUESTOS siempre SI) **sin** añadir una condición basada en VIGENTE. Esto deja de ser un hallazgo abierto y pasa a `REGLAS_NEGOCIO.md` sección 1 como regla confirmada.

## 11. Hojas secundarias — hallazgos

### DASHBOARD
12 filas × 10 columnas visibles, con **6 gráficos** (5 `BarChart` + 1 `DoughnutChart`), con títulos: "Productos con más tipos de faltantes", "% de completitud", "Tipos de faltantes", "Distribución por Marca", "Distribución por Familia", "Productos pendientes por L.NEGOCIO". Las celdas de la hoja son en su mayoría referencias directas a `RESUMEN_DASH` (p. ej. `=RESUMEN_DASH!B2`) y dos fórmulas `COUNTIFS` contra `LOG_GESTION` filtrando por rango de fechas y tipo de acción (ACTUALIZADO/AGREGADO). Es la única hoja con gráficos en todo el libro.

### COMPLETITUD
177 filas, agrupa % de completitud **por marca** usando `COUNTIF`/`COUNTIFS` contra `AUX_DASHBOARD`. **Hallazgo de riesgo:** las fórmulas usan un **rango fijo `$D$2:$D$7542`** (ejemplo: `=COUNTIF(AUX_DASHBOARD!$D$2:$D$7542,"SAFARI")`), pero `AUX_DASHBOARD` tiene datos hasta la fila **7,580**. Esto deja **hasta 38 filas finales fuera del conteo** si esas filas contienen productos válidos — un rango que "podría quedar obsoleto" según lo previsto por el propio usuario en su instrucción.

### LOG_GESTION
444 filas, tabla `tblLogGestion` con columnas `MODELO, SKU, DESCRIPCION, Accion, Fecha, Comentario` (+ 1 columna adicional sin datos de muestra confirmados). Validación de datos tipo lista en la columna `Accion`: solo permite `AGREGADO` o `ACTUALIZADO`. Las columnas SKU y DESCRIPCION se calculan por `VLOOKUP` contra la tabla `data` (BD_PRODUCTOS) usando MODELO como clave — es decir, **LOG_GESTION ya depende en vivo de BD_PRODUCTOS**. No se registra usuario, ni campo modificado, ni valor anterior/nuevo, ni lote, ni resultado — todo eso deberá añadirse en el futuro historial de la aplicación.

### FILTRO_PK
99 filas (98 de datos + encabezado "Modelo"), tabla `Tabla3`, **sin fórmulas propias**. Contiene una lista corta y variable de códigos de modelo que el usuario pega manualmente. **Función real CONFIRMADA por inspección VBA (sección 3.3):** es el rango de criterios de las macros `FiltrarMasivo`/`FiltrarMasivoExacto`, que aplican un `AdvancedFilter` sobre `BD_PRODUCTOS` usando esta columna A como lista de Modelos a mostrar. Es, en esencia, un prototipo manual de la futura función "Editar productos" (pegar modelos → filtrar → ver filas). Ya no está pendiente de confirmación.

### INSTRUCCIONES_DASH
9 filas × 2 columnas (`Tema`, `Detalle`), sin fórmulas. Texto de ayuda estático para quien usa el dashboard actual. Candidata directa a convertirse en la futura sección de ayuda de la aplicación; su contenido textual completo se conservó sin alterar en el archivo original (no se transcribió íntegro en esta auditoría para no inflar el reporte; disponible releyendo la hoja).

### AUX_DASHBOARD
7,580 filas × 25 columnas, **189,475 fórmulas** — la hoja con más fórmulas de todo el libro. Espeja columnas clave de BD_PRODUCTOS vía `=data[[#This Row],[Campo]]` y añade columnas calculadas: `Pendientes, Estado_Completitud, Nro_Faltantes, Faltante_Principal, Estado, FT.WEB, Fecha Alta, Fecha Última Actualización, Falta Aplicación, Falta Recomendación, Falta Observaciones, Falta Especificaciones, Falta Accesorios, Falta Medidas, Falta Peso, Falta Empaque`. Esta hoja concentra la lógica de "qué le falta a cada producto" desglosada campo por campo — es la candidata principal a migrar íntegramente a reglas de negocio en Python/backend.

### RESUMEN_DASH
7,139 filas × 31 columnas, 14,475 fórmulas. Agregaciones (`COUNTIF`, `COUNTIFS`, `SUM`) sobre `AUX_DASHBOARD` por marca, familia, línea de negocio y estado. Alimenta directamente a `DASHBOARD`. Mezcla en las mismas columnas indicadores generales (col B) con listas de valores para filtros (`Lista Marca`, `Lista Cod Familia`, etc.), lo cual hace que la hoja no sea una tabla "ancha" limpia sino un panel de cálculo compuesto por bloques — se recomienda no replicar esta estructura tal cual en el backend, sino separar cada agregación en su propia consulta.

### Hoja1 (hallazgo no anticipado)
7,580 filas × 2 columnas, tabla `Tabla4`, encabezados genéricos `Columna1`/`Columna2`. Contiene una copia de valores de Modelo en la columna A y una fórmula `=IF(COUNTIF($A$2:A2,A2)>1,"Duplicado","")` en la columna B — es una **herramienta de verificación de duplicados construida manualmente por el usuario en algún momento**, no relacionada con el vínculo externo roto que coincidentemente también se llama "Hoja1" (sección 3). Es coherente con el hallazgo de esta auditoría de que **no hay duplicados de Modelo**: la columna B no marcó ningún "Duplicado" en los datos actuales. No formaba parte de la lista de 8 hojas que el usuario esperaba encontrar.

## 12. ZK_ORDENAMIENTO.xlsx — hallazgos

Libro `.xlsx` (sin VBA). 3 hojas:

| Hoja | Filas datos | Columnas | Tabla | Función |
|---|---|---|---|---|
| CONSULTA | 7,546 | 10 (`Tabla1`) | consolida vía `VLOOKUP` contra `Tabla2` (SISTEMAS) y `Tabla3` (TOTAL_ZK) | vista de trabajo/consulta |
| SISTEMAS | 8,894 | 8 (`Tabla2`), sin fórmulas | `modelo, sku, Cod_Familia, Familia, CodSub, SubFamilia, nombre, Ordenamiento` | fuente de datos cruda (probable exportación de otro sistema) |
| TOTAL_ZK | 18,013 | 9 (`Tabla3`), sin fórmulas | `CODIGO, SKU, NOMBRE, MARCA, FAMILIA, SUB-FAMILIA, MAQUINARIA, ORDEN, ESTADO` | **maestro consultado por VIGENTE** |

`TOTAL_ZK.CODIGO`: **0 duplicados** en 18,013 filas. Sin fórmulas propias (valores estáticos) — es una tabla de resultado/carga, no de cálculo. No se modificó ni se guardó este archivo en ningún momento.

## 13. Errores almacenados

No se encontraron valores de error (`#N/A`, `#REF!`, `#VALUE!`, `#DIV/0!`, `#NAME?`, `#NULL!`, `#NUM!`) cacheados en ninguna celda de ninguna hoja del libro principal, incluyendo BD_PRODUCTOS.

## 14. Riesgos técnicos identificados en esta auditoría

1. **Vínculo externo #1 roto** (ruta de Descargas de otro equipo) — no afecta la operación actual porque Excel usa el valor cacheado, pero es limpieza pendiente fuera del alcance de esta etapa (no se debe tocar sin autorización, según restricciones).
2. **Ruta externa de ZK cacheada no coincide con la futura ruta UNC de producción** — deberá reconfigurarse explícitamente al migrar, no asumir que "simplemente funcionará" en el servidor.
3. **Rangos fijos en COMPLETITUD (`$D$2:$D$7542`)** más cortos que los datos reales de `AUX_DASHBOARD` (hasta fila 7,580) — indicador de completitud por marca potencialmente desactualizado en ~38 filas.
4. **AVANCE actual solo cubre el primer par Campo/Valor** de 31 — 26+1 errores Campo/Valor existentes hoy son invisibles para AVANCE y, por extensión, para FT.WEB en AUTOPARTES/MAQUINARIA.
5. **FT.WEB no considera VIGENTE** — posible publicación web de productos descontinuados. **Resuelto:** decisión del usuario (2026-08-04) es mantener la fórmula actual sin cambios; queda como comportamiento aceptado, no como pendiente.
6. **Hoja1 no documentada** — confirmado por VBA que ninguna macro la referencia (riesgo bajo); su destino (conservar/migrar/descartar) sigue pendiente de decisión del usuario. **FILTRO_PK ya no es de función incierta** — confirmado por VBA (sección 3.3) que es el criterio de las macros de filtrado.
7. ~~VBA no inspeccionado en profundidad~~ — **Resuelto en esta sesión** (sección 3): 10 módulos, 8 vacíos, `ThisWorkbook` sin auto-ejecución, 2 macros de filtrado benignas, sin llamadas peligrosas. Antes de eliminar cualquier hoja en etapas futuras, sigue aplicando la regla general de confirmar que ninguna macro la referencia por nombre — ya verificado para el estado actual del libro, pero debe re-verificarse si el VBA cambia.

## 15. Limitaciones de esta auditoría

- No se tabularon exhaustivamente los formatos de texto libre de medidas/peso/empaque/accesorios (volumen alto de valores únicos).
- No se ejecutó el cruce fila-por-fila final "FT.WEB=SI ∩ errores Campo/Valor en Campo2..31" (los datos fuente ya están extraídos en los JSON de `reports/` para completarlo en una siguiente pasada).
- El contenido íntegro de `INSTRUCCIONES_DASH` no se transcribió textualmente en este documento.

## 16. Verificación de integridad final

Ver sección 4 "VERIFICACIÓN DE INTEGRIDAD" del reporte final de esta sesión (mensaje de cierre) para los hashes recalculados y la confirmación de que ambos archivos permanecieron bit a bit idénticos.
