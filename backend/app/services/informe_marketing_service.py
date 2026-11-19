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

El collage reparte las fotos del producto (Producto, Especificaciones y Manual;
hasta 9 por hoja) en filas de hasta 3, de igual altura dentro de cada fila y
sin deformarlas: si no caben a todo el ancho, se recorta como máximo un 20 %
del alto de cada foto y, si aún no basta, se reduce parejo. Nada de fondos
grises ni de fotos pequeñas flotando.

Con observación (2026-10-19): arriba el producto completo SIN la evidencia
(hasta 6 fotos) y debajo "OBSERVACIÓN" con solo sus fotos de evidencia (OBS;
en revisiones viejas, las de Producto salvo la "Llegó") y enseguida la nota,
así quien recibe la hoja distingue el producto del defecto.

Ninguna foto se descarta (2026-10-05): si un modelo tiene más fotos de las que
caben, las sobrantes siguen en hojas de continuación del mismo modelo ("hoja 2
de 3", con la misma nota), repartidas parejo. Las páginas del Manual (escaneos
de papel, hasta 40) solo rellenan los huecos libres de la primera hoja, nunca
crean hojas nuevas.

Vista previa editable (2026-10-07): antes de descargar, la interfaz muestra
cada hoja tal cual saldrá (`vista_previa`, misma maqueta que el PDF: `_maquetar`)
y deja cambiar el título y el subtítulo de la portada y, por modelo, el
encabezado, la etiqueta "PRODUCTO NUEVO" y las notas (`TextosInforme`). Esos
cambios solo viven en el PDF que se descarga: nunca tocan las observaciones
guardadas. El pie de página y la marca INFORME PARCIAL no se editan. También
se puede quitar un modelo entero o fotos sueltas (2026-11-19, `quitado` /
`fotos_quitadas`): la maqueta se rearma con lo que queda y nada se borra del disco.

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
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import foto_fuentes_service as ff
from app.services import informe_calidad_service as ic
from app.services import informe_peso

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
_MAX_FOTOS_CON_OBS = 6  # producto, cuando debajo va la observación
_MAX_EVIDENCIA = 4  # fotos de evidencia por hoja
_PARTE_EVIDENCIA = 0.35  # del alto para fotos, lo que puede ocupar la evidencia (el producto manda)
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
    fotos: list[Path]  # el producto, sin la evidencia
    areas: list[str]
    sin_data: bool = False  # el modelo no existe en BD_PRODUCTOS (solo se calcula en el informe ID)
    parte: int = 1   # hoja de continuación (1 = la primera del modelo)
    partes: int = 1
    # Textos editados en la vista previa (None = el de siempre). Se aplican a
    # todas las hojas del modelo.
    encabezado: Optional[str] = None
    etiqueta: Optional[str] = None
    notas_editadas: Optional[list[str]] = None  # líneas completas, con su "Nota: "
    evidencia: list[Path] = field(default_factory=list)  # fotos de la observación, en su sección

    @property
    def encabezado_original(self) -> str:
        return f"Modelo: {self.modelo} - SKU: {self.sku or '-'}"

    @property
    def etiqueta_original(self) -> str:
        return "PRODUCTO NUEVO" if self.es_new else ""

    @property
    def notas_originales(self) -> list[str]:
        return [f"Nota: {n}" for n in self.notas]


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
    """`<motivos>: <detalle> [en N de M cajas revisadas]`, igual que la hoja de revisión
    (2026-10-16: antes salía solo el detalle y no se sabía de qué motivo era)."""
    veredicto = obs.get("veredicto")
    if veredicto == "CONFORME":
        return "sin observación"
    if veredicto != "OBSERVACION":
        return "pendiente de revisión"
    motivos = ", ".join(obs.get("chips") or [])
    texto = (obs.get("texto") or "").strip()
    nota = f"{motivos}: {texto}" if motivos and texto else motivos or texto
    cajas = ff.texto_cajas(obs)
    return f"{nota} en {cajas}" if cajas else nota


