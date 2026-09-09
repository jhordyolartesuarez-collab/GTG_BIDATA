# Eliminación de los vínculos externos del libro (2026-08-25)

Segunda copia candidata de la migración global CJ/CK/CL, sin los dos vínculos
externos que el libro arrastraba. **Durante la generación y validación de esa
copia, producción no se modificó en ningún momento**; se aplicó después, el
2026-08-25, con autorización explícita (ver §11).

Documentos hermanos:
[GLOBAL_CALCULATED_COLUMNS_MIGRATION.md](GLOBAL_CALCULATED_COLUMNS_MIGRATION.md) ·
[GLOBAL_CJ_CK_CL_AUDIT.md](GLOBAL_CJ_CK_CL_AUDIT.md) ·
[GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md](GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md)

---

## 1. Qué pasó

La **candidata 1** (`…_20260824_173207.xlsm`) pasó todas sus comprobaciones
automáticas y aun así, al abrirla en Microsoft Excel, mostró:

> **Modificar vínculos** — Origen:
> `C:\Users\Intel\Documents\192.168.2.30\Productos SAFARI - Informacion\ZK_ORDENAMIENTO.xlsx`
> — Estado: **Error: no se ha encontrado el origen**

El usuario cerró sin guardar y sin pulsar *Actualizar valores*, *Cambiar
origen* ni *Romper vínculo*. La operación se mantuvo en
`READY_FOR_MANUAL_VALIDATION`.

**La verificación automática no era insuficiente por descuido: medía otra
cosa.** Comprobaba que no quedaran fórmulas en `CJ:CL`, y no quedaba ninguna.
El aviso de Excel no depende de que una celda use el vínculo, sino de que el
paquete lo **declare**.

## 2. Causa exacta

`xl/workbook.xml` declaraba dos vínculos:

```xml
<externalReferences><externalReference r:id="rId2"/><externalReference r:id="rId3"/></externalReferences>
```

Cada `<externalReference>` apunta a una `<Relationship>` de
`xl/_rels/workbook.xml.rels`, que apunta a una parte
`xl/externalLinks/externalLinkN.xml`, que a su vez guarda en su propio `.rels`
la ruta del archivo externo. Con esa cadena presente, Excel considera el libro
"con vínculos" y ofrece actualizarlos, use o no alguna celda su contenido.

El **error** concreto era del vínculo `[2]`: su destino estaba grabado como

```
file:///C:\Users\Intel\Documents\192.168.2.30\Productos SAFARI - Informacion\ZK_ORDENAMIENTO.xlsx
```

Es la ruta UNC `\\192.168.2.30\Productos SAFARI - Informacion\…` **sin las dos
barras iniciales**, reinterpretada como ruta local bajo la carpeta del usuario.
Esa carpeta no existe; el ZK real sí, en la UNC. Lo roto era la ruta grabada en
el libro, no el archivo.

**No lo introdujo la migración.** `xl/externalLinks/*` y
`xl/_rels/workbook.xml.rels` son byte a byte idénticos a los del XLSM
productivo — la migración solo reescribió `xl/worksheets/sheet1.xml`. El libro
productivo tiene hoy exactamente el mismo vínculo con la misma ruta rota.

## 3. Los dos vínculos

| | `[1]` | `[2]` |
|---|---|---|
| Parte | `xl/externalLinks/externalLink1.xml` (619 B) | `xl/externalLinks/externalLink2.xml` (8.751.892 B) |
| Su `.rels` | `…/_rels/externalLink1.xml.rels` | `…/_rels/externalLink2.xml.rels` |
| Relación en el workbook | `rId2` | `rId3` |
| `Override` en `[Content_Types].xml` | sí | sí |
| Destino grabado | `C:\Users\COMPUTER\Downloads\LISTA DE PRECIOS 25-01-27.xlsx` | `C:\Users\Intel\Documents\192.168.2.30\…\ZK_ORDENAMIENTO.xlsx` |
| ¿El destino existe en este equipo? | **No** (`C:\Users\COMPUTER` no existe) | **No** (ruta UNC mutilada) |
| Hojas cacheadas | `Hoja1`, `Hoja2` | `CONSULTA`, `SISTEMAS`, `TOTAL_ZK` |

