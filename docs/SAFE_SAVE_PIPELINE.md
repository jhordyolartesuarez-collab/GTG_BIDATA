# SAFE_SAVE_PIPELINE.md — Guardado seguro (Etapa 5, 2026-08-04)

Documenta el orquestador de guardado seguro implementado en la Etapa 5. **Ningún endpoint de este pipeline puede reemplazar `Información de datos técnicos.xlsm` todavía** — `WRITE_ENABLED=false` y `ALLOW_ORIGINAL_REPLACEMENT=false` por defecto, y ningún llamador real de esta etapa pasa lo contrario contra el archivo original.

## 1. Objetivo

Conectar en un único flujo auditable: preview inmutable → integridad → lock → respaldo → temporal → escritor XML quirúrgico (Etapa 4) → verificación exhaustiva → reemplazo atómico (solo si la configuración lo permite) → auditoría posterior externa (SQLite) → liberación de lock. Con recuperación ante fallo (rollback) y modo simulación (dry-run) sobre una copia aislada.

## 2. Precondiciones

- El escritor XML quirúrgico (Etapa 4) está aprobado y probado (`docs/XML_WRITER_PROTOTYPE.md`).
- `openpyxl.save()` y COM de Excel siguen prohibidos como mecanismo de escritura (`docs/ROUNDTRIP_XLSM.md`).
- Los hashes de ambos Excel deben coincidir con los esperados antes de iniciar cualquier operación (verificado al inicio de esta sesión).
- Existe un preview inmutable ya calculado (`POST /api/audit/preview-edit|add|hybrid`) antes de poder preparar o simular un guardado.

## 3. Diagrama del flujo

```mermaid
flowchart TB
    A[preview-edit/add/hybrid] -->|persiste preview inmutable| B[preview_service.create_preview]
    B --> C{/api/save/prepare}
    C -->|WRITE_ENABLED=false| D[REPLACE_DISABLED -- se detiene, no escribe]
    B --> E{/api/save/dry-run}
    E --> F[safe_save_service.execute]
    F --> G[validate_preview]
    G --> H[lock_service.acquire]
    H --> I[backup_service.create_backup]
    I --> J[temp_file_service + xlsm_xml_writer.write_plan]
    J --> K[temp_verification_service.verify_temp]
    K -->|allow_replace y WRITE_ENABLED| L[replace_service.atomic_replace]
    K -->|si no| M[REPLACE_DISABLED / READY_TO_REPLACE]
    L -->|post-validación OK| N[COMPLETED]
    L -->|falla| O[replace_service.rollback_from_backup -> ROLLED_BACK]
    F --> P[history_db: operations/operation_events/product_changes]
```

> **Nota (2026-08-27).** Este pipeline —el de todo reemplazo productivo real—
> sigue usando `xlsm_xml_writer.write_plan`, **sin cambios**. El escritor por
> lote `write_plan_batch` que se añadió en la fase 2026-08-27 lo usa
> exclusivamente el ensayo aislado de ACTUALIZAR DATA
> (`update_data_dryrun_service`), que escribe sobre una copia descartable y
> nunca llega a `os.replace()`. Un guardado normal toca una sola fila y cuesta
> ~1 s: no había nada que optimizar aquí, y cambiar el camino de escritura
> productivo sin necesidad sólo habría añadido riesgo. Ver
> `docs/UPDATE_DATA_BATCH_XML_WRITER.md`.


## 4. Estados de la operación

`PREVIEW_CREATED → PREVIEW_VALID | PREVIEW_EXPIRED | VALIDATION_FAILED → WAITING_FOR_LOCK → LOCK_ACQUIRED → [SOURCE_CHANGED/CONCURRENT_SOURCE_CHANGE] → BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN → TEMP_VERIFIED | TEMP_VERIFICATION_FAILED → READY_TO_REPLACE | REPLACE_DISABLED → REPLACED → POST_VALIDATION_PASSED → COMPLETED | ROLLED_BACK | FAILED`.

Cada transición se registra en memoria (`SafeSaveResult.transitions`) y en `operation_events` (SQLite). `COMPLETED` solo se alcanza si el reemplazo realmente ocurrió y la post-validación pasó — nunca se marca `COMPLETED` en dry-run ni cuando `WRITE_ENABLED=false`. Implementado en `backend/app/models/safe_save.py` (enum `OperationStatus`) y `backend/app/services/safe_save_service.py`.

