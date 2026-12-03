"""Lista de chats (2026-12-02, docs/CHATS.md): los de los packings y los de las solicitudes de repuestos, juntos, con el
último mensaje, lo que falta leer y cómo los personalizó cada quien. Solo lectura; quién ve qué chat
(`exigir_acceso`, también para sus fotos y archivos) es la regla de siempre: packings, los roles que escriben en ellos; solicitudes, `almacen_repuestos_service.condicion_visibles`."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.core.exceptions import AuthorizationError
from app.services import (
    almacen_repuestos_service, chat_adjuntos_service, foto_fuentes_service, history_db, mis_avisos_service,
)

ROLES_CHAT_PACKING = ("ADMINISTRADOR", "CONTROL_CALIDAD")
_MAX_CHATS = 200
#: Un chat que nunca se abrió desde que se guarda lo leído: solo cuenta lo de estos días, no toda su historia.
_DIAS_SIN_MARCA = timedelta(days=7)

_SIN_LEER = (
    "SELECT m.{clave} AS clave, COUNT(*) AS n FROM {tabla} m "
    "LEFT JOIN chat_ajustes a ON a.usuario = :yo AND a.chat = '{tipo}:' || m.{clave} "
    "WHERE m.usuario <> :yo AND m.id > COALESCE(a.leido_hasta, 0) "
    "AND (COALESCE(a.leido_hasta, 0) > 0 OR m.creado_at > :corte) {extra} GROUP BY m.{clave}"
)


def exigir_acceso(conn: sqlite3.Connection, user: dict, chat: str) -> str:
    """El id del chat tal como se guarda, o un error si esa persona no conversa en él."""
    m = mis_avisos_service.validar_chat(chat)
    if m["solicitud"]:
        return f"solicitud:{almacen_repuestos_service._solicitud(conn, user, int(m['solicitud']))['id']}"
    if user["role"] not in ROLES_CHAT_PACKING:
        raise AuthorizationError("Tu usuario no conversa en los packings.")
    return f"packing:{foto_fuentes_service._packing_carpeta_id(m['prefijo'], int(m['numero']))}"


def _contar_adjuntos(conn: sqlite3.Connection, chats: list[dict]) -> None:
    """El último mensaje en una línea, también si es solo una foto."""
    ids = [c["ultimo"]["id"] for c in chats]
    adjuntos: dict[tuple[str, int], list[dict]] = {}
    for f in conn.execute("SELECT chat, mensaje_id, foto, nombre FROM chat_adjuntos "
                          f"WHERE mensaje_id IN ({', '.join('?' * len(ids))}) ORDER BY orden", ids):
        adjuntos.setdefault((f["chat"], f["mensaje_id"]), []).append(dict(f))
    for c in chats:
        u = c["ultimo"]
        u["texto"] = chat_adjuntos_service.resumen(adjuntos.get((c["chat"], u["id"]), []), u["texto"])


def _instante(creado_at: str) -> datetime:
    """Los packings guardan UTC con zona y el almacén la hora local sin zona: así se ordenan juntos."""
    return datetime.fromisoformat(creado_at).astimezone()


def _sin_leer(conn: sqlite3.Connection, usuario: str, tipo: str, tabla: str, clave: str, extra: str = "") -> dict[Any, int]:
    corte = (datetime.now() - _DIAS_SIN_MARCA).isoformat(timespec="seconds")
    return {f["clave"]: f["n"] for f in conn.execute(
        _SIN_LEER.format(tipo=tipo, tabla=tabla, clave=clave, extra=extra), {"yo": usuario, "corte": corte})}


def _packings(conn: sqlite3.Connection, user: dict) -> list[dict]:
    if user["role"] not in ROLES_CHAT_PACKING:
        return []
    filas = conn.execute(
        "SELECT * FROM packing_mensajes WHERE id IN (SELECT MAX(id) FROM packing_mensajes GROUP BY packing_id) "
        "ORDER BY id DESC LIMIT ?", (_MAX_CHATS,)).fetchall()
    sin_leer = _sin_leer(conn, user["username"], "packing", "packing_mensajes", "packing_id")
    return [{
        "chat": f"packing:{f['packing_id']}", "tipo": "packing", "titulo": f"Packing {f['packing_id']}", "detalle": None,
        "ultimo": {"id": f["id"], "tipo": "MENSAJE", "modelo": f["modelo"],
                   **{c: f[c] for c in ("usuario", "texto", "creado_at")}},
        "sin_leer": sin_leer.get(f["packing_id"], 0),
    } for f in filas]


def _solicitudes(conn: sqlite3.Connection, user: dict) -> list[dict]:
    donde, params = almacen_repuestos_service.condicion_visibles(conn, user, todas=True)
    filas = conn.execute(
        "SELECT m.*, s.estado, s.solicitante, (SELECT r.descripcion FROM repuesto_solicitud_lineas l "
        "  JOIN repuestos r ON r.codigo = l.codigo WHERE l.solicitud_id = s.id ORDER BY r.descripcion LIMIT 1) AS repuesto "
        "FROM repuesto_solicitudes s JOIN repuesto_mensajes m "
        "  ON m.id = (SELECT MAX(id) FROM repuesto_mensajes WHERE solicitud_id = s.id) "
        + (f"WHERE {donde} " if donde else "") + "ORDER BY m.id DESC LIMIT ?", (*params, _MAX_CHATS)).fetchall()
    sin_leer = _sin_leer(conn, user["username"], "solicitud", "repuesto_mensajes", "solicitud_id", "AND m.tipo = 'MENSAJE'")
    return [{
        "chat": f"solicitud:{f['solicitud_id']}", "tipo": "solicitud",
        "titulo": f"Solicitud #{f['solicitud_id']}" + (f" · {f['repuesto']}" if f["repuesto"] else ""),
        "detalle": f["estado"],
        "ultimo": {"modelo": None, **{c: f[c] for c in ("id", "tipo", "usuario", "texto", "creado_at")}},
        "sin_leer": sin_leer.get(f["solicitud_id"], 0),
    } for f in filas]


def listar(settings: Settings, user: dict) -> list[dict]:
    """Los fijados primero y, dentro de cada grupo, el que tuvo movimiento más reciente."""
    with history_db.session(settings.META_DB_PATH) as conn:
        chats = _packings(conn, user) + _solicitudes(conn, user)
        _contar_adjuntos(conn, chats)
        ajustes = mis_avisos_service.ajustes_de_chats(conn, user["username"])
    for c in chats:
        c.update(ajustes.get(c["chat"]) or mis_avisos_service.SIN_AJUSTES)
    chats.sort(key=lambda c: (c["fijado"], _instante(c["ultimo"]["creado_at"])), reverse=True)
    return chats[:_MAX_CHATS]
