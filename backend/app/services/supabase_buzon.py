"""Buzon de cambios (etapa 2 de docs/PLAN_BUZON_SUPABASE.md): por ahora solo el veredicto de calidad de Fotos de
fuentes. Con la PC apagada, el navegador deja la solicitud en `public.buzon` (migracion 0004); al encender, esta
tarea la toma cada `INTERVALO` segundos, la aplica por el MISMO `foto_fuentes_service.guardar_veredicto` (mismas
validaciones) y escribe APLICADO o RECHAZADO con el motivo.

- Quien envio sale del token de Supabase (default + RLS); aqui se revalida que siga activo, sin contrasena
  temporal y con rol de calidad o administrador, igual que `require_calidad_o_admin`.
- Conflicto: si el modelo se reviso en la PC DESPUES de enviar la solicitud, RECHAZADO; nunca se pisa lo nuevo.
- Nunca reintenta en bucle: un error inesperado tambien queda RECHAZADO ("vuelve a enviarlo"), en el log el tipo.
  Si falla marcar el estado tras aplicar, la proxima vuelta la reaplica identica (`revisado_at` = cuando se envio).
- Las resueltas se borran a los `RETENCION_DIAS`. Apagado por defecto (SUPABASE_BUZON=false). Nunca bloquea nada
  del resto del backend: hilo propio, un fallo de red solo se registra.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.services import auth_service, history_db
from app.services import foto_fuentes_service as fotos
from app.services import informe_calidad_service as informe

logger = get_logger()

INTERVALO = 20
RETENCION_DIAS = 30
_ROLES = ("ADMINISTRADOR", "CONTROL_CALIDAD")
_parar = threading.Event()


class Rechazo(Exception):
    """Motivo legible para quien envio la solicitud."""


def _instante(texto: str) -> datetime:
    # Python 3.10: fromisoformat no acepta 'Z' ni fracciones de 1-5 digitos (PostgREST las recorta).
    t = texto.replace("Z", "+00:00")
    if "." not in t:
        t = t[:19] + ".0" + t[19:]
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%S.%f%z")


def _usuario(settings: Settings, nombre: str) -> str:
    with history_db.session(settings.META_DB_PATH) as conn:
        u = auth_service.get_user(conn, nombre)
    if u is None or not u["active"] or u["debe_cambiar_password"] or u["role"] not in _ROLES:
        raise Rechazo("Tu usuario no puede revisar calidad (inactivo, sin permiso o con contraseña temporal).")
    return u["username"]


def _aplicar_veredicto(settings: Settings, fila: dict) -> None:
    p = fila["payload"]
    try:
        prefijo, numero, modelo = str(p["prefijo"]), int(p["numero"]), str(p["modelo"])
    except (KeyError, TypeError, ValueError):
        raise Rechazo("Solicitud incompleta: falta el packing o el modelo.") from None
    usuario = _usuario(settings, fila["usuario"])
    enviado = _instante(fila["creado_at"])
    # ponytail: lee y luego guarda sin candado comun; la ventana es de milisegundos frente a un envio de horas.
    root = fotos._resolver_captura(settings, "PACKING", modelo, prefijo=prefijo, numero=numero, crear=False)
    previo = fotos._leer_observaciones(root)
    if previo.get("revisado_at") and _instante(previo["revisado_at"]) > enviado:
        raise Rechazo(f"{previo.get('revisado_por', 'Otra persona')} revisó este modelo después de tu envío; no se pisó.")
    fotos.guardar_veredicto(
        settings, "PACKING", modelo, veredicto=str(p.get("veredicto") or ""),
        chips=[str(c) for c in (p.get("chips") or [])], texto=str(p.get("texto") or ""), usuario=usuario,
        prefijo=prefijo, numero=numero, cajas_revisadas=p.get("cajas_revisadas"),
        cajas_con_observacion=p.get("cajas_con_observacion"),
        detalles=p.get("detalles") if isinstance(p.get("detalles"), dict) else None,
        revisado_at=enviado.astimezone(timezone.utc).isoformat(),
    )
    informe.avisar_si_revision_completa(settings, prefijo, numero)


def _resolver(settings: Settings, fila: dict) -> tuple[str, str | None]:
    try:
        if fila["tipo"] != "VEREDICTO":
            raise Rechazo("Tipo de solicitud no soportado.")
        _aplicar_veredicto(settings, fila)
        return "APLICADO", None
    except (Rechazo, fotos.FotoFuenteError) as exc:
        return "RECHAZADO", str(exc)
    except Exception as exc:  # noqa: BLE001 -- nunca reintentar en bucle
        logger.warning("Buzon: error inesperado en la solicitud %s (%s)", fila.get("id"), type(exc).__name__)
        return "RECHAZADO", "Error en la PC al aplicarlo. Vuelve a enviarlo o avisa al administrador."


def _cliente(settings: Settings) -> httpx.Client:
    llave = settings.SUPABASE_SERVICE_KEY
    return httpx.Client(
        base_url=settings.SUPABASE_URL.rstrip("/") + "/rest/v1", timeout=30,
        headers={"apikey": llave, "Authorization": f"Bearer {llave}", "Prefer": "return=minimal"},
    )


def procesar_pendientes(settings: Settings) -> int:
    """Una vuelta: aplica las pendientes en orden de llegada, marca cada una y purga las viejas."""
    with _cliente(settings) as c:
        r = c.get("/buzon", params={"estado": "eq.PENDIENTE", "order": "id", "limit": "50"})
        r.raise_for_status()
        filas = r.json()
        for fila in filas:
            estado, motivo = _resolver(settings, fila)
            ahora = datetime.now(timezone.utc).isoformat()
            c.patch(
                "/buzon", params={"id": f"eq.{fila['id']}", "estado": "eq.PENDIENTE"},
                json={"estado": estado, "motivo": motivo, "procesado_at": ahora},
            ).raise_for_status()
            logger.info("Buzon: solicitud %s de %s (%s) -> %s %s", fila["id"], fila["usuario"], fila["tipo"],
                        estado, motivo or "")
        limite = (datetime.now(timezone.utc) - timedelta(days=RETENCION_DIAS)).isoformat()
        c.delete("/buzon", params={"estado": "neq.PENDIENTE", "procesado_at": f"lt.{limite}"}).raise_for_status()
    return len(filas)


def _bucle(settings: Settings) -> None:
    while not _parar.wait(INTERVALO):
        try:
            procesar_pendientes(settings)
        except Exception as exc:  # noqa: BLE001 -- sin red o Supabase pausado: se reintenta en la proxima vuelta
            logger.warning("Buzon: no se pudo revisar (%s)", type(exc).__name__)


def iniciar(settings: Settings) -> bool:
    if not (settings.SUPABASE_BUZON and settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY):
        return False
    _parar.clear()
    threading.Thread(target=_bucle, args=(settings,), name="supabase-buzon", daemon=True).start()
    return True


def detener() -> None:
    _parar.set()
