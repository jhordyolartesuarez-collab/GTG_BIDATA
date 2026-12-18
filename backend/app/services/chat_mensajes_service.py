"""Lo que se hace con un mensaje de un chat (2026-12-03, docs/CHATS.md, parte 3): responder citándolo, reaccionar y
destacarlo; desde 2026-12-18 también editarlo y eliminarlo, como en WhatsApp. La fila del mensaje nunca se cambia ni se
borra: todo esto se guarda aparte y se aplica al leer (`capas`).

Quién puede entrar a un chat lo decide `chats_service.exigir_acceso`, no este módulo."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Iterable, Optional

from app.core.exceptions import DomainError
from app.services import chat_adjuntos_service as adj

EMOJIS = ("👍", "❤️", "😂", "😮", "🙏", "✅")
#: Tipo de chat -> tabla, columna y qué filas son mensajes (no los cambios de estado de una solicitud).
_TABLAS = {"packing": ("packing_mensajes", "packing_id", ""),
           "solicitud": ("repuesto_mensajes", "solicitud_id", "AND tipo = 'MENSAJE'")}
_MAX_CITA = 140
_MAX_TEXTO = 1000
#: Plazos de WhatsApp: editar, 15 minutos; «Eliminar para todos», unas 60 horas. «Eliminar para mí», siempre.
EDITAR_HASTA = timedelta(minutes=15)
ELIMINAR_HASTA = timedelta(hours=60)
ELIMINADO = "🚫 Se eliminó este mensaje"


class MensajeNoEncontradoError(DomainError):
    codigo = "MENSAJE_NO_ENCONTRADO"
    status_code = 404


class MensajeNoSePuedeError(DomainError):
    codigo = "MENSAJE_NO_SE_PUEDE"
    status_code = 409


def capas(conn: sqlite3.Connection, chat: str, ids: Iterable[int],
          usuario: Optional[str] = None) -> tuple[dict[int, str], set[int], set[int]]:
    """Lo que cambió después de mandarlos: el último texto editado, los eliminados para todos y los que `usuario`
    eliminó solo para sí."""
    ids = list(ids)
    if not ids:
        return {}, set(), set()
    donde = f"chat = ? AND mensaje_id IN ({', '.join('?' * len(ids))})"
    editados = {f["mensaje_id"]: f["texto"] for f in conn.execute(
        f"SELECT mensaje_id, texto FROM chat_ediciones WHERE {donde} ORDER BY id", (chat, *ids))}
    todos: set[int] = set()
    mios: set[int] = set()
    for f in conn.execute(f"SELECT mensaje_id, usuario, para_todos FROM chat_eliminados WHERE {donde}", (chat, *ids)):
        if f["para_todos"]:
            todos.add(f["mensaje_id"])
        elif f["usuario"] == usuario:
            mios.add(f["mensaje_id"])
    return editados, todos, mios


def _aplicar(m: dict, editados: dict[int, str], todos: set[int]) -> dict:
    """Un mensaje eliminado para todos no muestra nada de lo que tenía: ni texto, ni fotos, ni tarjeta."""
    m["eliminado"] = m["id"] in todos
    m["editado"] = not m["eliminado"] and m["id"] in editados
    if m["eliminado"]:
        m.update(texto="", tarjeta=None, adjuntos=[])
    elif m["editado"]:
        m["texto"] = editados[m["id"]]
    return m


def buscar(conn: sqlite3.Connection, chat: str, ids: Iterable[int]) -> list[dict]:
    """Esos mensajes de ese chat, ordenados por id y con sus adjuntos. Los que no son de ese chat no salen."""
    ids = list(ids)
    tipo, clave = chat.split(":", 1)
    tabla, columna, solo = _TABLAS[tipo]
    filas = adj.poner(conn, chat, [dict(f) for f in conn.execute(
        f"SELECT id, usuario, texto, creado_at, tarjeta FROM {tabla} "
        f"WHERE {columna} = ? AND id IN ({', '.join('?' * len(ids))}) {solo} ORDER BY id", (clave, *ids))])
    editados, todos, _ = capas(conn, chat, ids)
    return [_aplicar(m, editados, todos) for m in filas]


def uno(conn: sqlite3.Connection, chat: str, mensaje_id: Any) -> dict:
    valido = type(mensaje_id) is int and 0 < mensaje_id < 2**53
    filas = buscar(conn, chat, [mensaje_id]) if valido else []
    if not filas:
        raise MensajeNoEncontradoError("Ese mensaje no está en este chat.")
    if filas[0]["eliminado"]:
        raise MensajeNoEncontradoError("Ese mensaje se eliminó.")
    return filas[0]


def resumen(m: dict) -> str:
    """Un mensaje en una línea: en la lista de chats, en el aviso del celular y al citarlo."""
    if m.get("eliminado"):
        return ELIMINADO
    tarjeta = json.loads(m["tarjeta"]) if isinstance(m.get("tarjeta"), str) else m.get("tarjeta")
    if not tarjeta:
        return adj.resumen(m["adjuntos"], m["texto"])
    que = ("🔩 " if tarjeta["tipo"] == "repuesto" else "📦 ") + tarjeta["titulo"]
    return f"{que} · {m['texto']}" if m["texto"] else que


def cita(m: dict) -> dict:
    texto = resumen(m)
    return {"id": m["id"], "usuario": m["usuario"], "texto": texto if len(texto) <= _MAX_CITA else texto[:_MAX_CITA - 1] + "…"}


def _reacciones(conn: sqlite3.Connection, chat: str, desde: int, hasta: int) -> dict[int, list[dict]]:
    por_mensaje: dict[int, dict[str, list[str]]] = {}
    for f in conn.execute("SELECT mensaje_id, emoji, usuario FROM chat_reacciones WHERE chat = ? AND mensaje_id BETWEEN ? "
                          "AND ? ORDER BY creado_at, rowid", (chat, desde, hasta)):
        por_mensaje.setdefault(f["mensaje_id"], {}).setdefault(f["emoji"], []).append(f["usuario"])
    return {i: [{"emoji": e, "usuarios": quienes} for e, quienes in r.items()] for i, r in por_mensaje.items()}


def completar(conn: sqlite3.Connection, usuario: Optional[str], chat: str, mensajes: list[dict]) -> list[dict]:
    """Agrega a cada mensaje (ordenados por id) sus adjuntos, reacciones, lo que cita, su tarjeta y si `usuario` lo
    destacó."""
    adj.poner(conn, chat, mensajes)
    editados, todos, mios = capas(conn, chat, [m["id"] for m in mensajes], usuario)
    mensajes = [_aplicar(m, editados, todos) for m in mensajes if m["id"] not in mios]
    reacciones: dict[int, list[dict]] = {}
    destacados: set[int] = set()
    citas: dict[int, dict] = {}
    if mensajes:
        desde, hasta = mensajes[0]["id"], mensajes[-1]["id"]
        reacciones = _reacciones(conn, chat, desde, hasta)
        destacados = {f["mensaje_id"] for f in conn.execute(
            "SELECT mensaje_id FROM chat_destacados WHERE usuario = ? AND chat = ? AND mensaje_id BETWEEN ? AND ?",
            (usuario, chat, desde, hasta))}
        citas = {m["id"]: cita(m) for m in buscar(conn, chat, {m["responde_a"] for m in mensajes if m["responde_a"]})}
    for m in mensajes:
        m["reacciones"] = reacciones.get(m["id"], [])
        m["destacado"] = m["id"] in destacados
        m["cita"] = citas.get(m.pop("responde_a"))
        m["tarjeta"] = json.loads(m["tarjeta"]) if m["tarjeta"] else None
        m["reenviado"] = bool(m["reenviado"])
        if m["eliminado"]:
            m.update(reacciones=[], destacado=False, cita=None, reenviado=False, modelo=None)
    return mensajes


def reaccionar(conn: sqlite3.Connection, usuario: str, chat: str, mensaje_id: int, emoji: Optional[str]) -> list[dict]:
    """Una por persona: otra la reemplaza y None la quita. Repetir el pedido no cambia nada."""
    uno(conn, chat, mensaje_id)
    if emoji is None:
        conn.execute("DELETE FROM chat_reacciones WHERE chat = ? AND mensaje_id = ? AND usuario = ?",
                     (chat, mensaje_id, usuario))
    else:
        conn.execute("INSERT INTO chat_reacciones (chat, mensaje_id, usuario, emoji, creado_at) VALUES (?, ?, ?, ?, ?) "
                     "ON CONFLICT(chat, mensaje_id, usuario) DO UPDATE SET emoji = excluded.emoji",
                     (chat, mensaje_id, usuario, emoji, datetime.now().isoformat(timespec="seconds")))
    return _reacciones(conn, chat, mensaje_id, mensaje_id).get(mensaje_id, [])


def destacar(conn: sqlite3.Connection, usuario: str, chat: str, mensaje_id: int, si: bool) -> None:
    uno(conn, chat, mensaje_id)
    if si:
        conn.execute("INSERT OR IGNORE INTO chat_destacados (usuario, chat, mensaje_id, creado_at) VALUES (?, ?, ?, ?)",
                     (usuario, chat, mensaje_id, datetime.now().isoformat(timespec="seconds")))
    else:
        conn.execute("DELETE FROM chat_destacados WHERE usuario = ? AND chat = ? AND mensaje_id = ?",
                     (usuario, chat, mensaje_id))


def _propio(conn: sqlite3.Connection, usuario: str, chat: str, mensaje_id: int, plazo: timedelta, que: str) -> dict:
    m = uno(conn, chat, mensaje_id)
    if m["usuario"] != usuario:
        raise MensajeNoSePuedeError(f"Solo quien escribió el mensaje lo puede {que}.")
    if datetime.now().astimezone() - datetime.fromisoformat(m["creado_at"]).astimezone() > plazo:
        raise MensajeNoSePuedeError(f"Ya pasó el plazo para {que} este mensaje.")
    return m


def editar(conn: sqlite3.Connection, usuario: str, chat: str, mensaje_id: int, texto: Optional[str]) -> None:
    """Solo quien lo escribió y en los primeros 15 minutos. No vuelve a avisar a nadie, ni a los que menciona."""
    texto = (texto or "").strip()
    m = _propio(conn, usuario, chat, mensaje_id, EDITAR_HASTA, "editar")
    if not texto and not m["adjuntos"] and not m["tarjeta"]:
        raise MensajeNoSePuedeError("El mensaje no puede quedar vacío.")
    if len(texto) > _MAX_TEXTO:
        raise MensajeNoSePuedeError(f"El mensaje no puede pasar de {_MAX_TEXTO} caracteres.")
    if texto != m["texto"]:
        conn.execute("INSERT INTO chat_ediciones (chat, mensaje_id, texto, editado_at) VALUES (?, ?, ?, ?)",
                     (chat, mensaje_id, texto, datetime.now().isoformat(timespec="seconds")))


def eliminar(conn: sqlite3.Connection, usuario: str, chat: str, mensaje_id: Any, para_todos: bool) -> None:
    """Para todos: solo quien lo escribió y dentro del plazo; en su lugar queda «Se eliminó este mensaje». Para mí:
    cualquier mensaje, también ese aviso. Ninguno se deshace."""
    if para_todos:
        _propio(conn, usuario, chat, mensaje_id, ELIMINAR_HASTA, "eliminar para todos")
    elif not (type(mensaje_id) is int and 0 < mensaje_id < 2**53 and buscar(conn, chat, [mensaje_id])):
        raise MensajeNoEncontradoError("Ese mensaje no está en este chat.")
    conn.execute("INSERT OR IGNORE INTO chat_eliminados (chat, mensaje_id, usuario, para_todos, eliminado_at) "
                 "VALUES (?, ?, ?, ?, ?)", (chat, mensaje_id, usuario, int(para_todos),
                                            datetime.now().isoformat(timespec="seconds")))
