# Bridge de Copilot — Fase 2C: candado interproceso (2026-09-08)

Cierra el hueco que dejaba `_driver_lock`: ese `threading.Lock()` protege
hilos de UN proceso, nunca a otro proceso Python que también hable con la
misma sesión de Copilot (por ejemplo
`backend/scripts/diagnostico_composer_copilot.py` corrido a mano mientras el
backend real está arriba). `app.core.copilot_process_lock` agrega la
exclusión real de sistema operativo que faltaba.

Documento hermano de `COPILOT_BRIDGE_2B2.md` (fase 2B/2B.1/2B.2): acá solo
está lo nuevo de este corte.

---

## 1. Por qué un candado de SO y no TTL/heartbeat/PID

`app.services.lock_service` (guardado del XLSM) usa `O_CREAT|O_EXCL` +
TTL/heartbeat a propósito: ahí un lock obsoleto se puede recuperar de forma
diferida sin riesgo grave. La sesión de Copilot es distinta: solo puede
existir una en todo el sistema, y un lock fantasma la bloquearía hasta que
expire un TTL — inaceptable para un recurso que se usa varias veces por
hora. `os.kill(pid, 0)` tampoco es fiable en Windows para detectar un PID
muerto.

El mecanismo elegido es un archivo ESTABLE
(`<LOCK_DIR>/copilot_process.lock`, nunca se crea ni se borra por cada
intento) con un bloqueo consultivo del sistema operativo —
`msvcrt.locking` en Windows (entorno productivo real), `fcntl.flock` en
Linux/pruebas — mantenido por un descriptor de archivo abierto durante toda
la sección crítica. Si el proceso muere (crash, `kill -9`, cierre de la
ventana) sin pasar por ningún `finally`, el sistema operativo libera el
bloqueo al cerrar el descriptor — nunca depende de un TTL, de un heartbeat,
ni de un PID.

Confirmado empíricamente con dos procesos Python reales: el segundo no
adquiere mientras el primero lo tiene, y un `kill -9` del primero libera el
candado de inmediato para un tercero, sin ninguna recuperación de "lock
obsoleto".

Los metadatos (PID, propósito, timestamp, id de adquisición, hilo
adquirente/liberador) se escriben en el mismo archivo SOLO para diagnóstico
humano — nunca son el mecanismo de exclusión. `leer_metadatos` nunca decide
si el recurso está libre. El módulo nunca guarda tokens, prompts,
respuestas de Copilot, URLs completas de conversaciones ni cookies — solo
PID, propósito (cadena corta fija, ej. `"envio_manual"`), timestamp e id de
adquisición.

---

## 2. Dos formas de uso

| Función | Cuándo | Libera |
|---|---|---|
| `adquirir()` | context manager, flujo lineal en una sola función (lo usa `diagnostico_composer_copilot.py`) | al salir del `with`, siempre (éxito, excepción o cancelación) |
| `intentar_adquirir_manual()` | adquiere en una función, libera en OTRA más adelante — lo necesita el bridge productivo | quien tenga el `CandadoAbierto` llama `.liberar()`; idempotente por diseño |

`intentar_adquirir_manual` nunca lanza por "ocupado": devuelve `None` si no
se pudo dentro de `timeout_seconds` (bucle con límite de tiempo duro, nunca
polling ilimitado) y el llamador decide qué excepción de dominio usar — este
módulo no conoce las excepciones de `togroup`. `adquirir()` sí lanza
`CopilotProcessLockOcupadoError` cuando `intentar_adquirir_manual` devuelve
`None`.

`CandadoAbierto.liberar()` es idempotente a propósito: el patrón real de uso
en el bridge puede liberar desde más de un punto de un mismo flujo de
excepciones sin que eso sea un error de programación.

---

## 3. Integración en `copilot_bridge_service.py`

El candado se adquiere en el MISMO punto donde ya se adquiere `_driver_lock`
y se libera en el `finally` de quien termina el trabajo real — nunca en la
misma función que lo adquirió, porque el trabajo corre en un hilo de fondo
que sigue vivo después de que la función HTTP ya retornó.

