"""Lectura de BD_PRODUCTOS para el Excel de diseño (Power Query), solo lectura.

Reemplaza el copiar-y-pegar desde la carpeta compartida: diseño pide sus
modelos (o todo lo vigente) y recibe las mismas columnas de la hoja, en el
orden pedido. No escribe nada (ni XLSM, ni ZK, ni base auxiliar).

Autenticación propia: `Authorization: Bearer <LECTURA_DISENO_TOKEN>`. Power
Query no puede llevar la sesión por cookie ni la aprobación de dispositivo.
Sin token configurado el endpoint responde 404 (falla cerrado).
"""
from __future__ import annotations

import hmac
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.services.excel_reader import get_bd_productos_cache
from app.utils.normalization import normalize_modelo

router = APIRouter(prefix="/api/lectura", tags=["lectura-diseno"])


def _token_valido(request: Request, settings: Settings = Depends(get_settings)) -> None:
    esperado = settings.LECTURA_DISENO_TOKEN
    if not esperado:
        raise HTTPException(404, "No encontrado")
    enviado = request.headers.get("authorization", "")
    if not hmac.compare_digest(enviado.encode(), f"Bearer {esperado}".encode()):
        raise HTTPException(401, "Token inválido")


class PeticionLectura(BaseModel):
    modelos: Optional[list[str]] = None  # None = todo lo vigente
    solo_vigente: bool = False


@router.post(
    "/productos",
    dependencies=[Depends(_token_valido), Depends(rate_limit("lectura-diseno", limit=30, window_seconds=60))],
)
def leer_productos(body: PeticionLectura, settings: Settings = Depends(get_settings)):
    cache = get_bd_productos_cache(settings)
    if body.modelos is None:
        filas = [r for r in cache.rows if str(r.values.get("VIGENTE", "")).strip().upper() == "VIGENTE"]
        faltantes: list[str] = []
    else:
        filas, faltantes, vistos = [], [], set()
        for modelo in body.modelos:
            clave = normalize_modelo(modelo).normalized
            if not clave or clave in vistos:
                continue
            vistos.add(clave)
            pos = cache.index_modelo.get(clave)
            (faltantes.append(modelo) if pos is None else filas.append(cache.rows[pos]))
        if body.solo_vigente:
            filas = [r for r in filas if str(r.values.get("VIGENTE", "")).strip().upper() == "VIGENTE"]
    return {
        "total": len(filas),
        "no_encontrados": faltantes,
        "filas": [r.values for r in filas],
    }
