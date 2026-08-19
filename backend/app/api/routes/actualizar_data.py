"""Endpoints de ACTUALIZAR DATA (sección 12 del encargo).

Todos van bajo `Depends(require_admin)` (aplicado al incluir el router en
`app/main.py`, igual que el resto de los routers de negocio).

Deliberadamente NO existe aquí ningún endpoint de escritura: el dry-run y el
commit se hacen con `/api/save/dry-run` y `/api/save/commit` usando el
`preview_id` que devuelve `POST /preview`. Duplicar esos endpoints habría
creado un segundo pipeline de escritura, que es exactamente lo que el encargo
prohíbe (sección 11).

`POST /analizar` nunca modifica ningún archivo: solo lee BD_PRODUCTOS y ZK.
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.actualizar_data import CrearPreviewRequest, CrearPreviewResponse, ProductosPage
from app.models.audit import AuditPreviewRequest
from app.services import actualizar_data_service, audit_service, preview_service
from app.services.zk_consulta_service import CONSULTA_FIELD_SOURCES

router = APIRouter(prefix="/api/actualizar-data", tags=["actualizar-data"])

#: Filtro por sección de la interfaz -> clasificaciones que incluye.
_SECCIONES = {
    "cambios": ("COINCIDENTE_CON_CAMBIOS",),
    "sin-cambios": ("COINCIDENTE_SIN_CAMBIOS",),
    "solo-bd": ("SOLO_EN_BD_PRODUCTOS",),
    "duplicados": ("DUPLICADO_EN_BD_PRODUCTOS", "DUPLICADO_EN_ZK"),
    "conflictos": ("CONFLICTO_DE_NORMALIZACION",),
    "incompletos": ("DATOS_ZK_INCOMPLETOS",),
    "errores": ("ERROR_DE_FUENTE",),
}


@router.get("/campos")
def campos():
    """Los nueve campos que esta función puede proponer, con su origen real en
    ZK. Es la fuente de verdad que la interfaz usa para rotular columnas."""
    return success_response([
        {"campo": nombre, "hoja_zk": hoja, "encabezado_zk": encabezado}
        for nombre, hoja, encabezado in CONSULTA_FIELD_SOURCES
    ])


@router.post("/analizar", dependencies=[Depends(rate_limit("actualizar-data-analizar", limit=6, window_seconds=60))])
def analizar(settings: Settings = Depends(get_settings), usuario: str | None = Query(default=None)):
    """Compara BD_PRODUCTOS contra ZK. SOLO LECTURA: no crea preview, no
    respalda, no escribe, no reserva nada."""
    analisis = actualizar_data_service.analizar(settings, usuario=usuario)
    return success_response(actualizar_data_service.to_response(analisis, settings.APP_ENV))


@router.get("/{analisis_id}/resumen")
def resumen(analisis_id: str, settings: Settings = Depends(get_settings)):
    analisis = actualizar_data_service.get_analisis(analisis_id)
    return success_response(actualizar_data_service.to_response(analisis, settings.APP_ENV))


def _filtrar(analisis, seccion: str | None, buscar: str | None, campo: str | None):
    items = analisis.productos
    if seccion:
        permitidas = _SECCIONES.get(seccion)
        if permitidas is None:
            permitidas = (seccion,)  # permite pasar una clasificación literal
        items = [p for p in items if p.clasificacion in permitidas]
    if campo:
        items = [p for p in items if any(c.campo == campo and c.seleccionable for c in p.campos)]
    if buscar:
        needle = buscar.strip().upper()
        items = [
            p for p in items
            if needle in (p.clave or "")
            or needle in (p.sku or "").upper()
            or needle in (p.descripcion or "").upper()
        ]
    return items


@router.get("/{analisis_id}/productos", response_model=None)
def productos(
    analisis_id: str,
    seccion: str | None = Query(default=None),
    buscar: str | None = Query(default=None),
    campo: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Paginado siempre: un análisis completo son 7.500+ productos y devolverlos
    en una sola respuesta sería inmanejable para el navegador (sección 12)."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    items = _filtrar(analisis, seccion, buscar, campo)
    page = ProductosPage(
        analisis_id=analisis_id, total=len(items), offset=offset, limit=limit,
        items=items[offset:offset + limit],
    )
    return success_response(page)


@router.get("/{analisis_id}/seleccionables")
def seleccionables(analisis_id: str):
    """Todas las claves con al menos un cambio seleccionable, y qué campos.
    Permite a la interfaz ofrecer «seleccionar todos los válidos» sin traer
    los 7.500 productos completos."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    return success_response([
        {"clave": p.clave, "campos": [c.campo for c in p.campos if c.seleccionable]}
        for p in analisis.productos if p.cambios_seleccionables
    ])


