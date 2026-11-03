"""Excel DESCARGA CONTENEDORES de importaciones (2026-11-03).

Mismo archivo que ya arma los packings (`packings.source_excel` del config del
pipeline). Dos usos:

- Lectura, para calidad: de la hoja GNRL, lo que importaciones dice de cada
  modelo del packing (cantidad, cajas, medidas, pesos); de las hojas de año
  ("2026", "2027"...), los contenedores del packing (llegada, DUA, descarga...).
  Fechas referenciales: las lleva importaciones.
- Escritura, con NUESTROS datos (pedido de Jhordy): en GNRL, la descripción de la
  base de productos (G) y lo que midió calidad -- largo/ancho/alto (J/K/L) y peso
  por unidad (P). Importaciones reenvía el archivo con datos de la caja master;
  como lo nuestro vive en el sistema, cada versión nueva se vuelve a corregir sola
  (`libro()` detecta el cambio de archivo). Nunca toca otras columnas ni hojas,
  nunca pisa una celda con fórmula, respalda antes, edita el XML de la hoja (no
  abre y guarda con openpyxl, que borra el formato condicional del archivo) y no
  escribe si el archivo está abierto en Excel.

Nunca toca el XLSM ni el ZK productivos.
"""
from __future__ import annotations

import functools
import logging
import os
import re
import shutil
import threading
import time
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import openpyxl
from openpyxl.utils import get_column_letter

from app.core.config import Settings
from app.utils import worksheet_xml
from app.utils.normalization import normalize_modelo

log = logging.getLogger("bd_mejorada")

CARPETA_RESPALDOS = "_respaldos_gtg"
MAX_RESPALDOS = 10
# Columnas que el sistema escribe en GNRL (por encabezado, nunca por posición).
ESCRIBE = ("descripcion", "largo", "ancho", "alto", "peso_und")


