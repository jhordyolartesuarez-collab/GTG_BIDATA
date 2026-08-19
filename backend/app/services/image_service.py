"""Resolución segura de la imagen de producto por SKU (vista previa de ficha
técnica). Solo lectura -- nunca escribe, mueve, renombra ni recomprime ningún
archivo de los repositorios de imágenes.

Principios de diseño (ver docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md):
- La única convención real confirmada por auditoría es `{SKU}.{ext}` con SKU
  puramente numérico (7,139 de 7,139 nombres de archivo únicos) -- por eso la
  resolución es una comprobación DIRECTA de existencia (`Path.exists()`) para
  cada carpeta candidata, nunca un índice completo de directorio en memoria.
- `_backup_originales` nunca se consulta -- las rutas configuradas
  (PRODUCT_IMAGES_SAFARI_DIR/PRODUCT_IMAGES_AUTOPARTES_DIR) deben apuntar a
  las carpetas operativas, y aunque apuntaran mal, este módulo nunca construye
  una ruta que contenga ese nombre de subcarpeta.
- Ninguna ruta local llega nunca al llamador (API) -- solo carpeta lógica
  ("safari"/"autopartes"), estado, tamaño y fecha de modificación.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

from app.core.config import Settings
from app.core.exceptions import InvalidSkuError
from app.core.logging import get_logger

logger = get_logger()

# Confirmado por auditoría (reports/technical_sheet/product_image_inventory_summary.json,
# sección "convenciones_de_nombre"): el 100% de los 7,139 SKU reales de ambos
# repositorios son puramente numéricos, sin sufijos ni separadores. Se exige
# ese patrón exacto -- rechaza cualquier separador de ruta, "..", ruta
# absoluta o comodín antes de tocar el disco (sección 15 del encargo).
_SKU_RE = re.compile(r"^\d{1,20}$")

ImageStatus = Literal["ENCONTRADA", "NO_ENCONTRADA", "VACIA", "ILEGIBLE", "AMBIGUA"]
Carpeta = Literal["safari", "autopartes"]

_CONTENT_TYPES: dict[str, str] = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
# Firma binaria mínima de cada formato admitido -- verificación barata (unos
# pocos bytes leídos, nunca decodifica la imagen completa) para detectar un
# archivo con extensión engañosa o dañado, sin depender de una librería de
# imágenes nueva (no había Pillow ya instalado en backend/.venv; esto cubre
# el caso real con la biblioteca estándar).
_MAGIC_SIGNATURES: dict[str, bytes] = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
}


def validar_sku(sku: str) -> str:
    sku = (sku or "").strip()
    if not _SKU_RE.match(sku):
        raise InvalidSkuError(
            f"SKU inválido para resolución de imagen: '{sku}'. Se esperaba un valor "
            "puramente numérico (la única convención real confirmada por auditoría), "
            "sin separadores de ruta ni caracteres especiales."
        )
    return sku


@dataclass(frozen=True)
class ImageLookupResult:
    status: ImageStatus
    path: Optional[Path]
    carpeta: Optional[Carpeta]
    content_type: Optional[str]
    size_bytes: Optional[int]
    mtime: Optional[float]
    advertencia: Optional[str] = None

    @property
    def etag(self) -> Optional[str]:
        """ETag débil barato (mtime+tamaño), sin leer el archivo completo --
        suficiente para invalidación de caché HTTP de una imagen que cambia
        con muy poca frecuencia."""
        if self.path is None or self.mtime is None or self.size_bytes is None:
            return None
        return f'W/"{self.carpeta}-{self.path.name}-{int(self.mtime)}-{self.size_bytes}"'


def _folder_order(settings: Settings, l_negocio: Optional[str]) -> list[tuple[Carpeta, Optional[Path]]]:
    """Sección 16 del encargo: AUTOPARTES prioriza autopartes/ luego safari/;
    cualquier otro valor (o ausente) prioriza safari/ luego autopartes/."""
    safari: tuple[Carpeta, Optional[Path]] = ("safari", settings.PRODUCT_IMAGES_SAFARI_DIR)
    autopartes: tuple[Carpeta, Optional[Path]] = ("autopartes", settings.PRODUCT_IMAGES_AUTOPARTES_DIR)
    if (l_negocio or "").strip().upper() == "AUTOPARTES":
        return [autopartes, safari]
    return [safari, autopartes]


def _find_in_folder(folder: Path, sku: str, extensions: list[str]) -> Optional[Path]:
    if not folder.is_dir():
        return None
    try:
        folder_resolved = folder.resolve()
    except OSError:
        return None
    for ext in extensions:
        candidate = folder / f"{sku}{ext}"
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        # Defensa en profundidad: aunque el nombre ya se construyó a partir de
        # un SKU validado (sin separadores ni ".."), se verifica que la ruta
        # resuelta siga siendo hija DIRECTA de la carpeta configurada antes de
        # tocar el disco -- nunca sigue symlinks/reparse points hacia fuera.
        if resolved.parent != folder_resolved:
            continue
        if resolved.is_file():
            return resolved
    return None


def _classify_file(path: Path) -> tuple[ImageStatus, Optional[str]]:
    """(status, content_type). VACIA para 0 bytes (234 archivos así
    confirmados en el repositorio real, ver auditoría); ILEGIBLE si la
    extensión no está admitida o la firma binaria no coincide."""
    try:
        size = path.stat().st_size
    except OSError:
        return "ILEGIBLE", None
    if size == 0:
        return "VACIA", None
    ext = path.suffix.lower()
    content_type = _CONTENT_TYPES.get(ext)
    signature = _MAGIC_SIGNATURES.get(ext)
    if content_type is None or signature is None:
        return "ILEGIBLE", None
    try:
        with open(path, "rb") as fh:
            header = fh.read(len(signature))
    except OSError:
        return "ILEGIBLE", None
    if header != signature:
        return "ILEGIBLE", None
    return "ENCONTRADA", content_type


# --- Caché ligera: solo metadatos (nunca los bytes de la imagen), indexada
# por (sku, línea de negocio normalizada) -- invalidada si cambia el tamaño o
# la fecha de modificación del archivo resuelto (sección 19 del encargo).
# Límite razonable con evicción FIFO simple -- el volumen esperado por sesión
# (decenas de SKU revisados) está muy por debajo del límite; no hace falta
# una LRU real para este caso de uso.
_CACHE_MAX_ENTRIES = 2000
_cache: dict[str, ImageLookupResult] = {}
_cache_order: list[str] = []
_cache_lock = threading.Lock()


def _cache_key(sku: str, l_negocio: Optional[str], settings: Optional[Settings] = None) -> str:
    """Corrección (fase de endurecimiento SMB, 2026-08-06): antes la clave no
    incluía qué carpetas (`PRODUCT_IMAGES_SAFARI_DIR`/`PRODUCT_IMAGES_AUTOPARTES_DIR`)
    se usaron para resolver -- dos `Settings` con carpetas distintas podían
    compartir una entrada cacheada para el mismo SKU, sirviendo la imagen de
    la configuración ANTERIOR. `settings=None` solo lo usan pruebas viejas
    que no ejercitan esa ambigüedad; `resolve_image` siempre lo pasa."""
    folders = f"{settings.PRODUCT_IMAGES_SAFARI_DIR}|{settings.PRODUCT_IMAGES_AUTOPARTES_DIR}" if settings else ""
    return f"{sku}|{(l_negocio or '').strip().upper()}|{folders}"


def _cache_get(key: str) -> Optional[ImageLookupResult]:
    with _cache_lock:
        entry = _cache.get(key)
    if entry is None:
        return None
    if entry.path is not None:
        try:
            st = entry.path.stat()
        except OSError:
            return None
        if st.st_mtime != entry.mtime or st.st_size != entry.size_bytes:
            return None  # el archivo cambió -- nunca servir metadatos vencidos
    return entry


def _cache_put(key: str, result: ImageLookupResult) -> None:
    with _cache_lock:
        if key not in _cache and len(_cache_order) >= _CACHE_MAX_ENTRIES:
            oldest = _cache_order.pop(0)
            _cache.pop(oldest, None)
        if key not in _cache:
            _cache_order.append(key)
        _cache[key] = result


def invalidate_cache() -> None:
    """Uso en pruebas -- limpia toda la caché en memoria de este proceso."""
    with _cache_lock:
        _cache.clear()
        _cache_order.clear()


def resolve_image(settings: Settings, sku: str, l_negocio: Optional[str] = None) -> ImageLookupResult:
    """Resuelve la imagen de un SKU según la prioridad safari/autopartes.
    Nunca busca en `_backup_originales`. No indexa directorios completos --
    solo comprueba la existencia directa de `{sku}.png`/`{sku}.jpg` (u otras
    extensiones configuradas) en cada carpeta candidata, en orden."""
    sku = validar_sku(sku)
    key = _cache_key(sku, l_negocio, settings)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    extensions = settings.product_image_extensions_list
    order = _folder_order(settings, l_negocio)

    encontrados: list[tuple[Carpeta, Path]] = []
    for carpeta, folder in order:
        if folder is None:
            continue
        found = _find_in_folder(folder, sku, extensions)
        if found is not None:
            encontrados.append((carpeta, found))

    if not encontrados:
        result = ImageLookupResult(
            status="NO_ENCONTRADA", path=None, carpeta=None,
            content_type=None, size_bytes=None, mtime=None,
        )
        _cache_put(key, result)
        return result

    carpeta_elegida, path_elegido = encontrados[0]
    advertencia: Optional[str] = None
    if len(encontrados) > 1:
        otras = ", ".join(c for c, _ in encontrados[1:])
        advertencia = (
            f"SKU ambiguo: también existe una imagen en '{otras}'. "
            f"Se usó la de mayor prioridad ('{carpeta_elegida}')."
        )
        logger.warning("Imagen ambigua para SKU %s: encontrada en %s", sku, [c for c, _ in encontrados])

    file_status, content_type = _classify_file(path_elegido)
    try:
        st = path_elegido.stat()
        size_bytes, mtime = st.st_size, st.st_mtime
    except OSError:
        file_status, content_type = "ILEGIBLE", None
        size_bytes, mtime = None, None

    # AMBIGUA es una etiqueta informativa que solo se agrega si el archivo
    # elegido SÍ es servible (ENCONTRADA) -- nunca bloquea la vista previa
    # (sección 16: "no bloquear la vista previa"); el endpoint binario sigue
    # sirviendo `path_elegido` con normalidad en este caso.
    final_status: ImageStatus = "AMBIGUA" if (file_status == "ENCONTRADA" and advertencia) else file_status

    result = ImageLookupResult(
        status=final_status,
        path=path_elegido if file_status == "ENCONTRADA" else None,
        carpeta=carpeta_elegida,
        content_type=content_type if file_status == "ENCONTRADA" else None,
        size_bytes=size_bytes,
        mtime=mtime,
        advertencia=advertencia,
    )
    _cache_put(key, result)
    return result
