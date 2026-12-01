# Casos de Fotos de fuentes (Fase 4, 2026-10-06)

> **QUITADOS el 2026-12-01** (pedido de Jhordy): la observación ahora se vuelve una OT real en Garantías
> (docs/OT_GARANTIAS.md). Se borraron pantallas, rutas `/api/casos`, servicio y pruebas. Las tablas `casos`,
> `caso_eventos` y `caso_evidencias` siguen en la base auxiliar con su historial (no se borran datos), y los
> enlaces viejos a `/fotos-fuentes/casos/...` llevan a Control Packing. El chat del packing (`ChatPacking`) es
> otra cosa y sigue igual. Los permisos AUTORIDAD_CASOS e INFORMES_OT quedan en el catálogo sin uso.
> Este documento queda como historia.

Gestión de lo que se observa al revisar un packing: cada observación puede
volverse un **caso** con responsable, decisiones, fotos, comentarios,
menciones, Orden de Trabajo opcional, visto bueno final y cierre, todo
auditado y en tiempo real. Relacionado: [[INDEX]], [[USUARIO_EVENTURA]],
[[CAPTURA_FUENTES_EQUIPO]], [[AUTHENTICATION]], [[DEVICE_AUTHORIZATION]].

Commits: `53cb77f` (backend), `6d47a23` (id de envío por query al subir una
foto), `cca6a51` (frontend). Nada de esto toca el XLSM ni el ZK productivos:
todo vive en la base auxiliar (SQLite) y en `BIGDATA/CASOS/`.

## 1. Quién hace qué

Todo el equipo entra con rol `CONTROL_CALIDAD` (JOLARTE con `ADMINISTRADOR`).
La autoridad dentro de los casos sale de **permisos funcionales**, no del rol
(ver [[USUARIO_EVENTURA]]): `AUTORIDAD_CASOS` y `INFORMES_OT`.

| Persona | Rol | Permiso funcional | En los casos |
|---|---|---|---|
| EVENTURA | CONTROL_CALIDAD | `AUTORIDAD_CASOS` | Máxima autoridad: toma en revisión, pide información, decide solución en la misma sede, aprueba o rechaza movimientos, puede iniciar/terminar la ejecución, devuelve el informe, da el visto bueno final, cierra (o cierra sin tratamiento). Asigna responsable y prioridad. **No** es administradora global: no ve guardado, conciliación, dispositivos, historial ni dashboard. |
| JSERNA | CONTROL_CALIDAD | `INFORMES_OT` | Inicia y termina la ejecución, registra la solución propuesta y la aplicada, el número de **Orden de Trabajo** (a mano; desde 2026-11-25 se ve al lado la ficha de esa OT en Garantías) o marca "no lleva OT", y envía el informe al visto bueno. Desde 2026-11-25 también cierra (tras el visto bueno) o cierra sin tratamiento (con motivo). |
| MLUIS | CONTROL_CALIDAD | — | Control y packing: abre casos desde la observación, completa código/cantidad/sedes/motivo, solicita movimientos, responde pedidos de información, comenta, menciona y sube fotos. |
| QJOSEPH | CONTROL_CALIDAD | — | Contenedor: igual que MLUIS (observaciones, evidencia, comentarios). |
| JOLARTE | ADMINISTRADOR | — | Colaborador: comenta, menciona, sube fotos, completa datos y solicita movimientos. **Sin** autoridad final (el backend le responde 403 a esas decisiones). |

Otorgar los permisos en la PC servidora: `OTORGAR_PERMISOS_CASOS.cmd`
(idempotente; JSERNA → `INFORMES_OT`, EVENTURA → `AUTORIDAD_CASOS`). Para
otra persona: `backend\.venv\Scripts\python.exe backend\scripts\permisos_usuario.py USUARIO --otorgar PERMISO`.

## 2. Estados y decisiones

Un caso nace **solo de una observación** (veredicto `OBSERVACION` en la hoja
de revisión del packing) con el botón **📋 Abrir caso**. Un modelo tiene a lo
sumo un caso abierto por packing (índice único parcial en SQLite): si dos
personas lo abren a la vez, ambas llegan al mismo caso.

