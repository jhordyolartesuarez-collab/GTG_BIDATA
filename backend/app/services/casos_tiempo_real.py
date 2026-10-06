"""Tiempo real de los casos de Fotos de fuentes (Fase 4, 2026-10-06;
docs/CASOS_FOTOS_FUENTES.md). Server-Sent Events, la misma tecnología que ya
usa Fichas TOGroup (y que ya funciona a través de Tailscale Funnel).

Cómo evita el sondeo agresivo: el NAVEGADOR no pregunta nada; mantiene una
sola conexión abierta y el servidor empuja SOLO cuando hay algo nuevo. Dentro
del servidor, cada escritura de un caso sube un contador en memoria
(`avisar_cambio`); el stream mira ese contador cada medio segundo (gratis) y
solo consulta la base cuando cambió, más una consulta de respaldo cada 10 s.
Un latido (comentario SSE) cada 15 s mantiene viva la conexión y permite
detectar una caída.

Cómo evita duplicados y pérdidas: cada evento sale con `id:` = el id de
`caso_eventos` (creciente). Al reconectar, el navegador manda solo el último
que recibió (`Last-Event-ID`) y el stream sigue desde ahí: lo que pasó
mientras no había red llega una sola vez; el cliente igual descarta un id que
ya tiene. `retry: 3000` le dice al navegador que reintente cada 3 s.

Presencia ("MLUIS está escribiendo"): en memoria, sin base ni auditoría, con
vencimiento de 8 s; se reenvía cuando cambia.

El backend corre como UN solo proceso (ver docs/DASHBOARD_REMOTE_OPTIMIZATION.md);
con varios, el contador en memoria no se compartiría, pero la consulta de
respaldo cada 10 s seguiría entregando todo (más tarde, nunca perdido).
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import AsyncIterator, Optional

from app.services import history_db

#: Cada cuánto el stream mira el contador en memoria (s).
_MIRAR_CADA = 0.5
#: Consulta a la base aunque el contador no haya cambiado (s): respaldo.
_RESPALDO_CADA = 10.0
_LATIDO_CADA = 15.0
#: Una conexión dura esto como máximo; el navegador reconecta solo y sigue
#: desde el último id: no se pierde nada y se vuelve a validar la sesión.
DURACION_MAXIMA = 300.0
#: Vencimiento de "está escribiendo".
_PRESENCIA_SEG = 8.0

_lock = threading.Lock()
_contador = 0
_presencia: dict[int, dict[str, float]] = {}
_contador_presencia = 0


def avisar_cambio() -> None:
    """Llamar DESPUÉS de confirmar una escritura de un caso."""
    global _contador
    with _lock:
        _contador += 1


def _leer_contadores() -> tuple[int, int]:
    with _lock:
        return _contador, _contador_presencia


def marcar_presencia(caso_id: int, usuario: str, escribiendo: bool) -> None:
    global _contador_presencia
    with _lock:
        actuales = _presencia.setdefault(caso_id, {})
        antes = set(actuales)
        if escribiendo:
            actuales[usuario] = time.monotonic() + _PRESENCIA_SEG
        else:
            actuales.pop(usuario, None)
        if set(actuales) != antes:
            _contador_presencia += 1


def presencia(caso_id: int) -> list[str]:
    global _contador_presencia
    ahora = time.monotonic()
    with _lock:
        actuales = _presencia.get(caso_id, {})
        vencidos = [u for u, hasta in actuales.items() if hasta <= ahora]
        for u in vencidos:
            del actuales[u]
        if vencidos:
            _contador_presencia += 1
        return sorted(actuales)


def ultimo_evento_id(db_path: Path, caso_id: Optional[int] = None) -> int:
    with history_db.session(db_path) as conn:
        if caso_id is None:
            fila = conn.execute("SELECT MAX(id) FROM caso_eventos").fetchone()
        else:
            fila = conn.execute("SELECT MAX(id) FROM caso_eventos WHERE caso_id = ?", (caso_id,)).fetchone()
    return int(fila[0] or 0)


def eventos_desde(db_path: Path, desde: int, caso_id: Optional[int] = None, limite: int = 200) -> list[dict]:
    """Eventos con id > `desde` (en orden), del caso o de todos. Es la misma
    fila de auditoría que guarda el servicio: nada se arma aparte."""
    with history_db.session(db_path) as conn:
        if caso_id is None:
            filas = conn.execute(
                "SELECT e.*, c.modelo, c.packing_id, c.estado AS estado_caso FROM caso_eventos e "
                "JOIN casos c ON c.id = e.caso_id WHERE e.id > ? ORDER BY e.id LIMIT ?", (desde, limite),
            ).fetchall()
        else:
            filas = conn.execute(
                "SELECT e.*, c.modelo, c.packing_id, c.estado AS estado_caso FROM caso_eventos e "
                "JOIN casos c ON c.id = e.caso_id WHERE e.id > ? AND e.caso_id = ? ORDER BY e.id LIMIT ?",
                (desde, caso_id, limite),
            ).fetchall()
    return [evento_publico(f) for f in filas]


def evento_publico(fila) -> dict:
    """Forma única de un evento hacia el navegador (detalle y stream)."""
    claves = fila.keys()
    return {
        "id": fila["id"],
        "caso_id": fila["caso_id"],
        "tipo": fila["tipo"],
        "accion": fila["accion"],
        "usuario": fila["usuario"],
        "creado_at": fila["creado_at"],
        "estado_anterior": fila["estado_anterior"],
        "estado_nuevo": fila["estado_nuevo"],
        "comentario": fila["comentario"],
        "cambios": json.loads(fila["cambios_json"]) if fila["cambios_json"] else None,
        "menciones": json.loads(fila["menciones_json"]) if fila["menciones_json"] else [],
        **({"modelo": fila["modelo"], "packing_id": fila["packing_id"], "estado_caso": fila["estado_caso"]}
           if "modelo" in claves else {}),
    }


def _mensaje(evento: dict) -> str:
    return f"id: {evento['id']}\nevent: caso\ndata: {json.dumps(evento, ensure_ascii=False)}\n\n"


async def stream(
    db_path: Path, *, caso_id: Optional[int], desde: Optional[int], duracion_maxima: float = DURACION_MAXIMA,
) -> AsyncIterator[str]:
    """Generador SSE. `desde`: último id que el cliente ya tiene (de
    `Last-Event-ID` al reconectar, o del detalle que acaba de cargar). Sin
    `desde`, solo lo que pase a partir de ahora."""
    ultimo = desde if desde is not None else await asyncio.to_thread(ultimo_evento_id, db_path, caso_id)
    yield "retry: 3000\n\n"
    visto, visto_presencia = -1, -1
    ultima_presencia: list[str] | None = None
    inicio = respaldo = latido = time.monotonic()
    while time.monotonic() - inicio < duracion_maxima:
        contador, contador_presencia = _leer_contadores()
        ahora = time.monotonic()
        if contador != visto or ahora - respaldo >= _RESPALDO_CADA:
            visto, respaldo = contador, ahora
            while True:  # puede haber más de 200 pendientes tras una desconexión larga
                nuevos = await asyncio.to_thread(eventos_desde, db_path, ultimo, caso_id)
                for evento in nuevos:
                    ultimo = evento["id"]
                    yield _mensaje(evento)
                if len(nuevos) < 200:
                    break
            latido = ahora
        if caso_id is not None:
            actuales = presencia(caso_id)
            if contador_presencia != visto_presencia or actuales != ultima_presencia:
                visto_presencia = contador_presencia
                if actuales != ultima_presencia:
                    ultima_presencia = actuales
                    datos = json.dumps({"caso_id": caso_id, "usuarios": actuales}, ensure_ascii=False)
                    yield f"event: presencia\ndata: {datos}\n\n"
                    latido = ahora
        if ahora - latido >= _LATIDO_CADA:
            latido = ahora
            yield ": latido\n\n"
        await asyncio.sleep(_MIRAR_CADA)
