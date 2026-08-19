# Migración del XLSM a una sola hoja: BD_PRODUCTOS

**Operación:** `CIERRE_FINAL_20260807_211140_867f00bf`
**Fecha de la auditoría y de la copia aislada:** 2026-08-07
**Estado:** copia aislada APROBADA · ejecución sobre producción PENDIENTE DE DECISIÓN (ver sección 9)

---

## 1. Motivo

Es la meta final ya confirmada por el usuario el 2026-08-04 y documentada desde entonces en
`CLAUDE.md` ("Arquitectura objetivo final") y en `docs/ARQUITECTURA_PROPUESTA.md` sección 21:
las ocho hojas auxiliares del libro tienen hoy un equivalente vivo dentro de GTG.BIDATA, así
que dejan de tener función dentro del Excel.

| Hoja eliminada | Equivalente en GTG.BIDATA |
|---|---|
| `Hoja1` | validación automática de duplicados |
| `FILTRO_PK` (+ sus macros) | búsqueda masiva por Modelo/SKU |
| `LOG_GESTION` | historial externo (`data/bd_mejorada_meta.sqlite3`) |
| `AUX_DASHBOARD` | servicios de validación/completitud del backend |
| `RESUMEN_DASH` | agregaciones dinámicas (`/api/dashboard/complete`) |
| `DASHBOARD` | página principal responsive |
| `INSTRUCCIONES_DASH` | sección de Ayuda |
| `COMPLETITUD` | módulo de productos pendientes |

El libro reducido conserva `BD_PRODUCTOS` completa: 7.571 productos, 90 columnas (A:CL),
tabla estructurada `data` y los encabezados reales.

## 2. Formato conservado

El resultado **sigue siendo `Información de datos técnicos.xlsm`**. El content type del libro
se mantiene en `application/vnd.ms-excel.sheet.macroEnabled.main+xml`.
**No se convierte a XLSX en esta fase** (ver sección 10).

## 3. Auditoría de dependencias (primera fase, obligatoria)

Ejecutada con `sheet_migration_service.audit()` sobre una copia local del XLSM productivo.
Solo lectura: no se ejecutaron macros, no se usó COM, no se usó `openpyxl.save()`.

### 3.1 Dirección de las dependencias — favorable

| Hoja | Fórmulas | Referencia a otras hojas |
|---|---|---|
| **BD_PRODUCTOS** | 7.832 | **ninguna hoja local**; 15.134 referencias a `[2]` = `ZK_ORDENAMIENTO.xlsx` |
| Hoja1 | 7.579 | ninguna |
| FILTRO_PK | 0 | ninguna |
| LOG_GESTION | 886 | ninguna |
| AUX_DASHBOARD | 107.492 | BD_PRODUCTOS (37.894), LOG_GESTION (15.158) |
| RESUMEN_DASH | 14.475 | AUX_DASHBOARD (14.474) |
| DASHBOARD | 10 | LOG_GESTION (2), RESUMEN_DASH (8) |
| INSTRUCCIONES_DASH | 0 | ninguna |
| COMPLETITUD | 516 | AUX_DASHBOARD (513) |

**Resultado decisivo:** las ocho hojas dependen de BD_PRODUCTOS, pero **BD_PRODUCTOS no
depende de ninguna de ellas**. Su única dependencia externa es el vínculo a ZK
(`externalLink2`), que se conserva intacto. Por tanto el criterio de detención de la
sección 8 del encargo ("si eliminar una hoja puede afectar BD_PRODUCTOS") **no se dispara**.

### 3.2 Nombres definidos

| Nombre | Ámbito | Destino | Decisión |
|---|---|---|---|
| `_xlnm._FilterDatabase` | `localSheetId=4` | `AUX_DASHBOARD!$A$1:$Y$7542` | **eliminado** con su hoja |
| `_xlnm._FilterDatabase` | `localSheetId=0` | `BD_PRODUCTOS!$A$1:$CL$7572` | **conservado** (índice 0 sigue siendo BD_PRODUCTOS) |
| `Tabla1` | global | `[1]Hoja1!$C$5:$E$48` | **conservado**: `[1]` es `externalLink1`, un LIBRO EXTERNO, no la hoja local `Hoja1` |

