"""Almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md).

Reemplaza los Excel 2026_INVENTARIO_ALMACEN_DE_REPUESTOS e I_O_ALDIA. Todo vive
en la base auxiliar; nunca toca el XLSM ni el ZK (el ZK solo se LEE para mostrar
modelo y estado de cada SKU).

Reglas (sección 2 del plan):
- El stock no se guarda: saldo = suma del kardex (`repuesto_movimientos`).
- El kardex es inmutable (triggers en la base): un error se corrige con una
  ANULACION o un AJUSTE, a la vista, con usuario, fecha y motivo.
- El código de un repuesto se congela al crearlo (trigger).
- Nunca stock negativo, y nunca más de lo disponible (saldo − reservado por
  solicitudes aprobadas sin entregar). Se comprueba DESPUÉS de escribir, dentro
  de la misma transacción: la escritura toma el candado de la base, así dos
  salidas simultáneas nunca leen el mismo saldo; si no alcanza, se revierte.
- Toda salida lleva referencia (TK / OT / PR o NOTA) y un motivo de la lista.

Quién: cualquier rol consulta y pide; registrar movimientos y atender
solicitudes exige el permiso funcional ALMACEN_REPUESTOS (JSERNA).
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional, Sequence

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, DomainError
from app.services import (
    chat_adjuntos_service as adj, chat_mensajes_service as cm, history_db, mis_avisos_service, notification_service, permisos_service, zk_consulta_service,
)
from app.utils.normalization import normalize_sku

logger = logging.getLogger(__name__)

PERMISO = "ALMACEN_REPUESTOS"

#: Catálogos cerrados (decisiones por defecto de la sección 9 del plan; cambiar aquí).
MOTIVOS_SALIDA = (
    "GARANTIA", "REPARACION DE PRODUCTO", "SERVICIO TECNICO", "ASESORIA TECNICA", "CONSUMO TALLER",
    "PROFORMA", "VENTA", "VENTA NACIONAL", "INTERNO", "MALOGRADOS", "NC POR DEVOLUCION", "PRODUCTO DE TIENDA",
)
MOTIVOS_INGRESO = ("COMPRA", "IMPORTACION", "DEVOLUCION DE CLIENTE", "TRASLADO", "OTRO")
UNIDADES = ("UND", "PAR", "SET", "JGO", "MT", "KG", "LT")
#: Referencia por área: TK/OT según quién llena cada uno; NOTA siempre, para quien no tiene ninguno.
REFERENCIAS_POR_AREA: dict[str, tuple[str, ...]] = {
    "POST VENTA": ("TK", "OT", "PR", "NOTA"),
    "SERVICIO TECNICO": ("OT", "NOTA"),
    "CALIDAD": ("TK", "OT", "NOTA"),
    "OTRA AREA": ("PR", "NOTA"),
}
REF_TIPOS = ("TK", "OT", "PR", "NOTA")
ESTADOS = ("ENVIADA", "APROBADA", "RECHAZADA", "ENTREGADA", "CANCELADA")
_ABIERTAS = ("ENVIADA", "APROBADA")

_MAX_TEXTO = 1000
#: Roles que alcanzan el almacén (y `deps.ROLES_TODOS`): solo a ellos se los puede mencionar.
ROLES_CON_ALMACEN = ("ADMINISTRADOR", "CONTROL_CALIDAD", "SOLICITANTE", "GARANTIAS")
_MENCION = re.compile(r"@([A-Za-z0-9_.\-]{2,40})")  # mismo patrón que los casos
_MAX_LINEAS = 30


class AlmacenError(DomainError):
    codigo = "ALMACEN_DATO_INVALIDO"
    status_code = 400


class AlmacenNoEncontradoError(DomainError):
    codigo = "ALMACEN_NO_ENCONTRADO"
    status_code = 404


class AlmacenConflictoError(DomainError):
    """El estado cambió entre tanto (otra persona la atendió) o el stock no alcanza."""
    codigo = "ALMACEN_CONFLICTO"
    status_code = 409


@dataclass
class Avisos:
    """Push pendientes: se mandan DESPUÉS de confirmar la transacción (BackgroundTasks),
    nunca con la base bloqueada (incidente 2026-10-21)."""
    push: list[tuple[str, str, str, str, dict]] = field(default_factory=list)

    def enviar_push(self, settings: Settings) -> None:
        for aviso in self.push:
            notification_service.push_a_usuario(settings, *aviso)


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hoy() -> str:
    return date.today().isoformat()


def _texto(valor: Any, campo: str, *, obligatorio: bool = False, maximo: int = 200) -> Optional[str]:
    texto = re.sub(r"\s+", " ", str(valor)).strip() if valor is not None else ""
    if not texto:
        if obligatorio:
            raise AlmacenError(f"Falta {campo}.")
        return None
    if len(texto) > maximo:
        raise AlmacenError(f"{campo.capitalize()} no puede pasar de {maximo} caracteres.")
    return texto


def _cantidad(valor: Any) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
        raise AlmacenError("La cantidad debe ser un número entero mayor que 0.")
    return valor


def _fecha(valor: Optional[str]) -> str:
    if not valor:
        return _hoy()
    try:
        fecha = date.fromisoformat(str(valor))
    except ValueError as exc:
        raise AlmacenError("Fecha no válida (formato AAAA-MM-DD).") from exc
    if fecha > date.today():
        raise AlmacenError("La fecha no puede ser futura.")
    return fecha.isoformat()


def _de_lista(valor: Any, opciones: tuple[str, ...], campo: str) -> str:
    texto = (_texto(valor, campo, obligatorio=True) or "").upper()
    if texto not in opciones:
        raise AlmacenError(f"{campo.capitalize()} no válido. Opciones: {', '.join(opciones)}.")
    return texto


def referencia(ref_tipo: Any, ref_numero: Any, nota: Any, *, permitidos: tuple[str, ...] = REF_TIPOS
               ) -> tuple[str, Optional[str], Optional[str]]:
    """(ref_tipo, ref_numero normalizado "TK6123", nota). Con NOTA la nota es obligatoria;
    con TK/OT/PR el número (3 a 6 dígitos, se acepta "tk 6123" o "6123")."""
    tipo = _de_lista(ref_tipo, permitidos, "tipo de referencia")
    nota = _texto(nota, "la nota", maximo=_MAX_TEXTO)
    if tipo == "NOTA":
        if not nota or len(nota) < 5:
            raise AlmacenError("Sin TK ni OT, escribe una nota que explique para qué es el repuesto.")
        return tipo, None, nota
    digitos = re.sub(rf"^\s*{tipo}\s*", "", str(ref_numero or ""), flags=re.IGNORECASE).strip()
    if not re.fullmatch(r"\d{3,6}", digitos):
        raise AlmacenError(f"Número de {tipo} no válido: escribe solo el número (ej. {tipo}6123).")
    return tipo, f"{tipo}{int(digitos)}", nota


# --- permisos -------------------------------------------------------------------

def es_almacen(conn: sqlite3.Connection, user: dict) -> bool:
    return permisos_service.tiene(conn, user["username"], PERMISO)


def _exigir_almacen(conn: sqlite3.Connection, user: dict) -> None:
    if not es_almacen(conn, user):
        raise AuthorizationError("Solo el encargado del almacén de repuestos puede hacer esto.")


def mencionables(conn: sqlite3.Connection) -> list[str]:
    """Usuarios activos con almacén: los únicos que un @ del chat alcanza (y los que sugiere la interfaz)."""
    return [f["username"] for f in conn.execute(
        f"SELECT username FROM users WHERE active = 1 AND role IN ({','.join('?' * len(ROLES_CON_ALMACEN))}) "
        "ORDER BY username", ROLES_CON_ALMACEN,
    )]


def encargados(conn: sqlite3.Connection) -> list[str]:
    return [f["username"] for f in conn.execute(
        "SELECT username FROM permisos_funcionales WHERE permiso = ? ORDER BY username", (PERMISO,),
    )]


# --- consulta -------------------------------------------------------------------

def _zk(settings: Settings) -> tuple[dict, dict]:
    """(filas por SKU, filas por CODIGO) de TOTAL_ZK. A mejor esfuerzo: con el ZK caído la
    consulta sigue funcionando, solo sin modelo ni familia."""
    try:
        cache = zk_consulta_service.get_consulta_cache(settings)
        return cache.filas_por_sku_total_zk, cache.filas_por_codigo_total_zk
    except Exception as exc:  # noqa: BLE001 -- ZK caído no rompe el almacén
        logger.warning("Almacén: ZK no disponible para modelos (%s)", type(exc).__name__)
        return {}, {}


def _zk_de(por_sku: dict, sku: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    filas = por_sku.get(normalize_sku(sku).normalized) if sku else None
    if not filas:
        return None, None
    codigos = {str(f.valores.get("CODIGO") or "").strip() for f in filas}
    modelo = codigos.pop() if len(codigos) == 1 else " / ".join(sorted(codigos))
    return modelo or None, (str(filas[0].valores.get("ESTADO") or "").strip() or None)


# Palabra con al menos un dígito ("ZJ4120", "BGS-0700"): candidata a modelo del ZK.
_MODELO_EN_TEXTO = re.compile(r"[A-Z0-9][A-Z0-9-]*\d[A-Z0-9-]*")


def _clasificacion(zk: tuple[dict, dict], sku: Optional[str], descripcion: str) -> dict:
    """Familia, subfamilia y marca para el buscador. Con SKU: su fila del ZK. Sin SKU: el
    modelo del ZK que nombra la descripción («P/ ZJ4120»), solo por coincidencia exacta y
    solo si todo lo nombrado da el mismo valor -- nunca se adivina."""
    por_sku, por_codigo = zk
    if sku:
        filas = por_sku.get(normalize_sku(sku).normalized) or []
    else:
        palabras = set(_MODELO_EN_TEXTO.findall((descripcion or "").upper()))
        filas = [f for p in palabras for f in por_codigo.get(p, [])]
    resultado = {}
    for campo, columna in (("familia", "FAMILIA"), ("subfamilia", "SUB-FAMILIA"), ("marca", "MARCA")):
        valores = {str(f.valores.get(columna) or "").strip() for f in filas} - {""}
        resultado[campo] = valores.pop() if len(valores) == 1 else None
    return resultado


_SALDOS = """
    SELECT r.*,
      COALESCE((SELECT SUM(m.cantidad) FROM repuesto_movimientos m WHERE m.codigo = r.codigo), 0) AS saldo,
      COALESCE((SELECT SUM(l.cantidad_aprobada) FROM repuesto_solicitud_lineas l
                JOIN repuesto_solicitudes s ON s.id = l.solicitud_id
                WHERE l.codigo = r.codigo AND s.estado = 'APROBADA'), 0) AS reservado
    FROM repuestos r
