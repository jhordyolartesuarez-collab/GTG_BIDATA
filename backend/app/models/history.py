"""Modelos de consulta del historial externo (Etapa 6, sucesor de LOG_GESTION
-- ver docs/EXTERNAL_AUDIT_LOG.md). Solo lectura sobre `history_db`."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel


class OperationSummary(BaseModel):
    operation_id: str
    batch_id: Optional[str] = None
    preview_id: Optional[str] = None
    usuario: str
    modo: str
    inicio: str
    fin: Optional[str] = None
    estado: str
    altas: int
    actualizaciones: int
    sin_cambios: int
    bloqueados: int
    celdas_modificadas: int
    celdas_borradas: int
    dry_run: bool
    write_enabled: bool
    replacement_performed: bool
    rollback_performed: bool
    error: Optional[str] = None


class PagedOperations(BaseModel):
    items: list[OperationSummary]
    page: int
    page_size: int
    total_items: int
    total_pages: int


class OperationEvent(BaseModel):
    estado: str
    timestamp: str
    detalle: Optional[Any] = None


class ProductChangeEntry(BaseModel):
    modelo: Optional[str] = None
    sku: Optional[str] = None
    fila: Optional[int] = None
    columna: Optional[str] = None
    encabezado: Optional[str] = None
    valor_anterior: Optional[str] = None
    valor_nuevo: Optional[str] = None
    tipo_cambio: Optional[str] = None
    calculado: bool = False
    timestamp: str


class OperationDetail(BaseModel):
    operacion: OperationSummary
    eventos: list[OperationEvent]
    cambios: list[ProductChangeEntry]
    errores: list[str]
    advertencias: list[str]
