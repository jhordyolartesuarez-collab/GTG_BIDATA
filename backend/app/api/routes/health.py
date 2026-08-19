from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.metadata import HealthStatus
from app.services import excel_reader, integrity_service, vigente_service

router = APIRouter(prefix="/api", tags=["health"])

# Router PÚBLICO (registrado en app/main.py SIN Depends(require_admin)) --
# a diferencia de /api/health de arriba, estas dos rutas son para un monitor
# externo (el túnel Cloudflare futuro, o un health-check de servicio de
# Windows) que no tiene ni debe tener sesión de administrador. Nunca exponen
# ruta absoluta, hash ni ningún dato salvo booleanos (sección 22 del encargo:
# "No exponer públicamente: rutas completas, hashes completos... contenido
# de archivos, variables secretas").
public_router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health(settings: Settings = Depends(get_settings)):
    excel_principal = integrity_service.check_source_health(settings.EXCEL_PATH, compute_hash=True)
    excel_zk = integrity_service.check_source_health(settings.ZK_PATH, compute_hash=True)
    cache_activa = excel_reader.is_cache_loaded() and vigente_service.is_cache_loaded()
    estado = "ok" if excel_principal.disponible and excel_zk.disponible else "degradado"
    payload = HealthStatus(
        estado=estado,
        excel_principal=excel_principal,
        excel_zk=excel_zk,
        cache_activa=cache_activa,
        timestamp=datetime.now().isoformat(),
    )
    return success_response(payload)


_health_rate_limit = Depends(rate_limit("health", limit=120, window_seconds=60))


@public_router.get("/health/live", dependencies=[_health_rate_limit])
def health_live():
    """El proceso backend está arriba y respondiendo. No toca ningún Excel."""
    return success_response({"vivo": True})


@public_router.get("/health/ready", dependencies=[_health_rate_limit])
def health_ready(settings: Settings = Depends(get_settings)):
    """Listo para atender tráfico: ambos Excel accesibles. Sin hash, sin ruta."""
    excel_principal = integrity_service.check_source_health(settings.EXCEL_PATH, compute_hash=False)
    excel_zk = integrity_service.check_source_health(settings.ZK_PATH, compute_hash=False)
    payload = {
        "listo": excel_principal.disponible and excel_zk.disponible,
        "excel_principal_disponible": excel_principal.disponible,
        "excel_zk_disponible": excel_zk.disponible,
        "escritura_habilitada": settings.WRITE_ENABLED,
        "cache_activa": excel_reader.is_cache_loaded() and vigente_service.is_cache_loaded(),
    }
    return success_response(payload)
