# EXTERNAL_AUDIT_LOG.md — Historial externo auxiliar (Etapa 5, 2026-08-04)

Documenta la base SQLite auxiliar (`data/bd_mejorada_meta.sqlite3`) que sucede a `LOG_GESTION`. **BD_PRODUCTOS (el Excel) sigue siendo la única fuente maestra de productos — esta base nunca la reemplaza**, solo registra el historial de operaciones de guardado seguro.

## 1. Motivación

`LOG_GESTION` (hoja del XLSM) valida `Accion` contra una lista fija (`AGREGADO, ACTUALIZADO`) y se consulta por `VLOOKUP`. La arquitectura objetivo final (`docs/ARQUITECTURA_PROPUESTA.md` sección 21) elimina esa hoja; su sucesor debe poder responder, para un Modelo/SKU dado, al menos lo mismo que hoy responde `LOG_GESTION`, más los campos ampliados que el encargo original de la Etapa 3 ya definía (usuario, valor anterior/nuevo, lote, resultado).

## 2. Motor y esquema

`sqlite3` de la librería estándar (sin ORM, sin dependencia nueva). Esquema completo en `backend/app/services/history_db.py` (`SCHEMA`). Seis tablas: `operations`, `operation_events`, `product_changes`, `previews`, `audit_errors`, `audit_warnings`. Índices sobre `operation_id` (en `operation_events`/`product_changes`) y sobre `modelo`/`sku` (en `product_changes`, para responder "historial de este producto" sin escanear toda la tabla).

## 3. `operations`

Una fila por operación de guardado (`operation_id`, PK). Campos: `batch_id`, `preview_id`, `usuario`, `modo` (EDIT/ADD/HYBRID), `inicio`/`fin`, `estado` (el último `OperationStatus` alcanzado), `source_path`, `source_hash_before`/`source_hash_after`, `zk_hash`, `backup_path`, `temp_path`, contadores (`cantidad_recibida`, `altas`, `actualizaciones`, `sin_cambios`, `bloqueados`, `celdas_modificadas`, `celdas_borradas`), `dry_run`/`write_enabled`/`replacement_performed`/`rollback_performed` (0/1), `error`.

## 4. `operation_events`

Una fila por transición de estado (sección 8 de `docs/SAFE_SAVE_PIPELINE.md`), con `timestamp` y `detalle` opcional (JSON). Permite reconstruir la línea de tiempo completa de cualquier operación, incluidas las que fallaron.

## 5. `product_changes`

Una fila por CELDA efectivamente cambiada (no por producto): `modelo`, `sku`, `n_orden`, `fila`, `columna` (letra), `encabezado`, `valor_anterior`/`valor_nuevo`, `tipo_cambio` (UPDATE/CLEAR, alineado con `CellChange.change_type`), `calculado` (0 para columnas de usuario; las calculadas CI:CL no se auditan celda por celda aquí porque no son cambios de "usuario" — su resultado final ya queda en `operations`/en el propio Excel), `timestamp`.

Consultable por Modelo (`history_db.get_changes_by_modelo`) — sucesor directo del `VLOOKUP` de `LOG_GESTION`, sin perder esa capacidad de trazabilidad (`docs/PLAN_PRUEBAS.md` sección 27, prueba de equivalencia de `LOG_GESTION`, todavía pendiente formalmente pero ya cubierta funcionalmente por esta consulta).

## 6. `previews`, `audit_errors`, `audit_warnings`

`previews`: ver `docs/SAFE_SAVE_PIPELINE.md` sección 5 (preview inmutable). `audit_errors`/`audit_warnings`: mensajes de error/advertencia de una operación (o de un preview, vía `preview_id` opcional), con `timestamp` — permite reconstruir por qué una operación específica terminó en `FAILED`/`VALIDATION_FAILED`/etc. sin tener que parsear `operations.error` (que solo guarda el último mensaje).

## 7. Política de privacidad y tamaño (sección 17 del encargo)

