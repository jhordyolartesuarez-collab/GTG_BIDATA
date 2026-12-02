"""Permisos funcionales por usuario (Fase 3, 2026-10-06).

El ROL (`users.role`: ADMINISTRADOR / CONTROL_CALIDAD) sigue decidiendo qué
pantallas y endpoints alcanza cada usuario -- nada de eso cambia aquí. Un
permiso funcional es una autoridad DENTRO de una función que ese rol ya
alcanza: no abre ninguna ruta nueva ni convierte a nadie en administrador.

Catálogo cerrado (`PERMISOS`): un nombre fuera del catálogo se rechaza, así
un error de tipeo nunca otorga ni revoca algo en silencio. Se otorgan y
revocan desde los scripts locales (`backend/scripts/crear_usuario.py`,
`backend/scripts/permisos_usuario.py`) y, desde el 2026-12-02 por decisión de
Jhordy, también en la pantalla «Usuarios» (`usuarios_service`, solo
ADMINISTRADOR y con registro).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

#: Permiso -> qué habilita, en palabras del encargo.
PERMISOS: dict[str, str] = {
    "AUTORIDAD_CASOS": (
        "Autoridad final en los casos de Fotos de fuentes: evalúa observaciones, decide solución "
        "en la misma sede o movimiento entre ATE CENTRAL y CANGALLO, aprueba movimientos, da el "
        "visto bueno final al informe y decide el cierre o tratamiento de cada caso."
    ),
    "INFORMES_OT": (
        "Informes de los casos de Fotos de fuentes (JSERNA, Fase 4): registra la solución propuesta y "
        "la aplicada, el número de Orden de Trabajo del otro sistema (o que el caso no lleva OT) y "
        "envía el informe al visto bueno."
    ),
    "ALMACEN_REPUESTOS": (
        "Encargado del almacén de repuestos (JSERNA, 2026-10-22): registra ingresos, salidas, ajustes, "
        "anulaciones y altas de repuestos, y atiende (aprueba, rechaza, entrega) las solicitudes."
    ),
    "MASCOTA": (
        "Mascota de la interfaz (piloto, 2026-10-23; ver docs/MASCOTA.md): ve la mascota que revisa cada "
        "pantalla, explica los errores que la propia pantalla ya muestra y entiende pedidos escritos (bot de reglas, "
        "sin IA, y con Gemini si `MASCOTA_GEMINI_API_KEY` está puesta) con el poder del rol de quien escribe. "
        "Nunca guarda por su cuenta."
    ),
    "MASCOTA_ARCHIVOS": (
        "La mascota con Gemini además lee y busca en el código y la documentación del sistema (solo "
        "backend/app, frontend/src y docs; nunca datos, .env ni logs). Solo lectura. Piloto: JOLARTE."
    ),
}


#: Siguen en la base y en el catálogo, pero ya no habilitan nada desde que se
#: quitaron los casos (2026-12-01): la pantalla «Usuarios» no los ofrece.
SIN_EFECTO = frozenset({"AUTORIDAD_CASOS", "INFORMES_OT"})


class PermisoError(ValueError):
    """Permiso desconocido o usuario inexistente. Mensaje en español."""


def _validar(conn: sqlite3.Connection, username: str, permiso: str) -> str:
    if permiso not in PERMISOS:
        raise PermisoError(f"Permiso desconocido '{permiso}'. Disponibles: {', '.join(sorted(PERMISOS))}.")
    fila = conn.execute("SELECT username FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
    if fila is None:
        raise PermisoError(f"El usuario '{username}' no existe.")
    return fila["username"]  # el nombre tal cual está en `users`


def otorgar(conn: sqlite3.Connection, username: str, permiso: str, *, por: str) -> bool:
    """Devuelve False si ya lo tenía (idempotente: nunca duplica)."""
    username = _validar(conn, username, permiso)
    cur = conn.execute(
        "INSERT OR IGNORE INTO permisos_funcionales (username, permiso, otorgado_at, otorgado_por) "
        "VALUES (?, ?, ?, ?)",
        (username, permiso, datetime.now().isoformat(), por),
    )
    return cur.rowcount > 0


def revocar(conn: sqlite3.Connection, username: str, permiso: str) -> bool:
    username = _validar(conn, username, permiso)
    cur = conn.execute(
        "DELETE FROM permisos_funcionales WHERE username = ? AND permiso = ?", (username, permiso),
    )
    return cur.rowcount > 0


def de_usuario(conn: sqlite3.Connection, username: str) -> list[str]:
    """Solo permisos del catálogo vigente (uno retirado del código deja de
    contar aunque siga escrito en la base)."""
    filas = conn.execute(
        "SELECT permiso FROM permisos_funcionales WHERE username = ? ORDER BY permiso", (username,),
    ).fetchall()
    return [f["permiso"] for f in filas if f["permiso"] in PERMISOS]


def tiene(conn: sqlite3.Connection, username: str, permiso: str) -> bool:
    return permiso in PERMISOS and conn.execute(
        "SELECT 1 FROM permisos_funcionales WHERE username = ? AND permiso = ?", (username, permiso),
    ).fetchone() is not None
