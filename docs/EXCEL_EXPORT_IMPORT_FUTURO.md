# Fases futuras: exportación XLSX, reimportación híbrida y refresco global desde ZK

**Nada de este documento está implementado.** Es el registro de decisiones ya
tomadas para que la fase que las construya no tenga que re-derivarlas. Ninguna
debe mezclarse con la migración global CJ/CK/CL
([GLOBAL_CALCULATED_COLUMNS_MIGRATION.md](GLOBAL_CALCULATED_COLUMNS_MIGRATION.md)),
que se detiene en `READY_FOR_MANUAL_VALIDATION`.

---

## 1. Exportación XLSX desde búsqueda masiva

Dos acciones sobre el resultado de una búsqueda masiva: **Exportar
seleccionados** y **Exportar todos los encontrados**.

| Decisión | Valor |
|---|---|
| Formato | `.xlsx` (nunca `.xlsm`: el export no lleva VBA) |
| Límite inicial | **500 productos**, el mismo `MAX_BULK_SEARCH_ITEMS` que ya rige la búsqueda masiva |
| Hojas | `PRODUCTOS`, `INSTRUCCIONES`, `GTG_METADATA` |
| Columnas | las **90** reales, `A:CL`, en el orden exacto del libro |
| Modelo y SKU | como **texto**, siempre — nunca numérico (ceros iniciales, barras, guiones) |
| `CI:CL` | protegidas en la hoja: son **referencia**, no fuente |

### Regla de las columnas calculadas

Es la contraparte natural de la migración global: si CI:CL son valores
calculados por GTG.BIDATA, un archivo editado por una persona no puede ser su
fuente.

- **CI (`Nº ORDEN`)**: el valor existente se conserva; una fila nueva recibe un
  Nº ORDEN **calculado por el servidor**, nunca el que traiga el archivo.
- **CJ/CK/CL**: los valores importados se **ignoran o rechazan**; siempre se
  recalculan con `avance_service`, `vigente_service` y `ft_web_service`.
- Una celda vacía en el archivo importado significa **borrado**, no "sin
  cambio" — hay que decirlo explícitamente en la hoja `INSTRUCCIONES`.

### `GTG_METADATA`

Hoja para detectar un archivo obsoleto antes de reimportarlo: `operation_id`
del export, fecha, usuario, `source_hash` del XLSM y `zk_hash` en el momento de
exportar, versión de reglas y cantidad de productos. Si al reimportar el hash
del origen ya no coincide, el archivo describe un estado que ya no existe y el
sistema debe decirlo en vez de aplicarlo a ciegas.

### Reimportación

Nunca reemplaza el maestro directamente. Entra por el **Modo Híbrido** que ya
existe (`hybrid_service.classify_entry`: `NUEVO` / `EXISTENTE` / `CONFLICTIVO`
/ `DUPLICADO_EN_CARGA` / `INVALIDO`) y sale por el pipeline de guardado seguro
ya probado (preview inmutable → lock → respaldo → temporal → verificación →
reemplazo). **No se construye un segundo camino de escritura.**

---

## 2. Refresco global de VIGENTE / FT. WEB desde ZK

> No confundir con el módulo **ACTUALIZAR DATA** que ya existe
> ([ACTUALIZAR_DATA.md](ACTUALIZAR_DATA.md)): ese sincroniza los **9 campos
> descriptivos** (Sku, Descripción Corta, Marca, familias, L.NEGOCIO, ORDEN) y
> deja fuera, a propósito, AVANCE / VIGENTE / FT. WEB. Lo que falta es
> justamente esa otra mitad.

Una vez que CK es un **valor** y no un `VLOOKUP`, deja de actualizarse solo
cuando ZK cambia. Hace falta una operación explícita que:

1. detecte que `ZK_ORDENAMIENTO.xlsx` cambió (comparando su hash con el
   `zk_hash` de la última operación registrada);
2. cruce **todos** los Modelos contra `TOTAL_ZK`;
3. compare CK almacenado contra CK propuesto;
4. recalcule CL cuando el cambio de CK lo justifique — **respetando que
   `DESCONTINUADO` no fuerza `NO`**: CL solo depende de L.NEGOCIO y de CJ;
5. liste los **no encontrados** y los **ambiguos** sin inventarles un estado;
6. audite fila por fila y genere una operación global;
7. guarde por el pipeline seguro existente.

La mayor parte de la maquinaria ya está escrita y es reutilizable tal cual:
`global_calculated_columns_migration_service` ya hace (1)-(3), (5), (6) y la
escritura quirúrgica del rango. Lo que cambia es el disparador y el alcance
(solo las filas cuyo CK/CL difiere, no las 7.622). **No debe implementarse
copiando ese servicio**, sino parametrizándolo.

---

## 3. Eliminación final de hojas

Ya no aplica en el estado actual: el libro tiene **una sola hoja**
(`BD_PRODUCTOS`) desde el 2026-08-07
([MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md](MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md)).
Lo que queda pendiente de una limpieza futura, y que la migración CJ/CK/CL
**no toca**, es:

- los dos `xl/externalLinks/` (uno cachea ~18.000 filas de `TOTAL_ZK`), que tras
  la migración ya no alimentan ninguna fórmula del libro pero siguen presentes;
- `xl/printerSettings/`, `customXml/`, dibujos y gráficos, si se confirma que
  nada los usa.

Todo eso exige su propia auditoría y su propia validación manual. No se hace de
paso.
