from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class DashboardMetadata(BaseModel):
    generated_at: str  # ISO 8601, UTC
    calc_ms: float
    cached: bool
    xlsm_fingerprint: str  # huella corta (mtime+size hasheados), nunca ruta ni hash completo
    zk_fingerprint: str

    # Estrategia stale-while-revalidate (fase 2026-08-13).
    #   `stale`        = estos datos corresponden a una versión ANTERIOR del
    #                    origen; son válidos y coherentes, pero ya no reflejan
    #                    el último estado del Excel.
    #   `actualizando` = hay un recálculo en curso en segundo plano.
    #   `persistido`   = la respuesta vino de la caché en disco (arranque en
    #                    frío) y no de la de memoria.
    # Nunca se oculta que se están mostrando datos anteriores: la interfaz
    # los muestra con el aviso "Actualizando datos…".
    stale: bool = False
    actualizando: bool = False
    persistido: bool = False


class GroupBreakdown(BaseModel):
    """Desglose por marca / familia / línea de negocio.

    Definiciones únicas (fase 2026-08-13), las mismas en backend y frontend:
      COMPLETO  = producto SIN ningún Error Campo/Valor.
      PENDIENTE = producto CON al menos un Error Campo/Valor.
    Se cumple siempre `completos + pendientes == total`, y cada producto
    cuenta una sola vez dentro de su grupo. Los porcentajes se calculan
    sobre el total del grupo; un grupo sin productos da 0.0 sin dividir
    entre cero. Ya no existe "avance propuesto" ni "completitud".
    """

    nombre: str
    total: int
    completos: int
    pendientes: int
    porcentaje_completo: float
    porcentaje_pendiente: float


class DashboardSummary(BaseModel):
    total_productos: int

    # Mismas definiciones que GroupBreakdown, a nivel de todo el catálogo.
    productos_completos: int
    productos_pendientes: int

    ft_web_actual_si: int
    ft_web_actual_no: int
    ft_web_propuesto_si: int
    ft_web_propuesto_no: int

    vigente: int
    descontinuado: int
    vigente_no_determinado: int

    # Indicador unificado de la interfaz: PRODUCTOS ÚNICOS con al menos un
    # error. `total_incidencias_campo_valor` NO se muestra como tarjeta -- es
    # el dato del desglose, y sumar incidencias como si fueran productos era
    # justamente el defecto que esta fase corrige.
    productos_con_errores_campo_valor: int
    total_incidencias_campo_valor: int

    pendientes_aplicacion: int
    pendientes_recomendaciones: int
    pendientes_observaciones: int
    pendientes_accesorios: int
    pendientes_medidas: int
    pendientes_peso: int
    pendientes_empaque: int

    # Catálogo COMPLETO de banderas (id -> productos que la cumplen), el mismo
    # que filtra el listado. Los siete campos de arriba se conservan por
    # compatibilidad y son exactamente `pendientes["aplicacion"]`, etc.: no son
    # un segundo cálculo, son una copia del mismo número.
    #
    # Va como diccionario y no como campos nombrados para que añadir un filtro
    # al catálogo no obligue a tocar este modelo -- y, sobre todo, para que no
    # pueda existir una tarjeta cuya cifra salga de un sitio y cuyo enlace
    # filtre por otro.
    pendientes: dict[str, int] = {}


class CampoValorIncidencia(BaseModel):
    tipo: str  # código normalizado: FIELD_WITHOUT_VALUE, INTERMEDIATE_PAIR_GAP, ...
    numero_pareja: Optional[int] = None
    columna_campo: Optional[str] = None
    columna_valor: Optional[str] = None
    mensaje: str


class ProductoConErroresCampoValor(BaseModel):
    modelo: str
    sku: str
    excel_row: int
    descripcion: Optional[str] = None
    marca: Optional[str] = None
    familia: Optional[str] = None
    l_negocio: Optional[str] = None
    cantidad_incidencias: int
    tipos: list[str]
    incidencias: list[CampoValorIncidencia]


class CampoValorDetalle(BaseModel):
    """Desglose del indicador "Errores Campo/Valor".

    `total_productos_afectados` cuenta PRODUCTOS ÚNICOS -- el mismo número que
    la tarjeta del dashboard. `total_incidencias` cuenta incidencias y por eso
    puede ser mayor: un producto con cinco incidencias suma 1 al primero y 5
    al segundo. Nunca deben mezclarse.
    """

    total_productos_afectados: int
    total_incidencias: int
    por_tipo: dict[str, int]
    productos: list[ProductoConErroresCampoValor]
    tipo_filtrado: Optional[str] = None


class PendingFilterDef(BaseModel):
    """Una entrada del catálogo de filtros de pendientes.

    El backend es la fuente de verdad de la DEFINICIÓN: `tooltip` describe la
    regla en lenguaje llano y la interfaz lo muestra tal cual, sin escribir su
    propia versión. El color no viaja: se deriva de `severidad` con los tokens
    de CSS del frontend."""

    id: str
    etiqueta: str
    tooltip: str
    severidad: str  # "error" | "advertencia" | "estado"
    #: Dónde le corresponde salir en la interfaz: "seccion" (Pendientes
    #: por sección), "campo_valor" (ya tiene su propio desglose) o
    #: "estado" (ya tiene su tarjeta). Como FILTRO existen todos.
    grupo: str
    #: Ids que son sinónimo EXACTO de este (misma regla, otro nombre).
    alias_de: Optional[str] = None
    #: Campo del editor de producto donde se corrige (ver pending_flags).
    campo_editor: Optional[str] = None


class GroupPending(BaseModel):
    """Pendientes detallados de UN grupo (una marca, una familia, …).

    `pendientes` va como diccionario id->conteo y no como veinte campos con
    nombre a propósito: así el esquema no hay que tocarlo cada vez que el
    catálogo crece, y no puede quedar un campo del modelo que ya no
    corresponda a ningún filtro real."""

    nombre: str
    total: int
    pendientes: dict[str, int]


class PendingByGroup(BaseModel):
    agrupacion: str  # "marca" | "familia" | "subfamilia" | "l_negocio"
    grupos: list[GroupPending]
    metadata: DashboardMetadata


class DashboardComplete(BaseModel):
    summary: DashboardSummary
    por_marca: list[GroupBreakdown]
    por_familia: list[GroupBreakdown]
    por_subfamilia: list[GroupBreakdown]
    por_linea_negocio: list[GroupBreakdown]
    metadata: DashboardMetadata
