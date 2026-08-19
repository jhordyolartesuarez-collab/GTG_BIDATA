from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Severidad = Literal["ERROR", "WARNING", "INFO"]

CodigoValidacion = Literal[
    "FIELD_WITHOUT_VALUE",
    "VALUE_WITHOUT_FIELD",
    "NO_TECHNICAL_SPECIFICATIONS",
    # Continuidad obligatoria desde la pareja 1 (fase 2026-08-13). Sustituye a
    # INTERMEDIATE_SPECIFICATION_GAP, que era ADVERTENCIA no bloqueante: la
    # regla nueva convierte la discontinuidad en error, así que se usa un
    # código nuevo en vez de cambiar en silencio la semántica del anterior.
    "REQUIRED_FIRST_FIELD_MISSING",
    "REQUIRED_FIRST_VALUE_MISSING",
    "INTERMEDIATE_PAIR_GAP",
    "CARAC_WITHOUT_VALUE",
    "VALUE_WITHOUT_CARAC",
]


class ValidationIssue(BaseModel):
    codigo: CodigoValidacion
    severidad: Severidad
    bloqueante: bool
    numero_pareja: Optional[int] = None
    columna_campo: Optional[str] = None
    columna_valor: Optional[str] = None
    contenido_campo: Optional[str] = None
    contenido_valor: Optional[str] = None
    mensaje: str


class ProductValidationResult(BaseModel):
    modelo: str
    sku: str
    excel_row: int
    especificaciones_completas: int
    total_errores: int
    total_advertencias: int
    valido_para_subir: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    carac_issues: list[ValidationIssue] = Field(default_factory=list)

    # Campos derivados (fase 2026-08-13). El validador devuelve datos
    # estructurados, no un booleano: quien consume decide si muestra el
    # resumen o el detalle, sin volver a interpretar la lista de issues.
    @property
    def tiene_error_campo_valor(self) -> bool:
        """UN producto con cinco incidencias sigue siendo UN producto: este es
        el criterio con el que el dashboard cuenta productos únicos."""
        return any(i.bloqueante for i in self.issues)

    @property
    def is_valid(self) -> bool:
        return not self.tiene_error_campo_valor

    @property
    def cantidad_incidencias(self) -> int:
        """Incidencias bloqueantes del producto -- para el DETALLE, nunca para
        el contador general de productos."""
        return sum(1 for i in self.issues if i.bloqueante)

    @property
    def motivos(self) -> list[str]:
        return [i.mensaje for i in self.issues if i.bloqueante]

    @property
    def tipos_error(self) -> list[str]:
        """Tipos normalizados presentes, sin repetir, en orden de aparición."""
        vistos: list[str] = []
        for i in self.issues:
            if i.bloqueante and i.codigo not in vistos:
                vistos.append(i.codigo)
        return vistos
