# DICCIONARIO_DATOS.md

Diccionario de datos de la hoja `BD_PRODUCTOS` del libro `Información de datos técnicos.xlsm`, generado por observación directa (`scripts/audit_bd_productos.py`, `reports/diccionario_stats.json`) sobre 7,571 filas de datos. % no vacío y valores únicos son cifras exactas del archivo actual, no estimaciones.

Estado de cada fila de este diccionario: **OBSERVADO EN EL EXCEL** salvo que se indique lo contrario. Las "descripciones inferidas" son lectura de un humano sobre el nombre/contenido de la columna y se marcan **INFERIDA**.

## Bloque 1 — Identificación y clasificación (A:J)

| Pos | Col | Encabezado | Tipo observado | % no vacío | Únicos (aprox.) | Ejemplo | ¿Fórmula? | ¿Editable? | Descripción (estado) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | A | Modelo | mixto (str/int) | 100.0% | ≥5,000 (todos únicos, 0 vacíos) | `241208`, `AEGC-8802` | No | Sí | Identificador principal de producto. **CONFIRMADA** por el usuario como clave. 0 duplicados detectados (OBSERVADO). |
| 2 | B | Sku | numérico (mostrado como texto/int) | 100.0% | ≥5,000 (todos únicos) | `10006` | No | Sí | Identificador secundario. 0 duplicados detectados (OBSERVADO). |
| 3 | C | Descripción Corta | texto | 100.0% | ≥5,000 | "AMOLADORA ANGULAR 5 PULG 125MM 1300W" | No | Sí | Nombre comercial del producto (INFERIDA). |
| 4 | D | Marca | texto (catálogo) | 100.0% | 50 | "LACELA" | No | Sí | Marca comercial (OBSERVADO: 50 valores distintos). |
| 5 | E | CODIGO FAMILIA | texto/numérico | 97.29% | 121 | "187" | No | Sí | Código de familia (INFERIDA). **2.71% vacío mientras que FAMILIA (F) está 100% lleno — inconsistencia a confirmar.** |
| 6 | F | FAMILIA | texto | 100.0% | 121 | "SM0305 - HERRAMIENTAS LACELA" | No | Sí | Nombre de familia, formato "CODIGO - NOMBRE" (OBSERVADO). |
| 7 | G | CODIGO SUB-FAMILIA | texto/numérico | 97.29% | 85 | "1" | No | Sí | Código de subfamilia (INFERIDA). Mismo patrón de vacíos que E. |
| 8 | H | SUB-FAMILIA | texto | 100.0% | 687 | "05Amoladoras LACELA" | No | Sí | Nombre de subfamilia, prefijo numérico pegado al texto (OBSERVADO). |
| 9 | I | L.NEGOCIO | texto (catálogo cerrado) | 100.0% | **5** | "MAQUINARIA" | No | Sí | Línea de negocio. Valores reales: MAQUINARIA (3,929), AUTOPARTES (3,597), REPUESTOS (34), MERCHANDISING (9), OTROS (2). Es la clave de la que depende la fórmula de FT.WEB (**CONFIRMADA EN EXCEL**). |
| 10 | J | ORDEN | mixto (int 96.96%, texto/espacio 3.04%) | 96.96% | 101 | "1" | No | Sí | **No es identificador** (valor `1` se repite 606 veces). Función real: **PENDIENTE DE CONFIRMACIÓN**. 230 filas tienen literalmente `" "` (un espacio) como valor. |

## Bloque 2 — Texto libre (K:M)

| Pos | Col | Encabezado | % no vacío | Únicos | Ejemplo (truncado) | Observaciones |
|---|---|---|---|---|---|---|
| 11 | K | Aplicación | 99.95% | 2,671 | "Sirve para diversas aplicaciones, como e…" | Texto libre largo. Participa en AVANCE. |
| 12 | L | Recomendaciones | 99.95% | 2,545 | "Al usar una amoladora eléctrica, priorit…" | Texto libre largo. Participa en AVANCE. |
| 13 | M | Observaciones | 99.95% | 2,587 | "Sigue las instrucciones del fabricante, …" | Texto libre largo. Participa en AVANCE. |

## Bloque 3 — Pares Campo/Valor (N:BW, 31 pares)

