# ACTUALIZAR DATA

Automatiza el procedimiento manual de pegar los Modelos de BD_PRODUCTOS en
`ZK_ORDENAMIENTO.xlsx!CONSULTA` y copiar de vuelta los nueve campos resueltos.

**Auditoría de fuentes previa (obligatoria de leer antes de tocar este módulo):**
`docs/ACTUALIZAR_DATA_AUDITORIA_FUENTES.md`.

---

## 1. Qué hace y qué no hace

| Hace | No hace |
|---|---|
| Lee BD_PRODUCTOS y ZK, compara los 9 campos, clasifica cada producto | Escribir en ZK — ZK es siempre solo lectura |
| Muestra antes/después con el origen exacto (hoja + fila) de cada valor | Pegar Modelos en CONSULTA ni recalcular Excel |
| Deja seleccionar celda por celda o producto por producto | Crear productos nuevos (los `SOLO_EN_ZK` solo se listan) |
| Genera un preview inmutable y lo pasa al pipeline de guardado existente | Un segundo pipeline de escritura |
| Registra todo en el historial externo | Tocar Modelo, Nº ORDEN, AVANCE, VIGENTE, FT.WEB, Campo/Valor ni Carac/Valor |

**El botón «Analizar cambios» nunca escribe.** Solo lee los dos Excel.

---

## 2. La lógica de CONSULTA, reproducida

`zk_consulta_service.py` reproduce las fórmulas reales de la hoja CONSULTA, que son
100 % homogéneas en sus 7.546 filas de tabla:

| Campo BD_PRODUCTOS | Fórmula real de CONSULTA | Origen |
|---|---|---|
| Sku | `IFERROR(VLOOKUP(CODIGO,Tabla3[],2,FALSE),"")` | TOTAL_ZK.SKU |
| Descripción Corta | `…Tabla3[],3…` | TOTAL_ZK.NOMBRE |
| Marca | `…Tabla3[],4…` | TOTAL_ZK.MARCA |
| CODIGO FAMILIA | `…**Tabla2**[],3…` | **SISTEMAS**.Cod_Familia |
| FAMILIA | `…Tabla3[],5…` | TOTAL_ZK.FAMILIA |
| CODIGO SUB-FAMILIA | `…**Tabla2**[],5…` | **SISTEMAS**.CodSub |
| SUB-FAMILIA | `…Tabla3[],6…` | TOTAL_ZK.SUB-FAMILIA |
| L.NEGOCIO | `…Tabla3[],7…` | TOTAL_ZK.**MAQUINARIA** |
| ORDEN | `IF(VLOOKUP(…,8,FALSE)=""," ",VLOOKUP(…,8,FALSE))` | TOTAL_ZK.ORDEN |

Tres particularidades que **no** son suposiciones, sino hallazgos de la auditoría:

1. **CONSULTA usa dos tablas fuente, no una.** Siete campos vienen de TOTAL_ZK; CODIGO
   FAMILIA y CODIGO SUB-FAMILIA vienen de SISTEMAS. Determinista por campo.
2. **L.NEGOCIO se lee de la columna llamada `MAQUINARIA`.** El nombre no coincide con
   el destino; la posición sí.
3. **ORDEN devuelve un espacio literal `" "`, no vacío,** cuando el origen está vacío.

La reproducción se validó contra los valores cacheados reales de CONSULTA:
**0 discrepancias en los 9 campos** sobre las 57 filas que tienen un CODIGO pegado.

`CONSULTA` no es una fuente de datos: es un bloc de consulta manual. Este módulo
reproduce su **lógica**, nunca lee sus resultados.

---

## 3. Decisiones de negocio (confirmadas por el usuario, 2026-08-07)

Estas tres decisiones se tomaron tras presentar la auditoría con las cifras de impacto.
**Cambiar cualquiera obliga a subir `ALGORITHM_VERSION`** en
`actualizar_data_service.py`, para que un preview creado con una regla nunca se aplique
con otra.

### 3.1 Comparación textual estricta

`187` (número en BD_PRODUCTOS) y `'0187'` (texto en ZK) son **distintos**. ZK es la
autoridad de formato y el cero inicial se recupera.

Afecta a CODIGO FAMILIA, CODIGO SUB-FAMILIA y ORDEN, y es el origen del 99,9 % de las
diferencias detectadas hoy (14.155 de 14.167 celdas). Es una decisión de peso: la
alternativa (equivalencia numérica) habría dejado solo 12 celdas de cambio.

