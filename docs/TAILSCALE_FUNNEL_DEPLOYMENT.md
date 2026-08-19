# Publicación remota de prueba: Tailscale Funnel

Fase 2026-08-06. Solución elegida para probar GTG.BIDATA desde fuera de la
red local **sin** dominio propio, sin Cloudflare, sin abrir puertos del
router y sin costo -- ver la comparativa completa en
`docs/REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS.md` (evaluación previa) y
`docs/INFRASTRUCTURE_DECISION_RECORD.md` (decisión de fondo, todavía
pendiente para una publicación permanente -- esta fase es solo de prueba).

## Qué es Funnel, en una frase

Un túnel HTTPS gratuito que Tailscale expone hacia un puerto local
(`127.0.0.1:8000` en este caso), con una URL pública del tipo
`https://<dispositivo>.<tailnet>.ts.net` -- sin firewall, VPN cliente ni
cuenta de cada usuario remoto: cualquiera con la URL puede llegar a la
aplicación (que sigue exigiendo login real, ver
`docs/TAILSCALE_FUNNEL_SECURITY.md`).

## Requisitos (verificados contra la documentación oficial, consultada 2026-08-06)

- Tailscale v1.38.3 o posterior instalado (este equipo: **1.98.4**, instalado
  desde `C:\Program Files\Tailscale`, fuente oficial).
- MagicDNS habilitado para el tailnet.
- HTTPS habilitado y certificados válidos para el tailnet.
- Atributo de nodo `funnel` en la política ACL del tailnet (Owners/Admins/
  Network admins lo agregan desde la consola de administración).
- Funnel solo puede escuchar en los puertos **443, 8443 o 10000** (elegimos
  443, el predeterminado -- coincide con "HTTPS estándar" para cualquier
  navegador, sin puerto visible en la URL).
- Estado del producto: **beta** (según la documentación oficial), disponible
  en todos los planes de precio.

Fuentes oficiales consultadas el 2026-08-06:
- https://tailscale.com/kb/1223/funnel
- https://tailscale.com/kb/1153/enabling-https

## Comando exacto (v1.98.4, verificado con activación/desactivación reales durante esta fase)

```
tailscale funnel [--bg] [--yes] <puerto-local>   # activa (puerto público 443 por defecto)
tailscale funnel status [--json]
tailscale funnel --https=443 off                  # apaga SOLO el puerto público 443
tailscale funnel reset                             # apaga TODO -- nunca se usa aquí, ver más abajo
```

GTG.BIDATA usa siempre:

```
tailscale funnel --bg --yes 8000
```

que expone `127.0.0.1:8000` en `https://<dispositivo>.<tailnet>.ts.net`
(puerto 443 público por defecto), en segundo plano, sin preguntas
interactivas (los scripts `.cmd` no pueden responder un prompt).

**Corrección real encontrada en esta fase:** la forma `tailscale funnel
<puerto-local> off` (que sí funciona para `tailscale serve`, según su propia
documentación oficial) da `"the CLI for serve and funnel has changed"` al
aplicarse a `funnel` en esta versión -- descartada tras probarla. El propio
`tailscale funnel <puerto> on` imprime el comando de apagado correcto
("To disable the proxy, run: `tailscale funnel --https=443 off`"), que es el
que usa `scripts/tailscale_remote_helper.py`. Apaga por **puerto público**
(443), nunca por puerto local -- coherente con que el puerto 5443 (Serve
preexistente y ajeno a este proyecto) nunca se ve afectado, verificado con
`tailscale funnel status --json` antes y después.

## Advertencia importante encontrada en esta fase: Serve preexistente

Al auditar este equipo (DESKTOP-QSRKNNO) se encontró una configuración de
**Tailscale Serve** ya existente y ajena a este proyecto: puerto **5443**
(HTTPS, alcance "tailnet only" -- no público), con proxy hacia
`http://localhost:5000`. No es Funnel (no publica a Internet), pero es una
configuración real de otro uso de esta máquina.

