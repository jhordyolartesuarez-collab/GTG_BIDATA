# Exportación de productos a XLSX (fase 2026-08-25)

Genera un `.xlsx` **nuevo** con los productos que el usuario elige, para
editarlos en Microsoft Excel y volver a subirlos por el Modo Híbrido.

**Nada de esto escribe en el XLSM ni en ZK.** La única escritura es en la base
auxiliar de SQLite, que guarda el rastro de qué se exportó.

---

## 1. Endpoint

```
POST /api/exports/products/xlsx     → el archivo (binario)
GET  /api/exports                   → el historial (JSON, sin el archivo)
```

Ambos bajo `require_admin` (heredado del router) y con límite de tasa
(10 exportaciones cada 5 minutos: generar un archivo de 500 filas no es
gratis).

### Cuerpo

```jsonc
{
  "selection_mode": "SELECCIONADOS" | "TODOS_LOS_ENCONTRADOS",
  "identificadores": ["MODELO-1", "MODELO-2"],   // solo en SELECCIONADOS
  "filtros": { "marca": "TILER", "pendiente": ["medidas"] },
  "workspace_id": "…"                             // etiqueta, no autoriza nada
}
```

### El cliente envía QUÉ, nunca los DATOS

`identificadores` son **referencias**: Modelos que el servidor busca en el
libro real. Aceptar 500 filas completas del navegador como autoridad
permitiría exportar productos que el usuario nunca vio, o valores que ya no
existen. Un Modelo que no aparece en el libro es un **404 con la lista de los
que faltan**, no una exportación silenciosa de «los que sí estaban».

### El límite de 500 se rechaza, no se recorta

`MAX_BULK_SEARCH_ITEMS` — el mismo que ya rige la búsqueda masiva, no una
constante nueva. El total se cuenta **antes** de recortar:

```
El filtro actual encuentra 7622 productos y el límite por exportación es 500.
Acota los filtros; no se exporta un subconjunto recortado en silencio.
```

Un archivo con «las primeras 500 de 7.622» sería peor que ninguno: el usuario
creería tener el conjunto completo.

---

## 2. El archivo

`GTG_BIDATA_EDICION_AAAAMMDD_HHMMSS.xlsx`. Tres hojas: **PRODUCTOS**,
**INSTRUCCIONES**, **GTG_METADATA**.

### PRODUCTOS

Las **90** columnas `A:CL` en el orden real de la tabla `data`, con fila de
encabezados congelada (`A2`), tabla de Excel con filtros, anchos por tipo de
columna y ajuste de texto en los campos largos.

> **90, no 93.** `column_map.headers` sale de la fila 1 de la HOJA, cuya
> dimensión declarada llega hasta **CO**: trae 93 entradas, las tres últimas
> vacías. La tabla `data` termina en CL. `encabezados_de_tabla()` corta por la
> última columna que `column_mapping` reconoce (FT. WEB), nunca por la letra
> `CL` escrita a mano. La primera versión exportaba 93 columnas, tres de ellas
> sin nombre.

Colores discretos por grupo (identificación, clasificación, textos,
especificaciones, características, calculadas), derivados del nombre lógico de
cada columna — no de su posición.

### Todo es TEXTO, y eso es una decisión de seguridad

Cada celda pasa por `_texto()`, que fuerza `data_type = "s"` y formato `@`.

Sin eso, `openpyxl` decide por su cuenta que una cadena que empieza por `=` es
una **fórmula**: `"=1+1"` sale como `<f>1+1</f>`. Un Modelo o una descripción
que empiece por `=` metería una fórmula en un archivo que, por regla del
proyecto, no puede llevar ninguna. Está comprobado en
`test_un_valor_que_empieza_por_igual_se_escribe_como_TEXTO`.

El formato `@` es además lo que impide que Excel convierta `0099` en `99`, o
`8100B-S/24` en una fecha, al abrir el archivo.

### CI:CL — referencia, no fuente

`Nº ORDEN`, `AVANCE`, `VIGENTE` y `FT. WEB` van con relleno morado, celda
bloqueada y la hoja protegida (sin contraseña).

