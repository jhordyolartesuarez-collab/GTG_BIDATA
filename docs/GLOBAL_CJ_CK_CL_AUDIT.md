# Auditoría global CJ / CK / CL — 2026-08-24

Auditoría de **solo lectura** de las 7.622 filas de `BD_PRODUCTOS`, ejecutada
contra las rutas productivas reales. No modificó ningún archivo.

Mecánica y reglas: [GLOBAL_CALCULATED_COLUMNS_MIGRATION.md](GLOBAL_CALCULATED_COLUMNS_MIGRATION.md).

> **La copia candidata vigente es la 2, no la de este documento.** La candidata
> 1 (`…_20260824_173207.xlsm`) pasó todas sus comprobaciones automáticas pero
> **fue rechazada en la validación manual**: Excel mostró «Modificar vínculos →
> Error: no se ha encontrado el origen». La causa, los dos vínculos externos que
> el libro arrastraba y la candidata 2 que los elimina están en
> [EXTERNAL_LINKS_REMOVAL.md](EXTERNAL_LINKS_REMOVAL.md). Las cifras de
> auditoría de este documento siguen siendo válidas: la candidata 2 tiene
> `xl/worksheets/sheet1.xml` byte a byte idéntica a la candidata 1.

| | |
|---|---|
| `operation_id` | `8ae16752a9394df2aec88aa5e1c75007` |
| Estado final de la auditoría | `READY_FOR_MANUAL_VALIDATION` |
| Aplicación a producción | **`COMPLETED` el 2026-08-25**, operación `49f509c37cb24791a35def13788c7798` |
| Versión de reglas | `2026-08-24.cjckcl.v1` |
| Versión del código | `EB38D56683C0` |
| SHA-256 XLSM (inicio y fin) | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` |
| SHA-256 ZK (inicio y fin) | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` |
| Bloqueos del proyecto | ninguno |

## 1. Estructura encontrada

| Elemento | Valor | Nota |
|---|---|---|
| Entradas ZIP | 21 | |
| Hojas | **1** — `BD_PRODUCTOS` | No 9. El libro tiene una sola hoja desde el 2026-08-07 ([MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md](MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md)). |
| Hoja (parte) | `xl/worksheets/sheet1.xml` | Resuelta por relación, no por nombre. |
| Tabla | `data` — `A1:CL7623` | `xl/tables/table1.xml`, resuelta por relación. |
| `dimension` | `A1:CO7623` | |
| Encabezados | 90, último `FT. WEB` (CL) | |
| Filas `<row>` | 7623 contiguas (1..7623) | **7.622 productos**. |
| `CI` / `CJ` / `CK` / `CL` | `Nº ORDEN` / `AVANCE` / `VIGENTE` / `FT. WEB` | |
| `CM:CO` | sin encabezado, fuera de la tabla | No se tocan. |
| Rango migrado | `CJ2:CL7623` | Resuelto, no codificado. |
| `calcChain.xml` | **ausente** en ZIP, `.rels` y `[Content_Types].xml` | Saneamiento del 2026-08-24 confirmado. |
| Problemas estructurales | ninguno | |

## 2. Inventario de fórmulas (antes)

**22.555 fórmulas, todas dentro de CJ:CL. Cero `<f>` en cualquier otra columna
de la hoja.**

| Columna | Fórmula completa | Maestra compartida | Seguidora compartida | Valor puro | Celda vacía | Sin celda | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| CJ `AVANCE` | 2 | 131 | 7.365 | 26 | 3 | 95 | 7.622 |
| CK `VIGENTE` | 7.559 | 0 | 0 | 63 | 0 | 0 | 7.622 |
| CL `FT. WEB` | 1 | 131 | 7.366 | 124 | 1 | 0 | 7.622 |

- Fórmulas por columna: CJ **7.498**, CK **7.559**, CL **7.498**.
- Grupos de fórmula compartida: **262**, todos contenidos en una sola columna
  (CJ o CL), todos con maestra viva. **Cero grupos cruzados**, cero huérfanos.
