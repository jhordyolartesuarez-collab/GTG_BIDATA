# Optimización del dashboard remoto (fase UX 2026-08-06)

## Problema confirmado por el usuario

Vía Tailscale Funnel, el dashboard tardaba ~16s en cargar la primera vez. Localmente ya se notaba lento.

## Causa raíz (medida, no supuesta)

`DashboardPage` disparaba 4 peticiones en paralelo (`/api/dashboard/summary`, `/by-brand`, `/by-family`,
`/by-business-line`; `/by-subfamily` existe pero ni siquiera se consultaba). Cada una, en el backend, llamaba
independientemente a `_iter_evaluated_products()` (`backend/app/services/dashboard_service.py`), que recorre
los 7.571 productos de `BD_PRODUCTOS` calculando AVANCE propuesto, FT.WEB propuesto y VIGENTE (VLOOKUP contra
ZK) **por producto**. La caché de Excel/ZK en memoria evita releer los archivos, pero no evita repetir ese
cálculo por producto 5 veces.

Medido con `backend/.venv/Scripts/python.exe` en caliente (caché de Excel/ZK ya cargada), llamando a los
servicios directamente (sin red):

| Llamada | Tiempo |
|---|---|
| `calcular_resumen` | ~3.78s |
| `resumen_por_marca` | ~3.68s |
| `resumen_por_familia` | ~3.70s |
| `resumen_por_subfamilia` | ~3.72s |
| `resumen_por_linea_negocio` | ~3.70s |
| **Total 5 llamadas secuenciales** | **~18.4s** |

Ese ~18.4s coincide con el orden de magnitud de los ~16s observados vía Funnel -- el protocolo HTTP/2 que
negocia el navegador con Funnel serializa fuertemente los streams concurrentes (hallazgo ya documentado en
`docs/TAILSCALE_FUNNEL_DEPLOYMENT.md`), así que las 4 peticiones "paralelas" del navegador terminan
ejecutándose casi una tras otra en el servidor de todas formas -- el cuello de botella real es del lado del
backend (cálculo repetido), no solo del transporte.

## Solución: una sola pasada, un solo endpoint

`GET /api/dashboard/complete` (`backend/app/api/routes/dashboard.py`) llama a
`dashboard_service.calcular_completo()`, que recorre `_iter_evaluated_products()` **una sola vez** y acumula
en el mismo bucle: el resumen general y las 4 agrupaciones (marca/familia/subfamilia/línea de negocio). Los
5 endpoints anteriores se conservan sin cambios, por compatibilidad -- ver `test_endpoints_individuales_se_conservan_por_compatibilidad`
en `backend/tests/test_dashboard_api.py`.

Además, el resultado completo se cachea en memoria de proceso, con la misma técnica de "double-checked
locking" que ya usan `excel_reader.get_bd_productos_cache` y `vigente_service.get_zk_cache` (Etapas 4-6) --
pero la clave de invalidación aquí es una **huella corta** (`sha256(mtime:size)[:12]`, nunca el hash SHA-256
completo del archivo ni su ruta) de BD_PRODUCTOS y de ZK combinados. Mientras ninguno de los dos cambie, una
segunda llamada devuelve el resultado ya calculado sin volver a iterar los 7.571 productos.

### Medición nueva (mismo entorno, mismos datos reales)

| Escenario | Tiempo |
|---|---|
| `calcular_completo` en frío (incluye cargar Excel+ZK) | ~10.5s (una sola vez por vencimiento de TTL, no por request) |
| `calcular_completo`, una pasada, sin caché de proceso (`force_reload=True`) | **~3.93s** (vs. ~18.4s de antes → ~4.7× más rápido) |
| `calcular_completo`, con caché de proceso (llamada repetida, misma huella) | **~9ms** (~2000× más rápido que sin consolidar) |

Equivalencia verificada automáticamente: `test_completo_coincide_con_endpoints_individuales` (servicio) y
`test_complete_coincide_con_endpoints_individuales` (API) comparan campo a campo el resultado de
`/complete` contra la suma de los 5 endpoints antiguos sobre los mismos 7.571 productos reales.

