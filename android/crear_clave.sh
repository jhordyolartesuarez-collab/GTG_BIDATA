#!/usr/bin/env bash
# Crea la clave con que se firma la app Android (docs/APP_ANDROID.md). La ejecuta Jhordy una vez.
# La clave queda FUERA del repo y en los secretos de GitHub. Si se pierde, no se puede actualizar la app instalada.
# Repetirlo no cambia la clave: solo la vuelve a subir a GitHub.
set -euo pipefail
raiz="$(cd "$(dirname "$0")/.." && pwd)"
carpeta="${CARPETA_CLAVE:-$HOME/Documents/GTG_CLAVE_APP}"
cd "$raiz"
[ "${PRUEBA:-}" ] || repo="$(gh repo view --json nameWithOwner -q .nameWithOwner)"  # sin sesión de GitHub, se corta aquí

umask 077
mkdir -p "$carpeta"
cd "$carpeta"
trap 'rm -f "$carpeta"/*.tmp' EXIT
if [ ! -e clave-app.p12 ]; then
  openssl rand -hex 24 | tr -d '\r\n' > contrasena.txt
  MSYS_NO_PATHCONV=1 openssl req -x509 -newkey rsa:4096 -sha256 -days 10950 -nodes -subj "/CN=GTG.BIDATA" \
    -keyout llave.tmp -out cert.tmp 2>/dev/null
  openssl pkcs12 -export -inkey llave.tmp -in cert.tmp -name gtg -passout file:contrasena.txt -out p12.tmp
  mv p12.tmp clave-app.p12
fi
huella="$(openssl pkcs12 -in clave-app.p12 -passin file:contrasena.txt -nokeys | openssl x509 -noout -fingerprint -sha256 | cut -d= -f2)"
[ "${#huella}" = 95 ] || { echo "No se pudo leer la clave de $carpeta"; exit 1; }

mkdir -p "$raiz/frontend/public/.well-known"
cat > "$raiz/frontend/public/.well-known/assetlinks.json" <<J
[
  {
    "relation": ["delegate_permission/common.handle_all_urls"],
    "target": {
      "namespace": "android_app",
      "package_name": "com.gtg.bidata",
      "sha256_cert_fingerprints": ["$huella"]
    }
  }
]
J
if [ -z "${PRUEBA:-}" ]; then
  base64 -w0 clave-app.p12 | gh secret set APK_CLAVE_P12 -R "$repo"
  gh secret set APK_CLAVE_PASSWORD -R "$repo" < contrasena.txt
  echo "Listo. La clave está en $carpeta y en GitHub."
  echo "Copia esa carpeta a un USB u otro lugar seguro. No la mandes por WhatsApp ni correo."
fi