- Fórmulas de CJ **sin valor cacheado**: 4.739 (AVANCE vacío bajo la regla legacy).
- CI `Nº ORDEN`: 7.622 valores, **cero fórmulas**, estilo uniforme `s="10"`.

Fórmulas observadas:

```excel
CJ:  IF(TRIM(K66)="","Aplicación pendiente, ","")&IF(TRIM(L66)="","Recomendación vacio, ","")&…
CK:  IFERROR(VLOOKUP(A5,[2]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A5,"0"),[2]TOTAL_ZK!$A:$I,9,0))
CL:  IF(OR(I66="AUTOPARTES", I66="MAQUINARIA"), IF(CJ66="", "SI", "NO"), IF(OR(I66="MERCHANDISING", …
```

## 3. Resolución contra ZK

| | |
|---|---|
| Filas en `TOTAL_ZK` | 18.280 |
| Códigos indexados | 18.270 |
| Códigos duplicados en ZK | 10 |
| **`VIGENTE`** | **7.422** |
| **`DESCONTINUADO`** | **200** |
| `NO_ENCONTRADO` | **0** |
| `AMBIGUO` | **0** |
| `ERROR_FUENTE` | **0** |

**Los 7.622 Modelos resuelven en ZK.** Ninguno de los 10 códigos duplicados de
ZK es usado por un producto de `BD_PRODUCTOS`, por eso hay 0 ambiguos.

## 4. Clasificación

**Por fila:** `ALREADY_MIGRATED` 63 · `WILL_CHANGE` 7.559 · **bloqueadas 0**
(ni `BLOCKED_BY_ZK`, ni `BLOCKED_BY_DATA_ERROR`, ni `INDETERMINATE`).
**Filas aptas: 7.622 de 7.622.**

**Por celda:**

| Clasificación | CJ | CK | CL |
|---|---:|---:|---:|
| `FORMULA_MATCHES_PROPOSED` | 4.724 | 7.556 | 7.483 |
| `FORMULA_DIFFERS_FROM_PROPOSED` | 2.774 | 3 | 15 |
| `VALUE_MATCHES_PROPOSED` | 0 | 63 | 124 |
| `VALUE_DIFFERS_FROM_PROPOSED` | 26 | 0 | 0 |
| `EMPTY_MATCHES_PROPOSED` | 98 | 0 | 0 |
| `UNDETERMINED` / `ERROR` | 0 | 0 | 0 |

## 5. Diferencias: legacy vs regla mejorada

**2.818 celdas cambian de contenido.** Ninguna es un defecto del sistema.

| Naturaleza | Celdas | Qué es |
|---|---:|---|
| `MEJORA_REDACCION` (CJ) | **2.785** | Misma sustancia, redacción de la regla aprobada. |
| `MEJORA_REGLA_MAS_ESTRICTA` (CJ) | **15** | La fórmula solo miraba Campo1/Valor1; la regla revisa las 31 parejas. |
| `MEJORA_REGLA_MAS_LAXA` (CJ) | **0** | La regla mejorada nunca es más permisiva que la fórmula. |
| `DATO_DESACTUALIZADO_VS_FUENTE` (CK) | **3** | La caché de la fórmula quedó atrás respecto de ZK. |
| `CONSECUENCIA_DEL_NUEVO_AVANCE` (CL) | **15** | FT. WEB cambia porque cambió AVANCE. |

### 5.1 CJ — redacción (2.785)

```
fila 34   8500B EA   legacy: 'Falta medidas, '                    → 'Faltan medidas.'
fila 40   TRE-100    legacy: 'falta accesorios, Falta medidas, '  → 'Faltan accesorios. Faltan medidas.'
fila 54   MCB-8      legacy: 'Falta medidas, falta peso, falta empaque, '
                             → 'Faltan medidas. Falta peso. Falta empaque.'
```