| Decisión | Desde | Pasa a | Quién | Comentario | Requisitos |
|---|---|---|---|---|---|
| Tomar en revisión | Reportado | En revisión | autoridad | opcional | — |
| Pedir información | Reportado, En revisión, Movimiento solicitado | Requiere información | autoridad | **obligatorio** | — |
| Enviar la información pedida | Requiere información | En revisión | cualquiera | **obligatorio** | — |
| Solucionar en la misma sede | Reportado, En revisión, Movimiento rechazado | Solución en la misma sede | autoridad | opcional | — |
| Solicitar movimiento entre sedes | Reportado, En revisión, Movimiento rechazado | Movimiento solicitado | cualquiera | opcional | código o SKU, cantidad, sede actual ≠ sede destino (ATE CENTRAL ↔ CANGALLO), motivo |
| Aprobar movimiento | Movimiento solicitado | Movimiento aprobado | autoridad | opcional | los mismos del movimiento |
| Rechazar movimiento | Movimiento solicitado | Movimiento rechazado | autoridad | **obligatorio** | — |
| Iniciar ejecución | Solución en la misma sede, Movimiento aprobado | En ejecución | autoridad o informes | opcional | — |
| Terminar ejecución | En ejecución | Informe pendiente | autoridad o informes | opcional | — |
| Enviar informe al visto bueno | Informe pendiente | Pendiente de visto bueno | informes | opcional | solución aplicada + (N° de OT **o** "no lleva OT") |
| Devolver el informe | Pendiente de visto bueno | Informe pendiente | autoridad | **obligatorio** | — |
| Dar visto bueno final | Pendiente de visto bueno | Aprobado | autoridad | opcional | los mismos del informe |
| Cerrar caso | Aprobado | Cerrado | autoridad | opcional | — |
| Cerrar sin tratamiento | cualquier abierto salvo Aprobado | Cerrado | autoridad | **obligatorio** | — |

Fuente única: `ACCIONES` en `backend/app/services/casos_service.py`. La
interfaz solo muestra los botones que el servidor devuelve en `acciones`
para esa persona y ese estado, y el servidor vuelve a validar todo en cada
pedido (permiso, estado, datos, versión): ocultar un botón nunca es la única
barrera.

## 3. Datos de cada caso

Tabla `casos` (base auxiliar): packing (`packing_id`, prefijo, número),
modelo, SKU, código, descripción, cantidad, sede actual y destino, motivo,
observación detallada, solución propuesta y aplicada, `ot_numero` /
`sin_ot` (la OT es **opcional por caso**), responsable (por defecto, la
persona con `AUTORIDAD_CASOS`), prioridad (BAJA/NORMAL/ALTA/URGENTE),
estado, copia de la observación de origen (`observacion_origen_json`),
creado por/cuándo, visto bueno por/cuándo, cerrado por/cuándo y `version`.
SKU y descripción se toman de ZK al crear; si ZK no responde quedan vacíos
(nunca se inventan).

| Campo | Quién lo cambia | En qué estados |
|---|---|---|
| código, SKU, descripción, cantidad, sedes, motivo, observación | cualquiera | Reportado, En revisión, Requiere información, Movimiento rechazado |
| prioridad, responsable | autoridad | todos los abiertos |
| solución propuesta | informes | abiertos salvo Pendiente de visto bueno / Aprobado |
| solución aplicada, N° de OT, sin OT | informes | En ejecución, Informe pendiente |

## 4. Auditoría

Tabla `caso_eventos`, una fila por cosa que pasa (nunca se borra ni se
edita): tipo (`CREADO`, `COMENTARIO`, `DECISION`, `DATOS`, `EVIDENCIA`),
acción, **usuario de la sesión** (nunca lo manda el cliente), fecha UTC,
estado anterior y nuevo, comentario, `cambios_json` (`{campo: [antes,
después]}`), menciones y `cliente_id`. Es lo que muestra "Actividad" en el
caso. Las fotos van a `caso_evidencias` (quién, cuándo, tamaño, sha256) y al
disco con nombre generado por el servidor.

## 5. Menciones y notificaciones

- `@USUARIO` en un comentario o en el comentario de una decisión: solo
  cuenta si es alguien del equipo; el cuadro sugiere nombres al escribir `@`.
- La persona mencionada recibe en la campana 🔔 "💬 X te mencionó en el caso
  #N (MODELO): «comentario»" con enlace directo al caso; y quien tiene el
  siguiente paso recibe "📋 Caso #N (MODELO): <qué falta> · <estado> (por X)".
