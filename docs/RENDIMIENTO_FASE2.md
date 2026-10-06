# Rendimiento, Fase 2 (2026-10-06)

Encargo: diagnosticar y corregir la lentitud percibida por Tailscale Funnel
**sin suponer** que Funnel es la causa, con mediciones antes y después.
Relacionado: [[INDEX]], [[DASHBOARD_REMOTE_OPTIMIZATION]],
[[TAILSCALE_FUNNEL_OPERATIONS]].

## Conclusión corta

Las causas medidas están en el **backend**, no en Funnel:

1. Un guardado frenaba a todos: el guardado seguro mantiene una transacción
   de escritura SQLite abierta durante todo su recorrido y CADA petición
   autenticada escribía en la misma base (último acceso de la sesión, del
   dispositivo y dos UPDATE de caducidad). Con `busy_timeout` de 60 s, todas
   esperaban a que el guardado terminara.
2. Cada 30 minutos las cachés del XLSM y del ZK se recargaban enteras dentro
   de una petición (aunque el archivo no hubiera cambiado), haciendo esperar a
   esa petición y a todas las que llegaban mientras tanto: ~10 s el XLSM y
   ~14-15 s el ZK reales, según los propios registros del código.
3. Cada apertura de la base auxiliar volvía a ejecutar el esquema completo
   (~60 sentencias); cada petición abre 2 o 3.
4. Volumen: la campana devolvía la tabla de notificaciones ENTERA cada 15 s y
   ningún JSON de la API iba comprimido; Funnel no comprime nada.
5. Miniaturas: se regeneraban siempre desde la foto completa.

Funnel **no se tocó**: no hay evidencia todavía de que sea el cuello de
botella. Para saberlo con datos reales del equipo hay ahora tres
herramientas (ver "Cómo medir").

## Mediciones antes / después

Banco reproducible `backend/scripts/medir_rendimiento.py`: datos SINTÉTICOS
del mismo tamaño que el real (BD_PRODUCTOS 7.623 filas x 90 columnas, ZK
7.623 filas, base auxiliar, fotos), en una carpeta temporal; nunca toca nada
real. "Antes" = commit `3583079` (copia de trabajo aparte) con el mismo
script; "después" = esta fase. Contenedor Linux, Python 3.11; en la PC
Windows con antivirus las escrituras a disco cuestan más, así que las
mejoras 1-3 deberían notarse MÁS allí.

| # | Medición | Antes | Después |
|---|---|---|---|
| 1 | Abrir la base auxiliar (mediana) | 0,9-1,5 ms | 0,05-0,4 ms |
| 2 | Petición autenticada mínima `/api/auth/me` (mediana / p95) | 11,4 / 16,6 ms | 5,2 / 8,4 ms |
| 2b | Piso: petición pública sin base ni sesión (referencia) | 3,3 ms | 3,3 ms |
| 3 | Petición autenticada mientras otra conexión tiene una escritura de 3 s abierta (= un guardado) | **2.852 ms** | **7 ms** |
| 4 | Uso continuo (una consulta cada 0,25 s) mientras vence el TTL: peor espera XLSM / ZK consulta / ZK vigente | 6.054 / 1.328 / 914 ms | 57 / 57 / 8 ms |
| 4 | Consultas de más de 500 ms en ese uso continuo (por caché) | 2 | 0 |
| 5 | Miniatura 240 px de una foto guardada (1500x2000): primera vez / repetida | 17 / 18 ms | 11 / 0 ms |
| 5 | Miniatura 400 px (catálogo): primera vez / repetida | 25 / 24 ms | 17 / 0 ms |
| 6 | Listado de 500 productos: bytes por la red | 209 KB | 10,7 KB |
| 7 | Campana con 2.000 notificaciones guardadas: bytes / tiempo | 441 KB / 58 ms | 44 KB / 14 ms |

