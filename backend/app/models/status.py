"""Estado técnico (Etapa 6, sección 29 del encargo). Solo para administrador
-- aun así, nunca expone hash completo ni ruta absoluta completa, solo el
nombre de archivo y un prefijo corto del hash (suficiente para que un
administrador confirme "es el mismo archivo de siempre" sin poder reconstruir
la ruta del servidor a partir de la respuesta)."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class SourceStatus(BaseModel):
    nombre_archivo: str
    disponible: bool
    bloqueado_por_otro_proceso: Optional[bool] = None
    fecha_modificacion: Optional[str] = None
    hash_prefijo: Optional[str] = None


class TechnicalStatus(BaseModel):
    backend_disponible: bool = True
    version_backend: str
    excel_principal: SourceStatus
    excel_zk: SourceStatus
    modo_solo_lectura: bool
    write_enabled: bool
    allow_original_replacement: bool
    dry_run: bool
    commit_habilitado: bool = False
    cache_bd_productos_activa: bool
    cache_zk_activa: bool
    locks_activos: int
    ultima_operacion: Optional[str] = None
    ultima_operacion_estado: Optional[str] = None
