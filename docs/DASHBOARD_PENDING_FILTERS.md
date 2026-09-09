# Filtros de pendientes y navegación desde el dashboard (fase 2026-08-25)

## El defecto

Las siete filas de «Pendientes por sección» del dashboard enlazaban a
`/productos` **sin ningún parámetro**:

```tsx
<PendingRow label="Pendientes de Medidas" value={s.pendientes_medidas} to="/productos" />
```

Pulsar «Pendientes de Medidas: 2.735» abría el listado completo de 7.622
productos. No era una navegación rota: era una navegación que llevaba al sitio
correcto sin el filtro que la justificaba.

No faltaba maquinaria. `ProductsListPage` ya era 100 % dirigida por la URL
(`useSearchParams`), y las tarjetas de «Errores Campo/Valor», FT.WEB y VIGENTE
**sí** llevaban su filtro (`/productos?con_errores=true`, etc.) y funcionaban.
Lo que faltaba eran los predicados de «pendiente» en el backend y el parámetro
en siete enlaces.

## La pieza central: un solo catálogo

`backend/app/services/pending_flags.py` es la única definición de cada filtro.
`evaluar(product, avance)` es una función **pura, sin E/S**, que solo LEE lo
que ya calcularon los servicios existentes:

| Fuente | Qué aporta |
|---|---|
| `validation_service.validar_campo_valor` | los códigos Campo/Valor (llegan en `avance.errores_bloqueantes`) |
| `avance_service.calcular_avance_propuesto` | si el AVANCE almacenado coincide con el propuesto |
| `validation_service.validar_carac_valor` | las advertencias Carac/Valor |
| Columnas CK/CL almacenadas | VIGENTE / DESCONTINUADO / FT. WEB |

No reimplementa ninguna regla. Si una regla cambia, cambia en su servicio y
esto la sigue sin tocarse.

### Por qué eso importa

La consumen **los dos lados**:

- `dashboard_service` la usa para contar (reemplazó siete `if` escritos a mano
  dentro de la pasada canónica).
- `listing_service` la usa para filtrar.

Por eso *la cifra de una tarjeta y el total del listado al pulsarla son el
mismo número por construcción*, no porque una prueba los compare. Es la misma
técnica que la fase de 2026-08-20 aplicó a los endpoints legacy del dashboard:
la equivalencia deja de ser algo que mantener y pasa a ser estructural.

## El catálogo

Veinte banderas. `grupo` decide **dónde** le toca salir en la interfaz;
`severidad` decide el color (que la interfaz deriva: los colores son tokens de
CSS y no viajan desde el servidor).

| id | grupo | definición |
|---|---|---|
| `aplicacion` | seccion | Aplicación vacía |
| `recomendaciones` | seccion | Recomendaciones vacía |
| `observaciones` | seccion | Observaciones vacía |
| `accesorios` | seccion | `Valor.1` vacío |
| `medidas` | seccion | `Valor.2` vacío |
| `peso` | seccion | `Valor.3` vacío |
| `empaque` | seccion | `Valor.4` vacío |
| `avance_pendiente` | seccion | CJ almacenado ≠ CJ propuesto |
| `especificaciones` | campo_valor | *alias de* `sin_especificaciones` |
| `campo_sin_valor` | campo_valor | `FIELD_WITHOUT_VALUE` |
| `valor_sin_campo` | campo_valor | `VALUE_WITHOUT_FIELD` |
| `sin_especificaciones` | campo_valor | `NO_TECHNICAL_SPECIFICATIONS` |
| `hueco_intermedio` | campo_valor | `INTERMEDIATE_PAIR_GAP` |
| `con_advertencias` | campo_valor | alguna pareja Carac/Valor a medias |
| `ft_web_no` | estado | CL almacenada vale `NO` |
| `vigente` | estado | CK almacenada vale `VIGENTE` |
| `descontinuado` | estado | CK almacenada vale `DESCONTINUADO` |
| `completo` | estado | sin errores Campo/Valor |
| `incompleto` | estado | *alias de* `con_errores` |
| `con_errores` | estado | al menos un error Campo/Valor |

### Sinónimos, no indicadores distintos

La sección 8 del encargo pide `incompleto`, `con_errores`, `especificaciones`
y `sin_especificaciones` como filtros separados. `incompleto ≡ con_errores` y
`especificaciones ≡ sin_especificaciones` son **el mismo predicado con dos
nombres**. Se conservan los cuatro ids, pero el alias **se copia del canónico**
en vez de evaluarse por su cuenta: no pueden dar resultados distintos ni
aunque alguien cambie uno.

### La guarda de la unificación de 2026-08-13

Aquella fase retiró del dashboard «Sin especificaciones», «Con huecos
intermedios» y «Total errores» porque, junto a «Errores Campo/Valor», contaban
dos veces el mismo producto.