## Qué devuelve `/api/dashboard/complete`

```json
{
  "summary": { ... },
  "por_marca": [...],
  "por_familia": [...],
  "por_subfamilia": [...],
  "por_linea_negocio": [...],
  "metadata": {
    "generated_at": "2026-08-06T12:00:00+00:00",
    "calc_ms": 3934.2,
    "cached": false,
    "xlsm_fingerprint": "dd87b2461ec5",
    "zk_fingerprint": "58e74e57a282"
  }
}
```

`metadata` nunca incluye rutas absolutas ni el hash SHA-256 completo -- verificado por
`test_complete_no_expone_rutas_ni_hash_completo`. `?refresh=true` ignora la caché de proceso y recalcula
(usado por el botón "Reintentar" del frontend).

## Frontend

`DashboardPage` (`frontend/src/features/dashboard/DashboardPage.tsx`) pasó de 4 `useQuery` independientes a
uno solo (`['dashboard', 'complete']`, `staleTime: 60_000`). Se agregó: skeleton existente (`LoadingBlock`)
con aviso "la primera carga puede tardar unos segundos" si supera 2.5s, botón "Reintentar"
(`dashboardQuery.refetch()`), hora de última actualización (`metadata.generated_at`) y aviso "(caché)" cuando
`metadata.cached` es true. La ruta `/api/dashboard/*` sigue bajo `NetworkOnly` en el service worker
(`vite.config.ts`) -- el dashboard nunca se sirve desde caché de PWA, solo desde la caché de proceso del
backend descrita arriba.

## Qué NO se hizo (deliberado)

- No se agregó Redis ni ningún almacén compartido -- el backend sigue siendo un solo proceso uvicorn
  (mismo `ponytail:` ya documentado en `app/core/rate_limit.py`); la caché en memoria de proceso alcanza.
- No se paralelizó el cálculo con hilos/procesos -- una sola pasada ya resuelve el problema real
  (cálculo repetido 5 veces), no el volumen de trabajo en sí.
- No se remidió el dashboard vía Funnel real en esta sesión (ver limitación en el reporte final) -- la
  medición de Funnel queda pendiente de una prueba remota puntual con `INICIAR_GTG_BIDATA_REMOTO.cmd`.

## Auditoría de la caché (fase de cierre y verificación, 2026-08-06)

Auditoría del comportamiento real de `calcular_completo`/`_complete_cache` (`backend/app/services/dashboard_service.py`), verificada con pruebas automatizadas, no solo por inspección de código.

