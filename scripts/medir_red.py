"""Mide la red hacia GTG.BIDATA separando cada tramo (Fase 2 de rendimiento,
docs/RENDIMIENTO_FASE2.md): DNS, conexión TCP, TLS, espera del primer byte
(red + servidor), tiempo del servidor (cabecera Server-Timing) y descarga.

Solo biblioteca estándar. Solo hace GET a rutas PÚBLICAS de solo lectura
(/api/health/live, la página inicial y su JS principal): no inicia sesión, no
escribe nada y no necesita el .env.

IMPORTANTE: medir la URL de Funnel DESDE LA MISMA PC que corre el backend no
pasa por Funnel (MagicDNS la resuelve dentro de la tailnet). Para medir Funnel
de verdad, correrlo desde otra PC sin Tailscale (o con Tailscale apagado), por
ejemplo con datos móviles compartidos.

Uso:
    python scripts/medir_red.py https://NOMBRE.tailXXXX.ts.net
    python scripts/medir_red.py http://127.0.0.1:8000 https://NOMBRE.tailXXXX.ts.net --repeticiones 10
    python scripts/medir_red.py ... --salida medicion_red.json
"""
from __future__ import annotations

import argparse
import http.client
import json
import re
import socket
import ssl
import statistics
import sys
import time
from urllib.parse import urlsplit

_RUTA_SALUD = "/api/health/live"


def _ms(desde: float) -> float:
    return (time.perf_counter() - desde) * 1000


def _server_timing(valor: str | None) -> float | None:
    if not valor:
        return None
    m = re.search(r"app;dur=([0-9.]+)", valor)
    return float(m.group(1)) if m else None


class _Conexion:
    """Una conexión HTTP(S) abierta a mano para cronometrar cada tramo."""

    def __init__(self, base: str, timeout: float) -> None:
        partes = urlsplit(base)
        self.https = partes.scheme == "https"
        self.host = partes.hostname or ""
        self.port = partes.port or (443 if self.https else 80)
        self.timeout = timeout
        self.tiempos: dict[str, float] = {}

        t = time.perf_counter()
        info = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        self.tiempos["dns_ms"] = _ms(t)

        t = time.perf_counter()
        sock = socket.create_connection(info[0][4][:2], timeout=timeout)
        self.tiempos["tcp_ms"] = _ms(t)

        if self.https:
            t = time.perf_counter()
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
            self.tiempos["tls_ms"] = _ms(t)
        else:
            self.tiempos["tls_ms"] = 0.0

        clase = http.client.HTTPSConnection if self.https else http.client.HTTPConnection
        self.conn = clase(self.host, self.port, timeout=timeout)
        self.conn.sock = sock

    def get(self, ruta: str) -> dict:
        t = time.perf_counter()
        self.conn.request("GET", ruta, headers={
            "Host": self.host if self.port in (80, 443) else f"{self.host}:{self.port}",
            "Accept-Encoding": "gzip",
            "Cache-Control": "no-cache",
            "User-Agent": "GTG-medir-red/1.0",
        })
        resp = self.conn.getresponse()
        ttfb = _ms(t)
        t2 = time.perf_counter()
        cuerpo = resp.read()
        descarga = _ms(t2)
        servidor = _server_timing(resp.getheader("Server-Timing"))
        return {
            "status": resp.status,
            "primer_byte_ms": ttfb,
            "servidor_ms": servidor,
            "red_ms": (ttfb - servidor) if servidor is not None else None,
            "descarga_ms": descarga,
            "bytes": len(cuerpo),
            "cuerpo": cuerpo,
            "gzip": (resp.getheader("Content-Encoding") or "") == "gzip",
        }

    def cerrar(self) -> None:
        self.conn.close()


def _js_principal(base: str, timeout: float) -> str | None:
    c = _Conexion(base, timeout)
    try:
        html = c.get("/")["cuerpo"]
    finally:
        c.cerrar()
    if html[:2] == b"\x1f\x8b":
        import gzip
        html = gzip.decompress(html)
    m = re.search(rb'src="(/assets/index-[^"]+\.js)"', html)
    return m.group(1).decode() if m else None


def _mediana(valores: list) -> float | None:
    limpios = [v for v in valores if v is not None]
    return round(statistics.median(limpios), 1) if limpios else None


def _p95(valores: list) -> float | None:
    limpios = sorted(v for v in valores if v is not None)
    if not limpios:
        return None
    return round(limpios[min(len(limpios) - 1, int(round(0.95 * (len(limpios) - 1))))], 1)


