"""Operaciones (2026-12-18): las descargas de contenedores, del Excel de importaciones al registro de operaciones.
Ver docs/OPERACIONES.md.

- De importaciones, solo lectura (`descarga_contenedores_service`): empresa, proveedor, contenedores, llegada al
  Callao, vencimiento de la sobre estadía, fecha de descarga prevista, cajas y kilos (hoja del año) y las líneas del
  packing (GNRL: cajas, kilos por caja, marca).
- De operaciones, en la base auxiliar (`descargas_operaciones`), nunca en un Excel: fecha programada y real, horas,
  pausas, personas, cuadrilla, cajas contadas y dañadas, precinto, equipo y observaciones. El reloj de la descarga
  usa la hora del servidor.
- De Calidad, solo lectura (`_fechas_calidad`): cuándo empezó a fotografiar los productos. No se fotografía lo que no
  se descargó, así que esa fecha corrige la de importaciones cuando es anterior (2026-12-19, caso P2026-125).
- Calidad de datos (`_alertas`): lo que no cuadra entre la hoja del año, GNRL y lo contado. Nunca corrige nada:
  solo lo señala para que se corrija en el Excel de importaciones.
"""
from __future__ import annotations

import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import descarga_contenedores_service as dc
from app.services import foto_fuentes_service as ff
from app.services import history_db

#: Referencia de carga manual por persona (RM 375-2008-TR): una caja más pesada pide dos personas o equipo.
CAJA_PESADA_KG = 25
#: Más kilos por contenedor que esto no entra en uno (ni de 40'): el dato está mal.
KG_MAX_CONTENEDOR = 30_000
CUADRILLAS = ("PROPIA", "EXTERNA")
EQUIPOS = ("MONTACARGAS", "TRANSPALETA", "MANUAL")
ACCIONES = ("iniciar", "pausar", "reanudar", "terminar")

_RE_ID = re.compile(r"^P(\d{4})-(\d{1,4})$")
_RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_CAMPOS = ("fecha_programada", "fecha_real", "hora_inicio", "hora_fin", "pausa_min", "personas", "cuadrilla",
           "cajas_contadas", "cajas_danadas", "precinto", "equipo", "observaciones")


class OperacionesError(DomainError):
    status_code = 400


class ConflictoError(DomainError):
    status_code = 409


def _ahora() -> datetime:
    return datetime.now().replace(microsecond=0)  # la PC servidora está en Lima: su hora es la de la descarga


def _validar_id(packing_id: str) -> str:
    if not _RE_ID.match(packing_id):
        raise OperacionesError("Packing no válido.")
    return packing_id


def _orden(packing_id: str) -> tuple[int, int]:
    m = _RE_ID.match(packing_id)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _es_fecha(v) -> bool:
    return isinstance(v, str) and bool(_RE_FECHA.match(v))


def _dias(desde: Optional[str], hasta: Optional[str]) -> Optional[int]:
    if not (_es_fecha(desde) and _es_fecha(hasta)):
        return None
    return (date.fromisoformat(hasta) - date.fromisoformat(desde)).days


# --- Lo de importaciones ----------------------------------------------------------------------------------------

def _importaciones(filas: list[dict]) -> dict:
    """Las filas de la hoja del año de UN packing (a veces dos: contenedores de 20' y 40'), en una."""
    suma = lambda k: sum(f.get(k) or 0 for f in filas if isinstance(f.get(k), (int, float)))  # noqa: E731
    fechas = lambda k: sorted(f[k] for f in filas if _es_fecha(f.get(k)))  # noqa: E731
    textos = lambda k: [f[k] for f in filas if f.get(k) is not None]  # noqa: E731
    llegada, vence, descarga, disponible = fechas("llegada_callao"), fechas("vencimiento"), fechas("fecha_descarga"), fechas("fecha_disponible")
    tipos = sorted({str(int(t)) if isinstance(t, float) else str(t) for t in textos("tipo_contenedor")})
    return {
        "emp": next(iter(textos("emp")), None), "proveedor": next(iter(textos("proveedor")), None),
        "contenedores": suma("contenedores") or None, "tipo_contenedor": "/".join(tipos) or None,
        "llegada_callao": llegada[0] if llegada else None, "fecha_disponible": disponible[-1] if disponible else None,
        "vencimiento": vence[0] if vence else None, "fecha_descarga": descarga[-1] if descarga else None,
        "almacen": "/".join(dict.fromkeys(str(int(a)) if isinstance(a, float) else str(a) for a in textos("almacen"))) or None,
        "cajas": suma("cajas") or None, "kilos": suma("kilos") or None,
        "_crudas": filas,
    }


