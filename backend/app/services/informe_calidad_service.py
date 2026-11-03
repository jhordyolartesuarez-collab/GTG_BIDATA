"""Informe de calidad del contenedor (QC-B, plan de control de calidad sin
WhatsApp/Word -- ver PLAN_CONTROL_CALIDAD_20260925.md y
docs/CAPTURA_FUENTES_EQUIPO.md).

Arma el PDF que antes se pasaba a mano a un Word, a partir de los veredictos
que el equipo de calidad da en el visor del packing (`observaciones.json`,
ver `foto_fuentes_service.guardar_veredicto`):

  1. Portada: packing, fecha, revisores, totales. Si queda algún modelo sin
     revisar, "PARCIAL" (en la portada y en el pie de TODAS las páginas: una
     hoja suelta de un informe parcial nunca debe pasar por completa).
  2. Cada modelo CON OBSERVACIÓN, una página: SKU, modelo, descripción,
     foto de referencia vs llegó, motivos + nota, quién y cuándo, y las fotos
     de evidencia (las de OBS; en revisiones viejas, las de ALLI posteriores a
     la primera, que es la "Llegó"). Lo que no cabe en esa página sigue en
     hojas de continuación.
  3. Tabla compacta de los conformes y lista de los pendientes.
  4. Anexo fotográfico (2026-10-05): TODAS las fotos de cada modelo, con o sin
     observación (Producto, evidencia y Especificaciones; del Manual solo se
     cuenta cuántas páginas hay, su PDF es aparte). Antes la evidencia se
     topaba en 6 y los modelos conformes no llevaban ninguna foto, así que
     fotos reales tomadas por el equipo quedaban fuera del informe.

Solo lectura: nunca escribe nada (ni siquiera arma PDF pendientes de fuentes
como hace `_asegurar_pdf`); lee catálogo, observaciones.json y fotos ya
guardadas. Sin dependencias nuevas: las páginas se dibujan con Pillow y se
guardan como PDF con la misma llamada que ya usa `_rearmar_pdf`. Ninguna
ruta del servidor sale en el PDF ni en los errores: solo modelo, SKU y
descripción. Las fotos de evidencia se leen solo si quedan dentro de
BIGDATA_DIR (defensa en profundidad además de la validación de modelo).

`avisar_si_revision_completa` es el aviso a los administradores cuando ya no
queda ninguna hoja pendiente (`notification_service.enviar`: in-app siempre +
push mejor esfuerzo, sin cola de reintentos), una sola vez por packing.
"""
from __future__ import annotations

import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.logging import get_logger
from app.services import foto_fuentes_service as ff
from app.services import history_db, informe_peso, notification_service

logger = get_logger()

# A4 a 150 dpi (misma `resolution` que `_rearmar_pdf`).
ANCHO, ALTO = 1240, 1754
_MARGEN = 80
_ANCHO_UTIL = ANCHO - 2 * _MARGEN
_MAX_EVIDENCIAS = 6

_TEXTO = (33, 37, 41)
_MUTED = (107, 114, 128)
_LINEA = (209, 213, 219)
_AZUL = (31, 41, 51)
_VERDE = (22, 101, 52)
_VERDE_FONDO = (220, 252, 231)
_AMBAR = (146, 64, 14)
_AMBAR_FONDO = (254, 243, 199)
_ROJO = (153, 27, 27)
_ROJO_FONDO = (254, 226, 226)
_GRIS_FONDO = (243, 244, 246)


_FUENTES_DEL_HILO = threading.local()


def _fuente(tam: int, negrita: bool = False) -> ImageFont.FreeTypeFont:
    # Una por hilo: las hojas de cada modelo se dibujan en paralelo y una fuente
    # de FreeType no se puede usar desde dos hilos a la vez.
    fuentes = _FUENTES_DEL_HILO.__dict__.setdefault("fuentes", {})
    if (tam, negrita) not in fuentes:
        fuentes[(tam, negrita)] = _abrir_fuente(tam, negrita)
    return fuentes[(tam, negrita)]


