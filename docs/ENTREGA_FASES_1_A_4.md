# Entrega Fases 1-4 (2026-10-06)

Informe final del encargo: diagnóstico, lentitud, usuario EVENTURA y casos
de Fotos de fuentes. Rama `claude/vibrant-thompson-tbsyw7`; punto de
restauración `3583079` (lo que hoy tiene `master`). Detalle por tema:
[[RENDIMIENTO_FASE2]], [[USUARIO_EVENTURA]], [[CASOS_FOTOS_FUENTES]]; cómo
llevarlo a la PC: [[GUIA_ACTUALIZAR_PC]]. Relacionado: [[INDEX]].

**Estado: todo commiteado y subido a GitHub, NADA desplegado.** Ningún
cambio tocó el XLSM ni el ZK productivos, el guardado seguro
(`safe_save_service`), la conciliación ni las columnas CI:CL.

## 1. Diagnóstico (Fase 1)

- **Backend**: FastAPI en un solo proceso uvicorn en `127.0.0.1:8000`
  (`--proxy-headers`), publicado SOLO por Tailscale Funnel
  (`tailscale funnel --bg 8000`); sirve también el frontend (mismo origen).
- **Frontend**: React 19 + Vite + TanStack Query + Tailwind; PWA con service
  worker (las llamadas a `/api` nunca se cachean).
- **Datos**: XLSM y ZK productivos en el recurso SMB (`EXCEL_PATH`,
  `ZK_PATH`), leídos con cachés en memoria; base auxiliar SQLite (sesiones,
  dispositivos, historial, borradores, notificaciones, Fotos de fuentes) y
  fotos en BIGDATA.
- **Autenticación**: contraseñas scrypt con sal, sesiones opacas (hash con
  pimienta), autorización de cada dispositivo por el celular principal de
  JOLARTE; roles ADMINISTRADOR y CONTROL_CALIDAD.
- **Control de Calidad / Fotos de fuentes**: captura por packing o
  independiente, visor en ventana propia, veredicto por hoja (Sin
  observaciones / Observación con motivos CCA-BIDATA-ID y evidencia OBS),
  chat del packing, informes PDF y Excel de pesos y medidas. **No existía**
  seguimiento de lo observado (quién decide, movimientos, OT, cierre).
- **Pruebas en este entorno** (sin los archivos reales): línea base backend
  2.320 OK / 197 fallan / 44 omitidas; las 197 fallan igual antes de
  cualquier cambio (necesitan los archivos o rutas reales de la PC) y se
  usaron como referencia para no confundirlas con regresiones.

## 2. Causas reales de la lentitud (medidas, no supuestas)

Todas en el **backend**; Funnel no se tocó porque no hubo evidencia en su
contra (ver §8):

1. **Un guardado frenaba a todos**: cada petición autenticada escribía en
   SQLite (último acceso de sesión/dispositivo) y esperaba detrás de la
   transacción larga del guardado seguro.
2. **Cachés de Excel que vencían dentro de una petición**: cada 30 min el
   XLSM (~10 s) y el ZK (~14-15 s) se releían enteros mientras alguien
   esperaba.
3. **Esquema SQLite en cada conexión** (~60 sentencias, 2-3 conexiones por
   petición).
4. **Volumen**: la campana traía TODAS las notificaciones cada 15 s y
   ningún JSON iba comprimido.
5. **Miniaturas** regeneradas siempre desde la foto completa.

## 3. Antes / después (banco reproducible, datos sintéticos de tamaño real)

| Medición | Antes | Después |
|---|---|---|
| Petición mientras hay un guardado de 3 s en curso | 2.852 ms | 7 ms |
| Peor espera al vencer la caché: XLSM / ZK consulta / ZK vigente | 6.054 / 1.328 / 914 ms | 57 / 57 / 8 ms |
| `/api/auth/me` mediana / p95 | 11,4 / 16,6 ms | 5,2 / 8,4 ms |
| Abrir la base auxiliar | 0,9-1,5 ms | 0,05-0,4 ms |
| Listado de 500 productos (bytes por la red) | 209 KB | 10,7 KB |
| Campana con 2.000 notificaciones | 441 KB / 58 ms | 44 KB / 14 ms |
| Miniatura 400 px primera / repetida | 25 / 24 ms | 17 / 0 ms |

