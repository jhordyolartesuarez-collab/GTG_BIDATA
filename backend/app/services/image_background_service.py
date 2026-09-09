"""Clasificación y procesamiento LOCAL del fondo de imágenes de producto
(sección 6 del encargo, fase 2026-08-29).

Reglas que este módulo respeta siempre:
- NUNCA escribe, mueve ni recomprime el archivo original (image_service.py
  sigue siendo el único que resuelve/lee esa ruta; este módulo solo la LEE).
- NUNCA "finge" una eliminación de fondo: si no hay un algoritmo local
  confiable para el caso (fondo complejo o imagen ilegible), no se genera
  derivado -- se clasifica COMPLEX_BACKGROUND o INDETERMINATE y se pide
  revisión manual. Ver `process()`.
- Es de solo lectura sobre bytes en memoria (`classify`/`process`): quien
  orquesta la escritura del derivado y el registro es
  `image_background_service.analizar_y_procesar` más abajo, que sí toca
  disco (SOLO en `PRODUCT_IMAGE_DERIVED_DIR`) y SQLite.
"""
from __future__ import annotations

import hashlib
import io
import sqlite3
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from PIL import Image, UnidentifiedImageError

from app.core.config import Settings
from app.core.exceptions import ImageBackgroundDerivativeNotFoundError, ProductImageNotFoundError
from app.models.product_image import ImageBackgroundClassification, ImageBackgroundMethod
from app.services import history_db, image_service

# ponytail: umbrales fijados por inspección manual de casos reales (imagen de
# referencia del DOCX 26183.docx: alfa real con borde 0 / centro 255, y las
# fotos con cuadrícula/fondo plano ya vistas en el repositorio). Si un lote
# real produce muchos falsos COMPLEX_BACKGROUND/INDETERMINATE, ajustar aquí
# antes de tocar el algoritmo -- están agrupados a propósito.
_ALPHA_TRANSPARENT_MAX = 16
_ALPHA_OPAQUE_MIN = 240
_BORDE_BANDA_PX = 3
_UNIFORME_DESVIACION_MAX = 10.0
_UNIFORME_TOLERANCIA_FLOODFILL = 26.0
_CHECKER_TAMANOS = (4, 6, 8, 10, 12, 16, 20)
_CHECKER_DISTANCIA_COLOR = 18.0
_CHECKER_CONFIANZA_MINIMA = 0.85


def image_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _abrir(data: bytes) -> Optional[Image.Image]:
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img
    except (UnidentifiedImageError, OSError, ValueError):
        return None


def _distancia(a: tuple, b: tuple) -> float:
    return sum((ca - cb) ** 2 for ca, cb in zip(a[:3], b[:3])) ** 0.5


