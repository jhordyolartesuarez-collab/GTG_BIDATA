"""Quién está revisando qué modelo de un packing, en memoria.

Cada pantalla abierta sobre un modelo avisa cada ~20 s; sin aviso por TTL_S el
rastro caduca solo (pestaña cerrada, celular sin señal), así que nunca hay
nada que limpiar a mano. No se guarda en disco ni en la base: es solo un aviso
para que dos personas no revisen lo mismo, no un candado (no bloquea a nadie).
Vive en el proceso del backend; un reinicio lo vacía y se rehace en segundos."""
from __future__ import annotations

import threading
import time

TTL_S = 45.0

_lock = threading.Lock()
# (packing, modelo) -> {usuario: última marca monotónica}
_presencia: dict[tuple[str, str], dict[str, float]] = {}


def marcar(packing: str, modelo: str, usuario: str, *, ahora: float | None = None) -> None:
    ahora = time.monotonic() if ahora is None else ahora
    with _lock:
        _presencia.setdefault((packing, modelo), {})[usuario] = ahora


def salir(packing: str, modelo: str, usuario: str) -> None:
    with _lock:
        usuarios = _presencia.get((packing, modelo))
        if usuarios is not None:
            usuarios.pop(usuario, None)
            if not usuarios:
                del _presencia[(packing, modelo)]


def revisando(packing: str, *, ahora: float | None = None) -> dict[str, list[str]]:
    """{modelo: [usuarios vigentes]} del packing; descarta lo caducado."""
    ahora = time.monotonic() if ahora is None else ahora
    out: dict[str, list[str]] = {}
    with _lock:
        for (pack, modelo), usuarios in list(_presencia.items()):
            for usuario, marca in list(usuarios.items()):
                if ahora - marca > TTL_S:
                    del usuarios[usuario]
            if not usuarios:
                del _presencia[(pack, modelo)]
            elif pack == packing:
                out[modelo] = sorted(usuarios)
    return out
