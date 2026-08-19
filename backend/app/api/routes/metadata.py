from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.response import success_response
from app.models.metadata import WorkbookMetadata
from app.services import excel_reader, integrity_service

router = APIRouter(prefix="/api/metadata", tags=["metadata"])


@router.get("/workbook")
def workbook(settings: Settings = Depends(get_settings)):
    cache = excel_reader.get_bd_productos_cache(settings)
    health = integrity_service.check_source_health(settings.EXCEL_PATH, compute_hash=True)
    payload = WorkbookMetadata(
        archivo=str(settings.EXCEL_PATH),
        hoja_maestra=excel_reader.SHEET_NAME,
        cantidad_productos=len(cache.rows),
        cantidad_columnas=cache.column_map.total_columns,
        encabezados=[str(h) if h is not None else "" for h in cache.column_map.headers],
        tabla_detectada=cache.tabla_detectada,
        fecha_modificacion=datetime.fromtimestamp(cache.mtime).isoformat(),
        tamano_bytes=cache.size,
        hash_sha256=health.hash_sha256 or "",
        integridad_ok=health.disponible,
    )
    return success_response(payload)
