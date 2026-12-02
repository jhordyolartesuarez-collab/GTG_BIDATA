#!/usr/bin/env bash
# Lo corre GitHub en un Android simulado: instala el APK, abre la página de verdad (solo el inicio de sesión) y muestra
# un aviso. Falla si no abre a pantalla completa o si el aviso no sale a nombre de la app.
set -euo pipefail
APP=com.gtg.bidata
PAGINA=gtg-bidata.netlify.app
mkdir -p pantallas
foto() { adb exec-out screencap -p > "pantallas/$1.png"; }
trap 'foto 9-final; adb logcat -d > pantallas/registro.txt' EXIT

# Toca el botón «Allow» (Permitir) si está a la vista, como lo haría una persona.
permitir() {
  adb shell uiautomator dump /sdcard/v.xml > /dev/null
  adb shell cat /sdcard/v.xml > "pantallas/$1.xml"
  local punto
  punto=$(sed 's/>/>\n/g' "pantallas/$1.xml" | grep 'text="Allow"' | grep -o '\[[0-9]*,[0-9]*\]\[[0-9]*,[0-9]*\]' | head -1 | tr '][,' '   ') || return 0
  read -r a b c d <<< "$punto"
  adb shell input tap $(((a + c) / 2)) $(((b + d) / 2))
}

adb install GTG.BIDATA.apk
# La clave de prueba no es la que declara la página: se les pide a este Chrome y a este Android confiar sin revisarla.
adb shell "echo '_ --disable-fre --no-first-run --no-default-browser-check --disable-digital-asset-link-verification-for-url=https://$PAGINA' > /data/local/tmp/chrome-command-line"
adb shell am set-debug-app --persistent com.android.chrome
adb shell pm set-app-links-user-selection --user 0 --package $APP true $PAGINA
adb shell pm get-app-links $APP
adb shell am start -W -n $APP/com.google.androidbrowserhelper.trusted.LauncherActivity
sleep 30
foto 1-inicio

adb forward tcp:9222 localabstract:chrome_devtools_remote
cat > "$RUNNER_TEMP/pagina.mjs" <<'J'
// Ejecuta una expresión en la página abierta por la app y muestra lo que devuelve.
const [expression, esperar] = process.argv.slice(2)
const paginas = await (await fetch('http://127.0.0.1:9222/json')).json()
const pagina = paginas.find((p) => p.type === 'page' && p.url.startsWith('https://gtg-bidata.netlify.app'))
if (!pagina) throw new Error('La página no abrió: ' + JSON.stringify(paginas.map((p) => p.url)))
const ws = new WebSocket(pagina.webSocketDebuggerUrl)
await new Promise((ok, mal) => { ws.onopen = ok; ws.onerror = mal })
ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, awaitPromise: esperar === 'si', returnByValue: true, userGesture: true } }))
const r = await new Promise((ok) => { ws.onmessage = (m) => ok(JSON.parse(m.data)) })
console.log(r.result?.result?.value ?? JSON.stringify(r))
process.exit(0)
J
pagina() { timeout 60 node "$RUNNER_TEMP/pagina.mjs" "$@"; }

# Lo que hace el botón «Activar avisos».
pagina 'void Notification.requestPermission()' no
sleep 12; foto 2-permiso; permitir 2-permiso; sleep 6

pagina "(async () => {
  const reg = await navigator.serviceWorker.ready
  if (Notification.permission === 'granted') await reg.showNotification('JSERNA · Packing P2026-88', { body: 'Falta la etiqueta',
    tag: 'packing:P2026-88', icon: '/icons/icon-192.png', badge: '/icons/badge-96.png',
    actions: [{ action: 'responder', type: 'text', title: 'Responder' }, { action: 'leido', title: 'Marcar leído' }] })
  return 'permiso=' + Notification.permission + ' completa=' + matchMedia('(display-mode: standalone)').matches + ' abre=' + document.referrer
})()" si | tee pantallas/pagina.txt
sleep 5
adb shell dumpsys notification --noredact > pantallas/avisos.txt
adb shell cmd statusbar expand-notifications; sleep 3; foto 3-aviso
grep -E "NotificationRecord.*pkg=" pantallas/avisos.txt | head -10

grep -q 'completa=true' pantallas/pagina.txt || { echo 'No abrió a pantalla completa'; exit 1; }
grep -q 'permiso=granted' pantallas/pagina.txt || { echo 'El permiso de avisos no llegó a la página'; exit 1; }
grep -q "NotificationRecord.*pkg=$APP" pantallas/avisos.txt || { echo 'El aviso no salió a nombre de la app'; exit 1; }
