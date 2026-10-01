"""Informe "PRODUCTO NUEVO & OBSERVACIONES -- ÁREA DE MARKETING" de un packing
(2026-10-01): reemplaza el PDF que se armaba a mano a partir de las fotos y
las notas de calidad (ver `PRODUCTO_NUEVO_(OBSERVACIONES)_PK85.pdf`).

Horizontal (A4 apaisado), UNA página por modelo -- quien lo recibe lo separa
página por página y por área responsable, así que cada hoja se entiende sola:
modelo, SKU, etiqueta PRODUCTO NUEVO, la nota de calidad con la sigla del área
(CCA / BIDATA / ID, la que ya traen los chips de observación), peso y medidas
si se registraron, y un collage con las fotos tomadas (Producto, luego
Especificaciones y Manual; máximo 6, el resto se cuenta).

Solo lectura, sin dependencias nuevas (Pillow, igual que `informe_calidad_service`,
de donde se reusan los dibujantes). Un informe con modelos sin revisar sale
marcado PARCIAL en el encabezado de TODAS las páginas y en el nombre del
archivo. Ninguna ruta del servidor aparece en el PDF ni en los errores.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import foto_fuentes_service as ff
from app.services import informe_calidad_service as ic

# A4 apaisado a 150 dpi (misma `resolution` que el resto de PDF del proyecto).
ANCHO, ALTO = 1754, 1240
_MARGEN = 70
_ANCHO_UTIL = ANCHO - 2 * _MARGEN
_ALTO_ENCABEZADO = 84
_ALTO_PIE = 56
_MAX_FOTOS = 6

# Color por área responsable: (texto, fondo). Cualquier otra sigla sale en gris.
_AREAS = {
    "CCA": (ic._AMBAR, ic._AMBAR_FONDO),
    "BIDATA": ((30, 64, 175), (219, 234, 254)),
    "ID": ((91, 33, 182), (237, 233, 254)),
}
_AREA_DE_CHIP = re.compile(r"\(([^)]+)\)\s*$")
_ORDEN_FOTOS = ("ALLI", "ESPEC", "MAN")


@dataclass
class _Hoja:
    modelo: str
    sku: str
    descripcion: str
    es_new: bool
    veredicto: Optional[str]
    nota: str
    areas: list[str]
    medidas: str
    revisado_por: str
    revisado_at: str
    fotos: list[Path]
    fotos_total: int


@dataclass
class InformeMarketing:
    pdf: bytes
    nombre: str
    paginas: int
    parcial: bool


def _areas_y_nota(obs: dict) -> tuple[list[str], str]:
    """Áreas (sin repetir, en orden) y texto de la nota con el formato del PDF
    manual: `<detalle> - (AREA)`. Sin detalle escrito, la nota son los motivos."""
    chips = list(obs.get("chips") or [])
    areas: list[str] = []
    for chip in chips:
        m = _AREA_DE_CHIP.search(chip)
        if m and m.group(1).upper() not in areas:
            areas.append(m.group(1).upper())
    veredicto = obs.get("veredicto")
    if veredicto == "CONFORME":
        return [], "sin observación"
    if veredicto != "OBSERVACION":
        return [], "pendiente de revisión"
    detalle = (obs.get("texto") or "").strip() or ", ".join(_AREA_DE_CHIP.sub("", c).strip() for c in chips)
    return areas, f"{detalle} - ({' / '.join(areas)})" if areas else detalle


def _texto_medidas(m: dict) -> str:
    partes = []
    if m.get("peso_kg") is not None:
        partes.append(f"Peso: {m['peso_kg']:g} kg")
    if m.get("medidas"):
        partes.append(f"Medidas: {m['medidas']} cm")
    return "   ·   ".join(partes)


def _recolectar(settings: Settings, prefijo: str, numero: int) -> list[_Hoja]:
    tarjetas = ff.catalogo_packing(settings, prefijo, numero, solo_new=False)
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    hojas: list[_Hoja] = []
    for t in tarjetas:
        root = base / t["modelo"]
        fotos = [
            r for tipo in _ORDEN_FOTOS for r in (ff._ruta_mostrar(root, tipo, p) for p in ff._fotos(root, tipo))
            if ic._dentro_de_bigdata(settings, r)
        ]
        obs = t["observaciones"]
        # Un modelo que no es NEW solo entra si hay algo que contar de él (fotos o revisión).
        if not (t["es_new"] or fotos or obs.get("veredicto")):
            continue
        areas, nota = _areas_y_nota(obs)
        hojas.append(_Hoja(
            modelo=t["modelo"], sku=t["sku"] or "", descripcion=t["descripcion"] or "", es_new=t["es_new"],
            veredicto=obs.get("veredicto"), nota=nota, areas=areas, medidas=_texto_medidas(t.get("medidas") or {}),
            revisado_por=obs.get("revisado_por") or "", revisado_at=obs.get("revisado_at") or "",
            fotos=fotos[:_MAX_FOTOS], fotos_total=len(fotos),
        ))
    return hojas


def _pildora(d: ImageDraw.ImageDraw, x_der: int, y: int, texto: str, color, fondo) -> int:
    """Pastilla de texto alineada a la derecha en `x_der`; devuelve el x donde empieza."""
    fuente = ic._fuente(28, True)
    ancho = int(d.textlength(texto, font=fuente)) + 40
    d.rounded_rectangle([x_der - ancho, y, x_der, y + 52], radius=26, fill=fondo, outline=color, width=3)
    d.text((x_der - ancho + 20, y + 9), texto, font=fuente, fill=color)
    return x_der - ancho - 14


def _rejilla(n: int) -> tuple[int, int]:
    return {1: (1, 1), 2: (2, 1), 3: (2, 2), 4: (2, 2)}.get(n, (3, 2))


def _pagina(h: _Hoja, packing_id: str, parcial: bool) -> Image.Image:
    img = Image.new("RGB", (ANCHO, ALTO), "white")
    d = ImageDraw.Draw(img)

    # Encabezado fijo: se repite en cada página para que una hoja suelta se entienda.
    d.rectangle([0, 0, ANCHO, _ALTO_ENCABEZADO], fill=ic._AZUL)
    d.text((_MARGEN, 24), "PRODUCTO NUEVO & OBSERVACIONES · ÁREA DE MARKETING", font=ic._fuente(32, True), fill="white")
    derecha = f"Packing {packing_id}" + ("  ·  PARCIAL" if parcial else "")
    d.text((ANCHO - _MARGEN - d.textlength(derecha, font=ic._fuente(32, True)), 24), derecha,
           font=ic._fuente(32, True), fill=ic._AMBAR_FONDO if parcial else "white")

    # Modelo y SKU, con las etiquetas a la derecha.
    y = _ALTO_ENCABEZADO + 34
    x_pildora = ANCHO - _MARGEN
    if h.es_new:
        x_pildora = _pildora(d, x_pildora, y + 4, "PRODUCTO NUEVO", (3, 105, 161), (224, 242, 254))
    for area in reversed(h.areas):
        color, fondo = _AREAS.get(area, (ic._MUTED, ic._GRIS_FONDO))
        x_pildora = _pildora(d, x_pildora, y + 4, area, color, fondo)
    titulo = ic._recortar(d, f"Modelo: {h.modelo}", ic._fuente(56, True), x_pildora - _MARGEN - 20)
    d.text((_MARGEN, y), titulo, font=ic._fuente(56, True), fill=ic._TEXTO)
    y += 74
    sku = f"SKU: {h.sku}" if h.sku else "SKU: -"
    d.text((_MARGEN, y), sku, font=ic._fuente(36, True), fill=ic._TEXTO)
    if h.descripcion:
        x0 = _MARGEN + int(d.textlength(sku, font=ic._fuente(36, True))) + 30
        d.text((x0, y + 4), ic._recortar(d, h.descripcion, ic._fuente(28), ANCHO - _MARGEN - x0), font=ic._fuente(28), fill=ic._MUTED)
    y += 64

    # Nota de calidad: caja de color según el estado de la revisión.
    color, fondo = {
        "CONFORME": (ic._VERDE, ic._VERDE_FONDO), "OBSERVACION": (ic._AMBAR, ic._AMBAR_FONDO),
    }.get(h.veredicto or "", (ic._MUTED, ic._GRIS_FONDO))
    lineas = ic._envolver(d, f"Nota: {h.nota}", ic._fuente(38, True), _ANCHO_UTIL - 48)[:3]
    alto_nota = len(lineas) * 50 + 28
    d.rounded_rectangle([_MARGEN, y, ANCHO - _MARGEN, y + alto_nota], radius=14, fill=fondo, outline=color, width=3)
    for i, linea in enumerate(lineas):
        d.text((_MARGEN + 24, y + 14 + i * 50), linea, font=ic._fuente(38, True), fill=color)
    y += alto_nota + 14
    if h.medidas:
        d.text((_MARGEN, y), h.medidas, font=ic._fuente(32, True), fill=ic._TEXTO)
        y += 50
    y += 6

    # Collage de fotos en el resto de la página.
    alto_libre = ALTO - _ALTO_PIE - y - 10
    n = len(h.fotos)
    if n == 0:
        ic._pegar_foto(img, d, None, _MARGEN, y, _ANCHO_UTIL, alto_libre)
    else:
        cols, filas = _rejilla(n)
        hueco = 16
        ancho_f = (_ANCHO_UTIL - (cols - 1) * hueco) // cols
        alto_f = (alto_libre - (filas - 1) * hueco) // filas
        for i, ruta in enumerate(h.fotos):
            fila, col = divmod(i, cols)
            ic._pegar_foto(img, d, ruta, _MARGEN + col * (ancho_f + hueco), y + fila * (alto_f + hueco), ancho_f, alto_f)
    resto = h.fotos_total - n
    if resto > 0:
        d.text((_MARGEN, ALTO - _ALTO_PIE + 14), f"+ {resto} foto(s) más en la captura del modelo", font=ic._fuente(24), fill=ic._MUTED)
    return img


def construir_paginas(settings: Settings, prefijo: str, numero: int) -> tuple[list[Image.Image], bool, str]:
    try:
        hojas = _recolectar(settings, prefijo, numero)
    except DomainError as exc:
        exc.mensaje = ic._sin_rutas(exc.mensaje)
        exc.args = (exc.mensaje,)
        raise
    if not hojas:
        raise ff.FotoFuenteNoEncontradaError("Este packing no tiene modelos para armar el informe.")
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    parcial = any(not h.veredicto for h in hojas)
    paginas = [_pagina(h, packing_id, parcial) for h in hojas]
    # Pie de TODAS las páginas: quién revisó, fecha del informe y "n de N".
    for i, (img, h) in enumerate(zip(paginas, hojas), start=1):
        d = ImageDraw.Draw(img)
        d.line([_MARGEN, ALTO - _ALTO_PIE, ANCHO - _MARGEN, ALTO - _ALTO_PIE], fill=ic._LINEA)
        quien = f"Revisó {h.revisado_por}" if h.revisado_por else "Sin revisar"
        d.text((ANCHO / 2 - 150, ALTO - _ALTO_PIE + 14), f"{quien} · {datetime.now().strftime('%d/%m/%Y %H:%M')}",
               font=ic._fuente(24), fill=ic._MUTED)
        texto = f"Página {i} de {len(paginas)}"
        d.text((ANCHO - _MARGEN - d.textlength(texto, font=ic._fuente(24)), ALTO - _ALTO_PIE + 14), texto,
               font=ic._fuente(24), fill=ic._MUTED)
    return paginas, parcial, packing_id


def construir_informe(settings: Settings, prefijo: str, numero: int) -> InformeMarketing:
    paginas, parcial, packing_id = construir_paginas(settings, prefijo, numero)
    buf = io.BytesIO()
    paginas[0].save(buf, "PDF", save_all=True, append_images=paginas[1:], resolution=150)
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", f"Informe_marketing_{packing_id}{'_PARCIAL' if parcial else ''}") + ".pdf"
    return InformeMarketing(pdf=buf.getvalue(), nombre=nombre, paginas=len(paginas), parcial=parcial)
