"""Pantalla «Usuarios» (2026-12-02): ver usuarios, cambiar rol, activar o
desactivar y dar o quitar permisos. Solo toca la base auxiliar; nunca muestra
ni fija contraseñas. Ver docs/MANUAL_TECNICO_GTG_BIDATA.md, sección 11.

Las reglas viven aquí (la interfaz solo pinta `bloqueo`):
- siempre queda al menos un ADMINISTRADOR activo;
- nadie cambia su propio rol ni se activa/desactiva;
- el administrador principal (`history_db.ADMIN_USERNAME`) no se cambia desde
  la web: es el único que administra dispositivos;
- cada cambio deja su fila en `usuario_eventos`, en la MISMA transacción.

Cada cambio abre con `BEGIN IMMEDIATE` y vuelve a comprobar que quien lo pide
sigue siendo administrador: dos administradores que se quitan el rol a la vez
van en fila, y el segundo ya no puede.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator, Optional

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, UsuarioOperationError
from app.services import auth_service, history_db, permisos_service

ADMIN = "ADMINISTRADOR"
MAX_EVENTOS = 100
#: La app abierta pregunta algo cada 15 s y la sesión lo anota una vez por minuto.
EN_LINEA = timedelta(minutes=3)


#: Los permisos que ofrece la pantalla, en palabras simples. Todo permiso vigente va aquí (hay una prueba).
PERMISOS_VISIBLES: dict[str, str] = {
    "ALMACEN_REPUESTOS": "Encargado del almacén: registra ingresos, salidas y ajustes, y atiende las solicitudes.",
    "MASCOTA": "Ve la mascota, que explica errores y responde en «Escríbeme». Nunca guarda.",
    "MASCOTA_ARCHIVOS": "La mascota además lee el código y los documentos del sistema para responder.",
}


def _bloqueo(username: str, actor: str) -> Optional[str]:
    """Por qué `actor` no puede cambiar el rol ni el acceso de `username`."""
    if username.upper() == actor.upper():
        return "Es tu usuario: tu rol y tu acceso los cambia otro administrador."
    if username.upper() == history_db.ADMIN_USERNAME:
        return "Es el administrador principal: su rol y su acceso no se cambian desde la web."
    return None


def _publico(conn: sqlite3.Connection, fila: sqlite3.Row, actor: str) -> dict[str, Any]:
    """Nunca la contraseña, su hash ni su sal."""
    visto = conn.execute("SELECT MAX(last_access_at) FROM sessions WHERE username = ?", (fila["username"],)).fetchone()[0]
    return {
        "username": fila["username"], "role": fila["role"], "activo": bool(fila["active"]),
        "ultimo_ingreso": fila["last_login_at"], "visto": visto,
        "en_linea": visto is not None and visto > (datetime.now() - EN_LINEA).isoformat(),
        "creado_at": fila["created_at"],
        "permisos": [p for p in permisos_service.de_usuario(conn, fila["username"]) if p in PERMISOS_VISIBLES],
        "bloqueo": _bloqueo(fila["username"], actor),
    }


def listar(conn: sqlite3.Connection, actor: str) -> dict[str, Any]:
    filas = conn.execute("SELECT * FROM users ORDER BY active DESC, username COLLATE NOCASE").fetchall()
    eventos = conn.execute(
        "SELECT usuario, evento, detalle, actor, creado_at FROM usuario_eventos ORDER BY id DESC LIMIT ?",
        (MAX_EVENTOS,),
    ).fetchall()
    return {
        "usuarios": [_publico(conn, f, actor) for f in filas],
        "roles": [{"id": r, "descripcion": d} for r, d in auth_service.ROLES.items()],
        "permisos": [{"id": p, "descripcion": d} for p, d in PERMISOS_VISIBLES.items()],
        "eventos": [dict(e) for e in eventos],
    }


@contextmanager
def _cambio(settings: Settings, actor: str, username: str) -> Iterator[tuple[sqlite3.Connection, sqlite3.Row]]:
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("BEGIN IMMEDIATE")
        quien = auth_service.get_user(conn, actor)
        if quien is None or not quien["active"] or quien["role"] != ADMIN:
            raise AuthorizationError("Ya no eres administrador: este cambio no se hizo.")
        fila = auth_service.get_user(conn, username)
        if fila is None:
            raise UsuarioOperationError(f"El usuario '{username}' no existe.")
        yield conn, fila
        # Después del cambio y antes de confirmar: si no queda ninguno, se deshace todo.
        if conn.execute("SELECT 1 FROM users WHERE role = ? AND active = 1", (ADMIN,)).fetchone() is None:
            raise UsuarioOperationError("Debe quedar al menos un administrador activo: este cambio no se hizo.")


def _exigir_cambiable(fila: sqlite3.Row, actor: str) -> None:
    motivo = _bloqueo(fila["username"], actor)
    if motivo:
        raise UsuarioOperationError(motivo)


def _registrar(conn: sqlite3.Connection, usuario: str, evento: str, detalle: Optional[str], actor: str) -> None:
    conn.execute(
        "INSERT INTO usuario_eventos (usuario, evento, detalle, actor, creado_at) VALUES (?, ?, ?, ?, ?)",
        (usuario, evento, detalle, actor, datetime.now().isoformat()),
    )


def _despues(conn: sqlite3.Connection, username: str, actor: str) -> dict[str, Any]:
    return _publico(conn, auth_service.get_user(conn, username), actor)


def cambiar_rol(settings: Settings, *, actor: str, username: str, rol: str) -> dict[str, Any]:
    if rol not in auth_service.ROLES:
        raise UsuarioOperationError(f"El rol '{rol}' no existe.")
    with _cambio(settings, actor, username) as (conn, fila):
        _exigir_cambiable(fila, actor)
        nombre = fila["username"]
        if fila["role"] != rol:
            auth_service.set_role(conn, nombre, rol)
            # Cada celular guarda el rol con que se suscribió: sin esto, quien deja de
            # ser administrador seguiría recibiendo los avisos de administración.
            conn.execute("UPDATE web_push_subscriptions SET rol = ? WHERE usuario = ?", (rol, nombre))
            _registrar(conn, nombre, "ROL", f"{fila['role']} -> {rol}", actor)
        return _despues(conn, nombre, actor)


def cambiar_activo(settings: Settings, *, actor: str, username: str, activo: bool) -> dict[str, Any]:
    with _cambio(settings, actor, username) as (conn, fila):
        _exigir_cambiable(fila, actor)
        nombre = fila["username"]
        if bool(fila["active"]) != activo:
            auth_service.set_active(conn, nombre, activo)
            if not activo:
                conn.execute("DELETE FROM sessions WHERE username = ?", (nombre,))
                conn.execute("DELETE FROM web_push_subscriptions WHERE usuario = ?", (nombre,))
            _registrar(conn, nombre, "ACTIVADO" if activo else "DESACTIVADO", None, actor)
        return _despues(conn, nombre, actor)


def cambiar_permiso(settings: Settings, *, actor: str, username: str, permiso: str, otorgado: bool) -> dict[str, Any]:
    if permiso not in PERMISOS_VISIBLES:
        raise UsuarioOperationError(f"El permiso '{permiso}' no existe.")
    with _cambio(settings, actor, username) as (conn, fila):
        nombre = fila["username"]
        if otorgado:
            cambio = permisos_service.otorgar(conn, nombre, permiso, por=actor)
        else:
            cambio = permisos_service.revocar(conn, nombre, permiso)
        if cambio:
            _registrar(conn, nombre, "PERMISO_OTORGADO" if otorgado else "PERMISO_REVOCADO", permiso, actor)
        return _despues(conn, nombre, actor)
