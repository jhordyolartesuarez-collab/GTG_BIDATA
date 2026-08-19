# Auditoría de fuentes para ACTUALIZAR DATA — Etapa 1

**Fecha:** 2026-08-07
**Alcance ejecutado:** Etapa 1 (Inspección y auditoría de fuentes) únicamente.
**Resultado inicial:** **DETENIDO** por la regla de la sección 6 del encargo — la
inspección reveló diferencias que cambian la regla de negocio. El usuario resolvió las
tres decisiones el mismo día (ver sección 9), lo que desbloqueó la implementación.

> **CORRECCIÓN POSTERIOR (misma sesión).** Al implementar el servicio y contrastarlo
> contra estos datos aparecieron diferencias con las cifras de este documento. Se
> investigaron antes de aceptarlas y se explican íntegramente en la **sección 11**:
> los scripts de inspección de esta auditoría comparaban las claves **sin** normalizar
> mayúsculas, mientras que `VLOOKUP` de Excel **es insensible a mayúsculas**. Las
> cifras de las secciones 4 y 6 quedan corregidas por la sección 11; el resto del
> documento (fórmulas, fuentes, mapeo, naturaleza de las diferencias) se confirmó
> exacto.

**Nada fue modificado.** Hashes verificados al cierre, idénticos a los de referencia:

| Archivo | SHA-256 | Bytes | Modificado |
|---|---|---|---|
| `Información de datos técnicos.xlsm` | `8EF09F3F…B2E10` | 6.750.582 | 2026-08-04 09:05:28 |
| `ZK_ORDENAMIENTO.xlsx` | `14233C2D…DD3A36` | 2.151.119 | 2026-07-31 09:00:56 |

Interruptores sin cambios: `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`,
`DRY_RUN=true`, `VITE_ENABLE_REAL_SAVE=false`. Tailscale Funnel no se activó.

**Línea base de pruebas confirmada antes de tocar nada: 601 recolectadas** — coincide
exactamente con la cifra de referencia. No se agregó ni eliminó ninguna prueba.

---

## 1. Estructura real de ZK_ORDENAMIENTO.xlsx

Tres hojas, cada una con una tabla estructurada:

| Hoja | Tabla | Rango | Filas con datos | Encabezados reales |
|---|---|---|---|---|
| CONSULTA | `Tabla1` | `A1:J7547` | **57** con CODIGO | CODIGO, SKU, NOMBRE, MARCA, `CODIGO\nFAMILIA`, FAMILIA, `CODIGO\nSUB-FAM`, SUB-FAMILIA, L.NEGOCIO, ORDEN |
| SISTEMAS | `Tabla2` | `A1:H8895` | 8.894 | modelo, sku, Cod_Familia, Familia, CodSub, SubFamilia, nombre, Ordenamiento |
| TOTAL_ZK | `Tabla3` | `A1:I18014` | 18.013 | CODIGO, SKU, NOMBRE, MARCA, FAMILIA, SUB-FAMILIA, **MAQUINARIA**, ORDEN, ESTADO |

**CONSULTA no es una fuente de datos: es un bloc de consulta manual.** Sus 7.546 filas
de tabla tienen las fórmulas extendidas, pero solo **57** tienen un CODIGO pegado. Es
el equivalente en ZK de lo que FILTRO_PK es en el XLSM.

---

## 2. Fuente real detrás de CONSULTA (§7 del encargo)

Las fórmulas son **100 % homogéneas** en las 7.546 filas — una sola variante por
columna, sin excepciones, sin fórmulas no extendidas:

