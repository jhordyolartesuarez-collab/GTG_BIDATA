# Runbook del primer despliegue productivo de GTG.BIDATA

> ## ESTADO: EJECUTADO el 2026-08-07
>
> **Hora efectiva del corte: 2026-08-07T06:55:18-05:00.**
>
> El despliegue descrito en este runbook **ya se ejecutó**, junto con la función
> ACTUALIZAR DATA. Lo realmente hecho, con sus cifras, hallazgos y los tres defectos
> reales encontrados al activar producción, está en **`docs/ACTUALIZAR_DATA.md`
> sección 14** y en `CLAUDE.md` sección "ACTUALIZAR DATA + primer despliegue productivo".
>
> Resumen del estado resultante:
>
> - Los dos archivos oficiales viven en `\\192.168.2.30\Productos SAFARI -
>   Informacion\BD_MEJORADA\`; el `.env` real apunta ahí con
>   `ENFORCE_PRODUCTION_PATH_GUARD=true`.
> - `WRITE_ENABLED=true` y `ALLOW_ORIGINAL_REPLACEMENT=true`: el guardado real está
>   **habilitado**. Poner cualquiera de los dos en `false` vuelve a bloquear toda
>   escritura (el endpoint responde 503 sin tocar nada) — es la palanca de emergencia.
> - Primer commit real ejecutado y verificado: 3 productos, 8 celdas, solo formato de
>   código. Hash `8EF09F3F…B2E10` → `7EBA1264…694B1D`.
> - El legacy de la carpeta padre sigue intacto y rechazado por la barrera de rutas.
>
> Este documento se conserva como referencia del procedimiento y para futuras
> reincorporaciones o despliegues equivalentes. **Las etapas siguen requiriendo
> autorización explícita cada vez que se repitan.**

Procedimiento exacto y secuencial para una sesión **con autorización explícita del
usuario para cada paso de escritura**, que incorpore el nuevo Excel productivo dentro de
`\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\` y ejecute la primera
modificación real controlada.

**Este documento describe un procedimiento. No autoriza su ejecución por sí
mismo.** Cada etapa marcada "requiere autorización" debe confirmarse con el
usuario antes de ejecutarse, incluso si una sesión anterior ya ejecutó la
etapa previa.

## Decisiones ya definitivas (2026-08-06, no deben volver a preguntarse)

- **Ubicación productiva del nuevo Excel**: `\\192.168.2.30\Productos SAFARI
  - Informacion\BD_MEJORADA\Información de datos técnicos.xlsm`.
- **Archivo legacy protegido, permanentemente**: `\\192.168.2.30\Productos
  SAFARI - Informacion\Información de datos técnicos.xlsm` (sin
  `BD_MEJORADA\`) -- nunca se modifica, mueve, renombra, elimina ni se usa
  como origen/destino de ninguna operación de GTG.BIDATA. Es el archivo real
  que el equipo SAFARI usa activamente (confirmado modificado
  `2026-08-05 18:00:35` durante la fase de prueba SMB).
- **Aplicación, backend, frontend, entorno virtual, SQLite, logs,
  configuración**: permanecen SIEMPRE locales en
  `C:\Users\Intel\Documents\BD_MEJORADA`. Nunca se traslada el proyecto a la
  red.
- **Acceso remoto**: Tailscale Funnel es la solución definitiva. Cloudflare
  descartado.
- **`BD_MEJORADA` (la carpeta de red) ya existe**, vacía, creada durante la
  fase de prueba SMB (2026-08-06).

## Herramientas ya construidas para este runbook (fase de endurecimiento, 2026-08-06)

- `backend/app/services/production_path_guard.py` -- barrera centralizada
  que rechaza el archivo legacy y exige que el EXCEL_PATH oficial viva
  dentro de `PRODUCTION_ROOT` cuando `ENFORCE_PRODUCTION_PATH_GUARD=true`.
  **Corrección 2 (2026-08-06/07, ver `CLAUDE.md`):** con el interruptor
  activo, ahora es fallo cerrado -- exige además `LEGACY_EXCEL_PATH`
  configurado, `PRODUCTION_ROOT` configurado, `EXCEL_PATH` distinto del
  archivo local, nombre exactamente `"Información de datos técnicos.xlsm"`,
  y el archivo ya incorporado (existente), cada uno con una causa propia en
  el mensaje de error (`CAUSA: ...`) -- nunca cae silenciosamente al
  `EXCEL_PATH` local si algo falta.
- `backend/app/services/production_readiness_service.py` /
  `GET /api/status/production-readiness` / `scripts/production_readiness_check.py`
  / `PREPARAR_GTG_BIDATA_PRODUCCION.cmd` -- precheck de solo lectura con 4
  niveles (`LISTO_PARA_SOLO_LECTURA`/`LISTO_PARA_DRY_RUN`/
  `LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO`/`BLOQUEADO`).
  **Corrección 1:** el reporte ahora declara explícitamente un campo
  `entorno` (`LOCAL_DESARROLLO`/`PRODUCCION_SIN_ARCHIVO_INCORPORADO`/
  `PRODUCCION_CON_ARCHIVO_INCORPORADO`) y un check informativo "Archivo
  productivo incorporado en PRODUCTION_ROOT" -- para nunca confundir un
  `LISTO_PARA_DRY_RUN` calculado sobre el archivo local con uno calculado
  sobre el productivo. **Corrección 3:** por defecto ya NO crea/borra
  archivos de diagnóstico en `BACKUP_DIR`/`LOCK_DIR`/`TEMP_DIR` -- marca
  `PERMISO_DE_ESCRITURA_NO_VERIFICADO` (no crítico) salvo que se active
  explícitamente `PRECHECK_ALLOW_WRITE_PROBE=true`.
- `safe_save_service.check_pending_reconciliation`/`mark_reconciled` --
  bloquea nuevos commits sobre un `EXCEL_PATH` que quedó en
  `UNCERTAIN_REQUIRES_RECONCILIATION` hasta reconciliación administrativa
  explícita.

---

## Etapa A: respaldo previo (requiere solo lectura del original local -- sin autorización especial, ya cubierto por las reglas permanentes del proyecto)

1. Calcular y registrar el hash SHA-256 del XLSM **local** actual
   (`Información de datos técnicos.xlsm` en `C:\Users\Intel\Documents\BD_MEJORADA`)
   -- este es el origen autorizado de la copia, NUNCA el legacy de red.
2. Crear un respaldo con timestamp de ese archivo local (mismo mecanismo que
   `backup_service.create_backup`, o una copia manual verificada por hash si
   se hace fuera del pipeline).
3. Verificar el respaldo: hash del respaldo == hash del original.
4. Registrar evidencia de que el archivo **legacy** de red permanece
   intacto: solo metadatos (nombre/tamaño/fecha de modificación) -- nunca
   abrirlo ni calcular su hash completo si eso implica una lectura innecesaria
   de un archivo en uso activo real.

## Etapa B: incorporación del nuevo archivo (**requiere autorización explícita** -- primera escritura real sobre la carpeta de red)

1. Copiar el XLSM **local** autorizado (nunca el legacy) hacia
   `\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\Información de
   datos técnicos.xlsm`.
2. Verificar inmediatamente sobre la copia de red: tamaño, SHA-256 (contra
   el local, deben coincidir exactamente), ZIP válido, `xl/vbaProject.bin`
   presente, 9 hojas en el mismo orden, tabla `data` detectada, encabezados
   compatibles, cantidad de productos (7,571 al momento de escribir este
   documento -- puede haber cambiado, verificar contra el valor real del
   origen usado).
3. Ejecutar `PREPARAR_GTG_BIDATA_PRODUCCION.cmd` (o
   `scripts/production_readiness_check.py`) apuntando temporalmente
   `EXCEL_PATH` (en un `.env` de PRUEBA, nunca el real todavía) al archivo
   recién copiado, para confirmar el precheck completo antes de tocar la
   configuración real.

## Etapa C: configuración (**requiere autorización explícita** -- modifica el `.env` real)

Variables a establecer en el `.env` real (nunca en `.env.example` con
valores reales):

- `EXCEL_PATH` -> el nuevo archivo dentro de `BD_MEJORADA` (ruta UNC
  completa).
- `ZK_PATH` -> debe definirse explícitamente (confirmar si sigue siendo el
  archivo local actual o si se decide moverlo -- **no asumir**, es una
  decisión aparte).
- `PRODUCTION_ROOT` -> ya está configurado (`BD_MEJORADA`), confirmar que
  sigue apuntando a la carpeta correcta.
- `LEGACY_EXCEL_PATH` -> el archivo legacy de red (ruta UNC completa), para
  que `production_path_guard` lo rechace activamente.
- `ENFORCE_PRODUCTION_PATH_GUARD=true` -- activa la barrera "EXCEL_PATH debe
  vivir dentro de PRODUCTION_ROOT". **Solo activar cuando `EXCEL_PATH` ya
  apunte de verdad al archivo nuevo** -- activarlo antes bloquearía la
  aplicación (ver hallazgo documentado en `CLAUDE.md`, fase de endurecimiento
  SMB). Desde la revisión correctiva de 2026-08-06/07, con este interruptor
  activo `LEGACY_EXCEL_PATH` deja de ser opcional -- si falta, el precheck
  bloquea con causa `LEGACY_EXCEL_PATH_NO_CONFIGURADO` en vez de arrancar sin
  esa protección.
- `TEMP_DIR` -> debe garantizar reemplazo atómico: mismo recurso SMB que
  `EXCEL_PATH` (confirmado empíricamente viable en la fase de prueba SMB,
  `os.replace()` funciona correctamente sobre este recurso dentro del mismo
  directorio).
- `BACKUP_DIR` -> puede permanecer local (los backups son copias, no
  renombrados -- sin requisito de atomicidad; más rápido y no depende de la
  red para la integridad del respaldo).
- `WRITE_ENABLED` y `ALLOW_ORIGINAL_REPLACEMENT` -> **permanecen en `false`**
  en esta etapa. Se activan (siempre solo en la Etapa F, nunca antes) con
  autorización aparte.

Tras cualquier cambio de configuración: reiniciar el backend (los procesos
en ejecución no releen `.env` en caliente) y ejecutar
`PREPARAR_GTG_BIDATA_PRODUCCION.cmd` de nuevo para confirmar
`LISTO_PARA_DRY_RUN` (nunca `BLOQUEADO`).

## Etapa D: validación de solo lectura (sin autorización especial -- no escribe nada)

1. Iniciar GTG.BIDATA localmente (`INICIAR_BD_MEJORADA_PRODUCCION.cmd`).
2. Validar: login, dashboard (con datos del archivo NUEVO), búsqueda, ficha
   técnica, historial.
3. Si se desea validar acceso remoto: iniciar Tailscale Funnel
   (`INICIAR_GTG_BIDATA_REMOTO.cmd`), repetir la validación contra la URL
   pública, y **cerrar Funnel al terminar**
   (`DETENER_GTG_BIDATA_REMOTO.cmd`) -- nunca dejarlo activo entre sesiones.

## Etapa E: dry-run (sin autorización especial -- nunca reemplaza nada, ya es el comportamiento por defecto con `WRITE_ENABLED=false`)

1. Seleccionar un producto real de bajo riesgo.
2. Generar preview + auditoría previa.
3. Ejecutar dry-run (`POST /api/save/dry-run`, sobre `DRY_RUN_TARGET_PATH`,
   una copia aislada -- nunca el archivo nuevo real).
4. Verificar backup/temporal/reporte generados, y que el archivo nuevo real
   sigue con el hash sin cambios.

## Etapa F: primer commit autorizado (**requiere autorización explícita, independiente de todas las anteriores**)

Documentar antes de ejecutar:

- Producto de bajo riesgo (recomendado: Modelo `241208`, ya usado como
  referencia en toda la fase de pruebas -- SKU `10006`, AMOLADORA ANGULAR
  LACELA/MAQUINARIA).
- Campo editable de bajo riesgo (recomendado: `Observaciones`, mismo patrón
  ya validado en las fases de prueba local y SMB).
- Valor anterior (registrar íntegro).
- Cambio propuesto (valor de prueba claramente identificable).

Ejecutar: auditoría previa -> **activar `WRITE_ENABLED=true` y
`ALLOW_ORIGINAL_REPLACEMENT=true` en el `.env` real** (única vez que esta
fase lo permite, y solo tras la autorización) -> commit real -> verificación
en XML (solo `xl/worksheets/sheet1.xml` debe cambiar, VBA/gráficos/vínculos
idénticos) -> confirmar historial registrado -> inspección manual del
archivo -> **desactivar `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` de
vuelta a `false` inmediatamente después**, salvo que el usuario autorice
explícitamente dejarlos activos para operación continua.

## Etapa G: rollback (si algo falla en la Etapa F)

1. Criterio para restaurar: cualquier discrepancia entre el resultado
   esperado y lo observado (hash inesperado, contenido incorrecto, estado
   `UNCERTAIN_REQUIRES_RECONCILIATION`).
2. Procedimiento: `replace_service.rollback_from_backup` sobre el backup
   generado en la Etapa F (nunca un backup de otra sesión).
3. Comparar hashes: restaurado == backup == estado anterior al commit.
4. Si el estado quedó `UNCERTAIN_REQUIRES_RECONCILIATION`: **no reintentar
   ningún commit nuevo** hasta ejecutar `safe_save_service.mark_reconciled`
   con una nota explícita de qué se verificó manualmente.
5. Registrar el incidente (qué falló, qué se restauró, quién lo autorizó).

## Etapa H: cierre

1. `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false` confirmados.
2. Tailscale Funnel apagado (si se activó en la Etapa D).
3. Procesos locales detenidos si no se requiere disponibilidad continua.
4. Sin locks activos (`ESTADO_GTG_BIDATA_REMOTO.cmd` o el precheck lo
   confirman).
5. Temporales/backups de la sesión revisados -- backups de commits reales
   SÍ deben conservarse (son el historial de recuperación real, a diferencia
   de las pruebas descartables de fases anteriores).
6. Reporte final de la sesión: qué se hizo, qué se verificó, qué queda
   pendiente.

---

## Referencia rápida de scripts usados en este runbook

| Script | Etapa | Escribe algo |
|---|---|---|
| `PREPARAR_GTG_BIDATA_PRODUCCION.cmd` | A, C (verificación), en cualquier momento | No |
| `scripts/production_readiness_check.py` | A, C, en cualquier momento | No |
| `CONSTRUIR_FRONTEND.cmd` | D (si hace falta) | Solo `frontend/dist` |
| `INICIAR_BD_MEJORADA_PRODUCCION.cmd` / `DETENER_BD_MEJORADA_PRODUCCION.cmd` | D | No (arranca/detiene procesos) |
| `INICIAR_GTG_BIDATA_REMOTO.cmd` / `DETENER_GTG_BIDATA_REMOTO.cmd` | D (opcional) | No (Funnel + backend) |
| Endpoints `/api/audit/preview-*`, `/api/save/dry-run` | E | Solo sobre copias aisladas |
| `/api/save/commit` (hoy `503`, futuro real) | F | **Sí, con autorización** |
