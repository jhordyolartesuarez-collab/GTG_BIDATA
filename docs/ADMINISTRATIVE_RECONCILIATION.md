# Conciliación administrativa

Fase 2026-08-24. Código: `backend/app/services/reconciliation_service.py`,
`backend/app/api/routes/reconciliation.py`,
`frontend/src/features/reconciliation/ReconciliationPage.tsx`.
Pruebas: `test_reconciliation_service.py`, `test_reconciliation_api.py`,
`ReconciliationPage.test.tsx`, `e2e/reconciliation.spec.ts`.

## Para qué existe

Cuando `os.replace()` falla sobre un recurso de red, **el estado real del
destino no se puede deducir de la excepción**: el servidor SMB pudo completar
el renombrado justo antes de perderse la confirmación. El pipeline marca esos
casos `UNCERTAIN_REQUIRES_RECONCILIATION` y bloquea los guardados siguientes
sobre ese mismo archivo hasta que alguien lo revise.

Antes de esta fase, resolverlo exigía abrir SQLite, calcular hashes a mano y
llamar a un endpoint. Ahora se hace desde `/administracion/conciliacion`, en
el celular, sin CMD ni acceso al servidor.

## El diagnóstico es de solo lectura

`diagnose()` no abre ningún archivo para escritura, no renombra, no restaura,
no consume previews y no cambia ningún estado. Es idempotente: repetirlo da lo
mismo salvo que el archivo real haya cambiado entre medias, que es justamente
lo que debe detectar. Por eso también se expone como `GET` — si el celular
pierde la conexión y el navegador reintenta, no pasa nada.

Evidencia que recoge:

| Fuente | Qué aporta |
|---|---|
| `operations` | hash previo, rutas de respaldo/temporal, banderas registradas |
| `product_changes` | qué celdas debía cambiar la operación |
| Archivo productivo | hash actual, tamaño, `mtime`, validez del paquete, **valor real de cada celda esperada** |
| Respaldo | hash y validez |
| Temporal | hash y validez (el resultado que se habría aplicado) |
| `*_DEFECTUOSO_*` | instantánea del destino tomada justo tras el fallo |
| ZK | ¿cambió desde la operación? |
| Precheck | ¿está abierto o bloqueado ahora mismo? |

**Ninguna bandera de SQLite decide por sí sola.** `replacement_performed=0`
solo significa "no se pudo confirmar", no "no ocurrió". El `WinError 5`
tampoco decide: ver [FILE_LOCK_PRECHECK.md](FILE_LOCK_PRECHECK.md).

### La instantánea `_DEFECTUOSO_` es la prueba más fuerte

`replace_service.rollback_from_backup()` copia el destino a
`<nombre>_DEFECTUOSO_<ts>.xlsm` **antes** de intentar restaurarlo. Ese archivo
es el estado del destino inmediatamente posterior al reemplazo fallido, y no
depende de nada que haya pasado después. Si su hash coincide con
`source_hash_before`, queda demostrado que `os.replace()` nunca tocó el
destino.

## Las cinco clasificaciones

Reglas ordenadas; la primera que se cumple decide. Cada rama exige evidencia
positiva — ninguna concluye por descarte.

| Clasificación | Se emite cuando | Acción |
|---|---|---|
| `APPLIED_AND_VERIFIED` | todas las celdas aplicadas **y** la fuente coincide byte a byte con el temporal validado | Conciliar como APLICADA |
| `APPLIED_WITH_POST_ERROR` | todas las celdas aplicadas, pero los bytes ya no coinciden con el temporal (falló una fase posterior) | Conciliar como APLICADA, **solo si** paquete válido, respaldo válido y cero diferencias inesperadas |
| `ROLLBACK_VERIFIED` | rollback ejecutado **y** la fuente coincide con el respaldo | Confirmar restauración |
| `NOT_APPLIED_SOURCE_INTACT` | ninguna celda aplicada **y** la fuente coincide con el estado previo o con el respaldo | Cerrar como NO aplicada |
| `INDETERMINATE` | contradicciones, evidencia incompleta, aplicación parcial, paquete inválido o fuente ilegible | **Ninguna** — permanece bloqueada |

`ROLLBACK_VERIFIED` se evalúa **antes** que `NOT_APPLIED_SOURCE_INTACT`: si el
rollback se ejecutó, lo que hay que confirmar es la restauración, no la
ausencia de cambios (que es su consecuencia).

### El caso "modificado por un tercero"

Situación real del 2026-08-24: la fuente **no** coincide con el estado previo
ni con el respaldo, pero **ninguna** celda de la operación está aplicada.
Alguien más escribió el archivo después del fallo — típicamente el propio
Excel al guardarlo.

No es indeterminado: se demuestra celda por celda. Se clasifica
`NOT_APPLIED_SOURCE_INTACT` con `source_modified_by_third_party = true` y un
riesgo explícito en pantalla. La confianza es `ALTA` si la instantánea
`_DEFECTUOSO_` confirma el estado previo, `MEDIA` si la prueba se apoya solo
en las celdas.

Deliberadamente **no** se creó una sexta clasificación: el matiz viaja en los
campos de evidencia, no en un estado nuevo que la interfaz y la tabla de
acciones tendrían que aprender.

## Lo que INDETERMINATE garantiza

`_ALLOWED_ACTIONS` no contiene `INDETERMINATE`. En consecuencia:

- La interfaz no dibuja ningún botón de acción.
- `resolve()` lo rechaza aunque alguien llame la API a mano.
- No existe ningún endpoint `force`, `ignorar`, `desbloquear` ni
  `marcar-completada` — hay una prueba que recorre el OpenAPI para comprobarlo.