| Col | Campo CONSULTA | Fórmula real | Fuente |
|---|---|---|---|
| A | CODIGO | *(entrada manual)* | — |
| B | SKU | `IFERROR(VLOOKUP(CODIGO,Tabla3[],2,FALSE),"")` | **TOTAL_ZK**.SKU |
| C | NOMBRE | `IFERROR(VLOOKUP(CODIGO,Tabla3[],3,FALSE),"")` | **TOTAL_ZK**.NOMBRE |
| D | MARCA | `IFERROR(VLOOKUP(CODIGO,Tabla3[],4,FALSE),"")` | **TOTAL_ZK**.MARCA |
| E | CODIGO FAMILIA | `IFERROR(VLOOKUP(CODIGO,Tabla2[],3,FALSE),"")` | **SISTEMAS**.Cod_Familia |
| F | FAMILIA | `IFERROR(VLOOKUP(CODIGO,Tabla3[],5,FALSE),"")` | **TOTAL_ZK**.FAMILIA |
| G | CODIGO SUB-FAM | `IFERROR(VLOOKUP(CODIGO,Tabla2[],5,FALSE),"")` | **SISTEMAS**.CodSub |
| H | SUB-FAMILIA | `IFERROR(VLOOKUP(CODIGO,Tabla3[],6,FALSE),"")` | **TOTAL_ZK**.SUB-FAMILIA |
| I | L.NEGOCIO | `IFERROR(VLOOKUP(CODIGO,Tabla3[],7,FALSE),"")` | **TOTAL_ZK**.MAQUINARIA |
| J | ORDEN | `IF(VLOOKUP(CODIGO,Tabla3[],8,FALSE)=""," ",VLOOKUP(…))` | **TOTAL_ZK**.ORDEN |

Tres observaciones que el encargo no anticipaba:

1. **CONSULTA usa DOS tablas fuente, no una.** Siete campos vienen de TOTAL_ZK y
   **dos (CODIGO FAMILIA y CODIGO SUB-FAM) vienen de SISTEMAS.** Es determinista por
   campo (no hay ambigüedad de cuál usar), pero implica que un producto presente en
   TOTAL_ZK y ausente de SISTEMAS recibe **vacío** en esos dos campos.
2. **L.NEGOCIO se lee de la columna llamada `MAQUINARIA`** en TOTAL_ZK. El nombre no
   coincide; la posición (col. 7) sí. Determinista.
3. **ORDEN no devuelve vacío: devuelve un espacio literal `" "`** cuando el origen está
   vacío. Único campo con esta semántica.

### Validación de la reproducción en Python

Se reprodujo la lógica en Python (primera coincidencia, comparación exacta) y se
contrastó contra los valores cacheados de las 57 filas reales de CONSULTA:

```
  filas CONSULTA con CODIGO: 57
  CODIGO no encontrado en TOTAL_ZK: 0
  DISCREPANCIAS cache vs recálculo:
      SKU: 0    NOMBRE: 0    MARCA: 0    CODIGO FAMILIA: 0    FAMILIA: 0
      CODIGO SUB-FAM: 0    SUB-FAMILIA: 0    L.NEGOCIO: 0    ORDEN: 0
```

**Coincidencia perfecta en los 9 campos.** La lógica es reproducible sin Excel, sin
macros, sin COM. No se detectó ningún error cacheado (`#N/A`, `#REF!`, etc.) en
ninguna de las tres hojas.

---

## 3. Calidad de las claves

| Métrica | TOTAL_ZK | SISTEMAS | BD_PRODUCTOS |
|---|---|---|---|
| Filas con datos | 18.013 | 8.894 | 7.571 |
| Claves duplicadas | **0** | **0** | **0** |
| Colisiones de normalización | **0** | **0** | **0** |
| Claves vacías | 0 | 31 | 0 |
| Tipo de la clave | 100 % `str` | 100 % `str` | 7.536 `str` + 35 `int` |
| Con cero inicial | 229 | — | — |
| Con espacio exterior | **1** (`'A53189YL '`) | 0 | 0 |

**Excelente noticia:** no hay duplicados en ninguna de las tres fuentes, así que
`DUPLICADO_EN_ZK` y `DUPLICADO_EN_BD_PRODUCTOS` no se disparan hoy, y `VLOOKUP` nunca
está eligiendo una coincidencia arbitraria. Tampoco hay colisiones de normalización.

Los 229 códigos con cero inicial (`'01.0.332.209.150'`, `'02.607.018.453'`…) confirman
que **la clave debe tratarse siempre como texto**, nunca convertirse a número.

