"""Borradores de ficha por usuario (2026-09-19). Solo escribe en la base
auxiliar (`product_drafts`); nunca toca el Excel ni `operations`."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime


def listar(conn: sqlite3.Connection, usuario: str) -> list[dict]:
    filas = conn.execute(
        "SELECT modelo, form_json, origen, hora FROM product_drafts WHERE usuario = ?", (usuario,)
    ).fetchall()
    return [
        {"modelo": f["modelo"], "form": json.loads(f["form_json"]), "origen": f["origen"], "hora": f["hora"]}
        for f in filas
    ]


def guardar(conn: sqlite3.Connection, usuario: str, modelo: str, form: dict[str, str], origen: str) -> None:
    conn.execute(
        "INSERT INTO product_drafts (usuario, modelo, form_json, origen, hora) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(usuario, modelo) DO UPDATE SET form_json = excluded.form_json, "
        "origen = excluded.origen, hora = excluded.hora",
        (usuario, modelo, json.dumps(form, ensure_ascii=False), origen, datetime.now().isoformat()),
    )


def descartar(conn: sqlite3.Connection, usuario: str, modelo: str) -> None:
    conn.execute("DELETE FROM product_drafts WHERE usuario = ? AND modelo = ?", (usuario, modelo))


def version_productiva(conn: sqlite3.Connection) -> str:
    """Marca del ultimo reemplazo real: cambia cuando CUALQUIER dispositivo
    guarda, y es lo que los demas comparan para refrescar sus datos."""
    fila = conn.execute("SELECT MAX(fin) AS v FROM operations WHERE replacement_performed = 1").fetchone()
    return fila["v"] or ""