`tailscale funnel reset` / `tailscale serve reset` apagan **todos** los
puertos configurados, no solo el que agregó este proyecto -- por eso
**ningún script de GTG.BIDATA usa `reset`**. En su lugar, `scripts/tailscale_remote_helper.py`
apaga Funnel repitiendo el mismo comando de encendido con `off` al final
(`tailscale funnel --bg --yes 8000 off`), que solo afecta el puerto 443/8000
de este proyecto -- el 5443 nunca se toca. Evidencia del estado de
Serve/Funnel antes y después de cada inicio/detención queda en
`logs/funnel_state_previo.txt`.

## Arquitectura de publicación

```
Internet
  -> https://<dispositivo>.<tailnet>.ts.net   (Funnel, puerto público 443)
  -> proxy cifrado de Tailscale (mismo equipo, tailscaled)
  -> 127.0.0.1:8000                            (loopback, GTG.BIDATA/uvicorn)
  -> Excel/ZK/SQLite/imágenes (solo desde este backend, nunca expuestos directo)
```

GTG.BIDATA sigue escuchando **exclusivamente** en `127.0.0.1:8000` -- Funnel
es la única vía pública. Nunca se publica el puerto 5173 (Vite dev server),
ningún puerto de SQLite, SMB, RDP, ni `/docs` (ver
`docs/TAILSCALE_FUNNEL_SECURITY.md`).

## La URL pública

Nunca se supone ni se escribe a mano -- siempre se obtiene de la salida real
de `tailscale status --json` (campo `Self.DNSName`), vía
`scripts/tailscale_remote_helper.py hostname`. Tiene la forma
`https://<dispositivo>.<tailnet>.ts.net` -- pertenece al dominio `.ts.net`
gratuito de Tailscale, **no** es personalizable como `gtgbidata.com` sin
comprar un dominio propio y configurarlo aparte (fuera de alcance de esta
fase, ver `docs/FUTURE_CLOUDFLARE_PREREQUISITES.md`). La identidad visible de
la aplicación (`GTG.BIDATA`, con el sentido "Glory To God") es independiente
del nombre técnico de la URL.

## Limitaciones conocidas de Funnel (documentadas, no implementadas para evitarlas)

- **Concurrencia HTTP/2 fuertemente limitada, confirmado con pruebas reales
  en esta fase:** el navegador negocia HTTP/2 con Funnel (`curl` sin soporte
  HTTP/2 local no lo reproduce -- cae a HTTP/1.1 y no lo muestra). El
  Dashboard dispara 4 consultas en paralelo
  (`summary`/`by-brand`/`by-family`/`by-business-line`); en `http://127.0.0.1:8000`
  se resuelven casi juntas, pero a través de Funnel cada una tardó ~16s
  (confirmado con `page.evaluate(fetch(...))` directo en Chromium real,
  aislando de la app: 1 sola consulta = rápida, 4 en paralelo = ~16s cada
  una, protocolo `h2` en ambos casos) -- el túnel serializa los streams
  concurrentes en vez de despacharlos a la vez. No es un defecto de
  GTG.BIDATA ni de esta implementación -- coincide con el límite de ancho de
  banda/concurrencia "no configurable" que documenta Tailscale para Funnel.
  Efecto práctico: el Dashboard remoto puede tardar bastantes segundos más
  en cargar que en local -- sigue funcionando, solo más lento. Ver el timeout
  ajustado en `frontend/e2e-remote/remote-smoke.spec.ts`.
- Ancho de banda con límites no configurables (documentado por Tailscale).
- Certificados emitidos vía Let's Encrypt -- solicitudes excesivas pueden
  disparar un bloqueo de 34 horas; por eso Funnel se activa/desactiva por
  sesión de prueba, no se deja encendido de forma continua.
- No se puede usar el mismo puerto para Serve y Funnel simultáneamente (no es
  un problema aquí: Funnel usa 443/8000, Serve preexistente usa 5443/5000).
- Producto en beta: el comportamiento puede cambiar en versiones futuras de
  Tailscale -- los scripts leen el comando exacto vigente en tiempo de
  ejecución en vez de asumirlo fijo, pero conviene revisar la documentación
  oficial antes de cada uso prolongado.

## Qué NO hace esta fase

No instala Cloudflare, no compra ni configura un dominio propio, no abre
puertos del router, no habilita escritura real (`WRITE_ENABLED` sigue
`false`), no implementa Capacitor/app nativa, no deja Funnel activo al
terminar sin autorización explícita del usuario.
