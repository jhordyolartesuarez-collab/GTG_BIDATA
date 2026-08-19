# INFRASTRUCTURE_DECISION_RECORD.md — Decisión propuesta de infraestructura, PWA y experiencia tipo Excel (Etapa 8, 2026-08-05)

**Documento de decisión propuesta. Nada de lo aquí descrito fue implementado, instalado ni configurado.** Complementa `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md`, `docs/PWA_AND_NATIVE_APP_OPTIONS.md`, `docs/EXCEL_LIKE_EDITING_PLAN.md` y `docs/VISUAL_IDENTITY_PROPOSAL.md` — este documento es el resumen ejecutivo y la decisión consolidada. Clasificación de cada punto: **CONFIRMADO** / **PROPUESTO** / **PENDIENTE DE DECISIÓN** / **DESCARTADO**.

## 1. Verificación de integridad al iniciar esta evaluación (CONFIRMADO)

Hashes SHA-256 verificados en modo lectura antes de leer un solo archivo de código:

| Archivo | Hash | Coincide con el esperado |
|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | Sí |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | Sí |

`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `VITE_ENABLE_REAL_SAVE=false`, `POST /api/save/commit` → `503` — verificados en `.env`/`frontend/.env.local` el 2026-08-05, sin cambios respecto al cierre de la Etapa 7.

## 2. Servidor DESKTOP-QSRKNNO como servidor operativo (sección 15 del encargo)

### 2.1 Requisitos para operación continua (PROPUESTO)

- Evitar suspensión/hibernación automática (configuración de energía de Windows — plan "Alto rendimiento" o "Equilibrado" con suspensión desactivada para el equipo, no solo para la pantalla).
- Backend y frontend (compilado, ver `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` sección 10) como **servicios de Windows** con inicio automático y reinicio automático ante fallo (`sc.exe failure` o NSSM/WinSW como envoltorio, ya que `uvicorn`/Node no son servicios de Windows nativos por sí mismos) — hoy son procesos manuales lanzados por `scripts/start_development.ps1`, adecuado para desarrollo, **no** para operación de servidor 24/7.
- `cloudflared` como servicio de Windows (nativo, ver `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` sección 8.1).
- Actualizaciones de Windows: configurar para no reiniciar automáticamente en horario de uso, o al menos garantizar que los servicios anteriores se reinicien solos tras un reinicio del sistema (ya cubierto si están correctamente registrados como servicios).
- Antivirus: si es Windows Defender u otro, agregar exclusiones para `backups/`, `temp/`, y los binarios de `backend/.venv`/`node_modules` si se observan falsos positivos o bloqueos del reemplazo atómico de archivos (riesgo ya documentado en `docs/ARQUITECTURA_PROPUESTA.md` sección 11: "antivirus bloqueando el reemplazo del archivo... observado como riesgo real en entornos Windows corporativos").
- Usuario de servicio: una cuenta de Windows dedicada (no la cuenta personal del administrador) con permisos exactos sobre las rutas necesarias (Excel, `backups/`, `temp/`, `logs/`, `data/`) — principio de mínimo privilegio, **PENDIENTE DE DECISIÓN** (requiere que el usuario decida si vale la pena frente a la simplicidad de usar su propia cuenta para un solo administrador).
- Espacio en disco: monitorear — cada backup es una copia completa del XLSM (~6.75 MB hoy), y la política de retención ya diseñada (`BACKUP_RETENTION_COUNT=20`, `BACKUP_RETENTION_DAYS=90`) limita el crecimiento, pero **`retention_service.py` solo lista candidatos, no borra nada automáticamente todavía** (`docs/SAFE_SAVE_PIPELINE.md` no lo menciona como conectado) — confirmar antes de operar largo plazo sin supervisión.
- UPS: recomendado si el corte eléctrico durante un reemplazo real es un riesgo aceptado del negocio — hoy no es crítico porque `WRITE_ENABLED=false` (nada se reemplaza todavía), mismo ejercicio de decisión propuesto pero no urgente hasta habilitar escritura real.

### 2.2 Riesgos ya documentados por el propio proyecto, relevantes para operar como servidor

- **Archivo Excel abierto por Microsoft Excel** (un humano editándolo a mano mientras el backend intenta leerlo/escribirlo): `integrity_service.check_source_health` ya detecta bloqueo por otro proceso (`docs/SAFE_SAVE_PIPELINE.md` sección 8) — la lectura seguiría funcionando (openpyxl en modo lectura tolera archivos abiertos en muchos casos), la escritura debe bloquearse (ya es la lógica prevista, aunque no ejercitada hoy porque no hay escritura real).
- **Riesgo OneDrive:** ya documentado como incidente real observado (Etapa 4, ver `docs/SAFE_SAVE_PIPELINE.md` sección 19) — el hash del XLSM cambió sin edición de datos, patrón compatible con sincronización de OneDrive. **PENDIENTE DE DECISIÓN**: confirmar si `BD_MEJORADA`/la carpeta del Excel están bajo sincronización de OneDrive en `DESKTOP-QSRKNNO`, y si es así, excluirla explícitamente mientras dure cualquier operación de escritura real futura — ya listado como condición 4 de la sección 24 de `docs/SAFE_SAVE_PIPELINE.md`, sin resolver todavía.
- **Salud de ZK/XLSM:** ya expuesta vía `GET /api/status/technical` (sin revelar hash completo ni ruta absoluta, `docs/AUTHENTICATION.md`/CLAUDE.md) — reutilizable tal cual para monitoreo remoto.

### 2.3 ¿Es suficiente DESKTOP-QSRKNNO?

- **Un administrador, uso ocasional remoto:** sí, sin reservas — es exactamente el caso de uso actual.
- **Uso diario:** sí, siempre que se resuelvan los puntos operativos de la sección 2.1 (servicios de Windows con reinicio automático, energía, antivirus) — hoy la app se opera manualmente con scripts, adecuado para pruebas, no para depender de ella todos los días sin supervisión.
- **Varios usuarios futuros concurrentes:** el lock de aplicación (`docs/SAFE_SAVE_PIPELINE.md` sección 7) ya soporta rechazar una segunda escritura concurrente, pero **nunca se probó con más de un administrador real simultáneo** (`docs/SAFE_SAVE_PIPELINE.md` sección 24, condición 2, sigue sin cumplirse) — la lectura escala bien (caché en memoria, ya con locks de recarga corregidos en la Etapa 6), la escritura concurrente real es la parte sin validar. **PENDIENTE DE DECISIÓN/VALIDACIÓN** antes de asumir varios usuarios simultáneos.

## 3. Modelo de disponibilidad (sección 16 del encargo, CONFIRMADO por el diseño actual)

| Condición | Consecuencia | ¿Ya está bien manejado en el código actual? |
|---|---|---|
| `DESKTOP-QSRKNNO` apagada | La aplicación entera no está disponible (local ni remota) | Sí, es inherente a la arquitectura (un solo servidor, por requisito explícito del usuario) |
| Sin Internet en el servidor | La aplicación remota no está disponible (local seguiría funcionando si alguien está físicamente en la red) | Sí, inherente al diseño de túnel saliente |
| El túnel (`cloudflared`) cae | El dominio no llega al servidor, error de borde en Cloudflare | Se recupera solo si está como servicio de Windows (sección 2.1) |
| El backend cae | El frontend no puede operar con datos (mostraría errores `SIN_CONEXION`, ya manejado por `frontend/src/api/client.ts`) | Sí, el manejo de error ya existe; falta el reinicio automático del proceso (servicio de Windows) |
| El frontend cae | La API seguiría respondiendo (si se sirve por separado) pero nadie podría usarla sin interfaz — con la recomendación de un solo proceso (sección 10 de `REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md`) ambos caen juntos, simplificando el diagnóstico | Depende de la decisión de arquitectura de publicación (pendiente) |
| Excel bloqueado por otro proceso | Lectura puede continuar; escritura debe bloquearse | Ya diseñado (`integrity_service.check_source_health`), no ejercitado en producción real todavía porque no hay escritura real |
| ZK no disponible | Altas/ediciones que requieran VIGENTE deben bloquearse | **Ya implementado y probado** — regla de negocio confirmada desde la Etapa 3, `vigente_service` bloquea si no puede determinar VIGENTE |

**Monitoreo y mensajes al usuario (PROPUESTO):** `GET /api/status/technical` ya es la base correcta — se propone un monitoreo externo simple (health-check periódico desde Cloudflare o un servicio externo gratuito tipo UptimeRobot apuntando a un endpoint público no sensible) que avise por correo/notificación si el túnel deja de responder, ya que hoy no existe ninguna alerta activa, solo observación manual vía `check_status.ps1`.

## 4. Seguridad de la publicación (sección 17 del encargo) — mapeo capa por capa

| Capa | Estado | Detalle |
|---|---|---|
| HTTPS | PROPUESTO, vía Cloudflare | Sin trabajo de certificados propio |
| Proxy (Cloudflare) | PROPUESTO | Ver `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` sección 8 |
| Autenticación interna | **CONFIRMADO, ya implementada** | `auth_service.py`, scrypt, sesiones opacas, bloqueo por fuerza bruta — sin cambios necesarios para publicar |
| MFA opcional | PENDIENTE DE DECISIÓN | Cloudflare Access, ver sección 8.6 de `REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` |
| Rate limiting | PROPUESTO (borde) + **CONFIRMADO (aplicación, ya existe)** | Ver sección 8.5 del mismo documento |
| Protección de login / bloqueo temporal | **CONFIRMADO, ya implementada** | `MAX_LOGIN_ATTEMPTS=5`, `LOGIN_LOCKOUT_MINUTES=15` |
| Cookies seguras | **Parcialmente CONFIRMADO** | `HttpOnly`/`SameSite=Lax` ya correctos; `Secure=true` es un cambio de configuración de un solo valor para el entorno publicado (PROPUESTO, no de código) |
| CSRF | **CONFIRMADO, ya cubierto** | Por `SameSite=Lax` + arquitectura de un solo origen (ver sección 7 de `REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md`) — condicionado a mantener un solo origen |
| CORS | **CONFIRMADO, ya correcto** | Lista explícita de orígenes, nunca `"*"` con credenciales |
| Content Security Policy | **Falta, PROPUESTO** | No hay ninguna cabecera CSP configurada hoy en `backend/app/main.py` — a añadir como middleware antes de publicar (trabajo de backend pequeño y bien acotado) |
| X-Frame-Options / frame-ancestors | **Falta, PROPUESTO** | Mismo caso que CSP — evita que la app se incruste en un iframe malicioso (clickjacking) |
| Referrer-Policy | **Falta, PROPUESTO** | Cabecera simple, bajo costo |
| Permissions-Policy | **Falta, PROPUESTO** | Deshabilitar cámara/micrófono/geolocalización explícitamente, ninguno se usa |
| HSTS | PROPUESTO, vía Cloudflare (o cabecera propia) | Cloudflare puede aplicarlo a nivel de borde una vez el dominio esté en HTTPS estable |
| Protección contra subida maliciosa | **N/A hoy** | No hay endpoints de subida de archivos en el backend actual (el "pegado" es texto plano vía JSON, no `multipart/form-data`) — sin superficie de ataque de este tipo todavía |
| Límite de payload | **Falta, PROPUESTO** | FastAPI/Starlette no limita el tamaño de body por defecto — a definir un límite razonable (p. ej. unos pocos MB) antes de publicar, para evitar abuso con pegados enormes |
| Logs de acceso | **CONFIRMADO (aplicación)** + PROPUESTO (borde vía Cloudflare) | `logs/backend.log` ya existe; Cloudflare añade una capa de borde separada |
| Alertas | PROPUESTO | Ver sección 3 de este documento |
| Ocultar rutas internas | **CONFIRMADO, ya correcto** | Todo detrás de `require_admin` salvo lo explícitamente público |
| No exponer Swagger públicamente | **PENDIENTE DE DECISIÓN** | Hoy `/docs`/`/openapi.json` son públicos (confirmado en `backend/tests/test_authorization.py::PUBLIC_ENDPOINTS`) — en desarrollo local es útil; en producción publicada, decidir si se restringe (p. ej. protegerlo también con `require_admin`, o bloquearlo a nivel de Cloudflare Access) |
| No exponer SQLite/backups/temporales/Excel | **CONFIRMADO, ya correcto** | Ninguna ruta del backend sirve archivos crudos de `data/`, `backups/`, `temp/`, ni el propio Excel — todo pasa por endpoints JSON tipados |
| No publicar puertos internos directamente | **PROPUESTO** | Ver sección 8.8 de `REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` |
| No confiar en validaciones del frontend | **CONFIRMADO, ya es el principio rector del proyecto** | `docs/FRONTEND_ARCHITECTURE.md` sección 1: toda regla real vive en el backend |

## 5. Backups y acceso remoto (sección 18 del encargo)

El acceso remoto **no cambia** el pipeline de guardado seguro ya diseñado (`docs/SAFE_SAVE_PIPELINE.md`) — sigue siendo el mismo backend, en la misma máquina, con el mismo lock/backup/verificación/reemplazo atómico. Lo que sí cambia es el **riesgo de red** durante una operación:

- **Corte de Internet durante un dry-run:** el dry-run corre íntegramente en el servidor (`safe_save_service.execute` sobre `DRY_RUN_TARGET_PATH`); si el navegador remoto pierde conexión a mitad del proceso, la operación en el servidor continúa o falla de forma independiente (no depende de que el cliente siga conectado) — el resultado queda en el historial (`operations`) para consultarlo después, ya así por diseño.
- **Reintento del navegador / doble clic:** ya cubierto por el diseño de preview inmutable de un solo uso (`preview_service.consume`, `UPDATE ... WHERE consumed=0` atómico) — un segundo clic sobre el mismo preview ya consumido fallaría explícitamente, no ejecutaría la operación dos veces. **Ya CONFIRMADO como resuelto**, sin relación con si el acceso es local o remoto.
- **Replay de preview / preview expirado:** ya cubierto (`PREVIEW_EXPIRE_MINUTES=30`, validación de hash de origen/ZK en cada uso) — un preview viejo reenviado por un navegador con mala conexión fallaría con `PREVIEW_EXPIRED` o `VALIDATION_FAILED`, nunca se ejecutaría con datos obsoletos.
- **Cambio externo del Excel durante la operación:** ya cubierto (`_assert_unchanged`, aborta con `CONCURRENT_SOURCE_CHANGE`) — sin relación con el origen de la petición.
- **Sesión abandonada remota:** la sesión expira igual que localmente (`SESSION_EXPIRE_MINUTES=480`) — el acceso remoto no introduce un riesgo nuevo aquí, salvo el riesgo humano de dejar una sesión abierta en un dispositivo compartido, que Cloudflare Access (sección 8.6 del otro documento) mitigaría con una capa de autenticación adicional más corta si se configura así.
- **Confirmación al usuario:** ya existe en el frontend (el flujo de dry-run muestra explícitamente el resultado antes de cualquier acción posterior) — sin cambios necesarios.

**Conclusión: el pipeline de guardado seguro ya fue diseñado pensando en fallos parciales y concurrencia — el acceso remoto no exige rediseñarlo, solo se apoya en garantías que ya existen.** No se habilita commit en ningún escenario de este documento.

## 6. RECOMENDACIÓN PRINCIPAL

| Aspecto | Decisión propuesta |
|---|---|
| Servidor | `DESKTOP-QSRKNNO`, como servicios de Windows (backend + `cloudflared`), no como procesos manuales |
| Publicación | Cloudflare Tunnel (`cloudflared` como servicio), sin abrir puertos |
| Dominio | Dominio propio del usuario, gestionado en Cloudflare (DNS delegado), p. ej. `bd-mejorada.<dominio>` |
| Seguridad | HTTPS vía Cloudflare + autenticación interna ya existente + Cloudflare Access (MFA) recomendado activar + cabeceras de seguridad pendientes (CSP/X-Frame-Options/Referrer-Policy/Permissions-Policy) añadidas al backend + `AUTH_COOKIE_SECURE=true` en producción |
| Frontend | Compilado (`npm run build`) servido por el propio FastAPI bajo `/`, nunca Vite dev server en producción |
| API | Mismo backend actual, bajo `/api/*`, mismo origen que el frontend (sin CSRF nuevo que construir) |
| PWA | Sí, con `vite-plugin-pwa`, cacheo exclusivo del shell, `NetworkOnly` para toda ruta `/api/*` |
| Aplicación seminativa | No todavía — solo PWA; reevaluar Capacitor si aparece una necesidad nativa concreta |
| Grilla tipo Excel | AG Grid Community, integrada sobre los servicios de auditoría/pegado ya existentes, en fases (ver `docs/EXCEL_LIKE_EDITING_PLAN.md` sección 6) |
| Diseño visual | Paleta y tipografía de `docs/VISUAL_IDENTITY_PROPOSAL.md`, aplicada primero al login y sidebar, luego al resto |
| Operación | Servicios de Windows con reinicio automático, exclusiones de antivirus donde corresponda, monitoreo básico del túnel |
| Backups | Sin cambios al pipeline ya diseñado — sigue aplicando íntegro con acceso remoto |
| Monitoreo | `GET /api/status/technical` + verificación externa simple del túnel (health-check periódico) |

## 7. PLAN B

**Cuándo se usaría:** si Cloudflare deja de ser aceptable (política interna, límites de plan gratuito superados, preferencia posterior del usuario) o si aparece una necesidad de administración remota de la propia PC (no solo de la app) que justifique una red privada.

**Qué cambia:** un VPS pequeño actuando solo como proxy TLS hacia `DESKTOP-QSRKNNO` vía un túnel privado (WireGuard/Tailscale) — nunca como servidor del Excel. Tailscale pasa de "descartado como mecanismo de publicación" a "adoptado como transporte privado del Plan B", un uso distinto y coherente con sus fortalezas reales.

**Costos y riesgos:** ~US$4-10/mes de VPS, gestión propia de certificados (Let's Encrypt), un componente adicional que mantener y parchar, un punto de fallo/ataque nuevo que no existe con Cloudflare Tunnel.

## 8. NO RECOMENDADO

| Alternativa | Razón del descarte |
|---|---|
| Tailscale Serve/Funnel como mecanismo principal de publicación | Exige instalar Tailscale en cada dispositivo cliente (Serve) o carece del WAF/Access de Cloudflare (Funnel) — no resuelve el requisito de "enlace convencional sin instalar nada" tan bien como Cloudflare Tunnel |
| Reverse proxy con apertura de puertos | Incompatible con CGNAT, mantenimiento manual de certificados, mayor superficie expuesta directamente |
| VPS como servidor principal (con acceso directo al Excel) | Viola el requisito de que el backend que edita el Excel viva solo en `DESKTOP-QSRKNNO`; expondría la carpeta compartida a más riesgo |
| Dos subdominios (`app.`/`api.`) | Rompe la defensa CSRF actual basada en `SameSite=Lax` sin necesidad real, obligando a construir CSRF nuevo |
| Vite dev server en producción | Sin optimizar, sin caché, expone mensajes de desarrollo |
| Capacitor/app nativa ahora | Ninguna necesidad nativa concreta identificada hoy; PWA cubre todo lo pedido |
| Handsontable para la grilla | Licencia comercial de pago para uso comercial |
| Habilitar `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` como parte de esta etapa | Fuera de alcance explícito de este encargo; además las condiciones de la sección 24 de `docs/SAFE_SAVE_PIPELINE.md` siguen sin cumplirse todas |

## 9. FASES FUTURAS PROPUESTAS (sección 22 del encargo, orden razonable, sin ejecutar)

- **Fase A:** mejorar experiencia tipo Excel (prueba de concepto AG Grid → grilla real conectada a `preview-edit` multi-fila).
- **Fase B:** convertir el frontend en PWA (shell cacheado, `NetworkOnly` para datos).
- **Fase C:** preparar build de producción local (FastAPI sirviendo `dist/`, cabeceras de seguridad, `AUTH_COOKIE_SECURE` condicionado por entorno).
- **Fase D:** configurar servicios de Windows (backend, `cloudflared`) con reinicio automático.
- **Fase E:** configurar Cloudflare Tunnel y dominio (una vez el usuario decida dominio y active Cloudflare Access si corresponde).
- **Fase F:** endurecimiento de seguridad (CSP, X-Frame-Options, Referrer-Policy, Permissions-Policy, límite de payload, decisión sobre Swagger público).
- **Fase G:** pruebas remotas (login/dashboard/edición/dry-run desde una red externa real, verificación de cookies/CSRF/rate limiting en condiciones reales).
- **Fase H:** evaluar Capacitor (solo si para entonces existe una necesidad nativa concreta).

No se altera la numeración de las Etapas 1-7 ya ejecutadas ni de la Etapa 8 (esta evaluación) — estas fases serían trabajo posterior, a numerar formalmente cuando el usuario autorice iniciar cada una.

## 10. ESTIMACIÓN DE COMPLEJIDAD (sección 23 del encargo)

| Frente | Complejidad | Dependencias/riesgos principales |
|---|---|---|
| Publicación remota (Cloudflare Tunnel + dominio) | **Media** | Depende de que el usuario adquiera/gestione un dominio; requiere convertir backend/frontend en servicios de Windows |
| PWA | **Baja-media** | Dependencia madura (`vite-plugin-pwa`); el cuidado real está en no cachear nunca datos, no en la mecánica de instalación |
| Experiencia Excel Nivel 2 | **Alta** | Depende de una prueba de concepto de licencia/accesibilidad de AG Grid antes de comprometerse; la integración con servicios ya existentes reduce el riesgo de negocio, pero la superficie de UI (navegación de teclado, selección de rango, deshacer de lote) es intrínsecamente compleja |
| Capacitor | **Media-alta** (si se activara) | Dos pipelines de build/firma, dependencia de revisión de tiendas — hoy no se recomienda iniciar |
| App nativa completa | **Muy alta** | Reescritura completa de UI — descartada, no se estima en detalle por no ser una opción viable |
| Diseño visual | **Baja** | Es principalmente aplicar tokens ya definidos sobre componentes ya existentes, no un rediseño estructural |
| Endurecimiento de seguridad | **Baja-media** | Cabeceras HTTP son cambios acotados; la decisión sobre Swagger público y el usuario de servicio dedicado son las piezas que requieren juicio, no solo código |
| Pruebas remotas | **Media** | Requiere acceso real desde fuera de la red local del usuario (un dispositivo con datos móviles, por ejemplo) — no es solo trabajo de código, es trabajo de verificación manual dedicada |
| Operación como servicio de Windows | **Media** | NSSM/WinSW no están en el proyecto todavía; requiere pruebas de reinicio real (apagar y prender la PC) antes de confiar en la recuperación automática |

No se prometen fechas — no hay evidencia suficiente en este momento (dependencias externas como la adquisición del dominio, o la decisión sobre MFA, no están bajo el control del desarrollo en sí) para comprometer un cronograma responsable.

## 11. RIESGOS

- Publicar sin activar Cloudflare Access deja la superficie de login como única defensa de perímetro — aceptable hoy (`WRITE_ENABLED=false`, nada se puede dañar realmente), pero debe reevaluarse **antes** de habilitar escritura real.
- El antivirus/Windows Update pueden interrumpir servicios sin aviso si no se configuran exclusiones/ventanas de mantenimiento explícitas.
- El riesgo de OneDrive (sección 2.2) sigue sin resolver — no es nuevo de esta etapa, pero se vuelve más relevante cuanto más se dependa de la disponibilidad continua del servidor.
- La concurrencia multiusuario real (más de un administrador editando a la vez) sigue sin probarse contra el sistema real — riesgo latente si "usuarios futuros" se materializa antes de esa prueba.
- AG Grid Community podría no cubrir alguna función específica sin verificarlo primero con una prueba de concepto — riesgo de descubrir a mitad de camino que hace falta la versión Enterprise (de pago) para algo puntual.

## 12. DECISIONES QUE DEBERÁ TOMAR EL USUARIO (sección 24 del encargo, priorizada)

1. **Cloudflare Tunnel: sí/no** — condiciona todo lo demás de publicación.
2. **Dominio propio: sí/no, y cuál** — sin esto, Cloudflare Tunnel solo puede usar un subdominio efímero `*.trycloudflare.com`.
3. **Cloudflare Access adicional (MFA): sí/no** — recomendado, pero es una decisión del usuario, no técnica pura.
4. **PWA: sí/no, y cuándo** — bajo riesgo, se puede decidir independientemente del resto.
5. **Capacitor: ahora o después** — recomendación de este documento es "después", el usuario puede no estar de acuerdo.
6. **Nivel de experiencia tipo Excel deseado ahora** — Nivel 1 (solo apariencia) vs. Nivel 2 completo (con AG Grid) tienen esfuerzos muy distintos.
7. **Nombre/subdominio exacto** — `bd-mejorada.<dominio>` vs. `productos.<dominio>` vs. otro.
8. **Disponibilidad requerida realmente** — ¿es aceptable que la app no esté disponible si se apaga la PC por la noche, o se espera disponibilidad 24/7 real (lo que implica UPS y política de energía más estricta)?
9. **Política de apagado/reinicio del servidor** — define si los servicios de Windows con reinicio automático son suficientes o si además se necesita un UPS.
10. **Usuarios futuros** — ¿sigue siendo un solo administrador indefinidamente, o hay un horizonte concreto de más usuarios? Cambia si vale la pena probar concurrencia multiusuario ahora o después.
11. **MFA** — mismo punto que 3, pero como decisión explícita independiente (Access puede activarse sin lo demás).
12. **Diseño visual propuesto** — aprobar/ajustar la paleta y el uso de "Cogito, ergo sum" antes de aplicarlo a cualquier componente.

## 13. VERIFICACIÓN FINAL (sección 26 del encargo)

1. No se instaló Cloudflare. **Confirmado.**
2. No se instaló Tailscale. **Confirmado.**
3. No se abrieron puertos. **Confirmado.**
4. No se configuró DNS. **Confirmado.**
5. No se accedió a producción (`\\192.168.2.30\...`). **Confirmado — nunca se intentó resolver esa ruta.**
6. No se activó escritura real. **Confirmado — `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen en `false`.**
7. `POST /api/save/commit` sigue deshabilitado. **Confirmado — sin cambios de código en `backend/app/api/routes/save.py`.**
8. No se cambió el frontend. **Confirmado — cero archivos de `frontend/src` tocados en esta etapa.**
9. No se cambió el backend. **Confirmado — cero archivos de `backend/app` tocados en esta etapa.**
10. Hashes finales — ver sección 14.
11. Comparación con los esperados — ver sección 14.
12. Documentos creados — ver sección 15.
13. Documentos modificados — ver sección 15.
14. Decisiones pendientes — ver sección 12.
15. **Detenido — ninguna acción de infraestructura ejecutada.**

## 14. Hashes finales (recalculados al cerrar esta evaluación)

| Archivo | Hash final | Coincide |
|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | Sí, idéntico al inicial |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | Sí, idéntico al inicial |

## 15. Documentos creados y modificados en esta etapa

**Creados:** `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md`, `docs/PWA_AND_NATIVE_APP_OPTIONS.md`, `docs/EXCEL_LIKE_EDITING_PLAN.md`, `docs/VISUAL_IDENTITY_PROPOSAL.md`, `docs/INFRASTRUCTURE_DECISION_RECORD.md` (este archivo).

**Modificados:** `ESTADO_PROYECTO.md` (nueva sección "ETAPA 8"), `CLAUDE.md` (referencia breve a esta evaluación, sin alterar ninguna regla de negocio ni restricción existente).

**No modificados:** ambos Excel, todo `backend/app/**`, todo `frontend/src/**`, `.env`, `frontend/.env.local`, cualquier script operativo existente.

## 16. Próximo paso recomendado

Ninguno de los siguientes se ejecuta sin autorización explícita adicional del usuario, uno a la vez: (1) resolver las 12 decisiones de la sección 12; (2) recién con esas respuestas, iniciar la Fase A (Excel-like editing) o la Fase C (build de producción) — ambas son de bajo riesgo y no dependen del dominio/Cloudflare, así que podrían adelantarse independientemente de cuándo se decida publicar remotamente.
