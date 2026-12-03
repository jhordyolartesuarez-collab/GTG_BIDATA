"""«Mis avisos» (2026-12-02, fase 2 de docs/NOTIFICATIONS.md): qué avisos quiere cada persona en el celular, qué chats
silenció, hasta dónde leyó cada chat y su foto. Todo en la base auxiliar y por usuario.

Solo decide sobre el PUSH: la campana y los chats guardan todo igual. Sin fila = como siempre (recibe todo)."""
from __future__ import annotations

import hashlib
import io
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Iterable, Optional
from urllib.parse import quote, urlencode

from PIL import Image, ImageOps

from app.core.exceptions import DomainError

PACKING = ("TODOS", "PARTICIPO", "NINGUNO")
#: Cuánto se silencia un chat. None = para siempre.
SILENCIOS = {"8H": timedelta(hours=8), "1SEM": timedelta(days=7), "SIEMPRE": None}
_SIEMPRE = "9999-12-31T00:00:00"
_CHAT = re.compile(r"packing:(?P<prefijo>[^/:\s]{1,40})-(?P<numero>\d{1,6})|solicitud:(?P<solicitud>\d{1,9})")

_LADO_FOTO, _LADO_FONDO = 192, 1600
MAX_FOTO_BYTES = 5 * 1024 * 1024
_MAX_PIXELES = 40_000_000

_POR_DEFECTO = {"packing": "TODOS", "almacen": True, "administracion": True, "ocultar_texto": False}


class MisAvisosError(DomainError):
    codigo = "MIS_AVISOS_INVALIDO"
    status_code = 400


class FotoNoEncontradaError(DomainError):
    codigo = "FOTO_NO_ENCONTRADA"
    status_code = 404


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def validar_chat(chat: str) -> re.Match[str]:
    m = _CHAT.fullmatch(chat)
    if m is None:
        raise MisAvisosError("Ese chat no existe.")
    return m


# --- a quién se le manda ----------------------------------------------------------------

def filtrar(conn: sqlite3.Connection, subs: Iterable[sqlite3.Row], categoria: Optional[str], *,
            chat: Optional[str] = None, participan: Iterable[str] = ()) -> tuple[list[sqlite3.Row], set[str]]:
    """Las suscripciones que sí quieren este aviso y los usuarios que esconden el texto. `categoria`: packing, almacen
    o administracion; None = no se puede apagar. `participan`: quienes ya escribieron en ese chat."""
    prefs = {f["usuario"]: f for f in conn.execute("SELECT * FROM aviso_preferencias")}
    callados = {f["usuario"] for f in conn.execute(
        "SELECT usuario FROM chat_ajustes WHERE chat = ? AND silenciado_hasta > ?", (chat, _ahora()))} if chat else set()
    participan = set(participan)

    def quiere(usuario: Optional[str]) -> bool:
        if usuario in callados:
            return False
        p = prefs.get(usuario)
        if p is None or categoria is None:
            return True
        if categoria == "packing":
            return p["packing"] == "TODOS" or (p["packing"] == "PARTICIPO" and usuario in participan)
        return bool(p[categoria])

    return [s for s in subs if quiere(s["usuario"])], {u for u, p in prefs.items() if p["ocultar_texto"]}


# --- preferencias -----------------------------------------------------------------------

def preferencias(conn: sqlite3.Connection, usuario: str) -> dict[str, Any]:
    f = conn.execute("SELECT * FROM aviso_preferencias WHERE usuario = ?", (usuario,)).fetchone()
    if f is None:
        return dict(_POR_DEFECTO)
    return {"packing": f["packing"], **{c: bool(f[c]) for c in ("almacen", "administracion", "ocultar_texto")}}