"""


_fotos_cache: tuple[float, frozenset[str]] = (0.0, frozenset())


def _skus_con_foto(settings: Settings) -> frozenset[str]:
    """SKU con foto en las carpetas de imágenes de producto: un listado por carpeta cada
    10 minutos, no un acceso al disco por repuesto. Sin carpetas: ninguna foto."""
    global _fotos_cache
    if time.monotonic() - _fotos_cache[0] < 600:
        return _fotos_cache[1]
    extensiones = set(settings.product_image_extensions_list)
    skus: set[str] = set()
    for carpeta in (settings.PRODUCT_IMAGES_SAFARI_DIR, settings.PRODUCT_IMAGES_AUTOPARTES_DIR):
        try:
            if carpeta:
                skus |= {a.stem for a in carpeta.iterdir() if a.suffix.lower() in extensiones}
        except OSError as exc:
            logger.warning("Almacén: no se pudo listar las fotos (%s)", type(exc).__name__)
    _fotos_cache = (time.monotonic(), frozenset(skus))
    return _fotos_cache[1]


def _foto(zk: tuple[dict, dict], fotos: frozenset[str], sku: Optional[str], descripcion: str) -> dict:
    """La foto propia del repuesto (por su SKU) o, si no tiene, la del producto cuyo modelo
    nombra la descripción («P/ TH308268»): solo por coincidencia exacta y si nombra un
    único modelo. `foto_modelo` marca que es una foto de referencia, no del repuesto."""
    if sku and sku in fotos:
        return {"foto_sku": sku, "foto_modelo": None}
    palabras = set(_MODELO_EN_TEXTO.findall((descripcion or "").upper()))
    modelos = {p: zk[1][p] for p in palabras if p in zk[1]}
    if len(modelos) == 1:
        ((modelo, filas),) = modelos.items()
        for candidato in sorted({zk_consulta_service.sku_de_fila(f) for f in filas} - {None}):
            if candidato in fotos:
                return {"foto_sku": candidato, "foto_modelo": modelo}
    return {"foto_sku": None, "foto_modelo": None}


def _fila_repuesto(fila: sqlite3.Row, zk: tuple[dict, dict], fotos: frozenset[str]) -> dict:
    modelo, estado_zk = _zk_de(zk[0], fila["sku"])
    return {
        "codigo": fila["codigo"], "sku": fila["sku"], "descripcion": fila["descripcion"],
        "unidad": fila["unidad"], "estante": fila["estante"], "fila": fila["fila"], "activo": bool(fila["activo"]),
        "modelo": modelo, "estado_zk": estado_zk, **_clasificacion(zk, fila["sku"], fila["descripcion"]),
        **_foto(zk, fotos, fila["sku"], fila["descripcion"]),
        "saldo": fila["saldo"], "reservado": fila["reservado"], "disponible": fila["saldo"] - fila["reservado"],
    }


def listar_repuestos(settings: Settings) -> list[dict]:
    """Catálogo completo con saldo (~2.000 filas): el buscador filtra en el navegador."""
    zk, fotos = _zk(settings), _skus_con_foto(settings)
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(_SALDOS + " ORDER BY r.descripcion").fetchall()
    return [_fila_repuesto(f, zk, fotos) for f in filas]


def excel_repuestos(settings: Settings, codigos: list[str]) -> bytes:
    """Excel de lo que la Consulta muestra filtrado, en el mismo orden (solo lectura)."""
    import io

    import openpyxl

    por_codigo = {r["codigo"]: r for r in listar_repuestos(settings)}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "REPUESTOS"
    ws.append(["CODIGO", "SKU", "MODELO", "DESCRIPCION", "FAMILIA", "SUBFAMILIA", "MARCA", "ESTADO ZK",
               "UNIDAD", "ESTANTE", "FILA", "SALDO", "RESERVADO", "DISPONIBLE"])
    for codigo in codigos:
        r = por_codigo.get(codigo)
        if r is None:
            continue
        ws.append([r["codigo"], r["sku"] or "SIN SKU", r["modelo"], r["descripcion"], r["familia"], r["subfamilia"],
                   r["marca"], r["estado_zk"], r["unidad"], r["estante"], r["fila"],
                   r["saldo"], r["reservado"], r["disponible"]])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _repuesto(conn: sqlite3.Connection, codigo: Any) -> sqlite3.Row:
    fila = conn.execute(_SALDOS + " WHERE r.codigo = ?", (str(codigo).strip(),)).fetchone()
    if fila is None:
        raise AlmacenNoEncontradoError(f"No existe el repuesto {codigo}.")
    return fila


def _verificar_stock(conn: sqlite3.Connection, codigo: str) -> None:
    """Después de escribir (ver docstring del módulo)."""
    fila = _repuesto(conn, codigo)
    if fila["saldo"] < 0:
        raise AlmacenConflictoError(
            f"Stock insuficiente de {codigo} ({fila['descripcion']}): quedaría en {fila['saldo']}."
        )
    if fila["saldo"] - fila["reservado"] < 0:
        raise AlmacenConflictoError(
            f"No alcanza el disponible de {codigo} ({fila['descripcion']}): hay {fila['saldo']} y "
            f"{fila['reservado']} ya están reservados para solicitudes aprobadas."
        )


def kardex(settings: Settings, codigo: str) -> dict:
    """Línea de tiempo de un repuesto con el saldo después de cada movimiento."""
    zk = _zk(settings)
    with history_db.session(settings.META_DB_PATH) as conn:
        repuesto = _fila_repuesto(_repuesto(conn, codigo), zk, _skus_con_foto(settings))
        filas = conn.execute(
            "SELECT m.*, a.id AS anulado_por FROM repuesto_movimientos m "
            "LEFT JOIN repuesto_movimientos a ON a.anula_id = m.id "
            "WHERE m.codigo = ? ORDER BY m.fecha, m.id", (repuesto["codigo"],),
        ).fetchall()
    saldo, movimientos = 0, []
    for f in filas:
        saldo += f["cantidad"]
        movimientos.append({**dict(f), "saldo_despues": saldo})
    return {"repuesto": repuesto, "movimientos": movimientos[::-1]}


def movimientos(settings: Settings, *, desde: Optional[str] = None, hasta: Optional[str] = None,
                tipo: Optional[str] = None, buscar: Optional[str] = None, limite: int = 500) -> list[dict]:
    """Kardex general (I/O): filtros por fecha, tipo y texto (código, TK/OT, solicitante, nota)."""
    condiciones, params = [], []
    if desde:
        condiciones.append("m.fecha >= ?")
        params.append(_fecha(desde))
    if hasta:
        condiciones.append("m.fecha <= ?")
        params.append(str(hasta))
    if tipo:
        condiciones.append("m.tipo = ?")
        params.append(tipo)
    if buscar and buscar.strip():
        patron = f"%{buscar.strip()}%"
        condiciones.append("(m.codigo LIKE ? OR r.descripcion LIKE ? OR m.ref_numero LIKE ? OR m.solicitante LIKE ? "
                           "OR m.nota LIKE ? OR m.motivo LIKE ?)")
        params += [patron] * 6
    donde = ("WHERE " + " AND ".join(condiciones)) if condiciones else ""
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(
            f"SELECT m.*, r.descripcion, a.id AS anulado_por FROM repuesto_movimientos m "
            f"JOIN repuestos r ON r.codigo = m.codigo LEFT JOIN repuesto_movimientos a ON a.anula_id = m.id "
            f"{donde} ORDER BY m.fecha DESC, m.id DESC LIMIT ?", (*params, min(max(limite, 1), 2000)),
        ).fetchall()
    return [dict(f) for f in filas]


# --- Guía de repuestos (2026-12-01): la hoja que el almacén llenaba a mano ----------------
# Una fila por SALIDA vigente (sin anular) del periodo. RUC/DNI, razón social y técnico los trae
# la pantalla aparte (Garantías, con el usuario de quien exporta); aquí solo el kardex.
_REF_EN_NOTA = re.compile(r"\b(TK|OT|PR)\s*0*(\d{3,6})\b", re.IGNORECASE)
MOTIVO_GUIA = {"GARANTIA": "Reparacion por Garantia"}
SALIDA_GUIA = "Almacen Repuesto"


def guia(settings: Settings, user: dict, desde: Optional[str], hasta: Optional[str]) -> list[dict]:
    """Salidas del periodo en orden de fecha. Una salida registrada como NOTA con «TK7711» escrito
    en la nota toma ese número como referencia (así se cargaron algunas)."""
    desde, hasta = _fecha(desde), _fecha(hasta)
    if desde > hasta:
        raise AlmacenError("La fecha «desde» es posterior a «hasta».")
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        filas = conn.execute(
            "SELECT m.id, m.fecha, m.codigo, r.sku, r.descripcion, -m.cantidad AS cantidad, m.motivo, m.ref_numero, "
            "m.nota, m.solicitante FROM repuesto_movimientos m JOIN repuestos r ON r.codigo = m.codigo "
            "WHERE m.tipo = 'SALIDA' AND m.fecha BETWEEN ? AND ? "
            "AND NOT EXISTS (SELECT 1 FROM repuesto_movimientos a WHERE a.anula_id = m.id) ORDER BY m.fecha, m.id",
            (desde, hasta),
        ).fetchall()
    salida = []
    for f in filas:
        ref = f["ref_numero"]
        if not ref and (m := _REF_EN_NOTA.search(f["nota"] or "")):
            ref = f"{m[1].upper()}{int(m[2])}"
        motivo = f["motivo"] or ""
        salida.append({**dict(f), "referencia": ref, "salida": SALIDA_GUIA,
                       "motivo": MOTIVO_GUIA.get(motivo, motivo.capitalize())})
    return salida


GUIA_COLUMNAS = (  # (encabezado, ancho) de la plantilla «GUIA DE REPUESTOS»; NOTA es la columna M sin título
    ("N°", 4.5), ("FECHA", 11.43), ("CODIGO", 9), ("DESCRIPCION", 28.14), ("CANTIDAD", 10.29),
    ("TK / OT / PROFORMA", 11.43), ("RUC / DNI", 12.5), ("RAZON SOCIAL", 26.57), ("SALIDA", 17.71), ("MOTIVO", 13.29),
    ("A SOLICITUD", 12.29), ("TECNICO", 11.43), ("NOTA", 30),
)


def _numero_si_se_puede(valor: Any) -> Any:
    """Como la plantilla: códigos, TK y documentos como número (sin perder un 0 inicial)."""
    texto = str(valor or "").strip()
    return int(texto) if texto.isdigit() and not texto.startswith("0") and len(texto) < 16 else texto


def excel_guia(filas: list[dict]) -> bytes:
    """La Guía tal cual la plantilla (colores, bordes, anchos), con las filas que la pantalla dejó
    marcadas. Solo da formato: no lee ni escribe en la base."""
    import io

    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hoja1"
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    medio, fino = Side(style="medium"), Side(style="thin")
    oro, amarillo = PatternFill("solid", fgColor="FFE699"), PatternFill("solid", fgColor="FFFF00")
    for col, (titulo, ancho) in enumerate(GUIA_COLUMNAS, start=1):
        c = ws.cell(1, col, titulo if titulo != "NOTA" else None)
        ws.column_dimensions[c.column_letter].width = ancho
        if titulo != "NOTA":
            c.font, c.alignment = Font(bold=True, size=9 if col == 1 else 11), centro
            c.fill = amarillo if col == 6 else oro
            c.border = Border(medio, medio, medio, medio)
    ws.row_dimensions[1].height = 30
    for n, f in enumerate(filas, start=1):
        ref = str(f.get("referencia") or "")
        valores = [n, date.fromisoformat(str(f["fecha"])[:10]), _numero_si_se_puede(f.get("codigo")),
                   f.get("descripcion") or "", f.get("cantidad"),
                   _numero_si_se_puede(ref[2:]) if ref.startswith("TK") else ref,  # TK como número, OT/PR con prefijo
                   _numero_si_se_puede(f.get("documento")), f.get("razon_social") or "", f.get("salida") or SALIDA_GUIA,
                   f.get("motivo") or "", f.get("solicitante") or "", f.get("tecnico") or "", f.get("nota") or ""]
        for col, valor in enumerate(valores, start=1):
            c = ws.cell(n + 1, col, valor)
            if isinstance(valor, str) and valor.startswith("="):
                c.data_type = "s"  # texto de Garantías o de la pantalla: nunca una fórmula
            if col == 13:
                continue
            c.alignment, c.border = centro, Border(fino, fino, fino, fino)
            if col == 2:
                c.number_format = "mm-dd-yy"
            if col == 6:
                c.fill, c.font = amarillo, Font(bold=True)
        ws.row_dimensions[n + 1].height = 30
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


# --- I/O: lo registra el encargado -------------------------------------------------

def _insertar(conn: sqlite3.Connection, user: dict, codigo: str, tipo: str, cantidad: int, **campos: Any) -> int:
    datos = {"codigo": codigo, "tipo": tipo, "cantidad": cantidad, "fecha": campos.pop("fecha", None) or _hoy(),
             "registrado_por": user["username"], "registrado_at": _ahora(), **campos}
    cur = conn.execute(
        f"INSERT INTO repuesto_movimientos ({', '.join(datos)}) VALUES ({', '.join('?' * len(datos))})",
        tuple(datos.values()),
    )
    return cur.lastrowid


def _activo(conn: sqlite3.Connection, codigo: Any) -> sqlite3.Row:
    fila = _repuesto(conn, codigo)
    if not fila["activo"]:
        raise AlmacenError(f"El repuesto {fila['codigo']} está dado de baja.")
    return fila


def registrar_ingreso(settings: Settings, user: dict, datos: dict) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        rep = _activo(conn, datos.get("codigo"))
        id_ = _insertar(
            conn, user, rep["codigo"], "INGRESO", _cantidad(datos.get("cantidad")), fecha=_fecha(datos.get("fecha")),
            motivo=_de_lista(datos.get("motivo"), MOTIVOS_INGRESO, "procedencia"),
            nota=_texto(datos.get("nota"), "la guía o nota", maximo=_MAX_TEXTO),
        )
        _ubicar(conn, user, rep, datos)
    return {"id": id_}


def _ubicar(conn: sqlite3.Connection, user: dict, rep: sqlite3.Row, datos: dict) -> None:
    """Un ingreso puede cambiar la ubicación (se guarda en la ficha, con auditoría)."""
    cambios = {c: datos[c] for c in ("estante", "fila") if datos.get(c) not in (None, "")}
    if cambios:
        _editar(conn, user, rep, cambios)


def registrar_salida(settings: Settings, user: dict, datos: dict) -> dict:
    """Salida directa (sin solicitud): el encargado entrega en mostrador."""
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        rep = _activo(conn, datos.get("codigo"))
        ref_tipo, ref_numero, nota = referencia(datos.get("ref_tipo"), datos.get("ref_numero"), datos.get("nota"))
        id_ = _insertar(
            conn, user, rep["codigo"], "SALIDA", -_cantidad(datos.get("cantidad")), fecha=_fecha(datos.get("fecha")),
            motivo=_de_lista(datos.get("motivo"), MOTIVOS_SALIDA, "motivo"), ref_tipo=ref_tipo, ref_numero=ref_numero,
            nota=nota, solicitante=_texto(datos.get("solicitante"), "quién lo recibe", obligatorio=True, maximo=80),
        )
        _verificar_stock(conn, rep["codigo"])
    return {"id": id_}


def registrar_ajuste(settings: Settings, user: dict, datos: dict) -> dict:
    """Reconteo, merma o corrección: cantidad con signo y nota obligatoria."""
    cantidad = datos.get("cantidad")
    if isinstance(cantidad, bool) or not isinstance(cantidad, int) or cantidad == 0:
        raise AlmacenError("El ajuste es un entero distinto de 0 (positivo suma, negativo resta).")
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        rep = _repuesto(conn, datos.get("codigo"))
        id_ = _insertar(conn, user, rep["codigo"], "AJUSTE", cantidad, fecha=_fecha(datos.get("fecha")),
                        motivo="AJUSTE", nota=_texto(datos.get("nota"), "el motivo del ajuste", obligatorio=True,
                                                     maximo=_MAX_TEXTO))
        _verificar_stock(conn, rep["codigo"])
    return {"id": id_}


def anular(settings: Settings, user: dict, movimiento_id: int, nota: Any) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        mov = conn.execute("SELECT * FROM repuesto_movimientos WHERE id = ?", (movimiento_id,)).fetchone()
        if mov is None:
            raise AlmacenNoEncontradoError(f"No existe el movimiento {movimiento_id}.")
        if mov["tipo"] == "ANULACION":
            raise AlmacenError("Una anulación no se anula: registra un ajuste.")
        if conn.execute("SELECT 1 FROM repuesto_movimientos WHERE anula_id = ?", (movimiento_id,)).fetchone():
            raise AlmacenConflictoError(f"El movimiento {movimiento_id} ya está anulado.")
        id_ = _insertar(conn, user, mov["codigo"], "ANULACION", -mov["cantidad"], anula_id=movimiento_id,
                        solicitud_id=mov["solicitud_id"],
                        nota=_texto(nota, "el motivo de la anulación", obligatorio=True, maximo=_MAX_TEXTO))
        _verificar_stock(conn, mov["codigo"])
    return {"id": id_}


# --- catálogo ---------------------------------------------------------------------

def alta(settings: Settings, user: dict, datos: dict) -> dict:
    """Repuesto nuevo. Con SKU: código = SKU y la descripción sale del ZK si no se da.
    Sin SKU: código = el siguiente ID sin SKU (100001...). Empieza en 0: luego un INGRESO."""
    sku = _texto(datos.get("sku"), "el SKU", maximo=20)
    descripcion = _texto(datos.get("descripcion"), "la descripción", maximo=200)
    if sku:
        if not sku.isdigit():
            raise AlmacenError("El SKU es numérico; si el repuesto no tiene SKU, deja el campo vacío.")
        filas = _zk(settings)[0].get(normalize_sku(sku).normalized) or []
        if not descripcion and filas:
            descripcion = _texto(filas[0].valores.get("NOMBRE"), "la descripción", maximo=200)
    if not descripcion:
        raise AlmacenError("Falta la descripción (el SKU no está en el ZK o el ZK no está disponible).")
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        if sku:
            if conn.execute("SELECT 1 FROM repuestos WHERE codigo = ? OR sku = ?", (sku, sku)).fetchone():
                raise AlmacenConflictoError(f"Ya existe un repuesto con el código {sku}.")
            codigo = sku
        else:
            ultimo = conn.execute(
                "SELECT MAX(CAST(codigo AS INTEGER)) FROM repuestos WHERE sku IS NULL AND codigo GLOB '[0-9]*'"
            ).fetchone()[0]
            codigo = str(max(ultimo or 100000, 100000) + 1)
            if conn.execute("SELECT 1 FROM repuestos WHERE codigo = ?", (codigo,)).fetchone():
                raise AlmacenConflictoError(f"El código {codigo} ya existe; avisa al administrador.")
        conn.execute(
            "INSERT INTO repuestos (codigo, sku, descripcion, unidad, estante, fila, creado_por, creado_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (codigo, sku, descripcion.upper(), _de_lista(datos.get("unidad") or "UND", UNIDADES, "unidad"),
             _texto(datos.get("estante"), "el estante", maximo=20), _texto(datos.get("fila"), "la fila", maximo=20),
             user["username"], _ahora()),
        )
    return {"codigo": codigo}


_EDITABLES = ("descripcion", "unidad", "estante", "fila", "activo")


def _editar(conn: sqlite3.Connection, user: dict, rep: sqlite3.Row, cambios: dict) -> dict:
    nuevos: dict[str, Any] = {}
    for campo, valor in cambios.items():
        if campo not in _EDITABLES:
            raise AlmacenError(f"El campo {campo} no se edita.")
        if campo == "activo":
            valor = 1 if valor else 0
        elif campo == "unidad":
            valor = _de_lista(valor, UNIDADES, "unidad")
        elif campo == "descripcion":
            valor = (_texto(valor, "la descripción", obligatorio=True) or "").upper()
        else:
            valor = _texto(valor, campo, maximo=20)
        if valor != rep[campo]:
            nuevos[campo] = valor
    if nuevos:
        conn.execute(f"UPDATE repuestos SET {', '.join(f'{c} = ?' for c in nuevos)} WHERE codigo = ?",
                     (*nuevos.values(), rep["codigo"]))
        conn.execute("INSERT INTO repuesto_cambios (codigo, usuario, creado_at, cambios_json) VALUES (?, ?, ?, ?)",
                     (rep["codigo"], user["username"], _ahora(),
                      json.dumps({c: [rep[c], v] for c, v in nuevos.items()}, ensure_ascii=False)))
    return nuevos


def editar(settings: Settings, user: dict, codigo: str, cambios: dict) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        _exigir_almacen(conn, user)
        return {"cambios": _editar(conn, user, _repuesto(conn, codigo), cambios)}


# --- solicitudes + chat ---------------------------------------------------------------

def _enlace(solicitud_id: int) -> str:
    return f"/almacen/solicitudes/{solicitud_id}"


def _avisar(conn: sqlite3.Connection, avisos: Avisos, destinatarios: list[str], solicitud_id: int, mensaje: str,
            *, excluir: str, texto: Optional[str] = None) -> None:
    """`texto`: lo que escribió `excluir` en el chat (el aviso muestra su nombre); sin él, es un cambio de estado."""
    for destinatario in dict.fromkeys(destinatarios):
        if destinatario == excluir:
            continue
        fila = notification_service.notificar_usuario(conn, destinatario, "ALMACEN_REPUESTOS", mensaje,
                                                      _enlace(solicitud_id), referencia=f"repuestos:{solicitud_id}")
        chat = {"id": f"solicitud:{solicitud_id}", "nombre": f"Solicitud #{solicitud_id}",
                "quien": excluir if texto else None, "texto": texto or mensaje,
                "foto": mis_avisos_service.url_foto(conn, excluir) if texto else None,
                "responder": f"/api/almacen/solicitudes/{solicitud_id}/mensajes",
                "leer": f"/api/notifications/{fila['id']}/leer"}
        avisos.push.append((destinatario, f"📦 Solicitud #{solicitud_id}", mensaje, _enlace(solicitud_id), chat))


def _corto(texto: str) -> str:
    return texto if len(texto) <= 120 else texto[:119] + "…"


def _mencionar(conn: sqlite3.Connection, avisos: Avisos, solicitud_id: int, autor: str, texto: Optional[str]) -> list[str]:
    """@USUARIO (sin distinguir mayúsculas) -> esa persona ve la solicitud, puede responder y recibe el
    aviso. Un @algo que no es un usuario activo con almacén queda como texto."""
    pedidos = {t.lower() for t in _MENCION.findall(texto or "")}
    if not pedidos:
        return []
    nombres = [n for n in mencionables(conn) if n.lower() in pedidos and n != autor]
    conn.executemany("INSERT OR IGNORE INTO repuesto_menciones (solicitud_id, username) VALUES (?, ?)",
                     [(solicitud_id, n) for n in nombres])
    _avisar(conn, avisos, nombres, solicitud_id, f"{autor} te mencionó: {_corto(texto)}", excluir=autor)
    return nombres


def _evento(conn: sqlite3.Connection, solicitud_id: int, usuario: str, texto: str) -> None:
    conn.execute("INSERT INTO repuesto_mensajes (solicitud_id, tipo, usuario, texto, creado_at) "
                 "VALUES (?, 'EVENTO', ?, ?, ?)", (solicitud_id, usuario, texto, _ahora()))


def crear_solicitud(settings: Settings, user: dict, datos: dict) -> tuple[dict, Avisos]:
    area = _de_lista(datos.get("area"), tuple(REFERENCIAS_POR_AREA), "área")
    ref_tipo, ref_numero, nota = referencia(datos.get("ref_tipo"), datos.get("ref_numero"), datos.get("nota"),
                                            permitidos=REFERENCIAS_POR_AREA[area])
    motivo = _de_lista(datos.get("motivo"), MOTIVOS_SALIDA, "motivo")
    lineas = datos.get("lineas") or []
    if not isinstance(lineas, list) or not lineas:
        raise AlmacenError("Agrega al menos un repuesto.")
    if len(lineas) > _MAX_LINEAS:
        raise AlmacenError(f"Máximo {_MAX_LINEAS} repuestos por solicitud.")
    pedidas: dict[str, int] = {}
    for linea in lineas:
        if not isinstance(linea, dict):
            raise AlmacenError("Cada repuesto pedido lleva código y cantidad.")
        codigo = str(linea.get("codigo") or "").strip()
        if codigo in pedidas:
            raise AlmacenError(f"El repuesto {codigo} está dos veces.")
        pedidas[codigo] = _cantidad(linea.get("cantidad"))
    mensaje = _texto(datos.get("mensaje"), "el mensaje", maximo=_MAX_TEXTO)
    avisos, ahora = Avisos(), _ahora()
    with history_db.session(settings.META_DB_PATH) as conn:
        for codigo, cantidad in pedidas.items():
            rep = _activo(conn, codigo)
            disponible = rep["saldo"] - rep["reservado"]
            if cantidad > disponible:
                raise AlmacenConflictoError(
                    f"De {codigo} ({rep['descripcion']}) hay {max(disponible, 0)} disponible(s); pediste {cantidad}."
                )
        cur = conn.execute(
            "INSERT INTO repuesto_solicitudes (solicitante, area, motivo, ref_tipo, ref_numero, nota, estado, "
            "creado_at, actualizado_at) VALUES (?, ?, ?, ?, ?, ?, 'ENVIADA', ?, ?)",
            (user["username"], area, motivo, ref_tipo, ref_numero, nota, ahora, ahora),
        )
        sid = cur.lastrowid
        conn.executemany("INSERT INTO repuesto_solicitud_lineas (solicitud_id, codigo, cantidad_pedida) VALUES (?, ?, ?)",
                         [(sid, c, n) for c, n in pedidas.items()])
        _evento(conn, sid, user["username"], f"Envió la solicitud ({len(pedidas)} repuesto(s), {ref_numero or 'nota'}).")
        if mensaje:
            conn.execute("INSERT INTO repuesto_mensajes (solicitud_id, usuario, texto, creado_at) VALUES (?, ?, ?, ?)",
                         (sid, user["username"], mensaje, ahora))
        mencionados = _mencionar(conn, avisos, sid, user["username"], mensaje)
        _avisar(conn, avisos, [e for e in encargados(conn) if e not in mencionados], sid,
                f"{user['username']} pide {len(pedidas)} repuesto(s) · {ref_numero or 'nota'}", excluir=user["username"])
        return _detalle(conn, user, sid), avisos


def _solicitud(conn: sqlite3.Connection, user: dict, solicitud_id: int) -> sqlite3.Row:
    """Ve una solicitud quien la pidió, quien fue mencionado en su chat, el encargado y el
    administrador; para el resto no existe."""
    fila = conn.execute("SELECT * FROM repuesto_solicitudes WHERE id = ?", (solicitud_id,)).fetchone()
    mencionado = conn.execute("SELECT 1 FROM repuesto_menciones WHERE solicitud_id = ? AND username = ?",
                              (solicitud_id, user["username"])).fetchone()
    if fila is None or not (fila["solicitante"] == user["username"] or user["role"] == "ADMINISTRADOR"
                            or es_almacen(conn, user) or mencionado):
        raise AlmacenNoEncontradoError(f"No existe la solicitud {solicitud_id}.")
    return fila


def _acciones(conn: sqlite3.Connection, user: dict, fila: sqlite3.Row) -> list[str]:
    """Lo que ESTE usuario puede hacer ahora; la interfaz solo pinta esto y el servidor lo revalida."""
    acciones = []
    if es_almacen(conn, user):
        acciones += {"ENVIADA": ["APROBAR", "RECHAZAR"], "APROBADA": ["ENTREGAR", "RECHAZAR"],
                     "ENTREGADA": ["DEVOLVER"]}.get(fila["estado"], [])
    if fila["solicitante"] == user["username"] and fila["estado"] in _ABIERTAS:
        acciones.append("CANCELAR")
    return acciones


def _detalle(conn: sqlite3.Connection, user: dict, solicitud_id: int) -> dict:
    fila = _solicitud(conn, user, solicitud_id)
    lineas = conn.execute(
        "SELECT l.*, r.sku, r.descripcion, r.unidad, r.estante, r.fila, "
        "  COALESCE((SELECT -SUM(m.cantidad) FROM repuesto_movimientos m WHERE m.solicitud_id = l.solicitud_id "
        "            AND m.codigo = l.codigo AND m.tipo IN ('SALIDA', 'DEVOLUCION', 'ANULACION')), 0) AS entregada_neta "
        "FROM repuesto_solicitud_lineas l JOIN repuestos r ON r.codigo = l.codigo WHERE l.solicitud_id = ? "
        "ORDER BY r.descripcion", (solicitud_id,),
    ).fetchall()
    saldos = {f["codigo"]: f for f in conn.execute(
        _SALDOS + f" WHERE r.codigo IN ({','.join('?' * len(lineas))})", [l["codigo"] for l in lineas],
    )} if lineas else {}
    return {
        **dict(fila), "acciones": _acciones(conn, user, fila),
        "lineas": [{**dict(l), "saldo": saldos[l["codigo"]]["saldo"],
                    "disponible": saldos[l["codigo"]]["saldo"] - saldos[l["codigo"]]["reservado"]} for l in lineas],
    }


def detalle(settings: Settings, user: dict, solicitud_id: int) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        solicitud = _detalle(conn, user, solicitud_id)
    zk, fotos = _zk(settings), _skus_con_foto(settings)
    for linea in solicitud["lineas"]:
        linea.update(_foto(zk, fotos, linea["sku"], linea["descripcion"]))
    return solicitud


def condicion_visibles(conn: sqlite3.Connection, user: dict, *, todas: bool) -> tuple[str, list[Any]]:
    """Qué solicitudes ve esta persona, para un WHERE sobre `repuesto_solicitudes s` (vacío = todas)."""
    if todas and (user["role"] == "ADMINISTRADOR" or es_almacen(conn, user)):
        return "", []
    return ("(s.solicitante = ? OR s.id IN (SELECT solicitud_id FROM repuesto_menciones WHERE username = ?))",
            [user["username"], user["username"]])


def listar_solicitudes(settings: Settings, user: dict, *, estado: Optional[str] = None,
                       todas: bool = False) -> list[dict]:
    """El encargado y el administrador ven todas (con `todas`); el resto, las suyas y en las que lo mencionaron."""
    with history_db.session(settings.META_DB_PATH) as conn:
        visibles, params = condicion_visibles(conn, user, todas=todas)
        condiciones = [visibles] if visibles else []
        if estado == "ABIERTAS":
            condiciones.append("s.estado IN ('ENVIADA', 'APROBADA')")
        elif estado:
            condiciones.append("s.estado = ?")
            params.append(estado)
        donde = ("WHERE " + " AND ".join(condiciones)) if condiciones else ""
        filas = conn.execute(
            f"SELECT s.*, COUNT(l.codigo) AS n_lineas, SUM(l.cantidad_pedida) AS unidades, "
            f"  (SELECT MAX(id) FROM repuesto_mensajes m WHERE m.solicitud_id = s.id) AS ultimo_mensaje "
            f"FROM repuesto_solicitudes s LEFT JOIN repuesto_solicitud_lineas l ON l.solicitud_id = s.id "
            f"{donde} GROUP BY s.id ORDER BY s.id DESC LIMIT 300", params,
        ).fetchall()
        ids = [f["id"] for f in filas]
        lineas = conn.execute(
            f"SELECT l.solicitud_id, l.codigo, l.cantidad_pedida, l.cantidad_aprobada, r.sku, r.descripcion, "
            f"  r.unidad, r.estante, r.fila FROM repuesto_solicitud_lineas l JOIN repuestos r ON r.codigo = l.codigo "
            f"WHERE l.solicitud_id IN ({','.join('?' * len(ids))}) ORDER BY r.descripcion", ids,
        ).fetchall() if ids else []
    # Lo pedido se ve en la bandeja, con su foto, antes de abrir la solicitud.
    zk, fotos = _zk(settings), _skus_con_foto(settings)
    por_solicitud: dict[int, list[dict]] = {}
    for l in lineas:
        por_solicitud.setdefault(l["solicitud_id"], []).append({
            **{k: l[k] for k in ("codigo", "descripcion", "unidad", "estante", "fila", "cantidad_pedida", "cantidad_aprobada")},
            **_foto(zk, fotos, l["sku"], l["descripcion"]),
        })
    return [{**dict(f), "lineas": por_solicitud.get(f["id"], [])} for f in filas]


def _cambiar_estado(conn: sqlite3.Connection, fila: sqlite3.Row, desde: tuple[str, ...], hacia: str,
                    user: dict) -> None:
    cur = conn.execute(
        f"UPDATE repuesto_solicitudes SET estado = ?, atendido_por = COALESCE(?, atendido_por), actualizado_at = ? "
        f"WHERE id = ? AND estado IN ({','.join('?' * len(desde))})",
        (hacia, user["username"] if hacia != "CANCELADA" else None, _ahora(), fila["id"], *desde),
    )
    if cur.rowcount != 1:
        raise AlmacenConflictoError("La solicitud cambió entre tanto. Recarga para ver su estado actual.")


def ejecutar(settings: Settings, user: dict, solicitud_id: int, accion: str, datos: dict) -> tuple[dict, Avisos]:
    accion = str(accion or "").upper()
    avisos = Avisos()
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = _solicitud(conn, user, solicitud_id)
        if accion not in _acciones(conn, user, fila):
            if accion in ("APROBAR", "RECHAZAR", "ENTREGAR", "DEVOLVER") and not es_almacen(conn, user):
                raise AuthorizationError("Solo el encargado del almacén de repuestos puede hacer esto.")
            raise AlmacenConflictoError(f"No se puede {accion.lower()} una solicitud {fila['estado']}.")
        quien, comentario = user["username"], _texto(datos.get("comentario"), "el comentario", maximo=_MAX_TEXTO)
        lineas = conn.execute("SELECT * FROM repuesto_solicitud_lineas WHERE solicitud_id = ?", (solicitud_id,)).fetchall()

        if accion == "APROBAR":
            pedidas = {l["codigo"]: l["cantidad_pedida"] for l in lineas}
            aprobadas = datos.get("cantidades") or pedidas
            if not isinstance(aprobadas, dict) or set(aprobadas) != set(pedidas):
                raise AlmacenError("Indica la cantidad aprobada de cada repuesto (0 si no va).")
            for codigo, n in aprobadas.items():
                if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= pedidas[codigo]:
                    raise AlmacenError(f"Cantidad aprobada de {codigo} entre 0 y {pedidas[codigo]}.")
            if not any(aprobadas.values()):
                raise AlmacenError("Para no entregar nada, rechaza la solicitud.")
            _cambiar_estado(conn, fila, ("ENVIADA",), "APROBADA", user)
            conn.executemany("UPDATE repuesto_solicitud_lineas SET cantidad_aprobada = ? WHERE solicitud_id = ? AND codigo = ?",
                             [(n, solicitud_id, c) for c, n in aprobadas.items()])
            for codigo in pedidas:
                _verificar_stock(conn, codigo)
            parcial = any(aprobadas[c] < pedidas[c] for c in pedidas)
            texto = f"{'Aprobó en parte' if parcial else 'Aprobó'} la solicitud; queda reservada hasta la entrega."
            aviso = f"{quien} {'aprobó en parte' if parcial else 'aprobó'} tu solicitud. Pasa a recogerla."
        elif accion == "RECHAZAR":
            if not comentario:
                raise AlmacenError("Escribe el motivo del rechazo.")
            _cambiar_estado(conn, fila, _ABIERTAS, "RECHAZADA", user)
            texto, aviso = f"Rechazó la solicitud: {comentario}", f"{quien} rechazó tu solicitud: {comentario}"
        elif accion == "CANCELAR":
            _cambiar_estado(conn, fila, _ABIERTAS, "CANCELADA", user)
            texto, aviso = "Canceló la solicitud.", f"{quien} canceló su solicitud."
        elif accion == "ENTREGAR":
            _cambiar_estado(conn, fila, ("APROBADA",), "ENTREGADA", user)
            for l in lineas:
                if l["cantidad_aprobada"]:
                    _insertar(conn, user, l["codigo"], "SALIDA", -l["cantidad_aprobada"], motivo=fila["motivo"],
                              ref_tipo=fila["ref_tipo"], ref_numero=fila["ref_numero"], nota=fila["nota"],
                              solicitante=fila["solicitante"], solicitud_id=solicitud_id)
                    _verificar_stock(conn, l["codigo"])
            texto = "Entregó los repuestos: salidas registradas en el kardex."
            aviso = f"{quien} registró la entrega de tu solicitud."
        else:  # DEVOLVER
            codigo, cantidad = str(datos.get("codigo") or ""), _cantidad(datos.get("cantidad"))
            neta = conn.execute(
                "SELECT -COALESCE(SUM(cantidad), 0) FROM repuesto_movimientos WHERE solicitud_id = ? AND codigo = ? "
                "AND tipo IN ('SALIDA', 'DEVOLUCION', 'ANULACION')", (solicitud_id, codigo),
            ).fetchone()[0]
            if cantidad > neta:
                raise AlmacenError(f"De {codigo} se entregaron {neta} sin devolver; no se pueden devolver {cantidad}.")
            _insertar(conn, user, codigo, "DEVOLUCION", cantidad, motivo=fila["motivo"], ref_tipo=fila["ref_tipo"],
                      ref_numero=fila["ref_numero"], nota=comentario, solicitante=fila["solicitante"],
                      solicitud_id=solicitud_id)
            texto = f"Registró la devolución de {cantidad} de {codigo}" + (f": {comentario}" if comentario else ".")
            aviso = f"{quien} registró una devolución de tu solicitud."

        if comentario and accion not in ("RECHAZAR", "DEVOLVER"):
            texto += f" {comentario}"
        _evento(conn, solicitud_id, quien, texto)
        destinatarios = [fila["solicitante"]] if accion != "CANCELAR" else encargados(conn)
        _avisar(conn, avisos, destinatarios, solicitud_id, aviso, excluir=quien)
        return _detalle(conn, user, solicitud_id), avisos


def mensajes(settings: Settings, user: dict, solicitud_id: int, desde: int = 0) -> list[dict]:
    with history_db.session(settings.META_DB_PATH) as conn:
        _solicitud(conn, user, solicitud_id)
        filas = conn.execute("SELECT * FROM (SELECT * FROM repuesto_mensajes WHERE solicitud_id = ? AND id > ? "
                             "ORDER BY id DESC LIMIT 500) ORDER BY id", (solicitud_id, desde)).fetchall()
        return cm.completar(conn, user["username"], f"solicitud:{solicitud_id}", [dict(f) for f in filas])


def enviar_mensaje(settings: Settings, user: dict, solicitud_id: int, texto: Any,
                   cliente_id: Optional[str] = None, adjuntos: Sequence[str] = (), responde_a: Optional[int] = None,
                   tarjeta: Optional[str] = None, reenviado: bool = False) -> tuple[dict, Avisos]:
    """`cliente_id`: el mismo mensaje mandado dos veces se guarda y se avisa una sola. `adjuntos`: ids ya subidos.
    `tarjeta`: la que arma `chat_tarjetas_service.resolver`, nunca la del navegador."""
    texto = _texto(texto, "el mensaje", obligatorio=not adjuntos and not tarjeta, maximo=_MAX_TEXTO) or ""
    chat = f"solicitud:{solicitud_id}"
    avisos = Avisos()
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = _solicitud(conn, user, solicitud_id)
        citado = cm.uno(conn, chat, responde_a) if responde_a is not None else None
        cur = conn.execute("INSERT INTO repuesto_mensajes (solicitud_id, usuario, texto, creado_at, cliente_id, responde_a, "
                           "tarjeta, reenviado) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                           (solicitud_id, user["username"], texto, _ahora(), cliente_id, responde_a, tarjeta, int(reenviado)))
        if cur.rowcount == 0:
            mensaje = dict(conn.execute("SELECT * FROM repuesto_mensajes WHERE usuario = ? AND cliente_id = ?",
                                        (user["username"], cliente_id)).fetchone())
            return cm.completar(conn, user["username"], chat, [mensaje])[0], avisos
        adj.enlazar(conn, user["username"], chat, cur.lastrowid, adjuntos)
        mensaje = dict(conn.execute("SELECT * FROM repuesto_mensajes WHERE id = ?", (cur.lastrowid,)).fetchone())
        cm.completar(conn, user["username"], chat, [mensaje])
        corto = _corto(cm.resumen(mensaje))
        # Un @ que viene de otro chat no le abre esta solicitud a nadie.
        mencionados = [] if reenviado else _mencionar(conn, avisos, solicitud_id, user["username"], texto)
        destinatarios = encargados(conn) if user["username"] == fila["solicitante"] else [fila["solicitante"]]
        if citado:
            destinatarios = [*destinatarios, citado["usuario"]]
        _avisar(conn, avisos, [d for d in destinatarios if d not in mencionados], solicitud_id,
                f"{user['username']}: {corto}", excluir=user["username"], texto=corto)
    return mensaje, avisos


def catalogos(settings: Settings, user: dict) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        almacen = es_almacen(conn, user)
        responsables = encargados(conn)
        usuarios = mencionables(conn)
    return {
        "motivos_salida": MOTIVOS_SALIDA, "motivos_ingreso": MOTIVOS_INGRESO, "unidades": UNIDADES,
        "referencias_por_area": REFERENCIAS_POR_AREA, "estados": ESTADOS,
        "es_almacen": almacen, "encargados": responsables, "mencionables": usuarios,
    }
