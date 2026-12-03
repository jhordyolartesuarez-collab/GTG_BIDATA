"""Lo que se hace con un mensaje de un chat (2026-12-03, docs/CHATS.md, parte 3): responder citándolo, reaccionar y
destacarlo. Un mensaje nunca se cambia ni se borra: todo esto se guarda aparte.

Quién puede entrar a un chat lo decide `chats_service.exigir_acceso`, no este módulo."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any, Iterable, Optional

from app.core.exceptions import DomainError
from app.services import chat_adjuntos_service as adj

EMOJIS = ("👍", "❤️", "😂", "😮", "🙏", "✅")
#: Tipo de chat -> tabla, columna y qué filas son mensajes (no los cambios de estado de una solicitud).
_TABLAS = {"packing": ("packing_mensajes", "packing_id", ""),
           "solicitud": ("repuesto_mensajes", "solicitud_id", "AND tipo = 'MENSAJE'")}
_MAX_CITA = 140


class MensajeNoEncontradoError(DomainError):
    codigo = "MENSAJE_NO_ENCONTRADO"
    status_code = 404


def buscar(conn: sqlite3.Connection, chat: str, ids: Iterable[int]) -> list[dict]:
    """Esos mensajes de ese chat, ordenados por id y con sus adjuntos. Los que no son de ese chat no salen."""
    ids = list(ids)
    tipo, clave = chat.split(":", 1)
    tabla, columna, solo = _TABLAS[tipo]
    return adj.poner(conn, chat, [dict(f) for f in conn.execute(
        f"SELECT id, usuario, texto, creado_at, tarjeta FROM {tabla} "
        f"WHERE {columna} = ? AND id IN ({', '.join('?' * len(ids))}) {solo} ORDER BY id", (clave, *ids))])


def uno(conn: sqlite3.Connection, chat: str, mensaje_id: Any) -> dict:
    valido = type(mensaje_id) is int and 0 < mensaje_id < 2**53
    filas = buscar(conn, chat, [mensaje_id]) if valido else []
    if not filas:
        raise MensajeNoEncontradoError("Ese mensaje no está en este chat.")
    return filas[0]


def resumen(m: dict) -> str:
    """Un mensaje en una línea: en la lista de chats, en el aviso del celular y al citarlo."""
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
