"""Almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md).

Todo el router exige sesión con cualquier rol (`require_usuario`, registrado en
main.py): consultar y pedir es para todos. Registrar movimientos y atender
solicitudes lo revalida `almacen_repuestos_service` con el permiso funcional
ALMACEN_REPUESTOS. El usuario de cada acción es SIEMPRE el de la sesión.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import BaseModel, Field

from app.api.deps import require_usuario
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthorizationError
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.notification import PushSubscriptionRequest
from app.services import almacen_repuestos_service as almacen
from app.services import chat_adjuntos_service, chat_tarjetas_service, chats_service, garantias_service, history_db
from app.services import notification_service

router = APIRouter(prefix="/api/almacen", tags=["almacen"])

_rate = Depends(rate_limit("almacen", limit=240, window_seconds=60))


class TextoRequest(BaseModel):
    texto: str = Field(default="", max_length=1000)  # puede ir vacío si lleva adjuntos (lo revisa el servicio)
    cliente_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    adjuntos: list[str] = []
    responde_a: Optional[int] = None
    tarjeta: Optional[dict[str, str]] = None


class AnularRequest(BaseModel):
    nota: str = Field(min_length=1, max_length=1000)


class AccionRequest(BaseModel):
    comentario: Optional[str] = None
    cantidades: Optional[dict[str, int]] = None
    codigo: Optional[str] = None
    cantidad: Optional[int] = None


@router.get("/catalogos", dependencies=[_rate])
def catalogos(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response(almacen.catalogos(settings, user))


@router.get("/repuestos", dependencies=[_rate])
def repuestos(settings: Settings = Depends(get_settings)):
    return success_response({"repuestos": almacen.listar_repuestos(settings)})


class ExcelRequest(BaseModel):
    codigos: list[str] = Field(max_length=20000)


@router.post("/excel", dependencies=[_rate])
def excel(body: ExcelRequest, settings: Settings = Depends(get_settings)):
    """Excel de los resultados de la Consulta (los códigos ya filtrados en el navegador)."""
    return Response(content=almacen.excel_repuestos(settings, body.codigos), headers={
        "Content-Disposition": 'attachment; filename="almacen_repuestos.xlsx"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/repuestos", dependencies=[_rate])
def alta(body: dict[str, Any], user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response(almacen.alta(settings, user, body))


@router.get("/repuestos/{codigo}/kardex", dependencies=[_rate])
def kardex(codigo: str, settings: Settings = Depends(get_settings)):
    return success_response(almacen.kardex(settings, codigo))


@router.post("/repuestos/{codigo}", dependencies=[_rate])  # POST, no PATCH: convención del proyecto
def editar(codigo: str, body: dict[str, Any], user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response(almacen.editar(settings, user, codigo, body))


@router.get("/movimientos", dependencies=[_rate])
def movimientos(desde: Optional[str] = None, hasta: Optional[str] = None, tipo: Optional[str] = None,
                buscar: Optional[str] = None, settings: Settings = Depends(get_settings)):
    return success_response({"movimientos": almacen.movimientos(settings, desde=desde, hasta=hasta, tipo=tipo,
                                                                buscar=buscar)})


@router.post("/ingresos", dependencies=[_rate])
def ingreso(body: dict[str, Any], user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response(almacen.registrar_ingreso(settings, user, body))


@router.post("/salidas", dependencies=[_rate])
def salida(body: dict[str, Any], user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response(almacen.registrar_salida(settings, user, body))


@router.post("/ajustes", dependencies=[_rate])
def ajuste(body: dict[str, Any], user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response(almacen.registrar_ajuste(settings, user, body))


@router.post("/movimientos/{movimiento_id}/anular", dependencies=[_rate])
def anular(movimiento_id: int, body: AnularRequest, user=Depends(require_usuario),
           settings: Settings = Depends(get_settings)):
    return success_response(almacen.anular(settings, user, movimiento_id, body.nota))


@router.get("/solicitudes", dependencies=[_rate])
def solicitudes(estado: Optional[str] = None, todas: bool = False, user=Depends(require_usuario),
                settings: Settings = Depends(get_settings)):
    return success_response({"solicitudes": almacen.listar_solicitudes(settings, user, estado=estado, todas=todas)})


@router.post("/solicitudes", dependencies=[_rate])
def crear_solicitud(body: dict[str, Any], background: BackgroundTasks, user=Depends(require_usuario),
                    settings: Settings = Depends(get_settings)):
    solicitud, avisos = almacen.crear_solicitud(settings, user, body)
    background.add_task(avisos.enviar_push, settings)
    return success_response({"solicitud": solicitud})


@router.get("/solicitudes/{solicitud_id}", dependencies=[_rate])
def detalle(solicitud_id: int, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response({"solicitud": almacen.detalle(settings, user, solicitud_id)})


@router.post("/solicitudes/{solicitud_id}/acciones/{accion}", dependencies=[_rate])
def accion(solicitud_id: int, accion: str, body: AccionRequest, background: BackgroundTasks,
           user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    solicitud, avisos = almacen.ejecutar(settings, user, solicitud_id, accion, body.model_dump(exclude_none=True))
    background.add_task(avisos.enviar_push, settings)
    return success_response({"solicitud": solicitud})


@router.get("/solicitudes/{solicitud_id}/mensajes", dependencies=[_rate])
def mensajes(solicitud_id: int, desde: int = 0, user=Depends(require_usuario),
             settings: Settings = Depends(get_settings)):
    return success_response({"mensajes": almacen.mensajes(settings, user, solicitud_id, desde),
                             "leidos": chats_service.leidos(settings, f"solicitud:{solicitud_id}")})


@router.post("/solicitudes/{solicitud_id}/mensajes", dependencies=[_rate])
def enviar_mensaje(solicitud_id: int, body: TextoRequest, background: BackgroundTasks,
                   user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    mensaje, avisos = almacen.enviar_mensaje(settings, user, solicitud_id, body.texto, body.cliente_id,
                                             chat_adjuntos_service.validar_ids(body.adjuntos), body.responde_a,
                                             chat_tarjetas_service.resolver(settings, user, body.tarjeta))
    background.add_task(avisos.enviar_push, settings)
    return success_response({"mensaje": mensaje})


@router.get("/push/clave", dependencies=[_rate])
def clave_push(settings: Settings = Depends(get_settings)):
    return success_response({"public_key": settings.VAPID_PUBLIC_KEY})


@router.post("/push/suscripcion", dependencies=[_rate])
def suscribir_push(body: PushSubscriptionRequest, user=Depends(require_usuario),
                   settings: Settings = Depends(get_settings)):
    """Avisos de solicitudes en este dispositivo (rol SOLICITANTE; los demás roles ya se
    suscriben por su propia ruta). Solo recibe lo dirigido a su usuario."""
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.guardar_suscripcion(
            conn, body.endpoint, body.keys.p256dh, body.keys.auth, user["username"], user["role"],
        )
    return success_response({"ok": True})


@router.get("/garantias/{tipo}/{numero}", dependencies=[_rate])
def garantias(tipo: Literal["TK", "OT"], numero: str, settings: Settings = Depends(get_settings)):
    """La OT o el TK del sistema de Garantías, solo lectura. Apagado o caído no es un error:
    `disponible=False` y la pantalla simplemente no muestra el detalle."""
    try:
        return success_response({"disponible": True, "referencia": garantias_service.consultar(settings, tipo, numero)})
    except garantias_service.GarantiasNoDisponible as exc:
        return success_response({"disponible": False, "motivo": str(exc), "referencia": None})


# --- Guía de repuestos (2026-12-01, docs/ALMACEN_REPUESTOS.md) -----------------------------

class GuiaGarantiasRequest(BaseModel):
    refs: list[str] = Field(min_length=1, max_length=10)


class GuiaFila(BaseModel):
    fecha: date
    codigo: str = Field(min_length=1, max_length=30)
    descripcion: str = Field(default="", max_length=500)
    cantidad: int
    referencia: Optional[str] = Field(default=None, max_length=20)
    documento: str = Field(default="", max_length=20)
    razon_social: str = Field(default="", max_length=300)
    salida: str = Field(default="", max_length=80)
    motivo: str = Field(default="", max_length=80)
    solicitante: str = Field(default="", max_length=80)
    tecnico: str = Field(default="", max_length=80)
    nota: Optional[str] = Field(default=None, max_length=1000)


class GuiaExcelRequest(BaseModel):
    filas: list[GuiaFila] = Field(min_length=1, max_length=5000)


@router.get("/guia", dependencies=[_rate])
def guia(desde: Optional[str] = None, hasta: Optional[str] = None, user=Depends(require_usuario),
         settings: Settings = Depends(get_settings)):
    return success_response({"filas": almacen.guia(settings, user, desde, hasta)})


@router.post("/guia/garantias", dependencies=[_rate])
def guia_garantias(body: GuiaGarantiasRequest, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    """RUC/DNI, razón social y técnico de hasta 10 TK/OT/PR, leídos con el usuario de Garantías de
    quien exporta (el de «OT en Garantías»). La pantalla pide de a pocos (el proxy corta a ~26 s)."""
    from app.services import garantias_ot_service, ot_packing_service

    with history_db.session(settings.META_DB_PATH) as conn:
        if not almacen.es_almacen(conn, user):
            raise AuthorizationError("La guía de repuestos es del encargado del almacén.")
    refs = sorted({r.strip().upper() for r in body.refs if re.fullmatch(r"(TK|OT|PR)\d{1,10}", r.strip().upper())})
    usuario, clave = ot_packing_service.credencial(settings, user["username"])
    try:
        return success_response({"datos": garantias_service.clientes(settings.GARANTIAS_URL, usuario, clave, refs)})
    except garantias_ot_service.UsuarioRechazado:
        ot_packing_service.marcar_rechazada(settings, user["username"])
        raise ot_packing_service.OTSinUsuarioError("Garantías ya no acepta tu contraseña: vuelve a guardar tu usuario.")
    except garantias_service.GarantiasNoDisponible as exc:
        raise ot_packing_service.OTApagadaError(str(exc)) from exc


@router.post("/guia/excel", dependencies=[_rate])
def guia_excel(body: GuiaExcelRequest, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        if not almacen.es_almacen(conn, user):
            raise AuthorizationError("La guía de repuestos es del encargado del almacén.")
    return Response(content=almacen.excel_guia([f.model_dump() for f in body.filas]), headers={
        "Content-Disposition": 'attachment; filename="guia_de_repuestos.xlsx"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