Casos (Fase 4, E2E local): un comentario o una foto aparece en la pantalla
de otra persona en ~0,8 s; `GET /api/casos/{id}` mediana 10-12 ms.

## 4. Archivos

No se eliminó ningún archivo. 45 nuevos y 34 modificados en total (más la
documentación de esta entrega).

**Fase 2 (rendimiento)**
- Nuevos: `MEDIR_RENDIMIENTO_GTG.cmd`, `backend/app/core/request_timing.py`,
  `backend/app/core/cache_renovacion.py`, `backend/app/core/compresion_json.py`,
  `backend/scripts/medir_rendimiento.py`, `backend/scripts/resumir_tiempos.py`,
  `scripts/medir_red.py`, `backend/tests/test_request_timing.py`,
  `backend/tests/test_rendimiento_fase2.py`, `frontend/src/api/medicionConexion.ts`
  (+test), `frontend/src/features/help/MedirConexion.tsx` (+test),
  `docs/RENDIMIENTO_FASE2.md`.
- Modificados: `backend/app/core/config.py`, `backend/app/main.py`,
  `backend/app/services/{auth_service, device_service, excel_reader,
  foto_fuentes_service, history_db, notification_service, vigente_service,
  zk_consulta_service}.py`, `frontend/src/features/help/HelpPage.tsx`.

**Fase 3 (EVENTURA)**
- Nuevos: `CREAR_USUARIO_EVENTURA.cmd`, `backend/app/services/permisos_service.py`,
  `backend/scripts/permisos_usuario.py`, `backend/tests/test_usuario_eventura.py`,
  `frontend/src/features/auth/rutas.ts`,
  `frontend/src/features/auth/ContrasenaTemporal.test.tsx`, `docs/USUARIO_EVENTURA.md`.
- Modificados: `backend/app/api/deps.py`, `backend/app/api/routes/auth.py`,
  `backend/app/core/exceptions.py`, `backend/app/models/auth.py`,
  `backend/app/services/{auth_service, history_db}.py`,
  `backend/scripts/crear_usuario.py`, `frontend/src/features/auth/{AuthContext,
  ChangePasswordPage, ProtectedRoute}.tsx`, `frontend/src/types/api.ts`.

**Fase 4 (casos)**
- Nuevos: `OTORGAR_PERMISOS_CASOS.cmd`, `backend/app/api/routes/casos.py`,
  `backend/app/services/casos_service.py`, `backend/app/services/casos_tiempo_real.py`,
  `backend/tests/test_casos.py`, `frontend/src/api/casos.ts`,
  `frontend/src/features/casos/` (páginas, componentes, hook de tiempo real
  y sus pruebas), `docs/CASOS_FOTOS_FUENTES.md`.
- Modificados: `backend/app/api/routes/notifications.py`, `backend/app/main.py`,
  `backend/app/services/{foto_fuentes_service, history_db,
  notification_service, permisos_service}.py`, `backend/tests/test_api.py`,
  `frontend/src/api/fotosFuentes.ts`, `frontend/src/app/router.tsx`,
  `frontend/src/components/layout/{AppShell, NotificationBell, navItems}`
  (+pruebas), `frontend/src/features/fotos-fuentes/{FotosFuentesPage,
  HojaRevision}.tsx`, `frontend/src/features/help/HelpPage.tsx`.

**Documentación**: `CLAUDE.md`, `docs/BITACORA_CAMBIOS.md`, `docs/INDEX.md`,
`docs/ENTREGA_FASES_1_A_4.md`, `docs/GUIA_ACTUALIZAR_PC.md`.

## 5. Cómo quedó implementado

- **Rendimiento**: último acceso anotado como mucho 1 vez/min y sin esperar
  (si la base está ocupada se omite); esquema solo si cambia su huella
  (`PRAGMA user_version`); renovación anticipada de cachés al 75 % del TTL,
  desde copia local y nunca durante un guardado; gzip propio solo para JSON
  de `/api`; campana limitada a 200 + pendientes críticas; miniaturas con
  decodificación reducida y caché en memoria; `Server-Timing` y registro de
  tiempos para medir en producción; botón **Medir mi conexión** en Ayuda.
