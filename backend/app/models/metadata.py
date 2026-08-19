from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


class SourceHealth(BaseModel):
    ruta: str
    disponible: bool
    bloqueado_por_otro_proceso: Optional[bool] = None
    tamano_bytes: Optional[int] = None
    fecha_modificacion: Optional[str] = None
    hash_sha256: Optional[str] = None
    error: Optional[str] = None


class HealthStatus(BaseModel):
    estado: Literal["ok", "degradado"]
    modo: str = "solo_lectura"
    excel_principal: SourceHealth
    excel_zk: SourceHealth
    cache_activa: bool
    timestamp: str


class WorkbookMetadata(BaseModel):
    archivo: str
    hoja_maestra: str
    cantidad_productos: int
    cantidad_columnas: int
    encabezados: list[str]
    tabla_detectada: Optional[str] = None
    fecha_modificacion: str
    tamano_bytes: int
    hash_sha256: str
    integridad_ok: bool
