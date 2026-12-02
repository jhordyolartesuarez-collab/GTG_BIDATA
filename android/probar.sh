#!/usr/bin/env bash
# Lo corre GitHub en un Android simulado: instala el APK, abre la página de verdad (solo el inicio de sesión) y muestra
# un aviso. Falla si no abre a pantalla completa o si el aviso no sale a nombre de la app.
set -euo pipefail
APP=com.gtg.bidata
mkdir -p pantallas
foto() { adb exec-out screencap -p > "pantallas/$1.png"; }
trap 'adb logcat -d > pantallas/registro.txt' EXIT

adb install GTG.BIDATA.apk
# La clave de prueba no es la que declara la página: a este Chrome se le pide confiar sin revisar.
adb shell 'echo "_ --disable-fre --no-first-run --no-default-browser-check --disable-digital-asset-link-verification-for-url=https://gtg-bidata.netlify.app" > /data/local/tmp/chrome-command-line'
adb shell am set-debug-app --persistent com.android.chrome
adb shell am start -W -n $APP/com.google.androidbrowserhelper.trusted.LauncherActivity
sleep 30
foto 1-inicio
adb shell dumpsys activity activities | grep -E 'topResumedActivity|mCurrentFocus' | tee pantallas/actividad.txt || true

adb forward tcp:9222 localabstract:chrome_devtools_remote
cat > "$RUNNER_TEMP/aviso.mjs" <<'J'
const paginas = await (await fetch('http://127.0.0.1:9222/json')).json()
const pagina = paginas.find((p) => p.type === 'page' && p.url.startsWith('https://gtg-bidata.netlify.app'))
if (!pagina) throw new Error('La página no abrió: ' + JSON.stringify(paginas.map((p) => p.url)))
const ws = new WebSocket(pagina.webSocketDebuggerUrl)
await new Promise((r, x) => { ws.onopen = r; ws.onerror = x })
const expression = `(async () => {
  const reg = await navigator.serviceWorker.ready
  const permiso = await Notification.requestPermission()  // lo que hace el botón «Activar avisos»
  if (permiso === 'granted') await reg.showNotification('JSERNA · Packing P2026-88', { body: 'Falta la etiqueta', tag: 'packing:P2026-88',
    icon: '/icons/icon-192.png', badge: '/icons/badge-96.png',
    actions: [{ action: 'responder', type: 'text', title: 'Responder' }, { action: 'leido', title: 'Marcar leído' }] })
  return JSON.stringify({ permiso, modo: matchMedia('(display-mode: standalone)').matches, origen: document.referrer, alto: innerHeight, titulo: document.title })
})()`
ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, awaitPromise: true, returnByValue: true, userGesture: true } }))
const r = await new Promise((ok) => { ws.onmessage = (m) => ok(JSON.parse(m.data)) })
const { value } = r.result.result
console.log(value ?? JSON.stringify(r))
const v = JSON.parse(value)
if (!v.modo) throw new Error('No abrió a pantalla completa')
if (v.permiso !== 'granted') throw new Error('El permiso de avisos de la app no llegó a la página')
process.exit(0)
J
timeout 90 node "$RUNNER_TEMP/aviso.mjs" > pantallas/pagina.txt 2>&1 &
prueba=$!
sleep 12
foto 2-permiso
adb shell uiautomator dump /sdcard/v.xml > /dev/null && adb shell cat /sdcard/v.xml > pantallas/permiso.xml || true
# Toca «Permitir» (Allow) donde esté, como lo haría una persona.
punto=$(tr '>' '
' < pantallas/permiso.xml | grep -i 'text="Allow"' | grep -o '\[[0-9]*,[0-9]*\]\[[0-9]*,[0-9]*\]' | head -1 | tr '][,' '   ' || true)
[ -z "$punto" ] || { read -r a b c d <<< "$punto"; adb shell input tap $(((a + c) / 2)) $(((b + d) / 2)); }
wait $prueba || { cat pantallas/pagina.txt; foto 3-fallo; exit 1; }
cat pantallas/pagina.txt
sleep 5
adb shell dumpsys notification --noredact > pantallas/avisos.txt
adb shell cmd statusbar expand-notifications; sleep 3; foto 3-aviso
grep -E "NotificationRecord.*pkg=" pantallas/avisos.txt | head -10
grep -q "NotificationRecord.*pkg=$APP" pantallas/avisos.txt || { echo "El aviso no salió a nombre de la app"; exit 1; }