- **Componentes de la huella de invalidación:** una tupla `(xlsm_fingerprint, zk_fingerprint)`, donde cada huella es `sha256(f"{mtime}:{size}")[:12]` -- nunca la ruta absoluta ni el hash SHA-256 completo del archivo (verificado por `test_complete_no_expone_rutas_ni_hash_completo`).
- **Incluye el Excel principal:** sí -- `mtime`/`size` de `Información de datos técnicos.xlsm`, obtenidos vía `excel_reader.get_bd_productos_cache(settings)` (la misma caché que ya usa el resto del backend, sin releer el archivo aparte).
- **Incluye ZK:** sí -- `mtime`/`size` de `ZK_ORDENAMIENTO.xlsx`, vía `vigente_service.get_zk_cache(settings)`. Confirmado con una prueba nueva de esta fase (`test_completo_fingerprint_cambia_si_cambia_zk`): un cambio *solo* en ZK invalida la caché del dashboard aunque el XLSM no haya cambiado.
- **Efecto de cambios en VIGENTE:** VIGENTE se deriva de ZK -- cualquier cambio real en ZK (que altere `mtime`/`size`) fuerza un recálculo completo, incluida la cifra de VIGENTE/DESCONTINUADO del resumen. Limitación conocida y heredada (no introducida por esta caché): un cambio en el *contenido* de ZK que preserve exactamente el mismo `mtime` y `size` (edición manual improbable pero teóricamente posible) no se detectaría por huella -- la misma limitación ya documentada para `excel_reader`/`vigente_service` desde la Etapa 6, mitigada ahí por el TTL de esas cachés subyacentes (`EXCEL_CACHE_TTL_SECONDS`, 1800s).
- **TTL:** `calcular_completo` no tiene un TTL propio -- depende transitivamente del TTL de `get_bd_productos_cache`/`get_zk_cache` (1800s). Cuando esas cachés vencen y se recargan, si el `mtime`/`size` real no cambió, la huella tampoco cambia y `calcular_completo` sigue sirviendo el resultado ya calculado (correcto: no hace falta recalcular si el origen no cambió). Si sí cambió, la huella cambia y se recalcula.
- **Archivos inaccesibles:** `_file_signature` (en `excel_reader`/`vigente_service`) lanza `ExcelFileNotFoundError` (`503 EXCEL_NO_ENCONTRADO`) si `os.stat` falla -- se propaga tal cual hasta la respuesta HTTP, nunca se sirve un dashboard con datos inventados o vacíos.
- **Errores durante el cálculo:** si `_calcular_completo_sin_cache` lanza una excepción a mitad de camino (ZK inaccesible, fila corrupta, etc.), **no se escribe nada en la caché** -- `_complete_cache`/`_complete_cache_key` solo se actualizan después de que el cálculo termina con éxito. Verificado con una prueba nueva (`test_completo_no_envenena_la_cache_si_falla_a_mitad_del_calculo`): tras un fallo simulado, la siguiente llamada recalcula desde cero con éxito, sin caché parcial ni corrupta.
- **Más de un worker o proceso backend:** `_complete_cache`/`_complete_cache_key` son variables de módulo en memoria de proceso -- **no se comparten entre procesos**. Con más de un worker uvicorn (`--workers N`), cada uno mantendría su propia copia independiente (sin corrupción cruzada, pero tampoco compartida). El backend de este proyecto corre siempre como **un único proceso** (confirmado: los scripts de arranque -- desarrollo, producción local y remoto -- nunca pasan `--workers`), documentado ya como límite deliberado en `app/core/rate_limit.py` (`ponytail:` de esa fase).
- **Límites de memoria:** el objeto cacheado es de tamaño fijo y pequeño (1 resumen + ~50 grupos de marca + ~121 de familia + ~687 de subfamilia + 5 de línea de negocio -- unos ~865 objetos Pydantic pequeños), y solo existe **una entrada a la vez** (clave única, se sobrescribe, nunca se acumula histórico). No hay riesgo de crecimiento indefinido.
- **Ausencia de datos de sesión de usuario en la caché global:** confirmado por inspección de los modelos (`DashboardSummary`, `GroupBreakdown`, `DashboardMetadata`) -- ninguno contiene un campo de usuario, sesión, cookie ni dato personal; son estadísticas agregadas de todos los productos, idénticas para cualquier administrador autenticado. No aplica el riesgo de "fuga entre sesiones" porque el contenido nunca fue por-usuario.

**No se rediseñó el servicio.** Los dos hallazgos que sí eran demostrables (falta de prueba de invalidación por ZK, falta de prueba de "no envenenar la caché ante error") se corrigieron agregando 2 pruebas nuevas -- ningún cambio de comportamiento en `dashboard_service.py` fue necesario porque el código ya se comportaba correctamente en ambos casos.


## Los endpoints legacy dejan de calcular (2026-08-20)

Cuando `/complete` se añadió en 2026-08-06, los cinco endpoints anteriores se conservaron **sin cambios**, cada uno con su propio cálculo. Esa duplicación sobrevivió dos fases más: `calcular_resumen` repetía entero el bucle del resumen y `_agrupar_por` repetía la agregación, y ambos recorrían `_iter_evaluated_products` por su cuenta, sin caché, con VLOOKUP de VIGENTE por producto.

Eran una segunda definición de las mismas métricas: dos sitios donde arreglar un defecto y dos sitios desde donde divergir. La equivalencia con `/complete` estaba sostenida solo por una prueba.