Evidencia que respalda la decisión: BD_PRODUCTOS ya contiene residuos del procedimiento
manual con el formato de ZK — la fila 7540 conserva `'0184'`/`'14'` como texto, y 231
celdas de ORDEN son texto (230 con el espacio literal, 1 con `'04'`).

### 3.2 ORDEN vacío en ZK se escribe como espacio literal

Fiel a la fórmula de CONSULTA. 230 filas de BD_PRODUCTOS ya lo contienen.

### 3.3 Un vacío de ZK nunca borra un valor existente

Se clasifica `DATOS_ZK_INCOMPLETOS`, se muestra el valor actual junto al vacío de ZK, y
la celda **no es seleccionable**. No se puede forzar el borrado desde esta función.

> **Interacción entre 3.2 y 3.3 (bug real, encontrado por una prueba).** La primera
> implementación usaba `_blank(despues)` para la regla 3.3. Como `" ".strip() == ""`, la
> regla 3.3 anulaba a la 3.2 y ORDEN nunca llegaba a proponerse. La condición correcta
> es `despues is None`: `_cell_to_text` ya colapsa `""` y las cadenas de solo espacios de
> ZK a `None`, así que `None` significa inequívocamente «ZK no aporta valor» y `" "`
> significa «CONSULTA produce un espacio». Cubierto por
> `test_orden_vacio_en_zk_propone_el_espacio_literal`.

### 3.4 Normalización de la clave

`BD_PRODUCTOS.Modelo ↔ ZK.CODIGO`, con `normalize_modelo` (ya existente): convierte a
texto preservando ceros iniciales, recorta espacios exteriores, compara sin distinguir
mayúsculas. **`VLOOKUP` de Excel también es insensible a mayúsculas**, así que esto
reproduce a Excel, no lo relaja. Confirmado en datos reales: `'ADJZ2050iDM'` en
BD_PRODUCTOS y `'ADJZ2050IDM'` en SISTEMAS son el mismo producto.

No se elimina ningún separador, guion, punto ni barra. Verificado: **0 colisiones de
normalización** en las tres fuentes.

---

## 4. Clasificaciones

| Clasificación | Efecto | Seleccionable |
|---|---|---|
| `COINCIDENTE_SIN_CAMBIOS` | Los 9 campos coinciden | No (nada que hacer) |
| `COINCIDENTE_CON_CAMBIOS` | Uno o más campos difieren | Sí, campo por campo |
| `SOLO_EN_BD_PRODUCTOS` | No está en TOTAL_ZK. **No se borra ni se vacía nada** | No |
| `SOLO_EN_ZK` | Está en ZK y no en BD_PRODUCTOS. **No se agrega automáticamente**; se cuenta y se lista para usar «Agregar productos» | No |
| `DUPLICADO_EN_BD_PRODUCTOS` | Bloquea **todas** las filas de esa clave | No |
| `DUPLICADO_EN_ZK` | Bloquea la clave. **Nunca elige la primera ni la última coincidencia**, a diferencia de `VLOOKUP` | No |
| `CONFLICTO_DE_NORMALIZACION` | Dos originales distintos colapsan en la misma clave | No |
| `DATOS_ZK_INCOMPLETOS` | ZK no aporta valor para un campo que BD sí tiene | No (ese campo) |
| `ERROR_DE_FUENTE` | Falla de lectura | No |

Un producto se clasifica `DATOS_ZK_INCOMPLETOS` solo si **no** tiene además cambios
seleccionables; si los tiene, es `COINCIDENTE_CON_CAMBIOS` y el campo incompleto queda
igualmente bloqueado y con su advertencia.

---

## 5. Arquitectura: por qué no hay un segundo pipeline

La pieza clave del diseño es que **ACTUALIZAR DATA no escribe: genera `filas` para el
modo EDIT que ya existía.**

```
  analizar()                          zk_consulta_service + excel_reader (solo lectura)
      │
      ▼
  build_rows_from_selection()         producto existente COMPLETO
      │                                + los campos seleccionados sustituidos por ZK
      ▼
  audit_service.preview_edit()        ── pipeline existente, sin modificar ──
      │
      ▼
  preview_service.create_preview()    preview INMUTABLE en SQLite
      │
      ▼
  POST /api/save/dry-run  ó  /api/save/commit
      │
      ▼
  safe_save_service.execute()         integridad → lock → backup → temporal →
                                       xlsm_xml_writer → verificación → reemplazo
                                       atómico → historial → rollback/reconciliación
```

