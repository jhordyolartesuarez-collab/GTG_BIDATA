# Rendimiento de ACTUALIZAR DATA

Fase 2026-08-27. Mediciones REALES sobre el XLSM y el ZK productivos (siempre
en solo lectura, siempre escribiendo sobre copias descartables).

Referencia viva de todas las mediciones de esta página:

- XLSM `EB62673A25BADC97BEA657A75B7867D527163FE9307EFA3452EF98A865302F1D`
  (2.413.554 bytes, 7.622 productos, hoja `sheet1.xml` de 11,9 MB / 7.623 filas)
- ZK `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776`

## 1. El cuello de botella

`write_plan` aplica cada celda contra el texto completo de la hoja y, por cada
fila tocada, reconstruye el producto leyendo ~90 celdas de la misma forma. Son
del orden de **100 barridos de 11,9 MB por fila tocada**, más varias copias
completas de la cadena.

Consecuencia que importa para interpretar las cifras: **el coste lo manda el
número de FILAS, no el de celdas.** Tres celdas de la misma fila cuestan casi
lo mismo que una.

Eso explica la aparente contradicción entre dos medidas del «mismo» trabajo de
491 celdas:

| Reparto de las 491 celdas | Filas | `write_plan` |
|---|---|---|
| 3 por fila (banco de pruebas) | 164 | 119,0 s |
| ~1 por fila (modo sustantivo real) | 426 | ~506 s (histórico) |

No son cifras en conflicto: 0,73 s/fila × 426 ≈ 309 s, más el coste de
`tracemalloc` que el propio ensayo activa (§4) ≈ 500 s.

## 2. Comparación directa de los dos escritores

`scripts/benchmark_escritores.py --celdas 491 --escritor ambos --memoria`.
Mismo plan, mismas condiciones, copia local (sin red) para aislar el coste del
escritor. Informe completo en `reports/benchmark_escritores_491.json`.

| | `write_plan` | `write_plan_batch` |
|---|---|---|
| Celdas / filas | 491 / 164 | 491 / 164 |
| **Tiempo total** | **119,03 s** | **10,37 s** |
| Celdas por segundo | 4,12 | 47,36 |
| Segundos por fila | 0,726 | 0,063 |
| Salida (bytes) | 2.421.261 | 2.421.261 |

- **Aceleración: 11,5× (108,66 s ahorrados).**
- **Equivalencia: `entradas_distintas: []`** — los dos paquetes tienen las
  mismas entradas y cada entrada byte a byte idéntica.
- XLSM productivo intacto (`xlsm_productivo_intacto: true`).

### Desglose por fase del camino por lote

| Fase | Tiempo |
|---|---|
| Carga del XML de la hoja (11,9 MB) | 0,036 s |
| Construcción del índice (7.623 filas) | 0,164 s |
| Serialización de la hoja | 0,005 s |
| Aplicación de los cambios + CJ/CK/CL | ~10,1 s |

Cargar, indexar y serializar la hoja entera cuesta **0,2 s**. Todo lo demás es
trabajo por fila (reconstruir el producto y recalcular CJ/CK/CL), que es
irreducible sin cambiar reglas de negocio. El objetivo de la sección 17 del
encargo —una carga y una serialización por ensayo— está cumplido.

### Memoria

Medida en una pasada aparte, con `tracemalloc` (§4):

| | Pico | Por 1.000 celdas |
|---|---|---|
| `write_plan_batch`, 491 celdas | 61,0 MB | 124,2 MB |

## 3. Ensayos aislados reales, los tres modos

> **Estas cifras corresponden a la PRIMERA versión del escritor por lote.**
> Después de medirlas se encontró y corrigió un defecto propio: el pre-paso de
> fórmulas compartidas barría la hoja entera una vez por celda a escribir
> (~218 s de los 608 s del modo combinado; ver
> `docs/UPDATE_DATA_BATCH_XML_WRITER.md` §3). La tabla siguiente es, por tanto,
> una **cota superior** de lo que hace el código vigente. Las cifras
> remedidas están en §3 bis.


