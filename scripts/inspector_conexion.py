"""Inspector de conexión de GTG.BIDATA: vigila en la terminal, cada N segundos,
cada tramo por el que llega un usuario y avisa cuando uno se cae o vuelve.

  backend   http://127.0.0.1:8000/api/health/live (la PC servidora)
  funnel    CADA relay público del Funnel por separado (DNS de 8.8.8.8 +
            --resolve): desde esta PC el nombre .ts.net se resuelve DENTRO de
            Tailscale y daría un falso OK (docs/REGLAS_ANTES_DE_CADA_PROMPT.md, regla 6).
            Un relay caído = ~la mitad de las conexiones de los celulares fallan.
            Con TAILSCALE_FUNNEL=false en .env (apagado a propósito) no se prueba.
  app       https://app.gtgbidata.org/api/health/live: la entrada del equipo (docs/ENTRADA_CLOUDFLARE.md).
            Cloudflare -> túnel -> backend.
  netlify   <netlify>/api/health/live: la entrada anterior, de respaldo. Aquí se ven
            los 500/502/504 que el backend nunca registra.
  cloudflare  https://api.gtgbidata.org/api/health/live: Cloudflare Tunnel
            (cloudflared como servicio de Windows) -> backend, para compararlo
            con el Funnel.
  supabase  <SUPABASE_URL>/auth/v1/health con la clave del .env (nunca se imprime).
  salida a internet  falla solo si app, netlify, cloudflare y supabase fallan en la
            misma ronda: supabase ni pasa por el backend, así que lo caído es la
            red de esta PC, no los servicios.

Cada prueba externa que falla se repite una vez antes de contarla como caída:
el 2026-11-23 hubo 41 "SE CAYÓ" de un solo TimeoutError (7 de supabase) que
ni Cloudflare ni Netlify registraron -- cortes cortos de la salida de esta PC.

Solo LEE: GET a rutas de salud, no inicia sesión ni escribe nada, salvo los
cambios de estado en logs/inspector_conexion.log. Ctrl+C para salir.

Uso:  python scripts/inspector_conexion.py [--cada 30] [--una-vez]
"""
from __future__ import annotations

import argparse
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUNNEL = "desktop-qsrknno.tail7a3fb3.ts.net"
APP = "https://app.gtgbidata.org"
NETLIFY = "https://gtg-bidata.netlify.app"
CLOUDFLARE = "https://api.gtgbidata.org"
SALUD = "/api/health/live"
TIMEOUT = 15

VERDE, ROJO, GRIS, FIN = "\033[32m", "\033[31m", "\033[90m", "\033[0m"


def leer_env(ruta: Path) -> dict[str, str]:
    valores: dict[str, str] = {}
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$", linea)
            if m and not linea.lstrip().startswith("#"):
                valores[m[1]] = m[2].strip('"').strip("'")
    return valores


def ips_de_nslookup(salida: str) -> list[str]:
    """IPv4 de la respuesta (lo que va después de 'Name:'/'Nombre:'), nunca la del servidor DNS."""
    m = re.search(r"^(?:Name|Nombre):", salida, flags=re.MULTILINE)
    return re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", salida[m.end():] if m else "")


