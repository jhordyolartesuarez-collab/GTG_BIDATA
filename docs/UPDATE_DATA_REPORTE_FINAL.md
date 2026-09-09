# Reporte final — ACTUALIZAR DATA, Fases 3 a 6

**Fecha:** 2026-08-27 · Catálogo de sincronización, plan inmutable, interfaz
administrativa, dry-run aislado por modo y cierre de Fase 6.

Referencia productiva verificada al analizar (real, sin tocar nada) y de
nuevo tras el benchmark de la Fase 6:

| | Valor |
|---|---|
| XLSM | `EB62673A25BADC97BEA657A75B7867D527163FE9307EFA3452EF98A865302F1D` |
| ZK | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` |
| Productos reales | 7.622 |

**Los dos hashes son idénticos antes y después de todo lo que se ejecutó en
esta sesión** (analizar, crear planes, ensayos aislados y los 12 escenarios
de Playwright) — verificado por aserción explícita en el benchmark y por
`test_solo_cambios_sustantivos_escribe...` (hash de `settings.EXCEL_PATH`
antes/después) en la suite automatizada.

---

## Catálogo y plan inmutable (Fase 3, cerrada previamente, 1–8)

| # | Punto | Estado |
|---|---|---|
| 1 | 9 campos sincronizables catalogados, con política de vacío explícita | ✅ |
| 2 | Nº ORDEN (CI) nunca se sincroniza ni se toca | ✅ |
| 3 | Clasificación textual estricta, sin coincidencias aproximadas | ✅ |
| 4 | Tres modos; `SOLO_CAMBIOS_SUSTANTIVOS` es el predeterminado | ✅ |
| 5 | `crear_plan` congela fuente + ZK + versión de reglas + huella determinista | ✅ |
| 6 | Un modo sin celdas aplicables no crea un plan vacío | ✅ |
| 7 | `revalidar()` reutiliza `import_service.clasificar_celda` (sin segunda lógica de tres vías) | ✅ |
| 8 | 88 pruebas de servicio, verdes | ✅ |

## Interfaz administrativa (Fase 4, cerrada previamente, 9–19)

| # | Punto | Estado |
|---|---|---|
| 9 | `GET /modos` cuenta en vivo contra el análisis vigente | ✅ |
| 10 | `GET /candidatas` filtra por 9 dimensiones (clasificación, campo, marca, familia, subfamilia, lnegocio, sustantivo, normalización, destino vacío) | ✅ |
| 11 | `POST /{id}/plan` arma un preview real (mismo pipeline EDIT que `/preview`) | ✅ |
| 12 | `plan_id === preview_id`, verificado por prueba dedicada | ✅ |
| 13 | `GET /plan/{id}` y `POST /plan/{id}/revalidar` | ✅ |
| 14 | `PlanPanel.tsx` en `/administracion/actualizar-data`, con `ProtectedRoute` + `require_admin` | ✅ |
| 15 | Selección manual (Fase 1/2) intacta, sin segunda vía de escritura | ✅ |
| 16 | Exportación CSV respeta la sección activa | ✅ |
| 17 | 105 pruebas backend + 26 frontend, verdes al cierre de Fase 4 | ✅ |
| 18 | No existe ningún endpoint de escritura productiva propio de ACTUALIZAR DATA | ✅ |
| 19 | Ruta OpenAPI: lista blanca de POST no destructivos, verificada | ✅ |

## Dry-run aislado por modo (Fase 5, 20–39)

| # | Punto | Estado |
|---|---|---|
| 20 | Cada ensayo copia el XLSM a un temporal descartable; nunca opera sobre `settings.EXCEL_PATH` | ✅ |
| 21 | Revalidación de tres vías contra producción real antes de cada ensayo (solo lectura) | ✅ |
| 22 | Un hash global distinto no bloquea si la celda sigue intacta | ✅ |
| 23 | Un conflicto real (`SOURCE_CHANGED_PROPOSAL_DIFFERENT`/`CONFLICT`) bloquea esa celda sin tumbar el resto del plan | ✅ |
| 24 | Nunca se reutiliza una copia entre modos ni entre ejecuciones | ✅ |
| 25 | Cero lock, cero respaldo sobre el XLSM real (no pasa por `safe_save_service.execute`) | ✅ |
| 26 | Cero reemplazo productivo: ningún `os.replace()` en el camino | ✅ |
| 27 | Invariante: Nº ORDEN idéntico en TODAS las filas | ✅ |
| 28 | Invariante: AVANCE idéntico en TODAS las filas | ✅ |
| 29 | Invariante: Modelo/Sku intactos en TODAS las filas | ✅ |
| 30 | Invariante: 90 columnas | ✅ |
| 31 | Invariante: cero fórmulas | ✅ |
| 32 | Invariante: calcChain/externalLinks/connections ausentes | ✅ |
| 33 | Invariante: VBA por paridad con el origen (no presencia fija) | ✅ |
| 34 | Invariante: sin diferencias fuera del catálogo autorizado (solo VIGENTE/FT. WEB en filas tocadas) | ✅ |
| 35 | Partición exacta: `combinado = sustantivos ∪ normalizaciones`, intersección vacía (prueba dedicada) | ✅ |
| 36 | Historial (`update_data_dryruns`): hashes, procedencia, contadores, invariantes, resultado, duración, memoria | ✅ |
| 37 | 3 endpoints nuevos (`POST dry-run`, `GET dry-runs`, `GET dry-run/{id}`), bajo `require_admin` | ✅ |
| 38 | Regresión propia (lista blanca de POST) detectada y corregida en la misma sesión | ✅ |
| 39 | 15 pruebas nuevas (9 servicio + 6 API); suite backend completa: 1.328 aprobadas, 1 fallo preexistente y ajeno (dato real de producción, no código de esta fase) | ✅ |

## Fase 6 — cierre (40–56)

| # | Punto | Estado |
|---|---|---|
| 40 | Chip "Errores de fuente" (`ERROR_DE_FUENTE`) completado en `ActualizarDataPage` | ✅ |
| 41 | Chip "Solo en ZK" investigado: sin fila de producto que mostrar por diseño (`analizar()` los cuenta y los deja para «Agregar productos») — agregarlo sería una vista nueva disfrazada de chip; documentado, no implementado | ⚠️ decisión documentada |
| 42 | Tarjetas de candidatas en `PlanPanel` con desglose de campos afectados por producto | ✅ |
| 43 | Detalle de producto con navegación anterior/siguiente dentro de ACTUALIZAR DATA | ❌ diferido (ver Pendientes) |
| 44 | Enlace directo Historial → plan/ensayo | ❌ diferido (ver Pendientes) |
| 45 | Aviso de duración realista en el botón "Ejecutar ensayo aislado" (antes no había ninguno) | ✅ |
| 46 | 12 escenarios de Playwright contra el backend real, en `desktop-1440` y `mobile-390` | ✅ |
| 47 | Verificado en vivo: navegación por menú (drawer móvil vs. sidebar) | ✅ |
| 48 | Verificado en vivo: análisis real, resumen con conteo cruzado contra la API | ✅ |
| 49 | Verificado en vivo: los tres modos con conteo cruzado contra `GET /modos` | ✅ |
| 50 | Verificado en vivo: filtrar, excluir, crear plan (hash SHA-256 real de 64 caracteres) | ✅ |
| 51 | Verificado en vivo: auditoría final contra producción real | ✅ |
| 52 | Verificado en vivo: ensayo aislado real — `resultado=OK`, nunca "COMPLETED", el hash del XLSM real no cambió | ✅ |
| 53 | Verificado en vivo: repetir el ensayo dispara una ejecución nueva, no un resultado en caché | ✅ |
| 54 | Verificado en vivo: la selección manual exige al menos una celda marcada | ✅ |
| 55 | *(cifras de la Fase 5, superadas el 2026-08-27 — ver la sección de esa fase más abajo)* Benchmark real: `analizar()` 6,64–9,84 s / `crear_plan()` en aislado 0,33 s / ensayo aislado (491 celdas, modo por defecto) **506,3 s (~8,4 min)**, `resultado=OK`, invariantes en verde, ~396 MB de pico. El botón real "Crear plan inmutable" (que además arma un preview completo) midió ~9,7 s en Python puro pero 6,8–90+ s de punta a punta por el navegador en corridas distintas — latencia variable del recurso de red donde vive el XLSM, no del código (mismo patrón ya conocido en `edit-audit-dryrun.spec.ts`) | ✅ medido |
| 56 | Hallazgo de rendimiento documentado y con recomendación (`docs/UPDATE_DATA_DRYRUN.md`): `xlsm_xml_writer.write_plan` reasigna la hoja completa por celda — adecuado para el modo por defecto (cientos de celdas), no para normalizaciones a escala (~14.143 celdas, del orden de horas por extrapolación, no medido en esta sesión) | ✅ documentado |

---

## Pendientes, explícitamente diferidos

- **Detalle de producto con navegación anterior/siguiente** dentro de
  ACTUALIZAR DATA: no existe hoy ninguna vista de un solo producto en esta
  pantalla (la comparación siempre es tabular/tarjetas de lista); construirla
  es una vista nueva, no completar una que faltaba a medias.
- **Enlace Historial → plan**: la página Historial lista `operations` (guardados
  reales); un plan/ensayo de ACTUALIZAR DATA nunca crea una fila ahí (por
  diseño: no son reemplazos productivos). El backend ya expone todo lo
  necesario para un enlace futuro (`GET /plan/{id}`, `GET /dry-run/{id}`,
  `GET /plan/{id}/dry-runs`); falta la vista de detalle y el cruce en el
  frontend. Como ademas hoy NUNCA se llega a aplicar un plan de verdad —no
  porque falte un permiso, sino porque **no existe endpoint** que lo haga—,
  este enlace no tiene todavía ningún caso real que conectar.

  > Corregido el 2026-08-27: la versión anterior de este párrafo decía
  > «`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` en false». Es falso: los dos
  > están en `true` desde el primer despliegue productivo del 2026-08-07 (es lo
  > que permite el guardado normal de una fila). Lo que impide aplicar un plan
  > de ACTUALIZAR DATA no son esos interruptores.
- **Escritor de lote optimizado** para `SOLO_NORMALIZACIONES`/
  `CAMBIOS_Y_NORMALIZACIONES` a escala real (miles de celdas): fuera del
  alcance de Fase 5/6; requiere una pasada lineal dedicada como la que ya
  tiene `global_calculated_columns_migration_service` para CJ/CK/CL.

## Qué NO se hizo, y por qué eso es correcto

- Ningún commit productivo. `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`
  siguen exactamente como estaban (ambos en `true`, sin tocar: ninguna fase
  de ACTUALIZAR DATA los lee ni los cambia).
- El benchmark no ejecutó `SOLO_NORMALIZACIONES` ni `CAMBIOS_Y_NORMALIZACIONES`
  hasta el final contra el archivo real: a la escala observada habría tomado
  horas sin cambiar la conclusión, solo el tiempo de la sesión.
- El backend en vivo (puerto 8000) se reinició una vez, con autorización
  explícita del usuario, para poder verificar los 12 escenarios de Playwright
  contra el código vigente — llevaba corriendo desde antes de esta sesión sin
  las rutas de Fase 4/5.

---

# Fase 2026-08-27 — escritor por lote, tres modos a escala real y cierre de advertencias

## Estado de producción

**Intacta.** Mismo SHA-256 al abrir y al cerrar la fase, para los dos archivos.

- XLSM inicial = final: `EB62673A25BADC97BEA657A75B7867D527163FE9307EFA3452EF98A865302F1D`
- ZK inicial = final: `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776`
- 0 `replacement_performed`, 0 commits productivos, 0 migraciones.

### Procedencia (reconstruida, no supuesta)

`B9C843FF…D722C29F` → `[07119c05 EDIT]` → `82BC23C3…B43047C` →
**`[CAMBIO EXTERNO NO REGISTRADO]`** → `EA1C4E7A…4C879A48` →
`[6b62cc86 EDIT]` → `D6ED5A48…05A6A4` → `[0c583c56 HYBRID]` →
`EB62673A…65302F1D` (vivo).

El tramo externo (entre el 25/08 17:33 y el 27/08 09:55) es real: ninguna
operación de GTG.BIDATA lo explica. **El `E51DB86F…` que aparece en el
historial de esa ventana no es producción** — sale de una fixture de pytest
(`test_dry_run_rechaza_si_la_fue0/target.xlsm`). Distinguirlo exige mirar
`source_path` y `usuario`, no sólo el hash; tomarlo por producción habría
inventado un eslabón que no existe.

### Sobre la «contradicción» de hashes del encargo

No la había. `EB62673A…D722C29F` empalma el prefijo del hash **actual** con el
sufijo del cierre del **2026-08-25** (`B9C843FF…D722C29F`): dos hashes
distintos escritos como uno. `D6ED5A48…` era correcto en la Fase 4 y lo superó
una operación legítima (HYBRID, COMPLETED) seis horas después.

## El escritor por lote

`xlsm_xml_writer.write_plan_batch`. Diseño, algoritmo y equivalencia:
`docs/UPDATE_DATA_BATCH_XML_WRITER.md`. Mediciones:
`docs/UPDATE_DATA_PERFORMANCE.md`.

**Cuello de botella del escritor anterior:** aplicaba cada celda contra el
texto completo de la hoja y reconstruía el producto leyendo ~90 celdas de la
misma forma por cada fila. El coste lo manda el número de **filas**, no de
celdas — por eso 491 celdas repartidas en 164 filas costaban 119 s y las mismas
491 en 426 filas costaban ~506 s. No son cifras en conflicto.

| | `write_plan` | `write_plan_batch` |
|---|---|---|
| 491 celdas / 164 filas | 119,03 s | **10,37 s** |
| Segundos por fila | 0,726 | 0,063 |

**11,5×.** Los dos paquetes: misma lista de entradas y **cada entrada byte a
byte idéntica**. Cargar + indexar + serializar los 11,9 MB cuesta 0,2 s.

`write_plan` se conserva **intacto**: escritor de todo reemplazo productivo
real (un guardado normal toca una fila, ~1 s) y oráculo de las pruebas de
equivalencia.

## Los tres modos

| Modo | Celdas / filas | Ensayo | Resultado |
|---|---|---|---|
| `SOLO_CAMBIOS_SUSTANTIVOS` | 491 / 426 | **76,5 s** (era 506,3 s, 6,6×) | OK |
| `SOLO_NORMALIZACIONES` | 14.143 / 7.216 | **353,4 s** | OK |
| `CAMBIOS_Y_NORMALIZACIONES` | 14.634 / 7.257 | **361,4 s** | OK |

Cada uno con su `plan_id`, `operation_id`, copia descartable y hash final
propios. 0 conflictos, 0 celdas omitidas, 0 invariantes rotas en los tres.
**Ya no hay ningún modo impracticable** — era la advertencia principal abierta
al cerrar la Fase 6.

Se midieron **dos veces**: la primera versión del escritor por lote traía un
defecto propio (el pre-paso de fórmulas compartidas barría la hoja entera una
vez por celda, ~218 s de los 608 s del combinado), corregido con un solo
barrido. **El hash final de cada copia es idéntico entre las dos corridas**: la
corrección fue puramente de rendimiento.

## Partición

Demostrada **por identidad de celda** (clave, Modelo, SKU, fila, campo, valor
anterior, valor propuesto, clasificación), no por conteos:

- `SOLO_CAMBIOS_SUSTANTIVOS ∩ SOLO_NORMALIZACIONES = ∅`
- `CAMBIOS_Y_NORMALIZACIONES = SOLO_CAMBIOS_SUSTANTIVOS ∪ SOLO_NORMALIZACIONES`
- sin duplicados, ni por identidad ni por celda física.

491 + 14.143 = 14.634, también en las celdas **realmente escritas** por el modo
combinado. Es una propiedad de la definición: los dos conjuntos de
clasificaciones son `frozenset` disjuntos y el combinado es su unión.

### Cifras recalculadas contra las fuentes vivas

| | Valor |
|---|---|
| `ACTUALIZAR_DESDE_ZK` | 482 |
| `DESTINO_VACIO_FUENTE_CON_VALOR` | 9 |
| **Modo sustantivo** | **491** |
| `VALORES_EQUIVALENTES_NORMALIZADOS` | 14.143 |
| **Total seleccionable** | **14.634** |
| Productos analizados / con error de fuente | 7.622 / 0 |

Coinciden exactamente con las históricas. **«482» y «491» nunca compitieron**:
uno es una clasificación, el otro el total del modo (482 + 9).

## Prueba de dashboard

`test_detalle_reporta_pareja_y_columnas_afectadas` fallaba **en HEAD, antes de
esta fase**, y por **dato limpio, no por regresión**: exigía
`assert con_pareja`, es decir, que producción *contuviera* incidencias ligadas
a una pareja concreta. Con caché en frío contra el dato vivo quedan 7
incidencias y todas son `NO_TECHNICAL_SPECIFICATIONS`, un código de PRODUCTO
que lleva `numero_pareja=None` por definición.

Reemplazada por **fixture sintética** que conserva la garantía real (el mapeo
`numero_pareja=N → CampoN/ValorN`, en los tres códigos que sí llevan número de
pareja) y su recíproco. **La aserción no se relajó** para acomodar el dato de
hoy. Se añadió además una invariante sobre el dato productivo que no exige que
existan tales incidencias pero comprueba el mapeo si las hay.

## Pendientes de la Fase 6 que esta fase cerró

- **Detalle de producto con navegación anterior/siguiente** —
  `DetalleProductoPlan`, con valor Actual vs Propuesto por campo, rotulado de
  valores invisibles (`(vacío)`, `(espacio)`, `(sin dato en ZK)`) e
  inclusión/exclusión desde el propio detalle. Apilado, sin tabla horizontal.
- **Escritor de lote optimizado** — hecho, con pruebas de equivalencia.

## Pendientes que siguen abiertos

- **Enlace Historial → plan.** Sigue sin caso real que conectar: Historial
  lista `operations` (reemplazos reales) y un plan o ensayo nunca crea una fila
  ahí, por diseño. El backend ya expone `GET /plan/{id}`, `GET /dry-run/{id}` y
  `GET /plan/{id}/dry-runs`.
- **Tarjetas móviles dedicadas** para el asistente de planes: hoy usa el mismo
  layout responsive del resto de la página, que funciona en 390 px.
- **`tracemalloc` en el ensayo** cuesta 1,63× en tiempo, sólo para registrar
  `memoria_pico_kb`. Se conserva a propósito; es la siguiente optimización
  obvia.

## Corrección de documentación

Varios documentos —incluida una versión anterior de este mismo— afirmaban que
`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` estaban «ambos en `false`». **Es
falso** desde el primer despliegue productivo del 2026-08-07: los dos están en
`true`, que es lo que permite el guardado normal de una fila. Lo que impide
aplicar un plan de ACTUALIZAR DATA a producción no son esos interruptores, sino
que **no existe el endpoint**.

### Verificación final de producción

| | Inicio de la fase | Fin de la fase |
|---|---|---|
| XLSM | `EB62673A…65302F1D` | `EB62673A…65302F1D` |
| ZK | `3AECCC5C…C436776` | `3AECCC5C…C436776` |

`mtime` del XLSM sin cambios (2026-08-27 15:11:13). **0 operaciones con
`replacement_performed=1`** durante la fase, 0 conciliaciones pendientes. Los
seis ensayos (tres antes de la corrección del escritor, tres después) quedaron
registrados en `update_data_dryruns` con `resultado=OK`.

### Suites

Backend **1.359 passed, 2 skipped, 0 failed** (79 archivos, seis particiones
disjuntas — ver `reports/particiones_suite_backend.txt`; **no** fue una única
corrida). Vitest **386 passed**. ESLint 0 errores. `tsc` limpio. `vite build`
OK. Playwright **25 passed, 1 skipped, 0 failed** (13 escenarios × 2 viewports).