### 3.3 Elementos gráficos y controles

- `drawing1` → botón "FILTRAR" de `FILTRO_PK`: eliminado con su hoja.
- `drawing2` + `chart1..chart6` → los 6 gráficos de `DASHBOARD`: eliminados con su hoja.
- `xl/ctrlProps/`, `xl/activeX/`, `xl/media/`: no existen en este libro.
- `printerSettings2..5`: eliminados (pertenecen a hojas eliminadas). `printerSettings1`
  (BD_PRODUCTOS) se conserva byte a byte.

### 3.4 Hojas ocultas o muy ocultas

Ninguna: las 9 hojas están en `state=visible`.

### 3.5 `calcChain.xml`

235.822 celdas, con entradas de todas las hojas. **Se elimina por completo**, no se filtra:
el atributo `i` de una entrada se hereda de la anterior cuando se omite, así que un filtrado
parcial es propenso a producir una cadena sutilmente incorrecta. Excel la reconstruye al
abrir, y su eliminación ya estaba confirmada como benigna desde la Etapa 3
(`docs/XML_WRITER_PROTOTYPE.md` sección 14). Se retira también su relación (`rId15`) y su
`Override` de `[Content_Types].xml`. Efecto secundario: −4,8 MB.

### 3.6 Proyecto VBA — la única dependencia con riesgo real

`vbaProject.bin` (37.376 bytes) contiene **un módulo de documento por hoja**, ligado por el
`codeName` que cada hoja declara en su `<sheetPr>`:

| Hoja | `codeName` | Módulo VBA | Contenido |
|---|---|---|---|
| BD_PRODUCTOS | `Hoja2` | `Hoja2` | vacío |
| Hoja1 | *(sin `sheetPr`)* | — | — |
| FILTRO_PK | `Hoja8` | `Hoja8` | **`FiltrarMasivo`** |
| LOG_GESTION | `Hoja1` | `Hoja1` | vacío |
| AUX_DASHBOARD | `Hoja3` | `Hoja3` | vacío |
| RESUMEN_DASH | `Hoja4` | `Hoja4` | vacío |
| DASHBOARD | `Hoja5` | `Hoja5` | vacío |
| INSTRUCCIONES_DASH | `Hoja6` | `Hoja6` | vacío |
| COMPLETITUD | `Hoja7` | `Hoja7` | vacío |
| — | — | `ThisWorkbook` | vacío (sin auto-ejecución) |
| — | — | `Módulo1` | **`FiltrarMasivoExacto`** |

Las **dos únicas macros con código** hacen `ThisWorkbook.Sheets("FILTRO_PK")` — una
referencia **por nombre, resuelta en tiempo de ejecución**. No afectan la apertura del
archivo, pero quedan en código muerto: la hoja sobre la que operan deja de existir.

Al quedar una sola hoja, ocho módulos de documento se quedan sin anfitrión. **Esta hipótesis
quedó sin demostrar:** cuando se abrió el archivo en Excel apareció un aviso de reparación,
pero su mensaje señalaba una **fórmula compartida**, no el VBA — y esa causa está confirmada
y era preexistente al archivo productivo (sección 3.7). El VBA huérfano sigue siendo un
riesgo teórico no descartado; se reevaluará sobre el archivo ya saneado.

## 3.7 Fórmulas compartidas rotas — causa real del aviso de reparación

Encontrado al investigar el mensaje exacto de Excel: **«Registros quitados: Fórmula
compartida de /xl/worksheets/sheet1.xml»**. Como esta migración copia `sheet1.xml` byte a
byte, el defecto tenía que ser anterior. Confirmado comparando tres archivos:

| Archivo | Maestras compartidas | Seguidoras huérfanas |
|---|---|---|
| XLSM **local** (nunca escrito por la aplicación) | 264 | **0** |
| XLSM **productivo** (tras 2 commits reales) | 262 | **2 grupos, 122 celdas** |
| Migrado (hereda `sheet1.xml`) | 262 | 2 grupos, 122 celdas |

`CJ2` y `CL2` eran las celdas **maestras** de los grupos `CJ2:CJ65` y `CL2:CL65`. Los commits
del 2026-08-07 tocaron las filas 2, 3 y 4, y `_recompute_calculated_cells_for_row` reescribió
CJ/CK/CL de cada fila tocada como valor puro — destruyendo esas dos maestras y dejando 122
celdas seguidoras apuntando a una fórmula inexistente.

**Es un defecto del escritor XML, no de esta migración**, y está corregido en dos frentes:
prevención (`_set_cell_global` disuelve el grupo antes de reescribir una maestra) y curación
(`heal_orphan_shared_formulas`, expuesta aquí como `heal_shared_formulas=True`, apagada por
defecto). Detalle completo en `CLAUDE.md`, sección «DEFECTO DE PRODUCCIÓN: fórmulas
compartidas rotas por el escritor XML».

## 4. Método de eliminación

`backend/app/services/sheet_migration_service.py`, sobre la misma base que el escritor
quirúrgico de la Etapa 4:

1. Se **deduce** qué partes eliminar recorriendo las relaciones reales de cada hoja
   (`_rels` → tablas, dibujos, gráficos, `printerSettings`, recursivamente). Nunca desde una
   lista fija de nombres de archivo.
2. Se calcula la intersección con las partes que usa BD_PRODUCTOS. **Si hubiera una sola
   parte compartida, la migración se bloquea** (no ocurrió: la intersección es vacía).
3. Se reescriben únicamente 4 partes de texto: `xl/workbook.xml`,
   `xl/_rels/workbook.xml.rels`, `[Content_Types].xml` y `docProps/app.xml`.
4. Todo lo demás se copia **byte a byte** con
   `xlsx_package.build_package_with_replacements` — la misma utilidad que ya usaba el
   escritor de guardado seguro, sin reimplementar nada.

**Nunca** se llama `openpyxl.save()`, **nunca** se ejecuta una macro, **nunca** se usa COM,
**nunca** se modifica el archivo de origen.

### Criterios de detención implementados (no solo documentados)

`audit()` devuelve `blockers` y `migrate_to_single_sheet()` lanza `SheetMigrationError` si:

- BD_PRODUCTOS no existe en el libro;
- el libro contiene una hoja **no prevista** por la lista autorizada;
- alguna parte es usada a la vez por BD_PRODUCTOS y por una hoja a eliminar;
- BD_PRODUCTOS tiene fórmulas que referencian una hoja a eliminar;
- el destino coincide con el origen.

## 5. Resultado sobre la copia aislada — APROBADO

Origen `F877D0BA…5BE19A` (5.741.626 B, 50 entradas) → migrado `13FF2127…1FCE938` (3.596.035 B, 21 entradas).
El origen quedó **intacto** (hash idéntico después de migrar).

### 5.1 Integridad estructural

| Comprobación | Resultado |
|---|---|
| Extensión `.xlsm`, firma ZIP, `testzip()` | OK |
| Sin entradas duplicadas | OK |
| Todo el XML del paquete bien formado | OK |
| **Una sola hoja, de nombre exacto `BD_PRODUCTOS`** | OK |
| Sin relaciones huérfanas | OK |
| Sin `Override` de `[Content_Types].xml` a partes ausentes | OK |
| Sin nombres definidos de hojas eliminadas | OK |
| `calcChain.xml` y su relación ausentes | OK |
| Gráficos y dibujos ausentes | OK |
| Abre con `openpyxl` (`data_only` True y False, `keep_vba=True`) | OK |