@router.post("/preview", dependencies=[Depends(rate_limit("preview", limit=30, window_seconds=60))])
def crear_preview(request: CrearPreviewRequest, settings: Settings = Depends(get_settings)):
    """Convierte la selección en un PREVIEW INMUTABLE, reutilizando el pipeline
    EDIT existente sin modificarlo. Revalida antes los fingerprints de ambas
    fuentes; si cambiaron, falla con PREVIEW_SOURCE_CHANGED.

    Sigue sin escribir en ningún Excel: solo persiste el preview en
    `data/bd_mejorada_meta.sqlite3`, igual que `/api/audit/preview-edit`.
    """
    analisis = actualizar_data_service.get_analisis(request.analisis_id)
    filas, celdas, campos_usados = actualizar_data_service.build_rows_from_selection(
        settings, analisis, request.seleccion
    )

    audit_request = AuditPreviewRequest(usuario=request.usuario, filas=filas)
    auditoria = audit_service.preview_edit(settings, audit_request)
    preview_id = preview_service.create_preview(settings, audit_request, auditoria)

    with preview_service.history_db.session(settings.META_DB_PATH) as conn:
        row = preview_service.history_db.get_preview(conn, preview_id)

    payload = CrearPreviewResponse(
        preview_id=preview_id, analisis_id=request.analisis_id,
        productos_seleccionados=len(filas), celdas_seleccionadas=celdas,
        campos_involucrados=campos_usados, auditoria=auditoria.model_dump(mode="json"),
    )
    return success_response(payload, metadata={"preview_id": preview_id, "expires_at": row["expires_at"]})


@router.get("/{analisis_id}/exportar", response_model=None)
def exportar(analisis_id: str, seccion: str | None = Query(default=None)):
    """Auditoría en CSV (UTF-8 con BOM para que Excel lo abra bien). No modifica
    ninguna fuente: es una proyección del análisis ya calculado."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    items = _filtrar(analisis, seccion, None, None)

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow([
        "Clasificacion", "Modelo", "SKU", "Descripcion", "Fila BD", "Fila TOTAL_ZK", "Fila SISTEMAS",
        "Campo", "Encabezado", "Antes", "Despues", "Tipo de cambio", "Hoja ZK", "Encabezado ZK",
        "Seleccionable", "Advertencia", "Errores",
    ])
    for p in items:
        if not p.campos:
            writer.writerow([
                p.clasificacion, p.modelo, p.sku, p.descripcion, p.excel_row, p.fila_total_zk,
                p.fila_sistemas, "", "", "", "", "", "", "", "", " | ".join(p.advertencias),
                " | ".join(p.errores),
            ])
            continue
        for c in p.campos:
            writer.writerow([
                p.clasificacion, p.modelo, p.sku, p.descripcion, p.excel_row, p.fila_total_zk,
                p.fila_sistemas, c.campo, c.encabezado, c.valor_antes, c.valor_despues,
                c.tipo_cambio, c.hoja_zk, c.encabezado_zk, "SI" if c.seleccionable else "NO",
                c.advertencia or "", " | ".join(p.errores),
            ])

    nombre = f"actualizar_data_{seccion or 'todo'}_{analisis_id[:8]}.csv"
    return StreamingResponse(
        iter(["﻿" + buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