**26 de estas 2.785 ya eran valor puro, no fórmula** (filas 34-61): un guardado
anterior las materializó con el texto legacy cacheado. Es decir, *"ya migrada a
valor"* no implicaba *"ya migrada a la regla nueva"*; la migración global cierra
también esa brecha.

### 5.2 CJ — regla más estricta (15)

La fórmula heredada daba estos productos por completos. `avance_service`
encuentra una pareja Campo/Valor incompleta a partir de la pareja 2:

```
fila 1238  BS-SF115      '' → 'Campo6 contiene "30-300A", pero Valor6 está vacío.'
fila 2643  PMST02B       '' → 'Valor3 contiene "Material", pero Campo3 está vacío. Campo4 …'
fila 5802  TOSLI241081   '' → 'Campo29 contiene "Linterna de trabajo (TWLI2038)", pero Valor29 …'
fila 6714  SF-25046      '' → 'Campo5 contiene "Conectividad USB", pero Valor5 está vacío.'
```

Las 15 son: 1238, 2461, 2643, 3113, 4767, 5008, 5327, 5738, 5802, 5829, 6311,
6714, 6715, 7401, 7472.

### 5.3 CK — dato desactualizado (3)

| Fila | Modelo | Caché de la fórmula | ZK hoy |
|---|---|---|---|
| 7237 | `TY817` | `DESCONTINUADO` | **`VIGENTE`** |
| 7304 | `JBA-M829` | `DESCONTINUADO` | **`VIGENTE`** |
| 7506 | `TAT11004` | `DESCONTINUADO` | **`VIGENTE`** |

No es un defecto del libro ni de ZK: es lo que ocurre cuando el valor visible
es la caché de un `VLOOKUP` a un archivo externo que se actualizó después.
Migrar a valor consultado hace que esto deje de poder pasar.

### 5.4 CL — consecuencia del nuevo AVANCE (15)

Exactamente las 15 filas de §5.2, todas AUTOPARTES o MAQUINARIA, todas
`SI → NO`. Es la regla de FT. WEB aplicándose correctamente al AVANCE nuevo.

**`DESCONTINUADO` no fuerza `NO`**: los 200 productos descontinuados conservan
el FT. WEB que les corresponde por su línea de negocio y su AVANCE.

## 6. Distribuciones

**Motivos de AVANCE (regla mejorada), 2.800 productos con pendientes:**

| Motivo | Productos |
|---|---:|
| Faltan medidas. | 2.735 |
| Falta peso. | 951 |
| Faltan accesorios. | 813 |
| Falta empaque. | 620 |
| Faltan especificaciones técnicas. | 10 |
| Falta aplicación. / Faltan recomendaciones. / Faltan observaciones. | 4 cada uno |
| Campo/Valor incompleta (parejas 1-29) | 25 incidencias |

**Líneas de negocio** — las 5 conocidas, **cero inesperadas**:
MAQUINARIA 3.950 · AUTOPARTES 3.627 · REPUESTOS 34 · MERCHANDISING 9 · OTROS 2.

**Valores propuestos:** CJ vacío 4.822 / con pendientes 2.800 ·
CK `VIGENTE` 7.422 / `DESCONTINUADO` 200 · CL `SI` 4.855 / `NO` 2.767.

**Productos sin ninguna especificación completa:** 10.
**Productos con error Campo/Valor:** 25 incidencias.
**Advertencias por línea inesperada:** 0.

## 7. Nº ORDEN (CI) — línea base de verificación

7.622 valores, todos numéricos, **todos únicos**, sin vacíos.
Mínimo 1, máximo 7630, suma 29.083.458.
8 huecos en 1..7630: 2478, 3197, 3198, 3199, 3200, 3201, 3202, 7132.

Estos valores se comparan celda por celda antes y después. En la candidata:
**idénticos, incluido el encabezado**.

## 8. Copia candidata generada