Lectura: en 2, la parte que es de la base y la sesión bajó de ~8 ms a ~2 ms
(el resto es el piso del cliente de pruebas). La fila 3 es la que más se
siente en uso real: antes, mientras alguien guardaba, el resto de la app se
congelaba por toda la duración del guardado.

## Qué se cambió (y qué NO)

| Cambio | Archivo | Por qué es seguro |
|---|---|---|
| El último acceso de sesión y dispositivo se anota como mucho una vez por minuto y SIN esperar (`history_db.escribir_sin_esperar`, 50 ms máximo; si la base está ocupada se omite esa vez) | `auth_service.py`, `device_service.py`, `history_db.py` | Son datos informativos: la caducidad la deciden `sessions.expires_at` y `devices.estado/expira_at`, que no cambian. Prueba: `test_una_sesion_vencida_o_un_dispositivo_vencido_siguen_rechazandose`. |
| `caducar_vencidos` primero pregunta (SELECT) y solo escribe si hay algo vencido | `device_service.py` | Mismo resultado; un UPDATE sin filas igual pedía el candado de escritura. |
| Esquema solo cuando cambia su huella (`PRAGMA user_version`); las migraciones de DATOS se siguen comprobando en cada apertura | `history_db.py` | El esquema es idempotente; base nueva, vieja o restaurada (huella distinta) recibe la pasada completa. Las pruebas de migración legacy siguen verdes. |
| Renovación anticipada de las tres cachés de Excel al 75 % del TTL, en un hilo | `core/cache_renovacion.py`, `excel_reader.py`, `vigente_service.py`, `zk_consulta_service.py` | Nunca se devuelve una caché vencida (si nadie consulta en esa ventana, se recarga en línea como antes) y un cambio de fecha/tamaño del archivo invalida igual que antes. TTL 0 no cambia. **La regla de VIGENTE/CK no cambia:** solo cambia CUÁNDO se relee el ZK, nunca qué se calcula. La renovación lee una **copia local** (el productivo queda abierto solo lo que dura copiarlo, no los ~10-15 s del análisis), **no corre mientras hay un guardado con el candado del XLSM**, y tras un fallo **espera 60 s** antes de reintentar. |
| `_cache_key` memorizada | mismos tres | En Windows `Path.resolve()` de una ruta UNC abre el archivo por SMB en cada consulta. No medible aquí (Linux). |
| gzip solo para JSON de `/api` (propio, no el de Starlette) | `core/compresion_json.py`, `main.py` | Nunca toca video, imágenes, PDF, Excel, SSE ni respuestas 206; excluye `/api/auth/` y `/api/admin/reconciliation` (tokens: BREACH). No depende de la versión de Starlette instalada. |
| La campana devuelve las 200 notificaciones más recientes, más TODAS las de conciliación o auditoría de Copilot todavía pendientes, por viejas que sean | `notification_service.py` | Las demás siguen guardadas (auditoría); un estado incierto nunca desaparece de la campana por antigüedad. |
| Miniaturas JPEG: `thumbnail()` antes de cargar (decodificación reducida) + caché en memoria para <= 400 px por (archivo, fecha, tamaño) | `foto_fuentes_service.py` | Mismo tamaño exacto (prueba con 4 formatos x 3 lados); diferencia de píxeles 0,1/255; un archivo que cambia nunca sirve una miniatura vieja. |

**No se tocó:** `safe_save_service` ni nada del guardado productivo (regla
de CLAUDE.md sección 1), el XLSM, el ZK, Tailscale Funnel, los intervalos de
sondeo del frontend ni el push.

## Cómo medir (herramientas nuevas)

- **Botón "Medir mi conexión"** (Ayuda, para todos los roles): desde el
  celular o PC de cada persona, 10 peticiones a `/api/auth/me` + descarga del
  JS principal. Separa servidor (cabecera `Server-Timing`) y red (Internet +
  Funnel + Wi-Fi/datos). "Copiar resultado" lo deja listo para enviar.