Esta fase los añade como **filtros**, que es legítimo — pero si alguno se
marcara `grupo="seccion"` reaparecería como fila del dashboard y el doble
conteo volvería. Por eso el grupo no es cosmético, y hay una prueba dedicada
(`test_ningun_subtipo_de_campo_valor_vuelve_a_pendientes_por_seccion`) que
enumera exactamente los ocho ids que pueden salir ahí.

Su desglose sigue estando donde ya estaba: el panel «Ver desglose de errores
Campo/Valor».

### VIGENTE, DESCONTINUADO y FT. WEB

Se leen de las columnas **almacenadas** (CK, CL), no de una consulta en vivo a
ZK. Dos motivos:

1. Desde la migración global del 2026-08-25 esas columnas **son** el valor
   calculado por GTG.BIDATA para las 7.622 filas.
2. Es lo que el dashboard ya hacía: sus tarjetas enlazan desde siempre a
   `?vigente_actual=` / `?ft_web_actual=`, que filtran por el valor almacenado.
   Leerlo igual aquí es lo que hace que la tarjeta y el listado cuadren.

`DashboardSummary.vigente` / `.descontinuado` **siguen** saliendo de la
consulta en vivo a ZK y no se tocaron: son otro indicador («¿qué dice ZK
hoy?»), no el mismo con otra implementación. Pueden separarse si ZK cambia y
todavía no se ha corrido el refresco global
(ver [EXCEL_EXPORT_IMPORT_FUTURO.md](EXCEL_EXPORT_IMPORT_FUTURO.md) §2).

## API

### `GET /api/products?pendiente=…`

Repetible. **OR dentro del grupo** (un producto entra si tiene al menos una de
las banderas pedidas) y **AND entre grupos distintos**:

```
/api/products?marca=TILER&pendiente=medidas
    -> los TILER a los que además les faltan medidas

/api/products?pendiente=medidas&pendiente=peso
    -> los que no tienen medidas, o no tienen peso, o ninguna de las dos
```

Un id desconocido es **422** (`FILTRO_PENDIENTE_DESCONOCIDO`), nunca un filtro
ignorado en silencio: ignorarlo devolvería el catálogo entero con aspecto de
subconjunto filtrado, y el usuario creería estar viendo los productos de un
pendiente.

Cada fila del listado trae `banderas: string[]` — lo que permite a la interfaz
explicar *por qué* salió, sin volver a evaluar la regla en TypeScript.

### `GET /api/dashboard/filtros`

El catálogo: `id`, `etiqueta`, `tooltip` (la definición en lenguaje llano),
`severidad`, `grupo`, `alias_de`. La interfaz pinta chips y tooltips desde
aquí en vez de mantener su propia lista, que es lo que permitiría que una
etiqueta describiera algo distinto de lo que el filtro hace.

### `GET /api/dashboard/pendientes?agrupacion=marca|familia|subfamilia|linea`

Todos los pendientes por grupo (objetivo B). Deriva de la **misma pasada
canónica cacheada** que `/complete`: no abre ningún Excel ni recorre ningún
producto.

`GroupPending.pendientes` es un diccionario `id -> conteo`, no veinte campos
con nombre: así añadir un filtro al catálogo no obliga a tocar el modelo, y no
puede quedar un campo que ya no corresponda a ningún filtro real.

#### Por qué NO va dentro de `/complete`

`/complete` pesa hoy 120,6 KB, de los que 95,7 KB son los **687 grupos de
subfamilia** — que la interfaz ni siquiera renderiza. Añadirles 20 contadores
llevaría la respuesta a ~400 KB y desharía justo lo que arregló
[DASHBOARD_REMOTE_OPTIMIZATION.md](DASHBOARD_REMOTE_OPTIMIZATION.md) para el
acceso remoto vía Funnel.

Sirviéndolo aparte, quien no abre esa vista no paga su peso, y el cálculo es
gratis porque ya estaba hecho.

> Pendiente relacionado, **no** abordado en esta fase: `por_subfamilia` sigue
> viajando en `/complete` sin que nadie lo renderice. Sacarlo recortaría esa
> respuesta un ~79 %. Es una limpieza independiente y con su propio riesgo de
> contrato; no se hizo de paso.

### `DashboardSummary.pendientes`

El catálogo completo (`id -> conteo`), en el orden del catálogo y con **todas**
las banderas presentes aunque valgan 0 — una bandera ausente y una en cero no
significan lo mismo para quien lee la respuesta.

Los siete campos `pendientes_*` históricos se conservan y son **una copia** de
esas mismas cifras, no un segundo cálculo que pueda divergir.

## Caché

`ConjuntoDashboard` gana `pendientes_por_grupo`, acumulado en la misma pasada.
`_CACHE_VERSION` sube de 4 a **5**: una caché v4 no tiene esos conteos y
servirlos vacíos sería mentir, así que se descarta y se reconstruye.

