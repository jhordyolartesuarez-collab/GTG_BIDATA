# Reporte final — reimportación XLSX y comparación de tres vías

**Fecha:** 2026-08-26 · **Fases 5 a 8 del encargo vigente**

Referencia productiva al iniciar y al cerrar esta continuación:

| | Valor |
|---|---|
| XLSM | `82BC23C38E0491154C1F56ABE3190CC71944A1D7D09111B33F6C63B92B43047C` |
| Operación que lo explica | `07119c05cbf240bb9327457fd123c9cb` (`COMPLETED`, 2026-08-25T17:33:06) |
| ZK | `3AECCC5C5B8FEBCD831F3DDA71403C2D7560E4D79280B4F9EB0CE21E2C436776` |

**Los dos hashes son idénticos al principio y al final.** Ni el XLSM ni ZK se
tocaron en ningún momento.

---

## Fase 5 — Reimportación y validación defensiva (1–20)

| # | Punto | Estado |
|---|---|---|
| 1 | `POST /api/exports/import/xlsx` analiza un `.xlsx` editado y devuelve la comparación | ✅ |
| 2 | El archivo viaja como cuerpo crudo; no se añadió `python-multipart` | ✅ |
| 3 | Tope de tamaño comprobado dos veces: `Content-Length` y bytes recibidos | ✅ |
| 4 | `xlsx_import_guard` corre **antes** que `openpyxl`, siempre | ✅ |
| 5 | ZIP bomb: por tamaño total, por ratio de parte y con tope al descomprimir | ✅ |
| 6 | Path traversal (`..`) rechazado | ✅ |
| 7 | Rutas absolutas (`/…`, `C:\…`) rechazadas | ✅ |
| 8 | Macros (`vbaProject`, `macroSheets`) rechazadas | ✅ |
| 9 | `xl/externalLinks/` rechazado | ✅ |
| 10 | `xl/connections.xml` y `queryTable` rechazados | ✅ |
| 11 | Objetos incrustados (`embeddings`, `oleObject`, `activeX`) rechazados | ✅ |
| 12 | XML mal formado rechazado | ✅ |
| 13 | `sharedStrings` excesivo rechazado | ✅ |
| 14 | Texto excesivo (>32.767 caracteres) rechazado | ✅ |
| 15 | Archivo cifrado detectado por magia OLE y por el bit de la entrada | ✅ |
| 16 | Firma inválida detectada; **no** impide comparar, la autoridad es `exports` | ✅ |
| 17 | Metadata manipulada detectada contra el registro, sin mostrar hashes completos | ✅ |
| 18 | 501 productos: rechazo explícito, nunca un recorte a 500 | ✅ |
| 19 | Archivo renombrado falsamente a `.xlsx` rechazado por magia `PK` | ✅ |
| 20 | **Una fórmula real `<f>` bloquea el archivo**; `<calculatedColumnFormula>` también | ✅ |

Extra no pedido pero necesario: `<!DOCTYPE`/`<!ENTITY` se rechazan **antes** de
parsear (XXE y *billion laughs*). Un OOXML legítimo no lleva DTD jamás.

---

## Fase 5 — Comparación de tres vías (21–37)

| # | Punto | Estado |
|---|---|---|
| 21 | **A** sale de `export_rows`, nunca del archivo | ✅ |
| 22 | **B** se lee de BD_PRODUCTOS en el momento del análisis | ✅ |
| 23 | **C** es la celda del archivo | ✅ |
| 24 | `NO_CHANGE` | ✅ |
| 25 | `USER_CHANGED_SOURCE_UNCHANGED` | ✅ |
| 26 | `USER_CHANGED_SOURCE_CHANGED_SAME_VALUE` | ✅ |
| 27 | `USER_CHANGED_SOURCE_CHANGED_DIFFERENT` (bloqueante) | ✅ |
| 28 | `USER_CLEARED_SOURCE_UNCHANGED` (borrado propuesto) | ✅ |
| 29 | `USER_CLEARED_SOURCE_CHANGED` (bloqueante) | ✅ |
| 30 | `SOURCE_CHANGED_USER_UNCHANGED` (conserva lo productivo) | ✅ |
| 31 | `SOURCE_PRODUCT_MISSING` (bloqueante, con resolución explícita) | ✅ |
| 32 | `IDENTITY_CHANGED` (bloqueante, sin reasignar nada solo) | ✅ |
| 33 | `ROW_MOVED` (informativo: la identidad manda sobre el número de fila) | ✅ |
| 34 | Original con contenido + importado vacío = borrado propuesto | ✅ |
| 35 | Original vacío + importado vacío = sin cambio | ✅ |
| 36 | Columna ausente = no modificar (`fila_propuesta` parte del valor productivo) | ✅ |
| 37 | Cambios productivos en otras celdas no bloquean una modificación segura | ✅ |

