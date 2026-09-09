"""Modelos del Centro de conciliación administrativa (secciones 6, 7 y 20).

Regla transversal de esta fase: NINGÚN modelo de este archivo expone una ruta
del servidor. El archivo se identifica por `alias` (su nombre) y los hashes
viajan RECORTADOS (`*_corto`, 12 caracteres) salvo en el reporte técnico, que
solo un administrador autenticado puede pedir explícitamente.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

#: Las cinco clasificaciones permitidas (sección 6). No hay una sexta: los
#: matices (p. ej. "la fuente cambió después por un tercero") viajan en los
#: campos de evidencia, no inventando estados nuevos que la interfaz y las
#: reglas de acción tendrían que aprender.
Classification = Literal[
    "APPLIED_AND_VERIFIED",
    "NOT_APPLIED_SOURCE_INTACT",
    "ROLLBACK_VERIFIED",
    "APPLIED_WITH_POST_ERROR",
    "INDETERMINATE",
]

ConfidenceLevel = Literal["ALTA", "MEDIA", "BAJA"]

#: Acción que la interfaz puede ofrecer. Nunca existe "FORZAR" ni "IGNORAR".
ResolutionAction = Literal[
    "CERRAR_COMO_NO_APLICADA",
    "CONCILIAR_COMO_APLICADA",
    "CONFIRMAR_ROLLBACK",
    "MANTENER_BLOQUEADA",
]


class FileEvidence(BaseModel):
    """Estado de UN archivo (fuente, respaldo, temporal o evidencia)."""

    alias: str
    disponible: bool
    hash_corto: Optional[str] = None
    tamano_bytes: Optional[int] = None
    fecha_modificacion: Optional[str] = None
    paquete_valido: Optional[bool] = None
    #: Solo se completa para la fuente: resultado del precheck no destructivo.
    estado_disponibilidad: Optional[str] = None
    nota: Optional[str] = None


class CellComparison(BaseModel):
    """Una celda esperada por la operación, contrastada con el archivo real."""

    modelo: Optional[str] = None
    sku: Optional[str] = None
    fila: Optional[int] = None
    columna: Optional[str] = None
    encabezado: Optional[str] = None
    valor_anterior: Optional[str] = None
    valor_esperado: Optional[str] = None
    valor_encontrado: Optional[str] = None
    #: APLICADA = coincide con el valor esperado; NO_APLICADA = sigue en el
    #: valor anterior; DIVERGENTE = no coincide con ninguno de los dos.
    resultado: Literal["APLICADA", "NO_APLICADA", "DIVERGENTE", "NO_VERIFICABLE"]


class DiagnosisEvidence(BaseModel):
    """Todos los contrastes de la sección 5, ya resueltos a booleanos. `None`
    significa "no se pudo comprobar", que NUNCA es lo mismo que `False`."""

    source_matches_before: Optional[bool] = None
    source_matches_expected_after: Optional[bool] = None
    source_matches_backup: Optional[bool] = None
    source_matches_temp: Optional[bool] = None
    expected_cells_match: Optional[bool] = None
    unexpected_cells_found: Optional[bool] = None
    package_valid: Optional[bool] = None
    backup_valid: Optional[bool] = None
    temp_valid: Optional[bool] = None
    source_accessible: bool = False
    source_locked: bool = False
    #: La fuente cambió respecto de `source_hash_before` PERO sin contener los
    #: cambios de la operación: alguien más (típicamente Excel al guardar)
    #: escribió el archivo después del fallo. Es un matiz decisivo: obliga a
    #: exigir una auditoría nueva aunque la operación se cierre como no aplicada.
    source_modified_by_third_party: Optional[bool] = None
    evidence_complete: bool = False


class ReconciliationDiagnosis(BaseModel):
    """Resultado COMPLETO del diagnóstico. Solo lectura: generarlo no cambia
    ningún estado, y repetirlo sobre la misma operación da lo mismo salvo que
    el archivo real haya cambiado entre medias (sección 27: idempotente)."""

    operation_id: str
    operation_id_corto: str
    referencia_soporte: str
    batch_id: Optional[str] = None
    preview_id: Optional[str] = None
    usuario: Optional[str] = None
    modo: Optional[str] = None
    inicio: Optional[str] = None
    fin: Optional[str] = None
    estado_actual: str
    ultima_transicion: Optional[str] = None
    transiciones: list[dict[str, Any]] = Field(default_factory=list)

    archivo_alias: str
    reemplazo_registrado: Literal["SI", "NO", "INDETERMINADO"]
    rollback_registrado: Literal["SI", "NO", "INDETERMINADO"]

    fuente: FileEvidence
    respaldo: Optional[FileEvidence] = None
    temporal: Optional[FileEvidence] = None
    evidencia_preservada: Optional[FileEvidence] = None
    zk: Optional[FileEvidence] = None

    celdas: list[CellComparison] = Field(default_factory=list)
    celdas_esperadas: int = 0
    celdas_aplicadas: int = 0
    celdas_no_aplicadas: int = 0
    celdas_divergentes: int = 0

    clasificacion: Classification
    confidence_level: ConfidenceLevel
    evidencia: DiagnosisEvidence
    #: Explicación en lenguaje claro, sin jerga ni rutas. Es lo que el
    #: administrador lee en el celular antes de decidir.
    explicacion: str
    riesgos: list[str] = Field(default_factory=list)
    recommended_action: ResolutionAction
    #: Motivos por los que NO se puede resolver todavía. Vacío = se puede.
    blocking_reasons: list[str] = Field(default_factory=list)
    evidence_summary: list[str] = Field(default_factory=list)
    #: Ya resuelta antes: la operación aparece para consulta, no para actuar.
    ya_conciliada: bool = False
    diagnosticado_en: str


class PendingOperationCard(BaseModel):
    """Tarjeta del listado (sección 7). Barata de construir: NO ejecuta el
    diagnóstico completo (que lee archivos de 4 MB por la red), solo lee la
    base auxiliar. El diagnóstico se pide al abrir una operación."""

    operation_id: str
    operation_id_corto: str
    fecha: Optional[str] = None
    usuario: Optional[str] = None
    modo: Optional[str] = None
    estado: str
    ultima_transicion: Optional[str] = None
    archivo_alias: str
    reemplazo_registrado: Literal["SI", "NO", "INDETERMINADO"]
    rollback_registrado: Literal["SI", "NO", "INDETERMINADO"]
    respaldo_disponible: bool
    temporal_disponible: bool
    celdas_previstas: int = 0
    #: True solo para la operación que realmente bloquea nuevos guardados.
    es_bloqueante: bool = False
    ya_conciliada: bool = False


class PendingOperationsResponse(BaseModel):
    pendientes: list[PendingOperationCard] = Field(default_factory=list)
    conciliadas_recientes: list[PendingOperationCard] = Field(default_factory=list)
    bloqueo_activo: bool = False
    operacion_bloqueante: Optional[str] = None
    archivo_alias: str
    #: Bloqueo de MANTENIMIENTO (fase 2026-08-24), independiente del de
    #: reconciliación. Viaja aquí y no en un endpoint nuevo porque el banner
    #: global ya consulta este recurso: una sola petición, un solo estado.
    mantenimiento_activo: bool = False
    mantenimiento_mensaje: Optional[str] = None


class ReauthRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class ReauthResponse(BaseModel):
    """El token es de un solo uso y de vida corta. Nunca se devuelve la
    contraseña ni se registra en ningún log."""

    token: str
    expira_en_segundos: int
    operation_id: str


class ResolveRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    #: Debe ser exactamente "CONCILIAR" (se compara sin distinguir mayúsculas
    #: ni espacios alrededor, pero no se acepta ninguna otra palabra).
    confirmacion: str = Field(min_length=1, max_length=50)
    motivo: str = Field(min_length=10, max_length=2000)
    accion: ResolutionAction
    #: Clasificación que el administrador vio en pantalla. Si el diagnóstico
    #: cambió entre medias (el archivo se movió), la resolución se rechaza en
    #: vez de aplicarse sobre una realidad distinta (sección 27).
    clasificacion_vista: Classification


class ResolveResponse(BaseModel):
    reconciliation_id: str
    operation_id: str
    clasificacion_final: Classification
    accion: ResolutionAction
    bloqueo_liberado: bool
    preview_invalidado: bool
    requiere_nueva_auditoria: bool
    mensaje: str


class AvailabilityResponse(BaseModel):
    """Respuesta de "Comprobar nuevamente" (sección 13)."""

    disponible: bool
    estado: str
    archivo_alias: str
    codigo_error: Optional[str] = None
    titulo: Optional[str] = None
    mensaje: Optional[str] = None
    que_no_ocurrio: Optional[str] = None
    accion_recomendada: Optional[str] = None
    pasos: list[str] = Field(default_factory=list)
    reconciliacion_requerida: bool = False
    #: Comparación con el preview indicado, si se pasó uno.
    fuente_sin_cambios: Optional[bool] = None
    preview_vigente: Optional[bool] = None
    bloqueo_pendiente: bool = False
