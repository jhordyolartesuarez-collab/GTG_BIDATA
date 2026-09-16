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
    # --- Clasificación detallada (fase 2026-08-27, sección 9 del encargo) ---
    #: Vocabulario de `update_data_fields.ClasificacionCelda`.
    clasificacion: Optional[str] = None
    severidad: Optional[str] = None
    #: Por qué dos valores distintos son el mismo dato. Nunca se oculta una
    #: diferencia de formato: se explica. Es el 96 % del volumen real.
    normalizacion_aplicada: Optional[str] = None
    #: El campo exige una confirmación propia (hoy solo `sku`, que es identidad).
    requiere_confirmacion: bool = False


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
    # --- Identidad y columnas calculadas (secciones 8, 13, 14 y 15) ---
    identidad: Optional[str] = None
    #: CK. Se consulta a ZK con `vigente_service`; CK almacenado nunca es fuente.
    ck_actual: Optional[str] = None
    ck_propuesto: Optional[str] = None
    ck_clasificacion: Optional[str] = None
    #: CL solo se recalcula cuando cambia L.NEGOCIO, el único campo
    #: sincronizado del que depende `ft_web_service`.
    cl_actual: Optional[str] = None
    cl_propuesto: Optional[str] = None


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
    # --- Desglose por clasificación (fase 2026-08-27) ---
    #: Cuántas celdas hay de cada `ClasificacionCelda`. Es lo que permite ver
    #: por separado «corregir formato» y «cambió el dato».
    celdas_por_clasificacion: dict[str, int] = Field(default_factory=dict)
    ck_por_clasificacion: dict[str, int] = Field(default_factory=dict)
    #: Productos cuyo FT. WEB cambiaría por un cambio de L.NEGOCIO.
    cl_cambia: int = 0
    #: Productos bloqueados porque su VIGENTE no se pudo determinar.
    ck_bloqueantes: int = 0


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


class SoloEnZkItem(BaseModel):
    """Una clave presente en TOTAL_ZK y ausente de BD_PRODUCTOS. Solo lectura:
    no hay fila en BD_PRODUCTOS que comparar ni actualizar -- para darla de
    alta existe el flujo «Alta desde ZK» (`/productos/nuevo-desde-zk`)."""
    clave: str
    sku: Optional[str] = None
    descripcion: Optional[str] = None


class SoloEnZkPage(BaseModel):
    analisis_id: str
    total: int
    offset: int
    limit: int
    items: list[SoloEnZkItem]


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


# --------------------------------------------------------------------------
# Modos del plan, filtros y plan inmutable (Fase 4, 2026-08-27)
# --------------------------------------------------------------------------

class ModoResumen(BaseModel):
    """Conteo REAL y vigente de un modo, recalculado contra el análisis actual.

    Nunca se codifica un conteo como constante: 14.143 es la cifra de HOY.
    """
    modo: str
    productos: int
    celdas: int
    campos: list[str]
    advertencia: Optional[str] = None


class CeldaCandidata(BaseModel):
    clave: str
    modelo: str
    sku: Optional[str] = None
    excel_row: Optional[int] = None
    campo: str
    valor_actual: Optional[str] = None
    valor_propuesto: Optional[str] = None
    clasificacion: str
    politica_vacio: str
    incluida: bool
    motivo_exclusion: Optional[str] = None


class CandidatasPage(BaseModel):
    analisis_id: str
    modo: str
    total: int
    offset: int
    limit: int
    items: list[CeldaCandidata]


class CrearPlanRequest(BaseModel):
    usuario: str = Field(min_length=1, max_length=120)
    modo: str = "SOLO_CAMBIOS_SUSTANTIVOS"
    #: Claves (Modelo normalizado) que el administrador excluyó a mano.
    excluidos: list[str] = Field(default_factory=list)


class PlanResponse(BaseModel):
    plan_id: str
    analisis_id: str
    usuario: str
    creado_at: str
    modo: str
    source_hash: str
    zk_hash: str
    rules_version: str
    code_version: str
    productos: int
    celdas: int
    excluidas: int
    plan_fingerprint: str


class CeldaRevalidadaResponse(BaseModel):
    clave: str
    modelo: str
    campo: str
    excel_row: int
    valor_al_auditar: Optional[str] = None
    valor_productivo: Optional[str] = None
    valor_propuesto: Optional[str] = None
    clasificacion: str
    bloqueante: bool
    incluida: bool


class RevalidacionResponse(BaseModel):
    plan_id: str
    fuente_cambio: bool
    zk_cambio: bool
    #: Tramos de `history_db.procedencia_del_archivo`; distingue
    #: OPERACION_GTG_BIDATA de CAMBIO_EXTERNO_NO_REGISTRADO.
    procedencia: list[dict]
    celdas: list[CeldaRevalidadaResponse]
    productos_desaparecidos: list[str]
    bloqueantes: int
    aplicables: int
    puede_continuar: bool


class DryRunRequest(BaseModel):
    usuario: str = Field(min_length=1, max_length=120)


class DryRunResponse(BaseModel):
    """Resultado de un ensayo AISLADO (Fase 5): corre sobre una copia
    descartable, nunca sobre el XLSM productivo. `hash_inicial`/`hash_final`
    son de esa copia, no del archivo real."""

    operation_id: str
    plan_id: str
    modo: str
    usuario: str
    creado_at: str
    hash_inicial: str
    hash_final: Optional[str] = None
    procedencia: list[dict]
    productos_incluidos: int
    productos_excluidos: int
    celdas_previstas: int
    celdas_escritas: int
    celdas_omitidas: int
    conflictos: int
    cambios_sustantivos: int
    normalizaciones: int
    invariantes: dict[str, bool]
    invariantes_fallos: list[str]
    resultado: str
    duracion_ms: float
    memoria_pico_kb: float
    celdas_aplicadas: list[dict]