**La protección es una señal, no una barrera.** Quien quiera puede
desprotegerla en Excel; una contraseña solo daría una falsa sensación de
seguridad sobre un archivo que está en el disco del usuario. La garantía real
es que **el backend ignora esas cuatro columnas al reimportar, pase lo que
pase** — y avisa de que lo hizo.

### INSTRUCCIONES

En castellano llano: qué es el archivo, que editarlo no cambia nada por sí
solo, que **una celda vacía puede significar BORRAR**, que las moradas se
ignoran, que se guarde como `.xlsx`, y qué hacer con productos nuevos. Sin una
sola ruta interna.

### GTG_METADATA

`schema_version`, `export_id`, `export_timestamp`, `exported_by`,
`source_hash`, `source_size`, `source_mtime`, `zk_hash`, `rules_version`,
`code_version`, `total_rows`, `selected_mode`, `filters_summary`,
`header_fingerprint`, `workspace_id` y la `firma`.

Oculta y protegida **por comodidad, nunca como control de acceso**: el backend
no confía en que esté oculta ni en lo que diga. Ver
[XLSX_EXPORT_SECURITY.md](XLSX_EXPORT_SECURITY.md).

#### Todos los valores son cadenas, y por un motivo

Una hoja solo guarda texto. Si el manifiesto se firmara con `source_size` como
entero, al leerlo volvería como `"2444717"` y el manifiesto reconstruido ya no
sería el firmado: **la firma no verificaría nunca**.

`leer_manifiesto()` vive junto a `_hoja_metadata()` a propósito — las dos
mitades del viaje de ida y vuelta en el mismo archivo. Normaliza además una
trampa real: una celda vacía vuelve de `openpyxl` como `None`, no como `""`.
Con `workspace_id` vacío, la primera versión firmaba `""` y leía `None`, y la
verificación fallaba siempre.

### Se verifica el archivo, no la intención

Antes de entregarlo, `_verificar_paquete()` abre los bytes resultantes y exige:
cero `vbaProject`, cero `externalLink`, cero `calcChain`, cero `connections` y
**cero `<f>`** en cualquier hoja. Si algo aparece, no se entrega.

---

## 3. Registro en SQLite

### `exports`

`export_id`, usuario, fechas, nombre, estado del **origen** al exportar
(`source_hash`, `source_size`, `source_mtime`, `zk_hash`), versiones de reglas
y de código, `header_fingerprint`, modo, resumen de filtros, `workspace_id`,
total y `estado`.

Estados: `CREATED` · `REIMPORTED` · `PARTIALLY_USED` · `EXPIRED` ·
`INVALIDATED`.

> **`DOWNLOADED` no existe, a propósito.** El servidor no puede saber de forma
> fiable si el navegador llegó a guardar el archivo. Un estado que se adivina
> es peor que no tenerlo.

Las vencidas se marcan `EXPIRED` al leer el listado (idempotente, sin
necesitar una tarea programada) y **no se borran**: el rastro sigue auditable.

### `export_rows`

Una fila por producto exportado: posición en la hoja, Modelo, SKU, fila
original en BD_PRODUCTOS, `n_orden`, `row_fingerprint` y **`valores_json`**.

#### Por qué se guardan los valores (§28 vs §34)

La sección 28 del encargo pide no guardar «las 90 columnas completas»; la 34
exige comparar el **valor exportado original** contra el productivo actual y
el importado.

Ese valor original no se puede reconstruir desde una huella (una huella no se
deshace) **ni leerse del archivo**, porque el archivo es justo lo que el
usuario editó. Sin guardarlo, la comparación de tres vías no existe: sería una
de dos vías con otro nombre.

Compromiso aplicado, aprobado explícitamente por el usuario:

- solo columnas **editables** — las 4 calculadas no se comparan jamás;
- solo celdas **no vacías** — miles de cadenas vacías no aportan nada;
- con **caducidad** (`EXPORT_EXPIRE_DAYS`, 30 días por defecto).

Un `export_rows` de 500 productos ronda los cientos de KB. **El archivo
generado NO se guarda en SQLite** (§28): solo su rastro.

---

## 4. Interfaz