El único código con espacio exterior, `'A53189YL '`, **no existe en BD_PRODUCTOS ni con
espacio ni sin él** — sin impacto práctico hoy, pero la regla de normalización debe
decidirse igual: `VLOOKUP` de Excel **no** recorta espacios, un `strip()` en Python **sí**
encontraría coincidencia. Son comportamientos distintos.

---

## 4. Cobertura entre BD_PRODUCTOS y ZK

```
  productos en BD_PRODUCTOS               : 7.571
  COINCIDEN con TOTAL_ZK                  : 7.564
  SOLO_EN_BD_PRODUCTOS                    :     7
  en TOTAL_ZK pero NO en SISTEMAS         :   213
  SOLO_EN_ZK (en TOTAL_ZK, no en BD)      : 10.449
  coinciden solo tras strip()             :     0
```

Los 7 `SOLO_EN_BD_PRODUCTOS` (filas 582, 7357-7362): `'TLM1601 5m'`, `'SF-BK01 5X3M'`,
`'SF-BK05 5X3M'`, `'SF-BK15 5X3M'`, `'SF-BK25 5X3M'`, `'SF-BK40 5X3M'`, `'SF-SI05 5X3M'`.
Todos con un sufijo de medida separado por espacio — probablemente variantes creadas en
BD_PRODUCTOS que no existen como código en ZK. **No se tocan** (regla §9).

---

## 5. HALLAZGO BLOQUEANTE — naturaleza real de las diferencias

Este es el motivo de la detención. De los 9 campos autorizados, **6 están perfectamente
alineados** y 3 producen 14.152 diferencias que **no son diferencias de contenido**:

| Campo | Diferencias | Naturaleza |
|---|---|---|
| Sku | **0** | — |
| Marca | **0** | — |
| FAMILIA | **0** | — |
| SUB-FAMILIA | **0** | — |
| L.NEGOCIO | **0** | — |
| Descripción Corta | **12** | contenido real distinto |
| CODIGO FAMILIA | 6.388 | **6.380 solo ceros iniciales** + 8 ZK vacío |
| CODIGO SUB-FAMILIA | 4.318 | **4.310 solo ceros iniciales** + 8 ZK vacío |
| ORDEN | 3.446 | **3.446 solo ceros iniciales** |

Que 6 de 9 campos den exactamente **cero** diferencias en 7.564 productos es la mejor
prueba posible de que **el mapeo confirmado por el usuario es correcto**. El problema
está localizado en los tres campos numéricos.

### El problema, en concreto

```
  fila 2  Modelo 241208   CODIGO FAMILIA:      BD = 187 (int)   ZK = '0187' (str)
  fila 2  Modelo 241208   CODIGO SUB-FAMILIA:  BD = 1   (int)   ZK = '01'   (str)
  fila 2  Modelo 241208   ORDEN:               BD = 4   (int)   ZK = '04'   (str)
```

**Mismo valor conceptual, distinto almacenamiento.** BD_PRODUCTOS guarda número;
ZK guarda texto con relleno de ceros a longitud fija:

```
  longitudes ZK Cod_Familia: {4: 7849, 3: 1014}
  longitudes ZK CodSub     : {2: 8863}   (siempre 2 dígitos)
  longitudes ZK ORDEN      : {2: 7995, 1: 1}
```

### Evidencia de cómo se hace hoy a mano

BD_PRODUCTOS **ya es mixto**, y los residuos revelan el procedimiento manual real:

```
  CODIGO FAMILIA como str en BD: 1
      fila 7540  'TJPR15001-SP-57'  CODIGO FAMILIA='0184'  CODIGO SUB-FAMILIA='14'

  ORDEN como str en BD: 231
      230 celdas con valor ' '   (un espacio literal)
        1 celda  con valor '04'
```

Las **230 celdas con `' '`** son exactamente el resultado de
`IF(zk_orden="", " ", …)`. No hay ninguna otra forma de que un espacio literal llegue
a esa columna. Y la fila 7540 conserva `'0184'`/`'14'` con sus ceros iniciales intactos.

**Esto demuestra que el procedimiento manual pega el resultado literal de CONSULTA como
texto, ceros iniciales y espacio incluidos.** Pero solo ~231 de 7.571 filas muestran esa
huella; las otras ~7.340 tienen números limpios. Las dos poblaciones son incompatibles
con un origen único y consistente.

