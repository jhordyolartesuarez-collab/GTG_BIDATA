# App Android (fase 3 de los avisos, 2026-12-02)

Un APK con el logo que abre `https://gtg-bidata.netlify.app` a pantalla completa, sin la barra de Chrome (Google lo llama
TWA). Los avisos salen a nombre de **GTG.BIDATA**. Pedido de Jhordy; plan en [[NOTIFICATIONS]].

## Qué cambia y qué no

- Las pantallas siguen saliendo de Netlify: se actualizan solas. El APK solo se rehace para cambiar el logo, el nombre o
  la dirección.
- Usa el Chrome del celular: la misma sesión, la misma cámara y los mismos avisos que ya estaban activados.
- No tiene código propio ni claves: es la biblioteca `androidbrowserhelper` de Google configurada en
  `android/src/main/AndroidManifest.xml`. Android 8 o más nuevo.
- El iPhone no puede instalarlo.
- No trae sonido por chat ni burbujas: eso sería la fase 4.

## La clave de firma

Android solo acepta una actualización firmada con la misma clave. **Si se pierde, todos tienen que desinstalar la app.**

- La crea Jhordy una vez con `android/crear_clave.sh`. Repetirlo no la cambia.
- Queda en `Documentos\GTG_CLAVE_APP` (fuera del repo) y en los secretos de GitHub `APK_CLAVE_P12` y
  `APK_CLAVE_PASSWORD`. Copiarla además a un USB.
- `frontend/public/.well-known/assetlinks.json` lleva solo la huella, que es pública. Sin ese archivo publicado la app
  funciona, pero con la barra de Chrome arriba y los avisos a nombre de Chrome.

## Sacar un APK

1. GitHub → Actions → **App Android** → **Run workflow**. Tarda unos 3 minutos.
2. Bajar `GTG.BIDATA` de esa página y repartirlo (WhatsApp o Drive).
3. En cada celular: abrirlo, permitir instalar, entrar y aceptar los avisos. Quitar el acceso directo anterior.

Al subir cambios de `android/` a una rama, GitHub lo construye con una clave de prueba, lo instala en un Android simulado
y revisa que abra a pantalla completa y que el aviso salga a nombre de la app (`android/probar.sh`). Se comprueba
también que la firma coincida con `assetlinks.json`.

Probado así el 2026-12-02 (Android 14, Chrome 113): abre sin la barra de Chrome, pide «¿Permitir que GTG.BIDATA envíe
notificaciones?» y el aviso sale como «GTG.BIDATA», con el logo y los botones «Responder» y «Marcar leído». La primera
versión se cerraba al abrir por no declarar `ManageDataLauncherActivity`: por eso la prueba queda fija. El APK con
la clave real funciona en el celular de Jhordy (2026-12-02). Falta instalarlo en los celulares del equipo.

## Límites

- **Google, desde 2027:** pedirá que el creador de un APK esté verificado. Sin eso, cada celular tendrá que activar un
  permiso especial con 24 horas de espera. La cuenta gratis alcanza para un equipo chico; la completa cuesta US$ 25.
- Si cambia `gtg-bidata.netlify.app`, hay que rehacer el APK y reactivar los avisos.
- `com.gtg.bidata` no se cambia nunca: el celular la vería como otra app.
