"""ALTA DESDE ZK (ADD_FROM_ZK): resolución de identidad de un producto que no
existe en BD_PRODUCTOS pero puede existir en ZK_ORDENAMIENTO.xlsx.

Es exclusivamente de LECTURA: nunca crea nada en BD_PRODUCTOS ni en ZK. El
alta real reutiliza el pipeline de ADD ya existente (audit_service.preview_add
-> preview_service -> safe_save_service); este módulo solo decide si hay una
identidad segura desde la que arrancar un borrador.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

ClasificacionIdentidadZK = Literal[
    "EXISTE_EN_BD",
    "SOLO_EN_ZK_COINCIDENCIA_UNICA",
    "NO_EXISTE_EN_BD_NI_ZK",
    "MODELO_AMBIGUO_EN_ZK",
    "SKU_AMBIGUO_EN_ZK",
    "MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS",
    "IDENTIDAD_INCOMPLETA",
    "ZK_NO_DISPONIBLE",
]

#: Únicamente estas clasificaciones permiten mostrar "Crear desde ZK".
CLASIFICACIONES_QUE_PERMITEN_ALTA: frozenset[str] = frozenset({"SOLO_EN_ZK_COINCIDENCIA_UNICA"})


class ZKCandidatoIdentidad(BaseModel):
    """Una fila física de TOTAL_ZK entre varias que comparten Modelo
    normalizado -- sku/descripcion para que el usuario elija, nunca datos
    suficientes para crear directamente (eso exige repetir la búsqueda por
    ese SKU, que reconstruye la fila exacta en el servidor)."""
    sku: Optional[str]
    descripcion: Optional[str]


class ZKIdentidadResultado(BaseModel):
    clasificacion: ClasificacionIdentidadZK
    mensaje: str
    #: Los 9 campos confiables de ZK (sección 3 del encargo), solo presentes
    #: cuando `clasificacion == SOLO_EN_ZK_COINCIDENCIA_UNICA`. Nunca incluye
    #: aplicacion/recomendaciones/observaciones/Campo-Valor/CI/CJ/CL: esos no
    #: se toman de ZK.
    datos: Optional[dict[str, Optional[str]]] = None
    #: Cuántas coincidencias produjo la clave ambigua (para mostrar al
    #: usuario que debe resolverlo manualmente en ZK_ORDENAMIENTO.xlsx).
    total_coincidencias: Optional[int] = None
    #: Presente solo cuando `clasificacion == MODELO_AMBIGUO_EN_ZK` y cada
    #: fila duplicada tiene su propio SKU distinguible (ajuste 2026-08-31):
    #: una entrada por coincidencia, para ofrecer un selector -- nunca se
    #: elige una sola. Ausente cuando el bloqueo no se puede desglosar así
    #: (p.ej. la ambigüedad viene solo de SISTEMAS, que no tiene NOMBRE).
    candidatos: Optional[list[ZKCandidatoIdentidad]] = None