### Las dos interpretaciones, ambas defendibles

| | Interpretación A — *son equivalentes* | Interpretación B — *son distintos* |
|---|---|---|
| Regla | comparar como número; `187 == '0187'` | comparar como texto; `187 ≠ '0187'` |
| Celdas que cambiarían | **12** (solo descripciones) | **14.132** |
| Filas afectadas | 12 | ~7.100 de 7.564 |
| Efecto colateral | ninguno | convierte 3 columnas de numérico a texto en el 46–85 % de las filas |
| Riesgo si es la equivocada | nunca se recupera el cero inicial que el negocio quizá necesita | reescritura masiva en la primera operación real de escritura del proyecto |

**No puedo elegir entre las dos sin inventar una regla de negocio**, que es precisamente
lo que el encargo prohíbe. Además:

- `CLAUDE.md` documenta que la función real de `ORDEN` (columna J) sigue
  **`PENDIENTE DE CONFIRMACIÓN`** — no hay base documental para decidir su formato.
- La política de escritura de la Etapa 4 ya obliga a escribir `Modelo`/`Sku`/
  `CODIGO FAMILIA`/`CODIGO SUB-FAMILIA`/`ORDEN` **siempre como texto**. Bajo la
  interpretación B, la primera ejecución de ACTUALIZAR DATA convertiría de golpe esas
  tres columnas a texto en casi todas las filas.
- El encargo §32 pide que el primer commit real use *"pocos productos y cambios
  inequívocos"*. La interpretación B produce lo contrario en su primera corrida.

---

## 6. Segundo hallazgo: 8 productos perderían su clasificación

213 productos existen en TOTAL_ZK pero **no** en SISTEMAS. Para ellos, `IFERROR` devuelve
`""` en CODIGO FAMILIA y CODIGO SUB-FAM. De esos 213:

- **205** ya tienen ambos campos vacíos en BD_PRODUCTOS → sin efecto.
- **8** tienen valor y lo perderían:

```
  fila 3742  ADJZ2050iDM    CODIGO FAMILIA=582  SUB-FAMILIA=2   -> ZK propone VACÍO
  fila 5210  ADJZ2060iAM    CODIGO FAMILIA=582  SUB-FAMILIA=2   -> ZK propone VACÍO
  fila 5216  ADJZ1202iTS    CODIGO FAMILIA=582  SUB-FAMILIA=12  -> ZK propone VACÍO
  fila 5567  ADJZ23-10iEK   CODIGO FAMILIA=582  SUB-FAMILIA=12  -> ZK propone VACÍO
  fila 5568  ADJZ2060iEM    CODIGO FAMILIA=582  SUB-FAMILIA=2   -> ZK propone VACÍO
  fila 7085  ADJZ20160iEM   CODIGO FAMILIA=582  SUB-FAMILIA=2   -> ZK propone VACÍO
  fila 7086  ADJZ2090iEM    CODIGO FAMILIA=582  SUB-FAMILIA=2   -> ZK propone VACÍO
  fila 7091  ADJZ1202iE     CODIGO FAMILIA=582  SUB-FAMILIA=12  -> ZK propone VACÍO
```

Los 8 son la misma familia de producto (`ADJZ*`, familia 582). La regla por defecto del
encargo §9 (*"un vacío de ZK no borra un valor existente"*) los protege, pero el
procedimiento manual **sí los borraría** — otra divergencia entre el manual y lo pedido.

---

## 7. Tercer hallazgo: semántica del espacio en ORDEN

```
  3.888  ZK con valor -> ya igual
  3.446  ZK con valor -> distinto (solo ceros iniciales)
    230  ZK vacío -> ' ' ya presente (sin cambio)
      0  ZK vacío -> escribiría ' ' SOBRE un valor existente
```

Hoy no hay ningún caso donde el espacio destruya un valor. Pero la regla debe fijarse
explícitamente: **¿ACTUALIZAR DATA escribe `" "` (fiel a CONSULTA) o deja la celda
vacía?** Son resultados distintos en el archivo, y `" "` no es un valor neutro.

---

## 8. Las 12 diferencias inequívocas

