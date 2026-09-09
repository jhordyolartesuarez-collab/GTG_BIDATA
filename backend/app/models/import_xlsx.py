"""Modelos de la reimportación XLSX y de la comparación de tres vías
(fase 2026-08-26). Nada de este archivo representa algo ya guardado: el
análisis es de solo lectura y vive en memoria.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

#: Vocabulario ÚNICO de clasificación. Las diez primeras son las obligatorias
#: del encargo; las tres últimas existen porque sin ellas habría que mentir:
#:
#: - `CALCULADAS_IGNORADAS`: CI:CL nunca se comparan, se muestran y se descartan.
#: - `USER_CLEARED_SIN_EVIDENCIA` / `USER_CHANGED_SIN_EVIDENCIA`: el archivo no
#:   corresponde a ninguna exportación registrada, así que **no hay A**. Decir
#:   `USER_CHANGED_SOURCE_UNCHANGED` afirmaría algo que no se puede demostrar.
Clasificacion = Literal[
    "NO_CHANGE",
    "USER_CHANGED_SOURCE_UNCHANGED",
    "USER_CHANGED_SOURCE_CHANGED_SAME_VALUE",
    "USER_CHANGED_SOURCE_CHANGED_DIFFERENT",
    "USER_CLEARED_SOURCE_UNCHANGED",
    "USER_CLEARED_SOURCE_CHANGED",
    "SOURCE_CHANGED_USER_UNCHANGED",
    "SOURCE_PRODUCT_MISSING",
    "IDENTITY_CHANGED",
    "ROW_MOVED",
    "CALCULADAS_IGNORADAS",
    "USER_CLEARED_SIN_EVIDENCIA",
    "USER_CHANGED_SIN_EVIDENCIA",
]

#: `PENDIENTE` no es una decisión: es la ausencia de una. Se distingue de
#: `CONSERVAR_PRODUCTIVO` a propósito -- "no decidido" y "decidido no cambiar"
#: se ven igual en el resultado final y son cosas distintas en la auditoría.
Decision = Literal[
    "PENDIENTE",
    "ACEPTAR_IMPORTADO",
    "CONSERVAR_PRODUCTIVO",
    "RESTAURAR_ORIGINAL",
    "CONFIRMAR_BORRADO",
    "CORREGIR",
]

Origen = Literal["IMPORTADO", "PRODUCTIVO", "ORIGINAL_EXPORTADO", "CORRECCION_MANUAL", "SIN_RESOLVER"]

EstadoFirma = Literal["VALIDA", "INVALIDA", "AUSENTE"]

#: Clasificación del archivo como un todo. Determina si hay **A** disponible.
ContextoImportacion = Literal["EXPORTACION_VERIFICADA", "EXPORTACION_REGISTRADA", "SIN_EXPORTACION"]


class CeldaComparada(BaseModel):
    columna: str                               # nombre lógico
    encabezado: str                            # encabezado real de Excel
    exportado_original: Optional[str] = None   # A
    productivo_actual: Optional[str] = None    # B
    importado: Optional[str] = None            # C
    propuesto_final: Optional[str] = None
    clasificacion: Clasificacion
    decision: Decision
    origen: Origen
    #: La celda exige una decisión explícita antes de poder continuar.
    requiere_decision: bool = False
    #: Conflicto real: la misma celda cambió de dos maneras distintas.
    bloqueante: bool = False
    calculada: bool = False
    #: Solo en CI:CL. El valor importado se muestra pero jamás se usa.
    valor_confiable: Optional[str] = None


class FilaComparada(BaseModel):
    #: Fila dentro de la hoja PRODUCTOS (2..N+1). Es una referencia para
    #: navegar, nunca la identidad: Modelo/SKU mandan sobre el número de fila.
    posicion: int
    indice: int                                # 1-indexado dentro del lote
    modelo: Optional[str] = None
    sku: Optional[str] = None
    modelo_exportado: Optional[str] = None
    sku_exportado: Optional[str] = None
    excel_row: Optional[int] = None            # fila actual en BD_PRODUCTOS
    excel_row_exportada: Optional[int] = None  # fila que tenía al exportar
    clasificacion: Clasificacion | str         # EXISTENTE/NUEVO/... o una de fila
    #: Solo viajan las celdas con algo que decir. Las `NO_CHANGE` se cuentan
    #: aquí y no se listan: 500 productos por 90 columnas son 45.000 celdas.
    celdas: list[CeldaComparada] = Field(default_factory=list)
    celdas_sin_cambio: int = 0
    errores: list[str] = Field(default_factory=list)
    advertencias: list[str] = Field(default_factory=list)
    bloqueante: bool = False
    #: Qué hay que decidir a mano para desbloquear la fila. `IDENTIDAD`: el
    #: archivo cambió Modelo/SKU. `PRODUCTO_AUSENTE`: el producto exportado ya
    #: no está en el libro. En los dos casos `fila_propuesta` existe pero solo
    #: se aplica si alguien elige explícitamente qué hacer -- nunca sola.
    requiere_resolucion: Optional[Literal["IDENTIDAD", "PRODUCTO_AUSENTE"]] = None
    #: Fila COMPLETA lista para el pipeline común (`/api/audit/preview-hybrid`).
    #: Incluye el valor productivo de las columnas que el archivo NO trae: sin
    #: eso, una columna ausente llegaría vacía y se leería como un borrado.
    fila_propuesta: dict[str, Optional[str]] = Field(default_factory=dict)


class ManifiestoImportacion(BaseModel):
    contexto: ContextoImportacion
    estado_firma: EstadoFirma
    export_id: Optional[str] = None
    export_encontrado: bool = False
    export_estado: Optional[str] = None
    exportado_por: Optional[str] = None
    exportado_en: Optional[str] = None
    total_rows_declarado: Optional[int] = None
    rules_version: Optional[str] = None
    schema_version: Optional[str] = None
    #: La metadata del archivo no coincide con el registro de `exports`. La
    #: base manda siempre; esto solo lo denuncia.
    metadata_discrepante: bool = False
    detalles_discrepancia: list[str] = Field(default_factory=list)
    encabezados_coinciden: bool = True
    #: El XLSM cambió desde la exportación. **Informativo, nunca bloqueante**
    #: (regla 4): lo que protege es la comparación por fila y celda.
    fuente_obsoleta: bool = False
    zk_cambiado: bool = False
    #: Procedencia reconstruida con `operations.source_hash_after`.
    operaciones_desde_la_exportacion: list[dict] = Field(default_factory=list)
    procedencia_reconstruida: bool = True


class ResumenImportacion(BaseModel):
    filas_leidas: int
    filas_vacias: int
    productos_existentes: int
    productos_nuevos: int
    filas_bloqueantes: int
    celdas_comparadas: int
    celdas_sin_cambio: int
    celdas_a_aplicar: int
    celdas_borrado_propuesto: int
    celdas_conflicto: int
    celdas_pendientes: int
    celdas_calculadas_ignoradas: int
    encabezados_desconocidos: list[str] = Field(default_factory=list)
    encabezados_faltantes: list[str] = Field(default_factory=list)
    puede_continuar: bool


class ImportAnalysis(BaseModel):
    manifiesto: ManifiestoImportacion
    resumen: ResumenImportacion
    filas: list[FilaComparada] = Field(default_factory=list)
    advertencias: list[str] = Field(default_factory=list)