def relays_funnel() -> list[str]:
    try:
        r = subprocess.run(["nslookup", FUNNEL, "8.8.8.8"], capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return ips_de_nslookup(r.stdout)


def _ms(t0: float) -> str:
    return f"{(time.monotonic() - t0) * 1000:.0f}ms"


def get(url: str, cabeceras: dict[str, str] | None = None) -> tuple[bool, str]:
    t0 = time.monotonic()
    try:
        # Cloudflare responde 403 (error 1010) al User-Agent "Python-urllib".
        cabeceras = {"User-Agent": "GTG-inspector", **(cabeceras or {})}
        with urllib.request.urlopen(urllib.request.Request(url, headers=cabeceras), timeout=TIMEOUT) as r:
            # Un 200 con la página en vez del JSON de salud: /api no está llegando al backend (falta la ruta sin Worker).
            if "json" not in r.headers.get("Content-Type", ""):
                return False, f"{r.status} pero no es la API"
            return r.status == 200, f"{r.status} {_ms(t0)}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 -- cualquier fallo de red es un FALLA con su tipo
        return False, type(getattr(e, "reason", e)).__name__


def get_por_ip(ip: str) -> tuple[bool, str]:
    """GET de salud al Funnel entrando por UN relay (equivale a curl --resolve)."""
    t0 = time.monotonic()
    try:
        with socket.create_connection((ip, 443), timeout=TIMEOUT) as crudo:
            with ssl.create_default_context().wrap_socket(crudo, server_hostname=FUNNEL) as s:
                s.settimeout(TIMEOUT)
                s.sendall(f"GET {SALUD} HTTP/1.1\r\nHost: {FUNNEL}\r\nConnection: close\r\n\r\n".encode())
                linea = s.recv(64).split(b"\r\n", 1)[0].decode(errors="replace")
        codigo = linea.split(" ")[1] if " " in linea else "?"
        return codigo == "200", f"{codigo} {_ms(t0)}"
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__


def con_reintento(prueba, *args) -> tuple[bool, str]:
    """Solo dos fallas seguidas son caída; una suelta queda a la vista en el detalle."""
    ok, detalle = prueba(*args)
    if ok:
        return ok, detalle
    ok, segundo = prueba(*args)
    return ok, f"{segundo} (2º intento; 1º: {detalle})" if ok else segundo


def ronda(env: dict[str, str]) -> list[tuple[str, bool, str]]:
    r = [("backend", *get(f"http://127.0.0.1:8000{SALUD}"))]
    if env.get("TAILSCALE_FUNNEL", "").lower() != "false":
        ips = relays_funnel()
        r += [(f"funnel {ip}", *con_reintento(get_por_ip, ip)) for ip in ips] or [("funnel", False, "DNS sin respuesta")]
    externos = [(n, *con_reintento(get, u + SALUD)) for n, u in (("app", APP), ("netlify", NETLIFY), ("cloudflare", CLOUDFLARE))]
    url, clave = env.get("SUPABASE_URL", ""), env.get("SUPABASE_SERVICE_KEY", "")
    externos.append(("supabase", *con_reintento(get, url.rstrip("/") + "/auth/v1/health", {"apikey": clave})) if url and clave
                    else ("supabase", True, "sin configurar"))
    salida = any(ok for _, ok, _ in externos)
    return r + externos + [("salida a internet", salida, "" if salida else "fallan app, netlify, cloudflare y supabase: es la red de esta PC")]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cada", type=int, default=30, help="segundos entre rondas (30)")
    p.add_argument("--una-vez", action="store_true", help="una sola ronda y salir")
    args = p.parse_args()
    os.system("")  # activa los colores ANSI en la consola de Windows
    env = leer_env(RAIZ / ".env")
    log = RAIZ / "logs" / "inspector_conexion.log"
    log.parent.mkdir(exist_ok=True)
    previo: dict[str, bool] = {}
    print(f"Inspector de conexión GTG.BIDATA -- cada {args.cada}s, cambios en {log}. Ctrl+C para salir.")
    while True:
        hora = datetime.now().strftime("%H:%M:%S")
        partes, cambios = [], []
        for nombre, ok, detalle in ronda(env):
            partes.append(f"{VERDE if ok else ROJO}{nombre} {'OK' if ok else 'FALLA'}{FIN} {GRIS}{detalle}{FIN}")
            if previo.get(nombre, True) != ok:  # también lo que ya está caído al arrancar
                cambios.append(f"{nombre} {'VOLVIÓ' if ok else 'SE CAYÓ'} ({detalle})")
            previo[nombre] = ok
        print(f"{hora}  " + " | ".join(partes), flush=True)
        for c in cambios:
            print(f"{ROJO if 'CAYÓ' in c else VERDE}  >>> {c}{FIN}\a", flush=True)
            with log.open("a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {c}\n")
        if args.una_vez:
            return
        time.sleep(args.cada)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
