# Respuesta a incidentes -- acceso remoto (Tailscale Funnel)

Fase 2026-08-06. Qué hacer si se sospecha acceso no autorizado mientras la
publicación remota está (o estuvo) activa.

## Si se sospecha acceso no autorizado

1. **Ejecuta `DETENER_GTG_BIDATA_REMOTO.cmd` inmediatamente.** Apaga Funnel
   (solo el puerto de este proyecto) y luego el backend remoto. Esto corta
   el acceso público de inmediato, sin esperar a diagnosticar nada más.
2. **Confirma que Funnel quedó apagado**: `ESTADO_GTG_BIDATA_REMOTO.cmd` o
   `backend\.venv\Scripts\python.exe scripts\tailscale_remote_helper.py funnel-status`
   debe mostrar `OFF`.
3. **Revisa los logs** sin borrar nada: `logs\backend_remote.log`,
   `logs\funnel_state_previo.txt`, e historial de operaciones
   (`GET /api/history/operations` mientras el backend siga corriendo en
   local, o directamente `data\bd_mejorada_meta.sqlite3` con una herramienta
   de solo lectura).
4. **Invalida sesiones activas.** Hoy no existe un comando de "cerrar todas
   las sesiones" -- la vía disponible es reiniciar el backend (las sesiones
   son tokens opacos en memoria/SQLite validados por `auth_service`; un
   cambio de contraseña del administrador, paso 6, invalida cualquier sesión
   que dependa de esas credenciales para renovarse).
5. **Desactiva temporalmente la cuenta si hace falta**:
   `scripts\create_admin.py deactivate --username <usuario>` (contraseña
   nunca por argumento). Reactivar con `... activate --username <usuario>`
   cuando se entienda el incidente.
6. **Cambia la contraseña por el CLI seguro** cuando corresponda:
   `scripts\create_admin.py reset-password --username <usuario>` (pide la
   contraseña nueva de forma oculta en la terminal, nunca por argumento,
   nunca queda en el historial de comandos).
7. **No borres evidencia.** No elimines `logs\`, `data\bd_mejorada_meta.sqlite3`
   ni `logs\funnel_state_previo.txt` mientras se investiga.
8. **Verifica el Excel y ZK**: recalcula SHA-256 de
   `Información de datos técnicos.xlsm` y `ZK_ORDENAMIENTO.xlsx` y compáralos
   contra el último hash conocido bueno. Recuerda que `WRITE_ENABLED=false`
   y `ALLOW_ORIGINAL_REPLACEMENT=false` hacen que ningún endpoint de esta
   fase pueda haberlos modificado -- si los hashes cambiaron, el origen no
   es la aplicación (revisa procesos de Windows/Excel abiertos manualmente).
9. **Revisa el historial** (`GET /api/history/operations`) buscando
   operaciones (dry-run, preview) desde IPs o usuarios inesperados.
10. **No reactives Funnel** hasta comprender qué ocurrió -- ni con
    `INICIAR_GTG_BIDATA_REMOTO.cmd` ni manualmente.

## Qué NO puede haber pasado, por diseño (para descartar rápido)

- El Excel original no puede haberse modificado: `WRITE_ENABLED=false` y
  `ALLOW_ORIGINAL_REPLACEMENT=false` bloquean cualquier reemplazo real,
  `POST /api/save/commit` siempre responde `503`.
- Nadie pudo llegar a `/docs`, `/redoc`, `/openapi.json`, SQLite, backups,
  temporales, logs, o los Excel directamente -- ninguno de esos se sirve
  como archivo estático (ver `docs/TAILSCALE_FUNNEL_SECURITY.md` y
  `backend/tests/test_static_frontend.py::test_archivos_sensibles_no_son_publicos`).
- Nadie pudo llegar a la aplicación sin pasar por Tailscale Funnel: el
  backend solo escucha en `127.0.0.1`, nunca hay un puerto abierto en el
  router ni bind a `0.0.0.0`.

## Si DESKTOP-QSRKNNO se apaga o pierde conexión

- Funnel deja de llegar a la aplicación automáticamente -- no hace falta
  ninguna acción para "cortar" el acceso, ya se cortó solo.
- Al reiniciar el equipo, la publicación remota **no se reactiva sola**
  (ver `docs/TAILSCALE_FUNNEL_OPERATIONS.md`, sección "Reinicio del
  equipo") -- reactivarla siempre requiere ejecutar
  `INICIAR_GTG_BIDATA_REMOTO.cmd` de nuevo, una decisión explícita.

## Contacto/registro posterior

Después de resolver cualquier incidente real, agrega una entrada a
`ESTADO_PROYECTO.md` con fecha, qué se observó, qué se hizo y el resultado
final de la verificación de integridad -- nunca con contraseñas, tokens ni
claves de Tailscale incluidas.

---

## Guardado bloqueado por una conciliación pendiente (desde 2026-08-24)

Ya **no** requiere acceso al servidor. El administrador lo resuelve desde el
celular por Funnel: banner global → **Revisar operación** → asistente de cinco
pasos → reautenticación → `CONCILIAR` + motivo.

Guía para el usuario: `docs/RECONCILIATION_USER_GUIDE.md`.
Runbook técnico (solo si el diagnóstico sale `INDETERMINATE`):
`docs/RECONCILIATION_INCIDENT_RUNBOOK.md`.

### Qué sigue funcionando durante el bloqueo

Login, dashboard, búsqueda, lectura, historial y el propio diagnóstico. Solo
se bloquean commits nuevos, reintentos automáticos, reemplazos y migraciones.

### Si el archivo está abierto en Excel

No hace falta ninguna intervención remota: el guardado se detiene **antes** de
crear respaldo o temporal (`FILE_IN_USE`), y la propia pantalla ofrece
**Comprobar nuevamente**. Basta cerrar Excel en las máquinas que lo tengan
abierto. Ver `docs/FILE_LOCK_PRECHECK.md`.

### Lo que NUNCA se hace de forma remota

Cerrar Excel por la fuerza, terminar procesos, forzar el desbloqueo, restaurar
automáticamente un estado incierto ni editar SQLite a mano.