def guardar_preferencias(conn: sqlite3.Connection, usuario: str, cambios: dict[str, Any]) -> dict[str, Any]:
    nuevas = {**preferencias(conn, usuario), **cambios}
    conn.execute(
        "INSERT INTO aviso_preferencias (usuario, packing, almacen, administracion, ocultar_texto, actualizado_at) "
        "VALUES (:usuario, :packing, :almacen, :administracion, :ocultar_texto, :ahora) ON CONFLICT(usuario) DO UPDATE "
        "SET packing = excluded.packing, almacen = excluded.almacen, administracion = excluded.administracion, "
        "ocultar_texto = excluded.ocultar_texto, actualizado_at = excluded.actualizado_at",
        {**nuevas, "usuario": usuario, "ahora": _ahora()},
    )
    return preferencias(conn, usuario)


# --- silenciar y leer un chat -----------------------------------------------------------

def _silencio(valor: Optional[str]) -> Optional[str]:
    """«SIEMPRE», la fecha hasta la que está callado, o None si ya no lo está."""
    if valor == _SIEMPRE:
        return "SIEMPRE"
    return valor if valor and valor > _ahora() else None


#: Lo que cada persona puede cambiar de un chat; solo lo ve ella. El color, el fondo y la letra son nombres que la
#: pantalla traduce (`frontend/src/components/chat/tema.ts`).
COLORES = ("tinta", "verde", "azul", "morado", "rosa", "naranja", "dorado", "turquesa")
FONDOS = ("dibujos", "cuadros", "puntos", "liso", "foto")  # «foto»: la que subió la persona (`chat_imagenes`)
LETRAS = ("chica", "normal", "grande")
PERSONALIZABLE = ("nombre", "color", "fondo", "letra", "fijado")
SIN_AJUSTES: dict[str, Any] = {"silenciado_hasta": None, "leido_hasta": 0, "nombre": None, "color": None, "fondo": None,
                               "letra": None, "fijado": False, "foto": None, "foto_fondo": None}
#: Imagen que una persona le pone a un chat -> la clave con que viaja su dirección.
IMAGENES = {"FOTO": "foto", "FONDO": "foto_fondo"}


def _ajustes(f: sqlite3.Row) -> dict[str, Any]:
    return {**SIN_AJUSTES, "silenciado_hasta": _silencio(f["silenciado_hasta"]), "leido_hasta": f["leido_hasta"],
            **{c: f[c] for c in ("nombre", "color", "fondo", "letra")}, "fijado": bool(f["fijado"])}


def _imagenes(conn: sqlite3.Connection, usuario: str) -> dict[str, dict[str, str]]:
    """chat -> direcciones de las imágenes que esa persona le puso."""
    salida: dict[str, dict[str, str]] = {}
    for f in conn.execute("SELECT chat, clase, version FROM chat_imagenes WHERE usuario = ?", (usuario,)):
        salida.setdefault(f["chat"], {})[IMAGENES[f["clase"]]] = (
            f"/api/mis-avisos/chats/{quote(f['chat'], safe='')}/imagen/{f['clase']}?v={f['version']}")
    return salida


def ajustes_chat(conn: sqlite3.Connection, usuario: str, chat: str) -> dict[str, Any]:
    validar_chat(chat)
    f = conn.execute("SELECT * FROM chat_ajustes WHERE usuario = ? AND chat = ?", (usuario, chat)).fetchone()
    return {**(_ajustes(f) if f else SIN_AJUSTES), **_imagenes(conn, usuario).get(chat, {})}


def ajustes_de_chats(conn: sqlite3.Connection, usuario: str) -> dict[str, dict[str, Any]]:
    ajustes = {f["chat"]: _ajustes(f) for f in conn.execute("SELECT * FROM chat_ajustes WHERE usuario = ?", (usuario,))}
    for chat, imagenes in _imagenes(conn, usuario).items():
        ajustes[chat] = {**ajustes.get(chat, SIN_AJUSTES), **imagenes}
    return ajustes


