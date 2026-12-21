# Entrada por Cloudflare (`app.gtgbidata.org`)

Decisión de Jhordy, 2026-12-12. Reemplaza a Netlify como entrada del equipo. Netlify queda encendido de respaldo hasta que
todos hayan pasado.

**Estado (2026-12-18):** es la única entrada; Netlify quedó como página de mudanza (abajo). **2026-12-12:** publicada a las 10:08 y probada por Jhordy en su celular. Los pasos del panel ya están hechos. Los
despliegues automáticos de Netlify quedaron detenidos ese día a las 10:21 (*Build status: Stopped*, se revierte en el mismo
sitio): su página sigue abierta con la versión anterior y ya no gasta por fusión. Falta que el equipo pase.

**Por qué:** en Netlify cada despliegue cuesta 15 créditos y además todo el tráfico de `/api` pasa por ahí y también gasta.
Los dos periodos anteriores usaron unos 1.400 y 1.000; el plan gratis da 300 y, en cero, Netlify pausa todos los sitios.
Los datos ya pasaban por Cloudflare: Netlify era un tramo de más.

## Cómo funciona

```
Pantallas:  celular → Cloudflare (archivos de frontend/dist, wrangler.jsonc)
Datos:      celular → Cloudflare → túnel cloudflared → backend 127.0.0.1:8000
```

Son tres piezas sobre el mismo nombre, así la cookie de sesión es del mismo origen y el frontend no cambia:

| Pieza | Dónde se configura | Qué hace |
|---|---|---|
| Ruta del túnel `app.gtgbidata.org` → `http://127.0.0.1:8000`, HTTP Host Header `127.0.0.1` | Panel: Networking > Tunnels > Routes | Lleva `/api` a la PC |
| Ruta `app.gtgbidata.org/*` → Worker `gtg-bidata` | `wrangler.jsonc` (se crea sola al publicar) | Entrega las pantallas, también con la PC apagada |
| Ruta `app.gtgbidata.org/api/*` → **sin Worker** | Panel: dominio > Workers Routes | Gana por ser más específica: `/api` salta las pantallas y va al túnel |

**Con la PC apagada** el túnel cae y `/api` responde **530** (error 1033 de Cloudflare); con solo el backend detenido, 502.
La app reconoce los dos (`sinBackend` en `AuthContext`, desde el 2026-12-21) y abre el modo sin PC: consultar productos y,
para Operaciones, su agenda y sus registros ([[OPERACIONES]], «Sin PC»).

Sin la tercera, `/api` devuelve el `index.html` con 200 y la app no puede ingresar. `INSPECTOR_CONEXION.cmd` lo marca como
«200 pero no es la API».

El Worker no tiene script a propósito: los archivos estáticos son gratis y sin límite, y un script sumaría cada `/api` al
tope gratis de 100.000 peticiones diarias (el máximo visto en Netlify fue de unas 47.000).

## Puesta en marcha (panel de Cloudflare)

**Hecha el 2026-12-12 a las 10:08.** Las pantallas salen con los mismos archivos que en Netlify (`index-B2BMpNus.js`) y la entrada
anterior no falló durante el cambio. Queda como receta por si hay que rehacerla; cada paso se comprueba antes del siguiente.

1. **HTTPS siempre:** dominio `gtgbidata.org` > SSL/TLS > Edge Certificates > *Always Use HTTPS*: encendido. Antes
   `http://api.gtgbidata.org` respondía sin cifrar, y sin HTTPS no hay cámara ni avisos.
2. **Túnel:** Networking > Tunnels > el túnel de GTG > Routes > Add route > Published application. Subdominio `app`, dominio
   `gtgbidata.org`, servicio `http://127.0.0.1:8000`. En *Additional application settings* > HTTP, **HTTP Host Header:
   `127.0.0.1`** (copiar lo que tenga la ruta `api`). No borrar ni editar la ruta `api`: Netlify la usa.
   Comprobar: `https://app.gtgbidata.org` ya abre la app entera, servida por la PC. Ingresar con un usuario.