def _es_nuevo(f) -> bool:
    return (dc._texto(f.valores.get("nuevo")) or "").upper() == "NEW"


def _gnrl(filas) -> dict[str, dict]:
    """Por packing, lo que suman sus líneas de GNRL (una sola pasada por las ~21 000 filas)."""
    out: dict[str, dict] = {}
    for f in filas:
        r = out.setdefault(f.packing_id, {"lineas": 0, "unidades": 0.0, "cajas": 0.0, "kilos": 0.0, "pesadas": 0.0,
                                          "caja_max": 0.0, "sin_peso": 0, "decimales": 0, "nuevos": None, "marcas": {}})
        cajas = dc._num(f.valores.get("ctns")) or 0
        peso = dc._num(f.valores.get("peso_ctn")) or 0
        kilos = cajas * peso
        r["lineas"] += 1
        if "nuevo" in f.valores:  # sin la columna NEW en el Excel no se sabe cuántos son: None, nunca 0
            r["nuevos"] = (r["nuevos"] or 0) + _es_nuevo(f)
        r["unidades"] += dc._num(f.valores.get("cant")) or 0
        r["cajas"] += cajas
        r["kilos"] += kilos
        r["sin_peso"] += not (cajas and peso)
        r["decimales"] += cajas != int(cajas)
        if peso > CAJA_PESADA_KG:
            r["pesadas"] += cajas
        r["caja_max"] = max(r["caja_max"], peso if cajas else 0)
        marca = dc._texto(f.valores.get("marca")) or "S/M"
        r["marcas"][marca] = r["marcas"].get(marca, 0) + kilos
    for r in out.values():
        r.update(unidades=round(r["unidades"]), cajas=round(r["cajas"], 2), kilos=round(r["kilos"], 1),
                 pesadas=round(r["pesadas"]), caja_max=round(r["caja_max"], 1),
                 marcas={m: round(k, 1) for m, k in sorted(r["marcas"].items(), key=lambda x: -x[1]) if k})
    return out


# --- Lo de Calidad ----------------------------------------------------------------------------------------------

#: Calidad solo se mira en los packings con descarga prevista desde hace estos días (o sin fecha): los anteriores ya
#: pasaron y leer todas sus carpetas de la red crece sin fin.
DIAS_CALIDAD = 30
#: Fechas ya encontradas: no cambian, no se vuelven a leer de la red.
_CALIDAD: dict[Path, str] = {}


def _fecha_calidad(fechas: list[str], modelos: int) -> Optional[str]:
    """El día en que Calidad ya tenía fotos de 1 de cada 10 modelos: una foto suelta o de prueba no descarga un packing."""
    minimo = max(1, math.ceil(modelos * 0.1))
    return sorted(fechas)[minimo - 1] if len(fechas) >= minimo else None


def _leer_calidad(carpeta: Path, modelos: int) -> Optional[str]:
    """Cuándo se creó la carpeta de fotos del producto (ALLI) de cada modelo. La del modelo sola no sirve: se crea
    con solo abrirlo (el P2026-97 se abrió 26 días antes de llegar)."""
    if carpeta not in _CALIDAD:
        fechas = []
        try:
            with os.scandir(carpeta) as entradas:
                for e in entradas:
                    try:
                        fechas.append(datetime.fromtimestamp(os.stat(os.path.join(e.path, "ALLI")).st_ctime).date().isoformat())
                    except OSError:
                        continue  # abierto y todavía sin fotos del producto
        except OSError:
            return None
        fecha = _fecha_calidad(fechas, modelos)
        if fecha is None:
            return None
        _CALIDAD[carpeta] = fecha
    return _CALIDAD[carpeta]