def personalizar(conn: sqlite3.Connection, usuario: str, chat: str, cambios: dict[str, Any]) -> dict[str, Any]:
    """`cambios`: solo claves de `PERSONALIZABLE` (los valores los valida la ruta); None vuelve a lo de siempre."""
    validar_chat(chat)
    cambios = {c: cambios[c] for c in PERSONALIZABLE if c in cambios}
    if "nombre" in cambios:
        cambios["nombre"] = " ".join((cambios["nombre"] or "").split()) or None
    if "fijado" in cambios:
        cambios["fijado"] = int(bool(cambios["fijado"]))
    if cambios:
        conn.execute(
            f"INSERT INTO chat_ajustes (usuario, chat, {', '.join(cambios)}) VALUES (?, ?{', ?' * len(cambios)}) "
            f"ON CONFLICT(usuario, chat) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in cambios)}",
            (usuario, chat, *cambios.values()))
    return ajustes_chat(conn, usuario, chat)


def silenciar(conn: sqlite3.Connection, usuario: str, chat: str, cuanto: Optional[str]) -> dict[str, Any]:
    """`cuanto`: clave de `SILENCIOS`, o None para volver a recibir."""
    validar_chat(chat)
    if cuanto is None:
        hasta = None
    else:
        plazo = SILENCIOS[cuanto]
        hasta = _SIEMPRE if plazo is None else (datetime.now() + plazo).isoformat(timespec="seconds")
    conn.execute("INSERT INTO chat_ajustes (usuario, chat, silenciado_hasta) VALUES (?, ?, ?) "
                 "ON CONFLICT(usuario, chat) DO UPDATE SET silenciado_hasta = excluded.silenciado_hasta",
                 (usuario, chat, hasta))
    return ajustes_chat(conn, usuario, chat)


def marcar_leido(conn: sqlite3.Connection, usuario: str, chat: str, hasta: int) -> dict[str, Any]:
    """Nunca retrocede: un celular atrasado no vuelve a poner mensajes como no leídos."""
    validar_chat(chat)
    conn.execute("INSERT INTO chat_ajustes (usuario, chat, leido_hasta) VALUES (?, ?, ?) "
                 "ON CONFLICT(usuario, chat) DO UPDATE SET leido_hasta = MAX(leido_hasta, excluded.leido_hasta)",
                 (usuario, chat, hasta))
    return ajustes_chat(conn, usuario, chat)


def silenciados(conn: sqlite3.Connection, usuario: str) -> list[dict[str, Any]]:
    filas = conn.execute("SELECT chat, silenciado_hasta FROM chat_ajustes WHERE usuario = ? AND silenciado_hasta > ? "
                         "ORDER BY chat", (usuario, _ahora())).fetchall()
    salida = []
    for f in filas:
        m = validar_chat(f["chat"])
        if m["solicitud"]:
            nombre, enlace = f"Solicitud #{m['solicitud']}", f"/almacen/solicitudes/{m['solicitud']}"
        else:
            nombre = f"Packing {m['prefijo']}-{m['numero']}"
            enlace = "/fotos-fuentes/plantilla?" + urlencode({"prefijo": m["prefijo"], "numero": m["numero"], "chat": 1})
        salida.append({"chat": f["chat"], "nombre": nombre, "enlace": enlace, "hasta": _silencio(f["silenciado_hasta"])})
    return salida


# --- fotos ------------------------------------------------------------------------------

def url_leido(chat: str, mensaje_id: int) -> str:
    return f"/api/mis-avisos/leido/{quote(chat, safe='')}/{mensaje_id}"


def _url_foto(usuario: str, version: str) -> str:
    return f"/api/mis-avisos/foto/{quote(usuario, safe='')}?v={version}"


def url_foto(conn: sqlite3.Connection, usuario: str) -> Optional[str]:
    f = conn.execute("SELECT version FROM usuario_fotos WHERE usuario = ?", (usuario,)).fetchone()
    return _url_foto(usuario, f["version"]) if f else None


def fotos(conn: sqlite3.Connection) -> dict[str, str]:
    return {f["usuario"]: _url_foto(f["usuario"], f["version"])
            for f in conn.execute("SELECT usuario, version FROM usuario_fotos")}


