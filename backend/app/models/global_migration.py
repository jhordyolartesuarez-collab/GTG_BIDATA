"""Modelos de la migración global de columnas calculadas (CJ/CK/CL).

Ninguno de estos modelos transporta rutas del servidor, hashes completos,
tokens ni texto de excepciones: la interfaz solo ve alias de archivo, hashes
abreviados y estados. La traducción de errores sigue viviendo en
`save_error_catalog.py` -- aquí no se duplica ninguna.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

#: Estados de una operación GLOBAL_CALCULATED_COLUMNS_MIGRATION. Los tres
#: últimos NO son alcanzables en esta fase: no existe endpoint que los emita.
ESTADOS = (
    "AUDIT_STARTED",
    "AUDIT_COMPLETED",
    "BLOCKED",
    "PLAN_CREATED",
    "TEMP_CREATED",
    "VALUES_WRITTEN",
    "TEMP_VERIFIED",
    "READY_FOR_MANUAL_VALIDATION",
    "MANUAL_VALIDATION_APPROVED",
    "READY_TO_COMMIT",
    "BACKUP_CREATED",
    "REPLACED",
    "POST_VALIDATION_PASSED",
    "COMPLETED",
    "ROLLED_BACK",
    "FAILED",
    "RECONCILIATION_REQUIRED",
    "SOURCE_CHANGED",
    "ZK_CHANGED",
)

#: Estados a partir de los cuales esta fase NO puede avanzar. Que aparezcan en
#: `ESTADOS` documenta el ciclo completo; que estén aquí impide alcanzarlos.
ESTADOS_NO_AUTORIZADOS_EN_ESTA_FASE = (
    "MANUAL_VALIDATION_APPROVED", "READY_TO_COMMIT", "BACKUP_CREATED",
    "REPLACED", "POST_VALIDATION_PASSED", "COMPLETED",
)

FILTROS = (
    "todos", "coinciden", "cambiaran", "bloqueados", "no_encontrados_zk",
    "errores_campo_valor", "ya_migrados", "advertencias",
)


class CeldaVista(BaseModel):
    columna: str
    encabezado: str
    tipo_actual: str
    clase: str
    naturaleza: str
    valor_actual: Optional[str] = None
    valor_propuesto: Optional[str] = None
    cambia: bool


class FilaVista(BaseModel):
    fila: int
    modelo: Optional[str] = None
    sku: Optional[str] = None
    n_orden: Optional[str] = None
    l_negocio: Optional[str] = None
    clasificacion: str
    zk: str
    celdas: list[CeldaVista] = Field(default_factory=list)
    errores: list[str] = Field(default_factory=list)
    advertencias: list[str] = Field(default_factory=list)


class PaginaFilas(BaseModel):
    operation_id: str
    filtro: str
    total: int
    pagina: int
    por_pagina: int
    filas: list[FilaVista] = Field(default_factory=list)


class EstadoMigracion(BaseModel):
    operation_id: str
    estado: str
    modo: str
    usuario: Optional[str] = None
    inicio: Optional[str] = None
    fin: Optional[str] = None
    #: Alias del archivo, nunca su ruta. La interfaz no debe poder reconstruir
    #: una ruta de red a partir de esto.
    archivo_origen: str
    archivo_candidato: Optional[str] = None
    hash_origen_corto: Optional[str] = None
    hash_zk_corto: Optional[str] = None
    hash_candidato_corto: Optional[str] = None
    produccion_modificada: bool = False
    commit_productivo_disponible: bool = False
    listo_para_validacion_manual: bool = False
    resumen: dict[str, Any] = Field(default_factory=dict)
    verificacion: dict[str, Any] = Field(default_factory=dict)
    eventos: list[dict[str, Any]] = Field(default_factory=list)
    bloqueos: list[str] = Field(default_factory=list)
    reportes: list[str] = Field(default_factory=list)


class AuditarRequest(BaseModel):
    """No acepta rutas ni fórmulas: el archivo es siempre el configurado en el
    servidor. `motivo` queda en el historial como contexto de la operación."""

    motivo: Optional[str] = Field(default=None, max_length=500)