El grueso del tamaño de la candidata 1 era la caché de `[2]`: 8,75 MB sin
comprimir con las 18.280 filas de `TOTAL_ZK` congeladas dentro del libro.

## 4. Quién usaba cada uno

Barrido de **todas** las partes del paquete — celda por celda con
`calc_chain.iter_cells` (que trata bien las celdas autocontenidas), más tablas,
nombres definidos, validaciones de datos, formatos condicionales, `Override`s,
relaciones — y del **VBA descomprimido con `oletools`**, no de sus bytes.

| Vínculo | En el XLSM productivo | En la candidata 1 |
|---|---|---|
| `[1]` LISTA DE PRECIOS | 1 uso: el nombre definido `Tabla1`. **Cero celdas.** | Idéntico: 1 uso, el mismo nombre. |
| `[2]` ZK_ORDENAMIENTO | **7.560 usos**: 7.559 celdas de `CK` + la fórmula de columna calculada de `VIGENTE`. | **1 uso**: la fórmula de columna calculada de `VIGENTE`. |

El paquete no tiene `connections.xml`, ni `queryTables`, ni cachés de tablas
dinámicas, ni dibujos, ni gráficos, ni imágenes. Los 7 hipervínculos de la hoja
son `mailto:`.

### 4.1 El uso que quedaba vivo: la columna calculada de la tabla

```
xl/tables/table1.xml → <tableColumn id="90" name="VIGENTE">
  <calculatedColumnFormula>
    IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A2,"0"),[2]TOTAL_ZK!$A:$I,9,0))
  </calculatedColumnFormula>
```

`<calculatedColumnFormula>` **no es la fórmula de las celdas**: es la que Excel
vuelve a escribir en la columna cada vez que se agrega una fila a la tabla.
Sobrevive intacta a migrar las celdas a valor, porque vive en la definición de
la tabla, no en la hoja.

Eso tenía dos consecuencias, y la segunda es más grave que el aviso:

1. el vínculo a ZK seguía teniendo un usuario, así que **no era obsoleto**;
2. **la migración a valores no era duradera**: la primera fila nueva de la tabla
   habría reintroducido la fórmula heredada en CJ, CK y CL — las tres columnas
   la conservaban — reactivando de paso el `VLOOKUP` al vínculo roto.

Las de `AVANCE` y `FT. WEB` no tocan ningún vínculo, pero reinyectan la
redacción legacy (`"Falta medidas, "`), que es justo lo que la migración vino a
eliminar.

## 5. Por qué `Tabla1` era obsoleto y seguro de eliminar

`Tabla1` es un nombre definido de ámbito de libro:

```xml
<definedName name="Tabla1">[1]Hoja1!$C$5:$E$48</definedName>
```

Apunta a un rango de la `Hoja1` del vínculo `[1]`. La evidencia de que estaba
muerto, punto por punto:

| Dónde se buscó | Resultado |
|---|---|
| Celdas de `BD_PRODUCTOS` (7.622 filas × 90 columnas) | **0 usos.** En el productivo hay 22.555 fórmulas, todas en `CJ:CL`, y **ninguna** referencia `[1]`; en la candidata no hay ninguna fórmula. |
| `xl/tables/table1.xml` (las 90 columnas y sus 3 fórmulas de columna calculada) | 0 usos |
| Otros nombres definidos | solo `_xlnm._FilterDatabase`, que apunta a `BD_PRODUCTOS!$A$1:$CL$7623` |
| Validaciones de datos y formatos condicionales | 0 usos |
| Conexiones, `queryTables`, tablas dinámicas | **no existen** en el paquete |
| VBA (10 módulos, descomprimidos) | 0 usos. Las dos macros reales (`FiltrarMasivo`, `FiltrarMasivoExacto`) solo hacen filtro avanzado sobre `BD_PRODUCTOS` |
| GTG.BIDATA (backend) | No usa nombres definidos: resuelve hoja y tabla **por relación** y columnas **por encabezado** (`column_mapping.build_column_map`) |