def _notas(obs: dict, areas: tuple[str, ...] = ()) -> list[str]:
    """Una nota por motivo cuando hay detalle por motivo (2026-10-02):
    `<motivo (AREA)>: <detalle> [en N de M cajas revisadas]`; con `areas`, solo las de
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
        nota = f"{chip}: {detalle}" if (detalle := (detalles.get(chip) or "").strip()) else chip
        notas.append(f"{nota} en {cajas}" if cajas else nota)
    return notas


def sin_data(settings: Settings, modelo: str) -> bool:
    """True si el modelo no tiene fila en BD_PRODUCTOS (solo lectura). Si el
    Excel no se puede consultar, se asume que sí falta: el informe ID prefiere
    sobrar un modelo antes que omitir uno. El modelo del packing lleva "∕" en vez
    de "/" (`ff._modelo_zk`): BD_PRODUCTOS guarda el real (2026-11-19: todo modelo
    con barra salía "sin data" aunque estuviera en el Excel)."""
    from app.services import product_service

    try:
        return product_service.get_by_modelo(settings, ff._modelo_zk(modelo)) is None
    except Exception:
        return True


def _recolectar(
    settings: Settings, prefijo: str, numero: int, areas: tuple[str, ...] = (), repuestos: ff.Repuestos = False,
) -> list[_Hoja]:
    tarjetas = ff.modelos_para_informe(settings, prefijo, numero, solo_new=False, repuestos=repuestos)
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    hojas: list[_Hoja] = []
    for t in tarjetas:
        root = base / t["modelo"]
        obs = t["observaciones"]
        # El producto sin ninguna evidencia (tampoco la de otras áreas) y, aparte, la
        # evidencia de la observación (en revisiones viejas ES Producto salvo la "Llegó").
        con_obs = obs.get("veredicto") == "OBSERVACION"
        chips_area = [c for c in obs.get("chips") or [] if c.endswith(tuple(f"({a})" for a in areas))] if areas else None
        toda_la_evidencia = set(ff.fotos_evidencia(root)) if con_obs else set()
        evidencia = [r for r in ff.fotos_evidencia(root, chips_area) if ic._dentro_de_bigdata(settings, r)] if con_obs else []
        producto = ff._rutas_mostrar(root, "ALLI") + ff._rutas_mostrar(root, "ESPEC")
        fotos = [r for r in producto if r not in toda_la_evidencia and ic._dentro_de_bigdata(settings, r)]
        # El Manual solo rellena los huecos de la primera hoja (ver el docstring).
        cupo = _MAX_FOTOS_CON_OBS if evidencia else _MAX_FOTOS
        if len(fotos) < cupo:
            manual = ff._rutas_mostrar(root, "MAN")
            fotos += [r for r in manual if ic._dentro_de_bigdata(settings, r)][: cupo - len(fotos)]
        # Un modelo que no es NEW solo entra si hay algo que contar de él (fotos o revisión).
        if not (t["es_new"] or fotos or evidencia or obs.get("veredicto")):
            continue
        hojas.append(_Hoja(
            sin_data=sin_data(settings, t["modelo"]) if "ID" in areas else False,
            modelo=t["modelo"], sku=t["sku"] or "", es_new=t["es_new"],
            veredicto=obs.get("veredicto"), notas=_notas(obs, areas), fotos=fotos, areas=_areas(obs),
            evidencia=evidencia,
        ))
    return hojas


# --- Collage ---------------------------------------------------------------

def _dividir(h: _Hoja) -> list[_Hoja]:
    """Las hojas que hagan falta para que quepan el producto (`_MAX_FOTOS`, o
    `_MAX_FOTOS_CON_OBS` con observación) y la evidencia (`_MAX_EVIDENCIA`), cada
    lista repartida parejo (10 = 5 + 5, no 9 + 1); cada hoja con la misma nota
    para que se entienda sola."""
    cupo = _MAX_FOTOS_CON_OBS if h.evidencia else _MAX_FOTOS
    hojas = max(1, -(-len(h.fotos) // cupo), -(-len(h.evidencia) // _MAX_EVIDENCIA))
    if hojas == 1:
        return [h]
    por_hoja, ev_por_hoja = -(-len(h.fotos) // hojas), -(-len(h.evidencia) // hojas)
    return [
        replace(h, fotos=h.fotos[i * por_hoja:(i + 1) * por_hoja],
                evidencia=h.evidencia[i * ev_por_hoja:(i + 1) * ev_por_hoja], parte=i + 1, partes=hojas)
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
    """Ancho y alto de la foto. En memoria por (archivo, fecha, tamaño): la vista
    previa vuelve a maquetar todas las hojas con cada texto que se edita."""
    try:
        st = ruta.stat()
    except OSError:
        return None
    return _tamano_en_memoria(str(ruta), st.st_mtime_ns, st.st_size)


@lru_cache(maxsize=32768)  # (ruta, fecha, tamaño) -> (ancho, alto): unos pocos MB para decenas de packings
def _tamano_en_memoria(ruta: str, _mtime_ns: int, _bytes: int) -> Optional[tuple[int, int]]:
    # El comienzo del archivo de una sola vez: PIL leyendo por partes en la carpeta
    # de red hace un viaje por cada pedacito. Si el tamaño no está ahí, el resto.
    try:
        with open(ruta, "rb") as f:
            datos = f.read(64 * 1024)
            try:
                with Image.open(io.BytesIO(datos)) as im:
                    tam = im.size
            except Exception:  # noqa: BLE001
                with Image.open(io.BytesIO(datos + f.read())) as im:
                    tam = im.size
        return tam if tam[0] > 0 and tam[1] > 0 else None
    except Exception:  # noqa: BLE001 -- PIL levanta de todo con archivos rotos
        return None


def _jpeg_tal_cual(ruta: Path) -> Optional[bytes]:
    """Los bytes de la foto para el PDF, sin recomprimir ni achicar: las guardadas
    ya son JPEG RGB orientados (`ff._normalizar`). Otra cosa (algo copiado a
    mano) se recodifica una sola vez, a calidad alta. Se lee entera de una vez."""
    try:
        datos = ruta.read_bytes()
        with Image.open(io.BytesIO(datos)) as im:
            if im.format == "JPEG" and im.mode == "RGB":
                return datos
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

_MEDIR = ImageDraw.Draw(Image.new("RGB", (1, 1)))  # solo para medir texto


@dataclass
class _Texto:
    clave: str  # titulo, subtitulo, encabezado, etiqueta, hoja, nota, sin_fotos, observacion, pie, parcial
    texto: str
    x: float
    y: float
    anchor: str  # como en Pillow: "ms", "ls", "rs", "mm"
    tam: int
    color: tuple[int, int, int]
    nota: Optional[int] = None  # de qué nota (0..n) es esta línea


@dataclass
class _Maqueta:
    """Todo lo que lleva una hoja y dónde: lo dibuja `_dibujar` para el PDF y lo
    devuelve `vista_previa` para la interfaz, así nunca difieren."""
    textos: list[_Texto]
    fotos: list[_Foto]
    notas_recortadas: bool


def _maquetar(
    h: _Hoja, *, numero: int, packing_id: str, indice: int, total: int, parcial: bool,
    portada: tuple[str, str],
) -> _Maqueta:
    texto, grande = _calibri(_TAM_TEXTO), _calibri(_TAM_PACKING)
    primera = indice == 1
    textos: list[_Texto] = []

    notas = h.notas_editadas if h.notas_editadas is not None else h.notas_originales
    lineas_nota = [(j, linea) for j, nota in enumerate(notas) if nota.strip()
                   for linea in ic._envolver(_MEDIR, nota, texto, _ANCHO_UTIL)]
    recortadas = len(lineas_nota) > 5
    lineas_nota = lineas_nota[:5]
    fijo = _ASCENSO + _SEP_MODELO_COLLAGE + _SEP_COLLAGE_NOTA + (max(len(lineas_nota), 1) - 1) * _INTERLINEA + _DESCENSO
    if primera:
        base_modelo = _BASE_MODELO_PORTADA
        alto_max = min(_ALTO_COLLAGE_PORTADA, ALTO - _MARGEN_Y - base_modelo - fijo + _ASCENSO)
    else:
        alto_max = min(_ALTO_COLLAGE, ALTO - 2 * _MARGEN_Y - fijo)

    # Con observación: debajo del producto, "OBSERVACIÓN" y su evidencia. Primero la
    # evidencia (hasta `_PARTE_EVIDENCIA` del alto); el producto se queda con el resto.
    evidencia, alto_ev, sep_ev = [], 0, 0
    if h.evidencia:
        sep_ev = _SEP_COLLAGE_NOTA + _SEP_MODELO_COLLAGE  # del producto a la etiqueta, y de ella a las fotos
        alto_max -= sep_ev
        evidencia, alto_ev = _collage(h.evidencia, _ANCHO_UTIL, round(alto_max * _PARTE_EVIDENCIA) if h.fotos else alto_max)
        alto_max -= alto_ev
    fotos, alto_collage = _collage(h.fotos, _ANCHO_UTIL, alto_max)
    alto_collage = alto_collage or (0 if h.evidencia else _ALTO_SIN_FOTOS)
    if not primera:
        bloque = fijo + alto_collage + sep_ev + alto_ev
        arriba = min(max(_CENTRO_Y - bloque // 2, _MARGEN_Y), ALTO - _MARGEN_Y - bloque)
        base_modelo = arriba + _ASCENSO

    if primera:
        textos.append(_Texto("titulo", portada[0], ANCHO // 2, _BASE_TITULO, "ms", _TAM_TEXTO, _NEGRO))
        textos.append(_Texto("subtitulo", portada[1], ANCHO // 2, _BASE_PACKING, "ms", _TAM_PACKING, _NEGRO))

    linea = h.encabezado if h.encabezado is not None else h.encabezado_original
    textos.append(_Texto("encabezado", linea, _MARGEN_X, base_modelo, "ls", _TAM_TEXTO, _NEGRO))
    x = _MARGEN_X + (_MEDIR.textlength(linea, font=texto) + _SEP_PRODUCTO_NUEVO if linea else 0)
    etiqueta = h.etiqueta if h.etiqueta is not None else h.etiqueta_original
    if etiqueta:
        textos.append(_Texto("etiqueta", etiqueta, x, base_modelo, "ls", _TAM_TEXTO, _NEGRO))
        x += _MEDIR.textlength(etiqueta, font=texto) + _SEP_PRODUCTO_NUEVO
    if h.partes > 1:
        textos.append(_Texto("hoja", f"(hoja {h.parte} de {h.partes})", x, base_modelo, "ls", _TAM_TEXTO, _GRIS))

    y_collage = base_modelo + _SEP_MODELO_COLLAGE
    if not fotos and not h.evidencia:
        textos.append(_Texto("sin_fotos", "Sin fotos de este modelo", ANCHO // 2, y_collage + alto_collage // 2,
                             "mm", _TAM_TEXTO, _GRIS))

    y_fin = y_collage + alto_collage
    y_ev = 0
    if h.evidencia:
        y_etiqueta = y_fin + _SEP_COLLAGE_NOTA
        textos.append(_Texto("observacion", "OBSERVACIÓN", _MARGEN_X, y_etiqueta, "ls", _TAM_TEXTO, _AMBAR))
        y_ev = y_etiqueta + _SEP_MODELO_COLLAGE
        y_fin = y_ev + alto_ev
    y_nota = y_fin + _SEP_COLLAGE_NOTA
    for i, (j, texto_linea) in enumerate(lineas_nota):
        textos.append(_Texto("nota", texto_linea, _MARGEN_X, y_nota + i * _INTERLINEA, "ls", _TAM_TEXTO, _NEGRO, nota=j))

    # Discreto: de qué packing es la hoja suelta y, si falta revisar, que es parcial. No se editan.
    textos.append(_Texto("pie", f"{packing_id} · {indice} de {total}", ANCHO // 2, ALTO - 36, "ms", _px(10), _GRIS))
    if parcial:
        textos.append(_Texto("parcial", "INFORME PARCIAL", ANCHO - _MARGEN_X, 56, "rs", _px(11), _AMBAR))
    return _Maqueta(
        textos=textos,
        fotos=[(r, t, (_MARGEN_X + x, y_collage + y, w, a)) for r, t, (x, y, w, a) in fotos]
        + [(r, t, (_MARGEN_X + x, y_ev + y, w, a)) for r, t, (x, y, w, a) in evidencia],
        notas_recortadas=recortadas,
    )


def _dibujar(m: _Maqueta) -> Image.Image:
    """El fondo de la hoja: el texto sobre blanco (las fotos las pone `_pdf`)."""
    img = Image.new("RGB", (ANCHO, ALTO), "white")
    d = ImageDraw.Draw(img)
    for t in m.textos:
        d.text((t.x, t.y), t.texto, font=_calibri(t.tam), fill=t.color, anchor=t.anchor)
    return img


# --- Textos editados en la vista previa ---------------------------------------

_MAX_TITULO = 150
_MAX_ETIQUETA = 60
_MAX_NOTA = 600
_MAX_NOTAS = 10
_MAX_MODELOS = 1000
_MAX_FOTOS_QUITADAS = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


@dataclass(frozen=True)
class TextosInforme:
    """Lo que la persona cambió en la vista previa. `None` = el texto de siempre."""
    titulo: Optional[str] = None
    subtitulo: Optional[str] = None
    modelos: dict[str, dict[str, Any]] = field(default_factory=dict)


def _linea(valor: Any, maximo: int, nombre: str) -> Optional[str]:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ff.FotoFuenteError(f"El texto de «{nombre}» no es válido.")
    limpio = " ".join(_CONTROL.sub(" ", valor).split())
    if len(limpio) > maximo:
        raise ff.FotoFuenteError(f"El texto de «{nombre}» es demasiado largo (máximo {maximo} caracteres).")
    return limpio


def leer_textos(datos: Any) -> TextosInforme:
    """Valida lo que llega de la interfaz. Un modelo que no está en el informe
    se ignora; un campo ausente o `null` deja el texto de siempre; vacío lo quita."""
    if datos is None:
        return TextosInforme()
    if not isinstance(datos, dict):
        raise ff.FotoFuenteError("Los textos del informe no son válidos.")
    modelos_in = datos.get("modelos")
    modelos_in = {} if modelos_in is None else modelos_in
    if not isinstance(modelos_in, dict) or len(modelos_in) > _MAX_MODELOS:
        raise ff.FotoFuenteError("Los textos del informe no son válidos.")
    modelos: dict[str, dict[str, Any]] = {}
    for modelo, campos in modelos_in.items():
        if not isinstance(modelo, str) or len(modelo) > 80 or not isinstance(campos, dict):
            raise ff.FotoFuenteError("Los textos del informe no son válidos.")
        notas = campos.get("notas")
        if notas is not None:
            if not isinstance(notas, list) or len(notas) > _MAX_NOTAS:
                raise ff.FotoFuenteError(f"Las notas de {modelo} no son válidas (máximo {_MAX_NOTAS}).")
            notas = [_linea(n, _MAX_NOTA, f"nota de {modelo}") or "" for n in notas]
        quitado = campos.get("quitado", False)
        fotos_quitadas = campos.get("fotos_quitadas") or []
        if (not isinstance(quitado, bool) or not isinstance(fotos_quitadas, list) or len(fotos_quitadas) > _MAX_FOTOS_QUITADAS
                or not all(isinstance(f, str) and len(f) <= 60 for f in fotos_quitadas)):
            raise ff.FotoFuenteError(f"Lo quitado de {modelo} no es válido.")
        modelos[modelo] = {
            "encabezado": _linea(campos.get("encabezado"), _MAX_TITULO, f"encabezado de {modelo}"),
            "etiqueta": _linea(campos.get("etiqueta"), _MAX_ETIQUETA, f"etiqueta de {modelo}"),
            "notas": notas,
            "quitado": quitado,
            "fotos_quitadas": frozenset(fotos_quitadas),
        }
    return TextosInforme(
        titulo=_linea(datos.get("titulo"), _MAX_TITULO, "título"),
        subtitulo=_linea(datos.get("subtitulo"), _MAX_TITULO, "subtítulo"),
        modelos=modelos,
    )


def _portada_original(numero: int, areas: tuple[str, ...]) -> tuple[str, str]:
    return _TITULO, (f"Packing {numero} – observaciones {' y '.join(areas)}" if areas else f"Packing {numero}")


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


@dataclass
class _Preparado:
    hojas: list[_Hoja]
    packing_id: str
    parcial: bool
    areas: tuple[str, ...]
    portada: tuple[str, str]
    portada_original: tuple[str, str]
    nombre: str


def _preparar(
    settings: Settings, prefijo: str, numero: int, area: Optional[str], textos: Optional[TextosInforme],
    repuestos: ff.Repuestos = False,
) -> _Preparado:
    areas = tuple(dict.fromkeys(a.strip().upper() for a in (area or "").split(",") if a.strip()))
    for a in areas:
        if a not in AREAS:
            raise ff.FotoFuenteError(f"Área desconocida '{a}'.")
    try:
        hojas = _recolectar(settings, prefijo, numero, areas, repuestos)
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
        # Informe ID (marketing, 2026-10-09): además de las observaciones de ID,
        # entran TODOS los modelos nuevos (NEW) y los que no tienen data en el Excel.
        extra = "ID" in areas
        hojas = [h for h in hojas if set(areas) & set(h.areas) or (extra and (h.es_new or h.sin_data))]
        if extra:
            for h in hojas:
                # Un modelo que solo entra por ser nuevo / sin data no arrastra notas de otras áreas.
                if h.veredicto == "OBSERVACION" and "ID" not in h.areas or not h.notas:
                    h.notas = ["sin observación de ID"]
                    h.evidencia = []  # ni la sección de evidencia
        if not hojas:
            raise ff.FotoFuenteNoEncontradaError(f"Ningún modelo de este packing tiene observaciones de {' ni '.join(areas)}.")

    textos = textos or TextosInforme()
    # Lo quitado en la vista previa (2026-11-19): modelos enteros y fotos sueltas, solo
    # de este PDF (nada se borra del disco); la maqueta se rearma sin ellos.
    hojas = [h for h in hojas if not textos.modelos.get(h.modelo, {}).get("quitado")]
    if not hojas:
        raise ff.FotoFuenteError("Quitaste todos los modelos del informe: vuelve a poner al menos uno.")
    for h in hojas:
        editado = textos.modelos.get(h.modelo)
        if editado:
            h.encabezado, h.etiqueta, h.notas_editadas = editado["encabezado"], editado["etiqueta"], editado["notas"]
            if quitadas := editado.get("fotos_quitadas"):
                refs = _referencias(settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero) / h.modelo)
                fuera = {r for r, ref in refs.items() if _clave_foto(ref) in quitadas}
                h.fotos = [r for r in h.fotos if r not in fuera]
                h.evidencia = [r for r in h.evidencia if r not in fuera]
    original = _portada_original(numero, areas)
    portada = (
        textos.titulo if textos.titulo is not None else original[0],
        textos.subtitulo if textos.subtitulo is not None else original[1],
    )
    sufijo = f"{''.join('_' + a for a in areas)}{'_REPUESTOS' if repuestos == 'solo' else ''}{'_PARCIAL' if parcial else ''}"
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", f"Informe_marketing_{packing_id}{sufijo}") + ".pdf"
    return _Preparado(
        hojas=[parte for h in hojas for parte in _dividir(h)], packing_id=packing_id, parcial=parcial,
        areas=areas, portada=portada, portada_original=original, nombre=nombre,
    )


def _maquetas(p: _Preparado, numero: int) -> Iterable[tuple[_Hoja, _Maqueta]]:
    for i, h in enumerate(p.hojas, start=1):
        yield h, _maquetar(h, numero=numero, packing_id=p.packing_id, indice=i, total=len(p.hojas),
                           parcial=p.parcial, portada=p.portada)


def construir_informe(
    settings: Settings, prefijo: str, numero: int, area: Optional[str] = None,
    textos: Optional[TextosInforme] = None, calidad: Optional[str] = None, repuestos: ff.Repuestos = False,
) -> "InformeMarketing":
    """`area`: una o varias áreas separadas por coma (CCA / BIDATA / ID, p. ej.
    "CCA,BIDATA"): solo los modelos con observaciones de esas áreas. Sin
    `area`, el informe completo. `textos`: lo editado en la vista previa.
    `calidad`: original (por defecto, byte a byte como siempre), medio o bajo
    -- ver `informe_peso` (fotos más livianas, nunca un ZIP)."""
    perfil = informe_peso.perfil(calidad)
    p = _preparar(settings, prefijo, numero, area, textos, repuestos)

    def paginas():
        for _h, m in _maquetas(p, numero):
            fondo = _dibujar(m)
            buf = io.BytesIO()
            fondo.save(buf, "JPEG", quality=perfil.calidad_hoja or 95, dpi=(_DPI, _DPI))
            fondo.close()  # una página a la vez en memoria
            fotos = []
            for ruta, t, caja in m.fotos:
                if jpg := _jpeg_tal_cual(ff.copia_local(settings, ruta)):
                    jpg, t = informe_peso.recomprimir(jpg, t, perfil)
                    fotos.append((jpg, t, caja))
            yield buf.getvalue(), fotos

    return InformeMarketing(
        pdf=_pdf(paginas(), f"Informe marketing {p.packing_id}"), nombre=p.nombre, paginas=len(p.hojas), parcial=p.parcial,
    )


_MUESTRA_PESO = 8  # fotos que se recomprimen para estimar el peso de medio y bajo
_FONDO_BYTES = {"original": 230_000, "medio": 130_000, "bajo": 80_000}  # texto de cada página, medido en informes reales


def opciones_peso(
    settings: Settings, prefijo: str, numero: int, area: Optional[str] = None, repuestos: ff.Repuestos = False,
) -> list[dict]:
    """Peso aproximado de cada versión del informe, sin armar el PDF: la original
    suma los bytes reales de las fotos que lleva; medio y bajo se estiman
    recomprimiendo una muestra de esas fotos. Solo se listan las versiones
    más livianas que la original."""
    p = _preparar(settings, prefijo, numero, area, None, repuestos)
    rutas = list(dict.fromkeys(r for h in p.hojas for r in h.fotos[:_MAX_FOTOS] + h.evidencia))
    pesos: dict[Path, int] = {}
    for r in rutas:
        try:
            pesos[r] = r.stat().st_size
        except OSError:
            continue
    total = sum(pesos.values())
    paginas = len(p.hojas)
    muestra = sorted(pesos, key=pesos.get, reverse=True)  # type: ignore[arg-type]
    # Repartida a lo largo de la lista (no solo las más grandes) para no sobrestimar el ahorro.
    paso = max(1, len(muestra) // _MUESTRA_PESO)
    muestra = muestra[::paso][:_MUESTRA_PESO]
    opciones = [informe_peso.opcion(informe_peso.PERFILES["original"], total + paginas * _FONDO_BYTES["original"], exacto=False)]
    for clave in ("medio", "bajo"):
        perfil = informe_peso.PERFILES[clave]
        antes = despues = 0
        for r in muestra:
            jpg = _jpeg_tal_cual(ff.copia_local(settings, r))
            t = _tamano(r)
            if jpg is None or t is None:
                continue
            antes += len(jpg)
            despues += len(informe_peso.recomprimir(jpg, t, perfil)[0])
        razon = despues / antes if antes else 1.0
        opciones.append(informe_peso.opcion(perfil, total * razon + paginas * _FONDO_BYTES[clave], exacto=False))
    return informe_peso.solo_mas_livianas(opciones)


_TIPOS_FOTO = ("ALLI", "OBS", "ESPEC", "MAN")


def _referencias(root: Path) -> dict[Path, dict]:
    """Ruta que se muestra -> {tipo, indice, v}: lo que la interfaz necesita para
    pedir la miniatura de siempre (`/{modo}/{modelo}/{tipo}/{indice}/miniatura`),
    nunca una ruta del servidor."""
    refs: dict[Path, dict] = {}
    for tipo in _TIPOS_FOTO:
        for i, ruta in enumerate(ff._rutas_mostrar(root, tipo)):
            refs.setdefault(ruta, {"tipo": tipo, "indice": i, "v": ff._version_foto(ruta)})
    return refs


def _clave_foto(ref: dict) -> str:
    """Con qué se nombra una foto para quitarla del informe; con la versión, una foto
    reemplazada en disco ya no queda quitada por error."""
    return f"{ref['tipo']}:{ref['indice']}:{ref['v']}"


def _color(c: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*c)


def vista_previa(
    settings: Settings, prefijo: str, numero: int, area: Optional[str] = None,
    textos: Optional[TextosInforme] = None, repuestos: ff.Repuestos = False,
) -> dict:
    """Cada hoja tal cual saldrá en el PDF (misma maqueta), con los textos
    editables y sus valores originales. Sin rutas: las fotos van como
    (tipo, índice, versión) del modelo, para la miniatura de siempre."""
    p = _preparar(settings, prefijo, numero, area, textos, repuestos)
    base = settings.BIGDATA_DIR / "PACKING" / p.packing_id
    refs: dict[str, dict[Path, dict]] = {}
    paginas, modelos = [], {}
    for indice, (h, m) in enumerate(_maquetas(p, numero), start=1):
        if h.modelo not in refs:
            refs[h.modelo] = _referencias(base / h.modelo)
        fotos = []
        for ruta, _t, (x, y, w, alto) in m.fotos:
            ref = refs[h.modelo].get(ruta)
            if ref:
                fotos.append({**ref, "clave": _clave_foto(ref), "x": x, "y": y, "w": w, "h": alto})
        paginas.append({
            "indice": indice, "modelo": h.modelo, "parte": h.parte, "partes": h.partes,
            "notas_recortadas": m.notas_recortadas,
            "textos": [{"clave": t.clave, "texto": t.texto, "x": round(t.x, 1), "y": round(t.y, 1),
                        "anchor": t.anchor, "tam": t.tam, "color": _color(t.color), "nota": t.nota} for t in m.textos],
            "fotos": fotos,
        })
        modelos.setdefault(h.modelo, {
            "modelo": h.modelo, "sku": h.sku,
            "encabezado": h.encabezado if h.encabezado is not None else h.encabezado_original,
            "encabezado_original": h.encabezado_original,
            "etiqueta": h.etiqueta if h.etiqueta is not None else h.etiqueta_original,
            "etiqueta_original": h.etiqueta_original,
            "notas": h.notas_editadas if h.notas_editadas is not None else h.notas_originales,
            "notas_originales": h.notas_originales,
        })
    return {
        "ancho": ANCHO, "alto": ALTO, "parcial": p.parcial, "nombre": p.nombre, "areas": list(p.areas),
        "portada": {"titulo": p.portada[0], "titulo_original": p.portada_original[0],
                    "subtitulo": p.portada[1], "subtitulo_original": p.portada_original[1]},
        "modelos": list(modelos.values()),
        "paginas": paginas,
    }
