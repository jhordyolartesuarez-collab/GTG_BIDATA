"""Peso de los informes PDF de Fotos de fuentes (2026-10-09).

Un informe con muchas fotos puede pasar de los ~121 MB que deja adjuntar
Thunderbird. Antes de descargar, la interfaz ofrece hasta tres versiones --
`original` (el PDF de siempre, byte a byte), `medio` y `bajo` -- y las dos
últimas solo existen si salen más livianas que la original. Se achican las
fotos en sí (menos píxeles y más compresión JPEG), nunca con un ZIP.

Solo lectura: no toca fotos guardadas ni observaciones; las fotos se
recomprimen únicamente dentro del PDF que se arma."""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Optional

from PIL import Image

from app.services.foto_fuentes_service import FotoFuenteError


@dataclass(frozen=True)
class Perfil:
    clave: str
    etiqueta: str
    lado_max: Optional[int]  # lado mayor de cada foto, en píxeles (None = sin tocar)
    calidad: Optional[int]  # calidad JPEG de las fotos (None = sin tocar)
    calidad_hoja: Optional[int]  # calidad JPEG del texto/páginas dibujadas (None = la de siempre)
    escala_hoja: float  # factor de resolución de las páginas dibujadas (informe de calidad)


PERFILES: dict[str, Perfil] = {
    "original": Perfil("original", "Original", None, None, None, 1.0),
    "medio": Perfil("medio", "Medio", 1600, 72, 85, 0.75),
    "bajo": Perfil("bajo", "Bajo", 1000, 55, 70, 0.55),
}


def perfil(clave: Optional[str]) -> Perfil:
    """`original` si no viene; error de dominio (400) si no existe."""
    if clave is None or clave == "":
        return PERFILES["original"]
    try:
        return PERFILES[clave.strip().lower()]
    except KeyError:
        raise FotoFuenteError(f"Calidad desconocida '{clave}'.") from None


def recomprimir(jpg: bytes, tam: tuple[int, int], p: Perfil) -> tuple[bytes, tuple[int, int]]:
    """Los bytes JPEG y el tamaño (ancho, alto) a poner en el PDF. Nunca
    devuelve algo más pesado que la entrada: si no mejora, queda la original."""
    if p.lado_max is None or p.calidad is None:
        return jpg, tam
    try:
        with Image.open(io.BytesIO(jpg)) as im:
            im.load()
            if max(im.size) > p.lado_max:
                im = im.resize(
                    (max(1, round(im.width * p.lado_max / max(im.size))), max(1, round(im.height * p.lado_max / max(im.size)))),
                    Image.Resampling.LANCZOS,
                )
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=p.calidad, optimize=True)
            nuevo = buf.getvalue()
            if len(nuevo) >= len(jpg):
                return jpg, tam
            return nuevo, im.size
    except Exception:  # noqa: BLE001 -- PIL levanta de todo con archivos rotos
        return jpg, tam


def opcion(p: Perfil, bytes_: int, *, exacto: bool) -> dict:
    return {"calidad": p.clave, "etiqueta": p.etiqueta, "bytes": int(bytes_), "exacto": exacto}


def solo_mas_livianas(opciones: list[dict]) -> list[dict]:
    """La original siempre; medio y bajo solo si pesan menos que ella, y bajo
    solo si pesa menos que medio."""
    salida = [o for o in opciones if o["calidad"] == "original"]
    if not salida:
        return []
    tope = salida[0]["bytes"]
    for o in opciones:
        if o["calidad"] != "original" and o["bytes"] < tope:
            salida.append(o)
            tope = o["bytes"]
    return salida