def _fechas_calidad(settings: Settings, lib, hoy: str) -> dict[str, str]:
    """{packing: fecha en que Calidad lo fotografió}. Sale de lo último leído de la red (`ff._red`); con la red caída,
    el tablero sigue con lo de importaciones."""
    base = settings.BIGDATA_DIR / "PACKING"

    def leer() -> dict[str, str]:
        desde = (date.fromisoformat(hoy) - timedelta(days=DIAS_CALIDAD)).isoformat()
        modelos: dict[str, set] = {}
        for f in lib.filas:
            modelos.setdefault(f.packing_id, set()).add(f.codigo)
        try:
            carpetas = [n for n in os.listdir(base) if n in lib.contenedores
                        and (_importaciones(lib.contenedores[n])["fecha_descarga"] or hoy) >= desde]
        except OSError:
            return {}
        with ThreadPoolExecutor(8, thread_name_prefix="operaciones-red") as hilos:
            fechas = hilos.map(lambda n: _leer_calidad(base / n, len(modelos.get(n, ()))), carpetas)
            return {n: f for n, f in zip(carpetas, fechas) if f}

    return ff._red(ff._clave_red("operaciones", base), leer)


# --- Lo que se calcula ------------------------------------------------------------------------------------------

def _minutos(hora: str) -> int:
    h, m = hora.split(":")
    return int(h) * 60 + int(m)


def _horas_efectivas(reg: dict) -> Optional[float]:
    """Fin menos inicio (pasada la medianoche, como el MOD del Excel) menos las pausas."""
    if not (reg.get("hora_inicio") and reg.get("hora_fin")):
        return None
    minutos = (_minutos(reg["hora_fin"]) - _minutos(reg["hora_inicio"])) % (24 * 60) - (reg.get("pausa_min") or 0)
    return minutos / 60 if minutos > 0 else None


def _estado(reg: Optional[dict], programada: Optional[str], imp: Optional[dict], calidad: Optional[str], hoy: str) -> dict:
    """PENDIENTE, EN_CURSO, DESCARGADO (lo registró operaciones) o SIN_REGISTRO (ya pasó la fecha prevista o Calidad ya
    lo fotografió, y operaciones no lo registró). Reprogramarlo para hoy o después lo devuelve a PENDIENTE. Puntualidad
    solo frente a la fecha que programó operaciones: la de importaciones se corrige después de descargar."""
    reg, imp = reg or {}, imp or {}
    vence, real = imp.get("vencimiento"), reg.get("fecha_real")
    if real and reg.get("hora_inicio") and not reg.get("hora_fin"):
        estado = "EN_CURSO"
    elif real:
        estado = "DESCARGADO"
    else:
        pasada = programada if _es_fecha(programada) and programada < hoy else None
        real = min(filter(None, (pasada, calidad)), default=None)
        estado = "SIN_REGISTRO" if real else "PENDIENTE"
    hecho = estado in ("DESCARGADO", "SIN_REGISTRO")
    dif = _dias(reg.get("fecha_programada"), real) if estado == "DESCARGADO" else None
    return {"estado": estado, "fecha_descarga": real if estado != "PENDIENTE" else None, "dias_vs_programada": dif,
            "puntualidad": None if dif is None else "ANTES" if dif < 0 else "A_TIEMPO" if dif == 0 else "TARDE",
            "margen_vencimiento": None if hecho else _dias(hoy, vence),
            "sobre_estadia": bool(_es_fecha(vence) and (real if hecho else hoy) > vence)}


