"""Excel DESCARGA CONTENEDORES de importaciones (2026-11-03).

Se IMPORTA desde la web (Control de packings, administrador): el sistema valida el
archivo, guarda su propia copia en `DATA_DIR/importaciones/` y apunta ahí
`packings.source_excel` del config del pipeline. Desde entonces TODO lo que lee
packings (lista de modelos del visor, Fichas TOGroup, tablero, esto) usa esa
copia: el archivo de importaciones nunca se vuelve a leer ni se escribe. Antes de
la primera importación sigue leyéndose el de siempre.

Para calidad:
- GNRL: lo que importaciones dice de cada modelo del packing (cantidad, cajas,
  medidas, pesos).
- Hojas de año ("2026", "2027"...): los contenedores del packing (llegada, DUA,
  descarga...). Fechas referenciales: las lleva importaciones.
- Cada importación registra qué cambió por packing (modelos que entran/salen,
  cantidades) en `importaciones_excel`.
- "GNRL corregido": Excel generado con nuestros datos encima (descripción de la
  base de productos, medidas y peso por unidad de calidad). Nunca toca XLSM ni ZK.
"""
from __future__ import annotations

import functools
import io
import json
import logging
import os
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import openpyxl
from openpyxl.utils import get_column_letter

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.utils.normalization import normalize_modelo

log = logging.getLogger("bd_mejorada")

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
    "marca": lambda k: k == "MARCA",  # operaciones_service: kilos por marca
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


def columna_new(encabezados, filas) -> Optional[int]:
    """La columna NEW (2026-12-19). Importaciones suele mandar el Excel con ese título vacío: entonces es la única
    columna sin título que casi solo dice NEW (hoy, 5689 de 5689 celdas). Si ninguna o más de una cumple, None:
    nunca se adivina. El archivo no se toca."""
    titulos = [str(h or "").strip().upper() for h in encabezados]
    if "NEW" in titulos:
        return titulos.index("NEW")
    candidatas = []
    for i in range(max(map(len, filas), default=0)):
        if i < len(titulos) and titulos[i]:
            continue
        textos = [t for f in filas if i < len(f) and f[i] is not None and (t := str(f[i]).strip().upper())]
        if textos and textos.count("NEW") >= 0.9 * len(textos):
            candidatas.append(i)
    return candidatas[0] if len(candidatas) == 1 else None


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
    encabezados = next(filas_iter, ()) or ()
    idx = _indices(encabezados, _GNRL)
    if "codigo" not in idx or "pck" not in idx:
        return [], {}
    crudas = list(filas_iter)
    if (nuevo := columna_new(encabezados, crudas)) is not None:
        idx["nuevo"] = nuevo  # operaciones_service: SKUs nuevos por packing
    filas = []
    for n, fila in enumerate(crudas, start=fila_encabezado + 1):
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
        # "26-108": el año va delante. La hoja "2026" trae también filas de 2023 a 2025 (2026-12-18: "25-22"
        # se leía como P2026-22 y mezclaba sus fechas y cajas con las del 2026). Sin año delante, el de la hoja.
        m = re.search(r"(?:(\d{2}|\d{4})\s*-\s*)?(\d+)\s*$", str(_celda(fila, idx["pack"]) or ""))
        if not m:
            continue
        prefijo = m.group(1)
        anio_fila = (f"20{prefijo}" if len(prefijo) == 2 else prefijo) if prefijo else anio
        datos = {k: (_fecha(v) if isinstance(v, (date, datetime)) else _num(v) if isinstance(v, (int, float)) else _texto(v))
                 for k, v in ((k, _celda(fila, i)) for k, i in idx.items() if k != "pack")}
        out.setdefault(f"P{anio_fila}-{int(m.group(2))}", []).append(datos)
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


def libro(settings: Settings) -> Libro:
    """El Excel vigente (la última importación o, antes de la primera, el de siempre)."""
    cfg = _config(settings)
    ruta = cfg["source_excel"]
    return _leer(ruta, *_firma(ruta), cfg["sheet"], cfg["header_row"])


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


# --- Importación ---------------------------------------------------------------

CARPETA = "importaciones"
MAX_COPIAS = 10
MAX_BYTES = 40 * 1024 * 1024


def _modelos_por_packing(lib: Libro) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for f in lib.filas:
        modelos = out.setdefault(f.packing_id, {})
        modelos[f.codigo] = modelos.get(f.codigo, 0) + (_num(f.valores.get("cant")) or 0)
    return out


def comparar(anterior: Optional[Libro], nuevo: Libro) -> dict[str, dict]:
    """Por packing: modelos que entran, salen y cuya cantidad cambió (vacío en la primera)."""
    if anterior is None:
        return {}
    antes, ahora = _modelos_por_packing(anterior), _modelos_por_packing(nuevo)
    cambios = {}
    for packing_id in sorted(set(antes) | set(ahora)):
        a, n = antes.get(packing_id, {}), ahora.get(packing_id, {})
        c = {"entran": sorted(set(n) - set(a)), "salen": sorted(set(a) - set(n)),
             "cantidad": sorted(m for m in set(a) & set(n) if a[m] != n[m])}
        if any(c.values()):
            cambios[packing_id] = c
    return cambios


