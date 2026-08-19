"""Contratos tipados de ACTUALIZAR DATA (sección 12 del encargo).

El análisis nunca escribe: `AnalisisResponse` es un objeto de solo lectura. El
paso a escritura ocurre creando un preview INMUTABLE con el pipeline ya
existente (`audit_service` -> `preview_service` -> `safe_save_service`), nunca
con un segundo pipeline propio.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Clasificacion = Literal[
    "COINCIDENTE_SIN_CAMBIOS",
    "COINCIDENTE_CON_CAMBIOS",
    "SOLO_EN_BD_PRODUCTOS",
    "SOLO_EN_ZK",
    "DUPLICADO_EN_BD_PRODUCTOS",
    "DUPLICADO_EN_ZK",
    "CONFLICTO_DE_NORMALIZACION",
    "DATOS_ZK_INCOMPLETOS",
    "ERROR_DE_FUENTE",
]

TipoCambio = Literal["MODIFICADO", "NUEVO_VALOR", "SIN_CAMBIO"]


class CampoComparado(BaseModel):
    """Un campo de un producto: su valor actual, el propuesto por ZK y su origen."""
    campo: str
    encabezado: str
    valor_antes: Optional[str] = None
    valor_despues: Optional[str] = None
    tipo_cambio: TipoCambio
    hoja_zk: Optional[str] = None
    encabezado_zk: Optional[str] = None
    fila_zk: Optional[int] = None
    bloqueante: bool = False
    advertencia: Optional[str] = None
    #: False cuando la celda no puede seleccionarse (bloqueante o sin cambio).
    seleccionable: bool = True


class ProductoComparado(BaseModel):
    clave: str
    modelo: Optional[str] = None
    modelo_original: Optional[str] = None
    sku: Optional[str] = None
    descripcion: Optional[str] = None
    clasificacion: Clasificacion
    excel_row: Optional[int] = None
    fila_total_zk: Optional[int] = None
    fila_sistemas: Optional[int] = None
    campos: list[CampoComparado] = Field(default_factory=list)
    errores: list[str] = Field(default_factory=list)
    advertencias: list[str] = Field(default_factory=list)
    #: Cantidad de campos con cambio propuesto y seleccionables.
    cambios_seleccionables: int = 0


class AnalisisResumen(BaseModel):
    total_bd_productos: int
    total_zk_total_zk: int
    total_zk_sistemas: int
    coincidentes_sin_cambios: int
    coincidentes_con_cambios: int
    solo_en_bd_productos: int
    solo_en_zk: int
    duplicados_bd: int
    duplicados_zk: int
    conflictos_normalizacion: int
    datos_zk_incompletos: int
    errores_de_fuente: int
    celdas_con_cambio: int
    celdas_seleccionables: int
    bloqueantes: int
    advertencias: int
    cambios_por_campo: dict[str, int] = Field(default_factory=dict)


class FuenteEstado(BaseModel):
    """Huella de una fuente. `ruta_redactada` nunca expone la ruta absoluta."""
    ruta_redactada: str
    existe: bool
    hash_sha256: Optional[str] = None
    tamano_bytes: Optional[int] = None
    fecha_modificacion: Optional[str] = None


class AnalisisResponse(BaseModel):
    analisis_id: str
    generado_en: str
    usuario: Optional[str] = None
    entorno: str
    version_algoritmo: str
    excel: FuenteEstado
    zk: FuenteEstado
    resumen: AnalisisResumen
    duracion_ms: float
    #: Aviso permanente: analizar nunca modifica archivos.
    solo_lectura: bool = True


class ProductosPage(BaseModel):
    analisis_id: str
    total: int
    offset: int
    limit: int
    items: list[ProductoComparado]


class SeleccionProducto(BaseModel):
    """Selección explícita: qué campos de qué producto se quieren aplicar."""
    clave: str
    campos: list[str] = Field(min_length=1)


class CrearPreviewRequest(BaseModel):
    analisis_id: str
    usuario: str = Field(min_length=1, max_length=120)
    seleccion: list[SeleccionProducto] = Field(min_length=1)


class CrearPreviewResponse(BaseModel):
    preview_id: str
    analisis_id: str
    productos_seleccionados: int
    celdas_seleccionadas: int
    campos_involucrados: list[str]
    #: Auditoría previa completa, tal como la produce `audit_service`.
    auditoria: dict