## 5. Preview inmutable

`backend/app/services/preview_service.py`. Cada llamada a `/api/audit/preview-edit|add|hybrid` persiste automáticamente el resultado en la tabla `previews` (SQLite) con un `preview_id` (UUID4) nuevo, `payload_json` canónico + `payload_hash` (SHA-256), `source_hash`/`zk_hash` (los mismos que calculó `audit_service` para el manifiesto), `created_at`/`expires_at` (`PREVIEW_EXPIRE_MINUTES`, 30 por defecto) y `consumed` (0/1). El `preview_id` se devuelve en `metadata` de la respuesta HTTP — el cuerpo `data` (el `AuditPreviewResponse`) no cambia respecto a la Etapa 3.

Reglas de inmutabilidad: el payload se escribe una sola vez y nunca se actualiza (salvo el flag `consumed`); `validate_preview` revalida hash de origen/ZK/expiración/consumo cada vez que se usa; `consume_preview` es una operación SQL atómica (`UPDATE ... WHERE consumed=0`) que solo puede tener éxito una vez.

## 6. Control de integridad

`backend/app/services/integrity_service.py` (ya existente desde Etapa 2) + comprobaciones repetidas en `safe_save_service._assert_unchanged`, invocada: antes del respaldo, antes de crear el temporal, y antes del reemplazo. Si el hash SHA-256 del origen cambia entre dos puntos de control, la operación se aborta con `CONCURRENT_SOURCE_CHANGE` — nunca se reemplaza nada, y respaldo/temporal/manifiesto se conservan como evidencia.

## 7. Lock (bloqueo de concurrencia)

`backend/app/services/lock_service.py`. Un archivo de lock por recurso (`sha256(ruta resuelta)[:24].lock`), creado atómicamente con `os.open(..., O_CREAT | O_EXCL)` (atómico en Windows y POSIX). Contiene `operation_id`, `pid`, `hostname`, `user`, `source_path`, `source_hash`, `created_at`, `expiration`, `heartbeat`. Un lock activo (no expirado) rechaza cualquier segunda adquisición (`LockHeldError`). Un lock vencido (`LOCK_EXPIRE_SECONDS`, 300s por defecto) se reclama conservando evidencia (`<lock>.stale.<timestamp>.json`) — nunca se borra en silencio un lock ajeno activo. `release()` solo libera un lock si el `operation_id` coincide con el propio.

**ponytail documentado**: la detección de "obsoleto" es solo por TTL, no por verificar si el PID sigue vivo (`os.kill(pid, 0)` no es un test de vida fiable en Windows) — si se necesita en el futuro, añadir `psutil`.

## 8. Bloqueo de archivo (Windows)

`integrity_service.check_source_health` ya detecta si el archivo está abierto por otro proceso (intento de apertura `r+b`, sin escribir nada). El resultado (`bloqueado_por_otro_proceso`) está disponible para que un futuro endpoint de guardado real lo consulte antes de intentar el lock de aplicación — en esta etapa el pipeline nunca llega a tocar el XLSM original, así que esta comprobación adicional no se invoca todavía dentro de `execute()` (el lock de aplicación ya cubre la concurrencia entre operaciones de BD_MEJORADA).

## 9. `vigente_service` concurrente

Corregido en esta etapa (ver `docs/XML_WRITER_PROTOTYPE.md` sección 20 para el riesgo original). `backend/app/services/vigente_service.py` pasó de un único slot de caché global (`_cache: Optional[ZKCache]`) a un **diccionario indexado por la ruta resuelta del archivo ZK** (`_cache_by_path: dict[str, ZKCache]`), protegido por `threading.Lock`. Dos fuentes ZK distintas (la real y una fixture de prueba) ya no se pisan entre sí; `invalidate_cache(path=None)` invalida solo esa entrada sin afectar a las demás. `xlsm_xml_writer._consultar_vigente_aislado` se simplificó: ya no necesita "aislar y luego invalidar todo" tras cada consulta. Probado en `backend/tests/test_vigente_service_concurrency.py` (fuentes distintas sin contaminación, invalidación por ruta, invalidación por cambio de mtime/tamaño, 20 hilos concurrentes sobre la misma fuente).

