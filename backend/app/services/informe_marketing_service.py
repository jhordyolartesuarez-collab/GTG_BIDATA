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
Manual; hasta 9 por hoja) en filas de hasta 3, de igual altura dentro de cada fila y
sin deformarlas: si no caben a todo el ancho, se recorta como máximo un 20 %
del alto de cada foto y, si aún no basta, se reduce parejo. Nada de fondos
grises ni de fotos pequeñas flotando.

Ninguna foto se descarta (2026-10-05): si un modelo tiene más de 9 fotos de
Producto / evidencia / Especificaciones, las sobrantes siguen en hojas de
continuación del mismo modelo ("hoja 2 de 3", con la misma nota), repartidas
parejo. Las páginas del Manual (escaneos de papel, hasta 40) solo rellenan los
huecos libres de la primera hoja, nunca crean hojas nuevas.

Solo lectura y sin dependencias nuevas (Pillow). Sin perder calidad
(2026-10-02): cada foto va al PDF con su JPEG tal cual -- sin recomprimir ni
achicar, al hacer zoom se ve igual que en la app -- y la página solo dibuja el
texto. El PDF pesa más o menos lo que suman sus fotos y se arma a mano, una
página a la vez. Un informe con modelos sin revisar sale marcado PARCIAL en
cada página y en el nombre del archivo. Ninguna ruta del servidor aparece en el
PDF ni en los errores.
"""
from __future__ import annotations

import io
import itertools
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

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
    parte: int = 1   # hoja de continuación (1 = la primera del modelo)
    partes: int = 1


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


def _notas(obs: dict, areas: tuple[str, ...] = ()) -> list[str]:
    """Una nota por motivo cuando hay detalle por motivo (2026-10-02):
    `<detalle> [en N de M cajas revisadas] - (AREA)`; con `areas`, solo las de
    esas áreas. Sin detalles (revisiones anteriores), la nota única de siempre."""
    detalles = obs.get("detalles") or {}
    if obs.get("veredicto") != "OBSERVACION" or not detalles:
        return [_nota(obs)]
    cajas = ff.texto_cajas(obs)
    notas = []
    for chip in obs.get("chips") or []:
        m = _AREA_DE_CHIP.search(chip)
        sigla = m.group(1).upper() if m else ""
        if areas and sigla not in areas:
            continue
        detalle = detalles.get(chip) or _AREA_DE_CHIP.sub("", chip).strip()
        notas.append(f"{detalle}{f' en {cajas}' if cajas else ''}{f' - ({sigla})' if sigla else ''}")
    return notas


def _recolectar(settings: Settings, prefijo: str, numero: int, areas: tuple[str, ...] = ()) -> list[_Hoja]:
    tarjetas = ff.catalogo_packing(settings, prefijo, numero, solo_new=False)
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    hojas: list[_Hoja] = []
    for t in tarjetas:
        root = base / t["modelo"]
        obs = t["observaciones"]
        # Producto ("Llegó") primero, enseguida la evidencia de la observación y
        # después el resto. `fromkeys`: en revisiones viejas la evidencia ES ALLI.
        alli = [ff._ruta_mostrar(root, "ALLI", p) for p in ff._fotos(root, "ALLI")]
        chips_area = [c for c in obs.get("chips") or [] if c.endswith(tuple(f"({a})" for a in areas))] if areas else None
        evidencia = ff.fotos_evidencia(root, chips_area) if obs.get("veredicto") == "OBSERVACION" else []
        espec = [ff._ruta_mostrar(root, "ESPEC", p) for p in ff._fotos(root, "ESPEC")]
        manual = [ff._ruta_mostrar(root, "MAN", p) for p in ff._fotos(root, "MAN")]
        fotos = [r for r in dict.fromkeys(alli[:1] + evidencia + alli[1:] + espec) if ic._dentro_de_bigdata(settings, r)]
        # El Manual solo rellena los huecos de la primera hoja (ver el docstring).
        fotos += [r for r in manual if ic._dentro_de_bigdata(settings, r)][: max(0, _MAX_FOTOS - len(fotos))]
        # Un modelo que no es NEW solo entra si hay algo que contar de él (fotos o revisión).
        if not (t["es_new"] or fotos or obs.get("veredicto")):
            continue
        hojas.append(_Hoja(
            modelo=t["modelo"], sku=t["sku"] or "", es_new=t["es_new"],
            veredicto=obs.get("veredicto"), notas=_notas(obs, areas), fotos=fotos, areas=_areas(obs),
        ))
    return hojas


# --- Collage ---------------------------------------------------------------

def _dividir(h: _Hoja) -> list[_Hoja]:
    """Una hoja por cada `_MAX_FOTOS` fotos, repartidas parejo (10 = 5 + 5, no
    9 + 1); cada una con la misma nota para que se entienda sola."""
    hojas = max(1, -(-len(h.fotos) // _MAX_FOTOS))
    if hojas == 1:
        return [h]
    por_hoja = -(-len(h.fotos) // hojas)
    return [
        replace(h, fotos=h.fotos[i * por_hoja:(i + 1) * por_hoja], parte=i + 1, partes=hojas)
        for i in range(hojas)
    ]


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


def _jpeg_tal_cual(ruta: Path) -> Optional[bytes]:
    """Los bytes de la foto para el PDF, sin recomprimir ni achicar: las guardadas
    ya son JPEG RGB orientados (`ff._normalizar`). Otra cosa (algo copiado a
    mano) se recodifica una sola vez, a calidad alta."""
    try:
        with Image.open(ruta) as im:
            if im.format == "JPEG" and im.mode == "RGB":
                return ruta.read_bytes()
            buf = io.BytesIO()
            ff._a_rgb(im).save(buf, "JPEG", quality=95)
            return buf.getvalue()
    except Exception:  # noqa: BLE001 -- PIL levanta de todo con archivos rotos
        return None


_Foto = tuple[Path, tuple[int, int], tuple[int, int, int, int]]  # ruta, (ancho, alto), caja (x, y, w, h)


def _collage(rutas: list[Path], ancho: int, alto_max: int) -> tuple[list[_Foto], int]:
    """Cada foto legible con su tamaño y su caja dentro del collage, y el alto
    del collage (0 sin fotos). Solo geometría: las fotos las pone `_pdf`."""
    validas = [(r, t) for r in rutas[:_MAX_FOTOS * 2] if (t := _tamano(r))][:_MAX_FOTOS]
    if not validas:
        return [], 0
    cajas, alto = _mejor_geometria([w / h for _, (w, h) in validas], ancho, alto_max)
    return [(r, t, c) for (r, t), c in zip(validas, cajas)], alto


# --- Página ----------------------------------------------------------------

def _pagina(
    h: _Hoja, *, numero: int, packing_id: str, indice: int, total: int, parcial: bool, areas: tuple[str, ...] = (),
) -> tuple[Image.Image, list[_Foto]]:
    """El fondo de la hoja (el texto sobre blanco) y dónde va cada foto, en píxeles de la página."""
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

    fotos, alto_collage = _collage(h.fotos, _ANCHO_UTIL, alto_max)
    alto_collage = alto_collage or _ALTO_SIN_FOTOS
    if not primera:
        bloque = fijo + alto_collage
        arriba = min(max(_CENTRO_Y - bloque // 2, _MARGEN_Y), ALTO - _MARGEN_Y - bloque)
        base_modelo = arriba + _ASCENSO

    if primera:
        d.text((ANCHO // 2, _BASE_TITULO), _TITULO, font=texto, fill=_NEGRO, anchor="ms")
        packing = f"Packing {numero} – observaciones {' y '.join(areas)}" if areas else f"Packing {numero}"
        d.text((ANCHO // 2, _BASE_PACKING), packing, font=grande, fill=_NEGRO, anchor="ms")

    linea = f"Modelo: {h.modelo} - SKU: {h.sku or '-'}"
    d.text((_MARGEN_X, base_modelo), linea, font=texto, fill=_NEGRO, anchor="ls")
    x = _MARGEN_X + d.textlength(linea, font=texto) + _SEP_PRODUCTO_NUEVO
    if h.es_new:
        d.text((x, base_modelo), "PRODUCTO NUEVO", font=texto, fill=_NEGRO, anchor="ls")
        x += d.textlength("PRODUCTO NUEVO", font=texto) + _SEP_PRODUCTO_NUEVO
    if h.partes > 1:
        d.text((x, base_modelo), f"(hoja {h.parte} de {h.partes})", font=texto, fill=_GRIS, anchor="ls")

    y_collage = base_modelo + _SEP_MODELO_COLLAGE
    if not fotos:
        d.text((ANCHO // 2, y_collage + alto_collage // 2), "Sin fotos de este modelo", font=texto, fill=_GRIS, anchor="mm")

    y_nota = y_collage + alto_collage + _SEP_COLLAGE_NOTA
    for i, texto_linea in enumerate(lineas_nota):
        d.text((_MARGEN_X, y_nota + i * _INTERLINEA), texto_linea, font=texto, fill=_NEGRO, anchor="ls")

    # Discreto: de qué packing es la hoja suelta y, si falta revisar, que es parcial.
    pie = _calibri(_px(10))
    d.text((ANCHO // 2, ALTO - 36), f"{packing_id} · {indice} de {total}", font=pie, fill=_GRIS, anchor="ms")
    if parcial:
        d.text((ANCHO - _MARGEN_X, 56), "INFORME PARCIAL", font=_calibri(_px(11)), fill=_AMBAR, anchor="rs")
    return img, [(r, t, (_MARGEN_X + x, y_collage + y, w, a)) for r, t, (x, y, w, a) in fotos]


# --- PDF -------------------------------------------------------------------

def _pdf(paginas: Iterable[tuple[bytes, list[tuple[bytes, tuple[int, int], tuple[int, int, int, int]]]]], titulo: str) -> bytes:
    """PDF mínimo armado a mano, una página a la vez: el fondo (el texto) como
    JPEG a página completa y encima cada foto con SU JPEG (DCTDecode), escalada
    para cubrir su caja y recortada a ella -- el mismo encuadre centrado que
    `ImageOps.fit`, pero sin recomprimir ni achicar la foto."""
    s = 72 / _DPI  # puntos por píxel de la página
    w_pt, h_pt = ANCHO * s, ALTO * s
    salida = io.BytesIO()
    salida.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    numeros = itertools.count(4)  # 1 catálogo, 2 páginas y 3 info se escriben al final

    def objeto(cuerpo: bytes, num: Optional[int] = None) -> int:
        num = next(numeros) if num is None else num
        offsets[num] = salida.tell()
        salida.write(f"{num} 0 obj\n".encode() + cuerpo + b"\nendobj\n")
        return num

    def imagen(jpg: bytes, ancho: int, alto: int) -> int:
        return objeto((
            f"<< /Type /XObject /Subtype /Image /Width {ancho} /Height {alto} /ColorSpace /DeviceRGB "
            f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg)} >>\nstream\n"
        ).encode() + jpg + b"\nendstream")

    kids: list[int] = []
    for fondo, fotos in paginas:
        xobjects = [imagen(fondo, ANCHO, ALTO)]
        dibujo = [f"q {w_pt:.2f} 0 0 {h_pt:.2f} 0 0 cm /Im0 Do Q"]
        for jpg, (fw, fh), (x, y, w, h) in fotos:
            n = len(xobjects)
            xobjects.append(imagen(jpg, fw, fh))
            k = max(w / fw, h / fh)  # cubre la caja; lo que sobra queda fuera del recorte, parejo
            dx, dy = x + (w - fw * k) / 2, y + (h - fh * k) / 2
            dibujo.append(
                f"q {x * s:.2f} {h_pt - (y + h) * s:.2f} {w * s:.2f} {h * s:.2f} re W n "
                f"{fw * k * s:.2f} 0 0 {fh * k * s:.2f} {dx * s:.2f} {h_pt - (dy + fh * k) * s:.2f} cm /Im{n} Do Q"
            )
        contenido = "\n".join(dibujo).encode()
        c = objeto(f"<< /Length {len(contenido)} >>\nstream\n".encode() + contenido + b"\nendstream")
        recursos = " ".join(f"/Im{i} {num} 0 R" for i, num in enumerate(xobjects))
        kids.append(objeto((
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w_pt:.2f} {h_pt:.2f}] "
            f"/Resources << /XObject << {recursos} >> >> /Contents {c} 0 R >>"
        ).encode()))
    objeto(b"<< /Type /Catalog /Pages 2 0 R >>", 1)
    objeto(f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode(), 2)
    objeto(f"<< /Title ({re.sub(r'[^A-Za-z0-9 ._-]', '', titulo)}) /Producer (GTG.BIDATA) >>".encode(), 3)
    total = max(offsets) + 1
    xref = salida.tell()
    salida.write(f"xref\n0 {total}\n0000000000 65535 f \n".encode())
    for num in range(1, total):
        salida.write(f"{offsets[num]:010d} 00000 n \n".encode())
    salida.write(f"trailer\n<< /Size {total} /Root 1 0 R /Info 3 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return salida.getvalue()


def construir_informe(settings: Settings, prefijo: str, numero: int, area: Optional[str] = None) -> "InformeMarketing":
    """`area`: una o varias áreas separadas por coma (CCA / BIDATA / ID, p. ej.
    "CCA,BIDATA"): solo los modelos con observaciones de esas áreas. Sin
    `area`, el informe completo."""
    areas = tuple(dict.fromkeys(a.strip().upper() for a in (area or "").split(",") if a.strip()))
    for a in areas:
        if a not in AREAS:
            raise ff.FotoFuenteError(f"Área desconocida '{a}'.")
    try:
        hojas = _recolectar(settings, prefijo, numero, areas)
    except DomainError as exc:
        exc.mensaje = ic._sin_rutas(exc.mensaje)
        exc.args = (exc.mensaje,)
        raise
    if not hojas:
        raise ff.FotoFuenteNoEncontradaError("Este packing no tiene modelos para armar el informe.")
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    # Parcial sobre TODO el packing: un modelo sin revisar puede terminar siendo de esta área.
    parcial = any(not h.veredicto for h in hojas)
    if areas:
        hojas = [h for h in hojas if set(areas) & set(h.areas)]
        if not hojas:
            raise ff.FotoFuenteNoEncontradaError(f"Ningún modelo de este packing tiene observaciones de {' ni '.join(areas)}.")

    hojas = [parte for h in hojas for parte in _dividir(h)]

    def paginas():
        for i, h in enumerate(hojas, start=1):
            fondo, fotos = _pagina(h, numero=numero, packing_id=packing_id, indice=i, total=len(hojas), parcial=parcial, areas=areas)
            buf = io.BytesIO()
            fondo.save(buf, "JPEG", quality=95, dpi=(_DPI, _DPI))
            fondo.close()  # una página a la vez en memoria
            yield buf.getvalue(), [(jpg, t, caja) for ruta, t, caja in fotos if (jpg := _jpeg_tal_cual(ruta))]

    sufijo = f"{''.join('_' + a for a in areas)}{'_PARCIAL' if parcial else ''}"
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", f"Informe_marketing_{packing_id}{sufijo}") + ".pdf"
    return InformeMarketing(pdf=_pdf(paginas(), f"Informe marketing {packing_id}"), nombre=nombre, paginas=len(hojas), parcial=parcial)