**Nunca se duplican las 90 columnas de un producto si solo cambiaron dos** — `product_changes` solo registra las celdas efectivamente distintas (ya filtradas por `change_detection_service` desde la Etapa 3: `SIN_CAMBIO` nunca genera una fila aquí). Límite razonable por texto individual: `HISTORY_TEXT_MAX_LENGTH` (4000 caracteres, configurable). Política de truncamiento (`history_db._truncate`): **nunca se trunca en silencio un texto razonable** — un valor de hasta 10× el límite configurado se guarda completo (`valor_*_truncado=0`); solo un texto absurdamente largo (>10× el límite) se recorta, y en ese caso se marca explícitamente `valor_*_truncado=1` y se anota la longitud original en el propio texto guardado. Ningún consumidor de esta tabla puede confundir un valor truncado con uno completo sin que el flag lo diga.

## 8. Concurrencia SQLite

`PRAGMA busy_timeout=5000` en cada conexión (`history_db.connect`) — tolera hasta 5s de espera si otra conexión tiene un lock de escritura, en vez de fallar de inmediato con `database is locked`. Dentro de una misma operación de guardado, `safe_save_service` reutiliza siempre la MISMA conexión (nunca abre una segunda sesión anidada sobre el mismo archivo — ver el bug real corregido, documentado en `docs/SAFE_SAVE_PIPELINE.md` sección 23). Para más de un administrador concurrente en el futuro, migrar a `PRAGMA journal_mode=WAL` resolvería el caso de raíz (lectores y escritores dejan de bloquearse mutuamente) — no implementado en esta etapa por no ser necesario todavía (un solo administrador confirmado).

## 9. Qué NO es esta base

- No es la fuente maestra de productos (eso sigue siendo `BD_PRODUCTOS` en el Excel).
- No almacena contraseñas ni credenciales.
- No se versiona en git (`data/*.sqlite3` en `.gitignore`, igual que `backups/`/`temp/`/`logs/`).
- No sustituye los respaldos binarios (`backups/`) — esos son la copia de recuperación real; esta base es el índice/historial consultable.

## 10. `reconciliations` / `reconciliation_tokens` (fase 2026-08-24)

Tablas nuevas, creadas con `CREATE TABLE IF NOT EXISTS` desde
`reconciliation_service.ensure_schema()` — no alteran ni borran ninguna tabla
anterior. Ver `docs/ADMINISTRATIVE_RECONCILIATION.md`.

`reconciliations`: una fila por conciliación administrativa resuelta.
`reconciliation_id`, `operation_id`, `detected_classification`,
`final_classification`, `action`, `evidence_hash`, `evidence_json`,
`source_hash`, `backup_hash`, `temp_hash`, `expected_hash`, `cells_verified`,
`unexpected_differences`, `administered_by`, `created_at`, `resolved_at`,
`reason`, `previous_status`, `final_status`, `contexto`.

`evidence_json` guarda el diagnóstico COMPLETO tal como se le mostró al
administrador cuando decidió, y `evidence_hash` lo sella. Eso es lo que
permite auditar después *sobre qué evidencia* se tomó la decisión, no solo
cuál fue.

Se eligieron **dos** tablas y no las tres del encargo
(`reconciliations` + `reconciliation_evidence` + `reconciliation_actions`)
porque la lista de campos pedida es un registro plano por conciliación:
partirlo exigiría tres inserciones y tres uniones para leer lo mismo, sin
ninguna consulta que lo aproveche. Separar la evidencia por campo es una
migración aditiva si algún día hace falta consultarla así.

`reconciliation_tokens`: `token_hash` (SHA-256 con el pepper de sesión, nunca
el token en claro), `operation_id`, `username`, `created_at`, `expires_at`,
`used_at`. Un solo uso, 5 minutos. **La contraseña del administrador no se
guarda, no se registra y no vuelve en ninguna respuesta** — solo se verifica
contra `users` y se descarta (prueba dedicada:
`test_reconciliation_service.py::test_la_contrasena_nunca_se_guarda`).

Qué NO se guarda aquí: contenido del Excel, contraseñas, tokens en claro, ni
una copia de los cambios que ya están en `product_changes`.

## 11. Campo `diagnostico` del detalle de operación (fase 2026-08-24)

`history_query_service.get_operation_detail()` añade un bloque `diagnostico`
traducido por `save_error_catalog` a partir del estado final. El campo
`errores` sigue existiendo con el texto crudo (rutas del servidor, mensajes
del sistema operativo) pero **la interfaz no lo renderiza**: ver
`docs/SMART_ERROR_HANDLING.md`.