def _abrir_fuente(tam: int, negrita: bool) -> ImageFont.FreeTypeFont:
    """Arial/DejaVu si el sistema la tiene (el servidor es Windows); si no, la
    vectorial que trae Pillow -- el informe siempre sale, con la mejor
    tipografía disponible."""
    for nombre in (("arialbd.ttf", "DejaVuSans-Bold.ttf") if negrita else ("arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(nombre, tam)
        except OSError:
            continue
    return ImageFont.load_default(size=tam)


def _envolver(d: ImageDraw.ImageDraw, texto: str, fuente: ImageFont.FreeTypeFont, ancho: int) -> list[str]:
    lineas: list[str] = []
    for parrafo in (texto or "").splitlines() or [""]:
        actual = ""
        for palabra in parrafo.split():
            # Una palabra más larga que la línea (p. ej. una URL) se corta por caracteres.
            while d.textlength(palabra, font=fuente) > ancho and len(palabra) > 1:
                corte = len(palabra) - 1
                while corte > 1 and d.textlength(palabra[:corte], font=fuente) > ancho:
                    corte -= 1
                if actual:
                    lineas.append(actual)
                    actual = ""
                lineas.append(palabra[:corte])
                palabra = palabra[corte:]
            prueba = f"{actual} {palabra}".strip()
            if d.textlength(prueba, font=fuente) <= ancho:
                actual = prueba
            else:
                lineas.append(actual)
                actual = palabra
        lineas.append(actual)
    return lineas


def _recortar(d: ImageDraw.ImageDraw, texto: str, fuente: ImageFont.FreeTypeFont, ancho: int) -> str:
    texto = texto or ""
    if d.textlength(texto, font=fuente) <= ancho:
        return texto
    while texto and d.textlength(texto + "...", font=fuente) > ancho:
        texto = texto[:-1]
    return texto + "..."


_RUTA_WINDOWS = re.compile(r"[A-Za-z]:[\\/][^'\"\n]*")
_RUTA_POSIX = re.compile(r"(?:/[\w.\-]+){2,}")


def _sin_rutas(texto: str) -> str:
    """Los errores del catálogo/pipeline a veces nombran el Excel de packings
    con su ruta completa; un error de ESTE informe nunca la muestra."""
    return _RUTA_POSIX.sub("<ruta>", _RUTA_WINDOWS.sub("<ruta>", texto))


def _fecha_local(iso: Optional[str]) -> str:
    """`revisado_at` se guarda en UTC; el informe lo muestra en hora local."""
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return ""


# Rutas que ya resolvieron dentro de BIGDATA: resolver cada foto en la carpeta de red
# cuesta ~4 ms y un informe de packing grande tiene cientos (2026-10-16). Solo se
# recuerda el "sí"; un "no" o un error se vuelve a comprobar la próxima vez.
# ponytail: sin tope, unas decenas de miles de rutas cortas; vaciar si crece de verdad.
_DENTRO_DE_BIGDATA: set[tuple[str, str]] = set()


def _dentro_de_bigdata(settings: Settings, ruta: Path) -> bool:
    clave = (str(settings.BIGDATA_DIR), str(ruta))
    if clave in _DENTRO_DE_BIGDATA:
        return True
    try:
        dentro = settings.BIGDATA_DIR.resolve() in ruta.resolve().parents
    except OSError:
        return False
    if dentro:
        _DENTRO_DE_BIGDATA.add(clave)
    return dentro


def _cargar(ruta: Optional[Path], caja: tuple[int, int]) -> Optional[Image.Image]:
    """Foto reducida a `caja`; una foto ilegible no rompe el informe (sale
    como "sin foto"). Se lee de una vez: PIL leyendo por partes en la carpeta
    de red hace cientos de viajes por foto."""
    if ruta is None:
        return None
    try:
        img = Image.open(io.BytesIO(ruta.read_bytes()))
        # Achicada ANTES de cargarla: el JPEG se decodifica ya reducido (como las
        # miniaturas) en vez de entero para tirar casi todo. Era lo caro del informe.
        img.thumbnail(caja)
        return ff._a_rgb(img)
    except Exception:  # noqa: BLE001 -- PIL levanta de todo con archivos rotos
        return None


def _hoja() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (ANCHO, ALTO), "white")
    return img, ImageDraw.Draw(img)


@dataclass
class _Modelo:
    modelo: str
    sku: str
    descripcion: str
    veredicto: Optional[str]
    chips: list[str]
    texto: str
    cajas: str
    detalles: dict
    revisado_por: str
    revisado_at: str
    referencia: Optional[Path]
    llegada: Optional[Path]
    evidencias: list[Path] = field(default_factory=list)
    evidencias_total: int = 0
    #: Fotos que la hoja principal no muestra (Producto, Especificaciones), con su etiqueta.
    otras: list[tuple[str, Path]] = field(default_factory=list)  # ("Producto 3", ruta)
    manual_paginas: int = 0


@dataclass
class ResumenInforme:
    total: int
    conformes: int
    observaciones: int
    pendientes: int
    revisores: list[str]

    @property
    def parcial(self) -> bool:
        return self.pendientes > 0


@dataclass
class Informe:
    pdf: bytes
    nombre: str
    resumen: ResumenInforme


def _recolectar(settings: Settings, prefijo: str, numero: int, todos: bool, repuestos: ff.Repuestos = False) -> list[_Modelo]:
    tarjetas = ff.modelos_para_informe(settings, prefijo, numero, solo_new=not todos, repuestos=repuestos)
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    modelos: list[_Modelo] = []
    for t in tarjetas:
        root = base / t["modelo"]
        obs = t["observaciones"]
        con_observacion = obs.get("veredicto") == "OBSERVACION"
        evidencias: list[Path] = []
        total_evidencias = 0
        if con_observacion:
            todas_ev = ff.fotos_evidencia(root)
            total_evidencias = len(todas_ev)
            evidencias = [r for r in todas_ev if _dentro_de_bigdata(settings, r)]
        # Lo que la hoja principal no muestra: con observación, el "Llegó" ya está
        # arriba y la evidencia va en su sección, así que de Producto solo quedan las
        # demás (en revisiones viejas ya son la evidencia: no se repiten); sin
        # observación, todo Producto.
        alli = ff._rutas_mostrar(root, "ALLI")
        ya_en_evidencia = set(evidencias)
        producto = [
            (f"Producto {i}", r) for i, r in enumerate(alli, start=1)
            if r not in ya_en_evidencia and not (con_observacion and i == 1)
        ]
        espec = [
            (f"Especificaciones {i}", r) for i, r in enumerate(ff._rutas_mostrar(root, "ESPEC"), start=1)
        ]
        otras = producto + espec
        modelos.append(_Modelo(
            modelo=t["modelo"], sku=t["sku"] or "", descripcion=t["descripcion"] or "",
            veredicto=obs.get("veredicto"), chips=list(obs.get("chips") or []), texto=obs.get("texto") or "", cajas=ff.texto_cajas(obs), detalles=dict(obs.get("detalles") or {}),
            revisado_por=obs.get("revisado_por") or "", revisado_at=obs.get("revisado_at") or "",
            referencia=ff.foto_referencia(settings, t["modelo"]),
            llegada=ff.foto_llegada(settings, prefijo, numero, t["modelo"]),
            evidencias=evidencias, evidencias_total=total_evidencias,
            otras=[(etiqueta, r) for etiqueta, r in otras if _dentro_de_bigdata(settings, r)],
            manual_paginas=len(ff._fotos(root, "MAN")),
        ))
    return modelos


def _resumir(modelos: list[_Modelo]) -> ResumenInforme:
    revisores = sorted({m.revisado_por for m in modelos if m.veredicto and m.revisado_por})
    return ResumenInforme(
        total=len(modelos),
        conformes=sum(1 for m in modelos if m.veredicto == "CONFORME"),
        observaciones=sum(1 for m in modelos if m.veredicto == "OBSERVACION"),
        pendientes=sum(1 for m in modelos if not m.veredicto),
        revisores=revisores,
    )


# --- Páginas ---------------------------------------------------------------

def _portada(resumen: ResumenInforme, packing_id: str, alcance: str) -> Image.Image:
    img, d = _hoja()
    d.rectangle([0, 0, ANCHO, 260], fill=_AZUL)
    d.text((_MARGEN, 70), "Informe de control de calidad", font=_fuente(56, True), fill="white")
    d.text((_MARGEN, 150), f"Packing {packing_id}", font=_fuente(44), fill=(209, 213, 219))

    y = 330
    d.text((_MARGEN, y), f"Fecha del informe: {datetime.now().strftime('%d/%m/%Y %H:%M')}", font=_fuente(32), fill=_TEXTO)
    d.text((_MARGEN, y + 50), f"Alcance: {alcance}", font=_fuente(32), fill=_TEXTO)
    revisores = ", ".join(resumen.revisores) if resumen.revisores else "sin revisiones todavía"
    linea = _envolver(d, f"Revisó: {revisores}", _fuente(32), _ANCHO_UTIL)
    for i, texto in enumerate(linea):
        d.text((_MARGEN, y + 100 + i * 44), texto, font=_fuente(32), fill=_TEXTO)

    y = 560
    if resumen.parcial:
        d.rounded_rectangle([_MARGEN, y, ANCHO - _MARGEN, y + 130], radius=16, fill=_AMBAR_FONDO, outline=_AMBAR, width=4)
        d.text((_MARGEN + 30, y + 22), "INFORME PARCIAL", font=_fuente(48, True), fill=_AMBAR)
        d.text((_MARGEN + 30, y + 82), f"Faltan {resumen.pendientes} de {resumen.total} modelos por revisar.", font=_fuente(30), fill=_AMBAR)
    else:
        d.rounded_rectangle([_MARGEN, y, ANCHO - _MARGEN, y + 130], radius=16, fill=_VERDE_FONDO, outline=_VERDE, width=4)
        d.text((_MARGEN + 30, y + 22), "REVISIÓN COMPLETA", font=_fuente(48, True), fill=_VERDE)
        d.text((_MARGEN + 30, y + 82), f"Los {resumen.total} modelos del packing están revisados.", font=_fuente(30), fill=_VERDE)

    # Totales: cuatro cajas iguales.
    y = 780
    cajas = [
        ("Total", resumen.total, _GRIS_FONDO, _TEXTO),
        ("Conformes", resumen.conformes, _VERDE_FONDO, _VERDE),
        ("Con observación", resumen.observaciones, _AMBAR_FONDO, _AMBAR),
        ("Pendientes", resumen.pendientes, _ROJO_FONDO if resumen.pendientes else _GRIS_FONDO, _ROJO if resumen.pendientes else _MUTED),
    ]
    ancho_caja = (_ANCHO_UTIL - 3 * 30) // 4
    for i, (titulo, valor, fondo, color) in enumerate(cajas):
        x = _MARGEN + i * (ancho_caja + 30)
        d.rounded_rectangle([x, y, x + ancho_caja, y + 220], radius=16, fill=fondo)
        d.text((x + 24, y + 24), str(valor), font=_fuente(84, True), fill=color)
        d.text((x + 24, y + 150), titulo, font=_fuente(28), fill=color)
    return img


def _pegar_foto(img: Image.Image, d: ImageDraw.ImageDraw, ruta: Optional[Path], x: int, y: int, w: int, h: int) -> None:
    d.rectangle([x, y, x + w, y + h], fill=_GRIS_FONDO, outline=_LINEA)
    foto = _cargar(ruta, (w - 8, h - 8))
    if foto is None:
        etiqueta = "sin foto"
        ancho = d.textlength(etiqueta, font=_fuente(26))
        d.text((x + (w - ancho) / 2, y + h / 2 - 16), etiqueta, font=_fuente(26), fill=_MUTED)
        return
    img.paste(foto, (x + (w - foto.width) // 2, y + (h - foto.height) // 2))


def _pagina_observacion(m: _Modelo) -> tuple[Image.Image, int]:
    """La hoja del modelo y cuántas fotos de evidencia dibujó (las demás van a las
    hojas de continuación: nunca se pierden)."""
    img, d = _hoja()
    y = _MARGEN
    d.text((_MARGEN, y), m.modelo, font=_fuente(50, True), fill=_TEXTO)
    d.text((ANCHO - _MARGEN - d.textlength("OBSERVACIÓN", font=_fuente(30, True)), y + 12), "OBSERVACIÓN", font=_fuente(30, True), fill=_AMBAR)
    y += 72
    if m.sku:
        d.text((_MARGEN, y), f"SKU {m.sku}", font=_fuente(30), fill=_MUTED)
        y += 42
    for texto in _envolver(d, m.descripcion, _fuente(30), _ANCHO_UTIL)[:3]:
        d.text((_MARGEN, y), texto, font=_fuente(30), fill=_TEXTO)
        y += 40
    y += 24

    # Referencia vs llegó, lado a lado.
    ancho_foto = (_ANCHO_UTIL - 40) // 2
    alto_foto = 340
    for i, (titulo, ruta) in enumerate((("Referencia", m.referencia), ("Llegó", m.llegada))):
        x = _MARGEN + i * (ancho_foto + 40)
        d.text((x, y), titulo, font=_fuente(28, True), fill=_MUTED)
        _pegar_foto(img, d, ruta, x, y + 40, ancho_foto, alto_foto)
    y += 40 + alto_foto + 40

    d.text((_MARGEN, y), "Motivos", font=_fuente(28, True), fill=_MUTED)
    y += 42
    for chip in m.chips:
        linea = f"- {chip}: {m.detalles[chip]}" if m.detalles.get(chip) else f"- {chip}"
        d.text((_MARGEN + 20, y), _recortar(d, linea, _fuente(32), _ANCHO_UTIL - 20), font=_fuente(32), fill=_TEXTO)
        y += 44
    if m.cajas:
        d.text((_MARGEN + 20, y), f"- En {m.cajas}", font=_fuente(32), fill=_TEXTO)
        y += 44
    if m.texto:
        y += 12
        d.text((_MARGEN, y), "Detalle", font=_fuente(28, True), fill=_MUTED)
        y += 42
        for texto in _envolver(d, m.texto, _fuente(30), _ANCHO_UTIL)[:8]:
            d.text((_MARGEN + 20, y), texto, font=_fuente(30), fill=_TEXTO)
            y += 40
    y += 16
    quien = f"Revisó {m.revisado_por or '-'}" + (f" · {_fecha_local(m.revisado_at)}" if _fecha_local(m.revisado_at) else "")
    d.text((_MARGEN, y), quien, font=_fuente(26), fill=_MUTED)
    y += 60

    # Evidencia: hasta 6 fotos, 3 por fila.
    d.text((_MARGEN, y), f"Fotos de evidencia ({m.evidencias_total})", font=_fuente(28, True), fill=_MUTED)
    y += 46
    if not m.evidencias:
        d.text((_MARGEN + 20, y), "Sin fotos de evidencia.", font=_fuente(28), fill=_MUTED)
        return img, 0
    # Lo que queda de página hasta el pie decide cuántas filas caben (2 con
    # margen de sobra; con motivos y nota largos, 1 o ninguna) -- nunca se
    # dibuja sobre el pie. Lo que no entra se cuenta en la nota de abajo.
    libre = ALTO - 90 - 60 - y
    filas = min(2, (len(m.evidencias) + 2) // 3)
    while filas > 0 and (libre - (filas - 1) * 24) // filas < 120:
        filas -= 1
    mostradas = m.evidencias[: min(filas * 3, _MAX_EVIDENCIAS)]
    if filas:
        ancho_ev = (_ANCHO_UTIL - 2 * 24) // 3
        alto_ev = min(250, (libre - (filas - 1) * 24) // filas)
        for i, ruta in enumerate(mostradas):
            fila, col = divmod(i, 3)
            _pegar_foto(img, d, ruta, _MARGEN + col * (ancho_ev + 24), y + fila * (alto_ev + 24), ancho_ev, alto_ev)
        y += filas * (alto_ev + 24)
    resto = len(m.evidencias) - len(mostradas)
    if resto > 0:
        d.text((_MARGEN, min(y, ALTO - 90 - 44)), f"y {resto} foto(s) más en las hojas siguientes.", font=_fuente(26), fill=_MUTED)
    return img, len(mostradas)


def _paginas_galeria(m: _Modelo, fotos: list[tuple[str, Path]]) -> list[Image.Image]:
    """Hojas con las fotos de `fotos` (etiqueta ya numerada, ruta), 3 por fila y 3
    filas por hoja, repartidas parejo (10 fotos = 5 + 5, no 9 + 1). Cada foto lleva
    su etiqueta debajo. Sin fotos, ninguna hoja."""
    if not fotos:
        return []
    por_hoja = 9
    hojas = -(-len(fotos) // por_hoja)
    por_pagina = -(-len(fotos) // hojas)
    estado, color = {
        "OBSERVACION": ("OBSERVACIÓN", _AMBAR), "CONFORME": ("SIN OBSERVACIONES", _VERDE),
    }.get(m.veredicto or "", ("PENDIENTE DE REVISIÓN", _MUTED))
    ancho_foto = (_ANCHO_UTIL - 2 * 24) // 3
    alto_foto, alto_etiqueta = 340, 40
    paginas: list[Image.Image] = []
    for n in range(hojas):
        trozo = fotos[n * por_pagina:(n + 1) * por_pagina]
        img, d = _hoja()
        y = _MARGEN
        d.text((_MARGEN, y), m.modelo, font=_fuente(50, True), fill=_TEXTO)
        d.text((ANCHO - _MARGEN - d.textlength(estado, font=_fuente(28, True)), y + 14), estado, font=_fuente(28, True), fill=color)
        y += 72
        if m.sku:
            d.text((_MARGEN, y), f"SKU {m.sku}", font=_fuente(30), fill=_MUTED)
            y += 42
        for texto in _envolver(d, m.descripcion, _fuente(28), _ANCHO_UTIL)[:2]:
            d.text((_MARGEN, y), texto, font=_fuente(28), fill=_TEXTO)
            y += 38
        titulo = f"Fotos del modelo ({len(fotos)})" + (f" · hoja {n + 1} de {hojas}" if hojas > 1 else "")
        if m.manual_paginas and n == 0:
            titulo += f" · Manual: {m.manual_paginas} pág. (PDF aparte)"
        y += 14
        d.text((_MARGEN, y), titulo, font=_fuente(28, True), fill=_MUTED)
        y += 52
        for i, (etiqueta, ruta) in enumerate(trozo):
            fila, col = divmod(i, 3)
            x = _MARGEN + col * (ancho_foto + 24)
            yf = y + fila * (alto_foto + alto_etiqueta + 24)
            _pegar_foto(img, d, ruta, x, yf, ancho_foto, alto_foto)
            d.text((x + 4, yf + alto_foto + 8), etiqueta, font=_fuente(24), fill=_MUTED)
        paginas.append(img)
    return paginas


def _paginas_tabla(titulo: str, filas: list[list[str]], columnas: list[tuple[str, int]], vacio: str) -> list[Image.Image]:
    """Tabla compacta paginada: `columnas` = (encabezado, ancho en px); la suma
    de anchos es el ancho útil de la página."""
    alto_fila = 44
    paginas: list[Image.Image] = []
    por_pagina = (ALTO - 2 * _MARGEN - 200) // alto_fila
    bloques = [filas[i:i + por_pagina] for i in range(0, len(filas), por_pagina)] or [[]]
    for n, bloque in enumerate(bloques):
        img, d = _hoja()
        d.text((_MARGEN, _MARGEN), titulo + (f" (continuación {n + 1})" if n else ""), font=_fuente(44, True), fill=_TEXTO)
        y = _MARGEN + 110
        if not bloque:
            d.text((_MARGEN, y), vacio, font=_fuente(32), fill=_MUTED)
            paginas.append(img)
            continue
        d.rectangle([_MARGEN, y, ANCHO - _MARGEN, y + alto_fila], fill=_GRIS_FONDO)
        x = _MARGEN
        for encabezado, ancho in columnas:
            d.text((x + 10, y + 8), encabezado, font=_fuente(24, True), fill=_MUTED)
            x += ancho
        y += alto_fila
        for fila in bloque:
            x = _MARGEN
            for (encabezado, ancho), celda in zip(columnas, fila):
                d.text((x + 10, y + 9), _recortar(d, celda, _fuente(24), ancho - 20), font=_fuente(24), fill=_TEXTO)
                x += ancho
            d.line([_MARGEN, y + alto_fila, ANCHO - _MARGEN, y + alto_fila], fill=_LINEA)
            y += alto_fila
        paginas.append(img)
    return paginas


def construir_paginas(
    settings: Settings, prefijo: str, numero: int, *, todos: bool = False, repuestos: ff.Repuestos = False,
) -> tuple[list[Image.Image], ResumenInforme, str]:
    """Las páginas ya dibujadas (con pie) + el resumen + el id del packing.
    Separado de `construir_informe` para poder mirar/probar las páginas sin
    pasar por el PDF."""
    try:
        modelos = _recolectar(settings, prefijo, numero, todos, repuestos)
    except DomainError as exc:
        exc.mensaje = _sin_rutas(exc.mensaje)
        exc.args = (exc.mensaje,)
        raise
    if not modelos:
        raise ff.FotoFuenteNoEncontradaError("Este packing no tiene modelos para armar el informe.")
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    resumen = _resumir(modelos)
    alcance = "todos los modelos del packing" if todos else "solo los modelos NEW del packing"

    # Las fotos se dibujan desde su copia local (`ff.copia_local`): la carpeta de red es lenta.
    def local(r: Optional[Path]) -> Optional[Path]:
        return ff.copia_local(settings, r) if r is not None else None

    modelos = [replace(
        m, referencia=local(m.referencia), llegada=local(m.llegada), evidencias=[local(r) for r in m.evidencias],
        otras=[(etiqueta, local(r)) for etiqueta, r in m.otras],
    ) for m in modelos]
    paginas = [_portada(resumen, packing_id, alcance)]

    # Cada observación con su hoja y, si sobran fotos (evidencia que no cupo,
    # Producto, Especificaciones), sus hojas de continuación.
    def hojas_observacion(m: _Modelo) -> list[Image.Image]:
        hoja, mostradas = _pagina_observacion(m)
        sobrantes = [(f"Evidencia {i}", r) for i, r in enumerate(m.evidencias[mostradas:], start=mostradas + 1)]
        return [hoja, *_paginas_galeria(m, sobrantes + m.otras)]

    # Cada modelo en paralelo, en el mismo orden: decodificar y achicar cientos de
    # fotos es lo caro y PIL suelta el GIL al hacerlo (2026-10-16, informes lentos).
    with ThreadPoolExecutor(_HILOS) as hilos:
        anexo = hilos.map(lambda m: _paginas_galeria(m, m.otras), [m for m in modelos if m.veredicto != "OBSERVACION"])
        for hojas in hilos.map(hojas_observacion, [m for m in modelos if m.veredicto == "OBSERVACION"]):
            paginas += hojas
    columnas_ok = [("Modelo", 180), ("SKU", 160), ("Descripción", 470), ("Revisó", 270)]
    filas_ok = [
        [m.modelo, m.sku, m.descripcion, " · ".join(x for x in (m.revisado_por, _fecha_local(m.revisado_at)[:10]) if x)]
        for m in modelos if m.veredicto == "CONFORME"
    ]
    paginas += _paginas_tabla(f"Conformes ({resumen.conformes})", filas_ok, columnas_ok, "Ningún modelo conforme todavía.")
    filas_pend = [[m.modelo, m.sku, m.descripcion] for m in modelos if not m.veredicto]
    paginas += _paginas_tabla(
        f"Pendientes de revisión ({resumen.pendientes})", filas_pend,
        [("Modelo", 200), ("SKU", 180), ("Descripción", 700)], "Ninguno: todos los modelos están revisados.",
    )
    # Anexo fotográfico: las fotos de los modelos sin observación (conformes y
    # pendientes), que antes no salían en ninguna parte del informe. Ya dibujado
    # arriba en paralelo; `map` las devuelve en el orden de los modelos.
    for hojas in anexo:
        paginas += hojas

    # Pie de TODAS las páginas: packing, "PARCIAL" si corresponde y "n de N".
    total = len(paginas)
    for i, img in enumerate(paginas, start=1):
        d = ImageDraw.Draw(img)
        d.line([_MARGEN, ALTO - 90, ANCHO - _MARGEN, ALTO - 90], fill=_LINEA)
        d.text((_MARGEN, ALTO - 70), f"Packing {packing_id} · Informe de control de calidad", font=_fuente(22), fill=_MUTED)
        texto = f"Página {i} de {total}"
        x_pagina = ANCHO - _MARGEN - d.textlength(texto, font=_fuente(22))
        d.text((x_pagina, ALTO - 70), texto, font=_fuente(22), fill=_MUTED)
        if resumen.parcial:
            # Pegado al número de página: en el centro pisaba el texto de la izquierda.
            d.text((x_pagina - 40 - d.textlength("PARCIAL", font=_fuente(26, True)), ALTO - 72), "PARCIAL", font=_fuente(26, True), fill=_AMBAR)
    return paginas, resumen, packing_id


def _pdf_de(paginas: list[Image.Image], calidad: Optional[str]) -> bytes:
    """El PDF de siempre con `original`; con medio o bajo las páginas bajan de
    resolución y de calidad JPEG (ver `informe_peso`)."""
    perfil = informe_peso.perfil(calidad)
    buf = io.BytesIO()
    if perfil.calidad_hoja is None:
        paginas[0].save(buf, "PDF", save_all=True, append_images=paginas[1:], resolution=150)
    else:
        lado = lambda im: (max(1, round(im.width * perfil.escala_hoja)), max(1, round(im.height * perfil.escala_hoja)))  # noqa: E731
        # En paralelo: PIL suelta el GIL al redimensionar (2026-10-16, informes lentos).
        with ThreadPoolExecutor(_HILOS) as hilos:
            chicas = list(hilos.map(lambda im: im.resize(lado(im), Image.Resampling.LANCZOS), paginas))
        chicas[0].save(buf, "PDF", save_all=True, append_images=chicas[1:], resolution=150 * perfil.escala_hoja, quality=perfil.calidad_hoja)
    return buf.getvalue()


_HILOS = 8


def opciones_peso(settings: Settings, prefijo: str, numero: int, *, todos: bool = False, repuestos: ff.Repuestos = False) -> list[dict]:
    """Peso de cada versión del informe, armando las páginas una sola vez y
    codificando las tres a la vez (el dibujo es lo caro, no el JPEG)."""
    paginas, _resumen, _pid = construir_paginas(settings, prefijo, numero, todos=todos, repuestos=repuestos)
    with ThreadPoolExecutor(3) as hilos:
        pesos = list(hilos.map(lambda c: len(_pdf_de(paginas, c)), ("original", "medio", "bajo")))
    return informe_peso.solo_mas_livianas([
        informe_peso.opcion(informe_peso.PERFILES[c], peso, exacto=True)
        for c, peso in zip(("original", "medio", "bajo"), pesos)
    ])


def construir_informe(
    settings: Settings, prefijo: str, numero: int, *, todos: bool = False, calidad: Optional[str] = None,
    repuestos: ff.Repuestos = False,
) -> Informe:
    paginas, resumen, packing_id = construir_paginas(settings, prefijo, numero, todos=todos, repuestos=repuestos)
    pdf = _pdf_de(paginas, calidad)
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", f"Informe_calidad_{packing_id}{'_REPUESTOS' if repuestos == 'solo' else ''}{'_PARCIAL' if resumen.parcial else ''}") + ".pdf"
    return Informe(pdf=pdf, nombre=nombre, resumen=resumen)


# --- Aviso al terminar la revisión ------------------------------------------

def resumen_revision(settings: Settings, prefijo: str, numero: int, *, solo_new: bool = True) -> dict[str, int]:
    """Conteo barato (solo lee `observaciones.json`, sin fotos ni catálogo) de
    cuántos modelos del packing están conformes / con observación / pendientes.
    Sin repuestos: calidad no los revisa (ver `ff.es_repuesto`)."""
    modelos = ff.sin_repuestos(
        settings, [m for m, _ in ff.listar_modelos_packing_con_new(settings, prefijo, numero, solo_new=solo_new)])
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    cuenta = {"total": len(modelos), "conformes": 0, "observaciones": 0, "pendientes": 0}
    for m in modelos:
        veredicto = ff._leer_observaciones(base / m).get("veredicto")
        if veredicto == "CONFORME":
            cuenta["conformes"] += 1
        elif veredicto == "OBSERVACION":
            cuenta["observaciones"] += 1
        else:
            cuenta["pendientes"] += 1
    return cuenta


def avisar_si_revision_completa(settings: Settings, prefijo: str, numero: int) -> bool:
    """Si ya no queda ninguna hoja pendiente entre los modelos NEW del
    packing, avisa a los administradores ("Packing X revisado: n
    observaciones") -- una sola vez por packing (`referencia`). Mejor
    esfuerzo: cualquier fallo (pipeline no configurado, base auxiliar
    ocupada, push caído) se loguea y NUNCA rompe el guardado del veredicto que
    lo disparó. Devuelve si se envió."""
    try:
        cuenta = resumen_revision(settings, prefijo, numero)
        if cuenta["total"] == 0 or cuenta["pendientes"] > 0:
            return False
        packing_id = ff._packing_carpeta_id(prefijo, numero)
        referencia = f"REVISION_CALIDAD:{packing_id}"
        n = cuenta["observaciones"]
        mensaje = f"Packing {packing_id} revisado: {n} " + ("observación" if n == 1 else "observaciones")
        enlace = "/fotos-fuentes/plantilla?" + urlencode({"prefijo": prefijo, "numero": numero})
        with history_db.session(settings.META_DB_PATH) as conn:
            if notification_service.existe_referencia(conn, referencia):
                return False
            notification_service.enviar(settings, conn, "REVISION_CALIDAD_COMPLETA", mensaje, enlace, referencia=referencia)
        return True
    except Exception as exc:  # noqa: BLE001 -- ver docstring: mejor esfuerzo
        logger.warning("No se pudo avisar la revisión completa de %s-%s: %s", prefijo, numero, exc)
        return False