## 10. Respaldo binario

`backend/app/services/backup_service.py` (ya diseñado en Etapa 3, sin cambios de lógica). Copia binaria exacta (`shutil.copy2`) verificada por SHA-256 + tamaño tras la copia; nombre `<stem>_backup_<YYYYMMDD_HHMMSS_microsegundos>.xlsm`; colisión resuelta con sufijo numérico; si el hash no coincide tras copiar, se lanza `BackupError` y no se continúa (no se crea temporal ni se reemplaza).

## 11. Archivo temporal

`backend/app/services/temp_file_service.py` (ya diseñado en Etapa 3). Nombre único con microsegundos, validación de extensión (`.xlsm`/`.xlsx`), resolución dentro del directorio permitido con protección explícita contra path traversal (`resolve_within_allowed_dir`), `ensure_no_overwrite` antes de escribir. `safe_save_service` siempre crea el temporal dentro de `settings.TEMP_DIR` (el mismo volumen que `BACKUP_DIR`/`EXCEL_PATH` en este despliegue local) y lo pasa como `output_path` del `XmlWritePlan`.

## 12. Escritor XML

Sin cambios respecto a la Etapa 4 (`backend/app/services/xlsm_xml_writer.py`) salvo la simplificación de `_consultar_vigente_aislado` (sección 9). `safe_save_service.build_plan_from_payload` reconstruye el `XmlWritePlan` (`CellChange`/`RowAppend`) a partir del preview inmutable persistido — nunca acepta datos nuevos del usuario en el momento de guardar.

## 13. Verificación del temporal

`backend/app/services/temp_verification_service.py`, nuevo en esta etapa. Antes de considerar el temporal apto:

- **A. Integridad ZIP**: firma `PK`, `ZipFile.testzip()`, entradas obligatorias presentes, sin duplicados.
- **B. Estructura**: 9 hojas (vigente en esta etapa), `BD_PRODUCTOS` presente, encabezados A:CL válidos vía `column_mapping.build_column_map` (valida las 31 parejas Campo/Valor), tabla `data` presente con su `ref`.
- **C. Componentes preservados**: comparación CRC32+tamaño (no byte a byte completo, por costo) de `vbaProject.bin`, `xl/drawings/*` (botón FILTRAR + gráficos), `customXml/*`, `xl/printerSettings/*`, `xl/externalLinks/*`, `sharedStrings.xml` — cualquier diferencia aquí es CRÍTICA, nunca advertencia.
- **D. Cambios esperados**: `WriteManifest` (filas/celdas actualizadas/agregadas/bloqueadas) + `verify_row_calculated_values` (confirma que CJ/CK/CL de una fila tocada quedaron con el valor de texto calculado, no con fórmula).
- **E. Lectura**: abre el temporal con `openpyxl` en las 2 combinaciones `data_only` (True/False) — ambas deben abrir sin excepción.

Si cualquier verificación crítica falla, el estado es `TEMP_VERIFICATION_FAILED`: nunca se reemplaza, el temporal y el respaldo se conservan como evidencia.

## 14. Reemplazo atómico

`backend/app/services/replace_service.py`, nuevo en esta etapa. `atomic_replace`: verifica hash del destino (aborta si cambió desde el último checkpoint), verifica hash del temporal, `fsync` best-effort, `os.replace()` (atómico en el mismo volumen tanto en Windows como en POSIX), verifica hash del nuevo destino. Nunca usa "borrar + copiar". **Deshabilitado para el XLSM original en esta etapa** — `safe_save_service.execute()` solo llega a esta función si `write_enabled and allow_replace and settings.ALLOW_ORIGINAL_REPLACEMENT and not dry_run`, y ningún llamador real de la Etapa 5 pasa esa combinación contra `settings.EXCEL_PATH`. Probado exhaustivamente solo contra fixtures (`backend/tests/test_replace_service.py`) y contra una copia aislada del XLSM real (`backend/tests/test_safe_save_service.py::test_execute_reemplazo_real_sobre_fixture_completa`).

## 15. Auditoría posterior (historial externo)

