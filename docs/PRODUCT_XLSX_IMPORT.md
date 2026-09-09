# Reimportación XLSX y comparación de tres vías (fase 2026-08-26)

La otra mitad de [PRODUCT_XLSX_EXPORT.md](PRODUCT_XLSX_EXPORT.md): el archivo
que el usuario se llevó, editó en Excel y vuelve a subir.

**Nada de esto escribe.** Ni el XLSM, ni ZK, ni SQLite. El análisis vive en
memoria y devuelve una comparación. Aplicar el resultado es trabajo del
pipeline de siempre.

---

## 1. La regla de fondo

> **Un archivo editado nunca sobrescribe lo que no vio.**

Entre exportar y volver a subir pasa tiempo, y en ese tiempo el libro se
guarda: el hash del XLSM cambia con cada guardado normal. Comparar solo el
archivo contra producción (dos vías) pisaría en silencio todo lo que ocurrió
mientras tanto.

Por eso cada celda se mira con **tres** valores:

| | Qué es | De dónde sale |
|---|---|---|
| **A** | valor exportado originalmente | tabla `export_rows` — **nunca el archivo** |
| **B** | valor productivo actual | BD_PRODUCTOS, leído en el momento del análisis |
| **C** | valor importado | la celda del archivo |

Con A se puede responder lo único que importa: **quién movió la celda**.

---

## 2. Endpoint

```
POST /api/exports/import/xlsx     → el análisis (JSON)
```

`require_admin`, límite de tasa de 10 cada 5 minutos.

El archivo viaja como **cuerpo crudo** (`application/octet-stream`), no como
`multipart/form-data`: para un solo archivo el sobre de multipart no aporta
nada y habría obligado a añadir `python-multipart` al proyecto. El tope de
tamaño se comprueba dos veces — contra `Content-Length`, que ahorra la subida
entera cuando es honesto, y contra los bytes que llegan, que es la
comprobación que de verdad protege.

Vive en `routes/exports.py` junto a la exportación a propósito: son las dos
mitades del mismo viaje y su autoridad es la misma tabla.

### No marca nada como reimportado

Ni siquiera eso. Que una exportación se haya "usado" solo sería cierto si el
guardado llega a ocurrir; adivinarlo sería inventar un estado, el mismo motivo
por el que `DOWNLOADED` no existe.

---

## 3. Validación defensiva — antes de `openpyxl`

`xlsx_import_guard.validar(bytes)` corre **antes** que `openpyxl`, y ese orden
es el punto entero del módulo: `openpyxl` abre el ZIP, descomprime partes y
parsea XML; dárselo sin mirar es cederle el control del consumo de memoria del
proceso.

| Amenaza | Cómo se detecta | Código |
|---|---|---|
| Archivo renombrado a `.xlsx` | magia `PK\x03\x04` | `NO_ES_XLSX` |
| Archivo cifrado / formato antiguo | magia OLE `D0CF11E0`, o bit de cifrado en la entrada | `ARCHIVO_CIFRADO` |
| ZIP bomb | suma descomprimida, ratio por parte, y lectura con tope propio | `ZIP_BOMB` |
| Path traversal | segmento `..` en el nombre de la entrada | `PATH_TRAVERSAL` |
| Ruta absoluta | `/` inicial o letra de unidad | `RUTA_ABSOLUTA` |
| Macros | `vbaProject`, `xl/macroSheets` | `ARCHIVO_CON_MACROS` |
| Vínculos externos | `xl/externalLinks/` | `ARCHIVO_CON_VINCULOS_EXTERNOS` |
| Conexiones | `xl/connections.xml`, `queryTable` | `ARCHIVO_CON_CONEXIONES` |
| Objetos incrustados | `xl/embeddings/`, `oleObject`, `activeX` | `ARCHIVO_CON_OBJETOS_INCRUSTADOS` |
| XML mal formado | se parsea cada parte | `XML_MAL_FORMADO` |
| XXE / *billion laughs* | `<!DOCTYPE` o `<!ENTITY`, **antes** de parsear | `XML_CON_DOCTYPE` |
| `sharedStrings` excesivo | tamaño de la parte | `SHARED_STRINGS_EXCESIVO` |
| Texto excesivo | celda > 32.767 caracteres (el máximo de Excel) | `TEXTO_EXCESIVO` |
| Demasiadas partes | > 512 entradas | `DEMASIADAS_ENTRADAS` |
| **Fórmula real** | `<f>` en cualquier hoja | `FORMULAS_EN_EL_ARCHIVO` |
| Fórmula de columna calculada | `<calculatedColumnFormula>` en la tabla | `FORMULAS_EN_EL_ARCHIVO` |
| 501 productos | filas no vacías > `MAX_BULK_SEARCH_ITEMS` | `DEMASIADOS_PRODUCTOS` |