def _alertas(imp: Optional[dict], g: Optional[dict], reg: Optional[dict], calidad: Optional[str] = None) -> list[dict]:
    """Calidad de datos de UN packing. `nivel`: error (no cuadra) o aviso (revisar)."""
    out: list[dict] = []
    add = lambda codigo, nivel, texto: out.append({"codigo": codigo, "nivel": nivel, "texto": texto})  # noqa: E731
    if imp and g:
        if imp["cajas"] is not None and abs(imp["cajas"] - g["cajas"]) >= 0.5:
            add("CAJAS_NO_CUADRAN", "error", f"Cajas: la hoja del año dice {imp['cajas']:,.0f} y GNRL suma {g['cajas']:,.0f}.")
        if imp["kilos"] and g["kilos"] and abs(imp["kilos"] - g["kilos"]) > 0.1 * max(imp["kilos"], g["kilos"]):
            add("KILOS_NO_CUADRAN", "error", f"Kilos: la hoja del año dice {imp['kilos']:,.0f} y GNRL suma {g['kilos']:,.0f}.")
    prevista, real = (imp or {}).get("fecha_descarga"), (reg or {}).get("fecha_real")
    if prevista and (real or calidad) and prevista > (real or calidad):
        dia = lambda f: f"{f[8:]}/{f[5:7]}"  # noqa: E731
        add("FECHA_ATRASADA", "error", f"El Excel de importaciones que tiene GTG dice {dia(prevista)}, pero " + (
            f"operaciones la registró el {dia(real)}." if real else f"Calidad ya fotografió los productos el {dia(calidad)}."))
    contenedores = (imp or {}).get("contenedores")
    for fuente, kilos in (("GNRL", (g or {}).get("kilos")), ("la hoja del año", (imp or {}).get("kilos"))):
        if contenedores and kilos and kilos / contenedores > KG_MAX_CONTENEDOR:
            add("KILOS_IMPOSIBLES", "error",
                f"{fuente}: {kilos:,.0f} kg en {contenedores:.0f} contenedor(es) no entran (más de {KG_MAX_CONTENEDOR:,} kg c/u).")
    if g:
        if g["decimales"]:
            add("CAJAS_DECIMALES", "error", f"{g['decimales']} línea(s) de GNRL con cajas con decimales.")
        if g["sin_peso"]:
            add("SIN_PESO", "aviso", f"{g['sin_peso']} línea(s) de GNRL sin cajas o sin peso por caja (normal en repuestos).")
    if imp:
        if imp["cajas"] and imp["cajas"] != int(imp["cajas"]):
            add("CAJAS_DECIMALES", "error", f"La hoja del año tiene {imp['cajas']:,.2f} cajas (con decimales).")
        crudas = imp["_crudas"]
        if any(isinstance(f.get("almacen"), float) for f in crudas):
            add("ALMACEN_NUMERICO", "aviso", "El almacén es un número, no un código (ATE, ATEC, CG…).")
        texto = sorted({f[k] for f in crudas for k in ("llegada_callao", "fecha_disponible", "vencimiento", "fecha_descarga")
                        if f.get(k) is not None and not _es_fecha(f.get(k))})
        if texto:
            add("FECHA_TEXTO", "aviso", f"Fecha escrita como texto: «{', '.join(map(str, texto))[:60]}».")
        if not g and imp["cajas"]:
            add("SIN_GNRL", "error", "Está en la hoja del año pero no tiene líneas en GNRL.")
    if reg and reg.get("cajas_contadas") is not None and imp and imp["cajas"]:
        dif = reg["cajas_contadas"] - imp["cajas"]
        if abs(dif) >= 0.5:
            add("CONTEO_DIFERENTE", "error", f"Operaciones contó {reg['cajas_contadas']:,} cajas; importaciones dice {imp['cajas']:,.0f} ({dif:+,.0f}).")
    return out