| Punto de adquisición | Propósito | Dónde libera |
|---|---|---|
| `abrir_perfil` | `"abrir_perfil"` | dentro del mismo `with copilot_process_lock.adquirir(...)`, solo alrededor de abrir un Chrome nuevo — una vez abierto, el candado nativo de Chrome sobre `--user-data-dir` protege la sesión mientras siga viva |
| `iniciar_envio` | `"envio_manual"` | `finally` de `_procesar_envio_inicial` (hilo de fondo daemon) |
| `procesar_siguiente_de_cola` | (coordinador) | `finally` de `_conducir_reanudacion_auditoria`, o el propio `procesar_siguiente_de_cola` en sus salidas tempranas |

`_liberar_candado_interproceso()` es la única función que toca
`_candado_interproceso` (variable de módulo): tolera que nunca se haya
adquirido, además de la idempotencia propia de `CandadoAbierto`.

---

## 4. Qué pasa si está ocupado

Si otro proceso (por ejemplo el diagnóstico manual) tiene la sesión de
Copilot, `intentar_adquirir_manual` devuelve `None` ANTES de cualquier
mutación de SQLite. Ninguna de las tres rutas de la tabla anterior reserva
un item, cambia su estado, genera un `copilot_execution_token`, incrementa
`copilot_intentos` ni abre un WebDriver — fallan con
`TogroupCopilotOcupadoError` (409) antes de tocar la base.

---

## 5. Qué falta para producción real (sin resolver)

Igual que documenta `CLAUDE.md` sección 4 ("Bridge de Copilot — lo que falta
para producción real"):

1. Fase 2C queda validada por pruebas y por dos procesos Python reales, pero
   nunca se probó el flujo completo cola → varios items reales → respuesta
   aplicada a un producto con el candado interproceso de por medio — solo el
   envío aislado de un solo item de la prueba del 2026-09-08.
2. Los casos de error (adjunto rechazado, composer no vacío, estructura
   inválida) nunca se dispararon contra Copilot real con el candado activo,
   solo contra dobles en tests.
3. No se probó qué pasa si el proceso que tiene el candado (por ejemplo el
   diagnóstico manual) queda colgado indefinidamente en vez de terminar o
   morir — el candado seguiría tomado hasta que ese proceso termine, muera,
   o alguien lo mate a mano; no hay ningún mecanismo de recuperación
   distinto (a propósito, ver sección 1).

---

## 6. Archivos

| Archivo | Cambio |
|---|---|
| `app/core/copilot_process_lock.py` | módulo nuevo: `adquirir`, `intentar_adquirir_manual`, `CandadoAbierto`, `CopilotLockInfo`, `leer_metadatos` |
| `copilot_bridge_service.py` | `_candado_interproceso`, `_liberar_candado_interproceso`, integración en `abrir_perfil`/`iniciar_envio`/`procesar_siguiente_de_cola` |
| `togroup_attachment_service.py`, `togroup_copilot_coordinator.py`, `togroup_estado_presentacion.py`, `togroup_prompt_builder.py`, `togroup_prompt_parser.py`, `togroup_prompt_templates.py`, `togroup_response_normalizer.py` | soporte del bridge (fases 2B/2B.1/2B.2), commiteados junto con 2C por no tener historia previa en git |
| `test_copilot_process_lock.py` | 14 pruebas: adquisición exclusiva, liberación idempotente, timeout, metadatos, dos procesos reales |
| `test_copilot_bridge_service.py`, `test_copilot_bridge_api.py`, `test_togroup_*` | pruebas del bridge y sus piezas |
| `scripts/diagnostico_composer_copilot.py`, `scripts/inspeccionar_composer_residual.py`, `scripts/prueba_envio_real_controlada.py`, `scripts/leer_respuesta_conversacion_prueba.py`, `scripts/respuesta_prueba_envio_real.txt` | scripts de diagnóstico y la prueba de envío real controlada del 2026-09-08 (texto inocuo, sin datos de negocio) |