`backend/app/services/history_db.py`, SQLite (`sqlite3` estándar, sin ORM). Tablas `operations` (una fila por operación, con hashes antes/después, rutas de respaldo/temporal, contadores, `dry_run`/`write_enabled`/`replacement_performed`/`rollback_performed`), `operation_events` (cada transición de estado, con timestamp), `product_changes` (Modelo/SKU/Nº ORDEN/fila/columna/valor anterior/valor nuevo/tipo de cambio — nunca las 90 columnas completas de un producto sin cambios, sección 17), `previews`, `audit_errors`, `audit_warnings`. Base auxiliar: `data/bd_mejorada_meta.sqlite3` — **BD_PRODUCTOS (el Excel) sigue siendo la única fuente maestra de productos; esta base nunca la reemplaza.**

## 16. Rollback

`replace_service.rollback_from_backup`: solo procede si el respaldo verifica su hash esperado; conserva evidencia del archivo defectuoso (`<destino>_DEFECTUOSO_<timestamp>.xlsm`) antes de sobrescribirlo; copia (nunca mueve) el respaldo sobre el destino; verifica el hash final. `safe_save_service.execute()` intenta rollback siempre que `state["replacement_performed"]` sea verdadero y ocurra CUALQUIER fallo posterior (verificación posterior al reemplazo, o cualquier excepción no anticipada) — el criterio es "¿ya se tocó el destino?", no el tipo de excepción.

## 17. Recuperación ante fallos

Fallos inyectados y probados (`backend/tests/test_safe_save_service.py`): preview expirado (aborta antes del lock), lock ya tomado por otra operación (aborta sin crear respaldo), cambio externo del origen entre el respaldo y el temporal (`CONCURRENT_SOURCE_CHANGE`, respaldo conservado), verificación de temporal fallida (inyectada, impide el reemplazo), preview sin cambios aplicables (`VALIDATION_FAILED`, no `FAILED` genérico), y verificación posterior al reemplazo fallida sobre una copia aislada (`ROLLED_BACK`, contenido restaurado exactamente byte a byte). En ningún caso queda un `COMPLETED` falso.

## 18. Concurrencia

El lock de aplicación (sección 7) es el mecanismo principal. `vigente_service` (sección 9) ya no comparte estado entre fuentes concurrentes. SQLite (`history_db`) usa `PRAGMA busy_timeout=5000` para tolerar escrituras concurrentes de corta duración entre distintas operaciones; dentro de una misma operación, `safe_save_service` reutiliza siempre la MISMA conexión (nunca abre una segunda sesión anidada sobre el mismo archivo — error real encontrado y corregido durante esta etapa, ver sección 21).

## 19. Riesgo OneDrive / proceso externo

Ver el incidente documentado en `ESTADO_PROYECTO.md` (Etapa 4, sección H): el XLSM cambió de hash sin edición de datos, patrón compatible con una sincronización de OneDrive/Excel. El control de integridad repetido (sección 6) es la defensa: si algo externo toca el archivo durante una operación de BD_MEJORADA, se detecta y se aborta sin reemplazar. No se detienen procesos de OneDrive ni se cierra Excel automáticamente (instrucción explícita) — solo se bloquea el guardado y se informa.

## 20. Diferencias local/UNC

`os.replace()` es atómico dentro del mismo volumen; sobre una ruta UNC de producción (`\\192.168.2.30\...`) el comportamiento debe reverificarse cuando se autorice escribir ahí (no se ejecuta en esta etapa). El temporal debe crearse en el mismo volumen que el destino final para que el reemplazo siga siendo atómico — documentado como requisito, no verificado contra una ruta de red real todavía.

## 21. Dry-run

`POST /api/save/dry-run` (`backend/app/api/routes/save.py`): solo disponible con `APP_ENV` en `development`/`test`; opera exclusivamente sobre `settings.DRY_RUN_TARGET_PATH` (de configuración, nunca de la petición), refrescado como copia binaria exacta del XLSM real antes de cada corrida; rechaza explícitamente si el destino resuelto es el original, si es el archivo LEGACY protegido, o si cae bajo `PRODUCTION_ROOT`.