- **Cabecera `Server-Timing: app;dur=…`** en toda respuesta salvo
  `/api/auth/login` y `/api/auth/device-recovery` (reciben credenciales: no se
  regala una medición limpia del tiempo de rechazo): DevTools -> Red ->
  Tiempos muestra el tiempo del servidor de cada petición.
- **`logs/tiempos_peticiones.log`**: una línea por petición real (ruta como
  plantilla, nunca valores ni usuario; rotativo 5 MB x 3; se apaga con
  `REQUEST_TIMING_LOG=false`). Resumen por ruta, ordenado por impacto:
  `backend\.venv\Scripts\python.exe backend\scripts\resumir_tiempos.py`.
- **`scripts/medir_red.py URL [URL…]`**: DNS, TCP, TLS, primer byte, servidor
  y velocidad de descarga, conexión nueva y reusada. OJO: desde la PC que
  corre el backend, la URL de Funnel se resuelve por la tailnet y NO pasa por
  Funnel; usarlo desde una PC sin Tailscale.
- **`MEDIR_RENDIMIENTO_GTG.cmd`**: corre el resumen del log, la red local y el
  banco sintético, y guarda los JSON en `logs/`.

## Revisión (subagente `revisor`, sección 1 de CLAUDE.md)

Sin violaciones de la sección 1. Señaló cuatro riesgos menores, todos
corregidos antes del commit: (1) el límite de la campana podía ocultar una
conciliación pendiente antigua -> se incluyen siempre; (2) una renovación
fallida se reintentaba en cada petición -> espera de 60 s; y la recarga en
segundo plano leía el XLSM productivo ~10 s, ventana en la que el `os.replace`
de un guardado real daría WinError 5 (riesgo que YA existía con la recarga en
línea) -> copia local + no renovar con un guardado en curso, así que esta fase
deja ese riesgo por DEBAJO de como estaba; (3) `Server-Timing` en el login ->
quitado ahí; (4) la ruta del servidor solo aparece en `backend.log` (como ya
pasaba), nunca en la interfaz; el aviso de fallo registra solo el tipo de
error.

## Sondeos del frontend (inventario, sin cambios)

Con la pestaña visible: campana 15 s (administrador), borradores 5 s
(administrador, en todo el sistema), chat del packing 3 s (visor con el chat
abierto), dispositivos 15 s, dashboard 3 s solo mientras actualiza. Con la
pestaña en segundo plano siguen solo los de Fichas TOGroup (Copilot 2x5 s y
lote 5 s, a propósito). No se cambiaron los intervalos: ahora cada sondeo es
mucho más barato (filas 2, 3 y 7) y la Fase 4 (casos) usará SSE en vez de
sondeo.

## Pendientes

- **Medir Funnel con datos reales del equipo** (botón "Medir mi conexión"
  desde cada celular, por Wi-Fi y por datos) y el log de tiempos tras un día
  de uso. Si la red domina, recién ahí evaluar alternativas a Funnel.
- Una recarga EN LÍNEA (la de siempre: nadie consultó en la ventana del
  75-100 % del TTL) sigue leyendo el XLSM en su lugar; si coincide con el
  `os.replace` de un guardado puede dar WinError 5, como antes de esta fase.
  Llevarla también a copia local es un cambio chico, pero toca la lectura de
  todas las cargas: se deja para una fase propia.
- Una ESCRITURA de otro usuario (veredicto, chat, foto) sigue esperando
  detrás de un guardado largo: corregirlo exige acotar la transacción de
  `safe_save_service`, pieza crítica de la sección 1; queda fuera de esta fase
  a propósito.
- El push web sigue saliendo dentro de la petición que lo genera (una por
  packing completado: impacto bajo).
- `PRAGMA journal_mode=WAL` no se activó: con las escrituras por petición
  eliminadas ya no hace falta, y la base pasaría a ser tres archivos
  (`.sqlite3`, `-wal`, `-shm`): copiar solo el primero dejaría fuera lo más
  reciente.
