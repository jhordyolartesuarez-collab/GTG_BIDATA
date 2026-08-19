"""Modelo ESTRICTO del plan de escritura XML (Etapa 4, sección 11 del
encargo). Un `XmlWritePlan` es la única entrada que acepta
`xlsm_xml_writer.write_plan()` -- nunca se aceptan cambios sueltos sin pasar
por esta validación. Nada de este modelo ejecuta E/S; las validaciones que
requieren leer el archivo real (hash, fila existente, columna conocida)
viven en el servicio, que sí tiene acceso al `ColumnMap` real.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

ChangeType = Literal["UPDATE", "CLEAR", "APPEND"]
ChangeSource = Literal["USER", "SYSTEM_CALCULATED"]
PlanMode = Literal["UPDATE_CELLS", "APPEND_ROWS", "MIXED"]


class CellChange(BaseModel):
    row_number: int = Field(..., ge=2, description="Fila real 1-indexada en la hoja (>=2, nunca el encabezado).")
    column_header: str
    column_letter: str
    expected_old_value: Optional[str] = None
    new_value: Optional[str] = None
    change_type: ChangeType
    editable: bool
    calculated: bool
    source: ChangeSource = "USER"

    @model_validator(mode="after")
    def _calculated_solo_sistema(self) -> "CellChange":
        if self.calculated and self.source == "USER":
            raise ValueError(
                f"La columna '{self.column_header}' es calculada (Nº ORDEN/AVANCE/VIGENTE/FT.WEB); "
                "no se acepta como cambio de origen USER -- el escritor la recalcula internamente."
            )
        if not self.editable and self.source == "USER":
            raise ValueError(f"La columna '{self.column_header}' no es editable.")
        return self


class RowAppend(BaseModel):
    index_in_batch: int = Field(..., ge=1)
    values: dict[str, Optional[str]] = Field(default_factory=dict)


class XmlWritePlan(BaseModel):
    operation_id: str
    source_path: Path
    source_hash_expected: str
    output_path: Path
    sheet_name: Literal["BD_PRODUCTOS"] = "BD_PRODUCTOS"
    table_name: Literal["data"] = "data"
    mode: PlanMode
    created_at: datetime = Field(default_factory=datetime.now)
    changes: list[CellChange] = Field(default_factory=list)
    rows_to_append: list[RowAppend] = Field(default_factory=list)
    # Decisión confirmada por el usuario (2026-08-04, tras el prototipo de
    # Etapa 4): AVANCE/VIGENTE/FT.WEB ya NO se escriben como fórmula en
    # ningún caso -- se calculan en Python y se almacenan como valor de
    # texto puro. Único valor válido hoy; se deja como campo explícito del
    # plan (no como constante) para que el manifiesto de cada operación
    # documente qué política se usó, de cara a la auditoría.
    formula_policy: Literal["VALUE_ONLY_NO_FORMULA"] = "VALUE_ONLY_NO_FORMULA"
    cache_policy: Literal["RECALCULATE_AND_STORE_AS_VALUE"] = "RECALCULATE_AND_STORE_AS_VALUE"
    user: str = "sistema"
    reason: str

    @model_validator(mode="after")
    def _salida_distinta_del_origen(self) -> "XmlWritePlan":
        if self.output_path.resolve() == self.source_path.resolve():
            raise ValueError("output_path no puede ser igual a source_path -- nunca se escribe sobre el origen.")
        if self.output_path.suffix.lower() != ".xlsm":
            raise ValueError(f"output_path debe terminar en .xlsm (recibido: '{self.output_path.suffix}').")
        return self

    @model_validator(mode="after")
    def _consistencia_de_modo(self) -> "XmlWritePlan":
        if self.mode == "UPDATE_CELLS" and self.rows_to_append:
            raise ValueError("mode=UPDATE_CELLS no admite rows_to_append; usa APPEND_ROWS o MIXED.")
        if self.mode == "APPEND_ROWS" and self.changes:
            raise ValueError("mode=APPEND_ROWS no admite changes sobre filas existentes; usa UPDATE_CELLS o MIXED.")
        if not self.changes and not self.rows_to_append:
            raise ValueError("El plan no tiene ni changes ni rows_to_append -- no hay nada que escribir.")
        return self


class WriteManifest(BaseModel):
    test_id: str
    operation_id: str
    timestamp: str
    source_path: str
    source_hash: str
    output_path: str
    output_hash: Optional[str] = None
    mode: PlanMode
    rows_updated: int = 0
    rows_added: int = 0
    rows_blocked: int = 0
    cells_updated: int = 0
    cells_cleared: int = 0
    components_modified: list[str] = Field(default_factory=list)
    components_unchanged: int = 0
    vba_preserved: Optional[bool] = None
    button_preserved: Optional[bool] = None
    charts_preserved: Optional[bool] = None
    formula_caches_preserved: Optional[bool] = None
    table_updated: bool = False
    validation_result: str = "PENDIENTE"
    critical_differences: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    classification: Literal["PASS", "PASS_WITH_WARNINGS", "FAIL"] = "FAIL"
