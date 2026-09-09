# Runbook: operación de guardado pendiente de conciliación

Para quien opera el servidor. La resolución normal **no** requiere este
documento: se hace desde `/administracion/conciliacion` (ver
[RECONCILIATION_USER_GUIDE.md](RECONCILIATION_USER_GUIDE.md)). Esto cubre el
caso en que el diagnóstico sale `INDETERMINATE` o algo no cuadra.

## Síntoma

Banner en todas las pantallas: *"Hay una operación pendiente de revisión. Los
nuevos guardados están temporalmente bloqueados."*

Lo que sigue funcionando: login, dashboard, búsqueda, lectura, historial,
diagnóstico.
Lo que queda bloqueado: commit nuevo, reintento automático, reemplazo,
migraciones.

## Regla número uno

**No toques el XLSM productivo, el respaldo, el temporal ni ningún archivo
`_DEFECTUOSO_`.** Son la evidencia. Borrar el `_DEFECTUOSO_` puede convertir
un caso resoluble con confianza ALTA en un `INDETERMINATE` permanente.

Tampoco edites SQLite a mano ni cambies estados directamente.

## Paso 1 — Diagnóstico desde la interfaz

Siempre primero. `/administracion/conciliacion` → abrir la operación
bloqueante → paso 4. El veredicto trae la evidencia y los riesgos.

Si el veredicto es resoluble, resuélvelo desde ahí y termina. Solo sigue
leyendo si sale `INDETERMINATE`.

## Paso 2 — Diagnóstico desde el servidor (solo lectura)

```bash
cd backend
./.venv/Scripts/python.exe -X utf8 -c "
from app.core.config import get_settings
from app.services import reconciliation_service
d = reconciliation_service.diagnose(get_settings(), '<OPERATION_ID>')
print(d.model_dump_json(indent=2))
"
```

No escribe nada. Da los mismos datos que la pantalla, más el detalle completo
de cada celda.

## Paso 3 — Por qué salió INDETERMINATE

| `blocking_reasons` dice | Causa | Qué hacer |
|---|---|---|
| "no está accesible o está bloqueado" | Excel abierto, o el share caído | Cerrar Excel / restablecer la red y **volver a diagnosticar** |
| "El paquete del archivo productivo no es válido" | XLSM corrupto | **Parar.** Ver *Recuperación desde respaldo* |
| "celdas que contradicen tanto el estado anterior como el esperado" | Alguien editó esas celdas por otra vía | Investigar con el usuario qué se editó a mano |
| "aplicados solo parcialmente" | Escritura interrumpida a medias | **Parar.** Ver *Recuperación desde respaldo* |
| "No hay celdas esperadas registradas" | La operación falló antes de registrar cambios | Sin celdas que contrastar; requiere decisión con el usuario |

**Volver a diagnosticar resuelve la mayoría de los casos**: si el
`INDETERMINATE` venía de que el archivo estaba abierto o la red caída, en
cuanto se corrige eso el veredicto pasa a ser concluyente. Es idempotente y
gratis intentarlo.

## Paso 4 — Comprobaciones manuales de solo lectura

```powershell
$unc = '\\<servidor>\<recurso>\BD_MEJORADA'
Get-ChildItem -LiteralPath $unc -Force | Select Name, Length, LastWriteTime
Get-FileHash -LiteralPath (Join-Path $unc '<archivo>.xlsm') -Algorithm SHA256

# ¿Está abierto ahora? (no destructivo)
try { $fs=[IO.File]::Open((Join-Path $unc '<archivo>.xlsm'),'Open','ReadWrite','None'); $fs.Close(); 'DISPONIBLE' }
catch { 'BLOQUEADO O SIN PERMISO: ' + $_.Exception.Message }
```

Un archivo `~$<nombre>.xlsm` en la carpeta indica que Office lo tiene abierto
(o lo cerró mal). No lo borres para "desbloquear": cierra Excel.

## Recuperación desde respaldo (último recurso)

Solo si el diagnóstico demuestra corrupción o aplicación parcial, y **con el
usuario informado**. Nunca automático, nunca desde la interfaz.

1. Confirma que nadie tiene el archivo abierto.
2. Verifica el hash del respaldo contra `operations.backup_hash` /
   `source_hash_before`.
3. Copia el destino actual a `_DEFECTUOSO_<ts>` **antes** de sobrescribir.
4. Restaura el respaldo verificado.
5. Recalcula el hash y confirma que coincide con el respaldo.
6. Vuelve a diagnosticar: ahora debería salir `ROLLBACK_VERIFIED` o
   `NOT_APPLIED_SOURCE_INTACT`, y resolverse desde la interfaz.

## Desbloqueo de emergencia

`safe_save_service.mark_reconciled()` sigue existiendo como función de
servicio, para scripts locales en el servidor. **No** está expuesta por HTTP
desde el 2026-08-24, y saltarse el Centro de conciliación significa saltarse
el diagnóstico, la reautenticación, la confirmación escrita, el motivo y el
registro de evidencia.

Úsala solo si la propia aplicación no arranca. Si arranca, usa la interfaz.

## Prevención

El precheck (ver [FILE_LOCK_PRECHECK.md](FILE_LOCK_PRECHECK.md)) detiene el
guardado **antes** de crear respaldo o temporal cuando el archivo está abierto,
así que este runbook debería hacer falta mucho menos que antes. La ventana que
no se puede cerrar es que alguien abra el archivo en el instante exacto entre
el último precheck y `os.replace()`.

Medida operativa que más ayuda: no dejar el XLSM productivo abierto en Excel
mientras se usa GTG.BIDATA.

## Historial del incidente fundacional

`docs/EXTERNAL_AUDIT_LOG.md`, entrada 2026-08-24.
