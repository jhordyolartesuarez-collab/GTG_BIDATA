# ACTUALIZAR DATA — mapeo de campos, demostrado contra los archivos reales

**Fase 1, 2026-08-26; revisada el 2026-08-27.** Todo lo de este documento se obtuvo leyendo el XLSM y el
ZK productivos. Ninguna cifra está estimada y ninguna columna está supuesta.

Estado de las fuentes al medir (**revisado el 2026-08-27**, ver §0):

| | Valor |
|---|---|
| XLSM | `D6ED5A48CE9F6D9CF385FEDC523D35FB84F8E48B7C9F3E45C679562A2905A6A4` |
| ZK | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` |
| Tabla | `data`, 7.622 productos, 93 columnas mapeadas, `A1:CL7623` |
| TOTAL_ZK | 18.280 filas · **SISTEMAS** 9.129 filas |

---

## 0. El XLSM cambió entre el 26 y el 27, y la cadena lo explica

La medición se hizo primero el 2026-08-26 sobre `82BC23C3…43047C`. Al reanudar
el 2026-08-27 el hash era otro. Reconstrucción, en este orden:

```
82BC23C3…43047C   estado del 2026-08-26 (último dry-run lo respaldó así, 2.444.727 bytes)
      ↓  guardado hecho FUERA de GTG.BIDATA — no registrado
EA1C4E7A…879A48   respaldo de la operación siguiente, 2.830.861 bytes
      ↓  6b62cc8621e44d2f93302a0bf4c26ce4 · JOLARTE · EDIT · COMPLETED · 2026-08-27T09:55