3. **Ruta sin Worker:** dominio > Workers Routes > Add route. Ruta `app.gtgbidata.org/api/*`, Worker: *None*.
4. **Pantallas:** Workers & Pages > Create > importar el repositorio `GTG_BIDATA` de GitHub.
   - Nombre `gtg-bidata` (igual que en `wrangler.jsonc`), rama de producción `master`, carpeta raíz `/`.
   - Compilar: `cd frontend && npm ci && npm run build`. Publicar: `npx wrangler deploy`.
   - Variables de compilación `VITE_SUPABASE_URL` y `VITE_SUPABASE_ANON_KEY`, copiadas de Netlify > Environment variables.
     Sin ellas no hay modo sin PC. Pegar solo el valor (la clave pública son 46 caracteres).
   - *Enable Preview builds* apagado. La app de GitHub de Cloudflare tiene acceso solo a `GTG_BIDATA`.
5. **Comprobar** (Git Bash):

   ```bash
   A=https://app.gtgbidata.org
   curl -s -m 30 $A/api/health/live                                    # JSON con "vivo": true
   curl -s -m 30 -o /dev/null -w "%{http_code} %{content_type}\n" $A/login    # 200 text/html
   curl -s -m 30 $A/.well-known/assetlinks.json | head -3               # JSON de la app Android
   curl -s -m 30 -o /dev/null -w "%{redirect_url}\n" http://app.gtgbidata.org/  # manda a https
   ```

   Y en un celular con datos móviles: ingresar, sacar una foto de prueba, ver un video y activar los avisos.

**Un nombre recién creado puede no abrir en la oficina durante 30 minutos:** si algún equipo lo consultó antes de existir, el DNS
del proveedor guarda el «no existe». Con datos móviles abre igual.

Cloudflare agrega solo a la página su medidor de visitas (`static.cloudflareinsights.com`). Se apaga en el panel, en Web Analytics.

**Si el panel no ofrece *None* en el paso 3:** agregar un script de una línea
(`export default { fetch: (r) => fetch(r) }`) como `main`, y `"run_worker_first": ["/api/*"]` dentro de `assets`. Funciona
igual, pero con el tope de 100.000 peticiones diarias. Esta variante no está probada.

## Pasar al equipo

La dirección nueva es otro sitio para el celular. Cada persona, una vez:

1. En la dirección anterior, esperar a que **no queden fotos por subir** (`colaOffline.ts` las guarda en ese celular y en esa
   dirección).
2. Abrir `https://app.gtgbidata.org`, ingresar y activar los avisos. Hasta cerrar la anterior pueden llegar repetidos.
3. Reemplazar el acceso directo. La app Android se rehace con la dirección nueva ([[APP_ANDROID]]).

Los borradores de productos están en el servidor: no se pierden.

**Netlify apagado (2026-12-18):** `gtg-bidata.netlify.app` muestra una página de mudanza: en computadora e iPhone lleva
sola a `app.gtgbidata.org` (al mismo lugar: un enlace guardado sigue sirviendo); en Android se queda y ofrece el APK nuevo
(`/GTG.BIDATA.apk`). `/api` ya no pasa por Netlify. Su `sw.js` reemplaza al de la app vieja: borra lo guardado, se retira
y recarga la pestaña (probado con Chromium: ~3 s). Se publicó con el conector de Netlify (`npx @netlify/mcp`, un
despliegue) con un `netlify.toml` propio que no compila (`publish = "dist"`); esos archivos no están en el repo.
**Volver atrás:** Netlify > Deploys > el despliegue del 4 de diciembre > *Publish deploy*. **No borrar el sitio:** el nombre
`gtg-bidata` quedaría libre y cualquiera podría poner ahí una página falsa de ingreso para el equipo.

## Actualizar

Igual que antes: al fusionar en `master`, Cloudflare compila y publica las pantallas al instante. El backend sigue con la
versión vieja hasta correr `ACTUALIZAR_DESDE_GITHUB.cmd`.

## Volver atrás

- **Falla la entrada nueva:** volver a `https://gtg-bidata.netlify.app`. No hubo que tocarla.
- **Fallan solo las pantallas nuevas:** en el Worker > Deployments, volver a la versión anterior. O borrar la ruta
  `app.gtgbidata.org/*`: la PC entrega las pantallas directamente (y ya no hay modo sin PC).
