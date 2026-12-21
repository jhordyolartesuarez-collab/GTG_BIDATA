"""Operaciones con la PC apagada (2026-12-21; docs/OPERACIONES.md, «Sin PC»): deja en Supabase una copia de lo que
muestran sus pantallas. Lo que registran sin la PC vuelve por el buzón (`supabase_buzon`, tipo DESCARGA).

- `lectores_operaciones`: quiénes entran hoy a Operaciones. Quitarle el rol o el acceso a alguien lo saca de aquí.
- `operaciones_copia`: `tablero` (lo mismo que `operaciones_service.tablero`) y, por packing de la agenda, sus cajas
  pesadas y su contenido. Sin fotos ni documentos.
- Solo sube lo que cambió, y primero escribe y después borra lo que sobra: a esta PC le cortan la corriente, y la copia
  nunca puede quedar vacía a medias.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Optional

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.services import descarga_contenedores_service as dc
from app.services import history_db
from app.services import operaciones_service as op

logger = get_logger()

ROLES = ("ADMINISTRADOR", "OPERACIONES")
_EXTRAS = ("pesadas", "total_pesadas", "contenido")
_POR_LOTE = 10
_firma: Optional[str] = None
_subido: dict[str, str] = {}  # clave -> huella de lo último que quedó en Supabase


def _huella(datos) -> str:
    return hashlib.sha256(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()


def lectores(settings: Settings) -> list[str]:
    """Los mismos que deja pasar `deps.require_operaciones`, como los conoce Supabase (`supabase_lectura.correo`)."""
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(f"SELECT username FROM users WHERE active = 1 AND debe_cambiar_password = 0 AND role IN "
                             f"({', '.join('?' * len(ROLES))})", ROLES).fetchall()
    return sorted(f["username"].strip().lower() for f in filas)


def _firma_actual(settings: Settings, usuarios: list[str]) -> str:
    """Cambia cuando cambia algo de lo que se copia. Barata: se mira en cada vuelta del buzón."""
    hoy = op._ahora().date().isoformat()
    return _huella([hoy, dc._firma(dc._config(settings)["source_excel"]), usuarios, op._registros(settings),
                    op._fechas_calidad(settings, dc.libro(settings), hoy)])


def filas(settings: Settings) -> dict[str, dict]:
    t = op.tablero(settings)
    t.pop("ahora")
    hace30 = (date.fromisoformat(t["hoy"]) - timedelta(days=30)).isoformat()
    out = {}
    for p in [*t["packings"], *t["otros"]]:
        if p["estado"] in ("PENDIENTE", "EN_CURSO") or (p["fecha_descarga"] or "") >= hace30:
            d = op.detalle(settings, p["packing_id"])
            out[p["packing_id"]] = {k: d[k] for k in _EXTRAS}
    return {**out, "tablero": t}  # el tablero al final: cuando llega, sus detalles ya están


def _lista(valores) -> str:
    return "not.in.(" + ",".join(f'"{v}"' for v in valores) + ")"


def copiar(settings: Settings, c: httpx.Client) -> int:
    """Deja la copia al día. Devuelve cuántas filas subió (0: nada cambió)."""
    global _firma
    usuarios = lectores(settings)
    firma = _firma_actual(settings, usuarios)
    if firma == _firma:
        return 0
    fusionar = {"Prefer": "resolution=merge-duplicates,return=minimal"}
    # Primero quién deja de verla; siempre queda al menos un administrador.
    c.delete("/rest/v1/lectores_operaciones", params={"usuario": _lista(usuarios)}).raise_for_status()
    c.post("/rest/v1/lectores_operaciones", json=[{"usuario": u} for u in usuarios], headers=fusionar).raise_for_status()
    copia = filas(settings)
    huellas = {k: _huella(v) for k, v in copia.items()}
    cambiadas = [k for k in copia if _subido.get(k) != huellas[k]]
    ahora = op._ahora().astimezone().isoformat()
    for i in range(0, len(cambiadas), _POR_LOTE):
        lote = cambiadas[i:i + _POR_LOTE]
        c.post("/rest/v1/operaciones_copia", headers=fusionar,
               json=[{"clave": k, "datos": copia[k], "actualizado_at": ahora} for k in lote]).raise_for_status()
        _subido.update({k: huellas[k] for k in lote})
    c.delete("/rest/v1/operaciones_copia", params={"clave": _lista(copia)}).raise_for_status()
    for k in set(_subido) - set(copia):
        del _subido[k]
    _firma = firma
    if cambiadas:
        logger.info("Operaciones sin PC: %d filas copiadas a Supabase.", len(cambiadas))
    return len(cambiadas)
