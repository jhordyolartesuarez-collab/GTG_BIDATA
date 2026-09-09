# Incidente: calcChain obsoleta en el XLSM productivo (2026-08-24)

Cronología completa de un incidente real detectado, diagnosticado y resuelto
en la misma sesión. Ver también
[CALCCHAIN_SANITIZATION.md](CALCCHAIN_SANITIZATION.md) (el mecanismo que lo
corrigió permanentemente) y
[ADMINISTRATIVE_RECONCILIATION.md](ADMINISTRATIVE_RECONCILIATION.md) (el
incidente previo, no relacionado, que precedió a este el mismo día).

## Resumen ejecutivo

Un guardado real correcto dejó tres entradas obsoletas en la caché de cálculo
(`xl/calcChain.xml`) del XLSM productivo. Microsoft Excel lo detectó al abrir
el archivo y lo reparó automáticamente, sin pérdida de datos. Se diagnosticó
la causa exacta (una línea de código), se corrigió el escritor para que no
vuelva a ocurrir, se validó una copia saneada y, tras autorización explícita
y revisión manual, se aplicó el saneamiento al archivo productivo real.

**Ningún producto, fórmula, valor, macro ni tabla se perdió en ningún momento.**

## Línea de tiempo

| Hora | Evento |
|---|---|
| 10:51 | Guardado real sobre `BY4060` falla en el reemplazo (`WinError 5`, archivo abierto en Excel) — incidente NO relacionado, ver `EXTERNAL_AUDIT_LOG.md` |
| 11:00 | Excel guarda el libro localmente; introduce por primera vez `xl/calcChain.xml` (el archivo nunca la había tenido) |
| 12:38 | El usuario resuelve la conciliación pendiente desde el Centro (`NOT_APPLIED_SOURCE_INTACT`) |
| 12:39–12:40 | Commit nuevo `2fa193bdb1574054b8bb0a4d12c2ace9`: `EDIT`, `BY4060 → "Regletas - Disco de 40T"`, **COMPLETED** |
| 12:41 | El usuario abre el XLSM en Excel: *"Excel pudo abrir el archivo reparando o quitando el contenido que no se podía leer… Registros quitados: Fórmula de /xl/calcChain.xml parte"* |
| 12:41–13:34 | Investigación forense de solo lectura: auditoría completa de las 22.558 entradas, comparación de paquete OPC, causa raíz localizada en `xlsm_xml_writer.py` |
| 13:34 | `MAINTENANCE_LOCK` activado (`b3782bc2a4634a13a18166cefb136a84`) — guardados normales bloqueados |
| — | Corrección del escritor + 23 pruebas de regresión nuevas |
| — | Copia saneada generada y validada automáticamente (26/26 comprobaciones) |
| — | **Revisión manual del usuario en Microsoft Excel: sin aviso de reparación** |
| 15:22–15:23 | Autorización explícita → saneamiento productivo (`35a3153cb1f742e49dcf2ffe96d76041`), **COMPLETED** |
| 15:23:37 | `MAINTENANCE_RELEASED` (`f3317060d99d4a5b97d6d731bf0eb722`) — guardados normales habilitados |

## Diagnóstico técnico completo

### Clasificación

`CALCCHAIN_OBSOLETO_CON_DATOS_INTACTOS`.

### Auditoría de la cadena de cálculo (estado previo al saneamiento)

De 22.558 entradas: **22.555 válidas, 3 inválidas** — las tres por el mismo
motivo, `CELDA_SIN_FORMULA`:

| Entrada | Hoja | Motivo | Contenido real de la celda |
|---|---|---|---|
| `CJ4060` | BD_PRODUCTOS (sheetId=2) | celda sin fórmula | vacía (AVANCE) |
| `CK4060` | BD_PRODUCTOS (sheetId=2) | celda sin fórmula | `VIGENTE` (texto) |
| `CL4060` | BD_PRODUCTOS (sheetId=2) | celda sin fórmula | `SI` (texto) |

Cero duplicados, cero índices de hoja inválidos, XML bien formado. Las tres
corresponden exactamente a la única fila que tocó el commit (4060) y a las
tres columnas calculadas del proyecto (CJ/CK/CL).

### Por qué el log de Excel solo reportó una parte

```
<removedRecords>
  <removedRecord>Registros quitados: Fórmula de /xl/calcChain.xml parte
                  (Propiedades de cálculo)</removedRecord>
</removedRecords>
```

Un único `removedRecord`, sin mención de hojas, VBA, dibujos ni relaciones.
El log de Excel es exhaustivo: si hubiera daño estructural adicional, lo
habría listado.

### Causa raíz

`backend/app/services/xlsm_xml_writer.py`, función `write_plan`. La
eliminación de `xl/calcChain.xml` vivía dentro de una condición que solo se
cumple cuando la operación agrega filas:

```python
if appended_rows_xml:                    # solo ADD/MIXED
    removals.add("xl/calcChain.xml")
```