def _fila(packing_id: str, imp: Optional[dict], g: Optional[dict], reg: Optional[dict], calidad: Optional[str], hoy: str) -> dict:
    programada = (reg or {}).get("fecha_programada") or (imp or {}).get("fecha_descarga")
    horas = _horas_efectivas(reg or {})
    cajas = (reg or {}).get("cajas_contadas") or (imp or {}).get("cajas") or (g or {}).get("cajas")
    kilos, contenedores = (g or {}).get("kilos"), (imp or {}).get("contenedores")
    if not kilos or (contenedores and kilos / contenedores > KG_MAX_CONTENEDOR):  # P2026-97: GNRL suma 253 t
        kilos = (imp or {}).get("kilos")
    unidades = (g or {}).get("unidades")
    personas = (reg or {}).get("personas")
    prod = None
    if horas and cajas:
        por = lambda n, divisor, dec=0: round(n / divisor, dec) if n and divisor else None  # noqa: E731
        hp = horas * personas if personas else None
        prod = {"horas": round(horas, 4), "cajas_hora": por(cajas, horas, 1), "unidades_hora": por(unidades, horas),
                "kilos_hora": por(kilos, horas), "cajas_persona_hora": por(cajas, hp, 1),
                "unidades_persona_hora": por(unidades, hp), "kilos_persona_hora": por(kilos, hp)}
    sin_crudas = {k: v for k, v in (imp or {}).items() if k != "_crudas"} if imp else None
    return {
        "packing_id": packing_id, "importaciones": sin_crudas, "gnrl": g, "registro": reg, "kilos": kilos,
        "fecha_programada": programada, "programada_de_importaciones": not (reg or {}).get("fecha_programada") and bool(programada),
        "fecha_calidad": calidad, "productividad": prod, "alertas": _alertas(imp, g, reg, calidad),
        **_estado(reg, programada, imp, calidad, hoy),
    }


def _registros(settings: Settings) -> dict[str, dict]:
    with history_db.session(settings.META_DB_PATH) as conn:
        return {f["packing_id"]: dict(f) for f in conn.execute("SELECT * FROM descargas_operaciones")}


def _ids(lib, regs: dict[str, dict]) -> set[str]:
    """Los del Excel de importaciones y los que agregó operaciones. Uno que operaciones quitó (todo vacío) no cuenta."""
    return {*lib.contenedores, *(i for i, r in regs.items() if any(r[c] for c in _CAMPOS))}


def _fecha_excel(settings: Settings) -> str:
    """De cuándo es el Excel de importaciones que GTG está leyendo (se suba con el botón o se reemplace el archivo)."""
    return datetime.fromtimestamp(Path(dc._config(settings)["source_excel"]).stat().st_mtime).date().isoformat()


def _contenido(lineas) -> list[dict]:
    """Las líneas del packing en GNRL, de la que más pesa a la que menos."""
    out = []
    for f in lineas:
        cajas, peso = dc._num(f.valores.get("ctns")) or 0, dc._num(f.valores.get("peso_ctn")) or 0
        out.append({"codigo": f.codigo, "descripcion": dc._texto(f.valores.get("descripcion")),
                    "marca": dc._texto(f.valores.get("marca")), "nuevo": _es_nuevo(f),
                    "unidades": round(dc._num(f.valores.get("cant")) or 0), "cajas": round(cajas, 2),
                    "kg_caja": round(peso, 1), "kilos": round(cajas * peso, 1)})
    return sorted(out, key=lambda x: -x["kilos"])