`coherente()` gana un invariante nuevo: los grupos de una agrupación
**particionan** el catálogo, así que la suma de una bandera sobre los grupos
tiene que dar la cifra global. Es la garantía de «la tarjeta == el listado»
comprobada en la propia estructura, no solo por una prueba.

## Frontend

`frontend/src/utils/productFilters.ts` es el **único** sitio donde se
construye y se lee la URL del listado. Antes cada tarjeta escribía su
`to="/productos?..."` a mano — y las siete filas de pendientes simplemente no
escribían nada. Centralizarlo es lo que evita que vuelva a pasar.

- `buildProductsUrl(filters, origen?)` — construye.
- `parseProductFilters(params)` — lee (y ahora sí lee `subfamilia`, que la
  página se dejaba).
- `quitarFiltro(params, clave, valor?)` — quita **uno** conservando el resto;
  para `pendiente` quita solo ese id, no la lista entera.

El tipo de `PendingRow` exige `pendiente: string`. **No se puede construir una
fila de pendientes sin filtro**: el defecto original ya no es representable.

`buildUrl` de `api/client.ts` aprende a mandar arrays como parámetro repetido
(`?pendiente=a&pendiente=b`). Unirlos con coma daría un solo valor `"a,b"` que
el backend rechazaría como id desconocido. Se arregló ahí, en el único sitio
por donde pasan todas las llamadas, y no en cada cliente.

### La URL es la fuente de verdad

De ahí salen gratis, sin estado adicional: recarga directa, gesto Atrás del
navegador y compartir el enlace dentro de una sesión autenticada.

**No** se implementó un parámetro de URL de retorno. `origen=dashboard` es una
marca, no un destino: «Volver al dashboard» navega siempre a la ruta interna
fija `/`. Es la misma decisión que ya documenta
[SEARCH_EDIT_WORKSPACE.md](SEARCH_EDIT_WORKSPACE.md) — nunca se acepta una URL
externa como destino, así que no hay superficie de open-redirect que validar.

### Si el catálogo falla

La sección de pendientes muestra un `ErrorBanner` con «Reintentar», no una
lista vacía. Una sección que desaparece en silencio es peor que un error
visible.

## Pruebas

**Backend, 36 nuevas:**

- `test_pending_flags.py` (14): integridad del catálogo, alias que no
  encadenan, la guarda de la unificación de 2026-08-13, evaluación de producto
  vacío y completo, pareja a medias vs. hueco intermedio, sinónimos que nunca
  difieren, `evaluar` de solo lectura e idempotente.
- `test_pending_filters_api.py` (22): filtro, 422 explícito, OR/AND, banderas
  por fila, los cuatro ejes de agrupación, que la suma por grupos dé la cifra
  global, y que no se expongan rutas ni hashes completos.

La prueba central es `test_cada_cifra_del_dashboard_coincide_con_el_listado`:
recorre **las veinte** banderas y exige que el resumen y el listado devuelvan
el mismo número. Es la que habría fallado con el defecto original.

**Frontend, 21 nuevas:** `productFilters.test.ts` (15) y seis en
`DashboardPage.test.tsx`, incluida `ninguna fila de pendientes enlaza al
listado sin filtrar`.

**Verificación contra datos reales** (`temp/suite_local/`, 7.622 productos):
las 20 banderas cuadran entre resumen, agrupaciones y listado; OR y AND se
comportan como se documenta; los cuatro ejes responden.

**Regresión:** backend 1.116 aprobadas / 2 omitidas; frontend 320/320; `tsc`
limpio; `lint` 0 errores (7 avisos `react-refresh` preexistentes).

Los 7 errores de `test_xlsm_xml_writer_calcchain.py` son **anteriores a esta
fase y ajenos a ella**: su fixture exige que el libro productivo tenga celdas
con fórmula, y la migración del 2026-08-25 lo dejó con cero. El archivo es del
2026-08-24, escrito contra el libro anterior. Necesita una fixture que
sintetice un libro con fórmulas en vez de exigírselo al real; no se arregló
aquí para no mezclar dos asuntos.

## Lo que NO se hizo (deliberado)

- **No se creó un workspace nuevo.** `/productos` ya era el listado dirigido
  por URL y `searchWorkspace.ts` ya conserva el contexto de búsqueda. Duplicar
  cualquiera de los dos habría creado una segunda fuente de verdad.
- **No se tocó el pipeline de guardado**, ni el XLSM, ni ZK. Todo lo de esta
  fase es de solo lectura.
- **No se reimplementó ninguna regla de negocio.** Cada predicado del catálogo
  lee un servicio que ya existía.
- **No se sacó `por_subfamilia` de `/complete`** (ver arriba).
- **No se añadieron `Ctrl+A`, «Aplicar valor a selección» ni el resto de las
  mejoras de la grilla**: son la fase 2 de este encargo.