Pero **toda** operación que toca una fila existente pasa por
`_recompute_calculated_cells_for_row`, que reemplaza CJ/CK/CL (fórmula →
valor) sin importar el modo. En un `EDIT` puro (como el commit de las 12:39,
0 altas) esa condición nunca se cumplía: la cadena se copiaba byte a byte al
paquete de salida mientras la hoja perdía las tres fórmulas debajo.

El incidente no había ocurrido antes porque, hasta las 11:00 de ese mismo
día, el archivo productivo **nunca había tenido** `calcChain.xml` — ninguna
versión escrita por GTG.BIDATA la incluía. Fue Excel quien la introdujo al
guardar localmente, y el primer commit `EDIT` posterior fue el que dejó las
tres entradas colgando.

### Prueba de que el reemplazo no tocó nada más

Entre la versión de las 11:00 (con calcChain, sin el cambio de BY4060) y la
de las 12:40 (con el cambio, con calcChain obsoleta), **solo cambió
`xl/worksheets/sheet1.xml`** (−34 bytes). `xl/calcChain.xml` tenía el mismo
CRC32 y el mismo tamaño (470.839 bytes) en ambas versiones: no fue alterada,
fue conservada intacta mientras la hoja cambiaba debajo — exactamente lo que
predice la causa raíz.

### Integridad verificada antes del saneamiento

| Componente | Resultado |
|---|---|
| VBA (`xl/vbaProject.bin`) | Idéntico byte a byte, cabecera OLE válida |
| Tabla `data` | Idéntica (`A1:CL7623`, 90 columnas) |
| Vínculos externos 1 y 2 | Idénticos |
| Estilos, tema, `workbook.xml` | Idénticos |
| `sharedStrings.xml` | Idéntico |
| Dibujos, gráficos, OLE | El paquete no los contiene (ninguno en ninguna versión) |
| Fórmulas compartidas | 0 grupos huérfanos antes y después; maestros `CJ4026`/`CL4026` intactos |
| Productos | 7.622, sin cambios |
| ZK | Sin cambios desde el 2026-08-22 |

## Corrección aplicada

Ver [CALCCHAIN_SANITIZATION.md](CALCCHAIN_SANITIZATION.md) para el mecanismo
completo. En resumen:

1. **Escritor corregido**: la eliminación de `calcChain.xml` pasó a ser
   incondicional (si existe en el origen, se elimina siempre), no solo en
   ADD/MIXED.
2. **Red de seguridad**: `temp_verification_service.verify_temp` audita ahora
   la coherencia de la cadena de cálculo antes de permitir cualquier
   reemplazo — un temporal con entradas obsoletas produce
   `TEMP_VERIFICATION_FAILED`, nunca reemplaza.
3. **Saneamiento del archivo ya afectado**: operación administrativa
   `CALCCHAIN_SANITIZATION`, con backup, precheck triple, verificación
   exhaustiva, reemplazo atómico y rollback automático si algo falla.

## Resultado final

| | |
|---|---|
| Hash antes del saneamiento | `43EFC5F529D25C3D7FC45D494C3EBCCFDCAACCAA25D5195E80325F866D91A0AA` |
| **Hash productivo verificado actual** | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` |
| Backup del estado previo | `Información de datos técnicos_backup_20260824_152249_732654.xlsm` |
| Operación de saneamiento | `35a3153cb1f742e49dcf2ffe96d76041` — `CALCCHAIN_SANITIZATION` — **COMPLETED** |
| Bloqueo de mantenimiento | `b3782bc2a4634a13a18166cefb136a84` (`MAINTENANCE_LOCK`) → `f3317060d99d4a5b97d6d731bf0eb722` (`MAINTENANCE_RELEASED`) |
| `BY4060` | `"Regletas - Disco de 40T"` (el cambio productivo se conserva) |
| `CJ4060` / `CK4060` / `CL4060` | valores puros, sin `<f>` (`""` / `"VIGENTE"` / `"SI"`) |
| `calcChain.xml` en el archivo real | Ausente, sin referencias huérfanas |
| Revisión manual en Excel | Confirmada por el usuario: abre sin aviso de reparación |

## Lecciones

- Una condición de eliminación de partes derivadas de fórmulas debe evaluarse
  sobre "¿alguna fórmula cambió?", no sobre "¿este modo de operación suele
  cambiar fórmulas?". El primer criterio es correcto por construcción; el
  segundo es una aproximación que puede quedar desactualizada en cuanto
  aparece un modo nuevo o una condición nueva (como que el archivo adquiriera
  una parte que antes nunca tenía).
- El log de reparación de Excel es una fuente de diagnóstico fiable y
  suficiente: un solo `removedRecord` bastó para acotar el problema a una
  sola parte del paquete, sin necesidad de asumir daño estructural adicional.
- Separar el bloqueo de **mantenimiento** (se sabe qué pasa, se está
  corrigiendo) del bloqueo de **reconciliación** (el estado es incierto, hay
  que investigarlo) evitó abrir una "operación incierta" falsa sobre datos
  que en realidad estaban perfectamente identificados.