El motivo viaja como `codigo` de la respuesta, para que la interfaz pueda
decidir qué explicar sin leer el texto. El mensaje está en castellano llano y
dice qué hacer; nunca lleva rutas del servidor ni texto de una excepción de
Python.

### Una fórmula real se bloquea; `=1+1` como texto no es una fórmula

La diferencia es de formato, no de apariencia:

| En el XML de la celda | Qué es | Qué pasa |
|---|---|---|
| `<f>1+1</f>` | fórmula OOXML | **se rechaza el archivo** |
| `<is><t>=1+1</t></is>` | texto | se importa tal cual, sin tocarle un carácter |

Rechazar todo lo que empiece por `=` tiraría Modelos y descripciones
legítimas; aceptar `<f>` metería fórmulas en un libro que por regla del
proyecto no lleva ninguna. `+A1`, `-2` y `@SUM(A1)` son texto y se tratan como
tal.

### `<!DOCTYPE` se rechaza en vez de confiar en el parser

`xml.etree` no resuelve entidades externas, pero sí expande las internas: una
declaración de entidades anidadas basta para agotar la memoria. Un OOXML
legítimo no lleva DTD jamás, así que rechazarlo es más barato y más seguro que
endurecer el parser.

---

## 4. Contexto: qué archivo es este

`export_id` sale de la hoja `GTG_METADATA` y se busca en `exports`. **La
autoridad es siempre la tabla, nunca el archivo.**

| Contexto | Cuándo | ¿Hay A? |
|---|---|---|
| `EXPORTACION_VERIFICADA` | el `export_id` existe y la firma HMAC verifica | sí |
| `EXPORTACION_REGISTRADA` | el `export_id` existe pero la firma no verifica | sí |
| `SIN_EXPORTACION` | no hay metadata, o el `export_id` no existe | no |

Una firma inválida **no** impide comparar: solo denuncia que la metadata se
tocó. Los valores originales se leen de la base, así que el resultado no
depende de lo que el archivo diga.

Casos con decisión propia:

- **Exportación `INVALIDATED`** → se rechaza la importación. Es el único uso
  real de ese estado.
- **Exportación `EXPIRED`** → se importa igual, con un aviso: los valores
  exportados siguen en la base y compararlos sigue siendo más seguro que no
  hacerlo. Lo que venció es el archivo, no la evidencia.
- **Exportación de otro usuario** → el contexto baja a `SIN_EXPORTACION` y se
  avisa. No se usan sus valores originales.

### Metadata manipulada

Lo que el archivo declara (`source_hash`, `header_fingerprint`, `exported_by`,
`rules_version`, `total_rows`) se compara contra el registro. Las diferencias
se listan como texto, **sin hashes completos** — la interfaz no los muestra.

### Fuente obsoleta: se informa, no bloquea

Si `exports.source_hash` ya no es el hash actual del XLSM, el libro cambió
desde la exportación. Eso se dice, y la procedencia se reconstruye encadenando
`operations.source_hash_before` con el `source_hash_after` de la anterior —
la única forma fiable de responder *quién movió el archivo desde que exporté*.

Cuando el hash de partida no aparece en esa cadena, `procedencia_reconstruida`
es `false` y se dice: el estado se alcanzó por una vía que el historial no
registra, y mostrar una lista vacía como si nada hubiera pasado sería mentir.

**Nada de esto bloquea.** El hash cambia con cada guardado normal; bloquear por
eso haría la funcionalidad inservible. Lo que protege es la comparación por
fila y celda.

---

## 5. La comparación de tres vías

`import_service.clasificar_celda(a, b, c, hay_evidencia)` es una función
**pura**, sin E/S, y es donde vive toda la regla.

### Con evidencia (hay A)

| Condición | Clasificación | Queda | Decisión por defecto | ¿Bloquea? |
|---|---|---|---|---|
| C = A, B = A | `NO_CHANGE` | B | conservar productivo | no |
| C = A, B ≠ A | `SOURCE_CHANGED_USER_UNCHANGED` | B | conservar productivo | no |
| C vacío, B = A | `USER_CLEARED_SOURCE_UNCHANGED` | vacío | **confirmar borrado** | no |
| C vacío, B ≠ A | `USER_CLEARED_SOURCE_CHANGED` | — | pendiente | **sí** |
| C ≠ A, B = A | `USER_CHANGED_SOURCE_UNCHANGED` | C | aceptar importado | no |
| C ≠ A, B ≠ A, C = B | `USER_CHANGED_SOURCE_CHANGED_SAME_VALUE` | B | conservar productivo | no |
| C ≠ A, B ≠ A, C ≠ B | `USER_CHANGED_SOURCE_CHANGED_DIFFERENT` | — | pendiente | **sí** |

