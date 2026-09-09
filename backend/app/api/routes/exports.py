"""Exportación de productos a XLSX y su REIMPORTACIÓN (fases 2026-08-25/26).

Ninguna ruta de este archivo escribe en el XLSM ni en ZK. La exportación
escribe en la base auxiliar de SQLite (`exports`, `export_rows`); la
reimportación **no escribe absolutamente nada**: analiza el archivo en memoria
y devuelve la comparación de tres vías. Aplicar sus resultados es el trabajo
del pipeline común de siempre (`/api/audit/preview-hybrid` → `/api/save/...`),
que no se duplica aquí.

Las dos viven juntas a propósito: son las dos mitades del mismo viaje, y la
autoridad de las dos es la misma tabla `exports`.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.export import ExportRequest, ExportSummary
from app.services import export_service, history_db, import_service, xlsx_import_guard
from app.services.xlsx_import_guard import ImportRejected

router = APIRouter(prefix="/api/exports", tags=["exports"])

#: Solo estos caracteres viajan sin escapar en Content-Disposition. El nombre
#: lo genera el servidor (`GTG_BIDATA_EDICION_...`), así que en la práctica
#: siempre pasa -- el saneo está para que siga siendo cierto si mañana alguien
#: hace el nombre configurable. Un `\r` o un `\n` aquí sería inyección de
#: cabeceras.
_NOMBRE_SEGURO = re.compile(r"[^A-Za-z0-9._-]")


def _content_disposition(nombre: str) -> str:
    seguro = _NOMBRE_SEGURO.sub("_", nombre)[:120] or "export.xlsx"
    return f'attachment; filename="{seguro}"'


def _fingerprint_corto(hash_completo: str) -> str:
    """La interfaz nunca muestra un SHA-256 completo (misma regla que la
    metadata del dashboard y la conciliación)."""
    return hash_completo[:12].upper()


@router.post(
    "/products/xlsx",
    dependencies=[Depends(rate_limit("export-xlsx", limit=10, window_seconds=300))],
)
def exportar_productos(
    body: ExportRequest,
    user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Genera un `.xlsx` NUEVO con los productos pedidos y lo devuelve.

    El cliente envía *qué* quiere (unos Modelos o unos filtros), nunca los
    datos: el conjunto se reconstruye aquí contra el libro real. Con
    `selection_mode == "SELECCIONADOS"`, un Modelo que no está en
    BD_PRODUCTOS se busca también en ZK_ORDENAMIENTO.xlsx (ALTA DESDE ZK): si
    resuelve a una única coincidencia se exporta igual, como fila nueva, en
    el MISMO archivo -- nunca en una exportación aparte. Superar el límite es
    un rechazo explícito, nunca un archivo recortado en silencio.
    """
    resultado = export_service.exportar(
        settings,
        usuario=user["username"],
        selection_mode=body.selection_mode,
        identificadores=body.identificadores,
        filtros=body.filtros.model_dump(exclude_none=True),
        workspace_id=body.workspace_id,
    )

    ahora = datetime.now(timezone.utc)
    manifiesto = resultado.manifiesto
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_export(
            conn,
            export_id=resultado.export_id,
            usuario=user["username"],
            created_at=ahora.isoformat(),
            expires_at=export_service.fecha_caducidad(settings, ahora),
            file_name=resultado.file_name,
            source_hash=manifiesto["source_hash"],
            source_size=int(manifiesto["source_size"]),
            source_mtime=manifiesto["source_mtime"],
            zk_hash=manifiesto["zk_hash"],
            rules_version=manifiesto["rules_version"],
            code_version=manifiesto["code_version"],
            header_fingerprint=manifiesto["header_fingerprint"],
            selection_mode=body.selection_mode,
            filters_summary=manifiesto["filters_summary"],
            workspace_id=body.workspace_id,
            total_rows=resultado.total_rows,
            estado="CREATED",
        )
        history_db.insert_export_rows(conn, resultado.export_id, resultado.filas_registro)

    return Response(
        content=resultado.contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": _content_disposition(resultado.file_name),
            # El archivo lleva datos comerciales: nunca en caché de navegador
            # ni de un proxy intermedio.
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            # El id viaja en cabecera porque el cuerpo es el archivo. Es un
            # identificador, no un secreto: sin sesión válida no sirve de nada.
            "X-GTG-Export-Id": resultado.export_id,
            "X-GTG-Export-Rows": str(resultado.total_rows),
        },
    )


