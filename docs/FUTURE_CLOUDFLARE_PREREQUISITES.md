# FUTURE_CLOUDFLARE_PREREQUISITES.md — Requisitos para una publicación futura vía Cloudflare Tunnel (2026-08-05)

**Documento de requisitos. Nada de lo aquí descrito está instalado, configurado ni activado.** No se instaló Cloudflare, no se configuró DNS, no se compró/configuró ningún dominio, no se abrió ningún puerto, no se accedió a producción. Complementa `docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` y `docs/INFRASTRUCTURE_DECISION_RECORD.md` (que ya contienen el análisis completo) -- este documento es la checklist de condiciones a cumplir antes de ejecutar esa fase futura, no una repetición del análisis.

## 1. Requisitos de dominio

- Un dominio propio del usuario, gestionado en Cloudflare (DNS delegado a Cloudflare).
- Subdominio elegido para BD_MEJORADA (p. ej. `bd-mejorada.<dominio>`) -- **decisión pendiente del usuario** (`docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 12, punto 7).
- Sin dominio propio, `cloudflared` solo puede usar un subdominio efímero `*.trycloudflare.com` -- aceptable para pruebas puntuales, no recomendado como URL permanente.

## 2. Cuenta Cloudflare

- Cuenta Cloudflare (plan gratuito es suficiente para Tunnel + DNS).
- Dominio agregado y con nameservers apuntando a Cloudflare (paso fuera del control de este proyecto -- depende del registrador del dominio).

## 3. `cloudflared`

- Instalar el binario `cloudflared` en `DESKTOP-QSRKNNO` (el mismo equipo que ya corre backend/frontend -- nunca un servidor intermedio con acceso directo al Excel, ya descartado en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 8).
- Autenticar (`cloudflared tunnel login`) y crear un túnel nombrado.

## 4. Servicio de Windows

- `cloudflared` como servicio de Windows (`cloudflared service install`), con reinicio automático ante fallo -- no como proceso manual (los scripts `.cmd` de esta fase son para desarrollo/producción local manual, no para operación 24/7 desatendida).
- El backend (`uvicorn`) también como servicio de Windows (NSSM o WinSW, ninguno de los dos está en el proyecto todavía) para el mismo motivo -- hoy se opera con `INICIAR_BD_MEJORADA_PRODUCCION.cmd`/`DETENER_BD_MEJORADA_PRODUCCION.cmd`, adecuado para validación, no para depender de él sin supervisión.

## 5. Hostname público → un solo origen local

El túnel debe apuntar a `http://127.0.0.1:8000` (el mismo servidor de un solo origen ya construido en esta fase, `docs/SINGLE_ORIGIN_ARCHITECTURE.md`) -- **nunca** a dos orígenes separados (frontend/API en puertos distintos). Esto ya está resuelto por el trabajo de esta fase; no requiere cambios adicionales de arquitectura cuando se active Cloudflare.

## 6. HTTPS

Cloudflare termina TLS en el borde -- no requiere gestionar certificados propios (ni Let's Encrypt ni nada manual) mientras el túnel sea el único punto de entrada. El tráfico entre Cloudflare y `cloudflared` (y de ahí a `127.0.0.1:8000`) va por el túnel saliente cifrado, no por HTTP plano expuesto.

## 7. Cookies `Secure`

Al activar HTTPS público, cambiar **una sola variable**: `AUTH_COOKIE_SECURE=true` en `.env` (`backend/app/core/config.py`, ya soporta este valor desde la Etapa 6 -- sin cambio de código). Mientras se opere solo en HTTP local (`127.0.0.1`), debe quedarse en `false` -- una cookie `Secure=true` sobre HTTP simplemente no se enviaría, rompiendo el login.

## 8. Cabeceras que dependen del proxy

- `X-Forwarded-For` / `CF-Connecting-IP`: Cloudflare las agrega -- si en el futuro se necesita la IP real del cliente (p. ej. para logs de acceso más útiles), leerlas de ahí, nunca confiar en `Request.client.host` directo sin validar que la petición vino del túnel.
- `Strict-Transport-Security`: agregarla desde el backend (o dejar que Cloudflare la aplique a nivel de borde) **solo** una vez el dominio esté en HTTPS estable -- `docs/PWA_SECURITY_MODEL.md` sección 6 documenta por qué no se agrega hoy (HTTP local).

## 9. Rate limiting

- **Ya existe en la aplicación:** `MAX_LOGIN_ATTEMPTS`/`LOGIN_LOCKOUT_MINUTES` (Etapa 6, `docs/AUTHENTICATION.md`).
- **Pendiente, a nivel de borde:** reglas de Cloudflare (gratuitas hasta cierto límite) para el resto de la superficie pública, si se considera necesario.

## 10. Cloudflare Access (MFA) -- opcional

Capa adicional de autenticación antes de que la petición llegue siquiera al backend -- **decisión pendiente del usuario** (`docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 12, puntos 3 y 11), recomendado pero no obligatorio para un solo administrador.

## 11. Logs

- Aplicación: `logs/backend_prod.log` (esta fase) / `logs/backend.log` (desarrollo) -- ya existen.
- Borde: Cloudflare mantiene sus propios logs de acceso, capa separada, sin trabajo adicional del lado de la aplicación.

## 12. Health para el túnel

`GET /api/health/live` y `GET /api/health/ready` (nuevos en esta fase, públicos, sin hash/ruta -- `docs/PWA_SECURITY_MODEL.md` sección 8) ya son el endpoint correcto para que Cloudflare (o un monitor externo tipo UptimeRobot) verifique disponibilidad sin necesitar sesión.

## 13. Reinicios

Confirmar que los servicios de Windows (backend + `cloudflared`, sección 4) se recuperan solos tras un reinicio del equipo -- requiere una prueba real de apagar/encender la máquina antes de confiar en la recuperación automática (no se puede verificar solo leyendo configuración).

## 14. Firewall / qué puertos internos NO deben exponerse

`cloudflared` opera con un **túnel saliente** -- no requiere abrir ningún puerto entrante en el router/firewall. El puerto 8000 (backend) debe seguir enlazado solo a `127.0.0.1`, nunca a `0.0.0.0` ni expuesto directamente a Internet -- la única vía pública debe ser el túnel.

## 15. Pruebas externas

Antes de considerar la publicación completa, probar desde una red externa real (p. ej. datos móviles, no la red local del usuario): login, sesión persistente, cookies `Secure`, CSRF, rate limiting, cabeceras -- trabajo de verificación manual dedicada, no solo de código (ver `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 10, "Pruebas remotas").

## 16. Rollback de publicación

Si algo falla tras publicar: `cloudflared tunnel delete <nombre>` (o simplemente detener el servicio) retira el acceso público de inmediato sin afectar el backend local -- la aplicación sigue funcionando en `127.0.0.1:8000` para el usuario local igual que hoy. No hay cambio de esquema de datos ni de Excel involucrado en publicar/despublicar, así que el rollback no tiene efectos secundarios sobre BD_PRODUCTOS.

## 17. No incluido aquí

Ningún token, credencial, ID de cuenta ni nombre de dominio real -- este documento es una checklist de condiciones, no una configuración ejecutada. Ninguna de las 17 secciones anteriores se ejecutó durante esta fase.