| | |
|---|---|
| Archivo | `GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_173207.xlsm` |
| Carpeta | `C:\Users\Intel\Documents\BD_MEJORADA\temp\migracion_cjckcl` (local, no productiva) |
| Tamaño | 3.521.341 bytes (origen: 3.624.655 — 103.314 menos, las fórmulas eliminadas) |
| SHA-256 | `CE92488527EA1FCE1F9BED9BAFFCC1501F3139AA3415951DA15CBC7FB8DBE506` |

**Escritura:** 22.861 celdas (18.042 con valor, 4.819 vacías legítimas) en
7.621 filas. **22.555 fórmulas eliminadas.** `calcChain` no estaba y no se
recreó.

**Inventario después:** `formulas_totales: 0`, `grupos_compartidos: 0`,
`grupos_sin_maestra: []` — en **toda la hoja**, no solo en el rango.

### 8.1 Lo que este inventario NO cubría (2026-08-25)

`formulas_totales: 0` cuenta los `<f>` de la **hoja**. La definición de la
**tabla** conservaba sus tres `<calculatedColumnFormula>` (AVANCE, VIGENTE,
FT. WEB) — la fórmula que Excel reescribe en la columna al agregar una fila.
Consecuencias, ambas corregidas en la candidata 2:

- la de VIGENTE referenciaba `[2]TOTAL_ZK`, así que el vínculo externo a ZK
  **seguía en uso** y no podía eliminarse;
- las tres habrían **reinyectado la fórmula heredada** en la primera fila nueva
  de la tabla, revirtiendo la migración para esa fila.

Detalle en [EXTERNAL_LINKS_REMOVAL.md](EXTERNAL_LINKS_REMOVAL.md) §4.1.

### 8.2 Copia candidata 2 — la vigente

| | |
|---|---|
| Archivo | `GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_2_SIN_VINCULOS_20260825_085048.xlsm` |
| Carpeta | la misma, `temp/migracion_cjckcl` (local, no productiva) |
| Tamaño | 2.444.656 bytes |
| SHA-256 | `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8` |
| Origen | la candidata 1 (**no** se repitió la migración) |
| Cambios | 4 entradas eliminadas (los dos vínculos y sus `.rels`), 4 partes modificadas (`workbook.xml`, `workbook.xml.rels`, `[Content_Types].xml`, `table1.xml`) |
| Hoja | **byte a byte idéntica** a la candidata 1 |
| Validación manual | **APROBADA** el 2026-08-25 |

## 9. Comparación con el origen

**Celdas:** 7.623 filas en ambos. 22.861 celdas distintas, **todas dentro de
`CJ2:CL7623`**. Fuera del rango: **0**.

**Componentes (CRC32 + tamaño), 21 entradas:**

| | |
|---|---|
| Idénticas | **20** |
| Modificadas | `xl/worksheets/sheet1.xml` (única) |
| Eliminadas / agregadas | ninguna |
| Solo cambio de compresión | ninguna |

Intactos por CRC: `xl/vbaProject.bin`, `xl/sharedStrings.xml`, `xl/styles.xml`,
`xl/tables/table1.xml`, `xl/workbook.xml`, `xl/theme/theme1.xml`,
`xl/externalLinks/externalLink1.xml` y `externalLink2.xml` (+ sus `.rels`),
`xl/printerSettings/printerSettings1.bin`, `customXml/*`, `docProps/*`,
`[Content_Types].xml`, `_rels/.rels`, `xl/_rels/workbook.xml.rels`,
`xl/worksheets/_rels/sheet1.xml.rels`.

`BY4060` (`"Regletas - Disco de 40T"`, del incidente del 2026-08-24) sigue
idéntica. La fila 4060 completa no cambió: ya estaba migrada.

## 10. Verificación automática — `passed = True`, 0 fallos

Cero fórmulas en el rango · cero grupos compartidos · `calcChain` ausente sin
relación ni Content Type huérfanos · sin referencias colgantes · forma OPC
válida · sin rutas inseguras · `ref` de tabla y `dimension` intactos · 7.622
filas presentes · **CJ/CK/CL iguales al plan en las 7.622** · **CI intacta en
las 7.622** · `data_only=True` == `data_only=False` · cero diferencias fuera del
rango · solo el componente previsto cambió.

