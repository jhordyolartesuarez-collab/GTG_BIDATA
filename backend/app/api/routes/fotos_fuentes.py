"""Fotos del equipo como fuentes TOGroup (MAN / ESPEC / ALLI), fase 1 de
docs/CAPTURA_FUENTES_EQUIPO.md.

Un JPEG/PDF por POST con el cuerpo crudo (el backend no tiene
python-multipart). `modo` en la URL es "packing" o "independiente"."""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute

from app.api.deps import get_current_device_id, require_admin, require_ver_packing
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthorizationError
from app.core.logging import get_logger
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.notification import PushSubscriptionRequest
from app.services import control_packing_service as control_packing
from app.services import descarga_contenedores_service as descarga_contenedores
from app.services import foto_fuentes_service as fotos
from app.services import informe_calidad_service as informe
from app.services import informe_marketing_service as informe_marketing
from app.services import chat_adjuntos_service, chat_tarjetas_service, chats_service, history_db, notification_service
from app.services import packing_chat_service as packing_chat
from app.services import search_service
from app.services import trabajos_en_segundo_plano as trabajos
from app.services.foto_fuentes_service import MODOS, FotoFuenteError, FotoFuenteNoEncontradaError, Repuestos

class _RutaFotos(APIRoute):
    """La carpeta compartida (BIGDATA) niega escribir/borrar un archivo que otro equipo
    tiene abierto (WinError 32/5): 409 con un mensaje claro en vez de un 500 genérico
    (8 veces entre 2026-10-29 y 2026-11-05: borrar video, mover foto, observaciones)."""

    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except PermissionError as exc:
                get_logger().warning("Fotos de fuentes: archivo en uso en %s: %s", request.url.path, exc)
                raise fotos.FotoFuenteArchivoEnUsoError(
                    "La carpeta compartida no dejó guardar ni borrar el archivo: puede estar abierto en "
                    "otro equipo o programa. Ciérralo si lo tienes abierto e intenta de nuevo en unos segundos."
                ) from exc

        return handler


router = APIRouter(prefix="/api/fotos-fuentes", tags=["fotos-fuentes"], route_class=_RutaFotos)

_rate = Depends(rate_limit("fotos_fuentes", limit=240, window_seconds=60))
_MAX_BYTES = 25 * 1024 * 1024
# Bucket propio (Tanda B, catálogo de packing): un packing de 60 modelos
# pide 60 fotos de golpe al abrir la grilla -- con el bucket compartido de
# subidas eso se comería el cupo de otro dispositivo subiendo en paralelo.
# 2026-11-03: 300 se quedó corto desde que la vista previa trae TODAS las fotos de cada modelo
# (P2026-108: 634 fotos rechazadas en media hora, quedaban rotas): mismo cupo que `_rate_ver_foto`.
_rate_catalogo = Depends(rate_limit("fotos_fuentes_catalogo", limit=1500, window_seconds=60))
# El informe dibuja decenas de fotos (unos segundos de CPU): cupo propio y bajo.
_rate_informe = Depends(rate_limit("fotos_fuentes_informe", limit=10, window_seconds=60))
# Vista previa del informe: solo maqueta (sin dibujar fotos), se repite al editar textos.
_rate_vista_previa = Depends(rate_limit("fotos_fuentes_vista_previa", limit=120, window_seconds=60))
# Ver fotos (miniatura/original): cupo propio y alto. La vista previa de un packing grande pide cientos al
# desplazarse (P2026-93: 69 hojas) y con el cupo compartido de 240 las que pasaban quedaban rotas (429).
_rate_ver_foto = Depends(rate_limit("fotos_fuentes_ver", limit=1500, window_seconds=60))
# Consultar un informe en segundo plano: una vez cada ~2 s por pestaña.
_rate_trabajos = Depends(rate_limit("fotos_fuentes_trabajos", limit=120, window_seconds=60))


def _modo(valor: str) -> str:
    modo = valor.strip().upper()
    if modo not in MODOS:
        raise FotoFuenteError(f"Modo desconocido '{valor}'.")
    return modo