def tablero(settings: Settings, anio: Optional[int] = None) -> dict:
    """Todos los packings de un año (por omisión el actual), del más nuevo al más viejo. `otros`: los de otros años que
    siguen en la agenda (por descargar o de los últimos 30 días); sin ellos, el 1 de enero desaparecían de la lista."""
    lib = dc.libro(settings)
    ahora = _ahora()
    hoy = ahora.date().isoformat()
    anio = anio or ahora.year
    regs = _registros(settings)
    gnrl = _gnrl(lib.filas)
    calidad = _fechas_calidad(settings, lib, hoy)
    todos = _ids(lib, regs)
    anios = sorted({_orden(i)[0] for i in todos if _orden(i)[0]}, reverse=True)
    hace30 = (ahora.date() - timedelta(days=30)).isoformat()
    en_agenda = lambda f: f["estado"] in ("PENDIENTE", "EN_CURSO") or (f["fecha_descarga"] or "") >= hace30  # noqa: E731
    ids = [i for i in todos if _orden(i)[0] in (anio, ahora.year - 1, ahora.year, ahora.year + 1)]
    filas = [_fila(i, _importaciones(lib.contenedores[i]) if i in lib.contenedores else None, gnrl.get(i), regs.get(i),
                   calidad.get(i), hoy)
             for i in sorted(ids, key=_orden, reverse=True)]
    return {"anio": anio, "anios": anios, "hoy": hoy, "ahora": ahora.isoformat(), "caja_pesada_kg": CAJA_PESADA_KG,
            "excel_de": _fecha_excel(settings), "packings": [f for f in filas if _orden(f["packing_id"])[0] == anio],
            "otros": [f for f in filas if _orden(f["packing_id"])[0] != anio and en_agenda(f)]}


def fechas_descarga(settings: Settings) -> dict[str, dict]:
    """Para Control Packing: de cada packing, cuándo se descargó (o para cuándo se espera), con la misma regla que el
    tablero de operaciones. `confirmada`: lo registró operaciones o Calidad ya lo fotografió; si no, solo se sabe que
    pasó la fecha prevista."""
    lib, regs, hoy = dc.libro(settings), _registros(settings), _ahora().date().isoformat()
    calidad = _fechas_calidad(settings, lib, hoy)
    out = {}
    for i in _ids(lib, regs):
        imp = _importaciones(lib.contenedores[i]) if i in lib.contenedores else None
        reg = regs.get(i)
        prevista = (reg or {}).get("fecha_programada") or (imp or {}).get("fecha_descarga")
        e = _estado(reg, prevista, imp, calidad.get(i), hoy)
        out[i] = {"fecha": e["fecha_descarga"], "prevista": prevista if e["estado"] == "PENDIENTE" else None,
                  "confirmada": e["estado"] != "SIN_REGISTRO" or i in calidad}
    return out


def detalle(settings: Settings, packing_id: str) -> dict:
    """Un packing con sus cajas más pesadas (para planear personas y equipo)."""
    _validar_id(packing_id)
    lib = dc.libro(settings)
    lineas = [f for f in lib.filas if f.packing_id == packing_id]
    reg = _registros(settings).get(packing_id)
    if not lineas and packing_id not in lib.contenedores and not reg:
        raise OperacionesError(f"El packing {packing_id} no está en el Excel de importaciones.")
    ahora = _ahora()
    imp = _importaciones(lib.contenedores[packing_id]) if packing_id in lib.contenedores else None
    pesadas = []
    for f in lineas:
        cajas, peso = dc._num(f.valores.get("ctns")) or 0, dc._num(f.valores.get("peso_ctn")) or 0
        if cajas and peso > CAJA_PESADA_KG:
            pesadas.append({"codigo": f.codigo, "descripcion": dc._texto(f.valores.get("descripcion")),
                            "cajas": round(cajas, 2), "kg_caja": round(peso, 1)})
    pesadas.sort(key=lambda p: -p["kg_caja"])
    hoy = ahora.date().isoformat()
    return {**_fila(packing_id, imp, _gnrl(lineas).get(packing_id), reg, _fechas_calidad(settings, lib, hoy).get(packing_id), hoy),
            "ahora": ahora.isoformat(), "caja_pesada_kg": CAJA_PESADA_KG, "pesadas": pesadas[:12],
            "total_pesadas": len(pesadas), "contenido": _contenido(lineas)}


# --- Lo que escribe operaciones (solo la base auxiliar) ---------------------------------------------------------

