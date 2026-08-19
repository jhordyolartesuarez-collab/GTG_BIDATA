"""Estado técnico administrativo (Etapa 6, sección 29). Router registrado con
`Depends(require_admin)` en app/main.py -- nunca accesible sin sesión de
administrador, y aun así nunca devuelve hash completo ni ruta absoluta."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.response import success_response
from app.models.status import SourceStatus, TechnicalStatus
from app.services import excel_reader, history_db, integrity_service, production_readiness_service, vigente_service

router = APIRouter(prefix="/api/status", tags=["status"])


@router.get("/production-readiness")
def production_readiness(settings: Settings = Depends(get_settings)):
    """Precheck productivo de solo lectura (sección 6 del encargo) -- nunca
    escribe nada, solo lee/prueba permisos con un archivo descartable
    minúsculo. Distingue LISTO_PARA_SOLO_LECTURA/LISTO_PARA_DRY_RUN/
    LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO/BLOQUEADO -- nunca
    habilita escritura ni cambia configuración."""
    report = production_readiness_service.check_readiness(settings)
    return success_response(report)


def _source_status(path: Path) -> SourceStatus:
    health = integrity_service.check_source_health(path, compute_hash=True)
    return SourceStatus(
        nombre_archivo=path.name,
        disponible=health.disponible,
        bloqueado_por_otro_proceso=health.bloqueado_por_otro_proceso,
        fecha_modificacion=health.fecha_modificacion,
        hash_prefijo=(health.hash_sha256[:12] + "...") if health.hash_sha256 else None,
    )


@router.get("/technical")
def technical(settings: Settings = Depends(get_settings)):
    locks_activos = len(list(settings.LOCK_DIR.glob("*.lock"))) if settings.LOCK_DIR.exists() else 0

    ultima_operacion = None
    ultima_operacion_estado = None
    with history_db.session(settings.META_DB_PATH) as conn:
        row = conn.execute("SELECT operation_id, estado, inicio FROM operations ORDER BY inicio DESC LIMIT 1").fetchone()
        if row is not None:
            ultima_operacion = row["inicio"]
            ultima_operacion_estado = row["estado"]

    payload = TechnicalStatus(
        version_backend="0.6.0",
        excel_principal=_source_status(settings.EXCEL_PATH),
        excel_zk=_source_status(settings.ZK_PATH),
        modo_solo_lectura=not (settings.WRITE_ENABLED and settings.ALLOW_ORIGINAL_REPLACEMENT),
        write_enabled=settings.WRITE_ENABLED,
        allow_original_replacement=settings.ALLOW_ORIGINAL_REPLACEMENT,
        dry_run=settings.DRY_RUN,
        # Derivado del DOBLE candado, no una constante. Hasta el primer
        # despliegue productivo (2026-08-07) esto era `False` fijo porque
        # `/api/save/commit` respondía siempre 503; ahora el endpoint está
        # conectado, así que dejarlo fijo haría que esta pantalla -- cuyo único
        # propósito es informar del estado real -- afirmara lo contrario de la
        # verdad justo cuando más importa.
        commit_habilitado=settings.WRITE_ENABLED and settings.ALLOW_ORIGINAL_REPLACEMENT,
        cache_bd_productos_activa=excel_reader.is_cache_loaded(),
        cache_zk_activa=vigente_service.is_cache_loaded(),
        locks_activos=locks_activos,
        ultima_operacion=ultima_operacion,
        ultima_operacion_estado=ultima_operacion_estado,
    )
    return success_response(payload)
