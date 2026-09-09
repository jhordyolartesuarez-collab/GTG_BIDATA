# ACTUALIZAR DATA — auditoría y procedencia

**2026-08-27.** Este documento registra dos cosas que deben quedar fijadas
antes de crear ningún plan: la resolución de una discrepancia de conteo y la
clasificación formal de un cambio productivo no registrado.

---

## 1. Discrepancia de conteo: 14.142 esperadas vs 14.143 clasificadas

**No hay una celda de más.** Los dos conteos valen **14.143**. La cifra 14.142
sumó dos de los tres cubos de equivalencia y omitió el tercero.

La función de la Fase 1 repartía las diferencias en cinco cubos. Vuelta a
ejecutar hoy sobre el mismo estado, da:

| Cubo de la Fase 1 | Celdas | ¿Es equivalencia de forma? |
|---|---|---|
| `SOLO_CEROS_INICIALES` | 14.091 | sí |
| `MISMO_NUMERO_DISTINTO_FORMATO` | 51 | sí |
| `SOLO_ESPACIOS_ALREDEDOR` | **1** | **sí — el cubo omitido** |
| `SOLO_MAYUSCULAS` | 0 | sí |
| `VALOR_REALMENTE_DISTINTO` | 482 | no |
| `DESTINO_VACIO_FUENTE_CON_VALOR` | 9 | no |
| **Total** | **14.634** | |

`14.091 + 51 + 1 + 0 = 14.143`, que es exactamente lo que el catálogo central
clasifica como `VALORES_EQUIVALENTES_NORMALIZADOS`.

### Cruce cubo a cubo

Ninguna celda cambió de naturaleza; el vocabulario nuevo es más grueso y
agrupa los cubos de forma en uno solo:

| Fase 1 | → | Fase 2 | Celdas |
|---|---|---|---|
| `SOLO_CEROS_INICIALES` | → | `VALORES_EQUIVALENTES_NORMALIZADOS` | 14.091 |
| `MISMO_NUMERO_DISTINTO_FORMATO` | → | `VALORES_EQUIVALENTES_NORMALIZADOS` | 51 |
| `SOLO_ESPACIOS_ALREDEDOR` | → | `VALORES_EQUIVALENTES_NORMALIZADOS` | 1 |
| `VALOR_REALMENTE_DISTINTO` | → | `ACTUALIZAR_DESDE_ZK` | 482 |
| `DESTINO_VACIO_FUENTE_CON_VALOR` | → | `DESTINO_VACIO_FUENTE_CON_VALOR` | 9 |

### La celda del cubo omitido

| Atributo | Valor |
|---|---|
| Fila de Excel | **7575** |
| Modelo | `TSPUG62` |
| SKU | `27938` |
| Campo | `descripcion` |
| Encabezado destino | `Descripción Corta` (columna **C**) |
| Origen en ZK | `TOTAL_ZK` · `NOMBRE` · fila **17925** |
| Valor en BD_PRODUCTOS | `GUANTES DE TRABAJO XL PU ALTA PRECISION` (39 caracteres) |
| Valor en ZK | `GUANTES DE TRABAJO XL PU ALTA PRECISION ` (40 caracteres, **espacio final**) |
| Normalización | «Solo cambian los espacios de los extremos.» |
| Clasificación anterior | `SOLO_ESPACIOS_ALREDEDOR` |
| Clasificación actual | `VALORES_EQUIVALENTES_NORMALIZADOS` |
| Severidad | `BAJA` |
| Causa del cambio de etiqueta | Reagrupación de vocabulario, no un cambio de comportamiento: la Fase 1 tenía un cubo propio para el espacio sobrante y el catálogo lo agrupa con las demás equivalencias de forma. La celda se sigue proponiendo igual. |

### Unidades, separadas

Mezclarlas es la vía rápida a un número que no significa nada:

| Unidad | Cantidad |
|---|---|
| **Celdas** seleccionables | **14.634** |
| **Productos** con al menos una celda | **7.257** |
| **Filas** de Excel distintas afectadas | **7.257** |
| **Productos** totales en BD_PRODUCTOS | 7.622 |