def _limpiar(datos: dict) -> dict:
    """Valida cada campo; vacío = None. Nunca inventa un valor."""
    out = {}
    for k in _CAMPOS:
        v = datos.get(k)
        if isinstance(v, str):
            v = v.strip() or None
        if v is None:
            out[k] = 0 if k == "pausa_min" else None
            continue
        if k.startswith("fecha_") and not _es_fecha(v):
            raise OperacionesError("Fecha no válida (AAAA-MM-DD).")
        if k.startswith("hora_") and not _RE_HORA.match(v):
            raise OperacionesError("Hora no válida (HH:MM).")
        if k in ("pausa_min", "personas", "cajas_contadas", "cajas_danadas"):
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 999_999:
                raise OperacionesError("Las cantidades son números enteros, de 0 en adelante.")
        if k == "personas" and v == 0:
            v = None
        if k == "cuadrilla" and v not in CUADRILLAS:
            raise OperacionesError("Cuadrilla: PROPIA o EXTERNA.")
        if k == "equipo":
            partes = [p for p in str(v).split(",") if p]
            if any(p not in EQUIPOS for p in partes):
                raise OperacionesError("Equipo: montacargas, transpaleta o manual.")
            v = ",".join(p for p in EQUIPOS if p in partes) or None
        if k in ("precinto", "observaciones"):
            v = str(v)[: 60 if k == "precinto" else 1500]
        out[k] = v
    if out["fecha_real"] and out["fecha_real"] > _ahora().date().isoformat():
        raise OperacionesError("La fecha real no puede ser futura.")
    if out["hora_fin"] and not out["hora_inicio"]:
        raise OperacionesError("Falta la hora de inicio.")
    if out["cajas_danadas"] and out["cajas_contadas"] is not None and out["cajas_danadas"] > out["cajas_contadas"]:
        raise OperacionesError("Hay más cajas dañadas que contadas.")
    return out


def _escribir(conn, packing_id: str, valores: dict, usuario: str, base: Optional[str], cuando: Optional[str] = None) -> dict:
    actual = conn.execute("SELECT * FROM descargas_operaciones WHERE packing_id = ?", (packing_id,)).fetchone()
    if base is not None and (actual["actualizado_at"] if actual else "") != base:
        raise ConflictoError(f"{actual['actualizado_por'] if actual else 'Alguien'} cambió esta descarga mientras la "
                             "editabas. Se recargó lo último; revisa y vuelve a guardar.")
    fila = {**(dict(actual) if actual else {}), **valores, "packing_id": packing_id,
            "actualizado_por": usuario, "actualizado_at": cuando or _ahora().isoformat()}
    columnas = [c for c in fila if c in (*_CAMPOS, "pausa_desde", "packing_id", "actualizado_por", "actualizado_at")]
    conn.execute(
        f"INSERT INTO descargas_operaciones ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))}) "
        f"ON CONFLICT(packing_id) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in columnas if c != 'packing_id')}",
        [fila[c] for c in columnas],
    )
    return {c: fila.get(c) for c in columnas}


def guardar(settings: Settings, packing_id: str, datos: dict, usuario: str, base: Optional[str] = None) -> dict:
    """Lo que operaciones escribió en el formulario (todo junto). `base`: el `actualizado_at` que vio al abrir."""
    _validar_id(packing_id)
    valores = _limpiar(datos)
    if valores["hora_fin"] or not valores["hora_inicio"]:
        valores["pausa_desde"] = None  # terminada o sin empezar: no queda una pausa abierta
    with history_db.session(settings.META_DB_PATH) as conn:
        return _escribir(conn, packing_id, valores, usuario, base)


