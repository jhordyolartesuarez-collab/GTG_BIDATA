"""Fotos y archivos de los chats (2026-12-02, docs/CHATS.md, parte 2). El archivo vive en disco, junto a la base
auxiliar; aquí se guarda de qué mensaje es. Una vez enviado no se cambia ni se borra (triggers), como el mensaje.

Se sube primero y se enlaza al mandar el mensaje; lo que se subió y nunca se mandó se borra al día siguiente. Quién
puede ver un chat lo decide `chats_service.exigir_acceso`, no este módulo."""
from __future__ import annotations

import io
import logging
import os
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Optional

from PIL import Image

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import history_db, mis_avisos_service

logger = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
MAX_POR_MENSAJE = 10
#: Sin este espacio libre no se acepta nada: en ese disco vive el Excel productivo.
MIN_LIBRE = 5 * 1024**3
_LADO_FOTO, _LADO_MINI = 2560, 480
_PENDIENTE = timedelta(days=1)
_ID = re.compile(r"[0-9a-f]{32}")
#: Caracteres de control, los que Windows no admite y los que voltean el texto (esconden la extensión verdadera).
_RAROS = re.compile('[\x00-\x1f\x7f<>:"|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]')
EXTENSIONES = {"pdf", "doc", "docx", "xls", "xlsx", "xlsm", "ppt", "pptx", "txt", "csv", "zip", "jpg", "jpeg", "png",
               "webp", "heic", "mp4"}


class ChatAdjuntoError(DomainError):
    codigo = "ADJUNTO_INVALIDO"
    status_code = 400


class AdjuntoNoEncontradoError(DomainError):
    codigo = "ADJUNTO_NO_ENCONTRADO"
    status_code = 404


def _ruta(settings: Settings, adjunto_id: str, *, mini: bool = False) -> Path:
    return settings.META_DB_PATH.parent / "chat_adjuntos" / adjunto_id[:2] / (adjunto_id + (".mini.jpg" if mini else ""))


def _nombre(nombre: str) -> str:
    """Solo el nombre, sin carpeta ni caracteres raros; si es largo se recorta sin perder la extensión."""
    limpio = _RAROS.sub("", re.split(r"[\\/]", nombre or "")[-1]).strip(" .")
    base, punto, extension = limpio.rpartition(".")
    if not punto or extension.lower() not in EXTENSIONES:
        raise ChatAdjuntoError("Ese tipo de archivo no se puede mandar. Sirven: PDF, Word, Excel, PowerPoint, texto, "
                               "ZIP, fotos y MP4.")
    return f"{base[:100] or 'archivo'}.{extension.lower()}"


def _jpeg(img: Image.Image, lado: int, calidad: int) -> bytes:
    img.thumbnail((lado, lado))
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=calidad)
    return salida.getvalue()


def _publico(f: sqlite3.Row) -> dict[str, Any]:
    return {"foto": bool(f["foto"]), **{c: f[c] for c in ("id", "nombre", "bytes", "ancho", "alto")}}


def guardar(settings: Settings, usuario: str, chat: str, nombre: str, datos: bytes, *, foto: bool) -> dict[str, Any]:
    """`foto`: se ve en el chat; se vuelve a codificar (sin la ubicación que trae el celular). Si no, queda tal cual."""
    if not datos:
        raise ChatAdjuntoError("El archivo está vacío.")
    if len(datos) > MAX_BYTES:
        raise ChatAdjuntoError(f"El archivo no puede pesar más de {MAX_BYTES // 2**20} MB.")
    nombre, mini, ancho, alto = _nombre(nombre), None, None, None
    if foto:
        img = mis_avisos_service.abrir_foto(datos, "Esa foto no se puede leer. Mándala como archivo.")
        datos = _jpeg(img, _LADO_FOTO, 90)
        ancho, alto = img.size
        mini = _jpeg(img, _LADO_MINI, 80)
        nombre = nombre.rpartition(".")[0] + ".jpg"
    adjunto_id = uuid.uuid4().hex
    destino = _ruta(settings, adjunto_id)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(destino.parent).free < MIN_LIBRE:
        raise ChatAdjuntoError("El servidor se está quedando sin espacio. Avisa al administrador.")
    try:
        if mini:
            _ruta(settings, adjunto_id, mini=True).write_bytes(mini)
        temporal = destino.with_suffix(".tmp")
        temporal.write_bytes(datos)
        os.replace(temporal, destino)
        with history_db.session(settings.META_DB_PATH) as conn:
            conn.execute(
                "INSERT INTO chat_adjuntos (id, chat, usuario, nombre, foto, bytes, ancho, alto, creado_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (adjunto_id, chat, usuario, nombre, int(foto), len(datos), ancho, alto,
                 datetime.now().isoformat(timespec="seconds")))
            fila = buscar(conn, adjunto_id)
    except Exception:
        _borrar_archivos(settings, adjunto_id)
        raise
    _limpiar(settings)
    return _publico(fila)


def _borrar_archivos(settings: Settings, adjunto_id: str) -> None:
    destino = _ruta(settings, adjunto_id)
    for ruta in (destino, destino.with_suffix(".tmp"), _ruta(settings, adjunto_id, mini=True)):
        try:
            ruta.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("No se pudo borrar un adjunto sin enviar: %s", exc)