## 11. Validación del backend contra la candidata

Con una `Settings` aislada apuntando a la copia (la configuración productiva no
se tocó):

| Comprobación | Resultado |
|---|---|
| Lectura completa | 7.622 productos, tabla `data`, 4,8 s |
| Encabezados vs origen | **idénticos** |
| Índices Modelo / SKU | 7.622 / 7.622 |
| `buscar_por_sku("24928")` | `8100B-S/24` ✔ |
| `buscar_por_modelo("8100B-S/24")` (con `/`) | SKU 24928 ✔ |
| Modelos con `/` (`MKT 68/75-2`, `ZAC-31 1/16`, `ZAC-31 1/32`) | resuelven ✔ |
| `buscar_por_modelo("TS526043")` | fila 4060 ✔ |
| `listar_productos` | 7.622 ítems, 305 páginas, 1,1 s |
| Dashboard | 3,2 s |
| **CJ/CK/CL leídas vs recalculadas por los servicios** | **las 7.622 coinciden** |
| `data_only` True vs False | **0 diferencias** |

### El dashboard mide el efecto de la migración

El dashboard compara lo ALMACENADO contra lo CALCULADO:

| | Origen productivo | Candidata migrada |
|---|---:|---:|
| `ft_web_actual_si` | 4.870 | **4.855** |
| `ft_web_actual_no` | 2.752 | **2.767** |
| `ft_web_propuesto_si` | 4.855 | 4.855 |
| `ft_web_propuesto_no` | 2.767 | 2.767 |
| `vigente_no_determinado` | 0 | 0 |

En el origen, almacenado y calculado **divergen en 15 productos**. En la
candidata **coinciden exactamente**. Ese es el objetivo de la migración, medido.

## 12. Rendimiento (libro real, sobre SMB)

| Etapa | Tiempo |
|---|---:|
| Resolución del layout | 1.813 ms |
| Hashes (XLSM + ZK) | 479 ms |
| Lectura de la hoja (14 MB) | 1.281 ms |
| Carga de ZK (18.280 filas) | 84 ms (caliente) / ~2.010 ms (en frío) |
| Inventario de fórmulas | 996 ms |
| Cálculo de las 7.622 filas (CJ+CK+CL) | 4.904 ms |
| **Auditoría completa** | **9,6 s** (15-17 s con caché de ZK fría) |
| Escritura + ensamblado + verificación | 66,0 s |
| Comparación celda por celda (525.863 celdas) | incluida arriba |

Reportes: 7,2 MB en total, de los cuales `audit_rows.json` (una entrada por
producto) son 7,0 MB. `value_differences.json` guarda conteos y una muestra de
200; el detalle no se duplica.

## 13. Clasificación

**APROBADO** — sin advertencias bloqueantes, **con la corrección de la
candidata 2**: esta auditoría no examinaba los vínculos externos del paquete ni
las fórmulas de columna calculada de la tabla, y ambos seguían vivos en la
candidata 1 (ver §8.1 y [EXTERNAL_LINKS_REMOVAL.md](EXTERNAL_LINKS_REMOVAL.md)).

- Auditoría cubre las 7.622 filas · CJ por `avance_service` · CK por
  `vigente_service` · CL por `ft_web_service` · CI sin cambios · cero fórmulas
  en CJ:CL · `data_only` True/False coinciden · `calcChain` ausente · VBA
  íntegro · tabla `data` íntegra · cero diferencias fuera de CJ:CL · cero
  bloqueantes · la copia abre estructuralmente · el productivo quedó intacto
  (hash inicial == hash final) · ZK intacto · **no se ejecutó migración
  productiva** · la interfaz no ofrece commit productivo · la copia está lista
  para validación manual.

Siguiente paso: [GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md](GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md).
