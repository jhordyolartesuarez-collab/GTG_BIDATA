"""Endpoints de ACTUALIZAR DATA (sección 12 del encargo).

Todos van bajo `Depends(require_admin)` (aplicado al incluir el router en
`app/main.py`, igual que el resto de los routers de negocio).

Deliberadamente NO existe aquí ningún endpoint de escritura PRODUCTIVA: el
commit real se hace con `/api/save/dry-run` y `/api/save/commit` usando el
`preview_id` que devuelve `POST /preview`. Duplicar esos endpoints habría
creado un segundo pipeline de escritura, que es exactamente lo que el encargo
prohíbe (sección 11).

`POST /plan/{plan_id}/dry-run` (Fase 5) NO es una excepción a esa regla: corre
sobre una copia descartable del XLSM que se crea y se borra dentro del mismo
servicio (`update_data_dryrun_service`) -- nunca abre lock ni respaldo sobre
`settings.EXCEL_PATH`, nunca llama a `os.replace()`.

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
from app.models.actualizar_data import (
    CandidatasPage,
    CeldaCandidata,
    CeldaRevalidadaResponse,
    CrearPlanRequest,
    CrearPreviewRequest,
    CrearPreviewResponse,
    DryRunRequest,
    DryRunResponse,
    ModoResumen,
    PlanResponse,
    ProductosPage,
    RevalidacionResponse,
    SeleccionProducto,
    SoloEnZkPage,
)
from app.models.audit import AuditPreviewRequest
from app.services import actualizar_data_service, audit_service, history_db, preview_service
from app.services import update_data_dryrun_service as dryrun_service
from app.services import update_data_plan_service as plan_service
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


def _filtrar(
    analisis, seccion: str | None, buscar: str | None, campo: str | None, *,
    marca: str | None = None, familia: str | None = None, subfamilia: str | None = None,
    lnegocio: str | None = None, ck_cambia: bool | None = None, cl_cambia: bool | None = None,
):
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
    if ck_cambia is not None:
        items = [p for p in items if (p.ck_actual != p.ck_propuesto) == ck_cambia]
    if cl_cambia is not None:
        items = [p for p in items if (p.cl_actual != p.cl_propuesto) == cl_cambia]
    # Marca/Familia/Subfamilia/L.NEGOCIO se leen del valor ACTUAL de la fila
    # (no del propuesto): son atributos de clasificación del producto para
    # navegar el listado, no el objeto del cambio en sí.
    deseados = {"marca": marca, "familia": familia, "subfamilia": subfamilia, "lnegocio": lnegocio}
    if any(deseados.values()):
        def _coincide(p):
            fila = analisis.filas_actuales.get(p.clave, {})
            return all(fila.get(k) == v for k, v in deseados.items() if v)
        items = [p for p in items if _coincide(p)]
    return items


@router.get("/{analisis_id}/productos", response_model=None)
def productos(
    analisis_id: str,
    seccion: str | None = Query(default=None),
    buscar: str | None = Query(default=None),
    campo: str | None = Query(default=None),
    marca: str | None = Query(default=None),
    familia: str | None = Query(default=None),
    subfamilia: str | None = Query(default=None),
    lnegocio: str | None = Query(default=None),
    ck_cambia: bool | None = Query(default=None),
    cl_cambia: bool | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Paginado siempre: un análisis completo son 7.500+ productos y devolverlos
    en una sola respuesta sería inmanejable para el navegador (sección 12)."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    items = _filtrar(
        analisis, seccion, buscar, campo, marca=marca, familia=familia,
        subfamilia=subfamilia, lnegocio=lnegocio, ck_cambia=ck_cambia, cl_cambia=cl_cambia,
    )
    page = ProductosPage(
        analisis_id=analisis_id, total=len(items), offset=offset, limit=limit,
        items=items[offset:offset + limit],
    )
    return success_response(page)


@router.get("/{analisis_id}/solo-en-zk", response_model=None)
def solo_en_zk(
    analisis_id: str,
    buscar: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Claves presentes en TOTAL_ZK y ausentes de BD_PRODUCTOS. Solo lectura:
    no hay candidatas de plan porque no hay fila en BD_PRODUCTOS que
    actualizar (para eso existe «Alta desde ZK»)."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    items = analisis.solo_en_zk
    if buscar:
        needle = buscar.strip().upper()
        items = [
            it for it in items
            if needle in it.clave
            or needle in (it.sku or "").upper()
            or needle in (it.descripcion or "").upper()
        ]
    page = SoloEnZkPage(
        analisis_id=analisis_id, total=len(items), offset=offset, limit=limit,
        items=items[offset:offset + limit],
    )
    return success_response(page)


@router.get("/{analisis_id}/seleccionables")
def seleccionables(
    analisis_id: str,
    seccion: str | None = Query(default=None),
    buscar: str | None = Query(default=None),
    campo: str | None = Query(default=None),
):
    """Claves con al menos un cambio seleccionable, y qué campos. Permite a la
    interfaz ofrecer «seleccionar todos los válidos» sin traer los 7.500
    productos completos. Con los mismos filtros que `/productos` devuelve solo
    lo filtrado; con `campo`, solo ese campo de cada producto (filtrar por un
    campo y seleccionar no debe arrastrar los demás cambios de la fila)."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    items = _filtrar(analisis, seccion, buscar, campo)
    return success_response([
        {"clave": p.clave, "campos": [c.campo for c in p.campos if c.seleccionable and (not campo or c.campo == campo)]}
        for p in items if p.cambios_seleccionables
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


@router.get("/{analisis_id}/modos")
def modos(analisis_id: str):
    """Conteo REAL de cada modo contra el análisis vigente. Nunca se codifica
    una cifra fija: si cambian las fuentes, esto cambia con ellas (sección 3
    de FASE 4 del encargo)."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    resultado = []
    for modo in plan_service.MODOS:
        celdas = plan_service.celdas_candidatas(analisis, modo)
        incluidas = [c for c in celdas if c["incluida"]]
        advertencia = None
        if modo != plan_service.MODO_POR_DEFECTO and incluidas:
            advertencia = (
                f"Esta opción incluirá {len(incluidas):,} cambios de {modo.replace('_', ' ').lower()} "
                "según la auditoría actual. El conteo se recalculará si cambian las fuentes."
            ).replace(",", ".")
        resultado.append(ModoResumen(
            modo=modo,
            productos=len({c["clave"] for c in incluidas}),
            celdas=len(incluidas),
            campos=sorted({c["campo"] for c in incluidas}),
            advertencia=advertencia,
        ))
    return success_response(resultado)


def _filtrar_candidatas(
    celdas: list[dict], *, clasificacion: str | None, campo: str | None,
    cambio_sustantivo: bool | None, normalizacion: bool | None, destino_vacio: bool | None,
    incluido: bool | None,
):
    if clasificacion:
        celdas = [c for c in celdas if c["clasificacion"] == clasificacion]
    if campo:
        celdas = [c for c in celdas if c["campo"] == campo]
    if cambio_sustantivo:
        celdas = [c for c in celdas if c["clasificacion"] in plan_service.CLASIFICACIONES_SUSTANTIVAS]
    if normalizacion:
        celdas = [c for c in celdas if c["clasificacion"] in plan_service.CLASIFICACIONES_NORMALIZACION]
    if destino_vacio:
        celdas = [c for c in celdas if c["clasificacion"] == "DESTINO_VACIO_FUENTE_CON_VALOR"]
    if incluido is not None:
        celdas = [c for c in celdas if c["incluida"] == incluido]
    return celdas


@router.get("/{analisis_id}/candidatas", response_model=None)
def candidatas(
    analisis_id: str,
    modo: str = Query(default=plan_service.MODO_POR_DEFECTO),
    clasificacion: str | None = Query(default=None),
    campo: str | None = Query(default=None),
    marca: str | None = Query(default=None),
    familia: str | None = Query(default=None),
    subfamilia: str | None = Query(default=None),
    lnegocio: str | None = Query(default=None),
    cambio_sustantivo: bool | None = Query(default=None),
    normalizacion: bool | None = Query(default=None),
    destino_vacio: bool | None = Query(default=None),
    incluido: bool | None = Query(default=None),
    excluidos: str | None = Query(default=None, description="Claves separadas por coma"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
):
    """Celdas seleccionables de un modo, filtradas. Recalcula sobre el análisis
    en memoria (nunca vuelve a leer el XLSM/ZK): filtrar no re-audita
    (sección FILTROS del encargo)."""
    analisis = actualizar_data_service.get_analisis(analisis_id)
    excluidos_set = frozenset(k.strip() for k in (excluidos or "").split(",") if k.strip())
    celdas = plan_service.celdas_candidatas(analisis, modo, excluidos_set)
    celdas = _filtrar_candidatas(
        celdas, clasificacion=clasificacion, campo=campo, cambio_sustantivo=cambio_sustantivo,
        normalizacion=normalizacion, destino_vacio=destino_vacio, incluido=incluido,
    )
    if marca or familia or subfamilia or lnegocio:
        deseados = {"marca": marca, "familia": familia, "subfamilia": subfamilia, "lnegocio": lnegocio}

        def _coincide(clave: str) -> bool:
            fila = analisis.filas_actuales.get(clave, {})
            return all(fila.get(k) == v for k, v in deseados.items() if v)

        celdas = [c for c in celdas if _coincide(c["clave"])]

    page = CandidatasPage(
        analisis_id=analisis_id, modo=modo, total=len(celdas), offset=offset, limit=limit,
        items=[CeldaCandidata(**c) for c in celdas[offset:offset + limit]],
    )
    return success_response(page)


def _plan_response(plan) -> PlanResponse:
    return PlanResponse(
        plan_id=plan["plan_id"], analisis_id=plan["analisis_id"], usuario=plan["usuario"],
        creado_at=plan["creado_at"], modo=plan["modo"], source_hash=plan["source_hash"],
        zk_hash=plan["zk_hash"], rules_version=plan["rules_version"], code_version=plan["code_version"],
        productos=plan["productos"], celdas=plan["celdas"], excluidas=plan["excluidas"],
        plan_fingerprint=plan["plan_fingerprint"],
    )


@router.post("/{analisis_id}/plan", dependencies=[Depends(rate_limit("actualizar-data-plan", limit=10, window_seconds=60))])
def crear_plan(analisis_id: str, request: CrearPlanRequest, settings: Settings = Depends(get_settings)):
    """Congela el plan INMUTABLE (sección CREAR PLAN INMUTABLE del encargo).

    El plan ES un preview: `plan_id` se hace coincidir con un `preview_id` real
    de `preview_service`, creado aquí reutilizando `build_rows_from_selection` +
    `audit_service.preview_edit` -- el MISMO pipeline EDIT que `/preview`. Así
    el `plan_id` que devuelve este endpoint sirve tal cual para
    `DryRunPanel`/`CommitPanel` (`/api/save/dry-run`, `/api/save/commit`), sin
    una segunda vía de escritura.
    """
    analisis = actualizar_data_service.get_analisis(analisis_id)
    excluidos = frozenset(request.excluidos)

    celdas = plan_service.celdas_candidatas(analisis, request.modo, excluidos)
    incluidas = [c for c in celdas if c["incluida"]]
    preview_id = None
    if incluidas:
        por_clave: dict[str, list[str]] = {}
        for c in incluidas:
            por_clave.setdefault(c["clave"], []).append(c["campo"])
        seleccion = [SeleccionProducto(clave=clave, campos=campos) for clave, campos in por_clave.items()]
        filas, _, _ = actualizar_data_service.build_rows_from_selection(settings, analisis, seleccion)
        audit_request = AuditPreviewRequest(usuario=request.usuario, filas=filas)
        auditoria = audit_service.preview_edit(settings, audit_request)
        preview_id = preview_service.create_preview(settings, audit_request, auditoria)

    plan = plan_service.crear_plan(
        settings, analisis, usuario=request.usuario, modo=request.modo,
        excluidos=excluidos, preview_id=preview_id,
    )
    return success_response(_plan_response(plan))


@router.get("/plan/{plan_id}")
def obtener_plan(plan_id: str, settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        plan = history_db.get_update_data_plan(conn, plan_id)
    if plan is None:
        raise actualizar_data_service.ActualizarDataError(f"No existe el plan '{plan_id}'.")
    return success_response(_plan_response(plan))


@router.post(
    "/plan/{plan_id}/revalidar",
    dependencies=[Depends(rate_limit("actualizar-data-revalidar", limit=20, window_seconds=60))],
)
def revalidar_plan(plan_id: str, settings: Settings = Depends(get_settings)):
    """Auditoría final antes del dry-run/commit: compara A/B/C otra vez contra
    el estado real (sección EJECUTAR AUDITORÍA FINAL). Nunca escribe nada."""
    r = plan_service.revalidar(settings, plan_id)
    payload = RevalidacionResponse(
        plan_id=r.plan_id, fuente_cambio=r.fuente_cambio, zk_cambio=r.zk_cambio,
        procedencia=r.procedencia, productos_desaparecidos=r.productos_desaparecidos,
        celdas=[CeldaRevalidadaResponse(**vars(c)) for c in r.celdas],
        bloqueantes=r.bloqueantes, aplicables=r.aplicables, puede_continuar=r.puede_continuar,
    )
    return success_response(payload)


def _dryrun_response(r) -> DryRunResponse:
    return DryRunResponse(
        operation_id=r.operation_id, plan_id=r.plan_id, modo=r.modo, usuario=r.usuario,
        creado_at=r.creado_at, hash_inicial=r.hash_inicial, hash_final=r.hash_final,
        procedencia=r.procedencia, productos_incluidos=r.productos_incluidos,
        productos_excluidos=r.productos_excluidos, celdas_previstas=r.celdas_previstas,
        celdas_escritas=r.celdas_escritas, celdas_omitidas=r.celdas_omitidas,
        conflictos=r.conflictos, cambios_sustantivos=r.cambios_sustantivos,
        normalizaciones=r.normalizaciones, invariantes=r.invariantes,
        invariantes_fallos=r.invariantes_fallos, resultado=r.resultado,
        duracion_ms=r.duracion_ms, memoria_pico_kb=r.memoria_pico_kb,
        celdas_aplicadas=r.celdas_aplicadas,
    )


@router.post(
    "/plan/{plan_id}/dry-run",
    dependencies=[Depends(rate_limit("actualizar-data-dryrun", limit=10, window_seconds=60))],
)
def ejecutar_dry_run(plan_id: str, request: DryRunRequest, settings: Settings = Depends(get_settings)):
    """Ensayo AISLADO del plan (Fase 5). Copia el XLSM a un archivo
    descartable y escribe SOLO ahí -- nunca sobre `settings.EXCEL_PATH`, nunca
    reutiliza la copia de otro ensayo. No es un endpoint de escritura
    productiva: no hay reemplazo, ni aquí ni en el servicio que invoca."""
    r = dryrun_service.ejecutar(settings, plan_id, usuario=request.usuario)
    return success_response(_dryrun_response(r))


@router.get("/plan/{plan_id}/dry-runs")
def listar_dry_runs(plan_id: str, settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = history_db.list_update_data_dryruns(conn, plan_id)
    return success_response([dryrun_service.resultado_desde_fila(f) for f in filas])


@router.get("/dry-run/{operation_id}")
def obtener_dry_run(operation_id: str, settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_update_data_dryrun(conn, operation_id)
    if fila is None:
        raise actualizar_data_service.ActualizarDataError(f"No existe el dry-run '{operation_id}'.")
    return success_response(dryrun_service.resultado_desde_fila(fila))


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