D6ED5A48…05A6A4   estado actual
```

La operación `6b62cc86` es legítima y completa: recorrió el pipeline entero
(`PREVIEW_VALID → LOCK_ACQUIRED → BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN →
TEMP_VERIFIED → REPLACED → POST_VALIDATION_PASSED → COMPLETED`) y escribió 4
celdas en un solo producto (`TW225089`, fila 5808, Campo17/Valor17/Campo18/
Valor18). **Su respaldo vale exactamente `EA1C4E7A…`**, lo que corrobora de
forma independiente su `source_hash_before`.

El tramo `82BC23C3 → EA1C4E7A` queda registrado formalmente como
**`CAMBIO_EXTERNO_NO_REGISTRADO`**, y **no** como una operación COMPLETED de
GTG.BIDATA: no tiene `operation_id`, ni usuario, ni respaldo del pipeline. Es
un guardado hecho directamente en Excel, algo que el proyecto contempla («el
hash productivo cambia con cada guardado normal»). Creció 386 KB. La
segmentación la produce `history_db.procedencia_del_archivo()`; el registro
completo está en [UPDATE_DATA_AUDIT.md](UPDATE_DATA_AUDIT.md) sección 2.

Lo que sí se comprobó, porque un guardado manual de Excel puede reintroducir
partes que este proyecto prohíbe:

| Invariante | Estado |
|---|---|
| `xl/calcChain.xml` | **ausente** |
| `xl/externalLinks/` | **ausente** |
| `xl/connections.xml` | **ausente** |
| `xl/vbaProject.bin` | **presente** (debe conservarse) |
| Fórmulas `<f>` en la hoja | **0** |
| `calculatedColumnFormula` en la tabla | **0** |
| Entradas del paquete | 17 |

Conforme a la sección 2.5 del encargo (el cambio lo explica una operación
COMPLETED legítima), **se adopta `D6ED5A48…` como referencia** y no se detiene
la fase. Las cifras de este documento se volvieron a medir contra ese estado y
salieron **idénticas**: las ediciones tocaron columnas de especificaciones, no
los nueve campos que ACTUALIZAR DATA sincroniza.

---

## 1. El mapeo ya existía, y está verificado

ACTUALIZAR DATA **no se construye desde cero**: existe desde el 2026-08-07 con
sus reglas confirmadas por el usuario. El mapeo vive en un único sitio,
`zk_consulta_service.CONSULTA_FIELD_SOURCES`, y reproduce la hoja `CONSULTA` de
ZK — que no es una fuente de datos, sino un bloc de consulta manual cuyas
fórmulas se verificaron una a una.

Lo que sigue es esa tabla comprobada de nuevo hoy contra los archivos:

| Campo | Encabezado ZK | Hoja ZK | ¿Existe? | Encabezado BD_PRODUCTOS | Col. | Cobertura en ZK |
|---|---|---|---|---|---|---|
| `sku` | `SKU` | TOTAL_ZK | sí | `Sku` | B | 18.270 / 18.270 |
| `descripcion` | `NOMBRE` | TOTAL_ZK | sí | `Descripción Corta` | C | 18.270 / 18.270 |
| `marca` | `MARCA` | TOTAL_ZK | sí | `Marca` | D | 18.270 / 18.270 |
| `codigo_familia` | `Cod_Familia` | **SISTEMAS** | sí | `CODIGO FAMILIA` | E | 9.119 / 9.119 |
| `familia` | `FAMILIA` | TOTAL_ZK | sí | `FAMILIA` | F | 18.270 / 18.270 |
| `codigo_subfamilia` | `CodSub` | **SISTEMAS** | sí | `CODIGO SUB-FAMILIA` | G | 9.119 / 9.119 |
| `subfamilia` | `SUB-FAMILIA` | TOTAL_ZK | sí | `SUB-FAMILIA` | H | 18.270 / 18.270 |
| `lnegocio` | `MAQUINARIA` | TOTAL_ZK | sí | `L.NEGOCIO` | I | 18.270 / 18.270 |
| `orden` | `ORDEN` | TOTAL_ZK | sí | `ORDEN` | J | **8.234 / 18.270** |

Tres cosas que no son obvias y que están comprobadas, no supuestas:

1. **Dos hojas fuente, no una.** Siete campos salen de `TOTAL_ZK` y dos
   (`Cod_Familia`, `CodSub`) de `SISTEMAS`. Un producto que está en TOTAL_ZK y
   no en SISTEMAS recibe vacío en esos dos, y se avisa.
2. **`L.NEGOCIO` se lee de una columna llamada `MAQUINARIA`.** El nombre no
   coincide con el destino; el contenido sí. Resolverlo por posición habría
   funcionado por casualidad; se resuelve por nombre.
3. **`ORDEN` solo tiene valor en 8.234 de 18.270 filas.** El resto está vacío, y
   la fórmula de CONSULTA convierte ese vacío en un **espacio literal** `" "`.
   230 filas de BD_PRODUCTOS ya lo contienen: es la huella del procedimiento
   manual real.

### Columnas que existen y quedan FUERA a propósito

| Nombre lógico | Encabezado | Columna |
|---|---|---|
| `norden` | `Nº ORDEN` | **CI** |
| `avance` | `AVANCE` | **CJ** |
| `vigente` | `VIGENTE` | **CK** |
| `ftweb` | `FT. WEB` | **CL** |
| `aplicacion` | `Aplicación` | K |
| `recomendaciones` | `Recomendaciones` | L |
| `observaciones` | `Observaciones` | M |

Campo1..Valor31 y Carac1..Valor.6 tampoco están autorizados.
`ensure_only_authorized_fields()` lo comprueba en **cada** frontera, no una vez.

> **CI — Nº ORDEN no es el ORDEN de ZK.** Son dos columnas distintas y no deben
> confundirse: `ORDEN` (J) es un dato descriptivo que viene de ZK; `Nº ORDEN`
> (CI) es el correlativo interno de BD_PRODUCTOS, que esta función no toca
> jamás para un producto existente.

---

## 2. Identidad: determinista, sin coincidencias aproximadas

| Medida | Valor |
|---|---|
| Claves de Modelo únicas en BD_PRODUCTOS | 7.622 |
| Modelos duplicados en BD_PRODUCTOS | **0** |
| SKU duplicados en BD_PRODUCTOS | **0** |
| Duplicados en TOTAL_ZK | 10 |
| Duplicados en SISTEMAS | 10 |
| Colisiones de normalización en ZK | 10 |

El cruce es por Modelo normalizado. Un duplicado o una colisión **bloquea la
clave completa**: no se elige "la primera coincidencia" como haría un `VLOOKUP`.

---

## 3. El hallazgo que cambia la lectura de esta función

La auditoría de solo lectura sobre los 7.622 productos tarda **1,2 s** y
propone **14.634 celdas** en 7.257 productos. Visto así parece que casi todo el
catálogo está desactualizado. No lo está.

Clasificando **por qué** difiere cada celda:

| Naturaleza de la diferencia | Celdas | % |
|---|---|---|
| Solo ceros iniciales (`187` → `0187`) | **14.091** | **96,3 %** |
| **Valor realmente distinto** | **482** | **3,3 %** |
| Mismo número, otro formato (`0` → `00`) | 51 | 0,3 % |
| Destino vacío y ZK con valor | 9 | 0,1 % |
| Solo espacios alrededor | 1 | 0,0 % |
| **Total** | **14.634** | |

Y los 482 cambios reales, por campo:

| Campo | Cambios reales | Ejemplo |
|---|---|---|
| `orden` | 391 | `A26786`: `8` → `10` |
| `subfamilia` | 35 | `THT1K0301`: `00-00-00 ALICATES TOTAL` → `00-00-01 SET ALICATES TOTAL` |
| `codigo_subfamilia` | 30 | `THT1K0301`: `1` → `41` |
| `descripcion` | 22 | `JBA-5391`: `…37PULG 4 SECCIONES` → `…37PULG 3 SECCIONES` |
| `codigo_familia` | 2 | `TAC2214051`: `203` → `0184` |
| `marca` | 1 | `TG5622611`: `SAFARI` → `TOTAL` |
| `familia` | 1 | `TG5622611`: `SM0701 - EQUIPOS DE JARDÍN` → `SM0902 - TOTAL-HERRAMIENTAS ELÉCTRICAS` |
| `sku` | **0** | — |
| `lnegocio` | **0** | — |

### Qué significa, y qué NO

Los 14.091 de ceros iniciales **no son ruido que haya que descartar**. La
decisión confirmada el 2026-08-07 es deliberada: ZK es la autoridad de formato y
el cero inicial se recupera, porque `0187` es el código correcto y `187` es lo
que quedó al pasar por una celda numérica de Excel. Proponerlos es correcto.

Lo que sí es un problema es **presentarlos igual que los otros 482**. Un usuario
que ve «7.257 productos con cambios» no puede distinguir la corrección de
formato masiva de las 35 subfamilias que de verdad cambiaron de nombre. Por eso
la sección 9 del encargo pide una clasificación propia,
`VALORES_EQUIVALENTES_NORMALIZADOS`, y un filtro que la separe.

**La regla no cambia; cambia la etiqueta y el filtro.** Se sigue proponiendo lo
mismo, pero el usuario puede ver por separado «corregir formato» y «cambió el
dato».

---

## 4. Productos que solo están en un lado

| | Cantidad |
|---|---|
| Solo en BD_PRODUCTOS (no están en ZK) | **0** |
| Solo en ZK (no están en BD_PRODUCTOS) | **10.648** |

Que sean 0 los primeros es una noticia buena y verificable: todo el catálogo
productivo tiene respaldo en ZK.

Los 10.648 restantes son el catálogo mayorista completo de ZK, que incluye
mucho más de lo que BD_PRODUCTOS gestiona. **No se dan de alta automáticamente**
(sección 33) y no se les asigna `Nº ORDEN` en esta fase.

---

## 5. Verificación previa (sección 4 del encargo)

| Comprobación | Resultado |
|---|---|
| Disponibilidad del XLSM | `AVAILABLE`, sin marcador de Excel abierto |
| Disponibilidad de ZK | `AVAILABLE`, sin marcador de Excel abierto |
| Candado vigente sobre el XLSM | ninguno |
| Conciliación pendiente | ninguna (el último marcador está `RECONCILED`) |
| Bloqueo de mantenimiento | ninguno (el último está `MAINTENANCE_RELEASED`) |
| Operaciones sin cerrar | 1 · `a829fba5` · `GLOBAL_CALCULATED_COLUMNS_MIGRATION` en `PLAN_CREATED`, `dry_run=1`, sin reemplazo |
| Otro proceso de actualización global activo | ninguno |

La operación abierta es un **plan de dry-run** de la migración CJ/CK/CL del
2026-08-24 que nunca se ejecutó. No sostiene ningún candado, no tocó el archivo
y no bloquea esta fase; queda anotada para cerrarla en su momento.

---

## 6. Dos cosas que el encargo nuevo replantea

### `SKU` — el encargo pide dos cosas distintas

La sección 6 lo lista como campo mapeado y sincronizable; la sección 11 dice que
cambiar SKU es sensible, que no debe actualizarse automáticamente y que exige
resolución explícita.

Las dos son compatibles si SKU **sigue mapeado pero deja de ser seleccionable
como los demás**: se muestra la diferencia y se exige una confirmación propia.
Es lo que se implementará, y hoy no tiene coste práctico — **ZK no propone
ningún cambio de SKU** en los 7.622 productos.

### CK, CJ y CL — es ampliación, no contradicción

El módulo actual deja fuera AVANCE / VIGENTE / FT. WEB **a propósito**, y así
está documentado. Las secciones 13, 14 y 15 piden justamente esa otra mitad. No
contradice nada: se añade sobre lo que existe, con `vigente_service`,
`avance_service` y `ft_web_service`, sin reimplementar sus reglas.

La regla de CL del encargo (sección 14) se comprobó contra `ft_web_service` y
**coincide exactamente**, incluido que `DESCONTINUADO` no fuerza `NO`.

---

## 7. CK, CJ y CL — qué se mueve y qué no (fase 2, 2026-08-27)

Comprobado leyendo los servicios, no supuesto:

| Columna | De qué depende | ¿Puede moverla ACTUALIZAR DATA? |
|---|---|---|
| **CJ** AVANCE | Aplicación, Recomendaciones, Observaciones, las 31 parejas Campo/Valor y Carac1..4 | **No.** Ninguno de los nueve campos sincronizados está en esa lista. |
| **CK** VIGENTE | Solo el Modelo, contra ZK | No por sincronizar un campo, pero **se consulta siempre**: desde la migración es un valor almacenado y puede haberse quedado atrás. |
| **CL** FT. WEB | L.NEGOCIO y el AVANCE propuesto | **Sí**, si cambia `lnegocio` — el único campo sincronizado del que depende un cálculo. |

Medido sobre los 7.622 productos reales:

| | Resultado |
|---|---|
| CK `SIN_CAMBIO` | **7.622** — el VIGENTE almacenado ya coincide con ZK en todo el catálogo |
| CK bloqueantes (`NO_DETERMINADO` / `AMBIGUO` / `MODELO_NO_ENCONTRADO`) | **0** |
| Productos cuyo CL cambiaría | **0** (ningún cambio de L.NEGOCIO propuesto) |

CL solo se recalcula donde L.NEGOCIO cambia. Recalcularlo para los 7.622 sería
pagar por una respuesta ya conocida; el pipeline de guardado lo recalcula de
todos modos al aplicar.

### Desglose por clasificación, con el catálogo ya conectado

| Clasificación | Celdas |
|---|---|
| `VALORES_EQUIVALENTES_NORMALIZADOS` | **14.143** |
| `ACTUALIZAR_DESDE_ZK` | **482** |
| `DESTINO_VACIO_FUENTE_CON_VALOR` | **9** |
| **Total seleccionable** | **14.634** |

Los dos conteos valen **14.143**. El desglose de la sección 3 los reparte en
tres cubos (`SOLO_CEROS_INICIALES` 14.091 + `MISMO_NUMERO_DISTINTO_FORMATO` 51
+ `SOLO_ESPACIOS_ALREDEDOR` 1) que el catálogo agrupa en una sola etiqueta.
El cruce cubo a cubo, la celda concreta del tercer cubo y la separación entre
celdas, productos y filas están en
[UPDATE_DATA_AUDIT.md](UPDATE_DATA_AUDIT.md) sección 1.

### Un fallo encontrado al correr contra datos reales

La primera versión del clasificador proponía **239** celdas de
`DESTINO_VACIO_FUENTE_CON_VALOR` en vez de 9. Las 230 sobrantes son las filas
cuyo `ORDEN` es el **espacio literal** en los dos lados: como `" ".strip()` es
vacío, caían en la rama de «destino vacío» antes de llegar a la comprobación de
igualdad. Dos valores iguales no son un cambio, por vacíos que parezcan; la
comprobación de igualdad pasó a ser la primera de todas y hay una prueba de
regresión que lo fija.

### Rendimiento (sección 28)

| Etapa | Tiempo |
|---|---|
| Carga de BD_PRODUCTOS (7.622 filas) | 2.363 ms |
| Carga de ZK CONSULTA (TOTAL_ZK + SISTEMAS) | 1.995 ms |
| Carga de ZK VIGENTE | 1.688 ms |
| **Análisis completo con las cachés calientes** | **2.356 ms** |

Los índices se construyen una sola vez y las tres cachés se resuelven una vez
por pasada, nunca por producto.

---

## 8. Nota sobre un documento citado

El encargo pide leer `docs/THREE_WAY_IMPORT_COMPARISON.md`. Ese archivo no
existe: la comparación de tres vías se documentó en
[PRODUCT_XLSX_IMPORT.md](PRODUCT_XLSX_IMPORT.md) sección 5, que es la que se ha
usado como referencia y la que se reutilizará aquí.
