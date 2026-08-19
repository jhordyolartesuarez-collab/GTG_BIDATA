# REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md — Evaluación de publicación remota (Etapa 8, 2026-08-05)

**Documento de análisis y decisión propuesta. No implementado. No instala ni configura nada de lo aquí descrito.** Clasificación de cada punto: **CONFIRMADO** (ya cierto hoy, verificado en código) / **PROPUESTO** (recomendación de este documento, no ejecutada) / **PENDIENTE DE DECISIÓN** (requiere que el usuario elija) / **DESCARTADO** (evaluado y rechazado, con razón).

Este documento asume como ciertos los hallazgos de la Etapa 8 (ver `docs/INFRASTRUCTURE_DECISION_RECORD.md` para el resumen ejecutivo y la decisión consolidada). Ninguna acción de infraestructura se ejecutó para producir este análisis.

## 1. Punto de partida real (CONFIRMADO, verificado en código el 2026-08-05)

- Backend FastAPI, un solo proceso, `uvicorn`, sin réplicas, sin balanceador. Escucha en `127.0.0.1:8000` (`backend/app/core/config.py::APP_HOST`).
- Frontend Vite **en modo desarrollo** (`npm run dev`), nunca compilado a `dist/` para servirse en producción todavía (aunque `npm run build` existe y funciona, ver `docs/ETAPA7_ACCEPTANCE_REPORT.md` sección 9: "Build: exitoso, 484 KB JS / 143 KB gzip").
- Autenticación real de un solo administrador: cookie de sesión opaca `HttpOnly`, `SameSite=Lax`, `Secure=false` (adecuado para HTTP local, **no** para publicación real — ver sección 6).
- CORS (`backend/app/main.py`): `allow_origins` = lista explícita (`CORS_ORIGINS` + `FRONTEND_ORIGIN`), `allow_credentials=True`, `allow_methods=["GET","POST"]`, `allow_headers=["*"]`. Nunca `"*"` en orígenes (correcto, porque `allow_credentials=True` con `"*"` es inválido por especificación y además inseguro).
- `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `VITE_ENABLE_REAL_SAVE=false`, `POST /api/save/commit` → siempre `503 WRITE_DISABLED`. Verificado de nuevo en esta sesión (ver sección 3 de `docs/INFRASTRUCTURE_DECISION_RECORD.md`).
- No existe ningún archivo de PWA (`manifest.json`, service worker) ni ninguna librería de grilla de terceros en `frontend/package.json` — confirmado por inspección directa el 2026-08-05 (Glob sin resultados).
- No hay ningún mecanismo de túnel, proxy inverso, ni configuración de dominio en el repositorio. No hay `Dockerfile`, no hay configuración de IIS/nginx/Caddy.
- El proyecto **no es un repositorio Git** (confirmado: `git status` falla con "not a git repository"). Esto es relevante para cualquier estrategia de despliegue basada en CI/CD desde un repositorio remoto — hoy no aplicaría sin inicializar Git primero (decisión aparte, no cubierta por este documento).

## 2. Necesidad del usuario (reformulada, sin inventar requisitos)

Acceso remoto tipo `https://bd-mejorada.dominio.com`, desde PC y celular, sin depender obligatoriamente de instalar Tailscale en cada dispositivo cliente, con HTTPS válido, login, e instalación opcional como PWA. La escritura real sobre el Excel sigue exclusivamente en `DESKTOP-QSRKNNO`, y el navegador nunca debe tocar el Excel ni la carpeta compartida directamente (ya es así hoy: todo pasa por el backend).

## 3. Comparación de alternativas