**El dry-run NO depende de `WRITE_ENABLED` (corregido el 2026-08-07).** Hasta esa fecha exigía `WRITE_ENABLED=false`, candado heredado de la Etapa 5, cuando la escritura real todavía no existía. Con el despliegue productivo `WRITE_ENABLED=true` pasó a ser el estado normal, y ese candado dejaba el dry-run inutilizable **justo cuando más se necesita**: para ensayar un cambio antes de confirmarlo. Su seguridad nunca vino de ese interruptor sino de: destino aislado obligatorio y verificado, destino ≠ `EXCEL_PATH`, destino ≠ `LEGACY_EXCEL_PATH`, destino fuera de `PRODUCTION_ROOT`, invocación siempre con `allow_replace=False`, preview inmutable válido, huellas de origen/ZK verificadas y sesión administrativa. El dry-run funciona igual con el interruptor en `true` o en `false`, y en ambos casos termina en `REPLACE_DISABLED`. Cubierto por las pruebas de regresión de `backend/tests/test_save_api.py` (dry-run con `WRITE_ENABLED` en ambos valores, destino = original / dentro de `PRODUCTION_ROOT` / = legacy, preview vencido, fuente modificada, sin sesión, y hash del Excel productivo intacto después). Ejercita el pipeline completo (lock → respaldo → temporal → escritor → verificación) y siempre termina en `REPLACE_DISABLED` (nunca reemplaza). Probado end-to-end contra el XLSM real (vía `DRY_RUN_TARGET_PATH`) en `backend/tests/test_save_api.py`.

## 22. Variables de configuración nuevas

`WRITE_ENABLED` (false), `ALLOW_ORIGINAL_REPLACEMENT` (false), `DRY_RUN` (true), `DRY_RUN_TARGET_PATH`, `PRODUCTION_ROOT`, `META_DB_PATH`, `LOCK_DIR`, `DATA_DIR`, `PREVIEW_EXPIRE_MINUTES` (30), `LOCK_EXPIRE_SECONDS` (300), `LOCK_HEARTBEAT_SECONDS` (30), `BACKUP_RETENTION_COUNT`/`BACKUP_RETENTION_DAYS`/`TEMP_RETENTION_HOURS`/`FAILED_ARTIFACT_RETENTION_DAYS`, `HISTORY_TEXT_MAX_LENGTH` (4000). Todas con default seguro en `backend/app/core/config.py`; documentadas en `.env.example`.

## 23. Casos de fallo cubiertos (resumen)

Ver sección 17. Adicionalmente: bug real encontrado y corregido durante esta etapa — `preview_service.consume()` abría su propia sesión SQLite mientras `safe_save_service.execute()` ya tenía una transacción abierta sobre el mismo archivo, produciendo `database is locked` (una excepción real, no simulada) que el manejador de errores interpretaba como fallo del sistema y disparaba un rollback innecesario tras un `COMPLETED` que debía ocurrir. Corregido reutilizando la conexión ya abierta (`history_db.consume_preview(conn, ...)` en vez de `preview_service.consume(settings, ...)`), más `PRAGMA busy_timeout=5000` como defensa adicional. Otro bug real: el manejo original separaba `_Abort` (fallos deliberados, sin rollback) de excepciones genéricas (con rollback) — una falla de verificación posterior al reemplazo (deliberada, vía `_Abort`) NO disparaba rollback, dejando el destino corrupto sin restaurar. Corregido unificando ambos manejadores: el criterio correcto para decidir si hace falta rollback es si el reemplazo YA OCURRIÓ, no el tipo de excepción.

## 24. Condiciones para habilitar escritura real

Ninguna de estas condiciones se cumple todavía; son requisito antes de poner `WRITE_ENABLED=true`/`ALLOW_ORIGINAL_REPLACEMENT=true` contra `Información de datos técnicos.xlsm`:

1. Autenticación real de administrador conectada a `POST /api/save/commit` (hoy el contrato existe pero el endpoint siempre responde `503 WRITE_DISABLED`).
2. Decisión y prueba de la estrategia de concurrencia para más de un usuario simultáneo en producción (el lock de archivo ya cubre el caso de un solo administrador con varias pestañas/solicitudes).
3. Plan y prueba de la migración global de CJ:CL para las ~7,571 filas no tocadas (etapa independiente, ver `docs/ARQUITECTURA_PROPUESTA.md` sección 11.3) — no bloqueante para filas individuales, pero si se habilita escritura real conviene decidir el orden.
4. Confirmar si `BD_MEJORADA` está bajo sincronización de OneDrive y, si es así, excluirla mientras dure el desarrollo (riesgo documentado en `ESTADO_PROYECTO.md` sección H).
5. Prueba de reemplazo atómico y rollback sobre la ruta UNC de producción real (sección 20) — hoy solo probado en local.
6. Autorización explícita del usuario para la primera escritura real, según `CLAUDE.md` ("Prohibición de modificar el Excel oficial sin autorización").

