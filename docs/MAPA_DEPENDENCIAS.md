# MAPA_DEPENDENCIAS.md

## Diagrama general

```mermaid
flowchart LR
    subgraph EXTERNO["Archivos externos"]
        ZK["ZK_ORDENAMIENTO.xlsx\n(hoja TOTAL_ZK)"]
        LP["LISTA DE PRECIOS 25-01-27.xlsx\n(vinculo roto, Downloads de otro equipo)"]
    end

    subgraph XLSM["Información de datos técnicos.xlsm"]
        BD["BD_PRODUCTOS\n(tabla 'data', maestra)"]
        H1["Hoja1\n(verificador manual de duplicados,\nno documentada por el usuario)"]
        FPK["FILTRO_PK\n(98 modelos, funcion incierta)"]
        LOG["LOG_GESTION\n(historial manual, 444 filas)"]
        AUX["AUX_DASHBOARD\n(189,475 formulas, espejo + calculos)"]
        RES["RESUMEN_DASH\n(agregaciones)"]
        DASH["DASHBOARD\n(6 graficos)"]
        COMP["COMPLETITUD\n(% por marca, rango fijo)"]
        INS["INSTRUCCIONES_DASH\n(texto de ayuda)"]
    end

    BD -- VLOOKUP VIGENTE --> ZK
    BD -. nombre definido Tabla1 .-> LP
    LOG -- VLOOKUP MODELO/SKU/DESC --> BD
    AUX -- espejo de columnas --> BD
    RES -- COUNTIF/COUNTIFS/SUM --> AUX
    COMP -- COUNTIF/COUNTIFS rango fijo --> AUX
    DASH -- referencias de celda --> RES
    DASH -- COUNTIFS por fecha/accion --> LOG
```

## Explicación detallada (el diagrama no reemplaza esta lectura)

### BD_PRODUCTOS → ZK_ORDENAMIENTO.xlsx (externo)
La columna CK (VIGENTE) de BD_PRODUCTOS depende en vivo, fila por fila, de un `VLOOKUP` contra la hoja `TOTAL_ZK` del archivo externo `ZK_ORDENAMIENTO.xlsx`. Es la única dependencia hacia un archivo distinto que **sigue activa y en uso**. Riesgo: si `ZK_ORDENAMIENTO.xlsx` no está accesible al abrir/recalcular el libro, la columna quedaría con el último valor cacheado (comportamiento normal de Excel con vínculos externos), no con un error visible inmediato — la app futura debe ser más estricta y bloquear la carga si no puede resolver VIGENTE, según regla confirmada por el usuario.

### BD_PRODUCTOS → LISTA DE PRECIOS 25-01-27.xlsx (externo, roto)
El nombre definido `Tabla1` apunta a `[1]Hoja1!$C$5:$E$48` en un archivo que ya no existe en esa ruta (era del equipo/usuario "COMPUTER", carpeta Descargas). No se detectó ninguna fórmula activa en BD_PRODUCTOS que use hoy este nombre definido para calcular algo visible — es un remanente. **No se tocó, según restricciones de esta etapa.**

### FILTRO_PK ↔ BD_PRODUCTOS (vía VBA)
Confirmado por inspección de código (`AUDITORIA_EXCEL.md` sección 3): las macros `FiltrarMasivo` (módulo de código de la propia hoja FILTRO_PK) y `FiltrarMasivoExacto` (módulo estándar `Módulo1`) leen `FILTRO_PK!A2:A...` como lista de Modelos y aplican `Range("A1").CurrentRegion.AdvancedFilter` sobre **BD_PRODUCTOS**, filtrándola in-place. Es una dependencia funcional (no de fórmula de celda) que **sí** se ejecuta hoy, a demanda del usuario vía macro. Ninguna otra hoja está referenciada desde VBA.

### LOG_GESTION → BD_PRODUCTOS
Las columnas SKU y DESCRIPCION de `LOG_GESTION` se calculan con `VLOOKUP(MODELO, data[], N, FALSE)` contra la tabla `data` de BD_PRODUCTOS. Esto significa que LOG_GESTION **ya depende de que BD_PRODUCTOS exista con esa estructura de tabla** — cualquier cambio de nombre de la tabla `data` o de la posición de sus columnas rompería estas fórmulas.

### AUX_DASHBOARD → BD_PRODUCTOS
Espejo directo campo a campo vía `=data[[#This Row],[Columna]]` para 9 columnas base (Modelo, Sku, Descripción, Marca, familias, L.NEGOCIO), más 16 columnas calculadas propias (Pendientes, Estado_Completitud, Nro_Faltantes, Faltante_Principal, Estado, FT.WEB, fechas, y 8 columnas "Falta X" desglosadas). Es la hoja con más fórmulas de todo el libro (189,475) y la dependencia más pesada de recalcular.