def importar(settings: Settings, datos: bytes, usuario: str) -> dict:
    """Valida el Excel subido, guarda la copia del sistema y la deja vigente."""
    from app.services import foto_fuentes_service as ff
    from app.services import history_db
    from app.services import togroup_pipeline_service as pipeline

    if len(datos) > MAX_BYTES:
        raise ff.FotoFuenteError("El Excel es demasiado grande.")
    if not datos.startswith(b"PK"):
        raise ff.FotoFuenteError("No es un archivo Excel (.xlsx).")
    cfg = _config(settings)
    carpeta = settings.DATA_DIR / CARPETA
    carpeta.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now()
    destino = carpeta / f"DESCARGA_CONTENEDORES_{ahora:%Y%m%d_%H%M%S}.xlsx"
    subiendo = carpeta / f"subiendo_{ahora:%Y%m%d_%H%M%S}.xlsx"
    subiendo.write_bytes(datos)
    try:
        try:
            # Mismo lector que la lista de modelos del visor: si él no lo entiende, no se importa.
            pipeline._leer_filas_packing_cacheado.__wrapped__(
                subiendo, 0, 0, cfg["sheet"], cfg["header_row"], cfg["modelo_col"])
            nuevo = _leer.__wrapped__(subiendo, 0, 0, cfg["sheet"], cfg["header_row"])
        except (KeyError, ValueError, OSError, zipfile.BadZipFile) as exc:
            raise ff.FotoFuenteError(f"No se pudo leer el Excel ({exc.__class__.__name__}).") from None
        if not nuevo.filas:
            raise ff.FotoFuenteError(f"La hoja '{cfg['sheet']}' no trae filas con CODIGO y Nª PCK.")
        try:
            anterior = libro(settings)
        except (DomainError, OSError):
            anterior = None
        cambios = comparar(anterior, nuevo)
        os.replace(subiendo, destino)
    finally:
        subiendo.unlink(missing_ok=True)
    pipeline.actualizar_ruta_packing(settings, ruta=str(destino), usuario=usuario)
    for viejo in sorted(carpeta.glob("DESCARGA_CONTENEDORES_*.xlsx"))[:-MAX_COPIAS]:
        viejo.unlink(missing_ok=True)
    resumen = {"filas": len(nuevo.filas), "packings": len({f.packing_id for f in nuevo.filas}),
               "contenedores": len(nuevo.contenedores),
               # None: el Excel no trae la columna NEW (ni sin título).
               "nuevos": sum(str(f.valores["nuevo"] or "").strip().upper() == "NEW" for f in nuevo.filas)
               if "nuevo" in nuevo.columnas else None}
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute(
            "INSERT INTO importaciones_excel (archivo, importado_por, importado_at, resumen, cambios) VALUES (?, ?, ?, ?, ?)",
            (destino.name, usuario, ahora.isoformat(timespec="seconds"), json.dumps(resumen), json.dumps(cambios)),
        )
    log.info("DESCARGA CONTENEDORES importado por %s: %s", usuario, resumen)
    return ultima_importacion(settings)


def ultima_importacion(settings: Settings) -> Optional[dict]:
    from app.services import history_db

    with history_db.session(settings.META_DB_PATH) as conn:
        f = conn.execute("SELECT * FROM importaciones_excel ORDER BY id DESC LIMIT 1").fetchone()
    if f is None:
        return None
    return {"importado_por": f["importado_por"], "importado_at": f["importado_at"],
            **json.loads(f["resumen"]), "cambios": json.loads(f["cambios"])}


# --- GNRL corregido con nuestros datos -------------------------------------------

def _descripciones_bd(settings: Settings) -> dict[str, str]:
    """Modelo normalizado -> descripción de NUESTRA base de productos. Sin base, nada."""
    try:
        from app.services import excel_reader
        from app.utils.editable_columns import build_logical_to_header

        bd = excel_reader.get_bd_productos_cache(settings)
        h = build_logical_to_header(bd.column_map)
        return {k: d for k, pos in bd.index_modelo.items() if (d := _texto(bd.rows[pos].values.get(h["descripcion"])))}
    except Exception:  # noqa: BLE001 -- sin base disponible queda la descripción de importaciones
        log.warning("DESCARGA CONTENEDORES: base de productos no disponible para el GNRL corregido")
        return {}


def _lwh(texto: Optional[str]) -> tuple:
    try:
        largo, ancho, alto = (float(p) for p in re.split(r"\s*x\s*", texto or ""))
    except ValueError:
        return None, None, None
    return largo, ancho, alto


def gnrl_corregido(settings: Settings, packing_id: Optional[str] = None) -> bytes:
    """GNRL (todo o un packing) con la descripción de la base y lo medido por calidad
    encima de lo de importaciones. MEDIDO EN / POR: de dónde salió nuestra medida."""
    from app.services import foto_fuentes_service as ff

    medidas = ff.medidas_por_modelo(settings)
    descripciones = _descripciones_bd(settings)
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("GNRL")
    ws.append(["PACKING", "CODIGO", "SKU", "DESCRIPCION", "CANT IMP", "UNID", "LARGO (L)", "ANCHO (W)", "ALTO (H)",
               "CxC", "CTNS", "PESO XCTN", "PESO XUND/V", "MEDIDO EN", "MEDIDO POR"])
    for f in libro(settings).filas:
        if packing_id and f.packing_id != packing_id:
            continue
        v, m = f.valores, medidas.get(f.clave) or {}
        largo, ancho, alto = _lwh(m.get("medidas"))
        ws.append([
            f.packing_id, f.codigo, v.get("sku"), descripciones.get(f.clave) or _texto(v.get("descripcion")),
            v.get("cant"), v.get("unid"),
            largo if largo is not None else v.get("largo"), ancho if ancho is not None else v.get("ancho"),
            alto if alto is not None else v.get("alto"), v.get("cxc"), v.get("ctns"), v.get("peso_ctn"),
            m["peso_kg"] if m.get("peso_kg") is not None else v.get("peso_und"),
            m.get("origen"), m.get("registrado_por"),
        ])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