### 5.2 Partes conservadas byte a byte

`xl/vbaProject.bin`, `xl/worksheets/sheet1.xml`, `xl/tables/table1.xml`,
`xl/sharedStrings.xml`, `xl/styles.xml`, `xl/externalLinks/externalLink2.xml`,
`customXml/item1.xml`, `xl/printerSettings/printerSettings1.bin`, `xl/theme/theme1.xml`.

### 5.3 BD_PRODUCTOS

**Comparación celda a celda contra el origen: 7.572 filas, 284.743 celdas no vacías, 0 diferencias.**
93 encabezados leídos (90 columnas de la tabla + CM/CN/CO vacías, igual que el origen).

### 5.4 Validación funcional con los servicios reales

Sobre copias locales aisladas (`EXCEL_PATH` de prueba verificado distinto del real):

| Área | Resultado |
|---|---|
| Carga de BD_PRODUCTOS | 7.571 productos en 4,7 s (vs. 8,66 s del libro de 9 hojas sobre SMB) |
| Mapa de columnas A:CL + 31 parejas Campo/Valor | OK |
| Producto por Modelo, incluido `8100B-S/24` (con `/`) | OK |
| Búsqueda individual, búsqueda masiva, listado paginado | OK |
| Validación Campo/Valor, AVANCE, FT.WEB | OK |
| **VIGENTE vía ZK** | `VIGENTE`, determinado |
| Dashboard consolidado | OK, 4,0 s |
| **ACTUALIZAR DATA** | OK, 3,5 s — 7.571 BD / 18.013 TOTAL_ZK / 8.863 SISTEMAS, 0 bloqueantes |
| Auditoría previa | 1 cambio no calculado detectado, correcto |
| Dry-run | `REPLACE_DISABLED`, archivo sin cambios |
| **COMMIT REAL sobre el libro de una hoja** | **`COMPLETED`**, 12 transiciones completas |
| Del commit: entradas ZIP alteradas | **solo `xl/worksheets/sheet1.xml`** |
| Del commit: VBA y nº de hojas | intactos |
| Invalidación de caché + relectura | valor nuevo visible |
| **Rollback desde el respaldo** | hash exacto restaurado, valor original recuperado |
| Historial externo | 2 operaciones registradas |

Esto responde afirmativamente al requisito de la sección 10 del encargo: **el escritor XML
funciona correctamente cuando el XLSM contiene una sola hoja**, y solo cambia el XML esperado.

## 6. Backup y rollback

- **Respaldo previo verificado** de los dos Excel productivos en
  `backups/cierre_final_20260807/`, con manifiesto JSON, hash SHA-256 comparado contra el
  origen y validación de ZIP. Hashes: XLSM `F877D0BA…5BE19A`, ZK `14233C2D…6DD3A36`.
- El pipeline de guardado seguro crea además su **propio** respaldo con marca de tiempo en
  cada commit, y `replace_service.rollback_from_backup` está probado devolviendo el archivo
  **byte a byte** a su estado previo (verificado en la sección 5.4).

## 7. Pruebas

`backend/tests/test_sheet_migration_service.py` — **18 pruebas nuevas**, todas en verde:

auditoría sin bloqueantes sobre el libro real · ninguna parte de BD_PRODUCTOS marcada para
eliminar · queda exactamente una hoja · el origen no se modifica · sigue siendo `.xlsm` con
su VBA · BD_PRODUCTOS byte a byte idéntica · conserva productos y encabezados · sin partes
ni `Override` ni relaciones huérfanas · sin nombres definidos de hojas eliminadas · XML bien
formado · abre en ambos modos de `openpyxl` · `remove_vba` apagado por defecto · `remove_vba`
deja un `.xlsm` válido sin proyecto VBA · `remove_vba` no altera BD_PRODUCTOS · rechaza
escribir sobre el origen · se detiene ante una hoja no autorizada · se detiene si falta
BD_PRODUCTOS · migrar dos veces es idempotente.