- Sin duplicar de más: mientras haya un aviso **sin leer** del mismo caso
  para la misma persona, se actualiza ese en vez de crear otro.
- La campana ahora también aparece para `CONTROL_CALIDAD`: `/api/notifications`
  devuelve a cada persona lo suyo (`notifications.destinatario`); las de
  administración siguen siendo solo de ADMINISTRADOR.
- Push al celular: a mejor esfuerzo, después de responder (nunca demora la
  acción); se activa con "Activar notificaciones en este dispositivo" en la
  campana.

## 6. Tiempo real

- **Server-Sent Events** (`GET /api/casos/stream`, un solo stream por
  pantalla; `?caso=N` para el detalle). Sin sondeo: el servidor mira un
  contador en memoria cada 0,5 s y, de respaldo, la base cada 10 s (cubre un
  cambio hecho por otro proceso); latido cada 15 s; cada conexión dura como
  mucho 5 min y el navegador la reabre sola.
- Cada evento lleva `id:` = id en `caso_eventos`. Al reconectar, el
  navegador manda `Last-Event-ID` y el servidor sigue **desde ahí**; la
  pantalla además descarta cualquier id ya visto → nada se pinta dos veces.
- Si la conexión queda cerrada, la pantalla la reabre con espera creciente
  (3 s → 30 s) y en el acto al volver la red (`online`); al reconectar
  recarga el detalle/lista para cubrir cualquier hueco.
- Aviso "Sin conexión a internet…" / "Se perdió la conexión en tiempo
  real. Reconectando…" (no aparece por un parpadeo de menos de 4 s).
- "X está escribiendo…": `POST /api/casos/{id}/presencia`, en memoria,
  expira a los 8 s; nunca se guarda.

## 7. Concurrencia y duplicados

- **Versión**: datos y decisiones viajan con la `version` que la persona
  vio. Si otra persona guardó entre tanto, el servidor responde 409
  `CASO_CAMBIO_ENTRE_TANTO` y no aplica nada; la pantalla recarga, lo
  explica y deja reconfirmar. En "Editar datos" solo viajan los campos que
  la persona tocó; si la otra persona cambió ese mismo campo, se muestran
  los dos valores antes de volver a guardar.
- **Idempotencia**: cada comentario, decisión, dato o foto lleva un
  `cliente_id`; un reintento tras perder la red reusa el mismo y el servidor
  devuelve lo ya hecho (índice único `(usuario, cliente_id)`).

## 8. Seguridad

- Todo `/api/casos` exige sesión con rol ADMINISTRADOR o CONTROL_CALIDAD
  (`require_calidad_o_admin` al registrar el router); con contraseña
  temporal, 403 `CAMBIO_DE_CONTRASENA_REQUERIDO`. Sin sesión, 401 (también
  el stream).
- Permisos funcionales y estado validados en `casos_service` en cada acción.
- Fotos: JPEG/PNG/WebP, hasta 25 MB, verificadas como imagen real con
  Pillow y recodificadas; nombre generado por el servidor; se sirven por id
  (`/api/casos/{id}/evidencias/{eid}/miniatura|original`), nunca por ruta.
  La interfaz valida tipo y tamaño antes de subir.
- La interfaz nunca muestra rutas del servidor, hashes, tokens ni texto de
  excepciones (los mensajes 400/403 de casos son textos controlados).
- "Ventana propia" (`/fotos-fuentes/casos/:id/ventana`,
  `/fotos-fuentes/casos/ventana`): misma sesión; sin sesión manda al login.