async def _cuerpo_acotado(request: Request) -> bytes:
    """El archivo llega como cuerpo crudo, no como `multipart/form-data`.

    Es lo mismo para el navegador (`xhr.send(file)`) y evita añadir
    `python-multipart` al proyecto solo para envolver un único archivo.

    El tope se comprueba DOS veces: contra `Content-Length`, que ahorra la
    subida entera cuando es honesto, y contra los bytes que van llegando, que
    es la comprobación que de verdad protege -- una cabecera se puede mentir.
    """
    declarado = request.headers.get("content-length")
    if declarado and declarado.isdigit() and int(declarado) > xlsx_import_guard.MAX_BYTES:
        raise ImportRejected(
            "ARCHIVO_DEMASIADO_GRANDE",
            f"El archivo supera los {xlsx_import_guard.MAX_BYTES // (1024 * 1024)} MB permitidos.",
        )
    partes: list[bytes] = []
    total = 0
    async for trozo in request.stream():
        total += len(trozo)
        if total > xlsx_import_guard.MAX_BYTES:
            raise ImportRejected(
                "ARCHIVO_DEMASIADO_GRANDE",
                f"El archivo supera los {xlsx_import_guard.MAX_BYTES // (1024 * 1024)} MB permitidos.",
            )
        partes.append(trozo)
    return b"".join(partes)


@router.post(
    "/import/xlsx",
    dependencies=[Depends(rate_limit("import-xlsx", limit=10, window_seconds=300))],
)
async def analizar_reimportacion(
    request: Request,
    user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Analiza un `.xlsx` editado y devuelve la comparación de tres vías.

    **No escribe nada**: ni el XLSM, ni ZK, ni SQLite. Ni siquiera marca la
    exportación como reimportada -- eso pasaría a ser cierto solo si el
    guardado llega a ocurrir, y adivinarlo sería un estado inventado (el mismo
    motivo por el que `DOWNLOADED` no existe).

    Lo que devuelve incluye `fila_propuesta` por producto: esas filas son las
    que el cliente manda después a `/api/audit/preview-hybrid`, el mismo
    endpoint que usa el texto pegado. No hay aquí ninguna vía de escritura
    nueva ni un segundo Modo Híbrido.
    """
    contenido = await _cuerpo_acotado(request)
    return success_response(import_service.analizar(settings, contenido, usuario=user["username"]))


@router.get("")
def listar_exportaciones(
    limite: int = Query(50, ge=1, le=200),
    solo_mias: bool = Query(True, description="Por defecto, solo las del usuario autenticado."),
    user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Historial de exportaciones. Nunca devuelve el archivo ni los valores
    exportados: solo el rastro."""
    ahora = datetime.now(timezone.utc).isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        # Idempotente: marcar las vencidas al leer evita necesitar una tarea
        # programada solo para esto.
        history_db.marcar_exports_caducadas(conn, ahora)
        filas = history_db.list_exports(
            conn, usuario=user["username"] if solo_mias else None, limite=limite,
        )

    return success_response([
        ExportSummary(
            export_id=f["export_id"], usuario=f["usuario"], created_at=f["created_at"],
            expires_at=f["expires_at"], file_name=f["file_name"], total_rows=f["total_rows"],
            estado=f["estado"], selection_mode=f["selection_mode"],
            filters_summary=f["filters_summary"], reimported_at=f["reimported_at"],
            source_fingerprint=_fingerprint_corto(f["source_hash"]),
        )
        for f in filas
    ])
