"""Helper de una sola fuente de verdad para Tailscale Funnel (fase 2026-08-06,
ver docs/TAILSCALE_FUNNEL_OPERATIONS.md). Los scripts .cmd remotos llaman a
este script en vez de reimplementar el parseo de `tailscale status --json`
en cada uno -- evita codificar el hostname del tailnet en varios lugares
(sección 15/36 del encargo).

Subcomandos (todos imprimen texto plano en stdout, pensado para `for /f` en
CMD; sin PowerShell en ningún punto -- esto es un script de Python invocado
directamente, subprocess llama a tailscale.exe/sc.exe como binarios nativos):

  diagnostico     Bloque de auditoría de solo lectura (no cambia nada).
  hostname        Imprime solo el DNSName real (sin punto final) o nada si no hay.
  funnel-on PORT  Activa Funnel hacia 127.0.0.1:PORT (--bg --yes).
  funnel-off      Apaga Funnel (tailscale funnel reset) y confirma.
  funnel-status   Imprime "ON <url>" o "OFF".

Nunca imprime claves, tokens ni el nombre completo del tailnet más allá del
hostname público (que de todas formas es la URL que Funnel publica).
"""
from __future__ import annotations

import json
import subprocess
import sys

TAILSCALE_EXE = r"C:\Program Files\Tailscale\tailscale.exe"
FUNNEL_PORTS = (443, 8443, 10000)


