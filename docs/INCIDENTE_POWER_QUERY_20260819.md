# Incidente 2026-08-19 — Power Query deja de reconocer el XLSM productivo

**Estado: CERRADO.** Compatibilidad productiva con Power Query validada manualmente el 2026-08-19 a las 17:48.

## Resumen

Power Query dejó de reconocer `Información de datos técnicos.xlsm` a través de la ruta SMB. El fallo se manifestó en dos formas sucesivas, con dos causas distintas pero de la misma familia: **el paquete OPC era válido para ElementTree y para `System.IO.Packaging`, pero no para Power Query.**

| # | síntoma | causa |
|---|---|---|
| 1 | `No se puede reconocer la entrada como documento de Excel válido. Detalles: Binary` | Se eliminó `xl/calcChain.xml` del ZIP pero se conservaron sus dos referencias: el `Override` de `[Content_Types].xml` y la `Relationship` de `xl/_rels/workbook.xml.rels` |
| 2 | `No se encuentra la etiqueta Types requerida. línea 2, posición 2` | Al quitar esas referencias se reserializó `[Content_Types].xml` con `ElementTree`, que movió la raíz a un prefijo: `<ns0:Types xmlns:ns0="…">` en vez de `<Types xmlns="…">` |

Ambas causas están explicadas en detalle en `XML_WRITER_PROTOTYPE.md` sección 14.

## Cronología

| fecha/hora | hash resultante | qué pasó |
|---|---|---|
| 2026-08-07 | — | `xlsm_xml_writer.py:352` empieza a eliminar `xl/calcChain.xml` sin limpiar sus referencias. Defecto **latente** |
| 2026-08-08 → 08-13 | — | No se dispara: los paquetes de origen ya no traían `calcChain.xml`, así que no había nada que eliminar |
| 2026-08-13 16:59 | — | Un guardado manual con Excel reintroduce `calcChain.xml` (22 entradas) |
| 2026-08-19 12:16 | `422D965B…` | Alta de 13 filas (7.578 → 7.591). Primera vez que el camino defectuoso se ejecuta de verdad. **Fallo 1** |
| 2026-08-19 16:01 | `CA6B8076…` | Operación `4a48b51837904a57b10023e129ce1936`: quita las referencias colgantes, pero reserializa. **Fallo 2** |
| 2026-08-19 17:48 | `CA286F25…` | Operación `97740028f7ef4b6c89191b338578915e`: repone la forma textual de `[Content_Types].xml`. **Resuelto** |

## Cómo se demostró

No bastaba con que el XML fuese válido: la única prueba concluyente era Power Query. Se construyeron sondas idénticas salvo por el detalle en estudio, y se validaron a mano:

| sonda | qué aislaba | Power Query |
|---|---|---|
| `SONDA_A_CONTROL` | copia hash-idéntica del productivo roto | falla |
| `SONDA_B_SIN_HUERFANAS` | igual, menos las dos referencias colgantes (corte de bytes) | **abre** |
| `SONDA_C_COMPATIBLE_POWER_QUERY` | generada desde el productivo con `<ns0:Types>`, reponiendo la forma | **abre** |
| `SONDA_D_RESULTADO_ESPERADO` | resultado exacto del ensayo de la operación final | **abre** |

La comparación A/B fijó la primera causa; la comparación de las cuatro raíces textuales de `[Content_Types].xml` fijó la segunda. `System.IO.Packaging` (WindowsBase) detectó la referencia huérfana pero **aceptó sin queja** la raíz prefijada: por eso las comprobaciones de forma son textuales, sobre los bytes.

## Correcciones (todas en `app/utils/xlsx_package.py`)

Commits: `8e97d8a`, `d0cd202`, `3c7579e`. Preparación de las operaciones: `f387a78`.

1. **Coherencia como invariante del resultado.** Tras aplicar `replacements` y `removals`, ningún `Override` ni relación interna puede apuntar fuera del conjunto final de partes. Vale para cualquier parte, no solo `calcChain.xml`. Incluye la eliminación en cascada del `.rels` propio de una parte eliminada y el saneo de lo que ya viniera roto del origen.
2. **Cirugía de bytes, nunca reserialización.** Los nodos que sobran se recortan por su tramo exacto de bytes; declaración, saltos de línea, raíz, namespace por defecto, orden y comillas de los atributos salen idénticos al origen.
3. **Guardián textual de forma.** `incompatibilidades_de_forma()` exige, sobre los bytes, raíz `<Types` / `<Relationships` con `xmlns` por defecto. `build_package_with_replacements()` falla en vez de publicar.
4. **Aislamiento de pruebas.** La fixture `copia_real` de `test_actualizar_data_service` usaba producción mutable tal cual, así que medía el estado del archivo productivo en vez del comportamiento del código. Ahora reensambla la copia y verifica que el origen es válido antes de usarlo.

## Verificación final del paquete productivo

```
sha256                  : CA286F25788E5648E57D319FF47BBD4BC7CC3B1C7096D260B94AB86E8716837C
bytes / modificado      : 3.603.748 / 2026-08-19 17:47:45
referencias huerfanas   : 0
incompatibilidades forma: 0
raiz [Content_Types]    : <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
raiz workbook.xml.rels  : <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
ns0: presente           : False        macroEnabled : True
ZIP entradas / testzip  : 21 / None    compresion: [8]  duplicados: 0
vbaProject.bin          : 37.376 bytes  sha256 603d37dbc8f7be3c…  (idéntico durante todo el incidente)
dimension               : A1:CO7591
tabla ref / autoFilter  : A1:CL7591 / A1:CL7591
_xlnm._FilterDatabase   : BD_PRODUCTOS!$A$1:$CL$7591
filas fisicas           : 7.591 (1..7591, sin duplicados)
hojas                   : ['BD_PRODUCTOS']
formulas / compartidas  : 22.567 / 15.001
```

Validación funcional: desde un libro en blanco, *Datos > Obtener datos > Desde un libro* sobre la ruta SMB. El navegador lista `data` y `BD_PRODUCTOS`, y `BD_PRODUCTOS` muestra vista previa de columnas y registros sin `DataFormat.Error`.

## Recuperación disponible

| operación | respaldo | hash al que revierte |
|---|---|---|
| `97740028f7ef4b6c89191b338578915e` | `…_backup_20260819_174743_812523.xlsm` | `CA6B8076…` (forma `<ns0:Types>`, Power Query falla) |
| `4a48b51837904a57b10023e129ce1936` | `…_backup_20260819_160116_643573.xlsm` | `422D965B…` (referencias colgantes, Power Query falla) |

Ambos respaldos existen y son ZIP íntegros. **Ninguno de los dos estados anteriores es utilizable por Power Query**: revertir solo tiene sentido para recuperar datos, nunca para restablecer la compatibilidad.

```
python scripts/reparar_referencias_opc.py --analizar
python scripts/reparar_referencias_opc.py --reponer-forma --usuario NOMBRE
python scripts/reparar_referencias_opc.py --rollback OPERATION_ID
```

## Lecciones que quedan en el código

- Eliminar una parte OPC obliga a eliminar sus referencias. Cubierto por `referencias_colgantes()` y sus pruebas.
- Editar una parte OPC se hace cortando bytes. Reserializar cambia la forma aunque no cambie el contenido. Cubierto por `incompatibilidades_de_forma()` y por pruebas textuales.
- **Que ElementTree o `System.IO.Packaging` acepten un paquete no significa que Power Query lo acepte.** La validación de compatibilidad se hace contra Power Query, con sondas que aíslen una sola variable.
- Una fixture que copia producción mutable mide el estado de producción, no el del código.