Un `INDETERMINATE` solo se resuelve corrigiendo la realidad (recuperando la
evidencia que falta), nunca declarándolo resuelto.

## Resolver

`resolve()` es la **única** función que escribe, y solo en la base auxiliar.
Nunca escribe en ningún Excel, ni siquiera para restaurar: si hiciera falta
restaurar, eso no es una conciliación.

Requisitos, todos obligatorios:

1. Sesión de ADMINISTRADOR activa.
2. **Contraseña actual** verificada en el backend → token de un solo uso, 5
   minutos. La contraseña no se guarda, no se registra y no vuelve en la
   respuesta.
3. La palabra exacta **`CONCILIAR`**.
4. Un **motivo** de al menos 10 caracteres.
5. La acción debe corresponder a la clasificación.
6. La clasificación **vista en pantalla** debe seguir siendo la actual: se
   revalida el diagnóstico completo antes de resolver. Si el archivo cambió
   entre medias, se rechaza en vez de resolver sobre otra realidad.
7. Sin `blocking_reasons` pendientes.

El token se consume con un `UPDATE ... WHERE used_at IS NULL` cuyo `rowcount`
se comprueba: eso es la barrera atómica contra el doble clic y contra dos
administradores resolviendo a la vez.

### Efectos

- Fila en `reconciliations` con la evidencia completa en JSON y su hash.
- Operación sintética `RECONCILED` sobre la misma ruta — se reutiliza el
  mecanismo ya probado de `get_latest_reconciliation_marker` en vez de
  inventar un segundo camino de desbloqueo que pudiera divergir.
- **El preview anterior queda consumido**, se cierre como aplicada o como no
  aplicada. Nunca puede reutilizarse el mismo lote.
- Los guardados vuelven a estar disponibles, pero exigen **auditoría nueva**.

## Reintento seguro tras cerrar como NO aplicada

1. El usuario vuelve al producto o al workspace.
2. GTG.BIDATA genera un **preview nuevo** sobre el contenido actual.
3. Revalida Excel y ZK, recalcula los cambios y comprueba disponibilidad.
4. Muestra la auditoría y pide confirmación.
5. Ejecuta un commit **nuevo e independiente**.

No se reutiliza `operation_id`, ni el preview consumido, ni el lock antiguo,
ni el manifiesto, ni el temporal.

## Privacidad de rutas

Ningún modelo de `app/models/reconciliation.py` tiene un campo de ruta —
comprobado por prueba. El archivo se identifica por `alias` (su nombre) y los
hashes viajan recortados a 12 caracteres. Las rutas completas viven solo en
logs técnicos, `operations.source_path` y la configuración del servidor.

## Simplificaciones deliberadas

- **Dos tablas, no tres.** El encargo pedía `reconciliations`,
  `reconciliation_evidence` y `reconciliation_actions`, pero su lista de
  campos es un registro plano por conciliación: partirlo exigiría tres
  inserciones y tres uniones para leer lo mismo, sin ninguna consulta que lo
  aproveche. La evidencia va como JSON en `evidence_json`. Separarla es una
  migración aditiva si algún día hace falta consultarla por campo.
- **`unexpected_cells_found` mira solo las celdas declaradas.** Un barrido de
  las ~292.000 celdas del libro es otro problema (y otro coste); aquí
  "inesperado" significa "una celda prevista quedó en un valor que no es ni el
  anterior ni el esperado".
- **`diagnose()` no cachea.** Lee el libro entero por la red en cada llamada
  (algunos segundos). Es una acción administrativa puntual; si algún día se
  llamara en bucle, cachear por `(operation_id, hash+mtime)` lo resuelve sin
  tocar la lógica.

---

## Distinción con el bloqueo de mantenimiento (fase 2026-08-24, continuación)

El mismo día surgió un SEGUNDO tipo de bloqueo administrativo, deliberadamente
independiente de este: el **bloqueo de mantenimiento**
(`MAINTENANCE_LOCK`/`MAINTENANCE_RELEASED`), usado para el saneamiento de
`calcChain.xml` (ver `docs/CALCCHAIN_SANITIZATION.md`).

La diferencia no es de mecanismo -- es de **qué se sabe**:

| | Reconciliación | Mantenimiento |
|---|---|---|
| Estado del archivo | INCIERTO -- hay que investigarlo | CONOCIDO con exactitud -- se está corrigiendo |
| Se resuelve con | Diagnóstico determinista + una de 4 clasificaciones | Una operación administrativa con resultado esperado |
| Marcador | `UNCERTAIN_REQUIRES_RECONCILIATION` / `RECONCILED` | `MAINTENANCE_LOCK` / `MAINTENANCE_RELEASED` |
| Función que consulta | `check_pending_reconciliation` | `check_maintenance_lock` |

Usar el marcador de reconciliación para el mantenimiento habría fabricado una
"operación incierta" falsa: habría afirmado una duda sobre los datos que en
realidad no existía (el defecto de `calcChain` estaba perfectamente
diagnosticado antes de bloquear nada). Por eso son dos marcadores separados,
aunque comparten el mismo patrón de implementación (operación-marcador sobre
`source_path` + una consulta que filtra solo los dos estados de su propio par
-- ver `history_db.get_latest_maintenance_marker`, mismo criterio que
`get_latest_reconciliation_marker`).

`safe_save_service.execute` comprueba el bloqueo de mantenimiento ANTES que el
de reconciliación: es el candado más externo, y el que un administrador acaba
de echar a propósito.
