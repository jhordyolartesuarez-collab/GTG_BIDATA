# Precheck de archivo abierto o bloqueado

Fase 2026-08-24. Código: `backend/app/services/file_availability_service.py`,
integrado en `safe_save_service.execute()`. Pruebas:
`backend/tests/test_file_availability_service.py`.

## El incidente que lo motivó

El 2026-08-24 a las 10:51 un guardado real recorrió el pipeline COMPLETO y
falló en el último paso:

```
PREVIEW_CREATED → PREVIEW_VALID → WAITING_FOR_LOCK → LOCK_ACQUIRED
→ BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN → TEMP_VERIFIED
→ READY_TO_REPLACE → ✗ [WinError 5] Acceso denegado
```

El rollback falló igual (`[Errno 13] Permission denied`) y la operación quedó
en `UNCERTAIN_REQUIRES_RECONCILIATION`, bloqueando todos los guardados
siguientes. Causa real: **el libro estaba abierto en Microsoft Excel.**

Dos cosas hicieron que llegara tan lejos:

1. **Excel comparte la LECTURA.** Abre el libro con `FILE_SHARE_READ`, así que
   leerlo funciona perfectamente. Todo el pipeline hasta `READY_TO_REPLACE`
   solo lee — por eso nada falló antes.
2. **`os.replace()` sobre un destino abierto devuelve `ACCESS_DENIED` (5), no
   `SHARING_VIOLATION` (32).** Un renombrado necesita acceso de borrado sobre
   el destino; Windows no lo comparte y responde con el código genérico de
   permisos. El mensaje "Acceso denegado" apunta a permisos NTFS, que no era
   el problema.

## La comprobación

Abrir el archivo para **lectura/escritura** (`os.O_RDWR`) y cerrarlo de
inmediato, sin escribir ni un byte. Es lo que distingue los casos:

| Situación real | Abrir lectura | Abrir escritura | Estado |
|---|---|---|---|
| Nadie lo tiene | ✔ | ✔ | `AVAILABLE` |
| Abierto en Excel | ✔ | `WinError 32` | `LOCKED_BY_OTHER_PROCESS` / `OPEN_IN_EXCEL` |
| Sin permiso NTFS/SMB | ✗ o `WinError 5` | `WinError 5` | `PERMISSION_DENIED` |
| Share de red caído | `WinError 53/67` | — | `NETWORK_PATH_UNAVAILABLE` |
| No existe | `WinError 2` | — | `SOURCE_UNAVAILABLE` |
| Código desconocido | — | — | `INDETERMINATE` |

`OPEN_IN_EXCEL` solo se afirma cuando hay **sharing violation Y** el marcador
`~$<nombre>.xlsm` que Office crea junto al libro abierto. Con uno solo de los
dos se dice `LOCKED_BY_OTHER_PROCESS`, que es lo que se puede demostrar. Un
`~$` huérfano (Excel cerró mal) **no** bloquea nada por sí solo: lo que decide
es la sonda de escritura.

`INDETERMINATE` **no permite continuar**. La puerta es
`AvailabilityResult.can_proceed`, y solo es cierta para `AVAILABLE`.

## Qué NO hace

Nunca escribe, renombra, reemplaza, crea archivos de prueba, cierra Excel ni
termina procesos. Abrir y cerrar sin escribir no altera el contenido ni el
`mtime` — hay una prueba dedicada que lo comprueba.

## Los tres puntos de control

`safe_save_service.execute()` llama `_assert_available()` tres veces, y en
todas aborta con estado `FILE_IN_USE` **antes** de crear nada:

1. **Tras validar el preview**, antes de cualquier E/S. El preview NO se
   consume, no se toma el lock, no se crea respaldo ni temporal.
2. **Antes del respaldo.** Basta que alguien haga doble clic en el archivo
   entre una comprobación y la siguiente.
3. **Inmediatamente antes del reemplazo atómico.** Último instante en que
   detenerse sigue siendo gratis; después ya obliga a conciliar.

Solo se aplica a un reemplazo real (`dry_run=False` y `allow_replace=True`):
el destino del dry-run es una copia aislada del servidor que nadie tiene
abierta, y exigirle el precheck rompería el ensayo sin proteger nada.

## Qué ve el usuario

`FILE_IN_USE` no es un fallo del pipeline: es un aviso. La interfaz muestra
el mensaje del catálogo (`SOURCE_FILE_IN_USE`, ver
[SMART_ERROR_HANDLING.md](SMART_ERROR_HANDLING.md)), lo que **no** ocurrió, y
tres acciones: **Comprobar nuevamente**, **Volver a la auditoría**, **Cancelar**.

### Comprobar nuevamente

`POST /api/save/check-availability` (solo lectura). Recalcula disponibilidad,
recalcula el hash de la fuente y lo compara con el que registró el preview.
Responde tres booleanos:

- **Archivo disponible** — ¿se puede reemplazar ahora?
- **Fuente sin cambios** — ¿el archivo sigue siendo el que se auditó?
- **Auditoría vigente** — ¿el preview sirve todavía? (falso si caducó, si ya
  se consumió, **o si la fuente cambió**).

No crea ninguna operación, no toma el lock, no consume el preview y **no
reanuda el guardado**: devuelve el control al usuario. Pulsarlo veinte veces
deja el sistema igual que no pulsarlo — hay una prueba que lo verifica.

## Lo que este precheck no puede garantizar

Es una comprobación puntual, no un candado: alguien puede abrir el archivo en
Excel en el milisegundo entre el precheck 3 y `os.replace()`. Esa ventana no
se puede cerrar sin mantener el archivo abierto en exclusiva desde el
servidor, que rompería el uso legítimo del equipo. Por eso el sistema de
conciliación sigue existiendo: el precheck reduce muchísimo la frecuencia del
caso incierto, no lo elimina.