---

# Fase 2026-08-24 — Precheck de disponibilidad y conciliación desde la interfaz

## Cambio en el pipeline

`safe_save_service.execute()` incorpora **tres** comprobaciones de
disponibilidad no destructivas, todas ellas antes de crear nada:

```
PREVIEW_VALID
  → [precheck 1/3: antes de iniciar el guardado]
WAITING_FOR_LOCK → LOCK_ACQUIRED
  → [precheck 2/3: antes del respaldo]
BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN → TEMP_VERIFIED → READY_TO_REPLACE
  → [precheck 3/3: antes del reemplazo]
REPLACED → POST_VALIDATION_PASSED → COMPLETED
```

Si alguna falla, la operación termina en el estado nuevo **`FILE_IN_USE`**.
Como el aborto ocurre antes de que exista `backup_result`, el manejador de
excepciones no intenta rollback y **no queda nada que reconciliar**: sin
preview consumido, sin respaldo, sin temporal, sin lock persistente.

Los prechecks solo se aplican a un reemplazo real (`dry_run=False` y
`allow_replace=True`): el destino del dry-run es una copia aislada del
servidor que nadie tiene abierta.

Detalle de la comprobación y por qué `WinError 5` no significaba lo que
parecía: `docs/FILE_LOCK_PRECHECK.md`.

## Endpoint nuevo: `POST /api/save/check-availability`

Solo lectura. Recalcula disponibilidad y, si se le pasa un `preview_id`,
además: si la fuente cambió respecto del hash que registró el preview, y si el
preview sigue vigente. **No crea operaciones, no toma el lock, no consume el
preview y no reanuda el guardado.**

## Endpoint retirado: `POST /api/save/reconciliar`

Sustituido por `/api/admin/reconciliation/{operation_id}/resolve`.

Aquel endpoint desbloqueaba los guardados con una sola llamada: sin
diagnóstico, sin verificar la contraseña, sin token de un solo uso, sin
confirmación escrita, sin comprobar la clasificación y firmando el historial
con el nombre que viniera en el CUERPO de la petición. Mientras existiera,
todas las barreras nuevas eran opcionales — bastaba no usar la pantalla que
las aplica.

`safe_save_service.mark_reconciled()` **sigue existiendo** como función de
servicio para scripts locales que corren en el servidor (donde el operador ya
tiene acceso físico). Lo que se retira es su exposición por HTTP.

## Estado `UNCERTAIN_REQUIRES_RECONCILIATION`

Sin cambios en cómo se produce. Lo que cambia es cómo se sale de él: ya no
hace falta SQLite ni CMD — ver `docs/ADMINISTRATIVE_RECONCILIATION.md` y
`docs/RECONCILIATION_USER_GUIDE.md`.

El bloqueo de commits nuevos sigue apoyándose en
`get_latest_reconciliation_marker`, y la resolución sigue escribiendo una
operación sintética `RECONCILED` sobre la misma ruta — se reutiliza el
mecanismo ya probado en vez de abrir un segundo camino de desbloqueo que
pudiera divergir de él.

## Invalidación del preview al conciliar

Resolver una operación consume su preview **siempre**, se cierre como aplicada
o como no aplicada. Un lote ya intentado nunca se reaplica a ciegas: el
reintento exige una auditoría nueva calculada sobre el contenido actual del
archivo.

---

# Fase 2026-08-24 (continuación) — Saneamiento de calcChain y bloqueo de mantenimiento

## Nuevo componente en la verificación del temporal

`temp_verification_service.verify_temp` incorpora un paso F: audita
`calc_chain.audit(temp_path)`. Si la cadena de cálculo del temporal resultara
inconsistente (una entrada apuntando a una celda sin fórmula), el resultado es
`TEMP_VERIFICATION_FAILED` -- nunca se reemplaza el destino con un temporal
cuya cadena de cálculo quedaría obsoleta. Ver `docs/CALCCHAIN_SANITIZATION.md`.