## 9. API

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/api/casos?mios=&cerrados=&estado=&packing=` | lista (con `te_toca`) |
| POST | `/api/casos` | abrir desde la observación `{prefijo, numero, modelo}` |
| GET | `/api/casos/{id}` | detalle: eventos, fotos, acciones y campos habilitados, participantes |
| POST | `/api/casos/{id}/datos` | `{version, cambios, cliente_id}` |
| POST | `/api/casos/{id}/acciones/{accion}` | `{version, comentario, datos, cliente_id}` |
| POST | `/api/casos/{id}/comentarios` | `{texto, cliente_id}` |
| POST | `/api/casos/{id}/evidencias?cliente_id=` | foto cruda en el cuerpo |
| GET | `/api/casos/{id}/evidencias/{eid}/miniatura` y `/original` | foto |
| POST | `/api/casos/{id}/presencia` | `{escribiendo}` |
| GET | `/api/casos/stream?caso=&desde=` | SSE |
| GET | `/api/casos/participantes`, `/por-observacion`, `/estados/catalogo` | apoyo |

## 10. Pruebas (2026-10-06)

- Backend `tests/test_casos.py`: 115 pruebas (flujos completos, matriz de
  14 acciones × 5 personas, validaciones, menciones, idempotencia,
  notificaciones por persona, fotos, SSE con reanudación y presencia, API).
- Frontend (vitest): 37 pruebas nuevas (35 en `features/casos/`, 2 de la
  campana) (reconexión y deduplicación con un EventSource falso, decisiones, 409,
  edición simultánea, menciones, fotos, ventana propia, sin red). Suite
  completa: 82 archivos, 775 pruebas en verde.
- E2E con navegador real (Chromium) sobre el backend real y el build de
  producción, **cinco sesiones a la vez** (MLUIS en celular 390×844,
  EVENTURA y JSERNA en escritorio, QJOSEPH en celular, JOLARTE): 57
  comprobaciones, 0 fallas, dos corridas limpias seguidas. Incluye abrir el
  caso desde la hoja, notificación y mención con enlace, "está
  escribiendo", foto, edición simultánea (409 sin pisar), movimiento ATE
  CENTRAL → CANGALLO rechazado y CANGALLO → ATE CENTRAL aprobado, informe
  sin OT devuelto y reenviado, visto bueno y cierre, segundo caso con
  solución en la misma sede y OT, corte de red y reconexión sin duplicados,
  ventana propia, 401 sin sesión, 403 a quien no tiene la autoridad (incluido
  el administrador) y sin scroll horizontal en celular.
- Tiempos medidos en ese E2E (local): un comentario o una foto de una
  persona aparece en la pantalla de otra en ~0,8 s; una decisión ~2,1–2,7 s
  contando los clics del panel; al volver la red se pone al día en 0,1–3,3 s;
  `GET /api/casos/{id}` mediana 10–12 ms.
- Con la página controlada por el service worker de la PWA (como en un
  celular con la app instalada) el stream funciona igual: 5 comentarios
  seguidos llegaron en ~0,8 s cada uno, lo mismo que sin service worker.

## 11. Límites conocidos

- No se probó todavía a través de Tailscale Funnel ni en celulares reales:
  el stream SSE usa HTTP normal (sin WebSocket) y `X-Accel-Buffering: no`;
  si un proxy lo retuviera, la pantalla igual se pone al día al reconectar.
- "Está escribiendo" y el aviso inmediato viven en la memoria del proceso
  (un solo uvicorn); con más de un proceso los cambios igual llegan por el
  respaldo de 10 s.
- La OT se escribe a mano. Desde 2026-11-25, al escribirla y en «Datos del caso» se ve la ficha de esa OT
  tal como está en el sistema de Garantías (solo lectura, mismo lector que el almacén: docs/ALMACEN_REPUESTOS.md).
  Apagado o caído, no se muestra nada. No se cruzan listas de Garantías: filtran con texto SQL desde el navegador.
- Los comentarios y las fotos del caso no se editan ni se borran (es la
  auditoría). Cambiar la observación en la hoja después de abrir el caso no
  cambia la copia guardada en el caso (`observacion_origen_json`).

## 12. Manual breve para el equipo

1. En la hoja del modelo con **⚠ Observación**, toca **📋 Abrir caso**: se
   abre en su propia ventana con la observación y su foto. Si ya existe,
   el botón dice **📋 Caso #N · estado** y lo abre.
2. **Casos** en el menú: "Me toca" muestra lo que espera una decisión tuya
   (también llega a la campana 🔔).
3. En el caso: los botones de arriba son las decisiones que te
   corresponden ahora. Las que piden motivo no se confirman sin escribirlo.
4. **Editar datos** para completar código, cantidad, sedes y motivo (o
   prioridad/responsable si eres la autoridad; solución y OT si eres
   informes).
5. **📷 Agregar foto** para sumar evidencia; **Actividad** para comentar.
   Escribe `@` para mencionar a alguien.
6. Todo lo que hagan los demás aparece solo. Si ves el aviso amarillo de
   conexión, no hace falta recargar: se reconecta solo.
7. **↗ Abrir en ventana propia** deja el caso en una ventana aparte para
   trabajar al lado del visor del packing.