Dos clasificaciones añadidas porque sin ellas habría que mentir:
`USER_CLEARED_SIN_EVIDENCIA` y `USER_CHANGED_SIN_EVIDENCIA`, para el archivo que
no corresponde a ninguna exportación registrada. Sin **A** nada se aplica solo y
**no se propone ningún borrado**.

---

## Fase 5 — Columnas calculadas y procedencia (38–46)

| # | Punto | Estado |
|---|---|---|
| 38 | CI existente se recupera del productivo | ✅ |
| 39 | CI nueva la calcula el servidor (`hybrid_service.reserve_norden`) | ✅ |
| 40 | CJ se recalcula con `avance_service` | ✅ |
| 41 | CK se consulta con `vigente_service` contra ZK | ✅ |
| 42 | CL se recalcula con `ft_web_service` | ✅ |
| 43 | Todo valor importado de CI:CL se clasifica `CALCULADAS_IGNORADAS` | ✅ |
| 44 | Se muestra el valor importado **y** el valor confiable | ✅ |
| 45 | Ninguna de las cuatro entra en `fila_propuesta`: nunca llegan al escritor | ✅ |
| 46 | Un hash global distinto informa y **no bloquea**; la procedencia se reconstruye con `operations.source_hash_after` | ✅ |

---

## Fase 6 — Integración e interfaz (47–58)

| # | Punto | Estado |
|---|---|---|
| 47 | El resultado entra en la misma fuente de verdad de `HybridPage` (`parsedRows`) | ✅ |
| 48 | Las mismas filas alimentan `ProductExcelGrid` | ✅ |
| 49 | Y `AuditPreviewPanel` / `DryRunPanel`, sin panel paralelo | ✅ |
| 50 | Filtrar conflictos (y sin decidir, se aplican, borrados, calculadas) | ✅ |
| 51 | Aceptar el valor importado | ✅ |
| 52 | Conservar el productivo | ✅ |
| 53 | Restaurar el original exportado | ✅ |
| 54 | Confirmar el borrado | ✅ |
| 55 | Resolver identidad (dejar fuera / conservar la exportada / tratarlo como nuevo) | ✅ |
| 56 | Navegar a celda, editar correcciones y **deshacer** decisiones | ✅ |
| 57 | Revisar CJ/CK/CL propuestas en la auditoría previa | ✅ |
| 58 | La auditoría muestra por celda: exportado · productivo · importado · propuesto · clasificación · decisión · origen | ✅ |

Móvil 390×844: carga de archivo, progreso real de subida, resumen, conflictos en
tarjetas, los tres valores A/B/C, filtros, anterior/siguiente, ir a campo (solo
escritorio, donde existe la grilla) y **sin grilla obligatoria de 90 columnas**.

Dry-run: sobre copia aislada, preview inmutable, `safe_save_service`, sin vía de
escritura nueva y sin commit productivo.

---

## Fase 7 — Pruebas y medidas (59–64)

| # | Punto | Estado |
|---|---|---|
| 59 | 1 producto | ✅ |
| 60 | 10 productos | ✅ |
| 61 | 100 productos | ✅ |
| 62 | 500 productos | ✅ |
| 63 | 501 productos rechazados | ✅ |
| 64 | Medidas de tamaño, exportación, validación, parseo, comparación, memoria y render | ✅ |

Medido en el equipo de desarrollo (`reports/importacion_volumen.json`):

| Productos | XLSX | Validación | Lectura | Parseo | Análisis | Memoria pico | JSON |
|---|---|---|---|---|---|---|---|
| 1 | 11 KB | 0,002 s | 0,016 s | 0,011 s | 0,38 s | 2,5 MB | 4 KB |
| 10 | 16 KB | 0,003 s | 0,019 s | 0,012 s | 0,45 s | 2,5 MB | 31 KB |
| 100 | 68 KB | 0,011 s | 0,103 s | 0,014 s | 0,90 s | 6,4 MB | 277 KB |
| 500 | 282 KB | 0,152 s | 0,439 s | 0,024 s | 2,76 s | 32,8 MB | 1,3 MB |
| 501 | — | rechazo | — | — | — | — | — |

---

## Fase 8 — Verificación final (65–71)

| # | Punto | Estado |
|---|---|---|
| 65 | Suite backend **1232 pasan / 2 omitidas / 0 fallan** · Vitest **374 pasan** · lint 0 errores · type-check limpio · build correcto | ✅ |
| 66 | Playwright `export-import.spec.ts`: **10 pasan, 2 omitidas por diseño, 0 fallan** en `desktop-1440` y `mobile-390` | ✅ |
| 67 | Hash productivo final idéntico al inicial y explicado por el historial | ✅ |
| 68 | ZK intacto | ✅ |
| 69 | Cero commits productivos y cero reemplazos en esta fase | ✅ |
| 70 | Cero locks y cero temporales creados por esta fase | ✅ |
| 71 | Documentación generada y enlazada | ✅ |

