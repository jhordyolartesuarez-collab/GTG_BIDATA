"""Ficha técnica TOGroup + Copilot (fase 2026-09-02).

Solo ADMINISTRADOR (`require_admin`, aplicado al registrar el router).
Feature 100% aislada de BD_PRODUCTOS/XLSM/ZK: solo lee ZK_ORDENAMIENTO.xlsx
(reusando `zk_consulta_service`, solo lectura) y una base auxiliar propia.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    TogroupBatchNotFoundError, TogroupReprocesoInvalidoError,
    TogroupRepuestosTotalEntradaInvalidaError,
)
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.togroup_pipeline import (
    AuditAnswerRequest,
    CopilotCoordinadorIniciarRequest,
    CrearLoteRequest,
    TogroupCorreccionRequest,
    TogroupDesdeModelosRequest,
    TogroupDesdePackingRequest,
    TogroupEncolarRequest,
    OtrasMarcasEnviarRequest,
    OtrasMarcasGuardarRequest,
    OtrasMarcasTraerRequest,
    TogroupPackingRutaRequest,
    TogroupPipelineDirRutaRequest,
    TogroupPlantillaPersonalizadaRequest,
    TogroupRepararPromptLoteRequest,
    TogroupRepararPromptRequest,
    TogroupReprocesarConfirmarRequest,
    TogroupReutilizarFuentesLoteRequest,
    TogroupReutilizarFuentesRequest,
    TogroupRepuestosTotalRequest,
    TogroupSpecsLineasRutaRequest,
    TogroupVistaRequest,
)
from app.services import copilot_bridge_service as bridge
from app.services import descripcion_solicitud_service as descripciones
from app.services import fichas_otras_marcas_service as otras_marcas
from app.services import history_db
from app.services import togroup_copilot_coordinator as coordinator
from app.services import repuestos_total_service as repuestos_total
from app.services import repuestos_total_recolector as recolector
from app.services import togroup_pipeline_service as pipeline

router = APIRouter(prefix="/api/admin/togroup-pipeline", tags=["togroup-pipeline"])
#: Prefijo distinto (encargo explícito) -- el perfil/estado del bridge no son
#: propiedad de un lote en particular.
copilot_router = APIRouter(prefix="/api/admin/copilot", tags=["copilot-bridge"])


@router.post("/batches", dependencies=[Depends(rate_limit("togroup-crear-lote", limit=5, window_seconds=300))])
def crear_lote(body: CrearLoteRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    batch_id = pipeline.crear_lote(
        settings, usuario=user["username"], modo=body.modo, codigos=body.codigos,
        packing_prefix=body.packing_prefix, packing_numero=body.packing_numero,
        workers_copilot=body.workers_copilot, forzar_scraping=body.forzar_scraping,
        incluir_repuestos=body.incluir_repuestos,
    )
    return success_response({"batch_id": batch_id})


@router.post(
    "/batches/desde-packing",
    dependencies=[Depends(rate_limit("togroup-desde-packing", limit=10, window_seconds=60))],
)
def armar_lote_desde_packing(
    body: TogroupDesdePackingRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Packing ya scrapeado -> un lote con todos sus items listos para encolar,
    sin scraping nuevo ni envío -- ver `pipeline.armar_lote_desde_packing`."""
    return success_response(pipeline.armar_lote_desde_packing(
        settings, usuario=user["username"], prefijo=body.packing_prefix, numero=body.packing_numero,
        incluir_repuestos=body.incluir_repuestos,
    ))