def _cambios_reloj(reg: dict, accion: str, ahora: datetime) -> dict:
    """Lo que cambia en el registro al empezar, pausar, seguir o terminar a esa hora."""
    if accion not in ACCIONES:
        raise OperacionesError("Acción no válida.")
    en_curso = bool(reg.get("hora_inicio") and not reg.get("hora_fin"))
    pausa = reg.get("pausa_desde")
    cerrar_pausa = lambda: (reg.get("pausa_min") or 0) + max(0, round((ahora - datetime.fromisoformat(pausa)).total_seconds() / 60))  # noqa: E731
    if accion == "iniciar":
        if en_curso:
            raise OperacionesError("La descarga ya empezó.")
        if reg.get("hora_fin"):
            raise OperacionesError("Esta descarga ya terminó; corrige las horas en el formulario.")
        return {"fecha_real": ahora.date().isoformat(), "hora_inicio": ahora.strftime("%H:%M"),
                "hora_fin": None, "pausa_min": 0, "pausa_desde": None}
    if not en_curso:
        raise OperacionesError("La descarga no está en curso.")
    if accion == "pausar":
        if pausa:
            raise OperacionesError("Ya está en pausa.")
        return {"pausa_desde": ahora.isoformat()}
    if accion == "reanudar":
        if not pausa:
            raise OperacionesError("No está en pausa.")
        return {"pausa_min": cerrar_pausa(), "pausa_desde": None}
    return {"hora_fin": ahora.strftime("%H:%M"), "pausa_desde": None, **({"pausa_min": cerrar_pausa()} if pausa else {})}


def reloj(settings: Settings, packing_id: str, accion: str, usuario: str) -> dict:
    """Iniciar / pausar / reanudar / terminar la descarga con la hora del servidor (pantalla del celular)."""
    _validar_id(packing_id)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute("SELECT * FROM descargas_operaciones WHERE packing_id = ?", (packing_id,)).fetchone()
        return _escribir(conn, packing_id, _cambios_reloj(dict(fila) if fila else {}, accion, _ahora()), usuario, None)


def aplicar_envio(settings: Settings, envio_id: int, envio: dict, usuario: str, enviado: datetime) -> None:
    """Lo que operaciones registró con la PC apagada (`supabase_buzon`): un toque del reloj (`accion`) o los campos que
    cambió (`campos`) con lo que veía en ellos (`antes`). Vale la hora del envío, no la de ahora.

    Un campo que otra persona cambió mientras tanto no se pisa: `ConflictoError`. El envío queda anotado en la MISMA
    transacción que el cambio: si después falla borrarlo de internet, no se aplica dos veces."""
    packing_id = _validar_id(str(envio.get("packing_id") or ""))
    with history_db.session(settings.META_DB_PATH) as conn:
        if conn.execute("SELECT 1 FROM buzon_aplicados WHERE envio_id = ?", (envio_id,)).fetchone():
            return
        fila = conn.execute("SELECT * FROM descargas_operaciones WHERE packing_id = ?", (packing_id,)).fetchone()
        reg = dict(fila) if fila else {}
        if envio.get("accion"):
            cambios = _cambios_reloj(reg, str(envio["accion"]), enviado)
        else:
            campos, antes = envio.get("campos"), envio.get("antes")
            if not isinstance(campos, dict) or not isinstance(antes, dict) or not campos or set(campos) - set(_CAMPOS):
                raise OperacionesError("Solicitud incompleta.")
            cambios = _limpiar({**{c: reg.get(c) for c in _CAMPOS}, **campos})
            vacio = lambda c, v: (v or 0) if c == "pausa_min" else (None if v == "" else v)  # noqa: E731
            pisados = [c for c in campos if vacio(c, reg.get(c)) not in (vacio(c, antes.get(c)), cambios[c])]
            if pisados:
                raise ConflictoError(f"{reg.get('actualizado_por') or 'Otra persona'} cambió en la PC lo mismo que tú "
                                     f"({', '.join(c.replace('_', ' ') for c in pisados)}); no se pisó.")
            if cambios["hora_fin"] or not cambios["hora_inicio"]:
                cambios["pausa_desde"] = None
        _escribir(conn, packing_id, cambios, usuario, None, enviado.isoformat(timespec="microseconds"))
        conn.execute("INSERT INTO buzon_aplicados (envio_id, aplicado_at) VALUES (?, ?)", (envio_id, _ahora().isoformat()))
