"""Informe "PRODUCTO NUEVO & OBSERVACIONES -- ÁREA DE MARKETING" de un packing:
réplica de la plantilla que se armaba a mano en Word
(`PRODUCTO_NUEVO_(OBSERVACIONES)_PK85.pdf`).

Medidas tomadas de esa plantilla (A4 apaisado, 841.9 x 595.3 pt): márgenes
laterales de 76.5 pt, todo el texto en Calibri negrita de 14 pt y en negro, sin
bandas ni cajas. La primera página lleva el título centrado y "Packing N";
cada página, UNA por modelo, lleva "Modelo: X - SKU: N  PRODUCTO NUEVO", un
collage de fotos a todo el ancho con huecos blancos finos y debajo "Nota: ...".
El bloque se centra verticalmente, igual que Word. Quien lo recibe separa las
hojas tal cual salen, así que cada una se entiende sola.

El collage reparte las fotos del modelo (Producto, la evidencia de la observación (OBS), Especificaciones y
Manual; hasta 9) en filas de hasta 3, de igual altura dentro de cada fila y
sin deformarlas: si no caben a todo el ancho, se recorta como máximo un 20 %
del alto de cada foto y, si aún no basta, se reduce parejo. Nada de fondos
grises ni de fotos pequeñas flotando.

Solo lectura y sin dependencias nuevas (Pillow). Memoria acotada: cada página
se dibuja, se comprime a JPEG y se descarta antes de la siguiente, y el PDF se
arma a mano con esos JPEG (un informe de 60 modelos no llega a decenas de MB en
memoria). Un informe con modelos sin revisar sale marcado PARCIAL en cada
página y en el nombre del archivo. Ninguna ruta del servidor aparece en el PDF
ni en los errores.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import foto_fuentes_service as ff
from app.services import informe_calidad_service as ic

_DPI = 150
_K = _DPI / 72  # píxeles por punto


def _px(pt: float) -> int:
    return round(pt * _K)


# Página A4 apaisada.
ANCHO, ALTO = 1754, 1240
# Medidas de la plantilla de Word, convertidas a píxeles.
_MARGEN_X = _px(76.5)
_ANCHO_UTIL = ANCHO - 2 * _MARGEN_X
_MARGEN_Y = _px(54)
_TAM_TEXTO = _px(14)
_TAM_PACKING = _px(16)
_INTERLINEA = _px(17)
_ASCENSO = _px(10.6)  # de la línea base hacia arriba (Calibri)
_DESCENSO = 7
_SEP_MODELO_COLLAGE = _px(4.4)  # base del texto del modelo sobre el collage
_SEP_COLLAGE_NOTA = _px(13.8)  # del collage a la base de "Nota:"
_SEP_PRODUCTO_NUEVO = _px(7)
_CENTRO_Y = _px(595.3 - 321)  # Word centra el bloque alrededor de este eje
_ALTO_COLLAGE = _px(408)
_ALTO_COLLAGE_PORTADA = _px(366)
_BASE_MODELO_PORTADA = _px(595.3 - 458.2)
_BASE_TITULO = _px(595.3 - 527.3)
_BASE_PACKING = _px(595.3 - 506.9)

_HUECO = 10  # px entre fotos
_MAX_FOTOS = 9
_FOTOS_POR_FILA = (3, 2, 4, 5, 6)  # en orden de preferencia: la primera que no pierda área frente a otra
_RECORTE_MAX = 0.2  # parte del alto de cada foto que se puede recortar
_ALTO_SIN_FOTOS = 200

_NEGRO = (0, 0, 0)
_GRIS = (140, 140, 140)
_AMBAR = (146, 64, 14)
_TITULO = "PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING"
_AREA_DE_CHIP = re.compile(r"\(([^)]+)\)\s*$")
#: Áreas de los chips de observación (ver `foto_fuentes_service.OBSERVACIONES_CHIPS`).
AREAS = ("CCA", "BIDATA", "ID")


@lru_cache(maxsize=None)
def _calibri(tam: int) -> ImageFont.FreeTypeFont:
    """Calibri negrita como la plantilla; si el sistema no la tiene, la mejor disponible."""
    for nombre in ("calibrib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nombre, tam)
        except OSError:
            continue
    return ImageFont.load_default(size=tam)


@dataclass
class _Hoja:
    modelo: str
    sku: str
    es_new: bool
    veredicto: Optional[str]
    notas: list[str]
    fotos: list[Path]
    areas: list[str]


@dataclass
class InformeMarketing:
    pdf: bytes
    nombre: str
    paginas: int
    parcial: bool


def _areas(obs: dict) -> list[str]:
    """Siglas de área de los chips de una observación, sin repetir y en orden."""
    areas: list[str] = []
    if obs.get("veredicto") != "OBSERVACION":
        return areas
    for chip in obs.get("chips") or []:
        m = _AREA_DE_CHIP.search(chip)
        if m and m.group(1).upper() not in areas:
            areas.append(m.group(1).upper())
    return areas


def _nota(obs: dict) -> str:
    """Texto de la nota con el formato de la plantilla: `<detalle> - (AREA)`.
    Sin detalle escrito, la nota son los motivos sin la sigla repetida."""
    veredicto = obs.get("veredicto")
    if veredicto == "CONFORME":
        return "sin observación"
    if veredicto != "OBSERVACION":
        return "pendiente de revisión"
    chips = list(obs.get("chips") or [])
    areas = _areas(obs)
    detalle = (obs.get("texto") or "").strip() or ", ".join(_AREA_DE_CHIP.sub("", c).strip() for c in chips)
    if cajas := ff.texto_cajas(obs):
        detalle = f"{detalle} en {cajas}"
    return f"{detalle} - ({' / '.join(areas)})" if areas else detalle


def _notas(obs: dict, area: Optional[str] = None) -> list[str]:
    """Una nota por motivo cuando hay detalle por motivo (2026-10-02):
    `<detalle> [en N de M cajas revisadas] - (AREA)`; con `area`, solo las de
    esa área. Sin detalles (revisiones anteriores), la nota única de siempre."""
    detalles = obs.get("detalles") or {}
    if obs.get("veredicto") != "OBSERVACION" or not detalles:
        return [_nota(obs)]
    cajas = ff.texto_cajas(obs)
    notas = []
    for chip in obs.get("chips") or []:
        m = _AREA_DE_CHIP.search(chip)
        sigla = m.group(1).upper() if m else ""
        if area and sigla != area:
            continue
        detalle = detalles.get(chip) or _AREA_DE_CHIP.sub("", chip).strip()
        notas.append(f"{detalle}{f' en {cajas}' if cajas else ''}{f' - ({sigla})' if sigla else ''}")
    return notas


def _recolectar(settings: Settings, prefijo: str, numero: int, area: Optional[str] = None) -> list[_Hoja]:
    tarjetas = ff.catalogo_packing(settings, prefijo, numero, solo_new=False)
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    hojas: list[_Hoja] = []
    for t in tarjetas:
        root = base / t["modelo"]
        obs = t["observaciones"]
        # Producto ("Llegó") primero, enseguida la evidencia de la observación y
        # después el resto. `fromkeys`: en revisiones viejas la evidencia ES ALLI.
        alli = [ff._ruta_mostrar(root, "ALLI", p) for p in ff._fotos(root, "ALLI")]
        chips_area = [c for c in obs.get("chips") or [] if c.endswith(f"({area})")] if area else None
        evidencia = ff.fotos_evidencia(root, chips_area) if obs.get("veredicto") == "OBSERVACION" else []
        resto = [ff._ruta_mostrar(root, tipo, p) for tipo in ("ESPEC", "MAN") for p in ff._fotos(root, tipo)]
        fotos = [r for r in dict.fromkeys(alli[:1] + evidencia + alli[1:] + resto) if ic._dentro_de_bigdata(settings, r)]
        # Un modelo que no es NEW solo entra si hay algo que contar de él (fotos o revisión).
        if not (t["es_new"] or fotos or obs.get("veredicto")):
            continue
        hojas.append(_Hoja(
            modelo=t["modelo"], sku=t["sku"] or "", es_new=t["es_new"],
            veredicto=obs.get("veredicto"), notas=_notas(obs, area), fotos=fotos, areas=_areas(obs),
        ))
    return hojas


# --- Collage ---------------------------------------------------------------

def _filas(n: int, por_fila: int) -> list[int]:
    """Cuántas fotos por fila, lo más parejo posible (8 de a 3 -> 3,3,2; 4 de a 3 -> 2,2)."""
    filas = -(-n // por_fila)
    base, extra = divmod(n, filas)
    return [base + (1 if i < extra else 0) for i in range(filas)]


def _geometria(
    razones: list[float], ancho: int, alto_max: int, por_fila: int = 3,
) -> tuple[list[tuple[int, int, int, int]], int]:
    """Caja (x, y, w, h) de cada foto y alto total del collage. Cada fila tiene
    una sola altura y llena el ancho; si el conjunto no cabe en `alto_max` se
    recorta primero el alto de las fotos (hasta `_RECORTE_MAX`) y solo después
    se reduce todo parejo, centrando las filas."""
    tam = _filas(len(razones), por_fila)
    alturas: list[float] = []
    i = 0
    for k in tam:
        alturas.append((ancho - (k - 1) * _HUECO) / sum(razones[i:i + k]))
        i += k
    util = alto_max - (len(tam) - 1) * _HUECO
    s = min(1.0, util / sum(alturas))  # factor vertical que hace falta
    recorte = max(s, 1 - _RECORTE_MAX)  # lo que se logra recortando alto
    q = s / recorte  # lo que falta, reducido parejo (<= 1)
    cajas: list[tuple[int, int, int, int]] = []
    y, i = 0, 0
    for k, h_fila in zip(tam, alturas):
        h = max(1, round(h_fila * s))
        anchos = [razones[j] * h_fila * q for j in range(i, i + k)]
        x = (ancho - (sum(anchos) + (k - 1) * _HUECO)) / 2
        for a in anchos:
            cajas.append((round(x), y, max(1, round(a)), h))
            x += a + _HUECO
        y += h + _HUECO
        i += k
    return cajas, y - _HUECO


def _mejor_geometria(razones: list[float], ancho: int, alto_max: int) -> tuple[list[tuple[int, int, int, int]], int]:
    """Prueba de 2 a 6 fotos por fila y se queda con la que más área aprovecha:
    con fotos horizontales gana de a 3 (como la plantilla); con fotos verticales
    caben más por fila y el collage no queda angosto. Una alternativa solo
    desplaza a la preferida si gana más de 1.5 % de área."""
    mejor, area_mejor = None, 0.0
    for por_fila in dict.fromkeys(min(p, len(razones)) for p in _FOTOS_POR_FILA):
        cajas, alto = _geometria(razones, ancho, alto_max, por_fila)
        area = sum(w * h for _, _, w, h in cajas)
        if mejor is None or area > area_mejor * 1.015:
            mejor, area_mejor = (cajas, alto), area
    return mejor


def _tamano(ruta: Path) -> Optional[tuple[int, int]]:
    try:
        with Image.open(ruta) as im:
            return im.size if im.size[0] > 0 and im.size[1] > 0 else None
    except Exception:  # noqa: BLE001 -- PIL levanta de todo con archivos rotos
        return None


def _foto_ajustada(ruta: Path, w: int, h: int) -> Optional[Image.Image]:
    """La foto llenando `w` x `h` (recorte centrado, sin deformar). `draft` hace
    que un JPEG grande se decodifique ya reducido: menos CPU, menos memoria."""
    try:
        with Image.open(ruta) as im:
            if im.format == "JPEG":
                im.draft("RGB", (w, h))
            return ImageOps.fit(ff._a_rgb(im), (w, h), method=Image.Resampling.BICUBIC)
    except Exception:  # noqa: BLE001
        return None


def _collage(rutas: list[Path], ancho: int, alto_max: int) -> Optional[Image.Image]:
    validas = [(r, t) for r in rutas[:_MAX_FOTOS * 2] if (t := _tamano(r))][:_MAX_FOTOS]
    if not validas:
        return None
    cajas, alto = _mejor_geometria([w / h for _, (w, h) in validas], ancho, alto_max)
    lienzo = Image.new("RGB", (ancho, alto), "white")
    for (ruta, _), (x, y, w, h) in zip(validas, cajas):
        foto = _foto_ajustada(ruta, w, h)
        if foto is not None:
            lienzo.paste(foto, (x, y))
    return lienzo


# --- Página ----------------------------------------------------------------

def _pagina(
    h: _Hoja, *, numero: int, packing_id: str, indice: int, total: int, parcial: bool, area: Optional[str] = None,
) -> Image.Image:
    img = Image.new("RGB", (ANCHO, ALTO), "white")
    d = ImageDraw.Draw(img)
    texto, grande = _calibri(_TAM_TEXTO), _calibri(_TAM_PACKING)
    primera = indice == 1

    lineas_nota = [linea for nota in h.notas for linea in ic._envolver(d, f"Nota: {nota}", texto, _ANCHO_UTIL)][:5]
    fijo = _ASCENSO + _SEP_MODELO_COLLAGE + _SEP_COLLAGE_NOTA + (len(lineas_nota) - 1) * _INTERLINEA + _DESCENSO
    if primera:
        base_modelo = _BASE_MODELO_PORTADA
        alto_max = min(_ALTO_COLLAGE_PORTADA, ALTO - _MARGEN_Y - base_modelo - fijo + _ASCENSO)
    else:
        alto_max = min(_ALTO_COLLAGE, ALTO - 2 * _MARGEN_Y - fijo)

    collage = _collage(h.fotos, _ANCHO_UTIL, alto_max)
    alto_collage = collage.height if collage is not None else _ALTO_SIN_FOTOS
    if not primera:
        bloque = fijo + alto_collage
        arriba = min(max(_CENTRO_Y - bloque // 2, _MARGEN_Y), ALTO - _MARGEN_Y - bloque)
        base_modelo = arriba + _ASCENSO

    if primera:
        d.text((ANCHO // 2, _BASE_TITULO), _TITULO, font=texto, fill=_NEGRO, anchor="ms")
        packing = f"Packing {numero} – observaciones {area}" if area else f"Packing {numero}"
        d.text((ANCHO // 2, _BASE_PACKING), packing, font=grande, fill=_NEGRO, anchor="ms")

    linea = f"Modelo: {h.modelo} - SKU: {h.sku or '-'}"
    d.text((_MARGEN_X, base_modelo), linea, font=texto, fill=_NEGRO, anchor="ls")
    if h.es_new:
        x = _MARGEN_X + d.textlength(linea, font=texto) + _SEP_PRODUCTO_NUEVO
        d.text((x, base_modelo), "PRODUCTO NUEVO", font=texto, fill=_NEGRO, anchor="ls")

    y_collage = base_modelo + _SEP_MODELO_COLLAGE
    if collage is not None:
        img.paste(collage, (_MARGEN_X, y_collage))
    else:
        d.text((ANCHO // 2, y_collage + alto_collage // 2), "Sin fotos de este modelo", font=texto, fill=_GRIS, anchor="mm")

    y_nota = y_collage + alto_collage + _SEP_COLLAGE_NOTA
    for i, texto_linea in enumerate(lineas_nota):
        d.text((_MARGEN_X, y_nota + i * _INTERLINEA), texto_linea, font=texto, fill=_NEGRO, anchor="ls")

    # Discreto: de qué packing es la hoja suelta y, si falta revisar, que es parcial.
    pie = _calibri(_px(10))
    d.text((ANCHO // 2, ALTO - 36), f"{packing_id} · {indice} de {total}", font=pie, fill=_GRIS, anchor="ms")
    if parcial:
        d.text((ANCHO - _MARGEN_X, 56), "INFORME PARCIAL", font=_calibri(_px(11)), fill=_AMBAR, anchor="rs")
    return img


# --- PDF -------------------------------------------------------------------

def _pdf_de_jpegs(jpegs: list[bytes], titulo: str) -> bytes:
    """PDF mínimo: una imagen JPEG (DCTDecode) a página completa por página. Se
    arma a mano para no tener todas las páginas descomprimidas en memoria."""
    w_pt, h_pt = ANCHO * 72 / _DPI, ALTO * 72 / _DPI
    salida = io.BytesIO()
    salida.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}

    def objeto(num: int, cuerpo: bytes) -> None:
        offsets[num] = salida.tell()
        salida.write(f"{num} 0 obj\n".encode() + cuerpo + b"\nendobj\n")

    n = len(jpegs)
    kids = " ".join(f"{4 + 3 * i} 0 R" for i in range(n))
    objeto(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    objeto(2, f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    objeto(3, f"<< /Title ({re.sub(r'[^A-Za-z0-9 ._-]', '', titulo)}) /Producer (GTG.BIDATA) >>".encode())
    for i, jpg in enumerate(jpegs):
        pagina, contenido, imagen = 4 + 3 * i, 5 + 3 * i, 6 + 3 * i
        objeto(pagina, (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w_pt:.2f} {h_pt:.2f}] "
            f"/Resources << /XObject << /Im0 {imagen} 0 R >> >> /Contents {contenido} 0 R >>"
        ).encode())
        dibujo = f"q {w_pt:.2f} 0 0 {h_pt:.2f} 0 0 cm /Im0 Do Q".encode()
        objeto(contenido, f"<< /Length {len(dibujo)} >>\nstream\n".encode() + dibujo + b"\nendstream")
        objeto(imagen, (
            f"<< /Type /XObject /Subtype /Image /Width {ANCHO} /Height {ALTO} /ColorSpace /DeviceRGB "
            f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg)} >>\nstream\n"
        ).encode() + jpg + b"\nendstream")
    total = 3 + 3 * n + 1
    xref = salida.tell()
    salida.write(f"xref\n0 {total}\n0000000000 65535 f \n".encode())
    for num in range(1, total):
        salida.write(f"{offsets[num]:010d} 00000 n \n".encode())
    salida.write(f"trailer\n<< /Size {total} /Root 1 0 R /Info 3 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return salida.getvalue()


def construir_informe(settings: Settings, prefijo: str, numero: int, area: Optional[str] = None) -> "InformeMarketing":
    """`area` (CCA / BIDATA / ID): solo los modelos con observaciones de esa
    área. Sin `area`, el informe completo."""
    if area is not None:
        area = area.strip().upper()
        if area not in AREAS:
            raise ff.FotoFuenteError(f"Área desconocida '{area}'.")
    try:
        hojas = _recolectar(settings, prefijo, numero, area)
    except DomainError as exc:
        exc.mensaje = ic._sin_rutas(exc.mensaje)
        exc.args = (exc.mensaje,)
        raise
    if not hojas:
        raise ff.FotoFuenteNoEncontradaError("Este packing no tiene modelos para armar el informe.")
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    # Parcial sobre TODO el packing: un modelo sin revisar puede terminar siendo de esta área.
    parcial = any(not h.veredicto for h in hojas)
    if area:
        hojas = [h for h in hojas if area in h.areas]
        if not hojas:
            raise ff.FotoFuenteNoEncontradaError(f"Ningún modelo de este packing tiene observaciones de {area}.")
    jpegs: list[bytes] = []
    for i, h in enumerate(hojas, start=1):
        pagina = _pagina(h, numero=numero, packing_id=packing_id, indice=i, total=len(hojas), parcial=parcial, area=area)
        buf = io.BytesIO()
        pagina.save(buf, "JPEG", quality=85, dpi=(_DPI, _DPI))
        jpegs.append(buf.getvalue())
        pagina.close()  # una página a la vez en memoria
    sufijo = f"{'_' + area if area else ''}{'_PARCIAL' if parcial else ''}"
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", f"Informe_marketing_{packing_id}{sufijo}") + ".pdf"
    return InformeMarketing(pdf=_pdf_de_jpegs(jpegs, f"Informe marketing {packing_id}"), nombre=nombre, paginas=len(hojas), parcial=parcial)