### RESUMEN_DASH → AUX_DASHBOARD
Agregaciones (`COUNTIF`, `COUNTIFS`, `SUM`) por marca, familia, subfamilia, línea de negocio y estado, todas apuntando a columnas completas (`AUX_DASHBOARD!$D:$D`, etc. — rango de columna abierto, sin límite de fila fijo en la mayoría de los casos, lo cual es más seguro que un rango fijo).

### COMPLETITUD → AUX_DASHBOARD
Igual que RESUMEN_DASH pero con **rango de fila fijo `$D$2:$D$7542`**, menor a las 7,580 filas reales de AUX_DASHBOARD — dependencia con riesgo de quedar desactualizada (detallado en `AUDITORIA_EXCEL.md` sección 14, hallazgo #3).

### DASHBOARD → RESUMEN_DASH y LOG_GESTION
La hoja `DASHBOARD` no calcula casi nada por sí misma: casi todas sus celdas son referencias directas a `RESUMEN_DASH` (p. ej. `=RESUMEN_DASH!B2`), más 2 fórmulas `COUNTIFS` que consultan `LOG_GESTION` filtrando por rango de fechas y por `Accion` (ACTUALIZADO/AGREGADO). Sus 6 gráficos leen series desde `RESUMEN_DASH`.

### FILTRO_PK y Hoja1 (sin dependencias de fórmula; FILTRO_PK sí depende de VBA)
Ninguna fórmula de celda en el resto del libro referencia `FILTRO_PK` ni `Hoja1`. **Confirmado por inspección VBA** (ya no pendiente): `FILTRO_PK` sí está referenciada, pero desde macro, no desde fórmula (ver más arriba). `Hoja1` no está referenciada ni desde fórmulas ni desde VBA.

### INSTRUCCIONES_DASH (sin dependencias)
Hoja de texto estático, sin fórmulas entrantes ni salientes detectadas.

## Riesgos al eliminar cada hoja (si se hiciera, en una etapa futura, no ahora)

| Hoja | Riesgo al eliminar |
|---|---|
| BD_PRODUCTOS | Crítico — es la fuente maestra; nunca se elimina. |
| Hoja1 | Bajo — confirmado que nada la referencia (ni fórmulas ni VBA). Falta decidir con el usuario si se conserva/migra/descarta. |
| FILTRO_PK | Medio — confirmado que es usada por las macros `FiltrarMasivo`/`FiltrarMasivoExacto`; eliminarla rompería esos dos botones de filtrado hasta que su función se migre a "Editar productos" en la app. |
| LOG_GESTION | Medio — se pierde el histórico de gestión si no se migra antes a la app. |
| AUX_DASHBOARD | Alto para el Excel actual — romper DASHBOARD, RESUMEN_DASH y COMPLETITUD de inmediato. Bajo para la app futura una vez migrada la lógica a Python. |
| RESUMEN_DASH | Alto — rompe DASHBOARD de inmediato. |
| DASHBOARD | Bajo — nada depende de ella; es la vista final. |
| INSTRUCCIONES_DASH | Nulo — sin dependencias detectadas. |
| COMPLETITUD | Bajo — nada depende de ella; es una vista final. |

## Orden recomendado de migración a la aplicación

1. **BD_PRODUCTOS** (lectura/escritura directa) — ya es la prioridad de esta primera etapa.
2. **VIGENTE / ZK_ORDENAMIENTO.xlsx** — servicio de lectura del archivo externo, porque BD_PRODUCTOS depende de él en vivo.
3. **AUX_DASHBOARD** (lógica de completitud/pendientes por producto) → reescribir como reglas de negocio en Python, es el bloque de lógica más grande y el que más se repetirá en validaciones y en el futuro dashboard.
4. **RESUMEN_DASH y COMPLETITUD** (agregaciones) → reescribir como consultas/agrupaciones sobre el resultado de (3), corrigiendo de paso el rango fijo obsoleto de COMPLETITUD.
5. **DASHBOARD** → nueva página principal de la interfaz, alimentada por (4).
6. **LOG_GESTION** → historial de modificaciones, ampliado con los campos que pide el usuario (usuario, valor anterior/nuevo, lote, resultado).
7. **INSTRUCCIONES_DASH** → sección de ayuda de la interfaz.
8. **FILTRO_PK / Hoja1** → decidir con el usuario si se conservan, se migran o se descartan, una vez confirmada su función real y su uso (o no) desde VBA.

## Nombres definidos y tablas estructuradas (resumen)

| Objeto | Tipo | Ubicación | Referencia |
|---|---|---|---|
| Tabla1 | Nombre definido | Libro (global) | `[1]Hoja1!$C$5:$E$48` (externo roto) |
| data | Tabla | BD_PRODUCTOS!A1:CL7572 | Tabla maestra |
| Tabla4 | Tabla | Hoja1!A1:B7580 | Verificador de duplicados |
| Tabla3 | Tabla | FILTRO_PK!A1:A99 | Lista de 98 modelos |
| tblLogGestion | Tabla | LOG_GESTION!A1:F444 | Historial manual |

(AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD y COMPLETITUD no usan tablas estructuradas — son rangos libres.)