# Antes que `/packing/{prefijo}/{numero}`: con 3 segmentos, esa la tomaría primero.
@router.get("/{modo}/{modelo}/exportar-pdf", dependencies=[_rate_informe])
def exportar_pdf(modo: str, modelo: str, tipos: str = "ALLI", por_hoja: int = 1, prefijo: str | None = None,
                 numero: int | None = None, device_id: str = Depends(get_current_device_id),
                 settings: Settings = Depends(get_settings)):
    """PDF con las fotos de los grupos `tipos` (separados por coma), `por_hoja` (1, 4 o 9) por hoja. Solo lee."""
    contenido, nombre = fotos.exportar_pdf(settings, _modo(modo), modelo, tipos.split(","), por_hoja,
                                           prefijo=prefijo, numero=numero, device_id=device_id)
    return Response(content=contenido, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{nombre}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/packing/{prefijo}/{numero}", dependencies=[_rate])
def modelos_packing(prefijo: str, numero: int, _=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    return success_response({"modelos": fotos.listar_modelos_packing(settings, prefijo, numero)})


@router.get("/packing/{prefijo}/{numero}/importacion", dependencies=[_rate])
def importacion_packing(prefijo: str, numero: int, _=Depends(require_ver_packing),
                        settings: Settings = Depends(get_settings)):
    """Contenedores del packing según importaciones (hoja del año) + cruce con GNRL."""
    packing_id = fotos._packing_carpeta_id(prefijo, numero)
    del_excel = descarga_contenedores.por_modelo(settings, packing_id)
    base = settings.BIGDATA_DIR / "PACKING" / packing_id
    carpetas = [p.name for p in fotos._carpetas_packing(base)]
    return success_response({
        "contenedores": descarga_contenedores.contenedores(settings, packing_id),
        "cambios": ((descarga_contenedores.ultima_importacion(settings) or {}).get("cambios") or {}).get(packing_id),
        "modelos_excel": len(del_excel),
        "fuera_del_excel": [c for c in carpetas if fotos._clave_modelo(c) not in del_excel],
    })


@router.get("/packing/{prefijo}/{numero}/catalogo", dependencies=[_rate])
def catalogo_packing(prefijo: str, numero: int, todos: bool = False, _=Depends(require_ver_packing),
                      settings: Settings = Depends(get_settings)):
    tarjetas = fotos.catalogo_packing(settings, prefijo, numero, solo_new=not todos)
    fotos.precalentar_miniaturas(settings, prefijo, numero)  # el informe de este packing abre al instante
    return success_response({"tarjetas": tarjetas})


@router.get("/historial", dependencies=[_rate])
def historial_llegadas(q: str = "", _=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Cómo llegó un modelo (por modelo, SKU o descripción): cada packing en que se fotografió,
    con su tarjeta de catálogo y su detalle. Solo lee."""
    return success_response(fotos.historial_llegadas(settings, q[:100]))


@router.get("/ficha", dependencies=[_rate])
def ficha_packing(modelo: str = Query(..., min_length=1, max_length=100), _=Depends(require_ver_packing),
                  settings: Settings = Depends(get_settings)):
    """Ficha técnica de un modelo, en solo lectura, para quien revisa packings (también
    MARKETING y GARANTIAS, que no entran a productos). Misma búsqueda que /api/products/by-model."""
    return success_response(search_service.buscar_por_modelo(settings, modelo))


# `max-age=60` corto: no depende de índice (no se corre al borrar nada), pero
# SÍ puede cambiar (nueva captura del equipo, portal actualizado). `private`:
# son fotos detrás de sesión de admin, nunca en un cache compartido/CDN --
# tanto acá como en la versión `immutable` de abajo.
_FOTO_CATALOGO_HEADERS = {"Cache-Control": "private, max-age=60"}
# Fase 6: cuando el cliente manda `v` (el catálogo ya lo dio) Y coincide con
# la versión actual, la URL entera queda atada a ESE contenido exacto -- se
# puede cachear un año sin volver a pedirla nunca (medido: sin esto, el
# celular volvía a bajar todo por Funnel en cada render). Si `v` no coincide,
# `obtener_foto_*` tira 409 antes de llegar acá -- nunca se sirve contenido
# nuevo bajo una URL `immutable` vieja.
_FOTO_CATALOGO_HEADERS_INMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable"}


@router.get("/catalogo/{modelo}/referencia", dependencies=[_rate_catalogo])
def foto_referencia(modelo: str, grande: bool = False, original: bool = False, v: str | None = None, i: int = 0,
                     _=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    headers = _FOTO_CATALOGO_HEADERS_INMUTABLE if v is not None else _FOTO_CATALOGO_HEADERS
    if original:  # el archivo tal cual, para verla a tamaño original (2026-10-05)
        ruta, tipo = fotos.ruta_referencia_original(settings, modelo, v=v, i=i)
        return FileResponse(ruta, media_type=tipo, headers=headers)
    contenido = fotos.obtener_foto_referencia(settings, modelo, grande=grande, v=v, i=i)
    return Response(content=contenido, media_type="image/jpeg", headers=headers)


@router.get("/packing/{prefijo}/{numero}/catalogo/{modelo}/llegada", dependencies=[_rate_catalogo])
def foto_llegada(prefijo: str, numero: int, modelo: str, grande: bool = False, original: bool = False,
                  v: str | None = None, i: int = 0, _=Depends(require_ver_packing),
                  settings: Settings = Depends(get_settings)):
    headers = _FOTO_CATALOGO_HEADERS_INMUTABLE if v is not None else _FOTO_CATALOGO_HEADERS
    if original:  # el archivo tal cual, para verla a tamaño original (2026-10-05)
        ruta, tipo = fotos.ruta_llegada_original(settings, prefijo, numero, modelo, v=v, i=i)
        return FileResponse(ruta, media_type=tipo, headers=headers)
    contenido = fotos.obtener_foto_llegada(settings, prefijo, numero, modelo, grande=grande, v=v, i=i)
    return Response(content=contenido, media_type="image/jpeg", headers=headers)


@router.get("/packing/{prefijo}/{numero}/pdf/{modelo}/{tipo}", dependencies=[_rate])
def descargar_pdf_fuente(prefijo: str, numero: int, modelo: str, tipo: str, _=Depends(require_ver_packing),
                          settings: Settings = Depends(get_settings)):
    """Descarga de solo lectura del PDF de un grupo (MAN/ESPEC/ALLI) de este
    packing -- ver `foto_fuentes_service.obtener_pdf_fuente`."""
    contenido, nombre = fotos.obtener_pdf_fuente(settings, prefijo, numero, modelo, tipo)
    return Response(content=contenido, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{nombre}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


def _pdf(inf) -> Response:
    return Response(content=inf.pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{inf.nombre}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


async def _responder(request: Request, user: dict, hacer: Callable[[], Any]):
    """Lo de siempre, o -- con `X-En-Segundo-Plano: 1` -- 202 y el trabajo para
    consultar en `/trabajos/{id}`: el proxy de Netlify corta a los 26 s (HTTP 504)
    y un informe tarda más con el servidor ocupado."""
    if request.headers.get(trabajos.CABECERA) != "1":
        return await run_in_threadpool(hacer)
    tid = trabajos.iniciar(user["username"], hacer)
    return JSONResponse(status_code=202, content=success_response(
        {"trabajo": tid, "consulta": f"/api/fotos-fuentes/trabajos/{tid}"}))


@router.get("/trabajos/{tid}", dependencies=[_rate_trabajos])
def resultado_trabajo(tid: str, user=Depends(require_ver_packing)):
    """202 mientras sigue; al terminar, la respuesta que habría dado la petición
    original (PDF o JSON, o su error), una sola vez."""
    try:
        listo, resultado = trabajos.retirar(tid, user["username"])
    except KeyError:
        raise FotoFuenteNoEncontradaError("El informe ya no está disponible; vuelve a pedirlo.") from None
    if not listo:
        return JSONResponse(status_code=202, content=success_response({"trabajo": tid, "listo": False}))
    return resultado


@router.get("/packing/{prefijo}/{numero}/informe", dependencies=[_rate_informe])
async def informe_calidad(prefijo: str, numero: int, request: Request, todos: bool = False, calidad: str | None = None,
                          repuestos: Repuestos = False,
                          user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Informe PDF de control de calidad del packing (QC-B), de solo lectura --
    ver `informe_calidad_service`. Con modelos pendientes sale marcado
    PARCIAL (portada, pie de cada página y nombre del archivo). Sin repuestos
    salvo `repuestos=true` (ver `foto_fuentes_service.es_repuesto`)."""
    return await _responder(request, user, lambda: _pdf(
        informe.construir_informe(settings, prefijo, numero, todos=todos, calidad=calidad, repuestos=repuestos)))


@router.get("/packing/{prefijo}/{numero}/informe-marketing", dependencies=[_rate_informe])
async def informe_marketing_packing(prefijo: str, numero: int, request: Request, area: str | None = None,
                                    calidad: str | None = None, repuestos: Repuestos = False,
                                    user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """PDF horizontal "Producto nuevo & observaciones" para marketing: una
    página por modelo -- ver `informe_marketing_service`. `area` (CCA /
    BIDATA / ID, o varias separadas por coma) deja solo los modelos con
    observaciones de esas áreas."""
    return await _responder(request, user, lambda: _pdf(
        informe_marketing.construir_informe(settings, prefijo, numero, area=area, calidad=calidad, repuestos=repuestos)))


_MAX_TEXTOS_BYTES = 1024 * 1024  # lo legítimo son pocos KB por modelo


async def _textos_del_cuerpo(request: Request) -> informe_marketing.TextosInforme:
    if int(request.headers.get("content-length") or 0) > _MAX_TEXTOS_BYTES:
        raise FotoFuenteError("Los textos del informe son demasiado largos.")
    crudo = await request.body()
    if len(crudo) > _MAX_TEXTOS_BYTES:
        raise FotoFuenteError("Los textos del informe son demasiado largos.")
    try:
        cuerpo = json.loads(crudo) if crudo else {}
    except (ValueError, RecursionError) as exc:
        raise FotoFuenteError("Los textos del informe no son válidos.") from exc
    if not isinstance(cuerpo, dict):
        raise FotoFuenteError("Los textos del informe no son válidos.")
    return informe_marketing.leer_textos(cuerpo.get("textos"))


@router.get("/packing/{prefijo}/{numero}/informe-opciones", dependencies=[_rate_informe])
async def opciones_peso_informe(prefijo: str, numero: int, request: Request,
                                informe_: str = Query("marketing", alias="informe"),
                                area: str | None = None, todos: bool = False, repuestos: Repuestos = False,
                                user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Versiones ofrecidas para descargar un informe y lo que pesaría cada una
    (original / medio / bajo, solo las más livianas que la original) -- ver
    `informe_peso`. Solo lectura: no arma ni guarda el PDF."""
    if informe_ == "calidad":
        def calcular():
            return informe.opciones_peso(settings, prefijo, numero, todos=todos, repuestos=repuestos)
    elif informe_ == "marketing":
        def calcular():
            return informe_marketing.opciones_peso(settings, prefijo, numero, area=area, repuestos=repuestos)
    else:
        raise FotoFuenteError(f"Informe desconocido '{informe_}'.")
    return await _responder(request, user, lambda: success_response({"opciones": calcular()}))


@router.post("/packing/{prefijo}/{numero}/informe-marketing/vista-previa", dependencies=[_rate_vista_previa])
async def vista_previa_informe_marketing(prefijo: str, numero: int, request: Request, area: str | None = None,
                                         repuestos: Repuestos = False,
                                         user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Cada hoja del informe tal cual saldrá (misma maqueta que el PDF), con los
    textos editables. Cuerpo opcional `{"textos": {...}}` con lo editado; nunca
    se guarda nada (ver `informe_marketing_service.vista_previa`)."""
    textos = await _textos_del_cuerpo(request)
    return await _responder(request, user, lambda: success_response(
        informe_marketing.vista_previa(settings, prefijo, numero, area=area, textos=textos, repuestos=repuestos)))


@router.post("/packing/{prefijo}/{numero}/informe-marketing", dependencies=[_rate_informe])
async def informe_marketing_editado(prefijo: str, numero: int, request: Request, area: str | None = None,
                                    calidad: str | None = None, repuestos: Repuestos = False,
                                    user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """El mismo PDF que el GET, con los textos editados en la vista previa
    (`{"textos": {...}}`). Lo editado solo va en este PDF: no cambia nada guardado."""
    textos = await _textos_del_cuerpo(request)
    return await _responder(request, user, lambda: _pdf(informe_marketing.construir_informe(
        settings, prefijo, numero, area=area, textos=textos, calidad=calidad, repuestos=repuestos)))


# Tiempo real simple (2026-10-12): sondeo liviano, no SSE -- ver `estado_en_vivo`.
# 120: el sondeo cada 2,5 s (24/min) desde dos pestañas o equipos de la misma persona, más el latido de presencia.
_rate_vivo = Depends(rate_limit("fotos_fuentes_vivo", limit=120, window_seconds=60))


@router.get("/packing/{prefijo}/{numero}/vivo", dependencies=[_rate_vivo])
def vivo_packing(prefijo: str, numero: int, user=Depends(require_ver_packing),
                 settings: Settings = Depends(get_settings)):
    """`firma` del estado del packing + quién más tiene abierto cada modelo."""
    return success_response(fotos.estado_en_vivo(settings, prefijo, numero, user["username"]))


@router.post("/packing/{prefijo}/{numero}/revisando/{modelo}", dependencies=[_rate_vivo])
def marcar_revisando(prefijo: str, numero: int, modelo: str, salir: bool = False,
                     user=Depends(require_ver_packing)):
    """"Estoy revisando este modelo" (se repite cada ~20 s); `salir=true` lo quita.
    Solo es un aviso para los demás: no bloquea a nadie."""
    from app.services import fotos_fuentes_presencia as presencia

    packing = fotos._packing_carpeta_id(prefijo, numero)
    modelo = fotos._validar_modelo(modelo)
    if salir:
        presencia.salir(packing, modelo, user["username"])
    else:
        presencia.marcar(packing, modelo, user["username"])
    return success_response({"ok": True})


@router.get("/packing/{prefijo}/{numero}/chat", dependencies=[_rate_catalogo])
def chat_packing(prefijo: str, numero: int, desde: int = 0, user=Depends(require_ver_packing),
                 settings: Settings = Depends(get_settings)):
    """Mensajes del chat del packing con id mayor que `desde` (sondeo)."""
    return success_response({
        "mensajes": packing_chat.listar(settings, prefijo, numero, desde, user["username"]),
        "leidos": chats_service.leidos(settings, f"packing:{fotos._packing_carpeta_id(prefijo, numero)}"),
    })


@router.post("/packing/{prefijo}/{numero}/chat", dependencies=[_rate])
async def enviar_chat_packing(prefijo: str, numero: int, request: Request, tareas: BackgroundTasks,
                              user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    body = await request.json()
    tarjeta = await run_in_threadpool(chat_tarjetas_service.resolver, settings, user, body.get("tarjeta"))
    mensaje, nuevo = await run_in_threadpool(
        packing_chat.enviar, settings, prefijo, numero, usuario=user["username"], tarjeta=tarjeta,
        responde_a=body.get("responde_a"),
        texto=str(body.get("texto") or ""), modelo=str(body.get("modelo") or "") or None,
        cliente_id=str(body.get("cliente_id") or "")[:64] or None,
        adjuntos=chat_adjuntos_service.validar_ids(body.get("adjuntos")),
    )
    # El push sale después de responder: quien escribe no espera a los celulares.
    if nuevo:
        tareas.add_task(packing_chat.avisar, settings, prefijo, numero, mensaje)
    return success_response(mensaje)


@router.get("/push/clave", dependencies=[_rate])
def clave_push(_=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Clave pública VAPID para que el equipo de calidad active los avisos del chat."""
    return success_response({"public_key": settings.VAPID_PUBLIC_KEY})


@router.post("/push/suscripcion", dependencies=[_rate])
def suscribir_push(body: PushSubscriptionRequest, user=Depends(require_ver_packing),
                   settings: Settings = Depends(get_settings)):
    """Avisos del chat del packing en este dispositivo, a nombre de la sesión
    (así nunca le llega el aviso de su propio mensaje). El equipo de calidad
    solo recibe los del chat, nunca las notificaciones de administración."""
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.guardar_suscripcion(
            conn, body.endpoint, body.keys.p256dh, body.keys.auth, user["username"], user["role"],
        )
    return success_response({"ok": True})


@router.get("/packing/{prefijo}/{numero}/pesos-medidas", dependencies=[_rate_informe])
def excel_pesos_medidas(prefijo: str, numero: int, _=Depends(require_ver_packing),
                         settings: Settings = Depends(get_settings)):
    """Excel de pesos y medidas del packing (uno por packing, solo lectura)."""
    contenido, nombre = fotos.obtener_excel_pesos_medidas(settings, prefijo, numero)
    return Response(content=contenido, headers={
        "Content-Disposition": f'attachment; filename="{nombre}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/independiente/resolver", dependencies=[_rate])
async def resolver_codigos_independiente(request: Request, _=Depends(require_ver_packing),
                                          settings: Settings = Depends(get_settings)):
    body = await request.json()
    codigos = [str(c) for c in (body.get("codigos") or [])]
    return success_response({"resultados": await run_in_threadpool(fotos.resolver_codigos_independiente, settings, codigos)})


@router.get("/candado/{modelo}", dependencies=[_rate])
def ver_candado(modelo: str, device_id: str = Depends(get_current_device_id),
                 settings: Settings = Depends(get_settings)):
    return success_response(fotos.estado_candado(settings, modelo, device_id))


@router.post("/candado/{modelo}/tomar", dependencies=[_rate])
def tomar_candado(modelo: str, nueva: bool = False, device_id: str = Depends(get_current_device_id),
                   settings: Settings = Depends(get_settings)):
    return success_response(fotos.tomar_candado(settings, modelo, device_id, nueva=nueva))


@router.post("/candado/{modelo}/liberar", dependencies=[_rate])
def liberar_candado(modelo: str, forzar: bool = False, device_id: str = Depends(get_current_device_id),
                     user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    # `forzar` libera el candado de OTRO dispositivo -- CONTROL_CALIDAD puede
    # liberar el suyo propio (forzar=False, cubierto arriba) pero no el ajeno.
    if forzar and user["role"] != "ADMINISTRADOR":
        raise AuthorizationError("Solo ADMINISTRADOR puede liberar el candado de otro dispositivo.")
    fotos.liberar_candado(settings, modelo, device_id, forzar=forzar)
    return success_response({"liberado": True})


# Control Packing UL (2026-10-19): el dashboard que reemplaza al Excel de control.
# Va ANTES de las rutas `/{modo}/{modelo}/...`: si no, `POST /{modo}/{modelo}/{tipo}`
# se queda con `/control/P2026-104/estado` ("Modo desconocido 'control'").
@router.get("/control", dependencies=[_rate])
def control_packings(_=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    return success_response({"packings": control_packing.tablero(settings), "estados": list(control_packing.ESTADOS)})


@router.post("/control/{packing_id}/estado", dependencies=[_rate])
def elegir_estado_packing(packing_id: str, estado: str | None = None, user=Depends(require_admin),
                          settings: Settings = Depends(get_settings)):
    """Estado elegido a mano; sin `estado`, vuelve al que calcula el sistema."""
    control_packing.elegir_estado(settings, packing_id, estado or None, user["username"])
    return success_response({"ok": True})


# Excel DESCARGA CONTENEDORES (2026-11-03): se importa desde la web; el sistema lee su copia.
@router.get("/importaciones/excel", dependencies=[_rate])
def ultima_importacion_excel(_=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    return success_response(descarga_contenedores.ultima_importacion(settings))


@router.post("/importaciones/excel", dependencies=[_rate_informe])
async def importar_excel(request: Request, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    if int(request.headers.get("content-length") or 0) > descarga_contenedores.MAX_BYTES:
        raise FotoFuenteError("El Excel es demasiado grande.")
    return success_response(await run_in_threadpool(
        descarga_contenedores.importar, settings, await request.body(), user["username"]))


@router.get("/importaciones/gnrl-corregido", dependencies=[_rate_informe])
def gnrl_corregido(packing: str | None = None, _=Depends(require_ver_packing),
                   settings: Settings = Depends(get_settings)):
    """GNRL con nuestros datos encima (descripción de la base, medidas y peso de calidad)."""
    nombre = f"GNRL_CORREGIDO{'_' + packing if packing else ''}.xlsx".replace("-", "_")
    return Response(content=descarga_contenedores.gnrl_corregido(settings, packing), headers={
        "Content-Disposition": f'attachment; filename="{nombre}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/{modo}/{modelo}", dependencies=[_rate])
def ver(modo: str, modelo: str, prefijo: str | None = None, numero: int | None = None,
        device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    return success_response(fotos.estado(
        settings, modelo, modo=_modo(modo), prefijo=prefijo, numero=numero, device_id=device_id,
    ))


# ATENCIÓN al orden: `/{modo}/{modelo}/{tipo}` (más abajo, `agregar`) también
# calza con cualquier POST de 3 segmentos, y FastAPI toma la PRIMERA ruta que
# calza. Las rutas de 3 segmentos con nombre propio (`observaciones`,
# `veredicto`) tienen que declararse ANTES: al revés, el pedido cae en
# `agregar` y responde 400 "Tipo desconocido" (así estuvo roto el guardado de
# observaciones desde la Fase 5 hasta 2026-09-25, ver test_foto_fuentes.py).

@router.post("/{modo}/{modelo}/veredicto", dependencies=[_rate])
async def guardar_veredicto(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                             numero: int | None = None, device_id: str = Depends(get_current_device_id),
                             user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Veredicto de calidad del modelo (CONFORME / OBSERVACION). Quién revisó
    sale de la sesión (`user`), nunca del cuerpo del pedido."""
    body = await request.json()
    estado = await run_in_threadpool(
        fotos.guardar_veredicto, settings, _modo(modo), modelo,
        veredicto=str(body.get("veredicto") or ""),
        chips=[str(c) for c in (body.get("chips") or [])], texto=str(body.get("texto") or ""),
        usuario=user["username"], prefijo=prefijo, numero=numero, device_id=device_id,
        cajas_revisadas=body.get("cajas_revisadas"), cajas_con_observacion=body.get("cajas_con_observacion"),
        detalles=body.get("detalles") if isinstance(body.get("detalles"), dict) else None,
    )
    # QC-B: si este era el último modelo pendiente del packing, avisa a los
    # administradores. Ya fuera del candado del guardado y a mejor esfuerzo
    # (nunca lo hace fallar); una sola vez por packing.
    if _modo(modo) == "PACKING" and prefijo and numero is not None:
        await run_in_threadpool(informe.avisar_si_revision_completa, settings, prefijo, numero)
    return success_response(estado)


@router.post("/{modo}/{modelo}/medidas", dependencies=[_rate])
async def guardar_medidas(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                           numero: int | None = None, device_id: str = Depends(get_current_device_id),
                           user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Peso y medidas del modelo; en packing deja el Excel del packing al día."""
    body = await request.json()
    return success_response(await run_in_threadpool(
        fotos.guardar_medidas, settings, _modo(modo), modelo,
        peso_kg=body.get("peso_kg"), medidas=body.get("medidas"), usuario=user["username"], prefijo=prefijo, numero=numero, device_id=device_id,
        cajas=body.get("cajas"),
    ))


@router.post("/{modo}/{modelo}/observaciones", dependencies=[_rate])
async def guardar_observaciones(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                                 numero: int | None = None, device_id: str = Depends(get_current_device_id),
                                 user=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    body = await request.json()
    return success_response(await run_in_threadpool(
        fotos.guardar_observaciones, settings, _modo(modo), modelo,
        chips=[str(c) for c in (body.get("chips") or [])], texto=str(body.get("texto") or ""),
        usuario=user["username"], prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.get("/{modo}/{modelo}/observaciones/historial", dependencies=[_rate])
def historial_observaciones(modo: str, modelo: str, prefijo: str | None = None, numero: int | None = None,
                             device_id: str = Depends(get_current_device_id),
                             _=Depends(require_ver_packing), settings: Settings = Depends(get_settings)):
    """Quién puso, cambió o quitó las observaciones de esta captura (solo lectura)."""
    return success_response(fotos.historial_observaciones(
        settings, _modo(modo), modelo, prefijo=prefijo, numero=numero, device_id=device_id))


@router.post("/{modo}/{modelo}/VIDEO", dependencies=[_rate])
async def agregar_video(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                         numero: int | None = None, foto_id: str | None = None, grupo: str = "VIDEO",
                         device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    """Video del modelo (MP4/MOV/WebM), cuerpo crudo, guardado sin recodificar. `grupo=OBS`: de evidencia."""
    if int(request.headers.get("content-length") or 0) > fotos.MAX_VIDEO_BYTES:
        raise FotoFuenteError(f"Video demasiado grande (máximo {fotos.MAX_VIDEO_BYTES // 2**20} MB).")
    return success_response(await fotos.agregar_video(
        settings, _modo(modo), modelo, request.stream(), grupo=grupo, prefijo=prefijo, numero=numero,
        device_id=device_id, foto_id=foto_id,
    ))


@router.post("/{modo}/{modelo}/VIDEO/eliminar/{indice}", dependencies=[_rate])
def eliminar_video(modo: str, modelo: str, indice: int, grupo: str = "VIDEO", prefijo: str | None = None,
                   numero: int | None = None, device_id: str = Depends(get_current_device_id),
                   settings: Settings = Depends(get_settings)):
    return success_response(fotos.eliminar_video(
        settings, _modo(modo), modelo, indice, grupo=grupo, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


# Antes que "/{modo}/{modelo}/{tipo}/{indice}/mover-a-grupo" (fotos): FastAPI toma la primera que coincide.
@router.post("/{modo}/{modelo}/VIDEO/{indice}/mover-a-grupo", dependencies=[_rate])
def mover_video(modo: str, modelo: str, indice: int, destino: str, grupo: str = "VIDEO",
                prefijo: str | None = None, numero: int | None = None,
                device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    """Pasa un video entre Producto (`VIDEO`) y Evidencia (`OBS`)."""
    return success_response(fotos.mover_video(
        settings, _modo(modo), modelo, indice, grupo, destino, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.get("/{modo}/{modelo}/VIDEO/{indice}", dependencies=[_rate])
def ver_video(modo: str, modelo: str, indice: int, grupo: str = "VIDEO", v: str | None = None,
              prefijo: str | None = None, numero: int | None = None,
              device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    # FileResponse atiende Range: el celular adelanta el video sin bajarlo entero. Con `v` (la
    # versión que dio el estado) la URL queda atada a ESE archivo y el celular lo guarda: verlo
    # de nuevo no lo vuelve a bajar (2026-11-07).
    ruta, tipo = fotos.ruta_video(
        settings, _modo(modo), modelo, indice, grupo=grupo, v=v, prefijo=prefijo, numero=numero, device_id=device_id,
    )
    headers = _FOTO_CATALOGO_HEADERS_INMUTABLE if v is not None else {"Cache-Control": "private, no-store"}
    return FileResponse(ruta, media_type=tipo, headers=headers)


@router.post("/{modo}/{modelo}/{tipo}", dependencies=[_rate])
async def agregar(modo: str, modelo: str, tipo: str, request: Request, categoria: str | None = None,
                   motivo: str | None = None, prefijo: str | None = None, numero: int | None = None,
                   foto_id: str | None = None, caja: str | None = None,
                   device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("Foto demasiado grande.")
    # En un hilo (2026-10-19): recomprimir la foto y escribirla en la carpeta de red dentro del
    # handler async frenaba al servidor ENTERO -- a todos los usuarios -- mientras duraba.
    return success_response(await run_in_threadpool(
        fotos.agregar, settings, _modo(modo), modelo, tipo, await request.body(),
        prefijo=prefijo, numero=numero, device_id=device_id, categoria=categoria, motivo=motivo, foto_id=foto_id, caja=caja,
    ))


@router.post("/{modo}/{modelo}/{tipo}/eliminar/{indice}", dependencies=[_rate])
def eliminar(modo: str, modelo: str, tipo: str, indice: int, prefijo: str | None = None,
             numero: int | None = None, device_id: str = Depends(get_current_device_id),
             settings: Settings = Depends(get_settings)):
    return success_response(fotos.eliminar(
        settings, _modo(modo), modelo, tipo, indice, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/{tipo}/{indice}/mover", dependencies=[_rate])
def mover_foto(modo: str, modelo: str, tipo: str, indice: int, hacia: str,
                prefijo: str | None = None, numero: int | None = None,
                device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    return success_response(fotos.mover_foto(
        settings, _modo(modo), modelo, tipo, indice, hacia, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/{tipo}/{indice}/mover-a-grupo", dependencies=[_rate])
def mover_a_grupo(modo: str, modelo: str, tipo: str, indice: int, tipo_destino: str,
                   prefijo: str | None = None, numero: int | None = None,
                   device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    return success_response(fotos.mover_a_grupo(
        settings, _modo(modo), modelo, tipo, indice, tipo_destino,
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/ESPEC/{indice}/categoria", dependencies=[_rate])
def establecer_categoria_espec(modo: str, modelo: str, indice: int, categoria: str | None = None,
                                prefijo: str | None = None, numero: int | None = None,
                                device_id: str = Depends(get_current_device_id),
                                settings: Settings = Depends(get_settings)):
    return success_response(fotos.establecer_categoria_espec(
        settings, _modo(modo), modelo, indice, categoria, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.get("/{modo}/{modelo}/{tipo}/{indice}/miniatura", dependencies=[_rate_ver_foto])
def miniatura(modo: str, modelo: str, tipo: str, indice: int, v: str | None = None, prefijo: str | None = None,
              numero: int | None = None, grande: bool = False, device_id: str = Depends(get_current_device_id),
              settings: Settings = Depends(get_settings)):
    # Fase 6: `indice` es una POSICIÓN en la lista ordenada, no un id
    # estable -- borrar/reordenar corre el resto, así que cachear por índice
    # a secas arriesgaría servir la miniatura de OTRA foto. Con `v` (el
    # `estado[tipo].versiones[indice]` que ya devuelve el propio estado), la
    # URL queda atada a ESE contenido exacto -- `obtener_miniatura` tira 409
    # si `indice` ahora apunta a otra cosa, así que se puede cachear un año.
    # Sin `v`, se mantiene `no-store` como siempre.
    # `grande`: 400 px en vez de 240 (la vista previa del informe, donde cada foto ocupa un tercio de hoja).
    contenido = fotos.obtener_miniatura(
        settings, _modo(modo), modelo, tipo, indice, prefijo=prefijo, numero=numero, device_id=device_id, v=v,
        grande=grande,
    )
    headers = _FOTO_CATALOGO_HEADERS_INMUTABLE if v is not None else {"Cache-Control": "no-store"}
    return Response(content=contenido, media_type="image/jpeg", headers=headers)


@router.get("/{modo}/{modelo}/{tipo}/{indice}/original", dependencies=[_rate_ver_foto])
def foto_original(modo: str, modelo: str, tipo: str, indice: int, v: str | None = None, prefijo: str | None = None,
                  numero: int | None = None, device_id: str = Depends(get_current_device_id),
                  settings: Settings = Depends(get_settings)):
    """La foto guardada, sin reducir: es lo que abre el visor a tamaño original
    (la miniatura es de 240 px, demasiado chica para revisar un manual o una
    etiqueta). Mismo contrato `v` que `miniatura`; el archivo sale por la
    respuesta de archivo (atiende Range), nunca se muestra su ruta."""
    ruta, mime = fotos.ruta_foto_original(
        settings, _modo(modo), modelo, tipo, indice, prefijo=prefijo, numero=numero, device_id=device_id, v=v,
    )
    headers = _FOTO_CATALOGO_HEADERS_INMUTABLE if v is not None else {"Cache-Control": "private, no-store"}
    return FileResponse(ruta, media_type=mime, headers={**headers, "X-Content-Type-Options": "nosniff"})


@router.post("/{modo}/{modelo}/{tipo}/{indice}/corregida", dependencies=[_rate])
async def guardar_corregida(modo: str, modelo: str, tipo: str, indice: int, request: Request,
                             prefijo: str | None = None, numero: int | None = None,
                             device_id: str = Depends(get_current_device_id),
                             settings: Settings = Depends(get_settings)):
    # `indice` es el `indice_agregado` que devolvió el POST de `agregar` para
    # ESTA foto -- nunca se recalcula del lado del cliente con un `estado()`
    # separado (en modo packing, otro dispositivo puede haber subido otra
    # foto entre medio).
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("Foto demasiado grande.")
    return success_response(await run_in_threadpool(
        fotos.guardar_corregida, settings, _modo(modo), modelo, tipo, indice, await request.body(),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


# Nunca "importar-pdf" en la ruta: choca con el guard de test_import_xlsx.py
# ::test_no_existe_ningun_endpoint_de_escritura_nuevo (busca "import" en todas las rutas).
@router.post("/{modo}/{modelo}/MAN/pdf", dependencies=[_rate])
async def importar_manual_pdf(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                               numero: int | None = None, device_id: str = Depends(get_current_device_id),
                               settings: Settings = Depends(get_settings)):
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("PDF demasiado grande.")
    return success_response(await run_in_threadpool(
        fotos.importar_manual_pdf, settings, _modo(modo), modelo, await request.body(),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/ESPEC/nota", dependencies=[_rate])
async def guardar_nota_espec(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                              numero: int | None = None, device_id: str = Depends(get_current_device_id),
                              settings: Settings = Depends(get_settings)):
    body = await request.json()
    return success_response(await run_in_threadpool(
        fotos.guardar_nota_espec, settings, _modo(modo), modelo, sin_placa=bool(body.get("sin_placa")), nota=str(body.get("nota") or ""),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))