def _limpiar(settings: Settings) -> None:
    """Lo que se subió hace más de un día y nunca se mandó. Mejor esfuerzo."""
    corte = (datetime.now() - _PENDIENTE).isoformat(timespec="seconds")
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            viejos = [f["id"] for f in conn.execute(
                "SELECT id FROM chat_adjuntos WHERE mensaje_id IS NULL AND creado_at < ?", (corte,))]
            # Se borra por la misma condición: si justo se mandó, la fila ya no cumple y sus archivos se quedan.
            viejos = [i for i in viejos if conn.execute(
                "DELETE FROM chat_adjuntos WHERE id = ? AND mensaje_id IS NULL", (i,)).rowcount]
    except sqlite3.Error as exc:
        logger.warning("No se pudieron limpiar los adjuntos sin enviar: %s", exc)
        return
    for adjunto_id in viejos:
        _borrar_archivos(settings, adjunto_id)


def copiar(conn: sqlite3.Connection, usuario: str, chat: str, ids: Iterable[str]) -> list[str]:
    """Los adjuntos de un mensaje que se reenvía, listos para enlazar en el otro chat. Comparten el archivo."""
    nuevos = []
    for adjunto_id in ids:
        nuevos.append(uuid.uuid4().hex)
        conn.execute("INSERT INTO chat_adjuntos (id, chat, usuario, nombre, foto, bytes, ancho, alto, archivo, creado_at) "
                     "SELECT ?, ?, ?, nombre, foto, bytes, ancho, alto, COALESCE(archivo, id), ? FROM chat_adjuntos "
                     "WHERE id = ?",
                     (nuevos[-1], chat, usuario, datetime.now().isoformat(timespec="seconds"), adjunto_id))
    return nuevos


def validar_ids(ids: Any) -> list[str]:
    if ids is None:
        return []
    if not isinstance(ids, list) or not all(isinstance(i, str) and _ID.fullmatch(i) for i in ids):
        raise ChatAdjuntoError("Los adjuntos del mensaje no son válidos.")
    if len(ids) > MAX_POR_MENSAJE:
        raise ChatAdjuntoError(f"Un mensaje lleva {MAX_POR_MENSAJE} adjuntos como máximo.")
    return list(dict.fromkeys(ids))


def enlazar(conn: sqlite3.Connection, usuario: str, chat: str, mensaje_id: int, ids: Iterable[str]) -> None:
    """Dentro de la transacción del mensaje: o salen los dos, o ninguno. Solo lo que esa persona subió a ese chat."""
    for orden, adjunto_id in enumerate(ids):
        cur = conn.execute("UPDATE chat_adjuntos SET mensaje_id = ?, orden = ? WHERE id = ? AND chat = ? AND usuario = ? "
                           "AND mensaje_id IS NULL", (mensaje_id, orden, adjunto_id, chat, usuario))
        if cur.rowcount != 1:
            raise ChatAdjuntoError("Un adjunto ya no está. Quítalo y vuelve a elegirlo.")


def poner(conn: sqlite3.Connection, chat: str, mensajes: list[dict]) -> list[dict]:
    """Agrega `adjuntos` a cada mensaje de ese chat (vienen ordenados por id)."""
    por_mensaje: dict[int, list[dict]] = {}
    if mensajes:
        for f in conn.execute(
                "SELECT * FROM chat_adjuntos WHERE chat = ? AND mensaje_id BETWEEN ? AND ? ORDER BY mensaje_id, orden",
                (chat, mensajes[0]["id"], mensajes[-1]["id"])):
            por_mensaje.setdefault(f["mensaje_id"], []).append(_publico(f))
    for m in mensajes:
        m["adjuntos"] = por_mensaje.get(m["id"], [])
    return mensajes


def resumen(adjuntos: list[dict], texto: str) -> str:
    """Cómo se cuenta un mensaje con adjuntos en una línea: en la lista de chats y en el aviso del celular."""
    if not adjuntos:
        return texto
    if all(a["foto"] for a in adjuntos):
        que = "📷 Foto" if len(adjuntos) == 1 else f"📷 {len(adjuntos)} fotos"
    else:
        que = f"📄 {adjuntos[0]['nombre']}" if len(adjuntos) == 1 else f"📎 {len(adjuntos)} archivos"
    return f"{que} · {texto}" if texto else que


def buscar(conn: sqlite3.Connection, adjunto_id: str) -> sqlite3.Row:
    f = conn.execute("SELECT * FROM chat_adjuntos WHERE id = ?", (adjunto_id,)).fetchone()
    if f is None:
        raise AdjuntoNoEncontradoError("Ese archivo no existe.")
    return f


def archivo(settings: Settings, fila: sqlite3.Row, *, mini: bool = False) -> tuple[Path, Optional[str]]:
    """Ruta en disco y tipo si se puede ver en el navegador. Lo demás (tipo None) solo se descarga: nunca se abre como
    página con la sesión de la persona."""
    ruta = _ruta(settings, fila["archivo"] or fila["id"], mini=mini and bool(fila["foto"]))
    if not ruta.is_file():
        raise AdjuntoNoEncontradoError("Ese archivo ya no está en el servidor.")
    if fila["foto"]:
        return ruta, "image/jpeg"
    if fila["nombre"].endswith(".pdf"):
        with ruta.open("rb") as f:
            if f.read(5) == b"%PDF-":
                return ruta, "application/pdf"
    return ruta, None