`scripts/dryrun_tres_modos.py`. Cada modo con su propio análisis, plan,
`operation_id`, copia descartable y registro en `update_data_dryruns`; ninguna
copia se reutiliza entre modos. Informe en `reports/dryrun_tres_modos.json`.

| Modo | Celdas | Productos (filas) | Análisis | Crear plan | **Ensayo** | Resultado |
|---|---|---|---|---|---|---|
| `SOLO_CAMBIOS_SUSTANTIVOS` | 491 | 426 | 8,10 s | 0,20 s | **90,0 s** | OK |
| `SOLO_NORMALIZACIONES` | 14.143 | 7.216 | 2,37 s | 0,39 s | **583,0 s** (9,7 min) | OK |
| `CAMBIOS_Y_NORMALIZACIONES` | 14.634 | 7.257 | 2,44 s | 0,41 s | **608,2 s** (10,1 min) | OK |

En los tres: **0 conflictos, 0 celdas omitidas, 0 invariantes rotas**, todas las
celdas previstas escritas, y cada modo con su propio `plan_id`,
`operation_id`, copia descartable y hash final distinto:

| Modo | `operation_id` | Hash final de la COPIA |
|---|---|---|
| Sustantivo | `0442da0a…` | `F7E29941…A4FF5799` |
| Normalizaciones | `8cd7a5b2…` | `23D4E733…E73D1594` |
| Combinado | `e8e10a05…` | `1590A400…C3F6F2A0` |

El desglose por naturaleza del modo combinado reproduce la partición **en las
celdas realmente escritas**, no sólo en las candidatas: 491 sustantivas +
14.143 normalizaciones = 14.634.

**XLSM y ZK productivos con el mismo hash antes y después de los tres ensayos**
(`produccion_intacta: true`).

### Lo que cambió respecto de la Fase 5

`SOLO_CAMBIOS_SUSTANTIVOS` pasó de **506,3 s a 90,0 s (5,6×)**. La mejora
extremo a extremo es menor que el 11,5× del escritor aislado porque el ensayo
hace además: copiar 2,4 MB por SMB, revalidar las tres vías contra producción,
verificar el paquete y comparar celda a celda las 7.622 filas — trabajo que no
dependía del escritor y no cambió.

Los otros dos modos **no tenían medición previa**: la Fase 5 los declaró
impracticables sin correrlos. Hoy terminan en menos de 11 minutos cada uno.

> **Condición de medida.** Los ensayos sustantivo y de normalizaciones se
> corrieron con la máquina en reposo. El combinado se solapó con la suite de
> vitest del frontend, así que sus 608,2 s son una **cota superior**; el número
> limpio de referencia para esa escala es el de normalizaciones (583,0 s para
> 14.143 celdas / 7.216 filas).

### Memoria por modo (registrada por el propio ensayo, con `tracemalloc`)

| Modo | Pico |
|---|---|
| Sustantivo | 386,5 MB |
| Normalizaciones | 429,1 MB |
| Combinado | 430,5 MB |

Crece muy poco entre 491 y 14.634 celdas: lo que domina la memoria es tener la
hoja de 11,9 MB y sus índices en memoria, no el número de celdas del plan.

## 3 bis. Los tres modos con el escritor CORREGIDO

Cifras vigentes. `reports/dryrun_tres_modos_v2.json`.

| Modo | Celdas / filas | Antes de la fase | v1 (con el defecto) | **v2 (vigente)** |
|---|---|---|---|---|
| `SOLO_CAMBIOS_SUSTANTIVOS` | 491 / 426 | 506,3 s | 90,0 s | **76,5 s** |
| `SOLO_NORMALIZACIONES` | 14.143 / 7.216 | nunca se corrió | 583,0 s | **353,4 s** |
| `CAMBIOS_Y_NORMALIZACIONES` | 14.634 / 7.257 | nunca se corrió | 608,2 s | **361,4 s** |