def _anillo_borde(w: int, h: int, banda: int = _BORDE_BANDA_PX) -> list[tuple[int, int]]:
    banda = max(1, min(banda, w // 2, h // 2)) if w > 1 and h > 1 else 1
    puntos: list[tuple[int, int]] = []
    for x in range(w):
        for y in list(range(0, min(banda, h))) + list(range(max(0, h - banda), h)):
            puntos.append((x, y))
    for y in range(h):
        for x in list(range(0, min(banda, w))) + list(range(max(0, w - banda), w)):
            puntos.append((x, y))
    return puntos


@dataclass(frozen=True)
class _CheckerInfo:
    tamano: int
    color_a: tuple
    color_b: tuple


def _color_promedio(pixeles: list[tuple]) -> tuple:
    n = len(pixeles)
    return tuple(sum(p[i] for p in pixeles) / n for i in range(3))


def _detectar_checkerboard(rgb: Image.Image) -> Optional[_CheckerInfo]:
    """Busca un patrón de DOS colores alternados en el borde, con período
    fijo, y lo CONFIRMA contra el anillo de borde completo (no solo la
    muestra que lo sugirió) antes de aceptarlo -- una confianza baja se
    reporta como INDETERMINATE, nunca como CHECKERBOARD_EMBEDDED a medias."""
    w, h = rgb.size
    px = rgb.load()
    if w < 8 or h < 8:
        return None

    fila = [px[x, 0] for x in range(w)]
    for tam in _CHECKER_TAMANOS:
        if tam * 4 > len(fila):
            continue
        bloques = [_color_promedio(fila[i : i + tam]) for i in range(0, len(fila) - tam, tam)]
        if len(bloques) < 4:
            continue
        alterna = all(
            _distancia(bloques[i], bloques[i + 2]) < _CHECKER_DISTANCIA_COLOR
            and _distancia(bloques[i], bloques[i + 1]) > _CHECKER_DISTANCIA_COLOR
            for i in range(len(bloques) - 2)
        )
        if not alterna:
            continue
        info = _CheckerInfo(tamano=tam, color_a=bloques[0], color_b=bloques[1])
        if _confirmar_checkerboard(rgb, info):
            return info
    return None


def _confirmar_checkerboard(rgb: Image.Image, info: _CheckerInfo) -> bool:
    w, h = rgb.size
    px = rgb.load()
    tam = info.tamano
    total = 0
    aciertos = 0
    # Solo se exige el patrón en los mosaicos cercanos al borde (2 mosaicos de
    # profundidad): el interior es donde está el producto, y no tiene por qué
    # seguir la cuadrícula.
    profundidad = tam * 2
    for by in range(0, h - tam, tam):
        for bx in range(0, w - tam, tam):
            if not (by < profundidad or by > h - profundidad or bx < profundidad or bx > w - profundidad):
                continue
            color = _color_promedio(
                [px[x, y] for x in range(bx, min(bx + tam, w)) for y in range(by, min(by + tam, h))]
            )
            esperado = info.color_a if ((bx // tam) + (by // tam)) % 2 == 0 else info.color_b
            total += 1
            if _distancia(color, esperado) < _CHECKER_DISTANCIA_COLOR * 1.5:
                aciertos += 1
    return total > 0 and (aciertos / total) >= _CHECKER_CONFIANZA_MINIMA


def classify(data: bytes) -> ImageBackgroundClassification:
    """Clasificación pura: nunca toca disco ni SQLite. Ver las 6 categorías
    en `app/models/product_image.py::ImageBackgroundClassification`."""
    img = _abrir(data)
    if img is None:
        return "INDETERMINATE"
    w, h = img.size
    if w < 4 or h < 4:
        return "INDETERMINATE"

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        anillo = [rgba.getpixel(p) for p in _anillo_borde(w, h)]
        alphas = [p[3] for p in anillo]
        centro = rgba.getpixel((w // 2, h // 2))
        borde_transparente = sum(1 for a in alphas if a <= _ALPHA_TRANSPARENT_MAX) / len(alphas)
        if borde_transparente > 0.6 and centro[3] >= _ALPHA_OPAQUE_MIN:
            return "ALPHA_TRANSPARENCY_OK"
        if all(a >= _ALPHA_OPAQUE_MIN for a in alphas):
            # Canal alfa declarado pero sin usar de verdad (todo opaco):
            # sigue el análisis por color, como una imagen sin alfa.
            img = rgba.convert("RGB")
        else:
            # Alfa parcial sin el patrón claro de arriba (p. ej. solo
            # antialiasing interno, sin fondo transparente real): no se puede
            # afirmar con confianza -- se pide revisión manual en vez de
            # adivinar (sección 6, regla 9).
            return "INDETERMINATE"

    rgb = img.convert("RGB")
    if _detectar_checkerboard(rgb) is not None:
        return "CHECKERBOARD_EMBEDDED"

    anillo = [rgb.getpixel(p) for p in _anillo_borde(w, h)]
    media = _color_promedio(anillo)
    varianza = sum(_distancia(c, media) ** 2 for c in anillo) / len(anillo)
    if varianza**0.5 <= _UNIFORME_DESVIACION_MAX:
        return "UNIFORM_BACKGROUND"

    return "COMPLEX_BACKGROUND"


def _flood_fill_transparencia(img_rgba: Image.Image, es_fondo) -> Image.Image:
    """BFS desde los 4 bordes: cada píxel conectado al borde y que cumple
    `es_fondo(r,g,b)` pasa a alfa 0. No recorta el producto: si un píxel del
    fondo no es ALCANZABLE desde el borde (queda rodeado por el objeto), se
    conserva -- mejor un halo residual visible que perder parte del producto.

    ponytail: BFS en Python puro sobre PIL.load() -- O(ancho*alto), sin
    vectorizar. Para las fotos de producto reales (unos cientos de px por
    lado) es sub-segundo; si el repositorio empieza a tener imágenes de
    varios miles de px de lado, vectorizar con numpy (flood fill por
    máscara + scipy.ndimage.label) es el camino obvio."""
    w, h = img_rgba.size
    px = img_rgba.load()
    visitado = bytearray(w * h)
    cola: deque[tuple[int, int]] = deque()
    for x in range(w):
        cola.append((x, 0))
        cola.append((x, h - 1))
    for y in range(h):
        cola.append((0, y))
        cola.append((w - 1, y))

    while cola:
        x, y = cola.popleft()
        if x < 0 or x >= w or y < 0 or y >= h:
            continue
        idx = y * w + x
        if visitado[idx]:
            continue
        visitado[idx] = 1
        r, g, b, a = px[x, y]
        if not es_fondo(r, g, b):
            continue
        px[x, y] = (r, g, b, 0)
        cola.append((x + 1, y))
        cola.append((x - 1, y))
        cola.append((x, y + 1))
        cola.append((x, y - 1))
    return img_rgba


def _codificar_png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def process(data: bytes, classification: ImageBackgroundClassification) -> tuple[Optional[bytes], ImageBackgroundMethod]:
    """Devuelve (bytes_png_derivados, metodo). `bytes_png_derivados` es None
    cuando no hay algoritmo local confiable para esta clasificación -- NUNCA
    se finge una eliminación de fondo (sección 6, regla del entorno sin
    algoritmo suficientemente fiable)."""
    if classification == "ALPHA_TRANSPARENCY_OK":
        return None, "NINGUNO"  # ya tiene transparencia real: se usa el original

    img = _abrir(data)
    if img is None:
        return None, "NINGUNO"
    rgba = img.convert("RGBA")

    if classification == "UNIFORM_BACKGROUND":
        w, h = rgba.size
        anillo = [rgba.getpixel(p)[:3] for p in _anillo_borde(w, h)]
        referencia = _color_promedio(anillo)
        resultado = _flood_fill_transparencia(
            rgba, lambda r, g, b: _distancia((r, g, b), referencia) <= _UNIFORME_TOLERANCIA_FLOODFILL
        )
        return _codificar_png(resultado), "FLOOD_FILL_UNIFORME"

    if classification == "CHECKERBOARD_EMBEDDED":
        info = _detectar_checkerboard(img.convert("RGB"))
        if info is None:
            return None, "NINGUNO"  # la clasificación cambió entre llamadas (archivo distinto): no se inventa
        resultado = _flood_fill_transparencia(
            rgba,
            lambda r, g, b: _distancia((r, g, b), info.color_a) <= _CHECKER_DISTANCIA_COLOR * 1.5
            or _distancia((r, g, b), info.color_b) <= _CHECKER_DISTANCIA_COLOR * 1.5,
        )
        return _codificar_png(resultado), "CHECKERBOARD_TILE"

    # COMPLEX_BACKGROUND / INDETERMINATE / ALREADY_PROCESSED: sin algoritmo
    # local confiable -- exige revisión manual o una dependencia/servicio
    # aprobado explícitamente (fuera del alcance de esta fase).
    return None, "NINGUNO"


def derivative_path(settings: Settings, sku: str, hash_derivado: str) -> Path:
    """Ruta de caché por contenido: dos análisis que producen bytes idénticos
    comparten archivo (sección 6, regla 7: no reprocesar si el hash no
    cambió, aplicado también a nivel de archivo)."""
    return settings.PRODUCT_IMAGE_DERIVED_DIR / sku / f"{hash_derivado}.png"


def write_derivative(settings: Settings, sku: str, hash_derivado: str, data: bytes) -> Path:
    path = derivative_path(settings, sku, hash_derivado)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path


# ---------------------------------------------------------------------------
# Orquestación: original (solo lectura, vía image_service) -> classify/process
# (en memoria) -> derivado en PRODUCT_IMAGE_DERIVED_DIR (nunca en las
# carpetas de origen) -> registro en SQLite. Ningún original se modifica en
# ningún punto de este flujo.
# ---------------------------------------------------------------------------

ImageVariant = Literal["original", "derived", "derived_preview"]


def _resolver_original(settings: Settings, sku: str, l_negocio: Optional[str]):
    resultado = image_service.resolve_image(settings, sku, l_negocio)
    if resultado.path is None or resultado.content_type is None:
        raise ProductImageNotFoundError(
            f"No hay imagen disponible para el SKU '{sku}' (estado: {resultado.status})."
        )
    return resultado


def estado_actual(conn: sqlite3.Connection, sku: str) -> Optional[sqlite3.Row]:
    """Último análisis registrado para este SKU, sin disparar ningún
    procesamiento nuevo (equivalente de solo lectura de `analizar_y_procesar`)."""
    return history_db.get_latest_image_background_derivative(conn, sku)


def analizar_y_procesar(
    settings: Settings,
    conn: sqlite3.Connection,
    sku: str,
    l_negocio: Optional[str],
    usuario: str,
    *,
    force: bool = False,
) -> sqlite3.Row:
    """Clasifica y procesa el original vigente de `sku`. Si ya existe un
    registro con el MISMO hash de original y `force` es falso, lo reutiliza
    sin reprocesar (sección 6, regla 7). Si el original cambió desde el
    último análisis, el derivado anterior queda invalidado por construcción:
    se inserta una fila nueva, nunca se sobreescribe la vieja (regla 8)."""
    original = _resolver_original(settings, sku, l_negocio)
    data = original.path.read_bytes()  # solo lectura -- nunca se reescribe este archivo
    hash_original = image_hash(data)

    existente = history_db.get_latest_image_background_derivative(conn, sku)
    if existente is not None and existente["hash_original"] == hash_original and not force:
        return existente

    clasificacion = classify(data)
    derivado_bytes, metodo = process(data, clasificacion)
    hash_derivado: Optional[str] = None
    rel_path: Optional[str] = None
    if derivado_bytes is not None:
        hash_derivado = image_hash(derivado_bytes)
        ruta = write_derivative(settings, sku, hash_derivado, derivado_bytes)
        rel_path = str(ruta.relative_to(settings.PRODUCT_IMAGE_DERIVED_DIR))

    ahora = datetime.now(timezone.utc).isoformat()
    nuevo_id = history_db.insert_image_background_derivative(
        conn,
        sku=sku,
        carpeta=original.carpeta,
        hash_original=hash_original,
        hash_derivado=hash_derivado,
        clasificacion=clasificacion,
        metodo=metodo,
        derivado_rel_path=rel_path,
        creado_at=ahora,
        usuario=usuario,
        estado_revision="PENDIENTE_REVISION",
    )
    return history_db.get_image_background_derivative(conn, nuevo_id)


def registrar_decision(conn: sqlite3.Connection, sku: str, decision: str, usuario: str) -> sqlite3.Row:
    """APROBADA / RECHAZADA / USAR_ORIGINAL sobre el ÚLTIMO análisis de este
    SKU. No hay decisión posible sin un análisis previo -- nunca se aprueba
    "en el aire" un derivado que no existe."""
    actual = history_db.get_latest_image_background_derivative(conn, sku)
    if actual is None:
        raise ImageBackgroundDerivativeNotFoundError(
            f"No hay ningún análisis de fondo registrado para el SKU '{sku}' todavía."
        )
    ahora = datetime.now(timezone.utc).isoformat()
    history_db.update_image_background_decision(
        conn, actual["id"], estado_revision=decision, revisado_por=usuario, revisado_at=ahora
    )
    return history_db.get_image_background_derivative(conn, actual["id"])


def leer_variante(
    settings: Settings, conn: sqlite3.Connection, sku: str, l_negocio: Optional[str], variant: ImageVariant
) -> tuple[bytes, str]:
    """(bytes, content_type) de la variante pedida. `derived` SOLO sirve un
    derivado con estado_revision == APROBADA -- nunca un candidato pendiente
    o rechazado con la etiqueta oficial (sección 7 del encargo: "no convertir
    automáticamente una variante imperfecta en la imagen oficial").
    `derived_preview` es exclusivo del comparador de revisión: sirve el
    ÚLTIMO derivado exista o no aprobación, para que el revisor pueda verlo
    antes de decidir."""
    if variant == "original":
        original = _resolver_original(settings, sku, l_negocio)
        return original.path.read_bytes(), original.content_type

    registro = history_db.get_latest_image_background_derivative(conn, sku)
    if registro is None or registro["derivado_rel_path"] is None:
        raise ImageBackgroundDerivativeNotFoundError(
            f"No hay ninguna imagen derivada disponible para el SKU '{sku}'."
        )
    if variant == "derived" and registro["estado_revision"] != "APROBADA":
        raise ImageBackgroundDerivativeNotFoundError(
            f"La imagen derivada del SKU '{sku}' todavía no está aprobada (estado: "
            f"{registro['estado_revision']}) -- la ficha usa el original hasta que se apruebe."
        )
    ruta = settings.PRODUCT_IMAGE_DERIVED_DIR / registro["derivado_rel_path"]
    if not ruta.is_file():
        raise ImageBackgroundDerivativeNotFoundError(
            f"El archivo derivado del SKU '{sku}' ya no está disponible en la caché."
        )
    return ruta.read_bytes(), "image/png"
