"""Modelos de la auditoría previa (Etapa 3). Todo esto es en memoria -- ningún
modelo de este archivo representa una operación que ya se guardó."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

Modo = Literal["EDIT", "ADD", "HYBRID"]

TipoCambio = Literal["SIN_CAMBIO", "MODIFICADO", "BORRADO", "NUEVO_VALOR"]

ClasificacionHibrida = Literal[
    "EXISTENTE", "NUEVO", "CONFLICTIVO", "DUPLICADO_EN_CARGA", "INVALIDO", "SIN_CAMBIOS",
]


class ColumnChange(BaseModel):
    columna: str                  # nombre logico (modelo, campo5, carac2, etc.)
    encabezado: str                 # encabezado real de Excel
    valor_anterior: Optional[str]
    valor_propuesto: Optional[str]
    tipo_cambio: TipoCambio
    calculado: bool
    editable: bool


class ProductAuditDetail(BaseModel):
    indice_original: int             # posicion dentro del lote recibido (1-indexado)
    modelo: Optional[str]
    sku: Optional[str]
    clasificacion: ClasificacionHibrida
    excel_row: Optional[int] = None
    n_orden_actual: Optional[str] = None
    n_orden_propuesto: Optional[str] = None
    cambios: list[ColumnChange] = Field(default_factory=list)
    errores: list[str] = Field(default_factory=list)
    advertencias: list[str] = Field(default_factory=list)
    avance_actual: Optional[str] = None
    avance_propuesto: Optional[str] = None
    vigente_actual: Optional[str] = None
    vigente_propuesto: Optional[str] = None
    ft_web_actual: Optional[str] = None
    ft_web_propuesto: Optional[str] = None
    puede_guardarse: bool
    #: Producto EXISTENTE bloqueado SOLO por la regla Campo/Valor
    #: (validar_campo_valor). Se guarda únicamente si el usuario escribe
    #: REVISADO al confirmar; cualquier otro bloqueante lo deja en False.
    bloqueado_solo_por_campo_valor: bool = False


class AuditPreviewSummary(BaseModel):
    total_recibidos: int
    nuevos: int
    existentes: int
    modificados: int
    sin_cambios: int
    conflictivos: int
    duplicados: int
    invalidos: int
    bloqueantes: int
    advertencias: int
    celdas_modificadas: int
    celdas_borradas: int
    celdas_nuevas: int
    puede_guardarse: bool
    #: True si lo único que impide guardar es Campo/Valor en productos
    #: existentes: la interfaz pide escribir REVISADO para habilitar el guardado.
    requiere_revision: bool = False


class AuditPreviewResponse(BaseModel):
    modo: Modo
    resumen: AuditPreviewSummary
    detalle: list[ProductAuditDetail]
    manifest: "OperationManifest"


class TsvParseResult(BaseModel):
    encabezados_reconocidos: list[str]
    encabezados_desconocidos: list[str]
    encabezados_duplicados: list[str]
    encabezados_criticos_faltantes: list[str]
    cantidad_filas: int
    filas_vacias: int
    columnas_calculadas_recibidas: list[str]
    errores_estructura: list[str]
    filas: list[dict[str, Any]] = Field(default_factory=list)


class OperationManifest(BaseModel):
    operation_id: str
    batch_id: str
    timestamp: str
    user: str
    mode: Modo
    source_hash_before: Optional[str] = None
    source_size_before: Optional[int] = None
    source_mtime_before: Optional[str] = None
    zk_hash: Optional[str] = None
    backup_path: Optional[str] = None
    temporary_path: Optional[str] = None
    products_received: int
    products_new: int
    products_updated: int
    products_invalid: int
    cells_changed: int
    cells_deleted: int
    validation_result: str
    status: Literal["PREVIEW"] = "PREVIEW"
    error: Optional[str] = None
    source_hash_after: Optional[str] = None


AuditPreviewResponse.model_rebuild()


class AuditPreviewRequest(BaseModel):
    """Entrada de un preview. 'filas' es una lista de objetos {columna_logica: valor}
    (ver app/utils/editable_columns.py para los nombres lógicos válidos); 'texto_pegado'
    es TSV crudo, una fila por línea, encabezados reales de Excel en la primera línea."""
    filas: Optional[list[dict[str, Optional[str]]]] = None
    texto_pegado: Optional[str] = None
    usuario: str = "sistema"

    @model_validator(mode="after")
    def _al_menos_una_fuente(self) -> "AuditPreviewRequest":
        if not self.filas and not self.texto_pegado:
            raise ValueError("Debes enviar 'filas' (lista de objetos) o 'texto_pegado' (TSV), al menos uno de los dos.")
        return self

    @model_validator(mode="after")
    def _sin_apostrofo_de_excel(self) -> "AuditPreviewRequest":
        # "'10 A" es el truco de Excel para que no lo convierta en hora; Excel
        # no guarda el apostrofo (usa quotePrefix). El writer ya escribe todo
        # texto como inlineStr, asi que aqui el apostrofo solo ensuciaria el dato.
        for fila in self.filas or []:
            for k, v in fila.items():
                if isinstance(v, str) and v.startswith("'"):
                    fila[k] = v[1:]
        return self


class TsvParseRequest(BaseModel):
    """Entrada de /api/audit/parse-tsv (Etapa 6) -- solo diagnóstico de
    encabezados antes de correr la auditoría completa (sección 23 del
    encargo: mostrar reconocidos/desconocidos/duplicados/faltantes)."""
    texto_pegado: str

