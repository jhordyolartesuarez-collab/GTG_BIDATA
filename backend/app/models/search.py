from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.models.add_from_zk import ZKIdentidadResultado
from app.models.product import Product

TipoBusqueda = Literal["modelo", "sku", "auto"]
TipoCoincidencia = Literal["MODELO", "SKU", "MODELO_Y_SKU"]

EstadoBulkItem = Literal[
    "ENCONTRADO_POR_MODELO",
    "ENCONTRADO_POR_SKU",
    "NO_ENCONTRADO",
    "DUPLICADO_EN_CONSULTA",
    "AMBIGUO",
    "ENTRADA_INVALIDA",
]


class SingleSearchResult(BaseModel):
    encontrado: bool
    producto: Optional[Product] = None
    excel_row: Optional[int] = None
    valor_original: str
    valor_normalizado: str
    tipo_coincidencia: Optional[TipoCoincidencia] = None
    advertencias: list[str] = Field(default_factory=list)


class BulkSearchRequest(BaseModel):
    entradas: Optional[list[str]] = Field(
        default=None, description="Lista JSON de Modelos/SKU, una entrada por elemento."
    )
    texto_pegado: Optional[str] = Field(
        default=None,
        description="Texto pegado directamente desde Excel: una entrada por línea "
        "(admite \\r\\n y \\n, líneas vacías y tabulaciones accidentales).",
    )
    tipo: TipoBusqueda = "auto"

    @model_validator(mode="after")
    def _al_menos_una_fuente(self) -> "BulkSearchRequest":
        if not self.entradas and not self.texto_pegado:
            raise ValueError("Debes enviar 'entradas' (lista) o 'texto_pegado' (texto), al menos uno de los dos.")
        return self


class BulkSearchItemResult(BaseModel):
    posicion: int
    entrada_original: str
    entrada_normalizada: str
    estado: EstadoBulkItem
    tipo_coincidencia: Optional[TipoCoincidencia] = None
    producto: Optional[Product] = None
    mensaje: Optional[str] = None
    #: Solo se rellena cuando `estado == "NO_ENCONTRADO"` (sección 5 del
    #: encargo ALTA DESDE ZK): permite distinguir "no existe en ningún lado"
    #: de "existe solo en ZK, se puede crear" sin inventar un estado nuevo.
    zk: Optional[ZKIdentidadResultado] = None


class BulkSearchResponse(BaseModel):
    total_recibido: int
    total_validas: int
    total_encontrado: int
    total_no_encontrado: int
    total_duplicado: int
    total_ambiguo: int
    total_invalida: int
    resultados: list[BulkSearchItemResult]
    tiempo_procesamiento_ms: float