def _run(args: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(
        [TAILSCALE_EXE, *args], capture_output=True, text=True, timeout=timeout,
    )


def _status_json() -> dict:
    proc = _run(["status", "--json"])
    if proc.returncode != 0:
        raise RuntimeError(f"tailscale status --json devolvió {proc.returncode}: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def _service_status() -> str:
    try:
        proc = subprocess.run(
            ["sc", "query", "Tailscale"], capture_output=True, text=True, timeout=10,
        )
    except FileNotFoundError:
        return "desconocido (sc.exe no disponible)"
    # `sc query` traduce las etiquetas ("ESTADO" en Windows en español) pero
    # el nombre del estado en sí (RUNNING/STOPPED/PAUSED/...) siempre queda
    # en inglés -- se busca por eso en vez de por la etiqueta localizada.
    for keyword in ("RUNNING", "STOPPED", "PAUSED", "START_PENDING", "STOP_PENDING"):
        for line in proc.stdout.splitlines():
            if keyword in line:
                return line.strip()
    return "desconocido"


def cmd_diagnostico() -> int:
    print("=== DIAGNOSTICO TAILSCALE (solo lectura) ===")
    try:
        ver = _run(["version"]).stdout.splitlines()[0].strip()
    except Exception as exc:
        print(f"Tailscale binario: ERROR ({exc})")
        return 1
    print(f"Version: {ver}")
    print(f"Servicio Windows: {_service_status()}")

    try:
        status = _status_json()
    except Exception as exc:
        print(f"Estado: ERROR ({exc})")
        return 1

    backend_state = status.get("BackendState", "?")
    print(f"BackendState: {backend_state}")
    self_info = status.get("Self", {})
    print(f"Dispositivo: {self_info.get('HostName', '?')}")
    dns_name = (self_info.get("DNSName") or "").rstrip(".")
    # "MagicDNSEnabled" no es un campo estable entre versiones de `tailscale
    # status --json` -- se infiere en su lugar de MagicDNSSuffix (solo se
    # asigna cuando MagicDNS está activo para el tailnet).
    magic_dns_on = bool(status.get("MagicDNSSuffix"))
    print(f"MagicDNS habilitado: {'sí' if magic_dns_on else 'no'}")
    print(f"DNSName (hostname público potencial de Funnel): {dns_name or '(vacío -- MagicDNS no asignó nombre)'}")
    caps = self_info.get("Capabilities", []) or []
    print(f"Capacidad HTTPS del nodo: {'sí' if 'https' in caps else 'no confirmada'}")
    print(f"Online: {self_info.get('Online', '?')}")

    funnel = _run(["funnel", "status"])
    print(f"Estado actual de Funnel: {funnel.stdout.strip() or funnel.stderr.strip()}")
    serve = _run(["serve", "status"])
    print(f"Estado actual de Serve: {serve.stdout.strip() or serve.stderr.strip()}")
    print("=== FIN DIAGNOSTICO ===")
    return 0


def cmd_hostname() -> int:
    try:
        status = _status_json()
    except Exception:
        return 1
    dns_name = (status.get("Self", {}).get("DNSName") or "").rstrip(".")
    if dns_name:
        print(dns_name)
        return 0
    return 1


def cmd_funnel_on(port: int) -> int:
    if port not in (8000,):  # ponytail: este backend solo corre en 8000; endurece el uso incorrecto del script.
        print(f"ERROR: puerto local {port} no esperado para GTG.BIDATA (se espera 8000).", file=sys.stderr)
        return 1
    proc = _run(["funnel", "--bg", "--yes", str(port)], timeout=30)
    if proc.returncode != 0:
        print("ERROR al activar Funnel:", file=sys.stderr)
        print(proc.stdout.strip(), file=sys.stderr)
        print(proc.stderr.strip(), file=sys.stderr)
        return 1
    return cmd_funnel_status()


def cmd_funnel_off(port: int) -> int:
    # NUNCA "tailscale funnel reset"/"serve reset": este equipo ya tenía una
    # configuración de Serve preexistente y ajena en el puerto 5443 (detectada
    # en la auditoría de esta fase, ver docs/TAILSCALE_FUNNEL_OPERATIONS.md) --
    # "reset" borra TODOS los puertos, no solo el nuestro. Se apaga solo el
    # puerto público 443 (el que usa GTG.BIDATA) con `--https=443 off` --
    # confirmado como el comando correcto en esta versión de Tailscale
    # (v1.98.4): la forma "<puerto-local> off" que sugiere la documentación
    # de `tailscale serve` da "the CLI for serve and funnel has changed" al
    # aplicarse a `funnel` -- probado y descartado durante esta fase. El
    # propio `tailscale funnel <puerto> on` imprime el comando de apagado
    # correcto ("To disable the proxy, run: tailscale funnel --https=443
    # off"), que es justamente este. El puerto 5443 (Serve preexistente,
    # ajeno a este proyecto) nunca se toca porque no es 443.
    del port  # el puerto local ya no es necesario para apagar -- ver nota arriba
    proc = _run(["funnel", "--https=443", "off"], timeout=20)
    # Idempotente a propósito: "detener" no debe fallar si Funnel ya estaba
    # apagado (p. ej. una segunda ejecución de DETENER_GTG_BIDATA_REMOTO.cmd,
    # o si se apagó manualmente antes) -- Tailscale responde "failed to
    # remove web serve: handler does not exist" en ese caso, que es el
    # estado deseado, no un error real.
    if proc.returncode != 0 and "does not exist" not in (proc.stderr or ""):
        print("ERROR al desactivar Funnel:", file=sys.stderr)
        print(proc.stdout.strip(), file=sys.stderr)
        print(proc.stderr.strip(), file=sys.stderr)
        return 1
    return cmd_funnel_status()


def cmd_funnel_status() -> int:
    proc = _run(["funnel", "status", "--json"])
    if proc.returncode != 0:
        print("OFF")
        return 0
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        print("OFF")
        return 0
    allow_funnel = data.get("AllowFunnel") or {}
    if allow_funnel:
        for hostport, enabled in allow_funnel.items():
            if enabled:
                print(f"ON https://{hostport.split(':')[0]}")
                return 0
    print("OFF")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd, *rest = argv
    if cmd == "diagnostico":
        return cmd_diagnostico()
    if cmd == "hostname":
        return cmd_hostname()
    if cmd == "funnel-on":
        port = int(rest[0]) if rest else 8000
        return cmd_funnel_on(port)
    if cmd == "funnel-off":
        port = int(rest[0]) if rest else 8000
        return cmd_funnel_off(port)
    if cmd == "funnel-status":
        return cmd_funnel_status()
    print(f"Subcomando desconocido: {cmd}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
