"""Importar el ZK desde la interfaz (solo ADMINISTRADOR). Cuerpo crudo .xlsx, como las demas importaciones."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import require_admin
from app.api.routes.exports import _cuerpo_acotado
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import zk_import_service
from app.services.zk_import_service import ZkImportError

router = APIRouter(prefix="/api/admin/zk", tags=["zk"])


@router.post("/importar", dependencies=[Depends(rate_limit("zk-import", limit=5, window_seconds=300))])
async def importar_zk(
    request: Request,
    confirmar: str = Query("", description="Debe ser exactamente IMPORTAR."),
    user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    if confirmar != "IMPORTAR":
        raise ZkImportError("Falta la confirmación: escribe IMPORTAR para reemplazar el ZK.")
    contenido = await _cuerpo_acotado(request)
    return success_response(zk_import_service.importar(settings, contenido, usuario=user["username"]))