---

## Las siete confirmaciones pedidas

1. **El XLSX importado nunca reemplaza el maestro.** El análisis no abre el XLSM
   para escribir, no crea temporales y no toma candados. Devuelve una propuesta.
2. **No existe endpoint alternativo de escritura.** El único POST nuevo es
   `/api/exports/import/xlsx`, declarado en la lista blanca de `test_api.py`;
   `test_no_existe_ningun_endpoint_que_reemplace_produccion` sigue en verde.
3. **CI:CL importadas siempre se ignoran.** Se muestran junto al valor confiable
   y no entran en `fila_propuesta`; probado en las dos direcciones.
4. **La comparación de tres vías evita sobrescrituras silenciosas.** Un valor que
   cambió por los dos lados a valores distintos se detiene; uno que solo cambió
   en producción se conserva.
5. **Los borrados requieren evidencia del valor original exportado.** Sin **A**,
   una celda vaciada conserva lo productivo y pide decisión explícita.
6. **TSV y XLSX comparten el mismo pipeline de clasificación.** Los dos entran
   por `tsv_parser_service.parse_matriz` y salen por
   `/api/audit/preview-hybrid`.
7. **Producción permanece intacta.** Mismos hashes de XLSM y ZK al abrir y al
   cerrar, con la cadena del historial coincidiendo.

---

### Detalle de la verificación final

```
XLSM al abrir  : 82BC23C3…43047C
XLSM al cerrar : 82BC23C3…43047C      (idéntico)
ZK   al abrir  : 3AECCC5C…C436776
ZK   al cerrar : 3AECCC5C…C436776      (idéntico)
operations con replacement_performed=1 el 2026-08-26 : 0
último reemplazo registrado: 07119c05cbf240bb9327457fd123c9cb (COMPLETED, 2026-08-25T17:33:06)
  source_hash_after = 82BC23C3…43047C  → coincide con el hash actual
locks/ : los 3 archivos previos, ninguno nuevo
temp/  : ningún archivo nuevo (la reimportación no crea temporales)
```

La corrida de Playwright dejó **18 exportaciones y 72 filas** en la base
auxiliar (`exports`/`export_rows`): es el rastro de auditoría de los archivos
que generó el propio E2E, exactamente igual que el resto de la suite deja
operaciones y previews. Ningún Excel se tocó.

## Lo que este informe NO afirma

- No se ejecutó ningún guardado productivo, así que **nada de esta fase se ha
  validado contra un reemplazo real**. El camino de escritura sigue siendo el
  mismo de siempre, con sus mismos candados y sin cambios.
- Las medidas son de un solo equipo y una sola corrida: sirven para detectar
  regresiones de orden de magnitud, no como garantía de rendimiento.

## Hallazgos colaterales, corregidos

- **`export_client` dejaba sin autenticación al resto de la suite.** Borraba las
  sobreescrituras `get_current_user`/`verify_device` que instala la fixture
  `client`, de ámbito de sesión, en vez de restaurarlas: 62 pruebas fallaban con
  401 en la corrida completa según el orden alfabético. Ahora las tres se
  restauran igual que ya hacía `get_settings`.
- **El `.strip()` del valor exportado.** `export_rows` guardaba `"Medida "` con
  el espacio de más mientras B y C llegaban recortados: un viaje de ida y vuelta
  sin tocar nada mostraba cambios que nadie hizo.
- **Tres errores de tipo previos** bloqueaban `npm run build` (`ProductExcelGrid`
  con los tipos de ag-grid 36, y dos fixtures de prueba desactualizadas). No los
  introdujo esta fase; se repararon porque el build es un entregable.

## Nota de operación sobre el E2E

La configuración normal de Playwright reutiliza lo que haya en el puerto 8000
(`reuseExistingServer: true`). Durante esta corrida ese puerto lo ocupaba un
**backend de producción local ya en marcha**, con un build del frontend anterior
a esta fase: el `POST` de exportación caía en el catch-all del SPA y devolvía
405. No se detuvo ese proceso. La corrida se hizo contra un backend propio en el
puerto 8010, con una configuración temporal que se eliminó al terminar. Con el
backend de desarrollo en el 8000, `npx playwright test export-import.spec.ts`
funciona sin nada de esto.

## Pendiente para quien siga

- `locks/b4ff80777ccb3f1130cfc3e4.lock` es un candado **huérfano previo**, de una
  corrida de pytest del 2026-08-25 a las 10:53. Apunta a una ruta temporal de
  pytest que ya no existe, su operación no está en el historial y expiró a las
  10:58 de ese día. No bloquea nada productivo. Esta fase no creó ningún candado;
  se deja tal cual porque borrarlo no me corresponde decidirlo.
