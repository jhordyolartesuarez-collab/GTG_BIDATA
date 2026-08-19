# Actualización selectiva de los dos Excel oficiales hacia la carpeta productiva

Sección 16 del encargo del 2026-08-07. Implementado en
`backend/app/services/source_publication_service.py`, con CLI
`scripts/publicar_fuentes_productivas.py` y envoltorio
`ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd`. Pruebas:
`backend/tests/test_source_publication_service.py` (10, todas sobre `tmp_path`).

## Qué resuelve

Responde a una sola pregunta: **¿qué hay que copiar del proyecto local hacia
`\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\`, y qué no?**

| Situación | Resultado |
|---|---|
| No cambió ninguno | `DATA ya se encuentra actualizada` — no se copia nada |
| Solo cambió `ZK_ORDENAMIENTO.xlsx` | Se publica solo ZK |
| Solo cambió el XLSM | Se publica solo el XLSM |
| Cambiaron los dos | Operación coordinada: locks en orden fijo → respaldo de ambos → publicar ZK → verificar → publicar XLSM → verificar → registrar |

**Nunca se sincroniza ningún archivo distinto de esos dos hacia la red**
(cubierto por una prueba explícita). El archivo LEGACY de la carpeta padre no
participa en ninguna rama de este flujo.

## La parte que NO es una copia ciega: divergencia administrada

Desde el primer commit productivo (2026-08-07 08:01–08:02), el XLSM de la red
**ya no es una copia del local**: GTG.BIDATA lo edita. Su hash es el resultado
de las operaciones `COMPLETED` del historial, no del archivo local, que quedó
congelado en el snapshot desde el que se incorporó.

Por eso «el local cambió» **no** implica «hay que copiarlo encima»: hacerlo
descartaría en silencio todo lo que la aplicación haya guardado.

El servicio distingue los dos casos consultando el historial externo
(`data/bd_mejorada_meta.sqlite3`):

- el hash productivo coincide con el `source_hash_after` de alguna operación
  `COMPLETED` con `replacement_performed=1` sobre esa misma ruta → el archivo
  contiene cambios **administrados por GTG.BIDATA** → estado
  `BLOQUEADO_DIVERGENCIA_ADMINISTRADA`, no se copia nada y se entrega la
  auditoría con el `operation_id` que lo explica;
- el hash productivo coincide con el local → son el mismo archivo, la
  publicación es una copia limpia y segura.

La **fusión** de un XLSM local nuevo del equipo SAFARI con los cambios ya
administrados en red **no se automatiza**: no existe una regla de negocio
confirmada para resolver ese conflicto, y este proyecto no inventa reglas. Es
una decisión explícita del usuario, pendiente (ver «Riesgo abierto»).

`ZK_ORDENAMIENTO.xlsx` no tiene esta ambigüedad: GTG.BIDATA solo lo **lee**
(fuente de VIGENTE y de ACTUALIZAR DATA), nunca lo escribe, así que el local
siempre es la autoridad y su publicación es inequívoca.

## Estado real medido el 2026-08-07 (modo análisis, sin escribir)

```
ZK_ORDENAMIENTO.xlsx              SIN_CAMBIO
  local      = 14233C2DC11558358F0EAE921319602B...
  productivo = 14233C2DC11558358F0EAE921319602B...   (byte a byte idénticos)

Información de datos técnicos.xlsm  BLOQUEADO_DIVERGENCIA_ADMINISTRADA
  local      = 8EF09F3F00730AD06E56A4A828EB528F...
  productivo = 7EBA1264F9A32E792AF8F2B320941777...
  operación GTG = 7b2869ef1b25454ebba99c93804f8213
```

Salida y código de retorno `2` (bloqueado). Comportamiento correcto: publicar
el local encima habría revertido las 8 celdas del primer commit productivo.

## Uso

```
ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd                              (solo analiza)
ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd --publicar --usuario NOMBRE  (publica)
```

Códigos de retorno: `0` = OK (análisis, o publicación completada, o nada que
hacer); `2` = BLOQUEADO, no se copió nada; otro = error.

## Garantías

- `plan()` es una comprobación pura: no crea respaldos, ni temporales, ni locks
  (prueba dedicada).
- `publish()` se niega por completo si **cualquier** archivo está bloqueado —
  nunca publica «lo que se pueda» dejando el resto a medias.
- Cada publicación: respaldo con timestamp verificado (`backup_service`) →
  copia a un temporal en el **mismo recurso SMB** que el destino → reemplazo
  atómico (`replace_service.atomic_replace`, con hash esperado del destino y
  del temporal) → verificación de que el hash publicado es exactamente el del
  origen local. Ningún servicio se reimplementa: se reutilizan los del pipeline
  de guardado seguro.
- Locks tomados **todos antes** de publicar cualquiera, y liberados siempre en
  `finally`.
- Si el archivo productivo no existe todavía, se bloquea
  (`BLOQUEADO_DESTINO_AUSENTE`) en vez de crearlo: una actualización no es una
  incorporación inicial.

## Riesgo abierto

No hay regla confirmada para fusionar un XLSM local nuevo con los cambios ya
administrados en la red. Mientras no exista, cualquier actualización del XLSM
local quedará bloqueada por diseño. Opciones a decidir por el usuario (ninguna
implementada): (a) declarar la red como única autoridad del XLSM y dejar de
publicar el local; (b) reincorporar explícitamente descartando lo administrado,
con respaldo previo; (c) definir una regla de fusión por columnas.