@router.post(
    "/batches/desde-modelos",
    dependencies=[Depends(rate_limit("togroup-desde-modelos", limit=10, window_seconds=60))],
)
def armar_lote_desde_modelos(
    body: TogroupDesdeModelosRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Igual que `/batches/desde-packing` para una lista pegada de Modelo/SKU."""
    return success_response(pipeline.armar_lote_desde_modelos(
        settings, usuario=user["username"], codigos=body.codigos, incluir_repuestos=body.incluir_repuestos,
    ))


@router.get("/batches/ultimo", dependencies=[Depends(rate_limit("togroup-ultimo-lote", limit=120, window_seconds=60))])
def ultimo_lote(settings: Settings = Depends(get_settings)):
    # Ruta literal -- tiene que quedar ANTES de /batches/{batch_id} o el path
    # param se come "ultimo" como si fuera un batch_id (mismo patrón que
    # items-con-fuentes más abajo).
    return success_response(pipeline.obtener_ultimo_lote(settings))


# Vista compartida entre dispositivos (2026-10-27): cada dispositivo la consulta
# cada pocos segundos y la guarda al cambiar algo; gana el último guardado.
@router.get("/vista", dependencies=[Depends(rate_limit("togroup-vista", limit=300, window_seconds=60))])
def vista(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_togroup_vista(conn, user["username"])
    if fila is None:
        return success_response(None)
    return success_response({"version": fila["version"], "estado": json.loads(fila["estado_json"])})


@router.post("/vista", dependencies=[Depends(rate_limit("togroup-vista-guardar", limit=120, window_seconds=60))])
def guardar_vista(body: TogroupVistaRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        version = history_db.set_togroup_vista(
            conn, usuario=user["username"], estado_json=body.model_dump_json(), ahora=datetime.now(timezone.utc).isoformat(),
        )
    return success_response({"version": version})


@router.get("/batches/{batch_id}", dependencies=[Depends(rate_limit("togroup-estado", limit=120, window_seconds=60))])
def estado(batch_id: str, settings: Settings = Depends(get_settings)):
    return success_response(pipeline.get_estado(settings, batch_id))


#: Cada cuánto revisa el hilo del stream si el estado cambió.
_SSE_INTERVALO_SEG = 0.7
#: Duración máxima de UNA conexión SSE -- EventSource del navegador reconecta
#: solo apenas se corta, así que esto no interrumpe la sincronización; solo
#: evita dejar un hilo/conexión SQLite colgado para siempre con una pestaña
#: olvidada abierta.
_SSE_DURACION_MAXIMA_SEG = 600


@router.get(
    "/batches/{batch_id}/stream",
    dependencies=[Depends(rate_limit("togroup-stream", limit=20, window_seconds=60))],
)
async def stream_estado(
    batch_id: str, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Server-Sent Events: empuja el estado del lote apenas cambia (fase
    2026-09-17, sincronización entre dispositivos -- dos pestañas mirando el
    mismo lote se ven reflejadas sin recargar). Se llama sincrónicamente acá
    ANTES de abrir el stream para que un batch_id inexistente siga dando el
    404 normal (DomainError) en vez de un stream vacío.

    Reusa `get_estado()` tal cual y compara un hash del JSON para decidir si
    hay algo nuevo que mandar, en vez de instrumentar cada punto de escritura
    -- hay demasiados y dispersos (pipeline_service, bridge, el coordinador
    de cola en su propio hilo de fondo) para garantizar que ninguno se
    olvide. Misma idea que CJ/CK/CL: una sola fuente de verdad leída, nunca
    la regla duplicada en varios lugares.

    Nunca llama a `request.is_disconnected()`: no hace falta -- si el
    cliente ya se fue, el próximo `yield` falla al escribir sobre la
    conexión cerrada y el servidor ASGI cancela el generador solo. Un
    `is_disconnected()` explícito además se cuelga bajo `TestClient`
    (comprobado en la fase 2026-09-17: el chequeo espera un mensaje de
    desconexión que el transporte de pruebas nunca manda)."""
    estado_inicial = pipeline.get_estado(settings, batch_id)

    async def eventos():
        estado_actual = estado_inicial
        ultimo_hash: str | None = None
        inicio = time.monotonic()
        while time.monotonic() - inicio < _SSE_DURACION_MAXIMA_SEG:
            hash_actual = hashlib.sha256(
                json.dumps(estado_actual, sort_keys=True, default=str).encode()
            ).hexdigest()
            if hash_actual != ultimo_hash:
                ultimo_hash = hash_actual
                yield f"data: {json.dumps(success_response(estado_actual), default=str)}\n\n"
            await asyncio.sleep(_SSE_INTERVALO_SEG)
            try:
                estado_actual = await asyncio.to_thread(pipeline.get_estado, settings, batch_id)
            except TogroupBatchNotFoundError:
                break

    return StreamingResponse(eventos(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# --------------------------------------------------------------------------
# Ficha de repuestos TOTAL (2026-09-30). Sin estado, sin archivos, sin base
# auxiliar: recibe el texto pegado y devuelve las fichas generadas (o el
# motivo por fila rechazada). Ruta literal -- va antes de las rutas con
# parámetro de ruta, como `/batches/ultimo`.
# --------------------------------------------------------------------------

@router.post(
    "/repuestos-total/generar",
    dependencies=[Depends(rate_limit("togroup-repuestos-total", limit=30, window_seconds=60))],
)
def generar_repuestos_total(
    body: TogroupRepuestosTotalRequest, settings: Settings = Depends(get_settings),
):
    try:
        return success_response(repuestos_total.generar_lote(body.texto, pipeline.resolver_descripcion_zk(settings)))
    except repuestos_total.EntradaInvalida as exc:
        raise TogroupRepuestosTotalEntradaInvalidaError(str(exc)) from exc


@router.post(
    "/repuestos-total/recolectar",
    dependencies=[Depends(rate_limit("togroup-repuestos-recolectar", limit=10, window_seconds=60))],
)
def recolectar_repuestos_total(body: TogroupRepuestosTotalRequest, settings: Settings = Depends(get_settings)):
    """Arranca en segundo plano la recolección desde AMS/togroup (un modelo por
    línea en `texto`); el avance se consulta con GET."""
    return success_response(recolector.iniciar(settings, body.texto))


@router.get("/repuestos-total/recolectar")
def estado_recoleccion_repuestos_total():
    return success_response(recolector.estado())


@router.post("/repuestos-total/recolectar/parar")
def parar_recoleccion_repuestos_total():
    return success_response(recolector.parar())


# --------------------------------------------------------------------------
# Fase 2B.3: catálogo de ítems ya scrapeados, para reutilizar sus fuentes sin
# repetir el scraping de TOGroup. Ambos son cross-lote (no cuelgan de un
# batch_id) -- por eso van antes de las rutas /batches/{batch_id}/....
# --------------------------------------------------------------------------

@router.get(
    "/items-con-fuentes",
    dependencies=[Depends(rate_limit("togroup-items-con-fuentes", limit=60, window_seconds=60))],
)
def items_con_fuentes(settings: Settings = Depends(get_settings)):
    return success_response(pipeline.listar_items_con_fuentes(settings))


@router.post(
    "/items-con-fuentes/reutilizar",
    dependencies=[Depends(rate_limit("togroup-reutilizar-fuentes", limit=20, window_seconds=60))],
)
def reutilizar_fuentes(
    body: TogroupReutilizarFuentesRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    nuevo_batch_id = pipeline.reutilizar_fuentes(
        settings, usuario=user["username"], batch_id_origen=body.batch_id, codigo_origen=body.codigo_ingresado,
    )
    return success_response({"batch_id": nuevo_batch_id})


@router.post(
    "/items-con-fuentes/reutilizar-lote",
    dependencies=[Depends(rate_limit("togroup-reutilizar-fuentes-lote", limit=20, window_seconds=60))],
)
def reutilizar_fuentes_lote(
    body: TogroupReutilizarFuentesLoteRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Varios orígenes -> UN SOLO lote nuevo (fase de reutilización múltiple).
    Nunca dispara el scraper de TOGroup, nunca toca los items de origen --
    ver `pipeline.reutilizar_fuentes_lote`."""
    resultado = pipeline.reutilizar_fuentes_lote(
        settings, usuario=user["username"],
        origenes=[(o.batch_id, o.codigo_ingresado) for o in body.origenes],
    )
    return success_response(resultado)


# --- Solicitudes de cambio de descripción para WhatsApp (2026-09-29) --------

class _DescripcionEditarBody(BaseModel):
    descripcion_nueva: str = Field(min_length=1, max_length=500)


class _DescripcionEnviadasBody(BaseModel):
    ids: list[int] = Field(max_length=500)


_rate_descripciones = Depends(rate_limit("togroup-descripciones", limit=120, window_seconds=60))


@router.get("/descripciones", dependencies=[_rate_descripciones])
def listar_descripciones(settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response(descripciones.listar(settings, conn))


@router.patch("/descripciones/{solicitud_id}", dependencies=[_rate_descripciones])
def editar_descripcion(solicitud_id: int, body: _DescripcionEditarBody, settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        descripciones.editar(conn, solicitud_id, body.descripcion_nueva)
    return success_response({"ok": True})


@router.post("/descripciones/marcar-enviadas", dependencies=[_rate_descripciones])
def marcar_descripciones_enviadas(
    body: _DescripcionEnviadasBody, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response({"marcadas": descripciones.marcar_enviadas(conn, body.ids, user["username"])})


@router.post(
    "/batches/{batch_id}/cancel",
    dependencies=[Depends(rate_limit("togroup-cancelar", limit=10, window_seconds=60))],
)
def cancelar(batch_id: str, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    pipeline.cancelar_lote(settings, batch_id)
    return success_response(pipeline.get_estado(settings, batch_id))


@router.get(
    "/batches/{batch_id}/export.xlsx",
    dependencies=[Depends(rate_limit("togroup-export", limit=20, window_seconds=60))],
)
def exportar(batch_id: str, settings: Settings = Depends(get_settings)):
    contenido = pipeline.exportar_xlsx(settings, batch_id)
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="fichas_togroup_{batch_id}.xlsx"'},
    )


# --------------------------------------------------------------------------
# Fase 2A: fuentes/prompt preparados por item. Nunca contenido binario --
# solo metadatos, rutas relativas y texto. Solo ADMINISTRADOR (heredado del
# router); `codigo_ingresado` y `batch_id` son claves de búsqueda en la base
# auxiliar, nunca una ruta de archivo -- ningún endpoint de este archivo
# recibe una ruta del cliente.
# --------------------------------------------------------------------------

@router.get(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/fuentes",
    dependencies=[Depends(rate_limit("togroup-fuentes", limit=60, window_seconds=60))],
)
def fuentes(batch_id: str, codigo_ingresado: str, settings: Settings = Depends(get_settings)):
    return success_response(pipeline.obtener_fuentes(settings, batch_id, codigo_ingresado))


@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/abrir-ubicacion",
    dependencies=[Depends(rate_limit("togroup-abrir-ubicacion", limit=20, window_seconds=60))],
)
def abrir_ubicacion(batch_id: str, codigo_ingresado: str, settings: Settings = Depends(get_settings)):
    return success_response(pipeline.abrir_ubicacion_fuentes(settings, batch_id, codigo_ingresado))


@router.get(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/prompt",
    dependencies=[Depends(rate_limit("togroup-prompt", limit=60, window_seconds=60))],
)
def prompt(batch_id: str, codigo_ingresado: str, settings: Settings = Depends(get_settings)):
    return success_response(pipeline.obtener_prompt(settings, batch_id, codigo_ingresado))


@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/preparar",
    dependencies=[Depends(rate_limit("togroup-preparar", limit=20, window_seconds=60))],
)
def preparar_con_version(
    batch_id: str, codigo_ingresado: str, body: TogroupRepararPromptRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Fase 2B.2: re-prepara las fuentes de UN item y le fija una plantilla.
    NO envía nada a Copilot ni habilita la cola -- solo recalcula
    `fuentes_json`/`prompt_version`. Rechaza cualquier item que ya haya
    tenido un envío real (ver `pipeline.repreparar_con_version`)."""
    return success_response(
        pipeline.repreparar_con_version(settings, batch_id, codigo_ingresado, version=body.version)
    )


@router.post(
    "/batches/{batch_id}/preparar",
    dependencies=[Depends(rate_limit("togroup-preparar-lote", limit=10, window_seconds=60))],
)
def preparar_lote_con_version(
    batch_id: str, body: TogroupRepararPromptLoteRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """"Preparar todos": mismo `repreparar_con_version` item por item, en un
    solo request. Un fallo de un item no corta a los demás."""
    fallidos = []
    for codigo in body.codigos:
        try:
            pipeline.repreparar_con_version(settings, batch_id, codigo, version=body.version)
        except Exception:
            fallidos.append(codigo)
    return success_response({"total": len(body.codigos), "fallidos": len(fallidos), "codigos_fallidos": fallidos})


# --------------------------------------------------------------------------
# Fase 2026-09-03: plantilla de prompt editable desde la interfaz
# (version="custom"). Cross-lote, como items-con-fuentes -- por eso no cuelga
# de /batches/{batch_id}.
# --------------------------------------------------------------------------

@router.get(
    "/plantilla-personalizada",
    dependencies=[Depends(rate_limit("togroup-plantilla-get", limit=60, window_seconds=60))],
)
def plantilla_personalizada(
    repuestos: bool = False, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """`?repuestos=true`: la plantilla de los repuestos -SP-."""
    return success_response(pipeline.obtener_plantilla_personalizada(settings, repuestos=repuestos))


@router.post(
    "/plantilla-personalizada",
    dependencies=[Depends(rate_limit("togroup-plantilla-put", limit=20, window_seconds=60))],
)
def guardar_plantilla_personalizada(
    body: TogroupPlantillaPersonalizadaRequest, repuestos: bool = False,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(pipeline.guardar_plantilla_personalizada(
        settings, texto=body.texto, usuario=user["username"], repuestos=repuestos))


# --------------------------------------------------------------------------
# Fichas de otras marcas (2026-12-03, docs/FICHAS_OTRAS_MARCAS.md): nota y fotos
# escogidas por packing, sin scraping de TOGroup.
# --------------------------------------------------------------------------

_rate_otras = Depends(rate_limit("otras-marcas", limit=240, window_seconds=60))


@router.get("/otras-marcas/packings", dependencies=[_rate_otras])
def otras_marcas_packings(settings: Settings = Depends(get_settings)):
    return success_response(otras_marcas.packings(settings))


@router.get("/otras-marcas/plantilla", dependencies=[_rate_otras])
def otras_marcas_plantilla(settings: Settings = Depends(get_settings)):
    return success_response(pipeline.obtener_plantilla_personalizada(settings, otras_marcas=True))


@router.post("/otras-marcas/plantilla", dependencies=[_rate_otras])
def otras_marcas_guardar_plantilla(
    body: TogroupPlantillaPersonalizadaRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(pipeline.guardar_plantilla_personalizada(
        settings, texto=body.texto, usuario=user["username"], otras_marcas=True))


@router.get("/otras-marcas/{prefijo}/{numero}", dependencies=[_rate_otras])
def otras_marcas_lista(prefijo: str, numero: int, settings: Settings = Depends(get_settings)):
    return success_response(otras_marcas.lista(settings, prefijo, numero))


@router.post(
    "/otras-marcas/{prefijo}/{numero}/enviar",
    dependencies=[Depends(rate_limit("otras-marcas-enviar", limit=20, window_seconds=60))],
)
def otras_marcas_enviar(
    prefijo: str, numero: int, body: OtrasMarcasEnviarRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(otras_marcas.enviar(settings, prefijo, numero, body.modelos, usuario=user["username"]))


@router.get("/otras-marcas/{prefijo}/{numero}/modelos/{modelo}", dependencies=[_rate_otras])
def otras_marcas_detalle(prefijo: str, numero: int, modelo: str, settings: Settings = Depends(get_settings)):
    return success_response(otras_marcas.detalle(settings, prefijo, numero, modelo))


@router.patch("/otras-marcas/{prefijo}/{numero}/modelos/{modelo}", dependencies=[_rate_otras])
def otras_marcas_guardar(
    prefijo: str, numero: int, modelo: str, body: OtrasMarcasGuardarRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(otras_marcas.guardar(
        settings, prefijo, numero, modelo, usuario=user["username"],
        **body.model_dump(exclude_none=True),
    ))


@router.post("/otras-marcas/{prefijo}/{numero}/modelos/{modelo}/traer", dependencies=[_rate_otras])
def otras_marcas_traer(
    prefijo: str, numero: int, modelo: str, body: OtrasMarcasTraerRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(otras_marcas.traer(
        settings, prefijo, numero, modelo, usuario=user["username"], **body.model_dump()))


# --------------------------------------------------------------------------
# Fase 2026-09-07: ruta configurable del Excel de packings (`config.json`
# del pipeline). Cross-lote, como items-con-fuentes/plantilla-personalizada.
# --------------------------------------------------------------------------

@router.get(
    "/packing-source",
    dependencies=[Depends(rate_limit("togroup-packing-source-get", limit=60, window_seconds=60))],
)
def packing_source(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(pipeline.obtener_ruta_packing(settings))


@router.post(
    "/packing-source",
    dependencies=[Depends(rate_limit("togroup-packing-source-put", limit=20, window_seconds=60))],
)
def guardar_packing_source(
    body: TogroupPackingRutaRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(
        pipeline.actualizar_ruta_packing(settings, ruta=body.ruta, usuario=user["username"])
    )


# --------------------------------------------------------------------------
# Fase 2026-09-16: ruta configurable del Excel de medida/peso (`config.json`
# del pipeline, misma clave que packings) y de TOGROUP_PIPELINE_DIR (override
# en la base auxiliar -- ver docstring de `actualizar_ruta_pipeline_dir`).
# --------------------------------------------------------------------------

@router.get(
    "/specs-lineas-source",
    dependencies=[Depends(rate_limit("togroup-specs-lineas-source-get", limit=60, window_seconds=60))],
)
def specs_lineas_source(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(pipeline.obtener_ruta_specs_lineas(settings))


@router.post(
    "/specs-lineas-source",
    dependencies=[Depends(rate_limit("togroup-specs-lineas-source-put", limit=20, window_seconds=60))],
)
def guardar_specs_lineas_source(
    body: TogroupSpecsLineasRutaRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(
        pipeline.actualizar_ruta_specs_lineas(settings, ruta=body.ruta, usuario=user["username"])
    )


@router.get(
    "/pipeline-dir-source",
    dependencies=[Depends(rate_limit("togroup-pipeline-dir-source-get", limit=60, window_seconds=60))],
)
def pipeline_dir_source(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(pipeline.obtener_ruta_pipeline_dir(settings))


@router.post(
    "/pipeline-dir-source",
    dependencies=[Depends(rate_limit("togroup-pipeline-dir-source-put", limit=20, window_seconds=60))],
)
def guardar_pipeline_dir_source(
    body: TogroupPipelineDirRutaRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(
        pipeline.actualizar_ruta_pipeline_dir(settings, ruta=body.ruta, usuario=user["username"])
    )


# --------------------------------------------------------------------------
# Fase 2B: bridge Selenium de Copilot. `start`/`audit-answer` responden
# rápido -- el trabajo real de Selenium corre en un hilo de fondo (ver
# `copilot_bridge_service`), nunca sobre la petición HTTP misma.
# --------------------------------------------------------------------------

@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/copilot/start",
    dependencies=[Depends(rate_limit("togroup-copilot-start", limit=20, window_seconds=60))],
)
def copilot_start(
    batch_id: str, codigo_ingresado: str,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    bridge.iniciar_envio(settings, batch_id, codigo_ingresado)
    return success_response(pipeline.get_estado(settings, batch_id))


@router.post(
    "/batches/{batch_id}/copilot/encolar",
    dependencies=[Depends(rate_limit("togroup-copilot-encolar", limit=20, window_seconds=60))],
)
def copilot_encolar(
    batch_id: str, body: TogroupEncolarRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Habilita varios items para el coordinador de cola de una sola vez --
    nunca dispara el envío acá mismo (eso lo hace
    `COPILOT_COORDINATOR_ENABLED` + `togroup_copilot_coordinator`, de a un
    item por vez)."""
    resultados = bridge.encolar_items(settings, batch_id, body.codigos_ingresados)
    return success_response({
        "resultados": [
            {"codigo_ingresado": codigo, "encolado": r["encolado"], "motivo": r["motivo"]}
            for codigo, r in resultados.items()
        ],
    })


@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/copilot/reintentar-manual",
    dependencies=[Depends(rate_limit("togroup-copilot-reintentar-manual", limit=20, window_seconds=60))],
)
def copilot_reintentar_manual(
    batch_id: str, codigo_ingresado: str,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Recuperación manual de un item ERROR_REQUIERE_REVISION, o de una
    auditoría/corrección varada por un chat de Copilot ya no recuperable --
    exige este clic explícito, nunca se dispara sola. Ver el docstring de
    `bridge.reintentar_manualmente_tras_revision` para los estados
    aceptados y el riesgo aceptado (posible envío duplicado a Copilot)."""
    bridge.reintentar_manualmente_tras_revision(settings, batch_id, codigo_ingresado, user["username"])
    return success_response(pipeline.get_estado(settings, batch_id))


@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/copilot/corregir",
    dependencies=[Depends(rate_limit("togroup-copilot-corregir", limit=20, window_seconds=60))],
)
def copilot_corregir(
    batch_id: str, codigo_ingresado: str, body: TogroupCorreccionRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Recuperación manual de un item ERROR por respuesta mal formada --
    reabre la MISMA conversación de Copilot con un mensaje escrito a mano,
    a diferencia de reintentar-manual (que arranca una conversación nueva).
    Ver el docstring de `bridge.enviar_correccion_manual`."""
    bridge.enviar_correccion_manual(settings, batch_id, codigo_ingresado, body.mensaje, user["username"])
    bridge.reanudar_respondidas_sin_coordinador(settings)
    return success_response(pipeline.get_estado(settings, batch_id))


@router.post(
    "/batches/{batch_id}/audit-answer",
    dependencies=[Depends(rate_limit("togroup-copilot-audit-answer", limit=20, window_seconds=60))],
)
def copilot_audit_answer(
    batch_id: str, body: AuditAnswerRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    codigo_ingresado = _codigo_por_modelo(settings, batch_id, body.modelo)
    bridge.enviar_respuesta_auditoria(settings, batch_id, codigo_ingresado, body.modelo, body.respuesta)
    bridge.reanudar_respondidas_sin_coordinador(settings)
    return success_response(pipeline.get_estado(settings, batch_id))


# --------------------------------------------------------------------------
# Fase 2B.1: reprocesamiento manual de una respuesta ya guardada. Nunca abre
# Copilot, nunca envía nada -- `preview` es de solo lectura,
# `confirmar` exige `confirmar: true` explícito en el body.
# --------------------------------------------------------------------------

@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/reprocesar-preview",
    dependencies=[Depends(rate_limit("togroup-reprocesar-preview", limit=30, window_seconds=60))],
)
def reprocesar_preview(
    batch_id: str, codigo_ingresado: str,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(pipeline.reprocesar_respuesta_guardada(settings, batch_id, codigo_ingresado))


@router.post(
    "/batches/{batch_id}/items/{codigo_ingresado:path}/reprocesar-confirmar",
    dependencies=[Depends(rate_limit("togroup-reprocesar-confirmar", limit=10, window_seconds=60))],
)
def reprocesar_confirmar(
    batch_id: str, codigo_ingresado: str, body: TogroupReprocesarConfirmarRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    if not body.confirmar:
        raise TogroupReprocesoInvalidoError("Confirmación explícita requerida (confirmar: true).")
    pipeline.confirmar_reprocesamiento(settings, batch_id, codigo_ingresado, usuario=user["username"])
    return success_response(pipeline.get_estado(settings, batch_id))


def _codigo_por_modelo(settings: Settings, batch_id: str, modelo: str) -> str:
    """`audit-answer` identifica el item por MODELO (contrato pedido), no por
    `codigo_ingresado` -- se resuelve acá, una sola vez, reusando
    `get_estado` (ya trae todos los items del lote)."""
    estado = pipeline.get_estado(settings, batch_id)
    objetivo = modelo.strip().upper()
    for it in estado["items"]:
        if (it["modelo_resuelto"] or "").strip().upper() == objetivo:
            return it["codigo_ingresado"]
    raise TogroupBatchNotFoundError(f"No hay ningún item del modelo '{modelo}' en el lote '{batch_id}'.")


@copilot_router.post(
    "/profile/open",
    dependencies=[Depends(rate_limit("copilot-profile-open", limit=10, window_seconds=60))],
)
def copilot_profile_open(
    worker_id: int = 0, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    bridge.abrir_perfil(settings, worker_id=worker_id)
    return success_response(bridge.estado_bridge(settings, worker_id=worker_id))


@copilot_router.post(
    "/profile/close",
    dependencies=[Depends(rate_limit("copilot-profile-close", limit=10, window_seconds=60))],
)
def copilot_profile_close(
    worker_id: int = 0, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    bridge.cerrar_perfil(settings, worker_id=worker_id)
    return success_response(bridge.estado_bridge(settings, worker_id=worker_id))


class CerebroRequest(BaseModel):
    cerebro: Literal["copilot", "gemini", "aistudio"]


@copilot_router.get("/cerebro")
def copilot_cerebro(settings: Settings = Depends(get_settings)):
    """Cerebro de IA activo y los elegibles (Estado técnico)."""
    return success_response(bridge.opciones_cerebro(settings))


@copilot_router.post(
    "/cerebro",
    dependencies=[Depends(rate_limit("copilot-cerebro", limit=20, window_seconds=60))],
)
def copilot_cambiar_cerebro(body: CerebroRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(bridge.cambiar_cerebro(settings, body.cerebro, user["username"]))


class ModeloGeminiRequest(BaseModel):
    modelo: Literal["gemini-3.5-flash-lite", "gemini-4-hydrogen"]  # = gemini_api_driver.MODELOS_GEMINI


@copilot_router.post(
    "/cerebro/gemini-modelo",
    dependencies=[Depends(rate_limit("copilot-gemini-modelo", limit=20, window_seconds=60))],
)
def copilot_cambiar_modelo_gemini(
    body: ModeloGeminiRequest, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    return success_response(bridge.cambiar_modelo_gemini(settings, body.modelo, user["username"]))


@copilot_router.get(
    "/status",
    dependencies=[Depends(rate_limit("copilot-status", limit=120, window_seconds=60))],
)
def copilot_status(worker_id: int = 0, settings: Settings = Depends(get_settings)):
    return success_response(bridge.estado_bridge(settings, worker_id=worker_id))


@copilot_router.get(
    "/status/workers",
    dependencies=[Depends(rate_limit("copilot-status-workers", limit=120, window_seconds=60))],
)
def copilot_status_workers(settings: Settings = Depends(get_settings)):
    """Estado de cada worker `0..n-1`, para la grilla de la UI -- `n` es
    cuántos workers están corriendo AHORA (o 1 si el coordinador está
    parado, para seguir mostrando el worker 0 de siempre)."""
    n = max(1, coordinator.n_workers_corriendo())
    return success_response({"workers": bridge.estado_bridge_workers(settings, n)})


@copilot_router.post(
    "/coordinator/start",
    dependencies=[Depends(rate_limit("copilot-coordinator-start", limit=10, window_seconds=60))],
)
def copilot_coordinator_start(
    body: CopilotCoordinadorIniciarRequest,
    user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Paso explícito del usuario -- nunca se llama solo al levantar el
    backend (ver `main.py` lifespan). Idempotente: si ya está corriendo, no
    cambia la cantidad de workers -- hay que pararlo primero."""
    coordinator.iniciar(settings, n_workers=body.n_workers)
    return success_response(bridge.estado_bridge(settings))


@copilot_router.post(
    "/coordinator/stop",
    dependencies=[Depends(rate_limit("copilot-coordinator-stop", limit=10, window_seconds=60))],
)
def copilot_coordinator_stop(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    coordinator.detener()
    return success_response(bridge.estado_bridge(settings))


@copilot_router.post(
    "/cola/vaciar",
    dependencies=[Depends(rate_limit("copilot-cola-vaciar", limit=10, window_seconds=60))],
)
def copilot_cola_vaciar(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    desencolados = bridge.vaciar_cola(settings, user["username"])
    return success_response({**bridge.estado_bridge(settings), "desencolados": desencolados})
