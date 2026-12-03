"""Tarjetas de los chats (2026-12-03, docs/CHATS.md, parte 3): un repuesto del almacén o un modelo del ZK dentro de un
mensaje. Se busca y se arma aquí; del navegador solo llega cuál es. Queda como estaba al mandarla (sin el stock, que
cambia: para verlo se abre el almacén). Solo lee: nunca toca el XLSM, el ZK ni el kardex."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, DomainError
from app.services import almacen_repuestos_service as almacen, history_db, zk_consulta_service
from app.services.chats_service import ROLES_CHAT_PACKING
from app.utils.normalization import normalize_modelo

TIPOS = ("repuesto", "modelo")
_MAX = 20


class TarjetaError(DomainError):
    codigo = "TARJETA_INVALIDA"
    status_code = 400


def _repuesto(settings: Settings, zk: tuple[dict, dict], f: sqlite3.Row) -> dict[str, Any]:
    detalle = f"Código {f['codigo']}" + (f" · SKU {f['sku']}" if f["sku"] and f["sku"] != f["codigo"] else "")
    return {"tipo": "repuesto", "clave": f["codigo"], "titulo": f["descripcion"], "detalle": detalle,
            **almacen._foto(zk, almacen._skus_con_foto(settings), f["sku"], f["descripcion"])}


def _modelo(settings: Settings, filas: list) -> dict[str, Any]:
    """Un modelo con varias filas solo cuenta lo que es igual en todas: nunca se elige una."""
    def igual(columna: str) -> Optional[str]:
        valores = {str(f.valores.get(columna) or "").strip() for f in filas} - {""}
        return valores.pop() if len(valores) == 1 else None
    codigo = str(filas[0].valores.get("CODIGO") or "").strip()
    fotos = almacen._skus_con_foto(settings)
    skus = sorted({zk_consulta_service.sku_de_fila(f) for f in filas} - {None})
    return {"tipo": "modelo", "clave": codigo, "titulo": codigo,
            "detalle": " · ".join(filter(None, (igual("NOMBRE"), igual("MARCA")))),
            "foto_sku": next((s for s in skus if s in fotos), None), "foto_modelo": None}


def _modelos_del_zk(settings: Settings, user: dict) -> dict:
    if user["role"] not in ROLES_CHAT_PACKING:
        raise AuthorizationError("Tu usuario no consulta los modelos.")
    modelos = almacen._zk(settings)[1]
    if not modelos:
        raise TarjetaError("La lista de modelos no está disponible en este momento. Inténtalo en un rato.")
    return modelos


def _exigir_almacen(user: dict) -> None:
    if user["role"] not in almacen.ROLES_CON_ALMACEN:
        raise AuthorizationError("Tu usuario no entra al almacén de repuestos.")


def buscar(settings: Settings, user: dict, tipo: str, q: str) -> list[dict[str, Any]]:
    """Hasta 20 que tengan todas las palabras."""
    palabras = q.upper().split()
    if not palabras:
        return []
    if tipo == "modelo":
        hallados = []
        for codigo, filas in _modelos_del_zk(settings, user).items():
            texto = f"{codigo} {' '.join(str(f.valores.get('NOMBRE') or '') for f in filas)}".upper()
            if all(p in texto for p in palabras):
                hallados.append((not codigo.startswith(palabras[0]), codigo, filas))
        hallados.sort(key=lambda h: h[:2])  # primero los que empiezan así
        return [_modelo(settings, filas) for _, _, filas in hallados[:_MAX]]
    _exigir_almacen(user)
    zk = almacen._zk(settings)
    # ponytail: LIKE no iguala tildes ni ñ/Ñ; las descripciones del almacén van en mayúsculas sin tildes.
    donde = " AND ".join(["codigo || ' ' || COALESCE(sku, '') || ' ' || descripcion LIKE '%' || ? || '%'"] * len(palabras))
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(f"SELECT * FROM repuestos WHERE activo = 1 AND {donde} ORDER BY descripcion LIMIT {_MAX}",
                             palabras).fetchall()
    return [_repuesto(settings, zk, f) for f in filas]


def resolver(settings: Settings, user: dict, datos: Any) -> Optional[str]:
    """`datos`: lo que eligió la persona ({tipo, clave}). Devuelve lo que se guarda con el mensaje."""
    if datos is None:
        return None
    tipo, clave = (datos.get("tipo"), datos.get("clave")) if isinstance(datos, dict) else (None, None)
    if tipo not in TIPOS or not isinstance(clave, str) or not 0 < len(clave) <= 100:
        raise TarjetaError("Esa tarjeta no es válida.")
    if tipo == "modelo":
        filas = _modelos_del_zk(settings, user).get(normalize_modelo(clave).normalized)
        tarjeta = _modelo(settings, filas) if filas else None
    else:
        _exigir_almacen(user)
        with history_db.session(settings.META_DB_PATH) as conn:
            f = conn.execute("SELECT * FROM repuestos WHERE codigo = ?", (clave,)).fetchone()
        tarjeta = _repuesto(settings, almacen._zk(settings), f) if f else None
    if tarjeta is None:
        raise TarjetaError(f"Ese {tipo} ya no existe.")
    return json.dumps(tarjeta, ensure_ascii=False)