**La fila enviada es siempre el producto completo, nunca parcial.** Es la decisión más
importante del módulo: `change_detection_service` compara columna a columna, así que
cualquier columna omitida se detectaría como `BORRADO` y se **vaciaría en el Excel**.
Por eso `build_rows_from_selection` parte de `filas_actuales` (las ~86 columnas
editables del producto) y solo sustituye los campos elegidos. Cubierto por
`test_seleccion_produce_la_fila_completa_no_solo_los_campos_elegidos` y verificado en el
ciclo real: `celdas_borradas = 0`.

### Servicios

| Archivo | Responsabilidad |
|---|---|
| `services/zk_consulta_service.py` | Lee TOTAL_ZK y SISTEMAS, indexa por clave, resuelve los 9 campos con trazabilidad. Caché por ruta + mtime + tamaño + TTL, con double-checked locking |
| `services/actualizar_data_service.py` | Compara, clasifica, arma el resumen, valida la selección y construye las filas |
| `models/actualizar_data.py` | Contratos tipados |
| `api/routes/actualizar_data.py` | Endpoints (todos bajo `require_admin`) |

Se reutilizan sin modificar: `column_mapping`, `editable_columns`, `normalization`,
`excel_reader`, `integrity_service`, `audit_service`, `change_detection_service`,
`preview_service`, `safe_save_service`, `lock_service`, `backup_service`,
`temp_verification_service`, `replace_service`, `history_db`, `production_path_guard`.

---

## 6. Columnas autorizadas

Solo estos nueve nombres lógicos:

```
sku · descripcion · marca · codigo_familia · familia
codigo_subfamilia · subfamilia · lnegocio · orden
```

`ensure_only_authorized_fields` se comprueba en **cada** frontera (selección del usuario
y construcción de filas), no una sola vez. Cubierto por una prueba parametrizada sobre
11 columnas prohibidas: `modelo`, `norden`, `avance`, `vigente`, `ftweb`,
`observaciones`, `aplicacion`, `recomendaciones`, `campo1`, `valor1`, `carac1`.

Las cuatro columnas calculadas se eliminan explícitamente de cada fila antes de enviarla,
aunque `audit_service` ya las ignoraría.

**ORDEN (columna J) recibe el valor ORDEN de ZK durante ACTUALIZAR DATA.**
**Nº ORDEN (columna CI) no participa**: sigue siendo «máximo actual + 1» solo para
productos nuevos, y esta función nunca crea productos nuevos.

`AVANCE`, `VIGENTE` y `FT.WEB` se recalculan por el pipeline existente para toda fila
tocada (política ya vigente desde la Etapa 4); ACTUALIZAR DATA no los toca directamente
y VIGENTE sigue bloqueando la operación si no puede determinarse.

---

## 7. Endpoints

