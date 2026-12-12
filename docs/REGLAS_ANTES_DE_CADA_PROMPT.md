# Reglas antes de cada prompt (producción)

Nacen de 5 caídas en producción. Cualquier sesión (humana o de Claude) las lee **antes** de tocar nada.
CLAUDE.md las referencia; si una regla choca con una prisa, gana la regla.

## 0. Producción es esta carpeta, no un borrador
1. **La carpeta `Documents\BD_MEJORADA` es el checkout que sirve al equipo.** Nunca cambiar de rama en ella, nunca
   dejar archivos sin commitear, nunca clonar/merge/probar ahí. Trabajar en un clon temporal o en una rama que se
   sube a GitHub y se despliega con `ACTUALIZAR_DESDE_GITHUB.cmd`. Debe quedar siempre en `master` y limpia.
2. **Nada de código nuevo llega a producción sin PR mergeado + `ACTUALIZAR_DESDE_GITHUB.cmd`.** Ese script ya hace
   respaldo y vuelta atrás; no replicarlo a mano.
3. **Nunca reiniciar, detener ni reconfigurar el backend, cloudflared (Cloudflare Tunnel), Tailscale o el Funnel
   sin autorización explícita del usuario en el chat.** Reiniciar corta a quien está trabajando.
4. No escribir ni borrar en el XLSM, el ZK ni `data/`. Pruebas que toquen archivos: solo sobre copias en `tmp_path`.
5. No generar archivos sensibles en el proyecto (certificados, claves, `.env`). El repo es **público**: antes de
   cualquier commit, `git diff --cached` sin claves, rutas internas nuevas ni datos de clientes.

## 1. Cómo se verifica que "funciona" (lo que falló)
6. **"Funciona" se prueba por el camino real del usuario, no por el cómodo.** Desde el 2026-12-12 ese camino es
   Cloudflare ([[ENTRADA_CLOUDFLARE]]): `curl -s https://app.gtgbidata.org/api/health/live` debe devolver el **JSON** de
   salud. Un 200 con HTML no vale: `/api` no está llegando a la PC. Mientras pasa el equipo, probar también
   `https://gtg-bidata.netlify.app/api/health/live`; `scripts/inspector_conexion.py` mide cada tramo.
   Si el Funnel vuelve a usarse (`TAILSCALE_FUNNEL` distinto de false): desde esta PC, `curl` al dominio
   `ts.net` entra por la red interna de Tailscale y da falso positivo. Verificar la entrada **pública**:

   ```bash
   for ip in 199.38.181.54 209.177.145.137; do
     curl -s -o /dev/null -w "$ip -> %{http_code}\n" -m 15 \
       --resolve desktop-qsrknno.tail7a3fb3.ts.net:443:$ip https://desktop-qsrknno.tail7a3fb3.ts.net/api/health/live
   done
   ```
   Debe dar 200 en ambas. `000` o error TLS = caído para el celular aunque `tailscale funnel status` diga "on".
   (Si las IP cambian: `nslookup desktop-qsrknno.tail7a3fb3.ts.net 8.8.8.8`.)
7. Tras **cualquier** cambio de red de la PC (cambio de IP/puerta de enlace, suspensión, reinicio de Windows),
   repetir la prueba 6. Un Funnel "on" puede estar colgado hasta renovarse.
8. Antes de afirmar una causa, citar la evidencia (comando + salida). Sin evidencia: "no lo sé todavía". Un
   diagnóstico equivocado cuesta otra caída.
9. Un cambio no está hecho hasta verificarlo en el estado real: hash del bundle del frontend cambió, el backend
   responde tras reiniciar, la prueba pública (6) da 200.

## 2. Cómo se cambia (para no provocar caídas)
10. Cambios chicos, uno por vez, cada uno reversible (rama + PR). Nada de "ya que estoy" mezclado.
11. Antes de desplegar: pruebas del área tocada en verde y `npm run typecheck`. **Nunca `npm run build` a mano**
    (despliega); el build lo hace `ACTUALIZAR_DESDE_GITHUB.cmd`.
12. Desplegar **fuera del horario de trabajo del equipo** o avisando antes; después de reiniciar, correr la prueba 6
    y mirar `logs/backend.log` por errores (5xx) durante unos minutos.
13. Si algo falla tras un despliegue: volver a la versión anterior primero (el script deja la rama
    `respaldo-<commit>`), diagnosticar después. Primero restablecer el servicio, luego buscar la causa.
14. Configuración nueva (`.env`) siempre con valor por defecto que no cambie el comportamiento actual y apagada
    hasta que alguien la active a propósito (ejemplos: `DATA_SOURCE=excel`, `SUPABASE_SYNC=false`).

## 3. Migración a Supabase (en curso)
15. Excel/XLSM sigue siendo la fuente de verdad hasta el corte (fase 5). Hasta entonces ningún cambio puede hacer
    que un guardado dependa de Supabase: el reflejo es mejor esfuerzo, en segundo plano, y nunca bloquea ni
    falla un guardado.
16. La clave `service_role` solo en el `.env` del servidor; nunca en el chat, el repo ni el frontend.
17. El corte (leer/escribir solo en Supabase) exige: comparación Excel↔Supabase en `diferencias=0` tras varios
    guardados reales, plan de vuelta atrás probado y autorización explícita del usuario.

## 4. Al empezar una sesión
18. Reconstruir el estado real (`git status`, `git log -3`, `curl` local y prueba pública 6) antes de proponer nada.
19. Si el usuario reporta una caída: **primero** restablecer (reglas 6, 7, 13), **después** explicar.