- **EVENTURA**: rol `CONTROL_CALIDAD` + permiso funcional `AUTORIDAD_CASOS`
  (tabla nueva, catálogo cerrado; no es rol administrativo). `123456` no
  cumple el mínimo de 8 caracteres: se crea con contraseña temporal segura
  que se muestra una vez y que el **backend** obliga a cambiar (403 a todo
  lo demás mientras sea temporal).
- **Casos**: ver [[CASOS_FOTOS_FUENTES]]: estados y decisiones con fuente
  única en el servidor, auditoría completa, menciones y avisos por persona,
  fotos validadas, SSE con reconexión sin duplicados, control de versión e
  idempotencia, ventana propia con sesión.

## 6. Matriz de roles y permisos

Pantallas:

| | ADMINISTRADOR (JOLARTE) | CONTROL_CALIDAD (EVENTURA, JSERNA, MLUIS, QJOSEPH) |
|---|---|---|
| Dashboard, lista/edición de productos, guardado, historial, ACTUALIZAR DATA, conciliación, dispositivos, Fichas TOGroup | sí | no |
| Buscar productos y ficha en lectura | sí | sí |
| Fotos de fuentes (captura, veredicto, chat, informes) | sí | sí |
| Casos (ver, comentar, mencionar, fotos, completar datos, solicitar movimiento) | sí | sí |
| Campana de notificaciones | sí (todas las suyas + administración) | sí (solo las suyas) |

Decisiones de los casos (el servidor las valida; 403 si no corresponde):

| Decisión | EVENTURA (`AUTORIDAD_CASOS`) | JSERNA (`INFORMES_OT`) | MLUIS / QJOSEPH | JOLARTE (admin) |
|---|---|---|---|---|
| Tomar en revisión, pedir información, misma sede, aprobar/rechazar movimiento, devolver informe, visto bueno, cerrar, cerrar sin tratamiento | sí | no | no | no |
| Prioridad y responsable | sí | no | no | no |
| Iniciar / terminar ejecución | sí | sí | no | no |
| Solución propuesta/aplicada, N° de OT o "no lleva OT", enviar informe | no | sí | no | no |
| Solicitar movimiento, responder información, código/cantidad/sedes/motivo | sí | sí | sí | sí |
| Comentar, mencionar, subir fotos, abrir caso desde observación | sí | sí | sí | sí |

## 7. Resultados de las pruebas

| Qué | Resultado |
|---|---|
| Backend, pruebas nuevas: `test_request_timing.py`, `test_rendimiento_fase2.py`, `test_usuario_eventura.py`, `test_casos.py` (115) | todas en verde |
| Backend, suite completa (Fase 3) | 2.398 OK, 197 fallan = exactamente las 197 de la línea base (0 nuevas) |
| Backend, suite completa (Fase 4) | 2.515 OK, 197 fallan = las mismas 197 de la línea base (0 nuevas); ver §7.1 |
| Frontend (vitest), suite completa | 82 archivos, 775 pruebas en verde; typecheck y lint sin errores |
| E2E EVENTURA (Fase 3), escritorio y celular | 16/16: dispositivo pendiente y aprobación, cambio obligatorio de contraseña, rechazo de 123456, bloqueo del backend con contraseña temporal, permisos |
| E2E casos (Fase 4), cinco sesiones a la vez en celular y escritorio | 57/57, dos corridas limpias seguidas (detalle en [[CASOS_FOTOS_FUENTES]] §10) |
| Revisor contra las reglas de CLAUDE.md §1 y las de seguridad del encargo | sin violaciones; sus 3 observaciones (409 que podía pisar el mismo campo, lista sin recarga al reconectar, error del navegador sin traducir en la campana) se corrigieron antes del commit |

Cubiertas en E2E, una por una: login y permisos de EVENTURA; permisos de
JOLARTE, MLUIS, QJOSEPH y JSERNA (403 por API directa a quien no le
corresponde); creación del caso desde la observación (sin duplicar);
subida de foto (y rechazo de PDF/SVG); códigos y cantidades; menciones;
notificaciones con enlace; movimiento ATE CENTRAL → CANGALLO (rechazado con
motivo) y CANGALLO → ATE CENTRAL (aprobado); solución en la misma sede;
informe y registro de OT (y "no lleva OT"); devolución del informe; visto
bueno de EVENTURA; cierre; auditoría en orden con usuario, estados y datos;
ventana propia (y login sin sesión); actualización simultánea de dos
personas (409 sin pisar); corte de internet y reconexión sin duplicados;
celular sin scroll horizontal y escritorio.

