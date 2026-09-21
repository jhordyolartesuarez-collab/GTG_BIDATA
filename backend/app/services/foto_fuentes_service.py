"""Fuentes TOGroup a partir de fotos tomadas por el equipo (sin portal).

Escribe en las MISMAS carpetas que ya consume `togroup_pipeline_service`:
`MODELO_MAN/MODELO_UNIDO.pdf`, `MODELO_ESPEC/MODELO_ESPEC_UNIDO.pdf` y
`MODELO_ALLI/MODELO_A.jpg` (+ `_B`, `_C`... de apoyo). Las fotos crudas de
MAN/ESPEC viven en `<carpeta>/fotos/NNN.jpg` y el PDF se reconstruye entero
tras cada cambio (idempotente). Nunca pisa un archivo que dejó un portal:
si existe y no lo generamos nosotros, se rechaza.
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path

from PIL import Image, ImageOps

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import togroup_pipeline_service as pipeline

TIPOS = ("MAN", "ESPEC", "ALLI")
_MAX_LADO = 2000
_MAX_FOTOS = 40
_MODELO_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\- ]{0,60}$")


class FotoFuenteError(DomainError):
    codigo = "FOTO_FUENTE_INVALIDA"
    status_code = 400


def _carpeta(settings: Settings, modelo: str, tipo: str) -> Path:
    if tipo not in TIPOS:
        raise FotoFuenteError(f"Tipo desconocido '{tipo}'.")
    modelo = modelo.strip()
    if not _MODELO_OK.match(modelo) or ".." in modelo:
        raise FotoFuenteError("Modelo con caracteres no permitidos.")
    pipeline_dir, _ = pipeline._requerir_pipeline_configurado(settings)
    carpeta = pipeline._carpeta_modelo_segura(pipeline_dir / "BASURA_UI", modelo, f"_{tipo}")
    if carpeta is None:
        raise FotoFuenteError("Modelo con caracteres no permitidos.")
    return carpeta


def _pdf_destino(carpeta: Path, modelo: str, tipo: str) -> Path:
    return carpeta / (f"{modelo}_UNIDO.pdf" if tipo == "MAN" else f"{modelo}_ESPEC_UNIDO.pdf")


def _fotos(carpeta: Path, tipo: str, modelo: str) -> list[Path]:
    if tipo == "ALLI":
        return sorted(p for p in carpeta.glob(f"{modelo}_?.jpg")) if carpeta.is_dir() else []
    return sorted((carpeta / "fotos").glob("*.jpg")) if (carpeta / "fotos").is_dir() else []


def _normalizar(datos: bytes) -> bytes:
    """Orienta según EXIF, reduce a `_MAX_LADO` y recodifica JPEG (el celular
    manda 4-8 MB por foto). Bytes que no son imagen -> error de dominio."""
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(datos))).convert("RGB")
    except Exception as exc:
        raise FotoFuenteError("El archivo no es una imagen válida.") from exc
    img.thumbnail((_MAX_LADO, _MAX_LADO))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def _reemplazar(destino: Path, datos: bytes) -> None:
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    tmp.write_bytes(datos)
    os.replace(tmp, destino)


def _rearmar_pdf(carpeta: Path, modelo: str, tipo: str) -> None:
    destino = _pdf_destino(carpeta, modelo, tipo)
    fotos = _fotos(carpeta, tipo, modelo)
    if not fotos:
        destino.unlink(missing_ok=True)
        return
    imgs = [Image.open(p).convert("RGB") for p in fotos]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=150)
    _reemplazar(destino, buf.getvalue())


def _reletrar_alli(carpeta: Path, modelo: str) -> None:
    """Deja `_A`, `_B`... contiguas: `_A` siempre existe si hay alguna foto
    (es la única que el pipeline manda a Copilot)."""
    existentes = _fotos(carpeta, "ALLI", modelo)
    tmp = [p.rename(p.with_suffix(".jpg.mv")) for p in existentes]
    for i, p in enumerate(tmp):
        p.rename(carpeta / f"{modelo}_{chr(65 + i)}.jpg")


def _bloqueada_por_portal(carpeta: Path) -> bool:
    """Hay archivos y no los generamos nosotros (sin marcador `.fotos`)."""
    return carpeta.is_dir() and not (carpeta / ".fotos").exists() and any(carpeta.iterdir())


def agregar(settings: Settings, modelo: str, tipo: str, datos: bytes) -> dict:
    modelo = modelo.strip()
    carpeta = _carpeta(settings, modelo, tipo)
    if _bloqueada_por_portal(carpeta):
        raise FotoFuenteError(f"Ya hay una fuente {tipo} de portal para {modelo}; no se sobreescribe.")
    jpg = _normalizar(datos)
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / ".fotos").touch()
    fotos = _fotos(carpeta, tipo, modelo)
    if len(fotos) >= _MAX_FOTOS:
        raise FotoFuenteError(f"Máximo {_MAX_FOTOS} fotos por fuente.")
    if tipo == "ALLI":
        _reemplazar(carpeta / f"{modelo}_{chr(65 + len(fotos))}.jpg", jpg)
    else:
        (carpeta / "fotos").mkdir(parents=True, exist_ok=True)
        n = int(fotos[-1].stem) + 1 if fotos else 1
        _reemplazar(carpeta / "fotos" / f"{n:03d}.jpg", jpg)
        _rearmar_pdf(carpeta, modelo, tipo)
    return estado(settings, modelo)


def eliminar(settings: Settings, modelo: str, tipo: str, indice: int) -> dict:
    """`indice` base 0 en el orden en que se tomaron."""
    modelo = modelo.strip()
    carpeta = _carpeta(settings, modelo, tipo)
    fotos = _fotos(carpeta, tipo, modelo)
    if not 0 <= indice < len(fotos):
        raise FotoFuenteError("Foto inexistente.")
    fotos[indice].unlink()
    if tipo == "ALLI":
        _reletrar_alli(carpeta, modelo)
    else:
        _rearmar_pdf(carpeta, modelo, tipo)
    return estado(settings, modelo)


def estado(settings: Settings, modelo: str) -> dict:
    modelo = modelo.strip()
    out = {}
    for tipo in TIPOS:
        carpeta = _carpeta(settings, modelo, tipo)
        out[tipo] = {
            "fotos": len(_fotos(carpeta, tipo, modelo)),
            "portal": _bloqueada_por_portal(carpeta),
        }
    return out