def abrir_foto(datos: bytes, error: str = "Ese archivo no es una foto JPG, PNG o WEBP.") -> Image.Image:
    """Derecha y sin transparencia. Quien la usa la vuelve a codificar: nunca se guarda lo que mandó el celular (ni la
    ubicación que trae la foto)."""
    try:
        with Image.open(io.BytesIO(datos), formats=("JPEG", "PNG", "WEBP")) as original:
            if original.width * original.height > _MAX_PIXELES:
                raise MisAvisosError("La foto es demasiado grande.")
            img = ImageOps.exif_transpose(original).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise MisAvisosError(error) from exc
    plana = Image.new("RGB", img.size, "white")
    plana.paste(img, mask=img.getchannel("A"))
    return plana


def preparar_foto(datos: bytes, clase: str = "FOTO") -> bytes:
    """La de una persona o un chat, cuadrada y chica; la de fondo (`FONDO`), entera."""
    if not datos or len(datos) > MAX_FOTO_BYTES:
        raise MisAvisosError("La foto no puede pesar más de 5 MB.")
    img = abrir_foto(datos)
    if clase == "FONDO":
        img.thumbnail((_LADO_FONDO, _LADO_FONDO))
    else:
        img = ImageOps.fit(img, (_LADO_FOTO, _LADO_FOTO))
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=85)
    return salida.getvalue()


def guardar_foto(conn: sqlite3.Connection, usuario: str, imagen: bytes) -> str:
    version = hashlib.sha256(imagen).hexdigest()[:12]
    conn.execute("INSERT INTO usuario_fotos (usuario, imagen, version, actualizado_at) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(usuario) DO UPDATE SET imagen = excluded.imagen, version = excluded.version, "
                 "actualizado_at = excluded.actualizado_at", (usuario, imagen, version, _ahora()))
    return _url_foto(usuario, version)


def quitar_foto(conn: sqlite3.Connection, usuario: str) -> None:
    conn.execute("DELETE FROM usuario_fotos WHERE usuario = ?", (usuario,))


def foto(conn: sqlite3.Connection, usuario: str) -> bytes:
    f = conn.execute("SELECT imagen FROM usuario_fotos WHERE usuario = ?", (usuario,)).fetchone()
    if f is None:
        raise FotoNoEncontradaError("Esa persona no tiene foto.")
    return f["imagen"]


# --- imágenes de un chat: solo las ve quien las puso --------------------------------------

def guardar_imagen(conn: sqlite3.Connection, usuario: str, chat: str, clase: str, imagen: bytes) -> None:
    validar_chat(chat)
    conn.execute("INSERT INTO chat_imagenes (usuario, chat, clase, imagen, version) VALUES (?, ?, ?, ?, ?) "
                 "ON CONFLICT(usuario, chat, clase) DO UPDATE SET imagen = excluded.imagen, version = excluded.version",
                 (usuario, chat, clase, imagen, hashlib.sha256(imagen).hexdigest()[:12]))
    if clase == "FONDO":
        personalizar(conn, usuario, chat, {"fondo": "foto"})


def quitar_imagen(conn: sqlite3.Connection, usuario: str, chat: str, clase: str) -> None:
    conn.execute("DELETE FROM chat_imagenes WHERE usuario = ? AND chat = ? AND clase = ?", (usuario, chat, clase))
    if clase == "FONDO":
        conn.execute("UPDATE chat_ajustes SET fondo = NULL WHERE usuario = ? AND chat = ? AND fondo = 'foto'",
                     (usuario, chat))


def imagen(conn: sqlite3.Connection, usuario: str, chat: str, clase: str) -> bytes:
    f = conn.execute("SELECT imagen FROM chat_imagenes WHERE usuario = ? AND chat = ? AND clase = ?",
                     (usuario, chat, clase)).fetchone()
    if f is None:
        raise FotoNoEncontradaError("Ese chat no tiene esa imagen.")
    return f["imagen"]