### 7.1 Suite completa de backend tras la Fase 4

**2.515 OK, 197 fallan, 44 omitidas (22 min 31 s).** Las 197 que fallan son
**exactamente** las mismas 197 de la línea base tomada antes de cualquier
cambio (comparadas una por una por nombre): 0 fallas nuevas. Las 195
pruebas OK de más respecto de la línea base (2.320) son las nuevas de las
Fases 2-4.

## 8. Riesgos y pendientes

- **Sin desplegar**: hay que seguir [[GUIA_ACTUALIZAR_PC]] (build del
  frontend, reinicio del backend, `CREAR_USUARIO_EVENTURA.cmd`,
  `OTORGAR_PERMISOS_CASOS.cmd`, aprobar el dispositivo de EVENTURA).
- **Funnel sin medir desde los celulares del equipo**: correr "Medir mi
  conexión" (Ayuda) en cada celular, con Wi-Fi y con datos. Si la red pesa
  más que el servidor, recién ahí corresponde mirar Funnel.
- **Tiempo real a través de Funnel sin probar**: probado con navegador real
  pero en local. Paso 15 de la guía.
- Un guardado productivo sigue siendo exclusivo (los demás GUARDADOS
  esperan su turno); lo que ya no espera es leer y navegar. No se tocó
  `safe_save_service` (regla del proyecto).
- "Está escribiendo" y el aviso inmediato viven en memoria de un único
  proceso (así corre hoy); con varios procesos llegarían por el respaldo de
  10 s.
- La OT es manual (no hay API del otro sistema).
- Pendientes previos documentados en CLAUDE.md siguen igual (flake de
  `AppShell.test.tsx`, falso positivo de `test_dashboard_service`, bridge
  de Copilot sin prueba completa real).

## 9. Commits

| Commit | Fase | Qué |
|---|---|---|
| `1aa9983` | 2 | Medición: Server-Timing, log de tiempos, scripts, "Medir mi conexión" |
| `0f20d7a` | 2 | Correcciones de rendimiento |
| `7cefa78` | 2 | La "Referencia para soporte" queda en backend.log |
| `ee45369` | 2 | Docs de rendimiento |
| `8e8daf3` | 3 | Usuario EVENTURA, permisos funcionales, contraseña temporal |
| `0ffac6d` | 3 | Docs de EVENTURA |
| `53cb77f` | 4 | Casos: backend |
| `6d47a23` | 4 | Casos: id del envío por query al subir una foto |
| `cca6a51` | 4 | Casos: frontend |
| `71e069d` | 4 | Docs de casos, bitácora y CLAUDE.md |
| (último) | — | Esta entrega y la guía para la PC |

## 10. Despliegue

Paso a paso con comandos y carpetas: [[GUIA_ACTUALIZAR_PC]] (pasos 5 a 15).
Resumen: detener → respaldar (rama `respaldo-antes-fases-1-4` + copia de la
base auxiliar) → traer `master` con el merge → `CONSTRUIR_FRONTEND.cmd` →
`INICIAR_GTG_BIDATA_REMOTO.cmd` → `CREAR_USUARIO_EVENTURA.cmd` →
`OTORGAR_PERMISOS_CASOS.cmd` → aprobar el dispositivo de EVENTURA →
validar con dos personas por Funnel.

## 11. Rollback

[[GUIA_ACTUALIZAR_PC]] paso 16: detener, `git switch respaldo-antes-fases-1-4`,
reconstruir y arrancar. La base auxiliar no necesita restaurarse (lo nuevo
es compatible con la versión anterior); la copia queda solo como red de
seguridad. En GitHub, el Pull Request tiene el botón **Revert**.

## 12. Manual breve de Fotos de fuentes (casos)

[[CASOS_FOTOS_FUENTES]] §12. En corto: en la hoja con **⚠ Observación**,
**📋 Abrir caso**; en **Casos**, "Me toca" muestra lo que espera tu
decisión; en el caso, los botones de arriba son tus decisiones posibles,
**Editar datos** completa código/cantidad/sedes/motivo (o solución y OT),
**📷 Agregar foto** suma evidencia y **Actividad** sirve para comentar y
mencionar con `@`. Todo se actualiza solo; **↗ Abrir en ventana propia**
lo deja al lado del visor.