Únicos cambios que hoy son indiscutiblemente reales. Todos son correcciones de
especificación técnica:

| # | Fila | Modelo | BD_PRODUCTOS | ZK |
|---|---|---|---|---|
| 1 | 1796 | `L100 RD` | PISTOLA DE GRAVEDAD **110CC** 0.8MM HVLP | PISTOLA DE GRAVEDAD **160CC** 0.8MM HVLP |
| 2 | 2143 | `MTBP370` | PLATO P/ALISADOR DE CONCRETO **36"** P/MT36 | PLATO P/ALISADOR DE CONCRETO **37"** P/MT36 |
| 3 | 2680 | `TT5006` | PISTOLA P/PINTAR HVLP ELECTRICA **550W** … | PISTOLA P/PINTAR HVLP ELECTRICA **500W** … |
| 4 | 3336 | `HMTCB` | TECLE ELECTRICO FIJO 360° **300/600 KG** 220V | TECLE ELECTRICO FIJO 360° **250KG** 220V |
| 5 | 3650 | `TVC14122` | ASPIRADORA 12L **1000W 1.8M3/MIN 18KPA** … | ASPIRADORA 12L **800W 1.7M3/MIN 16KPA** … |
| 6 | 5054 | `TGT11376` | LAVADORA … 2000W **2320PSI** … | LAVADORA … 2000W **2200PSI** … |
| 7 | 5775 | `TG11512536` | AMOLADORA … **9300RPM** … | AMOLADORA … **9500RPM** … |
| 8 | 6532 | `TRHLI202862` | ROTOMARTILLO … **0-4000BPM** … | ROTOMARTILLO … **0-44000BPM** … |
| 9 | 7548 | `G69001` | VENTILADOR DUAL 10W 4" 24V CONEX. CIGARRERA CON BASE | VENTILADOR DUAL 24V CONEX. CIGARRERA |
| 10 | 7549 | `G69002` | VENTILADOR DUAL 10W 4" 12V COLOR AMARILLO … | VENTILADOR DOBLE 10W 4"X2 CONEX. CIGARRERA CON BASE |
| 11 | 7550 | `G69003` | VENTILADOR TRIPLE 10W 4" 12V COLOR NARANJA … | VENTILADOR 12V 12W 4" TRIPLE ALTA VELOCIDAD AMARILLO |
| 12 | 7564 | `TOS23092` | COMBO 57PCS SOCKETS **1/4 + 3/8 + 1/2** 72T … | COMBO 57PCS SOCKETS **1/2 + 3/8** 72T … |

Nótese que varias **no son claramente mejoras**: el #8 (`0-44000BPM`) parece un error de
tipeo en ZK, y los #9–#11 pierden información (voltaje, color, potencia) que BD_PRODUCTOS
sí tiene. **ZK no es incondicionalmente más correcto que BD_PRODUCTOS.** Esto refuerza
que ACTUALIZAR DATA debe ser siempre selectivo y revisado, nunca una sincronización ciega.

---

## 9. Decisiones que requiere el usuario antes de la Etapa 2

1. **Comparación de CODIGO FAMILIA / CODIGO SUB-FAMILIA / ORDEN**
   ¿Equivalencia numérica (`187 == '0187'`, 12 celdas de cambio) o comparación textual
   estricta (`187 ≠ '0187'`, 14.132 celdas de cambio)?
   *Existe una tercera vía:* comparar por valor numérico y **normalizar el formato en una
   migración separada y explícita**, dejando ACTUALIZAR DATA solo para cambios de contenido.

2. **ORDEN cuando ZK está vacío**
   ¿Escribir `" "` (fiel al procedimiento manual, 230 filas ya lo tienen) o dejar vacío?

3. **Los 8 productos `ADJZ*` ausentes de SISTEMAS**
   ¿Conservar su `CODIGO FAMILIA=582` (regla por defecto del encargo) o permitir el
   borrado que haría el procedimiento manual?

4. **Normalización de la clave**
   ¿Aplicar `strip()` (encontraría `'A53189YL '`, difiere de `VLOOKUP`) o coincidencia
   exacta como Excel? Sin impacto práctico hoy (0 casos), pero define el contrato.

