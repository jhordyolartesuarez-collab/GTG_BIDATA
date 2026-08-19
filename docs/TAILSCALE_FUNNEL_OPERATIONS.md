# Operación del modo remoto de prueba

Fase 2026-08-06. Cómo iniciar, verificar y detener la publicación remota vía
Tailscale Funnel. Todo por CMD, nunca PowerShell (ni directa ni
indirectamente).

## Scripts (raíz del proyecto)

| Script | Qué hace | Modifica algo |
|---|---|---|
| `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` | Audita Tailscale/backend/config, sin cambiar nada | No -- 100% solo lectura |
| `INICIAR_GTG_BIDATA_REMOTO.cmd` | Arranca el backend en modo producción local + activa Funnel hacia `127.0.0.1:8000` | Sí -- backend + Funnel |
| `ESTADO_GTG_BIDATA_REMOTO.cmd` | Muestra backend/Funnel/salud/config actuales | No -- solo lectura |
| `DETENER_GTG_BIDATA_REMOTO.cmd` | Apaga Funnel (solo el puerto propio) y luego el backend | Sí -- revierte lo de arriba |

Todos usan `scripts/tailscale_remote_helper.py` (Python estándar, sin
dependencias nuevas) para no repetir el parseo de `tailscale status --json`
en cuatro archivos `.cmd` distintos.

## Procedimiento recomendado (nunca activar Funnel a ciegas)

1. `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` -- confirma Tailscale conectado,
   MagicDNS, backend/venv/build listos, `.env` con escritura deshabilitada.
2. Revisa la salida: si aparece cualquier configuración de Serve/Funnel que
   no reconozcas, **detente** y confírmala manualmente
   (`"C:\Program Files\Tailscale\tailscale.exe" serve status --json`) antes
   de continuar -- ver la nota sobre el puerto 5443 preexistente en
   `docs/TAILSCALE_FUNNEL_DEPLOYMENT.md`.
3. `INICIAR_GTG_BIDATA_REMOTO.cmd` -- arranca todo y muestra la URL HTTPS real.
4. Prueba (ver `docs/REMOTE_TEST_CHECKLIST.md`).
5. `DETENER_GTG_BIDATA_REMOTO.cmd` en cuanto termines -- Funnel nunca queda
   activo entre sesiones de prueba sin que lo pidas explícitamente.

## Evidencia de estado (Serve/Funnel)

Cada ejecución de `INICIAR_GTG_BIDATA_REMOTO.cmd`/`DETENER_GTG_BIDATA_REMOTO.cmd`
agrega una entrada con fecha/hora a `logs/funnel_state_previo.txt` con la
salida completa de `tailscale funnel status` + `tailscale serve status` antes
y después del cambio -- así queda registro de que el puerto 5443 (u otra
config futura) no se tocó, sin depender de la memoria de quien lo ejecutó.

## Variables de entorno del proceso remoto (nunca en `.env`)

`INICIAR_GTG_BIDATA_REMOTO.cmd` fija, solo para el proceso uvicorn que
arranca (nunca escritas en `.env` ni en ningún archivo):

- `ALLOWED_HOSTS=127.0.0.1,localhost,<hostname-real-de-funnel>`
- `API_DOCS_ENABLED=false`

y arranca uvicorn con `--proxy-headers --forwarded-allow-ips=127.0.0.1`. Al
detener el proceso remoto y volver a usar `INICIAR_BD_MEJORADA.cmd`/
`INICIAR_BD_MEJORADA_PRODUCCION.cmd` (desarrollo o producción local, sin
Funnel), el backend vuelve a arrancar con los valores por defecto de `.env`
-- no queda ningún rastro de la configuración remota.

## Apagar el acceso inmediatamente (en caso de duda)

```
DETENER_GTG_BIDATA_REMOTO.cmd
```

Esto apaga Funnel (solo el puerto de este proyecto, nunca `reset` global) y
luego detiene el backend registrado. Si el script no está disponible por
cualquier motivo, el comando manual equivalente (ejecutar desde CMD, en la
raíz del proyecto) es:

```
backend\.venv\Scripts\python.exe scripts\tailscale_remote_helper.py funnel-off 8000
```

Ver `docs/REMOTE_INCIDENT_RESPONSE.md` para el procedimiento completo ante
sospecha de acceso no autorizado.

## PID, logs y puertos

- PID del backend remoto: `logs\backend_remote.pid` (nunca el mismo archivo
  que `logs\backend_prod.pid` de producción local -- procesos independientes).
- Log: `logs\backend_remote.log`.
- `DETENER_GTG_BIDATA_REMOTO.cmd` solo detiene el PID que **él mismo**
  registró -- nunca mata procesos ajenos, nunca detiene Tailscale completo.

## Reinicio del equipo

Si DESKTOP-QSRKNNO se apaga o reinicia, Funnel deja de llegar a la
aplicación (el proceso backend y la publicación no sobreviven un reinicio).
Al volver a encender el equipo, **la publicación remota NO se reactiva
automáticamente** -- ninguno de estos scripts se registra como tarea de
inicio de Windows a propósito, para que cada publicación remota sea una
decisión explícita, nunca un efecto secundario de reiniciar el equipo.