| Criterio | A. CF Tunnel + dominio | B. CF Tunnel + CF Access | C. Tailscale Serve | D. Tailscale Funnel | E. Reverse proxy + puertos abiertos | F. VPS externo | G. Frontend externo + túnel al backend |
|---|---|---|---|---|---|---|---|
| Enlace convencional sin instalar nada en el cliente | Sí | Sí (+login de Cloudflare Access antes del de la app) | **No** — requiere el dispositivo en la tailnet | Sí (Funnel expone sin tailnet) | Sí | Sí | Sí |
| Dominio propio con HTTPS | Sí (gratis vía Cloudflare) | Sí | No (dominio `*.ts.net`) | Parcial (`*.ts.net` o dominio propio con más trabajo) | Sí (requiere certificado, p. ej. Let's Encrypt) | Sí | Sí |
| Apertura de puertos en el router | **No** | **No** | No | No | **Sí** (bloqueante para muchas redes CGNAT) | No (el VPS ya es público) | Depende del túnel elegido |
| Compatible con CGNAT / IP dinámica | Sí | Sí | Sí | Sí | **No**, salvo DDNS + reenvío, y CGNAT lo impide directamente | Sí | Sí |
| Cookies `HttpOnly`/`SameSite=Lax` sin cambios | Sí (mismo origen si se usa `/api` bajo el mismo dominio) | Sí, más una capa de auth adicional antes | Sí | Sí | Sí | Sí | **Requiere revisar** — si frontend y backend quedan en dominios distintos, `SameSite=Lax` dejaría de bastar (ver sección 7) |
| CSRF | Cubierto por `SameSite=Lax` de un solo origen (ya documentado como decisión consciente en `docs/AUTHENTICATION.md` sección 9) | Igual que A, más Access como capa perimetral | Igual que A | Igual que A | Igual que A | Igual que A | **Requiere token CSRF explícito** si se separan dominios |
| Rate limiting / fuerza bruta en la capa de red | Cloudflare lo ofrece gratis (reglas WAF básicas) | Cloudflare + Access (MFA/lista de correos) | No (red privada, no expuesta a Internet en general) | Limitado (sin WAF de Cloudflare) | Depende de lo que configures tú mismo (nginx/Caddy + fail2ban) | Depende del VPS | Depende de cada mitad |
| Doble autenticación (perímetro + app) | Opcional (con Access) | **Sí, nativo** | No | No | No, salvo agregarlo tú mismo | No, salvo agregarlo tú mismo | Depende |
| Exposición directa de FastAPI/Vite a Internet | No (el túnel es la única entrada) | No | No (privado a la tailnet salvo Funnel) | Si Funnel, sí queda expuesto igual que un túnel público | **Sí**, si no hay proxy intermedio bien configurado | El VPS mismo está expuesto (mitigar con firewall) | El backend local sigue detrás del túnel elegido |
| Dependencia de la PC servidor encendida | Sí (todas las alternativas dependen de `DESKTOP-QSRKNNO` porque ahí vive el Excel) | Sí | Sí | Sí | Sí | **Solo si el VPS es puro proxy hacia la PC** — si no, se vuelve F+G sin necesidad | Sí (el backend real sigue local) |
| Necesidad de instalar cliente en el dispositivo que **navega** | No | No | **Sí** (Tailscale en cada dispositivo cliente) | No | No | No | No |
| Costo | Gratis (dominio aparte, ~$10-15/año) | Gratis + dominio; Access gratis hasta 50 usuarios | Gratis | Gratis | Gratis (dominio + certificado gratis, tu tiempo) | US$4-10/mes típico | Frontend gratis (Vercel/Netlify) + túnel gratis |
| Mantenimiento | Bajo (servicio de Windows + panel de Cloudflare) | Bajo-medio (dos paneles) | Bajo | Bajo | **Medio-alto** (renovación de certificados, firewall, DDNS) | Medio (parches del VPS, otro sistema que mantener) | Medio (dos plataformas de despliegue) |
| Riesgo de bloqueo por antivirus/firewall corporativo | Bajo (tráfico saliente HTTPS estándar, `cloudflared` es un binario firmado) | Igual que A | Bajo-medio (Tailscale usa WireGuard, algunos firewalls corporativos lo bloquean) | Igual que C | Medio (el router/firewall debe permitir explícitamente el reenvío entrante) | Bajo | Depende |
| Riesgo si `DESKTOP-QSRKNNO` se apaga | App entera cae (esperado, ver sección 16 de este documento) | Igual | Igual | Igual | Igual | Solo si el VPS depende de la PC para el Excel — sigue cayendo igual | Igual |
| Adecuado para un solo administrador hoy | Sí | Sí (algo sobredimensionado) | Parcial (obliga a instalar Tailscale, justo lo que el usuario no quiere) | Sí, pero pierde el dominio propio "bonito" salvo configurarlo aparte | Sí, pero con más trabajo de mantenimiento que el resto | Sí, pero es infraestructura adicional a pagar y mantener sin necesidad real | Sí, pero fragmenta el despliegue en dos sistemas para un solo usuario |
| Adecuado si aparecen usuarios futuros | Sí, Access permite agregar correos/IdP | **Mejor opción de la lista** para esto | Requiere que cada usuario nuevo instale Tailscale — fricción real | Mejor que C para usuarios externos, pero sin el control de acceso de Access | Sí, pero el trabajo de mantenimiento crece con la exposición | Sí | Sí |

### H. Otra alternativa considerada: Tailscale + Cloudflare Tunnel combinados

Evaluada y **DESCARTADA para el objetivo actual**: usar Tailscale solo para administración remota (RDP/SSH a `DESKTOP-QSRKNNO`) y Cloudflare Tunnel exclusivamente para la app pública no es necesario todavía — añade una segunda pieza de infraestructura sin que exista hoy una necesidad de acceso administrativo remoto a la máquina distinta del acceso a la aplicación misma. Queda documentada como opción futura si alguna vez se necesita administrar el servidor sin estar físicamente presente y sin depender de la propia app.

## 4. Por qué NO Tailscale Serve/Funnel para este caso (DESCARTADO como opción principal)

El usuario fue explícito: no quiere depender de instalar Tailscale en cada dispositivo cliente. **Tailscale Serve** expone la app solo dentro de la tailnet — exactamente lo que se quiere evitar (cada celular/PC que consulte BD_MEJORADA tendría que unirse a la red privada). **Tailscale Funnel** sí permite acceso público sin cliente, pero: (1) el dominio por defecto es `algo.tailXXXX.ts.net`, no un dominio propio, salvo configuración adicional de dominio personalizado más compleja que Cloudflare Tunnel; (2) no incluye WAF/rate limiting equivalente al de Cloudflare; (3) el usuario ya usa el patrón mental de "un enlace convencional como cualquier sitio web", que Cloudflare Tunnel + dominio propio resuelve más directamente. Tailscale sigue siendo una excelente opción para **administración** de la PC servidor (RDP/SSH remotos) — no para publicar la app en sí. **DESCARTADO como mecanismo de publicación de la app; PROPUESTO opcionalmente como acceso administrativo aparte, sin urgencia.**

## 5. Por qué NO reverse proxy con apertura de puertos (DESCARTADO)

Requiere: IP pública fija o DDNS, apertura de puertos en el router (a menudo bloqueada por el ISP si `DESKTOP-QSRKNNO` está detrás de CGNAT — muy común en conexiones residenciales/PyME en 2026), gestión manual de certificados TLS (Let's Encrypt vía `certbot`/`win-acme`, con renovación cada 90 días), y expone directamente la superficie de FastAPI/Vite a cualquier escáner de Internet salvo que el propio proxy sea impecable. Es la alternativa con más mantenimiento y más riesgo por unidad de beneficio frente a Cloudflare Tunnel, que resuelve exactamente lo mismo sin abrir un solo puerto. **DESCARTADO como opción principal.**

## 6. Por qué NO un VPS externo como frontend/backend principal (DESCARTADO para esta etapa)

El requisito no-negociable del usuario es que **el backend que modifica el Excel se ejecute exclusivamente en `DESKTOP-QSRKNNO`** (el Excel y ZK viven ahí, en una carpeta local que migrará a una ruta UNC de la misma red). Un VPS externo como servidor principal implicaría: o bien (a) el VPS accede al Excel por red (SMB hacia la LAN del usuario, exponiendo la carpeta compartida a Internet — exactamente lo que el encargo prohíbe: "el navegador nunca debe acceder directamente al Excel ni a la carpeta compartida", y un VPS con acceso SMB directo es un riesgo mayor todavía), o bien (b) el VPS es solo un proxy hacia `DESKTOP-QSRKNNO` — en cuyo caso es funcionalmente un túnel con un paso extra de mantenimiened (otro sistema operativo, otro proceso de parches, otro punto de fallo) sin ganar nada que Cloudflare Tunnel no dé ya gratis y con menos superficie propia que mantener. **DESCARTADO como pieza central; el escenario (b) queda como Plan B documentado en la sección 12 si Cloudflare deja de ser viable.**

## 7. Arquitectura de un solo origen — CONFIRMADA técnicamente, no solo por preferencia inicial

La hipótesis inicial del usuario (`https://bd-mejorada.dominio.com/` para frontend y `/api/` para backend, un solo origen) se **confirma** tras revisar el código real de autenticación:

- `docs/AUTHENTICATION.md` sección 9 ya documenta, desde la Etapa 6, que la defensa CSRF actual es enteramente `SameSite=Lax`: *"si en el futuro se necesita servir el frontend desde un dominio distinto al backend con `SameSite=None`, esta defensa deja de bastar y hay que añadir un token CSRF explícito"*. Publicar `app.dominio.com` + `api.dominio.com` (dos subdominios, dos orígenes) es exactamente ese escenario — la cookie `SameSite=Lax` **no viajaría** en las peticiones `fetch` cross-site del frontend hacia la API (mismo mecanismo, a nivel de navegador, que causó el defecto de sesión documentado y corregido en esta misma sesión para el entorno local: ver el historial de esta conversación, causa raíz "localhost vs 127.0.0.1 son sitios distintos para SameSite"). Para que dos subdominios funcionaran, habría que: cambiar `AUTH_COOKIE_SAMESITE` a `none` (requiere `Secure=true`, o sea HTTPS obligatorio — ya lo sería), y **construir un mecanismo de CSRF nuevo** (doble-submit-cookie o token de cabecera) que hoy no existe en el backend.
- Un solo origen (`/` para el frontend compilado, `/api/*` para FastAPI, ambos detrás del mismo túnel/dominio) **evita ese trabajo por completo**: la cookie sigue siendo `SameSite=Lax`, CORS dejaría de ser cross-origin en absoluto (frontend y backend comparten origen, así que ni siquiera se necesitaría la configuración de `CORSMiddleware` actual salvo para desarrollo local), y no hace falta CSRF adicional.
- Impacto comparado:

| Aspecto | Un solo origen (`/` + `/api`) | Dos subdominios (`app.` + `api.`) |
|---|---|---|
| Cookies | Sin cambios respecto a hoy | Requiere `SameSite=None` + `Secure=true` |
| CORS | Innecesario en producción (mismo origen) | Necesario, con lista de orígenes explícita |
| CSRF | Sigue cubierto por `SameSite=Lax` (sin trabajo nuevo) | **Requiere implementar un mecanismo nuevo** (trabajo de backend no trivial en una app que edita datos) |
| PWA | Un solo `manifest.json`/service worker, un solo origen que cachear | Igual de viable, pero el service worker debe declarar ambos orígenes en sus reglas de fetch |
| Caché de Cloudflare | Reglas simples por ruta (`/api/*` nunca cacheado, el resto sí) | Dos configuraciones de caché separadas |
| Despliegue | Un solo `cloudflared` con dos reglas de ingreso (`/` → frontend estático o proceso local; `/api` → backend) | Dos túneles o un túnel con más reglas, sin beneficio real aquí |
| Simplicidad operativa | Mayor | Menor, sin ganancia proporcional para un solo administrador |

**Confirmación técnica: un solo origen es la recomendación correcta, no solo la preferencia inicial del usuario — y evita construir CSRF nuevo sin necesidad real.** DESCARTADO explícitamente: separar `app.` y `api.` en subdominios distintos para esta aplicación, salvo que en el futuro se necesite un frontend público servido por una CDN externa completamente distinta del backend (escenario G) — no es el caso hoy.

## 8. Cloudflare Tunnel como opción principal — análisis detallado (PROPUESTO, no instalado)

Hipótesis evaluada:

```
Internet → dominio HTTPS → Cloudflare (borde) → Cloudflare Tunnel (cloudflared) → DESKTOP-QSRKNNO → frontend estático + backend FastAPI → XLSM/ZK locales
```

### 8.1 Instalación como servicio de Windows (PROPUESTO)

`cloudflared` soporta instalarse como servicio de Windows (`cloudflared service install`), lo que da inicio automático al arrancar el sistema y reinicio automático si el proceso muere (gestionado por el Administrador de servicios de Windows, igual que cualquier otro servicio). Esto resuelve directamente el requisito de "recuperación después de reinicio" sin scripts propios adicionales — es una capacidad nativa del propio binario, no algo que BD_MEJORADA deba construir.

### 8.2 Publicación bajo un único dominio (PROPUESTO, ver sección 7 para la justificación)

Estructura propuesta: `https://bd-mejorada.dominio.com/` sirve el frontend compilado (archivos estáticos, ver sección "Publicación del frontend" en `docs/INFRASTRUCTURE_DECISION_RECORD.md`), `https://bd-mejorada.dominio.com/api/*` enruta hacia `127.0.0.1:8000` (el backend FastAPI actual, sin cambios de código salvo servir el frontend detrás del mismo dominio — ver también sección 19 del prompt original). El archivo de configuración de `cloudflared` (`config.yml`) define reglas de ingreso por ruta — esto es configuración declarativa de Cloudflare, no requiere tocar el backend para el ruteo en sí.

### 8.3 Cookies, SameSite, Secure, CSRF (CONFIRMADO por el código actual + PROPUESTO el ajuste necesario)

- `AUTH_COOKIE_SECURE` deberá pasar a `true` en el entorno de producción publicada (HTTPS real de punta a punta gracias a Cloudflare) — hoy es `false` porque el desarrollo local es HTTP puro. Esto ya es una variable de entorno existente (`backend/app/core/config.py`), **no requiere cambio de código**, solo de configuración (`.env` de producción, nunca el `.env` de desarrollo local).
- `AUTH_COOKIE_SAMESITE=lax` se mantiene (no hace falta `none`) porque, con un solo origen (sección 7), el navegador nunca considera la petición cross-site.
- CSRF sigue cubierto por el mismo argumento de `docs/AUTHENTICATION.md` sección 9 — **sin trabajo nuevo**, siempre que se respete el origen único.

### 8.4 Encabezados de proxy e identificación de IP real (PENDIENTE DE DECISIÓN — trabajo menor de backend)

Cloudflare agrega `CF-Connecting-IP` (la IP real del visitante) y `X-Forwarded-For`. El backend actual (`auth_service.record_attempt`, `login_attempts.ip`) usa `http_request.client.host`, que **detrás de un túnel siempre sería la IP local del túnel, no la IP real del atacante** — esto degrada la utilidad del registro de intentos fallidos para fines forenses (el bloqueo por fuerza bruta seguiría funcionando igual, porque se basa en el nombre de usuario, no en la IP, pero el campo `ip` guardado dejaría de ser informativo). **Ajuste necesario, no implementado**: leer `CF-Connecting-IP` cuando esté presente y sea de confianza (es decir, solo si la petición llega realmente a través del túnel esperado — un atacante que hable directo con `127.0.0.1:8000` sin pasar por Cloudflare podría falsificar ese encabezado si el backend confiara en él ciegamente). Este es un cambio de backend pequeño y localizado (una función en `auth_service.py`/`app/api/routes/auth.py`), pendiente de decisión sobre si vale la pena antes de publicar, dado que no es bloqueante para la seguridad de la sesión en sí (solo para la calidad del log).

### 8.5 Rate limiting (PROPUESTO, en dos capas)

- **Capa de borde (Cloudflare):** reglas de WAF/rate limiting gratuitas por ruta (p. ej. limitar `POST /api/auth/login` a N intentos por IP por minuto) — configuración de Cloudflare, no de BD_MEJORADA.
- **Capa de aplicación (ya existe):** el bloqueo por fuerza bruta de `auth_service.check_lockout` (`MAX_LOGIN_ATTEMPTS=5`, `LOGIN_LOCKOUT_MINUTES=15`) sigue siendo la defensa de fondo, independiente de si Cloudflare está o no delante — **CONFIRMADO, ya implementado y probado**, no requiere cambios.

### 8.6 Cloudflare Access como capa opcional (PENDIENTE DE DECISIÓN)

Cloudflare Access añade una pantalla de autenticación **antes** de que la petición llegue siquiera a BD_MEJORADA (login con correo/OTP, Google, GitHub, etc., gratis hasta 50 usuarios). Para un solo administrador esto es doble autenticación real, sin escribir código nuevo. Trade-off: un paso extra de login en cada sesión nueva (o cada N horas, configurable), y una dependencia adicional de la cuenta de Cloudflare del usuario. **Recomendado activarlo** dado que la app puede eventualmente editar datos empresariales — es la forma más barata de MFA real sin tocar el backend. Queda como decisión del usuario (ver `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección "Decisiones pendientes").

### 8.7 Gestión del dominio, certificados, logs, salud del túnel (PROPUESTO)

- Certificados: gestionados íntegramente por Cloudflare (renovación automática, no requiere `certbot`/`win-acme` ni ninguna gestión manual).
- Logs: Cloudflare ofrece logs de acceso al borde (quién pidió qué, desde dónde, qué respuesta recibió) separados de `logs/backend.log`/`logs/frontend.log` ya existentes — dos niveles de observabilidad, útiles para distinguir "algo falló en la red" de "algo falló en la app".
- Salud del túnel: `cloudflared` expone métricas locales (`--metrics`) y el panel de Cloudflare muestra el estado del túnel (conectado/desconectado) en tiempo real.

### 8.8 Qué ocurre ante cada falla (ver también sección 15 de este documento)

- **`cloudflared` se detiene:** el dominio deja de responder (Cloudflare devuelve un error de borde, tipo 502/523), pero la PC y la app locales siguen funcionando para quien esté físicamente ahí (o vía Tailscale si se activara aparte). Con `cloudflared` como servicio de Windows, un reinicio de servicio (`Restart-Service`/reinicio automático del gestor de servicios) lo recupera solo.
- **La PC se apaga:** todo cae — el túnel no tiene nada que exponer. Ver el modelo de disponibilidad completo en la sección 15.
- **Internet se cae en `DESKTOP-QSRKNNO`:** igual, todo cae desde el punto de vista remoto (el túnel es una conexión saliente desde la PC hacia Cloudflare; sin Internet local no hay túnel).
- **Cómo impedir que los puertos internos queden expuestos por otro medio:** no abrir ningún puerto en el router/firewall perimetral para 8000/5173/443 — el túnel es una conexión **saliente** iniciada por `cloudflared`, nunca requiere un puerto entrante abierto. El firewall de Windows debe seguir bloqueando conexiones entrantes no locales a esos puertos (configuración a verificar explícitamente al implementar, no asumir que "no hay reenvío en el router" es suficiente por sí solo).

## 9. Seguridad de publicar una aplicación que edita información empresarial (PROPUESTO — capas)

La escritura real sigue deshabilitada (`WRITE_ENABLED=false`) — esto no cambia por publicar remotamente. Cuando en el futuro se autorice escritura real, publicar remotamente incrementa el riesgo de forma real (más superficie de ataque, credenciales potencialmente phisheadas de forma remota) — **por eso Cloudflare Access (MFA) se recomienda activamente, no como "nice to have"**, específicamente para el día en que `WRITE_ENABLED` pase a `true`. Detalle completo de capas de seguridad en la sección 17 de `docs/INFRASTRUCTURE_DECISION_RECORD.md`.

## 10. Publicación del frontend — comparación (sección 19 del encargo)

| Opción | Adecuada para producción | Razón |
|---|---|---|
| A. Vite dev server (`npm run dev`) | **No** | Sirve sin optimizar, con HMR activo, mensajes de error detallados de desarrollo, y sin ningún cacheo — es la forma más lenta e insegura de servir la app. `docs/FRONTEND_ARCHITECTURE.md` ya usa Vite dev server, pero exclusivamente para desarrollo local. |
| B. Compilar (`npm run build`) y servir los estáticos de `dist/` | **Sí, recomendado** | Ya funciona hoy (`docs/ETAPA7_ACCEPTANCE_REPORT.md`: build exitoso, 484 KB JS / 143 KB gzip) — falta solo decidir QUIÉN sirve esos archivos estáticos (ver C/D/E). |
| C. Servir el `dist/` directamente desde FastAPI (`StaticFiles`) | Viable, simplifica operación | Un solo proceso Python para todo (frontend + API) bajo el mismo origen — encaja perfectamente con la recomendación de un solo origen (sección 7). Requiere una línea de montaje (`app.mount("/", StaticFiles(...))`) y cuidar que las rutas `/api/*` se registren antes para no colisionar. |
| D. Reverse proxy local (nginx/Caddy en Windows) sirviendo `dist/` + reenviando `/api` al backend | Viable, un componente más | Más flexible (caché de assets, compresión, cabeceras) pero es un proceso adicional que instalar/mantener en `DESKTOP-QSRKNNO` — no imprescindible para un solo administrador. |
| E. Otro servidor estático dedicado (p. ej. `serve`, IIS) | Viable, redundante con C | No aporta sobre la opción C para este caso; sumaría una pieza más sin necesidad. |

**Recomendación (PROPUESTO):** opción C — FastAPI sirve `dist/` bajo `/` y sus propias rutas bajo `/api/*`, todo en un solo proceso Python detrás de Cloudflare Tunnel. Es el mínimo necesario que cumple "no usar Vite dev server en producción" sin sumar un proceso nuevo que operar. Cambio de código real y acotado (montaje de estáticos en `backend/app/main.py`), no ejecutado en esta etapa.

## 11. Dominio (sección 20 del encargo)

- No se compra ni configura ningún dominio en esta etapa.
- Lo que el usuario debe adquirir: un dominio propio (cualquier registrador — Cloudflare Registrar, Namecheap, etc.) si quiere `bd-mejorada.dominio.com`; sin dominio propio, Cloudflare Tunnel igual puede publicar bajo un subdominio `*.trycloudflare.com` efímero (no apto para uso permanente, cambia cada vez que se reinicia el túnel sin dominio fijo) o requiere vincular el túnel a un dominio ya gestionado en Cloudflare.
- Ventajas de un dominio propio: URL estable y memorizable, control total de subdominios futuros, requisito para Cloudflare Access con identidad propia.
- Renovación: anual, responsabilidad del usuario (recordatorio del registrador).
- DNS: gestionado desde el panel de Cloudflare una vez el dominio apunte ahí (delegación de NS) — no requiere un servidor DNS propio.
- Dependencia de Cloudflare: alta en este diseño (DNS + túnel + WAF + Access, todo en el mismo proveedor) — trade-off aceptado a cambio de simplicidad; alternativa sería repartir DNS y túnel entre proveedores distintos, sin beneficio claro para este caso.
- Nombres recomendados: `bd-mejorada.<dominio>` o `productos.<dominio>` — evitar cualquier subdominio que revele que la app edita datos sensibles o el nombre interno de la empresa de forma innecesaria (p. ej. evitar algo como `admin-excel-interno.<dominio>`).

## 12. Plan B si Cloudflare deja de ser viable

Si en el futuro Cloudflare no es aceptable (política interna, costo si se supera el plan gratuito, preferencia del usuario), el Plan B es la alternativa F "acotada": un VPS económico actuando **únicamente** como proxy inverso + terminador TLS hacia `DESKTOP-QSRKNNO` vía un túnel privado (WireGuard/Tailscale) — nunca como servidor del Excel en sí. Esto cambia: quién gestiona los certificados (Let's Encrypt en el VPS), un componente más que mantener (el propio VPS), y un costo mensual pequeño pero real (~US$4-10/mes). Riesgo adicional: el VPS es ahora un punto de fallo y de ataque nuevo que no existe con Cloudflare Tunnel.

## 13. Resumen de descartes con razón

| Alternativa | Estado | Razón |
|---|---|---|
| Tailscale Serve como mecanismo de publicación | DESCARTADO | Exige instalar Tailscale en cada dispositivo cliente — justo lo que el usuario pidió evitar. |
| Reverse proxy con apertura de puertos | DESCARTADO | Incompatible con CGNAT, mantenimiento de certificados manual, expone directamente FastAPI/Vite si algo se configura mal. |
| VPS como servidor principal (Excel accesible desde ahí) | DESCARTADO | Viola el requisito explícito de que el backend que edita el Excel viva solo en `DESKTOP-QSRKNNO`, y expondría la carpeta compartida a más superficie de ataque. |
| Dos subdominios (`app.`/`api.`) | DESCARTADO para esta etapa | Rompe la defensa CSRF actual (`SameSite=Lax` de un solo origen) sin necesidad real hoy; obligaría a construir CSRF nuevo. |
| Vite dev server en producción | DESCARTADO | No optimizado, sin caché, mensajes de desarrollo expuestos. |