**Corrección de acoplamiento encontrada por esta migración:**
`temp_verification_service.EXPECTED_SHEET_COUNT = 9` habría hecho **fallar todos los commits**
después de la migración, sin que hubiera nada mal en el temporal. Se sustituyó por la
invariante real de un guardado — *el temporal debe tener la misma composición de hojas que su
origen* — que es válida antes y después de migrar. Cubierta por
`test_temporal_que_elimina_una_hoja_es_rechazado`.

`backend/tests/test_shared_formula_groups.py` — **8 pruebas nuevas** sobre el defecto de la
sección 3.7: detección de grupos huérfanos, reescritura de una maestra sin dejar huérfanas,
conservación del valor cacheado de cada seguidora (incluida la que ya estaba vacía), saneo de
un grupo ya roto, no-operación sobre una hoja sana, aislamiento entre grupos, ausencia de
huérfanos en el XLSM local de referencia, y una prueba de extremo a extremo que edita la fila
2 del libro real sano y comprueba que el guardado no rompe ningún grupo.
`test_worksheet_xml.py` ganó **3** por el `<v xml:space="preserve">`.

**Suite completa de backend: 741 recolectadas, 741 en verde, 0 fallos** (711 previas + 30
nuevas), ejecutada en 4 lotes contra copias locales de los archivos productivos.

## 8. Pérdidas esperadas y autorizadas

La funcionalidad de las ocho hojas deja de existir **dentro del Excel**. No se recrean hojas
vacías, no se conservan dashboards, logs ni filtros legacy dentro del libro reducido. Se
pierden también los 6 gráficos, el botón "FILTRAR" y las 3 tablas auxiliares
(`Tabla4`, `Tabla3`, `tblLogGestion`); la tabla `data` de BD_PRODUCTOS se conserva.

## 9. Ejecución sobre producción — PENDIENTE

**No ejecutada.** La copia aislada está aprobada en todo lo verificable sin Excel, pero la
apertura real mostró el aviso de reparación descrito en la sección 3.6.

Variantes generadas, pendientes de comprobación en Excel (todas conservan BD_PRODUCTOS con
**0 diferencias** celda a celda y dejan **0 grupos huérfanos** cuando se sanean):

| Archivo | VBA | Saneado |
|---|---|---|
| `migrado_solo_bd_productos.xlsm` | sí | no |
| `migrado_solo_bd_productos_SIN_VBA.xlsm` | no | no |
| **`migrado_SANEADO_con_vba.xlsm`** | sí | **sí** |
| `migrado_SANEADO_sin_vba.xlsm` | no | **sí** |

La comprobación decisiva es la tercera: si abre limpia, el VBA huérfano nunca fue un problema
y basta con sanear.

### Decisión sobre el VBA: se CONSERVA

Comprobado en Excel por el usuario (2026-08-08): **las variantes saneadas abren limpias tanto
con VBA como sin él**. El aviso de reparación lo causaba únicamente la fórmula compartida
rota (sección 3.7), no los módulos de documento huérfanos. Como el libro abre bien
conservando el proyecto VBA, **no existe la "necesidad comprobada"** que exigiría retirarlo:
`remove_vba` queda en `False`. La opción sigue disponible para una decisión futura.

### Ejecución: `scripts/migrar_xlsm_una_hoja.py`

Operación de una sola vez, con las 16 etapas de la sección 9 del encargo. Reutiliza
`lock_service` → `backup_service` → `integrity_service` → `sheet_migration_service` →
`replace_service` → `history_db`, sin reimplementar ninguno.

```
python scripts/migrar_xlsm_una_hoja.py --analizar                     # solo lectura
python scripts/migrar_xlsm_una_hoja.py --ejecutar --usuario NOMBRE
python scripts/migrar_xlsm_una_hoja.py --rollback OPERATION_ID
```