Ahora los cinco **derivan del mismo resultado canónico cacheado**, por el mismo resolutor (`_conjunto_y_flags`). La equivalencia deja de ser algo que haya que mantener y pasa a ser estructural: salen del mismo objeto.

### Medición, copia local estable, 7.591 productos

El "antes" se mide con las cachés de libros **ya calientes**, para aislar el coste de la agregación: aun así cada endpoint pagaba ~1,2 s.

| ruta | antes | después | aperturas de Excel | stat() | recorridos | KB |
|---|---:|---:|---:|---:|---:|---:|
| `/summary` | 1.278,8 ms | **0,7 ms** | 0 → 0 | 4 → 4 | 1 → **0** | 0,5 |
| `/by-brand` | 1.215,3 ms | **0,6 ms** | 0 → 0 | 4 → 4 | 1 → **0** | 6,2 |
| `/by-family` | 1.223,7 ms | **0,6 ms** | 0 → 0 | 4 → 4 | 1 → **0** | 17,2 |
| `/by-subfamily` | 1.241,6 ms | **0,8 ms** | 0 → 0 | 4 → 4 | 1 → **0** | 95,7 |
| `/by-business-line` | 1.257,2 ms | **0,6 ms** | 0 → 0 | 4 → 4 | 1 → **0** | 0,6 |
| **total de las 5** | **6.216,6 ms** | **3,3 ms** | | | | |

De referencia, en la misma corrida: `/complete` 9,4 ms / 120,6 KB y `/campo-valor-detalle` 1,6 ms / 15,8 KB.

El tamaño de cada respuesta es **idéntico**: el contrato no cambió. Con caché válida el camino son 4 `stat()` y 2 `resolve()` por petición — los mismos que `/complete`, y los mismos para los cinco. Antes, con las cachés frías, cada endpoint costaba además los 15.156 accesos al sistema de archivos que motivaron la fase de 2026-08-06.

### Contrato preservado

Mismo código de estado, misma estructura, mismos campos, mismo orden (descendente por total, el de la pasada canónica), mismos porcentajes y mismo trato de grupos vacíos — `_build_breakdown` ya era el único sitio donde se calculaban, así que no había dos fórmulas que conciliar.

Las rutas **no se retiran**. Se marcan `deprecated=True`, el mecanismo real de FastAPI: aparece en el esquema OpenAPI y no cambia el comportamiento.

### Consumidores reales

**Ninguno.** La interfaz llama solo a `/complete` y `/campo-valor-detalle` (`frontend/src/features/dashboard/DashboardPage.tsx`). Los envoltorios `resumen`/`porMarca`/`porFamilia`/`porSubfamilia`/`porLineaNegocio` de `frontend/src/api/dashboard.ts` existen pero solo aparecen en los mocks de `LoginFlow.test.tsx`. `/by-subfamily` en particular ya se documentaba en 2026-08-06 como "existe pero ni siquiera se consultaba".

Por eso las cinco se conservan por compatibilidad y ninguna se retira todavía.

### `por_subfamilia`

Hoy `/by-subfamily` deriva del canónico como los demás, porque `por_subfamilia` ya viaja en `/complete` — 95,7 KB de los 120,6 KB de esa respuesta, 687 grupos. Cuando salga del contrato principal, `resumen_por_subfamilia` es el **único punto** que hay que cambiar a un cálculo perezoso con su propia caché; la ruta no se entera y su contrato no cambia.

### Funciones retiradas

- `calcular_resumen`: conserva el nombre y la firma (rutas y pruebas lo importan), pero su bucle de 70 líneas desaparece — ahora devuelve `_canonico(settings).summary`.
- `_agrupar_por`: eliminada por completo.
- `_build_breakdown`, `_valor_caracteristica`, `_iter_evaluated_products` y `_AGRUPAR_ATRIBUTOS` se conservan: los usa la pasada canónica, que es ahora el único sitio donde se calcula.