## Política del escritor sobre `calcChain.xml`

`xlsm_xml_writer.write_plan` elimina `xl/calcChain.xml` (si existe en el
origen) en **toda** operación, no solo al agregar filas -- corrección de un
defecto real (`docs/CALCCHAIN_INCIDENT_20260824.md`) donde un `EDIT` dejaba la
cadena intacta mientras las fórmulas de CJ/CK/CL desaparecían debajo.

## Segundo candado: bloqueo de mantenimiento

Independiente del bloqueo por reconciliación. `safe_save_service.execute`
comprueba `check_maintenance_lock` ANTES que `check_pending_reconciliation` y
aborta con el estado nuevo `BLOCKED_FOR_MAINTENANCE` sin crear ningún
artefacto (ni preview consumido, ni respaldo, ni temporal). No toca
`WRITE_ENABLED` ni `ALLOW_ORIGINAL_REPLACEMENT`. Detalle completo:
`docs/CALCCHAIN_SANITIZATION.md`.

## Operación administrativa `CALCCHAIN_SANITIZATION`

Pipeline propio (`calcchain_sanitization_service.run`), registrado por
separado de EDIT/ADD/HYBRID: backup verificado, precheck triple, saneamiento
quirúrgico vía `xlsx_package.build_package_with_replacements` (nunca
`openpyxl.save()`), verificación exhaustiva de que solo cambiaron
`xl/calcChain.xml` + su relación + su Content-Type, reemplazo atómico,
verificación posterior y rollback automático si algo falla. Aplicada al
archivo productivo el 2026-08-24: ver `docs/CALCCHAIN_INCIDENT_20260824.md`
para el resultado completo con hashes.

---

## Migración global CJ/CK/CL: por qué NO usa este pipeline (2026-08-24)

La migración global (`docs/GLOBAL_CALCULATED_COLUMNS_MIGRATION.md`) es una
**operación administrativa global**, no un lote de 7.622 ediciones. Pasarla por
`safe_save_service` fila a fila habría producido 7.622 previews, 7.622
respaldos, 7.622 operaciones en el historial y 7.622 estados parciales
posibles: una sola de ellas fallando dejaría el archivo a medio migrar, que es
justo el estado que este pipeline existe para evitar.

En su lugar hace **una sola pasada atómica con granularidad de auditoría por
fila y por celda**: una auditoría, un plan, un temporal, una verificación, un
resultado. Si algo falla, no se publica nada.

Lo que **sí** reutiliza sin duplicar:

| Pieza | Uso |
|---|---|
| `file_availability_service.check_availability` | Precheck antes de copiar; misma sonda `O_RDWR`, mismos estados. |
| `integrity_service.compute_sha256` | Hash de origen, ZK, copia base y candidata. |
| `temp_verification_service.verify_temp` | Paquete, componentes protegidos, hojas, tabla, `data_only`, `calcChain`. |
| `xlsx_package.build_package_with_replacements` | Ensamblado con preservación binaria y coherencia OPC. |
| `worksheet_xml.build_value_cell_xml` | Construcción de cada celda de valor, idéntica a la del escritor de una fila. |
| `calc_chain.audit` | Confirmación de coherencia de la cadena antes de entregar. |
| `history_db` | Operación y eventos, en las mismas tablas. |
| `safe_save_service.check_pending_reconciliation` / `check_maintenance_lock` | Los dos candados del proyecto, consultados antes de generar la copia. |

**Los candados no bloquean la auditoría**, solo la generación de la copia:
diagnosticar durante un incidente es precisamente lo que hace falta. Es el
mismo criterio que ya aplica el Centro de conciliación (`diagnose()` siempre se
puede ejecutar; `resolve()` no).

**Esta fase no llega al reemplazo.** Termina en `READY_FOR_MANUAL_VALIDATION` y
no existe código que la haga avanzar: ningún endpoint, ningún script, ninguna
bandera. Cuando la fase 2 se autorice, el reemplazo debe entrar por **este**
pipeline (lock → respaldo → `os.replace` → verificación posterior → rollback si
corresponde), no por un segundo camino de escritura.