Dos argumentos más, independientes del barrido:

- **Ya estaba roto.** `[1]` apunta a `C:\Users\COMPUTER\Downloads\…`, la carpeta
  de descargas de otro equipo. Cualquier fórmula que hubiera usado `Tabla1` no
  habría devuelto un valor, sino un error. Eliminar un nombre que solo puede
  fallar no quita ninguna función viva.
- **Es local al libro.** Un nombre definido pertenece al archivo que lo declara.
  Su eliminación no puede afectar a `ZK_ORDENAMIENTO.xlsx` ni a ningún otro
  archivo de la carpeta productiva.

Riesgo residual, dicho explícitamente: no se puede demostrar desde aquí que
**ningún tercer libro** referencie `Tabla1` de este archivo a través de un
vínculo hacia él. Si existiera, ya estaría recibiendo un error hoy, porque el
rango que `Tabla1` resuelve no existe. La validación manual del usuario
confirmó que no hay ninguna función visible afectada.

## 6. La regla de eliminación, sin puerta trasera

`external_links_service` clasifica cada vínculo en:

| Clasificación | Significa |
|---|---|
| `EXTERNAL_LINK_STILL_REQUIRED` | Lo usa al menos una **celda** con fórmula. |
| `EXTERNAL_LINK_PARTIALLY_REFERENCED` | Ninguna celda lo usa, pero sí una fórmula de columna calculada, un nombre definido, una validación o un formato condicional. |
| `EXTERNAL_LINK_OBSOLETE_AFTER_MIGRATION` | **Nadie** lo usa. |
| `EXTERNAL_LINK_INDETERMINATE` | No se pudo determinar (relación ausente, parte ausente, sin destino). |

**`build_package_without_link` elimina únicamente los clasificados como
`OBSOLETE_AFTER_MIGRATION`, sin excepción ni parámetro que lo relaje.**

`PARTIALLY_REFERENCED` no es "casi obsoleto": es un vínculo con usuarios vivos.
Borrarlo dejaría esas referencias apuntando a un índice `[n]` inexistente.

El camino para eliminar uno parcialmente referenciado es **quitar antes sus
referencias y volver a auditar**:

```
audit()  → PARTIALLY_REFERENCED  → (eliminar está prohibido)
   ↓ quitar_formulas_de_columna_calculada() / quitar_nombre_definido()
audit()  → OBSOLETE_AFTER_MIGRATION → build_package_without_link()
```

La clasificación **se gana resolviendo referencias, nunca declarándola**. Una
versión intermedia de este módulo tuvo un parámetro `permitir_parcial` que
ampliaba las clasificaciones aceptadas: contradecía la regla que el propio
módulo documenta y convertía una garantía en una bandera. **Se eliminó**, y
`test_no_existe_ninguna_forma_de_eliminar_un_vinculo_no_obsoleto` inspecciona la
firma y el cuerpo de la función para que no vuelva.

## 7. Qué se eliminó de la candidata 2

Partiendo de la **candidata 1** (no se repitió la migración CJ/CK/CL), en tres
pasos, cada uno condicionado a que la auditoría del momento lo permitiera.

**Paso 1 — quitar las referencias** (deja los dos vínculos sin usuarios):

- las **tres** `<calculatedColumnFormula>` de `xl/tables/table1.xml`: `AVANCE`,
  `VIGENTE` y `FT. WEB`;
- el nombre definido `Tabla1` de `xl/workbook.xml`.

**Pasos 2 y 3 — eliminar cada vínculo**, del índice mayor al menor (así el que
queda conserva su número), reauditando antes de cada uno:

| Elemento | `[2]` ZK | `[1]` LISTA DE PRECIOS |
|---|---|---|
| Parte `externalLinkN.xml` | eliminada | eliminada |
| Su `.rels` | eliminada (cascada) | eliminada (cascada) |
| `<Relationship>` en `workbook.xml.rels` | `rId3` | `rId2` |
| `<Override>` en `[Content_Types].xml` | eliminado | eliminado |
| `<externalReference>` en `workbook.xml` | eliminado | eliminado |

Al quedar vacío, se eliminó también el contenedor `<externalReferences>`: un
contenedor vacío es XML válido, pero Excel sigue tratando el libro como "con
vínculos".

Todo por **corte de bytes**, sin reserializar: `<Types>` y `<Relationships>`
conservan su forma exacta, que es lo que Power Query exige
([XML_WRITER_PROTOTYPE.md](XML_WRITER_PROTOTYPE.md) §14). Sin
`openpyxl.save()`, sin Excel, sin COM.

### Qué NO se tocó

`xl/worksheets/sheet1.xml` (byte a byte idéntica a la candidata 1),
`xl/vbaProject.bin`, `xl/sharedStrings.xml`, `xl/styles.xml`,
`xl/theme/theme1.xml`, `xl/printerSettings/*`, `customXml/*`, `docProps/*`,
`_rels/.rels`, `xl/worksheets/_rels/sheet1.xml.rels`, el `ref="A1:CL7623"` de
la tabla, sus 90 `<tableColumn>` con nombres y estilos, y el nombre definido
`_xlnm._FilterDatabase`.