Estructura repetitiva confirmada: `CampoN` (texto libre, nombre de la especificación) + `ValorN` (texto libre, valor de esa especificación). El **% no vacío decae monótonamente** a medida que aumenta N — evidencia de que los productos llenan las especificaciones en orden, de Campo1 hacia Campo31, sin saltarse posiciones (coherente con "0 huecos intermedios" reportado en `AUDITORIA_EXCEL.md`).

| Par | Cols | % no vacío Campo | % no vacío Valor | Únicos Campo | Ejemplo Campo | Ejemplo Valor |
|---|---|---|---|---|---|---|
| 1 | N/O | 99.91% | 99.85% | 479 | Voltaje | 220 V |
| 2 | P/Q | 98.49% | 98.47% | 945 | Frecuencia | 60 Hz |
| 3 | R/S | 95.34% | 95.35% | 1,169 | Potencia | 1300 W |
| 4 | T/U | 88.01% | 87.93% | 1,341 | Velocidad | 9000 rpm |
| 5 | V/W | 73.90% | 73.85% | 1,252 | Diámetro | 6 mm |
| 6 | X/Y | 61.04% | 61.01% | 1,078 | Diámetro de disco | 125 mm |
| 7 | Z/AA | 46.94% | 46.90% | 944 | Color | Azul |
| 8 | AB/AC | 36.73% | 36.72% | 811 | Potencia sonora | 85 dB |
| 9 | AD/AE | 26.56% | 26.56% | 633 | Capacidad de aceite aprox. | 180 ml |
| 10 | AF/AG | 18.61% | 18.60% | 523 | Caudal de aire máx. | 4 CFM |
| 11 | AH/AI | 13.13% | 13.13% | 418 | Protector térmico | Si |
| 12 | AJ/AK | 8.89% | 8.86% | 354 | Manómetro | 1 pzs |
| 13 | AL/AM | 6.42% | 6.42% | 282 | Longitud de cable | 130 cm |
| 14 | AN/AO | 4.53% | 4.53% | 227 | Protección térmica | Si |
| 15 | AP/AQ | 3.41% | 3.41% | 174 | Brocas ranuradas (50 mm) | 2 pzs |
| 16 | AR/AS | 2.83% | 2.83% | 159 | Llave inglesa | 1 pzs |
| 17 | AT/AU | 2.32% | 2.32% | 136 | Almohadilla (6") | 1 pzs |
| 18 | AV/AW | 2.02% | 2.02% | 123 | Botella de aceite | 1 pzs |
| 19 | AX/AY | 1.68% | 1.68% | 102 | 1er Cambio de aceite | 10 horas de trabajo |
| 20 | AZ/BA | 1.52% | 1.52% | 94 | Cambios de aceite después del 1er cambio | 80-100 horas |
| 21 | BB/BC | 1.32% | 1.32% | 84 | Limpieza de filtro | 10 horas de trabajo |
| 22 | BD/BE | 1.23% | 1.23% | 78 | Peso operativo | 70-80 kg |
| 23 | BF/BG | 1.08% | 1.08% | 72 | Altura de salto | 40-65 mm |
| 24 | BH/BI | 0.98% | 0.98% | 64 | Golpes por minuto | 450-660 bpm |
| 25 | BJ/BK | 0.82% | 0.82% | 52 | Tipo de arranque | Manual retráctil |
| 26 | BL/BM | 0.70% | 0.70% | 45 | Uso recomendado | Compactación de suelos… |
| 27 | BN/BO | 0.53% | 0.53% | 39 | 1 Barra de extensión | 1/4"x150 mm |
| 28 | BP/BQ | 0.50% | 0.50% | 36 | 17 Llaves combinadas | 6-7-8-9-10-11… |
| 29 | BR/BS | 0.40% | 0.38% | 28 | 5 Llaves p/tuercas abocinadas | 8*10-10*12… |
| 30 | BT/BU | 0.29% | 0.29% | 20 | 10 Llaves hexagonales | 2.5-3-4-5-6… mm |
| 31 | BV/BW | 0.20% | 0.20% | 12 | Punzón | 6 pzs |

Todas editables, ninguna calculada, ninguna con fórmula. Reglas de validación: ver `REGLAS_NEGOCIO.md` (CONFIRMADAS por el usuario).

## Bloque 4 — Características especiales para ficha web (BX:CH)

| Pos | Col | Encabezado | % no vacío | Únicos | Ejemplo | Observaciones |
|---|---|---|---|---|---|---|
| 76 | BX | Carac1 | 98.88% | 4 | "Accesorio" | Etiqueta casi fija; 4 variantes de texto observadas (mayúsculas/espacios). |
| 77 | BY | Valor.1 | 89.26% | 1,433 | "Par de carbones" | Listado de accesorios en texto libre. |
| 78 | BZ | Carac2 | 98.88% | 2 | "Medida " (con espacio final) | Etiqueta casi fija. |
| 79 | CA | Valor.2 | 63.88% | 3,359 | "5x4x38 cm" | Medidas en formato LxAxA + unidad, texto libre. **Columna con más vacíos de las 4 principales (36.12%).** |
| 80 | CB | Carac3 | 98.88% | 1 | "Peso" | Etiqueta fija (1 solo valor observado). |
| 81 | CC | Valor.3 | 87.44% | 1,427 | "950 g" / "2.3 kg" | Peso, unidades mixtas (g y kg) — sin normalizar. |
| 82 | CD | Carac4 | 98.88% | 2 | "Empaque" | Etiqueta casi fija. |
| 83 | CE | Valor.4 | 91.81% | 215 | "Caja de color" | Tipo de empaque, vocabulario relativamente acotado (215 valores únicos). |
| 84 | CF | Carac5 | 0.04% | 2 | "Medidas de la caja" / "Bolsa plástica" | Uso marginal: solo 3 filas en total. |
| 85 | CG | Valor.5 | 0.01% | 1 | "Ancho: 36.5 cm, Largo:56.5 cm…" | Uso marginal: 1 sola fila con valor. |
| 86 | CH | Carac6 | **0.0%** | 0 | (sin datos) | **Columna completamente vacía en las 7,571 filas.** Sin `Valor.6` correspondiente en la estructura. |

Regla confirmada por el usuario: la validación futura NO exige textos literales en BX/BZ/CB/CD; se enfoca en BY/CA/CC/CE.

## Bloque 5 — Control y estado (CI:CL)

| Pos | Col | Encabezado | % no vacío | Únicos | ¿Fórmula? | Descripción |
|---|---|---|---|---|---|---|
| 87 | CI | Nº ORDEN | 100.0% | 7,571 (todos únicos) | **No** (valor manual/estático) | Numérico 1–7,579 con solo 8 huecos en la secuencia. Candidato a identificador secuencial. Regla de asignación futura ("máximo+1"): **PENDIENTE DE CONFIRMACIÓN**. |
| 88 | CJ | AVANCE | 36.8% no vacío (63.2% vacío = "sin pendientes") | 19 patrones de mensaje distintos | **Sí**, fórmula uniforme en 100% de las filas | Mensaje de pendientes. Solo evalúa K, L, M, N/O (primer par), BY, CA, CC, CE — **no las 31 parejas**. Ver `AUDITORIA_EXCEL.md` sección 8. |
| 89 | CK | VIGENTE | 100.0% | 2 (VIGENTE / DESCONTINUADO) | **Sí**, `VLOOKUP` contra `ZK_ORDENAMIENTO.xlsx!TOTAL_ZK` | Fuente de verdad externa. Ver `AUDITORIA_EXCEL.md` sección 9. |
| 90 | CL | FT. WEB | 100.0% | 2 (SI / NO) | **Sí**, condicional sobre I y CJ | No consulta VIGENTE. Ver `AUDITORIA_EXCEL.md` sección 10. |

## Bloque 6 — Columnas fuera de estructura (CM:CO)

| Pos | Col | Encabezado | % no vacío | Observación |
|---|---|---|---|---|
| 91 | CM | (vacío) | 0.0% | Sin encabezado, sin datos en ninguna fila. Fuera de la tabla `data` (A1:CL7572). No eliminar en esta etapa. |
| 92 | CN | (vacío) | 0.0% | Ídem. |
| 93 | CO | (vacío) | 0.0% | Ídem. |

## Notas metodológicas

- "% no vacío" excluye cadenas que son solo espacios en blanco.
- "Únicos" se truncó a un máximo de 5,000 valores distintos por columna por eficiencia; para las columnas de Modelo/Sku/Nº ORDEN esto significa "≥5,000" cuando el conteo real de la columna iguala las 7,571 filas (ya confirmado sin duplicados en `AUDITORIA_EXCEL.md`).
- Todas las cifras de esta tabla provienen de `reports/diccionario_stats.json`, generado por un script de solo lectura que nunca llamó `.save()`.
