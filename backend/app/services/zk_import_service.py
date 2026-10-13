"""Importar el Excel del ZK desde la interfaz (reemplaza copiarlo a mano a la carpeta del servidor).

Valida el .xlsx (mismo guard de las importaciones), exige las hojas/encabezados que el sistema ya lee,
respalda el ZK vigente, reemplaza `ZK_PATH` de forma atomica y recarga las caches. No toca el XLSM.
"""
from __future__ import annotations

import io
import os
from datetime import datetime
from pathlib import Path

import openpyxl

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.logging import get_logger
from app.services import vigente_service, xlsx_import_guard, zk_consulta_service

logger = get_logger()

#: hoja -> encabezados que el resto del sistema necesita (ver zk_consulta_service / vigente_service).
_REQUERIDOS = {
    "TOTAL_ZK": {"CODIGO", "ESTADO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN"},
    "SISTEMAS": {"modelo", "sku", "Cod_Familia", "CodSub"},
}
#: un ZK nuevo con menos de esta fraccion de las filas del vigente se rechaza (archivo equivocado/recortado).
_MIN_FRACCION = 0.5


class ZkImportError(DomainError):
    codigo = "ZK_IMPORT_RECHAZADO"
    status_code = 400


def _inspeccionar(contenido: bytes) -> dict[str, int]:
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    try:
        filas: dict[str, int] = {}
        for hoja, requeridos in _REQUERIDOS.items():
            if hoja not in wb.sheetnames:
                raise ZkImportError(f"Al archivo le falta la hoja '{hoja}'. ¿Es el Excel del ZK correcto?")
            it = wb[hoja].iter_rows(values_only=True)
            encabezados = {str(h).strip() for h in (next(it, ()) or ()) if h is not None}
            faltan = sorted(requeridos - encabezados)
            if faltan:
                raise ZkImportError(f"En la hoja '{hoja}' faltan las columnas: {', '.join(faltan)}.")
            filas[hoja] = sum(1 for r in it if r and any(v is not None for v in r))
            if filas[hoja] == 0:
                raise ZkImportError(f"La hoja '{hoja}' no tiene filas.")
        return filas
    finally:
        wb.close()


def importar(settings: Settings, contenido: bytes, *, usuario: str) -> dict:
    xlsx_import_guard.validar(contenido, estricto=False)  # el ZK trae formulas/vinculos; se lee con data_only
    nuevas = _inspeccionar(contenido)

    destino: Path = settings.ZK_PATH
    previas = None
    if destino.exists():
        previas = _inspeccionar(destino.read_bytes())
        if nuevas["TOTAL_ZK"] < previas["TOTAL_ZK"] * _MIN_FRACCION:
            raise ZkImportError(
                f"El archivo trae {nuevas['TOTAL_ZK']} filas en TOTAL_ZK y el vigente tiene {previas['TOTAL_ZK']}. "
                "Parece incompleto; no se reemplazó nada."
            )
        respaldos = destino.parent / "zk_respaldos"
        respaldos.mkdir(exist_ok=True)
        respaldo = respaldos / f"{destino.stem}_{datetime.now():%Y%m%d_%H%M%S}{destino.suffix}"
        respaldo.write_bytes(destino.read_bytes())

    temporal = destino.with_name(f"{destino.stem}.importando{destino.suffix}")
    temporal.write_bytes(contenido)
    os.replace(temporal, destino)  # atomico en el mismo directorio

    vigente_service.invalidate_cache()
    zk_consulta_service.invalidate_cache()
    logger.info("ZK importado por %s: %s", usuario, nuevas)
    return {"filas_total_zk": nuevas["TOTAL_ZK"], "filas_sistemas": nuevas["SISTEMAS"],
            "filas_total_zk_anterior": previas["TOTAL_ZK"] if previas else None, "respaldo_creado": previas is not None}