def medir(base: str, repeticiones: int, timeout: float) -> dict:
    nuevas: list[dict] = []
    reusadas: list[dict] = []
    for _ in range(repeticiones):
        c = _Conexion(base, timeout)
        try:
            primera = c.get(_RUTA_SALUD)
            nuevas.append({**c.tiempos, **{k: v for k, v in primera.items() if k != "cuerpo"}})
            # Misma conexión: así trabaja el navegador después de la primera
            # petición (keep-alive). Es el costo de CADA sondeo/clic.
            segunda = c.get(_RUTA_SALUD)
            reusadas.append({k: v for k, v in segunda.items() if k != "cuerpo"})
        finally:
            c.cerrar()
        time.sleep(0.2)

    resultado = {
        "base": base,
        "repeticiones": repeticiones,
        "conexion_nueva": {
            "dns_ms": _mediana([m["dns_ms"] for m in nuevas]),
            "tcp_ms": _mediana([m["tcp_ms"] for m in nuevas]),
            "tls_ms": _mediana([m["tls_ms"] for m in nuevas]),
            "primer_byte_ms": _mediana([m["primer_byte_ms"] for m in nuevas]),
        },
        "conexion_reusada": {
            "primer_byte_ms_mediana": _mediana([m["primer_byte_ms"] for m in reusadas]),
            "primer_byte_ms_p95": _p95([m["primer_byte_ms"] for m in reusadas]),
            "servidor_ms_mediana": _mediana([m["servidor_ms"] for m in reusadas]),
            "red_ms_mediana": _mediana([m["red_ms"] for m in reusadas]),
        },
    }

    js = _js_principal(base, timeout)
    if js:
        c = _Conexion(base, timeout)
        try:
            d = c.get(js + "?medicion=" + str(int(time.time())))
        finally:
            c.cerrar()
        kbps = (d["bytes"] / 1024) / (d["descarga_ms"] / 1000) if d["descarga_ms"] > 0 else None
        resultado["descarga_js"] = {
            "ruta": js, "bytes_transferidos": d["bytes"], "gzip": d["gzip"],
            "primer_byte_ms": round(d["primer_byte_ms"], 1), "descarga_ms": round(d["descarga_ms"], 1),
            "velocidad_kb_s": round(kbps, 0) if kbps else None,
        }
    return resultado


def _imprimir(r: dict) -> None:
    n, u = r["conexion_nueva"], r["conexion_reusada"]
    print(f"\n=== {r['base']} ({r['repeticiones']} repeticiones, medianas) ===")
    print(f"  Conexion nueva : DNS {n['dns_ms']} ms | TCP {n['tcp_ms']} ms | TLS {n['tls_ms']} ms | "
          f"primer byte {n['primer_byte_ms']} ms")
    print(f"  Conexion reusada (cada clic/sondeo): primer byte {u['primer_byte_ms_mediana']} ms "
          f"(p95 {u['primer_byte_ms_p95']} ms) = servidor {u['servidor_ms_mediana']} ms + red {u['red_ms_mediana']} ms")
    d = r.get("descarga_js")
    if d:
        print(f"  Descarga del JS principal: {d['bytes_transferidos'] / 1024:.0f} KB "
              f"({'gzip' if d['gzip'] else 'sin comprimir'}) en {d['descarga_ms']} ms -> {d['velocidad_kb_s']} KB/s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bases", nargs="+", help="URL base, p. ej. http://127.0.0.1:8000 o https://NOMBRE.ts.net")
    parser.add_argument("--repeticiones", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--salida", help="Guarda el resultado en este archivo JSON")
    args = parser.parse_args()

    resultados = []
    for base in args.bases:
        try:
            r = medir(base.rstrip("/"), args.repeticiones, args.timeout)
        except Exception as exc:  # noqa: BLE001 -- se informa y se sigue con la otra URL
            print(f"\n=== {base} === ERROR: {exc}", file=sys.stderr)
            continue
        _imprimir(r)
        resultados.append(r)
    if args.salida:
        with open(args.salida, "w", encoding="utf-8") as fh:
            json.dump(resultados, fh, ensure_ascii=False, indent=2)
        print(f"\nResultado guardado en {args.salida}")
    return 0 if resultados else 1


if __name__ == "__main__":
    raise SystemExit(main())