def _clave(encabezado) -> str:
    """'LARGO (L)' -> 'LARGOL', 'Nª PCK' -> 'NAPCK', 'AÑO' -> 'ANO'."""
    t = unicodedata.normalize("NFKD", str(encabezado or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]", "", t)


# Columna lógica -> condición sobre la clave del encabezado.
_GNRL = {
    "codigo": lambda k: k == "CODIGO",
    "sku": lambda k: k == "SKU",
    "descripcion": lambda k: k == "DESCRIPCION",
    "cant": lambda k: k == "CANTIMP",
    "unid": lambda k: k == "UNID",
    "largo": lambda k: k.startswith("LARGO"),
    "ancho": lambda k: k.startswith("ANCHO"),
    "alto": lambda k: k.startswith("ALTO"),
    "cxc": lambda k: k == "CXC",
    "ctns": lambda k: k == "CTNS",
    "peso_ctn": lambda k: k == "PESOXCTN",
    "peso_und": lambda k: k.startswith("PESOXUND"),
    "pck": lambda k: k.endswith("PCK") and "DESC" not in k,
    "desc_pck": lambda k: k.endswith("DESCPCK"),
    "anio": lambda k: k == "ANO",
    "nota": lambda k: k == "NOTA",
}
_CONTENEDOR = {
    "emp": lambda k: k == "EMP",
    "proveedor": lambda k: k == "PROVEE",
    "contenedores": lambda k: k == "CANT",
    "tipo_contenedor": lambda k: k == "CONT",
    "llegada_callao": lambda k: k == "CALLAO",
    "fecha_disponible": lambda k: k.startswith("FECHADISP"),
    "pack": lambda k: k.endswith("PACK"),
    "sobre_estadia": lambda k: k.startswith("SOBREESTADIA"),
    "vencimiento": lambda k: k == "FVENC",
    "orden_compra": lambda k: k.startswith("OC"),
    "factura": lambda k: k.startswith("FACTPROVEE"),
    "almacen": lambda k: k == "ALM",
    "dua": lambda k: k == "DUA",
    "cajas": lambda k: k == "CANTCAJAS",
    "kilos": lambda k: k == "PESOKGS",
    "fecha_descarga": lambda k: k == "FECHADESCARGA",
}


def _indices(encabezados, mapa) -> dict[str, int]:
    claves = [_clave(h) for h in encabezados]
    out = {}
    for logico, cumple in mapa.items():
        i = next((i for i, k in enumerate(claves) if k and cumple(k)), None)
        if i is not None:
            out[logico] = i
    return out


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return None


def _texto(v) -> Optional[str]:
    t = " ".join(str(v).split()) if v is not None else ""
    return t or None


def _fecha(v) -> Optional[str]:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return _texto(v)


@dataclass(frozen=True)
class FilaGnrl:
    fila: int                 # número de fila en el Excel
    packing_id: str           # "P2026-123"
    codigo: str
    clave: str                # modelo normalizado
    valores: dict = field(hash=False, compare=False)


@dataclass(frozen=True)
class Libro:
    hoja_gnrl: str
    filas: tuple[FilaGnrl, ...]
    columnas: dict = field(hash=False)        # lógico -> letra (solo las que existen)
    contenedores: dict = field(hash=False)    # packing_id -> [dict]


def _celda(fila, i):
    return fila[i] if i is not None and i < len(fila) else None


def _leer_gnrl(ws, fila_encabezado: int) -> tuple[list[FilaGnrl], dict]:
    filas_iter = ws.iter_rows(values_only=True)
    for _ in range(fila_encabezado - 1):
        next(filas_iter, None)
    idx = _indices(next(filas_iter, ()) or (), _GNRL)
    if "codigo" not in idx or "pck" not in idx:
        return [], {}
    filas = []
    for n, fila in enumerate(filas_iter, start=fila_encabezado + 1):
        if not fila:
            continue
        codigo = _texto(_celda(fila, idx["codigo"]))
        try:
            pck = int(_celda(fila, idx["pck"]))
        except (TypeError, ValueError):
            continue
        if not codigo:
            continue
        # Prefijo del packing: el de "Nª DESC PCK" ("P2026-123-20"), si no el AÑO.
        desc_pck = _texto(_celda(fila, idx.get("desc_pck"))) or ""
        anio = desc_pck.split(f"-{pck}-", 1)[0].lstrip("Pp") if f"-{pck}-" in desc_pck else ""
        anio = anio or str(_celda(fila, idx.get("anio")) or "").split(".")[0].strip()
        if not anio.isdigit():
            continue
        valores = {k: _celda(fila, i) for k, i in idx.items() if k not in ("pck", "desc_pck", "anio", "codigo")}
        filas.append(FilaGnrl(n, f"P{anio}-{pck}", codigo, normalize_modelo(codigo).normalized, valores))
    return filas, {k: get_column_letter(i + 1) for k, i in idx.items()}


def _leer_hoja_anio(ws, anio: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    filas = ws.iter_rows(values_only=True)
    idx: dict[str, int] = {}
    for _ in range(15):  # el encabezado está en las primeras filas (hoy la 5)
        idx = _indices(next(filas, ()) or (), _CONTENEDOR)
        if "pack" in idx:
            break
    else:
        return out
    for fila in filas:
        m = re.search(r"(\d+)\s*$", str(_celda(fila, idx["pack"]) or ""))
        if not m:
            continue
        datos = {k: (_fecha(v) if isinstance(v, (date, datetime)) else _num(v) if isinstance(v, (int, float)) else _texto(v))
                 for k, v in ((k, _celda(fila, i)) for k, i in idx.items() if k != "pack")}
        out.setdefault(f"P{anio}-{int(m.group(1))}", []).append(datos)
    return out


@functools.lru_cache(maxsize=1)
def _leer(ruta: Path, mtime_ns: int, size: int, hoja: str, fila_encabezado: int) -> Libro:
    """Una lectura por versión del archivo (mismo criterio que el lector de packings)."""
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        filas, columnas = _leer_gnrl(wb[hoja], fila_encabezado) if hoja in wb.sheetnames else ([], {})
        contenedores: dict[str, list[dict]] = {}
        for nombre in wb.sheetnames:
            if re.fullmatch(r"\d{4}", nombre.strip()):
                contenedores.update(_leer_hoja_anio(wb[nombre], nombre.strip()))
    finally:
        wb.close()
    return Libro(hoja, tuple(filas), columnas, contenedores)


def _config(settings: Settings) -> dict:
    from app.services import togroup_pipeline_service as pipeline

    pipeline_dir, _venv = pipeline._requerir_pipeline_configurado(settings)
    return pipeline._leer_config_packings(pipeline_dir)


def _firma(ruta: Path) -> tuple[int, int]:
    st = ruta.stat()
    return st.st_mtime_ns, st.st_size


def libro(settings: Settings, *, reaplicar: bool = True) -> Libro:
    """El Excel leído. Si es otra versión que la última que corregimos (lo
    reemplazaron), programa la corrección en segundo plano."""
    cfg = _config(settings)
    ruta = cfg["source_excel"]
    firma = _firma(ruta)
    if reaplicar and _estado.get("firma") != firma:
        programar_aplicacion(settings)
    return _leer(ruta, *firma, cfg["sheet"], cfg["header_row"])


# --- Lectura para calidad ----------------------------------------------------

def _resumen_modelo(filas: list[FilaGnrl]) -> dict:
    v = filas[0].valores
    suma = lambda k: sum(_num(f.valores.get(k)) or 0 for f in filas) or None  # noqa: E731
    return {
        "descripcion": _texto(v.get("descripcion")), "unidad": _texto(v.get("unid")),
        "cantidad": suma("cant"), "cajas": suma("ctns"), "por_caja": _num(v.get("cxc")),
        "largo": _num(v.get("largo")), "ancho": _num(v.get("ancho")), "alto": _num(v.get("alto")),
        "peso_caja": _num(v.get("peso_ctn")), "peso_unidad": _num(v.get("peso_und")),
        "nota": _texto(v.get("nota")), "filas": len(filas),
    }


def por_modelo(settings: Settings, packing_id: str) -> dict[str, dict]:
    """Modelo normalizado -> lo que dice GNRL de él en ESTE packing (cantidades sumadas)."""
    grupos: dict[str, list[FilaGnrl]] = {}
    for f in libro(settings).filas:
        if f.packing_id == packing_id:
            grupos.setdefault(f.clave, []).append(f)
    return {k: _resumen_modelo(v) for k, v in grupos.items()}


def contenedores(settings: Settings, packing_id: str) -> list[dict]:
    return libro(settings).contenedores.get(packing_id, [])


def fechas_por_packing(settings: Settings) -> dict[str, dict]:
    """Para el tablero: primera llegada al Callao y última descarga según importaciones."""
    out = {}
    for packing_id, filas in libro(settings).contenedores.items():
        llegadas = sorted(f["llegada_callao"] for f in filas if f.get("llegada_callao"))
        descargas = sorted(f["fecha_descarga"] for f in filas if f.get("fecha_descarga"))
        out[packing_id] = {"llegada_callao": llegadas[0] if llegadas else None,
                           "descarga_importaciones": descargas[-1] if descargas else None}
    return out


# --- Escritura con nuestros datos -------------------------------------------

_estado: dict = {"estado": "SIN_APLICAR", "at": None, "celdas": 0, "detalle": None, "firma": None, "intento": 0.0}
_candado = threading.Lock()
_pendiente = threading.Event()
REINTENTO_S = 60  # archivo abierto / error: no reintentar en cada petición


def estado() -> dict:
    return {k: _estado[k] for k in ("estado", "at", "celdas", "detalle")}


def programar_aplicacion(settings: Settings, *, forzar: bool = False) -> None:
    """Corrige el Excel en segundo plano (nunca dentro de una petición). Si ya
    hay una vuelta corriendo, ésta hace otra al terminar."""
    if not forzar and time.monotonic() - _estado["intento"] < REINTENTO_S and _estado["estado"] in ("ABIERTO", "ERROR"):
        return
    _pendiente.set()
    if not _candado.locked():
        threading.Thread(target=_bucle, args=(settings,), daemon=True, name="descarga-contenedores").start()


def _bucle(settings: Settings) -> None:
    if not _candado.acquire(blocking=False):
        return
    try:
        while _pendiente.is_set():
            _pendiente.clear()
            try:
                aplicar(settings)
            except Exception as exc:  # noqa: BLE001 -- segundo plano: se registra y se ve en el tablero
                log.exception("DESCARGA CONTENEDORES: no se pudo aplicar nuestros datos")
                _estado.update(estado="ERROR", detalle=exc.__class__.__name__, intento=time.monotonic())
    finally:
        _candado.release()
    if _pendiente.is_set():  # pedido llegado justo al soltar el candado
        programar_aplicacion(settings, forzar=True)


def _abierto_en_excel(ruta: Path) -> bool:
    """Excel abre el archivo sin compartir escritura: abrirlo para escribir falla.
    (El `~$archivo` no sirve: queda olvidado cuando Excel se cierra mal.) No lo modifica."""
    try:
        with open(ruta, "r+b"):
            return False
    except PermissionError:
        return True


def _descripciones_bd(settings: Settings) -> dict[str, str]:
    """Modelo normalizado -> descripción de NUESTRA base de productos. Sin base, nada."""
    try:
        from app.services import excel_reader
        from app.utils.editable_columns import build_logical_to_header

        bd = excel_reader.get_bd_productos_cache(settings)
        h = build_logical_to_header(bd.column_map)
        return {k: d for k, pos in bd.index_modelo.items() if (d := _texto(bd.rows[pos].values.get(h["descripcion"])))}
    except Exception:  # noqa: BLE001 -- sin base disponible, la descripción del Excel se queda
        log.warning("DESCARGA CONTENEDORES: base de productos no disponible, no se corrigen descripciones")
        return {}


def _medidas_lwh(texto: Optional[str]) -> Optional[tuple[float, float, float]]:
    partes = re.split(r"\s*x\s*", texto or "")
    try:
        l, a, h = (float(p) for p in partes)
    except ValueError:
        return None
    return l, a, h


def calcular_cambios(lib: Libro, medidas: dict[str, dict], descripciones: dict[str, str]) -> list[tuple[int, str, object]]:
    """[(fila, columna lógica, valor nuevo)] solo donde el Excel difiere de lo nuestro."""
    cambios = []
    for f in lib.filas:
        nuevos: dict[str, object] = {}
        if (d := descripciones.get(f.clave)) is not None:
            nuevos["descripcion"] = d
        m = medidas.get(f.clave) or {}
        if (lwh := _medidas_lwh(m.get("medidas"))) is not None:
            nuevos.update(largo=lwh[0], ancho=lwh[1], alto=lwh[2])
        if m.get("peso_kg") is not None:
            nuevos["peso_und"] = float(m["peso_kg"])
        for col, valor in nuevos.items():
            if col not in lib.columnas:
                continue
            actual = f.valores.get(col)
            igual = (_texto(actual) == valor) if isinstance(valor, str) else (
                _num(actual) is not None and abs(_num(actual) - valor) < 1e-9)
            if not igual:
                cambios.append((f.fila, col, valor))
    return cambios


def _xml_numero(ref: str, estilo: Optional[str], valor: float) -> str:
    s = f' s="{estilo}"' if estilo is not None else ""
    return f'<c r="{ref}"{s}><v>{valor!r}</v></c>'


def _respaldar(ruta: Path) -> Path:
    carpeta = ruta.parent / CARPETA_RESPALDOS
    carpeta.mkdir(exist_ok=True)
    destino = carpeta / f"{ruta.stem}_{datetime.now():%Y%m%d_%H%M%S}{ruta.suffix}"
    shutil.copy2(ruta, destino)
    for viejo in sorted(carpeta.glob(f"{ruta.stem}_*{ruta.suffix}"))[:-MAX_RESPALDOS]:
        viejo.unlink(missing_ok=True)
    return destino


def _escribir(ruta: Path, destino: Path, hoja: str, columnas: dict, cambios: list) -> int:
    """Copia `ruta` a `destino` con las celdas cambiadas. Devuelve cuántas escribió
    (una celda con fórmula nunca se pisa)."""
    from app.services.xlsm_xml_writer import _BatchSheet, resolve_bd_productos_sheet_path
    from app.utils.xlsx_package import build_package_with_replacements

    with zipfile.ZipFile(ruta) as zf:
        parte = resolve_bd_productos_sheet_path(zf, hoja)
        hoja_xml = zf.read(parte).decode("utf-8")
        libro_xml = zf.read("xl/workbook.xml").decode("utf-8")
    sheet = _BatchSheet(hoja_xml)
    escritas = 0
    for fila, col, valor in cambios:
        ref = f"{columnas[col]}{fila}"
        if not sheet.has_row(fila):
            continue
        actual = sheet.get_cell(fila, ref)
        if actual is not None and actual.formula is not None:
            continue
        estilo = actual.s if actual is not None else None
        xml = (worksheet_xml.build_value_cell_xml(ref, estilo, valor, force_text=True) if isinstance(valor, str)
               else _xml_numero(ref, estilo, valor))
        sheet.set_cell(fila, ref, xml)
        escritas += 1
    # Otras hojas pueden leer GNRL con fórmulas: que Excel recalcule al abrir.
    if "fullCalcOnLoad" not in libro_xml:
        libro_xml = (re.sub(r"<calcPr\b", '<calcPr fullCalcOnLoad="1"', libro_xml, count=1) if "<calcPr" in libro_xml
                     else libro_xml.replace("</workbook>", '<calcPr fullCalcOnLoad="1"/></workbook>'))
    build_package_with_replacements(ruta, destino, {parte: sheet.serialize().encode("utf-8"),
                                                     "xl/workbook.xml": libro_xml.encode("utf-8")})
    return escritas


def aplicar(settings: Settings) -> dict:
    """Pone nuestros datos en GNRL. Idempotente: sin diferencias, no escribe."""
    from app.services import foto_fuentes_service as ff

    cfg = _config(settings)
    ruta = cfg["source_excel"]
    _estado["intento"] = time.monotonic()
    if _abierto_en_excel(ruta):
        _estado.update(estado="ABIERTO", detalle="El Excel está abierto; se aplica al cerrarlo.")
        return estado()
    if not _estado.get("indexado"):  # medidas anteriores a la tabla `medidas_modelo`, una vez por proceso
        ff.indexar_medidas_existentes(settings)
        _estado["indexado"] = True
    firma = _firma(ruta)
    lib = _leer(ruta, *firma, cfg["sheet"], cfg["header_row"])
    cambios = calcular_cambios(lib, ff.medidas_por_modelo(settings), _descripciones_bd(settings))
    ahora = datetime.now().isoformat(timespec="seconds")
    if not cambios:
        _estado.update(estado="APLICADO", at=ahora, celdas=0, detalle=None, firma=firma)
        return estado()

    temporal = ruta.with_name(f".~gtg_{ruta.name}")
    try:
        escritas = _escribir(ruta, temporal, cfg["sheet"], lib.columnas, cambios)
        if escritas == 0:  # solo diferían celdas con fórmula: nada que escribir
            _estado.update(estado="APLICADO", at=ahora, celdas=0, detalle=None, firma=firma)
            return estado()
        # Verificación: el temporal se lee y trae lo escrito.
        comprobado = _leer.__wrapped__(temporal, 0, 0, cfg["sheet"], cfg["header_row"])
        pendientes = calcular_cambios(comprobado, ff.medidas_por_modelo(settings), _descripciones_bd(settings))
        if len(pendientes) > len(cambios) - escritas:
            raise RuntimeError("La verificación del Excel corregido no coincide.")
        if _firma(ruta) != firma or _abierto_en_excel(ruta):
            _estado.update(estado="ABIERTO", detalle="El Excel cambió o se abrió mientras se corregía; se reintenta.")
            return estado()
        _respaldar(ruta)
        try:
            os.replace(temporal, ruta)
        except PermissionError:
            _estado.update(estado="ABIERTO", detalle="El Excel está abierto; se aplica al cerrarlo.")
            return estado()
    finally:
        temporal.unlink(missing_ok=True)
    log.info("DESCARGA CONTENEDORES: %s celdas corregidas con nuestros datos", escritas)
    _estado.update(estado="APLICADO", at=ahora, celdas=escritas, detalle=None, firma=_firma(ruta))
    return estado()