**`x15ac:absPath` se conservó a propósito.** Es la carpeta donde Excel guardó el
libro por última vez (`\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\`).
No es un vínculo, no provoca ningún aviso, y Excel la usa para resolver rutas
relativas. Aparece en el productivo y en las dos candidatas.

## 8. Diferencias exactas: candidata 1 → candidata 2

**21 entradas → 17.** Agregadas: ninguna. **13 de las 17 entradas comunes son
byte a byte idénticas.**

| | Entradas |
|---|---|
| Eliminadas (4) | `xl/externalLinks/externalLink1.xml`, `…/externalLink2.xml` y sus dos `.rels` |
| Modificadas (4) | `xl/workbook.xml` (1.403 → 1.238 B), `xl/_rels/workbook.xml.rels` (1.270 → 962 B), `[Content_Types].xml` (1.912 → 1.614 B), `xl/tables/table1.xml` (7.993 → 7.252 B) |

| | Archivo | SHA-256 | Bytes |
|---|---|---|---|
| Candidata 1 | `…_VALIDACION_20260824_173207.xlsm` | `CE92488527EA1FCE1F9BED9BAFFCC1501F3139AA3415951DA15CBC7FB8DBE506` | 3.521.341 |
| **Candidata 2** | `…_VALIDACION_2_SIN_VINCULOS_20260825_085048.xlsm` | `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8` | 2.444.656 |

−1.076.685 bytes, casi todos la caché de ZK.

## 9. Verificación automática de la candidata 2

**48 comprobaciones** (`scripts/generar_candidata_sin_vinculos.py`): **47 en
verde y 1 en rojo, esperada y demostrada** (ver abajo).

ZIP válido, sin entradas corruptas ni duplicadas · cero referencias colgantes ·
cero huérfanos de vínculo · forma OPC válida · **cero vínculos externos** · cero
partes `externalLinks` · sin `<externalReference>`, sin relación y sin
`Override` de vínculo · sin el nombre `Tabla1` · conserva `_FilterDatabase` ·
**cero rastros de `ZK_ORDENAMIENTO`, `TOTAL_ZK`, `VLOOKUP`, `[1]` o `[2]` en
todo el paquete** · cero fórmulas en toda la hoja · cero
`calculatedColumnFormula` · tabla `data` `A1:CL7623` con sus 90 columnas ·
**hoja byte a byte idéntica a la candidata 1** · **CI idéntica celda por
celda** · **CJ/CK/CL idénticas celda por celda** · 7.623 filas · `BY4060` =
`Regletas - Disco de 40T` · `data_only=True` == `data_only=False` · VBA idéntico
· estilos, sharedStrings, tema y printerSettings idénticos · solo cambiaron las
4 partes previstas · **backend aislado: 7.622 productos, índices Modelo/SKU
7.622/7.622, SKU 24928 resuelve**.

**Un `FAIL` esperado y demostrado:** `componentes_protegidos_preservados` de
`temp_verification_service`, que protege `xl/externalLinks/` a propósito — un
guardado normal jamás debe tirar un vínculo. **No se debilitó esa
comprobación**: el script exige que la única diferencia crítica sean exactamente
esas partes de vínculo (`solo_fallo_esperado_de_verify_temp`).

## 10. Validación manual en Microsoft Excel — APROBADA (2026-08-25)

El usuario abrió la candidata 2 y confirmó:

- **sin aviso de reparación**;
- **sin ventana «Modificar vínculos»**;
- **sin solicitud de actualizar vínculos**;
- CJ/CK/CL sin fórmulas · CI intacta · tabla `data` `A1:CL7623` · `BY4060`
  correcto · filas representativas correctas · proyecto VBA presente · sin
  `#REF!` ni `#N/A`;
- **ninguna función visible afectada** por la eliminación de LISTA DE PRECIOS ni
  del nombre `Tabla1`.

Cerró la copia sin guardar.

## 11. Producción

**No fue modificada en ningún momento.** Hashes verificados antes, durante y
después, tres veces de forma independiente:

| | SHA-256 | Bytes | Modificado |
|---|---|---|---|
| `Información de datos técnicos.xlsm` | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` | 3.624.655 | 2026-08-24 15:22:52 |
| `ZK_ORDENAMIENTO.xlsx` | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` | 1.734.005 | 2026-08-22 13:32:57 |

La operación `8ae16752a9394df2aec88aa5e1c75007` (fase 1) cerró en
`READY_FOR_MANUAL_VALIDATION`. La candidata 1 se conserva íntegra como
evidencia.

**Actualización del 2026-08-25:** tras la validación manual, el usuario
autorizó aplicar la candidata 2, y así se hizo — operación
`49f509c37cb24791a35def13788c7798`, `COMPLETED`. El hash productivo vigente es
ahora `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8`; el
estado anterior quedó respaldado y verificado en
`backups/migracion_cjckcl_20260825_125846/`. ZK no se tocó.

## 12. Archivos

| Archivo | Rol |
|---|---|
| `backend/app/services/external_links_service.py` | Auditoría, clasificación, recortes (`quitar_formulas_de_columna_calculada`, `quitar_nombre_definido`) y eliminación quirúrgica. |
| `backend/tests/test_external_links_service.py` | 25 pruebas. |
| `backend/scripts/generar_candidata_sin_vinculos.py` | Generación de la candidata 2 y sus 48 comprobaciones. Reejecutable con `--solo-verificar <ruta>`. |
| `reports/global_calculated_columns_migration/8ae16752…/candidata_2_sin_vinculos.json` | Reporte de la operación. |

## 13. Consecuencia para la fase 2

**Ejecutada el 2026-08-25.** Se aplicó el paquete de la **candidata 2** — con
las columnas migradas a valor, sin las `calculatedColumnFormula` que las
reinyectarían y sin los dos vínculos externos. Aplicar el de la candidata 1
habría dejado el libro productivo con el aviso de vínculos y con la migración
reversible por la primera fila nueva.

Sigue sin existir endpoint ni botón productivo, y
`test_no_existe_ningun_endpoint_que_reemplace_produccion` sigue en verde: la
ruta es un script de consola con confirmación explícita,
`backend/scripts/aplicar_candidata_a_produccion.py`.
