"""Modelos de la exportación XLSX (fase 2026-08-25)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

SelectionMode = Literal["SELECCIONADOS", "TODOS_LOS_ENCONTRADOS"]


class ExportFilters(BaseModel):
    """Los MISMOS filtros del listado. Se declaran aquí explícitamente en vez
    de aceptar un diccionario libre: un campo desconocido debe ser un 422, no
    algo que el servidor pase a una consulta sin mirarlo."""

    marca: Optional[str] = None
    familia: Optional[str] = None
    subfamilia: Optional[str] = None
    l_negocio: Optional[str] = None
    ft_web_actual: Optional[str] = None
    vigente_actual: Optional[str] = None
    con_errores: Optional[bool] = None
    pendiente: Optional[list[str]] = None
    q: Optional[str] = None
    q_campo: Optional[Literal["modelo", "sku"]] = None


class ExportRequest(BaseModel):
    selection_mode: SelectionMode
    #: Modelos a exportar cuando `selection_mode == "SELECCIONADOS"`. Son
    #: REFERENCIAS, no datos: el servidor busca cada uno primero en el libro
    #: real y, si no está, en ZK_ORDENAMIENTO.xlsx (ALTA DESDE ZK) -- rechaza
    #: los que no aparezcan en ninguno de los dos. Nunca se aceptan filas
    #: completas del cliente.
    identificadores: Optional[list[str]] = Field(default=None, max_length=20000)
    filtros: ExportFilters = Field(default_factory=ExportFilters)
    #: Etiqueta del conjunto de trabajo del navegador. Solo se registra para
    #: poder rastrear de dónde salió la exportación; no autoriza nada.
    workspace_id: Optional[str] = Field(default=None, max_length=64)


class ExportRowSummary(BaseModel):
    posicion: int
    modelo: str
    sku: str
    excel_row: int
    n_orden: Optional[str] = None
    row_fingerprint: str


class ExportSummary(BaseModel):
    """Lo que se devuelve al LISTAR exportaciones. Nunca incluye el archivo ni
    los valores exportados: el archivo no se guarda en SQLite (sección 28)."""

    export_id: str
    usuario: str
    created_at: str
    expires_at: str
    file_name: str
    total_rows: int
    estado: str
    selection_mode: str
    filters_summary: Optional[str] = None
    reimported_at: Optional[str] = None
    #: Huella CORTA del origen, nunca el SHA-256 completo (mismo criterio que
    #: la metadata del dashboard: la interfaz no muestra hashes completos).
    source_fingerprint: str