Productos y filas coinciden porque no hay Modelos duplicados en BD_PRODUCTOS
(0 duplicados verificados). No es una identidad general: si hubiera duplicados,
un producto podría abarcar más de una fila.

Comprobación aritmética: `14.143 + 482 + 9 = 14.634` = `celdas_seleccionables`.

---

## 2. Registro formal del cambio externo

El tramo `82BC23C3…43047C → EA1C4E7A…879A48` queda registrado como:

> ### `CAMBIO_EXTERNO_NO_REGISTRADO`

**No es una operación COMPLETED de GTG.BIDATA** y no debe presentarse como tal.
No tiene `operation_id`, ni usuario, ni estado, ni respaldo asociado. El
historial no lo explica porque no puede: ocurrió fuera del sistema.

### Procedencia diferenciada del hash vivo

La referencia viva es `D6ED5A48CE9F6D9CF385FEDC523D35FB84F8E48B7C9F3E45C679562A2905A6A4`,
y su procedencia tiene **dos tramos de naturaleza distinta**:

| # | Tramo | Tipo | Explicación |
|---|---|---|---|
| 1 | `82BC23C3…` → `EA1C4E7A…` | **`CAMBIO_EXTERNO_NO_REGISTRADO`** | Guardado manual externo. Sin operación, sin usuario, sin respaldo del pipeline. +386 KB. |
| 2 | `EA1C4E7A…` → `D6ED5A48…` | **`OPERACION_GTG_BIDATA`** | `6b62cc8621e44d2f93302a0bf4c26ce4` · JOLARTE · EDIT · `COMPLETED` · 2026-08-27T09:55 · 4 celdas · respaldo disponible |

Esta diferenciación **no es solo documental**: la produce
`history_db.procedencia_del_archivo()`, que segmenta la cadena comparando el
`source_hash_after` de cada reemplazo con el `source_hash_before` del
siguiente. Cuando no encajan, hay un tramo que el pipeline no hizo, y se
etiqueta como externo. Seis pruebas lo fijan, incluida una que exige que un
tramo externo nunca lleve `estado`, `usuario` ni `operation_id`.

### Evidencia que corrobora el tramo 2 de forma independiente

El respaldo que tomó la operación `6b62cc86` **antes** de reemplazar vale
exactamente `EA1C4E7A…879A48` (2.830.861 bytes). Es decir: el `source_hash_before`
que declara la operación no depende solo de lo que ella misma escribió en el
historial, sino que un artefacto en disco lo confirma.

### Evidencia conservada del estado del paquete

Comprobado sobre el XLSM vivo **después** de ambos tramos, porque un guardado
manual de Excel puede reintroducir partes que este proyecto prohíbe:

| Invariante | Estado | Detalle |
|---|---|---|
| `xl/calcChain.xml` | **ausente** | — |
| `xl/externalLinks/` | **ausente** | — |
| `xl/connections.xml` | **ausente** | — |
| `xl/vbaProject.bin` | **presente** | 37.376 bytes — debe conservarse |
| Fórmulas `<f>` en la hoja | **0** | sobre `xl/worksheets/sheet1.xml` (12.481.990 bytes) |
| `calculatedColumnFormula` | **0** | sobre `xl/tables/table1.xml` |
| Tabla `data` | **`A1:CL7623`** | 7.622 productos + encabezado |
| Entradas del paquete | **17** | |

Ninguna de las dos escrituras rompió un invariante.

### Qué implica para la comparación

Un tramo externo significa que **el historial no contiene toda la verdad**
sobre ese intervalo. En consecuencia, y conforme al encargo:

- la interfaz debe mostrar una **advertencia de procedencia** cuando la cadena
  contenga un tramo externo;
- la comparación de tres vías **no puede fiarse solo del hash global**: hay que
  revalidar **por fila**, comparando Modelo, SKU y el valor de cada celda;
- un cambio de hash global **no invalida el plan entero**: se conservan los
  cambios seguros y se bloquean solo los conflictos reales.