- `SOLO_CAMBIOS_SUSTANTIVOS`: **506,3 s → 76,5 s, 6,6× extremo a extremo.**
- Los dos modos grandes bajan de 10 minutos a **menos de 6**.
- 0 conflictos, 0 celdas omitidas, **0 invariantes rotas** en los tres.

**El hash final de cada copia es idéntico al de la corrida v1:**

| Modo | Hash final de la copia (v1 = v2) |
|---|---|
| Sustantivo | `F7E2994178C045AF96DD2558EA8B05BEF39264BD0CE35A7D9595E70DA4FF5799` |
| Normalizaciones | `23D4E7333752C8A6D89A5659A85F7C3C0370A189A7C4415F180031B6E73D1594` |
| Combinado | `1590A400EC521FA0F955C8F2B2AE926357725A362C726741CC3635DDC3F6F2A0` |

Es la comprobación de que la corrección fue **puramente de rendimiento**: el
mismo plan sobre el mismo origen sigue produciendo exactamente los mismos
bytes. (Era lo esperable: el pre-paso roto sólo afectaba a fórmulas
compartidas, y el libro migrado tiene cero.)

Memoria pico: 386,5 MB (sustantivo), 429,2 MB (normalizaciones), 430,4 MB
(combinado) — apenas crece entre 491 y 14.634 celdas, porque lo que domina es
tener la hoja de 11,9 MB y sus índices en memoria.

XLSM y ZK productivos con el mismo hash antes y después
(`produccion_intacta: true`).

## 4. La sobrecarga de `tracemalloc`

`update_data_dryrun_service.ejecutar()` envuelve **todo** el ensayo en
`tracemalloc` para poder registrar `memoria_pico_kb` en el historial. Instrumentar
cada asignación no es gratis en un escritor que asigna cadenas en masa:

| `write_plan_batch`, 491 celdas | Tiempo |
|---|---|
| Sin `tracemalloc` | 10,37 s |
| Con `tracemalloc` | 16,89 s |

**Factor 1,63×.** Se conserva a propósito: el pico de memoria es parte del
registro de cada ensayo y 1,63× sobre unos minutos sigue siendo operativo.
Queda anotado como la siguiente optimización obvia si alguna vez estorba —
cambiarlo por un muestreo de RSS quitaría casi todo ese coste a cambio de una
cifra menos precisa.

> Nota de fiabilidad: uno de los ensayos históricos guardó
> `memoria_pico_kb = 0.0`. La cifra de memoria del historial es orientativa, no
> una medición de la que dependa ninguna decisión.

## 5. Cómo se miden estas cifras

- **Nunca** con `tracemalloc` encendido durante el cronómetro: instrumenta cada
  asignación y multiplica el tiempo del escritor que precisamente se compara.
  La memoria se mide en una pasada aparte (`--memoria`).
- La comparación de escritores usa una copia **local** para que la latencia
  variable del recurso SMB no entre en el número del escritor.
- Los ensayos reales sí van contra el recurso SMB: copiar 2,4 MB, revalidar
  contra producción y verificar el paquete tienen un coste de red real y
  variable, y se informan tal cual.

## 6. Lo que NO se midió, y por qué

- **`write_plan` con 14.143 celdas / 7.216 filas.** A 0,726 s/fila serían
  ~87 minutos de escritor puro, y con la sobrecarga de `tracemalloc` del ensayo
  del orden de 2,4 h. Es exactamente la ejecución que esta fase declara
  impracticable; correrla sólo para poner un número al lado no aporta ninguna
  decisión.
- **Equivalencia byte a byte a 14.143 celdas.** Requiere ejecutar el escritor
  anterior a esa escala, con el mismo coste. A esa escala la garantía es de
  invariantes (`_verificar_invariantes` + `temp_verification_service`), no de
  comparación con el escritor anterior. Está dicho igual en
  `docs/UPDATE_DATA_BATCH_XML_WRITER.md` §5.