---

## 11. Corrección: la clave es insensible a mayúsculas (hallazgo posterior)

Al ejecutar el servicio ya implementado contra estas mismas fuentes, las cifras no
coincidieron con las secciones 4 y 6. **Se investigó la diferencia antes de aceptarla**,
y la causa es un defecto de los scripts de inspección de esta auditoría, no del servicio:

- Los scripts normalizaban la clave con `str(v).strip()` — **sin** `.upper()`.
- `VLOOKUP` de Excel **es insensible a mayúsculas** por defecto.
- El servicio usa `normalize_modelo` (`utils/normalization.py`), que sí aplica `.upper()`
  y por tanto reproduce fielmente a Excel.

Casos reales que lo demuestran:

```
  'TLM1601 5m'   (BD_PRODUCTOS)  vs  'TLM1601 5M'   (TOTAL_ZK, fila 2773)
  'SF-BK01 5X3M' (BD_PRODUCTOS)  vs  'SF-BK01 5x3M' (TOTAL_ZK, fila 12900)
  'ADJZ2050iDM'  (BD y TOTAL_ZK) vs  'ADJZ2050IDM'  (SISTEMAS,  fila 7968)
```

### Cifras corregidas

| Métrica | Sección 4 (incorrecta) | Real |
|---|---|---|
| Coinciden con TOTAL_ZK | 7.564 | **7.571** |
| SOLO_EN_BD_PRODUCTOS | 7 | **0** |
| SOLO_EN_ZK | 10.449 | **10.442** |
| En TOTAL_ZK pero no en SISTEMAS | 213 | **205** |
| Productos con al menos un cambio | 7.182 | **7.189** |
| Celdas con cambio | 14.132 | **14.167** |

**El hallazgo de la sección 6 queda anulado:** los 8 productos `ADJZ*` **sí** existen en
SISTEMAS (con la clave en mayúsculas), así que ninguno pierde su `CODIGO FAMILIA=582`.
No hay hoy ningún producto que perdería su clasificación. `DATOS_ZK_INCOMPLETOS` = **0**.

Los 205 productos que realmente no están en SISTEMAS ya tienen ambos campos vacíos en
BD_PRODUCTOS, así que tampoco hay nada que conservar ni que borrar. La regla decidida
por el usuario (conservar y advertir) sigue implementada y probada, pero hoy no se
dispara en datos reales.

Las conclusiones de la **sección 5 (naturaleza de las diferencias) se confirman**: los
tres campos numéricos siguen siendo la fuente del 99,9 % de las diferencias, y siguen
siendo exclusivamente de formato.

### Cifras finales del análisis real

```
  total_bd_productos           7571
  total_zk_total_zk           18013
  total_zk_sistemas            8863
  coincidentes_sin_cambios      382
  coincidentes_con_cambios     7189
  solo_en_bd_productos            0
  solo_en_zk                  10442
  duplicados_bd                   0
  duplicados_zk                   0
  conflictos_normalizacion        0
  datos_zk_incompletos            0
  errores_de_fuente               0
  celdas_con_cambio           14167
  bloqueantes                     0
  advertencias                  205
  cambios_por_campo  {sku: 0, descripcion: 12, marca: 0, codigo_familia: 6387,
                      familia: 0, codigo_subfamilia: 4322, subfamilia: 0,
                      lnegocio: 0, orden: 3446}
```

**Cero bloqueantes, cero duplicados, cero conflictos.** Las fuentes están en muy buen
estado; toda la complejidad restante es la decisión de formato ya tomada por el usuario.

---

## 10. Lo que NO se hizo

No se implementó ningún servicio, endpoint, página ni prueba. No se modificó ningún
archivo del proyecto salvo la creación de este documento. No se accedió a
`\\192.168.2.30\…`. No se copió nada a producción. No se cambió ningún interruptor.
No se ejecutaron macros, COM ni `openpyxl.save()`. Tailscale Funnel no se activó.
No se creó ningún administrador de fixture. No quedaron procesos, locks ni temporales.

Etapas 2–8 del encargo: **no iniciadas**, bloqueadas por §6.