Todos requieren sesión de administrador.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/actualizar-data/campos` | Los 9 campos con su hoja y encabezado de origen en ZK |
| POST | `/api/actualizar-data/analizar` | Compara todo. **Solo lectura.** Limitado a 6/min |
| GET | `/api/actualizar-data/{id}/resumen` | Recupera el resumen y los fingerprints |
| GET | `/api/actualizar-data/{id}/productos` | Paginado y filtrado (`seccion`, `buscar`, `campo`, `offset`, `limit≤500`) |
| GET | `/api/actualizar-data/{id}/seleccionables` | Claves y campos con cambio válido |
| POST | `/api/actualizar-data/preview` | Crea el preview inmutable desde la selección |
| GET | `/api/actualizar-data/{id}/exportar` | Auditoría en CSV (UTF-8 con BOM) |

**No hay endpoint de dry-run ni de commit propios.** Se usan `/api/save/dry-run` y
`/api/save/commit` con el `preview_id` devuelto — el mismo camino, los mismos controles,
el mismo historial.

`/analizar` es POST y no GET a propósito: es una operación cara (≈10 s sobre los datos
reales) con efecto de caché en el servidor, no una consulta idempotente barata.

---

## 8. Preview inmutable y revalidación de fuentes

El preview lo crea `preview_service` sin ninguna modificación: hereda `preview_id`,
usuario, fecha, expiración (`PREVIEW_EXPIRE_MINUTES`), hash del payload, hash del XLSM,
hash de ZK, consumo único y validación en el commit.

Además, `build_rows_from_selection` **revalida los fingerprints del XLSM y de ZK contra
el momento del análisis** antes de construir nada, y falla con `PREVIEW_SOURCE_CHANGED`
si alguno cambió. Es una segunda barrera, anterior a la de `preview_service`, para que un
análisis viejo no llegue siquiera a convertirse en preview.

Un preview no puede editarse, ni consumirse dos veces, ni usarse vencido, ni aplicarse a
otra ruta, ni aplicar columnas no autorizadas.

---

## 9. Interfaz

Ruta `/actualizar-data`, entrada «Actualizar DATA» en la navegación.

- **Cabecera**: explicación, entorno, rutas **redactadas** (nunca absolutas), hora de
  lectura, huellas de ambas fuentes, versión del algoritmo, y el aviso permanente de que
  analizar no modifica archivos.
- **Resumen**: 15 tarjetas + desglose de cambios por campo.
- **Secciones**: cambios propuestos, sin cambios, solo en BD_PRODUCTOS, duplicados,
  conflictos, datos incompletos.
- **Comparación antes/después**: tabla con selección, Modelo, SKU, descripción, campo,
  antes, después, tipo, fila BD, origen ZK (hoja:fila) y aviso. Filtros por sección, por
  campo y búsqueda; «seleccionar todos los válidos» y «deseleccionar todo»; paginación.
- **Auditoría final**: usuario, productos, celdas, archivo destino, y el botón para
  generar el preview. Debajo se reutilizan `AuditPreviewPanel` y `DryRunPanel` tal cual.
- **Móvil (<768 px)**: lista de tarjetas por producto en vez de la tabla de 11 columnas.
  Ambas vistas se renderizan y CSS decide cuál se ve — sin listeners de tamaño en JS.

Valores invisibles rotulados explícitamente: `(sin dato en ZK)`, `(espacio)`, `(vacío)`.
Un espacio literal en una celda no puede quedar indistinguible de una celda vacía.

No usa AG Grid: el backend ya pagina y las columnas son pocas, así que una tabla normal
basta y la página no arrastra el bundle diferido de la grilla.

**La ficha técnica comercial no recibe ningún elemento de esta función.**

---

## 10. Estado de las fuentes hoy (2026-08-07)

```
  productos en BD_PRODUCTOS      7.571        coincidentes sin cambios     382
  códigos en TOTAL_ZK           18.013        coincidentes con cambios   7.189
  códigos en SISTEMAS            8.863        solo en BD_PRODUCTOS           0
                                              solo en ZK                10.442
  duplicados BD  0   duplicados ZK  0   conflictos  0   datos incompletos  0
  bloqueantes    0   advertencias 205   celdas con cambio         14.167

  cambios por campo:
    sku 0 · descripcion 12 · marca 0 · codigo_familia 6.387 · familia 0
    codigo_subfamilia 4.322 · subfamilia 0 · lnegocio 0 · orden 3.446