Casillas en el listado (tabla de escritorio y tarjetas de celular) conectadas
a la selección del **workspace**, así que sobreviven a abrir un producto y
volver — el mismo problema que ese módulo resolvió para los resultados de
búsqueda.

`ExportPanel` ofrece las dos acciones de la sección 21:

| Acción | Cuándo se habilita |
|---|---|
| **Exportar seleccionados (N)** | hay al menos uno marcado y no pasan de 500 |
| **Exportar todos los encontrados (N)** | el filtro encuentra entre 1 y 500 |

`N` en «todos los encontrados» es `total_items` del filtro, **no** los 25 de la
página visible.

El límite se comprueba también en el navegador, pero eso solo evita un viaje
inútil y explica el motivo antes de pulsar: **la barrera real es del
servidor**. Un doble clic no genera dos exportaciones (el botón se deshabilita
mientras hay una en curso, y cada una crearía su propio `export_id`).

La descarga se entrega con un object URL que se revoca siempre: no revocarlo
deja el blob (varios MB) vivo mientras dure la pestaña.

### Fase 2026-08-29 -- más listados, mismo endpoint

`ExportPanel` ahora vive dentro de `ProductResultActions`
(`docs/GRID_EXPORT_ACTIONS.md`), que además ofrece "Editar resultados en
grilla". Nada de este endpoint cambió: `ProductsListPage` sigue siendo el
único llamador que usa "Exportar todos los encontrados" con un
`ProductFilters` real. `SearchPage` (búsqueda masiva pegada) también integra
`ProductResultActions`, pero con `totalEncontrado=0` a propósito -- una lista
pegada no es un filtro real, así que ese botón queda deshabilitado ahí; la
vía equivalente es marcar todos los encontrados y usar "Exportar
seleccionados".

---

## 5. Pruebas

**37 en `test_export_xlsx.py`**, contra BD_PRODUCTOS real en solo lectura y
con la base auxiliar aislada en `tmp_path` (fixture `export_client`) — ninguna
escribe en `data/bd_mejorada_meta.sqlite3`.

Cubren: las tres hojas · las 90 columnas en orden A:CL · cero fórmulas, macros,
vínculos y calcChain · el valor que empieza por `=` · Modelo/SKU como texto ·
CI:CL bloqueadas y el resto editable · fila congelada y tabla · el contenido de
INSTRUCCIONES y que no lleve rutas · el nombre del archivo y su
`Content-Disposition` sin CRLF · `no-store` · la firma y **cuatro** formas de
manipularla · seis formas de firma mal formada · el viaje de ida y vuelta del
manifiesto · seleccionados exactos · Modelo inexistente · selección vacía ·
501 productos · filtro sin resultados · modo desconocido · el registro y sus
filas · que se guarden los valores editables y **no** las calculadas · que el
listado no exponga el hash completo · y que el archivo no acabe en SQLite.

**10 en `ExportPanel.test.tsx`:** habilitación, el total del filtro frente a la
página visible, el bloqueo a partir de 500 con su explicación, que se envíen
referencias y no filas, la descarga, el doble clic y el error del servidor.

`test_api.py` declara `/api/exports/products/xlsx` en la lista blanca de POST
con su justificación, y
`test_no_existe_ningun_endpoint_que_reemplace_produccion` sigue en verde.

---

## 6. La vuelta

El archivo se vuelve a subir por Modo Híbrido, y ahí se compara contra lo que
se exportó (`export_rows`) y contra lo que hay ahora en el libro. Formato,
validación defensiva y comparación de tres vías:
[PRODUCT_XLSX_IMPORT.md](PRODUCT_XLSX_IMPORT.md).

---

## 7. Lo que NO hace

- **No reemplaza el maestro**, ni tiene ningún camino que lleve a ello.
- **No guarda el archivo** en el servidor: se genera en memoria y se entrega.
- **No exporta a `.xlsm`**: el archivo no lleva VBA y nunca lo llevará.
- **No hay barra de progreso** para 500 filas: la generación medida ronda un
  segundo con la caché caliente, y una barra falsa es peor que ninguna.
- **No hay reanudación ni exportación en segundo plano.** Si hiciera falta
  para volúmenes mayores, el sitio es una operación registrada como las demás,
  no un caso especial del endpoint.