Aborta antes de tocar nada si: el destino no pasa `production_path_guard`, es el LEGACY, hay
una operación pendiente de reconciliación, la auditoría reporta bloqueantes, o el doble
candado de escritura no está activo. Verifica el respaldo por hash + integridad ZIP **antes**
de escribir, y verifica el temporal (una sola hoja, `.xlsm` macroEnabled, VBA/sharedStrings/
estilos/tabla byte a byte, 0 grupos huérfanos, BD_PRODUCTOS celda a celda) **antes** del
reemplazo atómico. Si algo falla después de reemplazar, hace rollback automático.

**Ensayado de extremo a extremo sobre una copia local aislada (2026-08-08)**, con resultado
completo: respaldo verificado → 122 celdas saneadas → temporal verificado → reemplazo
atómico (`F877D0BA…` → `577E473A…`) → verificación posterior OK → historial
`MIGRACION_XLSM_SOLO_BD_PRODUCTOS`. Resultado: **una sola hoja, VBA presente, macroEnabled,
0 grupos huérfanos, 0 diferencias** celda a celda (7.572 filas / 284.743 celdas). El
`--rollback` se probó a continuación y restauró el hash exacto y las 9 hojas.

Durante el ensayo se encontraron y corrigieron dos defectos del propio script: una llamada a
`production_path_guard.validate_write_target` con la firma antigua, y un paso de invalidación
de cachés que accedía a internals y —peor— podía disparar el rollback de una operación **ya
completada**. Ese paso se eliminó: las cachés viven en el proceso del backend, no en este
script, así que reiniciar el backend es lo que realmente las descarta.

El procedimiento equivalente descrito a mano está en `docs/PRIMER_DESPLIEGUE_PRODUCCION.md`:
bloquear operaciones →
verificar que no haya commit activo ni archivo abierto → registrar hash previo → respaldo
completo de las 9 hojas (**ya creado**, sección 6) → verificar el respaldo (**ya hecho**) →
temporal en el mismo recurso SMB → aplicar la migración → verificar → reemplazo atómico →
registrar hash posterior → historial `MIGRACION_XLSM_SOLO_BD_PRODUCTOS` → invalidar cachés →
reiniciar backend → validar la interfaz → conservar rollback inmediato.

`ZK_ORDENAMIENTO.xlsx` **no se toca** durante esta migración. El archivo legacy
(`\\192.168.2.30\Productos SAFARI - Informacion\Información de datos técnicos.xlsm`)
**tampoco**: nunca se abre, se mueve, se renombra ni se usa como destino.

## 10. Limitaciones

- La única verificación de "abre correctamente en Excel" que existe es **manual**: este
  proyecto tiene prohibido usar COM y ejecutar macros, así que ninguna prueba automatizada
  puede cubrirla.
- La migración se validó sobre **copias locales**. El comportamiento sobre SMB del pipeline
  ya está medido en fases anteriores, pero esta migración concreta no se ha ejecutado todavía
  contra la ruta productiva.
- `calcChain.xml` se elimina en vez de filtrarse: la primera apertura en Excel será algo más
  lenta mientras lo reconstruye.
- No se ha probado el libro reducido con clientes distintos de `openpyxl` y Excel.

## 11. Posible migración futura a XLSX (proyecto separado)

Una vez que el libro no tenga proyecto VBA, `.xlsm` deja de aportar nada sobre `.xlsx`. La
conversión seguiría siendo un **proyecto independiente**, nunca un efecto colateral de esta
migración, porque implica como mínimo: cambiar el content type del libro y la extensión del
archivo; reconfigurar `EXCEL_PATH`, `production_path_guard` (que hoy exige `.xlsm` y el
nombre exacto) y `LEGACY_EXCEL_PATH`; revisar el escritor quirúrgico y la verificación del
temporal; y comunicar el cambio de nombre de archivo a quien lo consuma. Queda explícitamente
**fuera de alcance** y sujeta a una autorización propia del usuario.