```

Que **6 de los 9 campos den exactamente cero diferencias** en 7.571 productos es la
mejor prueba de que el mapeo confirmado por el usuario es correcto.

De las 14.167 celdas, **12 son cambios de contenido real** (correcciones de
especificación técnica) y **14.155 son de formato** (ceros iniciales), consecuencia
directa de la decisión 3.1.

> **ZK no es incondicionalmente más correcto que BD_PRODUCTOS.** Entre las 12
> diferencias de contenido, `TRHLI202862` propone `0-44000BPM` (frente a `0-4000BPM`,
> probable error de tipeo en ZK) y `G69001`/`G69002`/`G69003` pierden voltaje, color y
> potencia que BD_PRODUCTOS sí tiene. Por eso esta función es siempre selectiva y
> revisada, nunca una sincronización ciega.

---

## 11. Rendimiento

El análisis completo tarda ≈10 s en frío sobre los datos reales (carga de BD_PRODUCTOS +
TOTAL_ZK + SISTEMAS). Las cachés siguen el patrón ya establecido: clave por **ruta
resuelta**, invalidación por mtime + tamaño + `EXCEL_CACHE_TTL_SECONDS`, y
double-checked locking para que N peticiones concurrentes con caché fría no disparen N
recargas.

El resultado del análisis se guarda en memoria de proceso indexado por `analisis_id`,
para poder paginar sin recalcular. Nunca se persiste: el objeto persistente es el
preview inmutable, creado después y solo con lo seleccionado.

---

## 12. Pruebas

**91 pruebas nuevas**, todas en verde:

| Archivo | Nº | Cubre |
|---|---|---|
| `test_zk_consulta_service.py` | 21 | Fuentes reales, encabezados faltantes, hoja faltante, los 9 campos y su origen, trazabilidad, espacio de ORDEN, clave ausente vs. celda vacía, ceros iniciales, espacios exteriores, insensibilidad a mayúsculas, Modelo numérico, duplicados, colisiones, aislamiento de caché por ruta, integración con ZK real |
| `test_actualizar_data_service.py` | 45 | Las 9 clasificaciones, comparación textual estricta, vacío que no borra, una prueba por cada uno de los 9 campos, resumen, análisis que no escribe, fila completa, columnas calculadas excluidas, 11 columnas prohibidas, campo sin cambio, campo con ZK vacío, producto bloqueado, selección múltiple, XLSM/ZK cambiados, y dos ciclos de **escritura real sobre copia aislada** (fidelidad ZIP/VBA, ceros iniciales como texto, Modelo y Nº ORDEN intactos) |
| `test_actualizar_data_api.py` | 25 | Los 7 endpoints sin sesión → 401, estructura, paginado, filtros, búsqueda, límite acotado, preview, columnas prohibidas, fuente cambiada, exportación |

Frontend: **21 pruebas Vitest** en `ActualizarDataPage.test.tsx` (aviso de solo lectura,
no analiza al montar, resumen, huellas y rutas redactadas, comparación con origen ZK,
campos sin cambio ocultos, selección, campos no seleccionables, advertencias, rótulos de
espacio y sin-dato, seleccionar todos, deseleccionar, botón deshabilitado, secciones,
filtro por campo, búsqueda, exportación, preview completo, error, vista móvil).

Además se actualizó `test_api.py::test_solo_los_post_no_destructivos_conocidos_existen`
para incluir los dos POST nuevos, con la justificación de por qué no son destructivos.

**Total backend: 696 recolectadas** — 601 previas + 91 de ACTUALIZAR DATA + 4 del
despliegue productivo (`test_commit_exige_preview_id`,
`test_commit_no_acepta_una_ruta_destino_del_cuerpo`,
`test_reconciliar_exige_usuario_y_nota_suficiente`,
`test_los_interruptores_de_escritura_son_informativos_nunca_criticos`).
**Total frontend: 218** (209 + 9 de `CommitPanel.test.tsx`), todas en verde.

> **Cómo ejecutar la suite completa con la configuración productiva.** Con
> `EXCEL_PATH`/`ZK_PATH` apuntando a SMB la suite es **impracticable**: se midió un
> proceso con 47 min de reloj y solo 441 s de CPU — casi todo el tiempo es espera de I/O
> de red, no cálculo. La forma correcta es apuntar la corrida a **copias locales de los
> archivos productivos** (hash verificado idéntico) mediante variables de entorno, que
> tienen prioridad sobre el `.env`:
>
> ```
> EXCEL_PATH=…\temp\suite_local\Información de datos técnicos.xlsm \
> ZK_PATH=…\temp\suite_local\ZK_ORDENAMIENTO.xlsx \
> TEMP_DIR=…\temp \
> ENFORCE_PRODUCTION_PATH_GUARD=false \
>   pytest backend/tests
> ```
>
> `ENFORCE_PRODUCTION_PATH_GUARD=false` es necesario porque el `EXCEL_PATH` de prueba vive
> fuera de `PRODUCTION_ROOT`. **No pasar `PRODUCTION_ROOT=` vacío**: una variable de
> entorno vacía no equivale a `None` y rompe las pruebas que distinguen entorno local de
> productivo. **No sobrescribir `TEMP_DIR` a una ruta incompatible con el dry-run.** Los
> tres fallos de la primera corrida completa fueron exactamente estos artefactos de
> invocación, no defectos: los tres pasan al ejecutarlos con la configuración real.
>
> Nunca ejecutar dos lotes en paralelo: se contienden sobre el mismo recurso y ambos se
> degradan.

> **Nota operativa.** Cuatro pruebas de `test_xlsm_xml_writer.py` pasan
> `zk_path=Path("ZK_ORDENAMIENTO.xlsx")` **relativa**, así que solo pasan si pytest se
> ejecuta desde la raíz del proyecto (`pytest backend/tests`, como documenta
> `CLAUDE.md`). Ejecutarlas desde `backend/` las hace fallar con `ERROR_FUENTE`. Es una
> fragilidad preexistente respecto al directorio de trabajo, ajena a este módulo; se
> deja documentada, no corregida.

---

## 13. Validación en copias aisladas

Ciclo completo ejecutado sobre una copia íntegra del XLSM real
(`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` solo en un `Settings` en memoria; el
`.env` real nunca se tocó):

- **Ciclo feliz**: 7 productos, 9 celdas (3 descripciones + 2 ORDEN + 2×2 códigos de
  familia). Dry-run → `REPLACE_DISABLED` sin cambiar el hash. Commit → `COMPLETED` con
  las 12 transiciones completas.
- **Fidelidad ZIP/XML**: de 50 entradas, **solo `xl/worksheets/sheet1.xml` cambió**.
  `vbaProject.bin`, `workbook.xml`, `tables/table1.xml`, `sharedStrings.xml`,
  `styles.xml` y `[Content_Types].xml` idénticos byte a byte.
- **Valores escritos**: `'04'`, `'0228'`, `'02'` como **texto**, con sus ceros
  iniciales; `Modelo` y `Nº ORDEN` intactos en las 7 filas.
- **Negativas**: 7 columnas prohibidas rechazadas; campo sin cambio rechazado; fuente
  alterada → `PREVIEW_SOURCE_CHANGED`; preview ya consumido → `VALIDATION_FAILED`.
- **Restauración**: `rollback_from_backup` devolvió la copia a
  `8EF09F3F…B2E10`, idéntico al original real.
- **Originales**: hashes idénticos antes y después de todo el ejercicio.

---

## 14. Primer despliegue productivo (2026-08-07)

**Hora efectiva del corte: 2026-08-07T06:55:18-05:00.**

### Incorporación

Los dos archivos oficiales se copiaron **desde las fuentes locales** (nunca desde el legacy)
a `\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\`, vía temporal con nombre
inequívoco (`INCORPORACION_EN_CURSO_<marca>_<nombre>`) y `Move-Item` dentro del mismo
recurso. Hash verificado en el origen, en el temporal y en el destino final.

Verificación profunda **leyendo de vuelta desde la red**: ZIP válido (50 entradas,
`testzip` limpio), `vbaProject.bin` presente (37.376 bytes), 9 hojas, 93 columnas,
**7.571 productos**, 4 tablas, 6 gráficos, 3 dibujos, 2 vínculos externos; ZK con sus 3
hojas y 18.013 + 8.863 filas.

La carpeta productiva quedó con **exactamente los dos archivos oficiales**, sin copias
«final»/«nuevo»/«v2» ni temporales.

### Hallazgo: el ZK de la carpeta padre es más nuevo

`\\…\Productos SAFARI - Informacion\ZK_ORDENAMIENTO.xlsx` (05/08, 2.152.429 bytes) tiene
distinto hash que el local (31/07, 2.151.119 bytes). **Se comparó celda a celda antes de
decidir nada**: mismos encabezados, mismas 18.013 + 8.863 filas, **0 códigos distintos,
0 campos distintos, 0 cambios de ESTADO**. La diferencia de 1.310 bytes es reempaquetado
de Excel (alguien lo abrió y guardó sin cambiar datos). No hay pérdida de información.

> **Consecuencia operativa:** ahora existen dos copias de ZK en el servidor — la de la
> carpeta padre, que mantiene el equipo SAFARI, y la de `BD_MEJORADA`, que consume
> GTG.BIDATA. **Republicar ZK cada vez que el equipo actualice la de la carpeta padre es
> una operación separada y explícita** (sección 17 del encargo), nunca automática.

### Configuración productiva

```
EXCEL_PATH      = \\…\BD_MEJORADA\Información de datos técnicos.xlsm
ZK_PATH         = \\…\BD_MEJORADA\ZK_ORDENAMIENTO.xlsx
PRODUCTION_ROOT = \\…\BD_MEJORADA
LEGACY_EXCEL_PATH = \\…\Información de datos técnicos.xlsm   (protegido)
ENFORCE_PRODUCTION_PATH_GUARD = true
TEMP_DIR   = \\…\BD_MEJORADA\_TEMPORAL_GTG_BIDATA   (mismo recurso SMB → os.replace atómico)
BACKUP_DIR = C:\…\BD_MEJORADA\backups               (local, separado)
LOCK_DIR   = C:\…\BD_MEJORADA\locks                 (local, separado)
META_DB_PATH = C:\…\data\bd_mejorada_meta.sqlite3   (local)
```

**El código, el SQLite, los logs y los respaldos siguen siempre locales.**

Precheck: **`PRODUCCION_CON_ARCHIVO_INCORPORADO`**, todas las comprobaciones críticas en
verde. La barrera rechaza el legacy con `CAUSA: EXCEL_PATH_ES_LEGACY`.

### Validación en solo lectura y dry-run

Solo lectura: 7.571 productos leídos desde la red (7,6 s en frío), productos de
referencia correctos, VIGENTE determinado, ACTUALIZAR DATA con las mismas cifras que en
local, legacy nunca usado, archivos sin cambios.

Dry-run productivo: `REPLACE_DISABLED` con las 9 transiciones, respaldo en `BACKUP_DIR`
local (hash == original), temporal en el `TEMP_DIR` de red, hashes oficiales intactos,
historial registrado, locks liberados.

> El temporal pesa ~1 MB menos que el original. **Se verificó en vez de asumirlo**: el
> contenido sin comprimir difiere solo −418 bytes (el cambio real en `sheet1.xml`); el MB
> es nivel de compresión (Python comprime mejor que Excel). Las 50 entradas presentes y
> todos los componentes protegidos byte a byte idénticos.

### Primer commit real

Selección pequeña y conocida: **3 productos, 8 celdas**, solo formato de código.

| Fila | Modelo | Columna | Antes | Después |
|---|---|---|---|---|
| 2 | `241208` | CODIGO FAMILIA | `187` | `0187` |
| 2 | `241208` | CODIGO SUB-FAMILIA | `1` | `01` |
| 2 | `241208` | ORDEN | `4` | `04` |
| 3 | `260603` | CODIGO FAMILIA | `187` | `0187` |
| 3 | `260603` | CODIGO SUB-FAMILIA | `4` | `04` |
| 3 | `260603` | ORDEN | `1` | `01` |
| 4 | `261204` | CODIGO FAMILIA | `187` | `0187` |
| 4 | `261204` | ORDEN | `1` | `01` |

`COMPLETED` en 62,11 s, con las 12 transiciones: `PREVIEW_CREATED → PREVIEW_VALID →
WAITING_FOR_LOCK → LOCK_ACQUIRED → BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN →
TEMP_VERIFIED → READY_TO_REPLACE → REPLACED → POST_VALIDATION_PASSED → COMPLETED`.

Hash `8EF09F3F…B2E10` → `7EBA1264…694B1D`. **ZK sin cambios.**

Verificación independiente posterior:

- Respaldo recuperable, hash == estado previo al commit.
- De 50 entradas ZIP, **solo `xl/worksheets/sheet1.xml` cambió**; `vbaProject.bin`,
  `workbook.xml`, `tables/table1.xml`, `sharedStrings.xml`, `styles.xml`, `calcChain.xml`
  y `[Content_Types].xml` byte a byte idénticos; `testzip` limpio; 9 hojas.
- Los 8 valores escritos exactamente; **Modelo, Sku, Nº ORDEN y descripción intactos**.
- Un producto de control (`8100B-S/24`) sin tocar.
- ACTUALIZAR DATA pasa de 14.167 a **14.159** celdas pendientes (−8) y los 3 productos
  pasan a `COINCIDENTE_SIN_CAMBIOS` — el ciclo cierra.
- Historial con los 8 cambios (columnas E/G/J), hashes antes/después y las 12 transiciones.
- Sin locks ni temporales abandonados; carpeta productiva con exactamente 2 archivos;
  legacy intacto (6.748.806 bytes).

> **Métricas de calidad comprobadas contra el respaldo, no asumidas.** El dashboard
> reporta 33 productos con errores Campo/Valor y 38 errores. Se recalculó el mismo
> dashboard sobre el respaldo (estado previo) y da **exactamente lo mismo**: la cifra es
> preexistente, no la introdujo este commit (que no tocó ninguna columna Campo/Valor).

### Defectos reales encontrados al activar producción

1. **`production_readiness_service`**: los checks de `WRITE_ENABLED` y
   `ALLOW_ORIGINAL_REPLACEMENT` eran **críticos y exigían `false`**, así que habilitar la
   escritura hacía que el precheck respondiera `BLOQUEADO` — al revés de lo correcto — y
   dejaba la rama `LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO` de `_classify` como
   **código inalcanzable**. Ahora solo reportan el estado; el nivel lo decide `_classify`.
2. **`/api/status/technical`**: `commit_habilitado` era la constante `False` y
   `modo_solo_lectura` solo miraba `WRITE_ENABLED`. Con el commit conectado, la pantalla
   de estado técnico habría **afirmado lo contrario de la verdad** justo cuando más
   importa. Ahora ambos se derivan del doble candado.
3. **Temporales de prueba en la carpeta productiva**: correr la suite con la configuración
   productiva dejó 5 temporales en el `TEMP_DIR` de red (los dry-run de las pruebas).
   Eliminados con una barrera que solo borra dentro de `_TEMPORAL_GTG_BIDATA`, solo
   archivos con la marca `_tmp_`, y nunca ninguno de los dos oficiales.

### Pruebas afectadas por habilitar la escritura

**Diez** pruebas afirmaban que la escritura estaba deshabilitada leyendo el `.env` real
(nueve encontradas en el primer barrido, más `test_health_live_ready.py::
test_health_ready_es_publico_y_no_expone_ruta_ni_hash`, que apareció al correr la suite
completa: el endpoint público de salud debe **reportar** el estado real para un monitor
externo, no fijarlo; lo que sigue garantizado es que solo expone booleanos).
**No se debilitaron: se hicieron independientes del despliegue**, que es lo correcto para
una prueba unitaria. Ahora fuerzan el estado que quieren probar con `Settings` explícitos
(fixture `client_bloqueado` en `test_save_api.py`, `_CAMPOS_CONTROLADOS` en
`test_production_path_guard.py`) y verifican el **contrato del doble candado** en vez de
una configuración concreta. `test_write_guard.py` pasó de «el `.env` real tiene false» a
«ambos interruptores están declarados y hacen falta los dos». Los hashes fijos en
`test_status_api.py` se sustituyeron por comparaciones antes/después.

### Interfaz de guardado real

`POST /api/save/commit` quedó conectado (antes respondía 503 incondicionalmente), y
`frontend/src/components/audit/CommitPanel.tsx` lo expone con **doble confirmación
deliberadamente incómoda**: casilla de revisión + escribir `GUARDAR`. Solo aparece si el
build se compiló con `VITE_ENABLE_REAL_SAVE=true`; el backend rechaza igualmente si sus
interruptores están en `false`, así que es una barrera de interfaz sobre otra de
configuración, nunca la única.

Endpoint nuevo `POST /api/save/reconciliar` para cerrar administrativamente una operación
`UNCERTAIN_REQUIRES_RECONCILIATION`. Exige una nota de al menos 10 caracteres: nunca se
reintenta una operación incierta a ciegas.

---

## 15. Publicación selectiva a producción

**IMPLEMENTADA el 2026-08-07** — ver `docs/ACTUALIZACION_FUENTES_PRODUCTIVAS.md` para el
detalle completo. `backend/app/services/source_publication_service.py`, CLI
`scripts/publicar_fuentes_productivas.py`, envoltorio `ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd`,
10 pruebas en `backend/tests/test_source_publication_service.py`.

Se implementó tal como se había previsto abajo, más una salvaguarda que el diseño original
no contemplaba: **divergencia administrada**. Tras el primer commit productivo, el XLSM de
la red ya no es una copia del local (GTG.BIDATA lo edita), así que «el local cambió» no
implica «hay que copiarlo encima» — hacerlo descartaría lo guardado por la aplicación. El
servicio detecta ese caso consultando el historial (`source_hash_after` de una operación
`COMPLETED`) y **bloquea** en vez de resolverlo por su cuenta: no existe regla de negocio
confirmada para fusionar ambos lados, y este proyecto no inventa reglas. ZK no tiene esa
ambigüedad porque GTG.BIDATA solo lo lee.

El diseño previsto (y ya soportado por las piezas existentes) era:

- Solo pueden publicarse `Información de datos técnicos.xlsm` y `ZK_ORDENAMIENTO.xlsx`
  hacia `PRODUCTION_ROOT`. `production_path_guard` ya rechaza el legacy, las extensiones
  incorrectas y los nombres de archivo intermedio.
- Si solo cambió el XLSM, se publica el XLSM; si solo cambió ZK, solo ZK; si ninguno
  cambió, no se copia nada («DATA ya se encuentra actualizada»).
- Si cambiaron ambos, es una operación coordinada con locks en orden fijo y un
  identificador común, con los estados ya definidos en `OperationStatus`
  (`UNCERTAIN_REQUIRES_RECONCILIATION`, `BLOCKED_PENDING_RECONCILIATION`, `RECONCILED`).
- Los backups nunca se mezclan con los archivos oficiales.

Ver `docs/PRIMER_DESPLIEGUE_PRODUCCION.md`.