Reglas que salen de esa tabla sin excepciones:

- Original con contenido + importado vacío = **borrado propuesto**.
- Original vacío + importado vacío = **sin cambio**.
- La misma celda cambiada de dos maneras distintas = **conflicto bloqueante**.
- Un cambio productivo en OTRA celda no bloquea una modificación segura: la
  decisión es por celda, no por fila.

### Sin evidencia (no hay A)

Un archivo que no corresponde a ninguna exportación registrada se puede
importar, con **más auditoría**: sin A no se puede afirmar quién movió la
celda, así que nada se aplica solo.

| Condición | Clasificación | Queda | Decisión |
|---|---|---|---|
| C = B | `NO_CHANGE` | B | conservar productivo |
| C vacío, B con contenido | `USER_CLEARED_SIN_EVIDENCIA` | **B** | conservar productivo |
| resto | `USER_CHANGED_SIN_EVIDENCIA` | — | pendiente |

> **Un borrado exige la evidencia del valor exportado.** Sin A, una celda
> vacía no propone borrado: conserva lo productivo y pide una decisión
> explícita. Se puede borrar igual, pero eligiéndolo, no por omisión.

Estas dos clasificaciones no estaban en la lista del encargo y existen porque
sin ellas habría que mentir: decir `USER_CHANGED_SOURCE_UNCHANGED` afirmaría
algo que no se puede demostrar.

### Identidad por encima del número de fila

Cada fila del archivo busca su fila exportada **por Modelo + SKU** primero, y
solo si no aparece se mira la posición en la hoja. Ordenar la tabla en Excel no
rompe nada.

| Situación | Clasificación de fila | ¿Bloquea? |
|---|---|---|
| el producto está en otra fila del libro | `ROW_MOVED` | no — se localizó por identidad |
| el archivo cambió Modelo/SKU en esa posición | `IDENTITY_CHANGED` | **sí** |
| el producto exportado ya no está en el libro | `SOURCE_PRODUCT_MISSING` | **sí** |

**No se reasigna ninguna identidad sola.** En los dos casos bloqueantes el
resto de la fila sí se compara —contra la identidad **exportada**, nunca contra
la que el usuario escribió encima— para que la resolución tenga algo que
aplicar. Las resoluciones son explícitas y solo dos:

- dejar la fila fuera del lote;
- conservar la identidad exportada y aplicar el resto (`IDENTIDAD`), o tratarlo
  como producto nuevo (`PRODUCTO_AUSENTE`).

### Columna ausente = no modificar

`fila_propuesta` arranca con el valor **productivo** de las 86 columnas
editables y solo encima se aplican las decisiones. Sin eso, una columna que el
archivo no trae llegaría vacía al detector de cambios y se leería como un
borrado masivo. Es la trampa menos obvia de toda la fase.

### CI:CL — se muestran y se descartan

`Nº ORDEN`, `AVANCE`, `VIGENTE` y `FT. WEB` nunca se comparan. Si el archivo
trae un valor distinto del productivo, se emite una celda
`CALCULADAS_IGNORADAS` con el valor importado y el **valor confiable**, y ahí
se acaba: ninguna de las cuatro entra en `fila_propuesta`, así que **jamás
llegan al escritor**.

El valor definitivo lo calcula el pipeline común, con los mismos servicios de
siempre: CI existente se conserva del productivo y una CI nueva la asigna el
servidor; CJ sale de `avance_service`, CK de `vigente_service` contra ZK, y CL
de `ft_web_service`. No se reimplementa aquí ninguna de esas reglas.

---

## 6. Un solo pipeline

```
TSV pegado ─┐
            ├─► tsv_parser_service.parse_matriz ─► filas lógicas
XLSX subido ┘                                          │
                                                       ▼
                                        comparación de tres vías (solo XLSX)
                                                       │
                                                       ▼
                    /api/audit/preview-hybrid ─► preview inmutable ─► dry-run ─► safe_save
```

`parse_matriz` es el pipeline **común**: decide una sola vez qué es un
encabezado desconocido, qué es una fila vacía y qué es una columna calculada
recibida. Lo único que cada formato aporta es la matriz de texto — el tabulador
es cosa del TSV, las celdas son cosa de `openpyxl`.

Al final, las filas resueltas se mandan a `/api/audit/preview-hybrid`, **el
mismo endpoint que usa el texto pegado**. No hay una segunda vía de escritura
ni un segundo Modo Híbrido: en el frontend las filas importadas se vuelcan en
el mismo estado (`parsedRows`) que llena el pegado, y a partir de ahí la
grilla, la auditoría previa y el dry-run no distinguen de dónde vino el lote.

