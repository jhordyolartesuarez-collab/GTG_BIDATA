"""Genera los iconos PWA de GTG.BIDATA (fase de identidad "Racionalismo
cartesiano contemporáneo", 2026-08-06 -- sustituye el icono provisional de
anillos concéntricos de la fase PWA anterior, 2026-08-05).

Reproduce en rasterizado la misma geometría que
`frontend/src/components/brand/Logo.tsx`/`frontend/public/favicon.svg`: un
círculo abierto trazado a compás (se lee como "G" de GTG) con un travesaño
dorado que cierra la abertura hacia el centro, dos ejes cartesianos muy
tenues cruzando detrás, y un punto dorado en el origen. Ninguna referencia a
Descartes, sin logotipo SAFARI, sin imágenes de producto. Generado con
zlib/struct de la librería estándar -- ninguna dependencia nueva (Pillow no
está instalado y no hace falta para esto).

Uso: backend/.venv/Scripts/python.exe scripts/generate_pwa_icons.py
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

PAPEL = (247, 242, 231)      # --color-bg
TINTA = (28, 60, 94)         # --color-info (azul tinta profundo)
DORADO = (163, 129, 47)      # --color-accent-gold

OUT_DIR = Path(__file__).resolve().parents[1] / "frontend" / "public" / "icons"

# Geometría del arco abierto (mismos ángulos que Logo.tsx: 35°..325°, hueco
# hacia la derecha) y del travesaño/punto central, en coordenadas del
# viewBox lógico 0..64, escaladas a `size` al rasterizar.
CENTER = (32.0, 32.0)
RADIUS = 22.0
GAP_HALF_ANGLE_DEG = 35.0
STROKE = 4.5
CROSSBAR_X_START = 33.5  # extremo interior del travesaño (hacia el centro)


def _dist_to_arc(x: float, y: float) -> float:
    """Distancia del punto (x,y) al arco abierto del círculo (excluye el hueco)."""
    dx, dy = x - CENTER[0], y - CENTER[1]
    dist_center = math.hypot(dx, dy)
    angle = math.degrees(math.atan2(-dy, dx)) % 360  # y invertido (SVG y crece hacia abajo)
    # Hueco: ángulos entre -35° y 35° (equivalente a >325 o <35 en 0..360)
    in_gap = angle <= GAP_HALF_ANGLE_DEG or angle >= (360 - GAP_HALF_ANGLE_DEG)
    if in_gap:
        return float("inf")
    return abs(dist_center - RADIUS)


def _dist_to_crossbar(x: float, y: float) -> float:
    if not (CROSSBAR_X_START - STROKE / 2 <= x <= CENTER[0] + RADIUS):
        return float("inf")
    return abs(y - CENTER[1])


def _pixel(px: int, py: int, size: int) -> tuple[int, int, int, int]:
    # Coordenadas lógicas (viewBox 64) para este pixel de salida.
    x = (px + 0.5) / size * 64
    y = (py + 0.5) / size * 64
    scale = size / 64

    if math.hypot(x - CENTER[0], y - CENTER[1]) <= 2.75:
        return (*DORADO, 255)
    if _dist_to_crossbar(x, y) <= (STROKE / 2):
        return (*DORADO, 255)
    if _dist_to_arc(x, y) <= (STROKE / 2):
        return (*TINTA, 255)

    # Ejes cartesianos tenues (1px lógico) sobre el papel.
    axis_px = 1.0 / max(scale, 1.0)
    if abs(x - CENTER[0]) <= axis_px / 2 or abs(y - CENTER[1]) <= axis_px / 2:
        r = round(PAPEL[0] * 0.94 + TINTA[0] * 0.06)
        g = round(PAPEL[1] * 0.94 + TINTA[1] * 0.06)
        b = round(PAPEL[2] * 0.94 + TINTA[2] * 0.06)
        return (r, g, b, 255)

    return (*PAPEL, 255)


def _encode_png(size: int) -> bytes:
    rows = []
    for y in range(size):
        row = bytearray([0])  # filtro "none" por scanline
        for x in range(size):
            row.extend(_pixel(x, y, size))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8 bit, color type 6 = RGBA
    idat = zlib.compress(raw, 9)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for size, name in ((192, "icon-192.png"), (512, "icon-512.png"), (180, "apple-touch-icon.png")):
        path = OUT_DIR / name
        path.write_bytes(_encode_png(size))
        print(f"Generado: {path} ({size}x{size})")


if __name__ == "__main__":
    main()
