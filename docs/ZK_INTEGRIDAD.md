# ZK_INTEGRIDAD.md — `CODIGO` como clave única en TOTAL_ZK

## 1. La regla

`CODIGO` es la **clave de negocio** con la que GTG.BIDATA determina VIGENTE: `vigente_service` indexa `TOTAL_ZK` por ese campo y resuelve el estado de cada producto buscando su Modelo. **Debe ser único.**

Cuando no lo es, el sistema **no elige**: `consultar_vigente` devuelve `AMBIGUO` para cualquier producto que use ese código, y esa ambigüedad bloquea su edición (decisión de la Etapa 4: VIGENTE debe quedar determinado para poder escribir). Es deliberado — resolver el conflicto en silencio, quedándose con una de las filas, produciría un dato comercial incorrecto sin que nadie se entere.

Detalle de la implementación (`vigente_service._load_zk`):

- El índice se construye con `if key not in index`, así que **la primera fila física gana** para el valor indexado.
- La comprobación de duplicados ocurre **antes** de consultar ese índice, así que la **clasificación es `AMBIGUO` sea cual sea el orden**.
- El campo `estado_original` que acompaña al resultado **sí** depende del orden físico. Es informativo y siempre viaja junto a `estado=AMBIGUO`, que ya advierte de que el dato no es concluyente. **Fragilidad conocida y documentada**, fijada por `test_estado_original_si_depende_del_orden_fisico`; cambiarla requiere diseño previo y no se ha hecho.

## 2. Estado detectado el 2026-08-19

El archivo ZK productivo fue reemplazado ese día y pasó de 18.013 filas sin duplicados (auditoría de la Etapa 1, respaldo del 2026-08-07) a **18.280 filas con 18.270 códigos únicos: 10 códigos duplicados, 20 filas afectadas**.

Los diez son:

`BGS-075-C-PC-G`, `BK-GS800Y-SP-001`, `J1L-50D-SP-M`, `J1L-50D-SP-OH`, `MD-200A-B`, `ZJ4113B-F-SC`, `ZJ4113B-S-LR`, `ZJ5132-S-RC`, `ZJQ4116B-F-SS`, `ZJQ5125-S-RC`.

Cada uno aparece **dos veces**. **Ninguna pareja es idéntica**: las diez difieren en `SKU`, y la mayoría también en `NOMBRE` y `SUB-FAMILIA`. Es decir, **son artículos distintos compartiendo una misma clave**, no una fila repetida. Coinciden en `CODIGO`, `MARCA`, `FAMILIA`, `MAQUINARIA`, `ORDEN` y —importante— en `ESTADO` (`VIGENTE` en las veinte filas), que es la única columna que la regla de VIGENTE utiliza.

**Hoy no afectan a ningún producto:** ninguno de esos diez códigos corresponde a un Modelo de BD_PRODUCTOS. Los 7.577 productos siguen resolviendo limpio (7.377 `VIGENTE` + 200 `DESCONTINUADO`, **0 `AMBIGUO`, 0 `NO_ENCONTRADO`**), sin doble conteo ni pérdida.

**Riesgo latente:** en cuanto se dé de alta un producto cuyo Modelo sea uno de esos diez códigos, ese producto quedará `AMBIGUO` y **su edición quedará bloqueada**.

**Corresponde al responsable del archivo ZK corregirlos.** GTG.BIDATA no los corrige, no los elimina, no los fusiona y no elige una fila: sólo los detecta y los reporta.

## 3. Dónde se comprueba cada cosa

Hasta el 2026-08-19 la suite unitaria contenía una prueba que exigía que el ZK **productivo** no tuviera duplicados. Esa prueba afirmaba un hecho de la Etapa 1 sobre un archivo mutable que mantiene otro equipo: al reemplazarse el ZK, la suite empezó a fallar por un cambio de datos ajeno, no por una regresión de código. Se separaron las dos responsabilidades:

| Qué se comprueba | Dónde | Cuándo |
|---|---|---|
| La **regla** (duplicado → `AMBIGUO`, sin elegir fila, sin depender del orden) | `backend/tests/test_vigente_service.py`, con fixtures controlados | En cada corrida de la suite |
| La **derivación de severidad** del diagnóstico | `backend/tests/test_zk_integrity_service.py`, con fixtures | En cada corrida de la suite |
| La **integridad del archivo real** | `scripts/diagnostico_zk.py` | Sólo cuando se invoca expresamente |

Ninguna prueba de la suite reproducible depende ya del contenido del ZK productivo.

## 4. El diagnóstico

```
python scripts/diagnostico_zk.py                 # resumen en consola
python scripts/diagnostico_zk.py --json          # salida estructurada
python scripts/diagnostico_zk.py --sin-productos # no abre BD_PRODUCTOS (más rápido)
python scripts/diagnostico_zk.py --informe reports/zk_integridad.json
```

Es de **solo lectura**: no modifica ningún Excel. El informe con `--informe` es local y queda ignorado por Git (`reports/` está excluido).

La severidad se **calcula** a partir de lo encontrado — no hay ningún caso codificado para un archivo concreto:

| Severidad | Salida | Condición |
|---|---:|---|
| `OK` | 0 | Sin duplicados |
| `ADVERTENCIA` | 1 | Duplicados **idénticos**, sin producto vinculado |
| `RIESGO` | 2 | Duplicados que describen **artículos distintos**, sin producto vinculado |
| `BLOQUEANTE` | 3 | Hay **productos reales afectados**, o alguna pareja discrepa en `ESTADO` |

`ESTADO` contradictorio es bloqueante aunque no haya productos: es la única columna que decide VIGENTE, y si discrepa la regla no puede resolver.

El resumen incluye códigos, filas y cantidades — **nunca nombres, descripciones ni otra información comercial**, fijado por `test_el_resumen_no_expone_datos_comerciales`.

Para la versión productiva analizada el 2026-08-19 (`sha256 7b69c2ca…`) el resultado es:

```
[RIESGO] 10 codigos duplicados, 20 filas afectadas,
         0 productos vinculados, 0 resultados AMBIGUO
```