---

## 7. Interfaz

`ImportPanel` vive dentro de Modo Híbrido. **Tarjetas, no tabla**, y la misma
pieza sirve en 390×844 y en escritorio: una tabla de 90 columnas no cabe en un
celular, y mantener dos componentes en paralelo garantiza que uno se quede
atrás.

Por celda se muestra: **A** exportado · **B** en el sistema · **C** en tu
archivo · qué **queda** · clasificación · decisión · origen.

Acciones por celda: usar el del archivo · conservar el del sistema · volver al
exportado · confirmar el borrado · escribir otro valor · ir al campo (solo
escritorio, la grilla no existe en celular). Y **deshacer**, con pila: ninguna
decisión es irreversible.

Filtros: todo · conflictos · sin decidir · se aplican · borrados · calculadas.
Navegación anterior/siguiente sobre las celdas del filtro activo.

Las celdas `NO_CHANGE` **se cuentan y no se listan**: 500 productos por 90
columnas son 45.000 celdas y la inmensa mayoría no tiene nada que decir.

Mientras quede un conflicto sin decidir o una identidad sin resolver, el botón
que lleva el lote a la auditoría previa está deshabilitado y dice por qué.

---

## 8. Coste medido

Con productos reales, en el equipo de desarrollo
(`reports/importacion_volumen.json`, regenerado por
`backend/tests/test_import_volumen.py`):

| Productos | XLSX | Validación | Lectura | Parseo | Análisis completo | Memoria pico | Respuesta JSON |
|---|---|---|---|---|---|---|---|
| 1 | 11 KB | 0,00 s | 0,02 s | 0,01 s | 0,38 s | 2,5 MB | 4 KB |
| 10 | 16 KB | 0,00 s | 0,02 s | 0,01 s | 0,45 s | 2,5 MB | 31 KB |
| 100 | 68 KB | 0,01 s | 0,10 s | 0,01 s | 0,90 s | 6,4 MB | 277 KB |
| 500 | 282 KB | 0,15 s | 0,44 s | 0,02 s | **2,76 s** | 32,8 MB | **1,3 MB** |
| 501 | — | rechazo inmediato | — | — | — | — | — |

La respuesta de 1,3 MB en el peor caso es casi toda `fila_propuesta`: 86
columnas por 500 productos. Es el precio de que "columna ausente = no
modificar" sea cierto sin una segunda consulta.

El **render** se mide en el navegador (`frontend/e2e/export-import.spec.ts`),
no aquí: una cifra de render calculada en Python no significaría nada.

---

## 9. Pruebas

- **65** en `backend/tests/test_import_xlsx.py`: la tabla completa de
  clasificación como función pura · las dos variantes sin evidencia · 18 formas
  de archivo rechazado · el texto que empieza por `=` · firma válida,
  manipulada y ausente · `export_id` inventado · exportación anulada y de otro
  usuario · metadata discrepante · fuente obsoleta que **no** bloquea ·
  procedencia reconstruida y no reconstruida · las siete clasificaciones de
  celda de punta a punta · identidad cambiada · producto ausente · fila movida ·
  filas reordenadas en el archivo · columna ausente · CI:CL ignoradas y fuera de
  `fila_propuesta` · 501 productos · el pipeline común · el borrado que llega
  como `BORRADO` · y que el análisis **no escribe absolutamente nada**.
- **2** en `backend/tests/test_import_volumen.py`: 1/10/100/500 con sus
  medidas, y el rechazo de 501.
- **16** en `frontend/src/components/export/ImportPanel.test.tsx`.
- **6** en `frontend/e2e/export-import.spec.ts`, contra el backend real y en
  los dos proyectos (`desktop-1440` y `mobile-390`): dashboard filtrado · grilla
  avanzada · viaje de ida y vuelta limpio · edición y borrado · conflicto de
  tres vías con su deshacer · y el flujo completo en 390×844.

`test_api.py` declara `/api/exports/import/xlsx` en la lista blanca de POST con
su justificación, y `test_no_existe_ningun_endpoint_que_reemplace_produccion`
sigue en verde.

---

## 10. Lo que NO hace

- **No reemplaza el maestro**, ni tiene ningún camino que lleve a ello.
- **No guarda el archivo** en el servidor: se analiza en memoria y se descarta.
- **No aplica nada solo.** Devuelve una propuesta; guardarla es otro viaje, por
  el pipeline de siempre y con sus mismos candados.
- **No adivina identidades.** Un Modelo cambiado se bloquea, no se reasigna.
- **No acepta CI:CL.** Ni con la hoja desprotegida, ni con la firma válida, ni
  de ninguna manera.
