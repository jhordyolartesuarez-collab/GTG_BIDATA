"""Buzon de cambios (etapas 2 y 3 de docs/PLAN_BUZON_SUPABASE.md): veredicto de calidad y fotos de Fotos de fuentes
enviados con la PC apagada. El navegador deja la solicitud en `public.buzon` (migraciones 0004/0005) y, si es una
foto, el archivo en el bucket privado `fotos-transito`; al encender, esta tarea las toma cada `INTERVALO` segundos,
las aplica por el MISMO `foto_fuentes_service` (mismas validaciones) y escribe APLICADO o RECHAZADO con el motivo.

- Quien envio sale del token de Supabase (default + RLS); aqui se revalida que siga activo, sin contrasena
  temporal y con rol de calidad o administrador, igual que `require_calidad_o_admin`.
- Veredicto: si el modelo se reviso en la PC DESPUES del envio, RECHAZADO; nunca se pisa lo nuevo.
- Foto: se descarga, se verifica el sha256 que calculo el celular, se guarda con su `foto_id` (reaplicar no
  duplica) y RECIEN despues de marcarla APLICADO se borra del bucket.
- Nunca reintenta en bucle: un error inesperado tambien queda RECHAZADO ("vuelve a enviarlo"), en el log el tipo.
  Si falla marcar el estado tras aplicar, la proxima vuelta la reaplica identica.
- Descarga de contenedores (2026-12-21, docs/OPERACIONES.md «Sin PC»): se aplica con `operaciones_service.aplicar_envio`
  y se borra de Supabase apenas queda en la base de la PC. Una rechazada avisa a quien la envio, con lo que escribio.
- Las resueltas (y sus archivos) se borran a los `RETENCION_DIAS`. Ademas copia a `packing_modelos` la lista de
  los ultimos `PACKINGS_ESPEJO` packings cuando cambia el Excel de contenedores, para elegir modelo sin PC.
- Apagado por defecto (SUPABASE_BUZON=false). Hilo propio: un fallo de red solo se registra.
"""
from __future__ import annotations

import hashlib
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.services import auth_service, history_db
from app.services import foto_fuentes_service as fotos
from app.services import informe_calidad_service as informe
from app.services import notification_service, operaciones_service, operaciones_sin_pc

logger = get_logger()

INTERVALO = 20
RETENCION_DIAS = 30
# ponytail: los ultimos 10 packings por numero; ampliar si se trabaja sin PC en packings mas viejos.
PACKINGS_ESPEJO = 10
BUCKET = "fotos-transito"
#: Supabase guarda en UTC; las descargas se registran con la hora de Lima (sin horario de verano), como en la PC.
LIMA = timezone(timedelta(hours=-5))
_ROLES = ("ADMINISTRADOR", "CONTROL_CALIDAD")
_parar = threading.Event()
_firma_espejo: Optional[tuple] = None

Descargar = Callable[[str], Optional[bytes]]


class Rechazo(Exception):
    """Motivo legible para quien envio la solicitud."""


def _instante(texto: str) -> datetime:
    # Python 3.10: fromisoformat no acepta 'Z' ni fracciones de 1-5 digitos (PostgREST las recorta).
    t = texto.replace("Z", "+00:00")
    if "." not in t:
        t = t[:19] + ".0" + t[19:]
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%S.%f%z")


def _usuario(settings: Settings, nombre: str, roles: tuple = _ROLES, que: str = "revisar calidad") -> str:
    with history_db.session(settings.META_DB_PATH) as conn:
        u = auth_service.get_user(conn, nombre)
    if u is None or not u["active"] or u["debe_cambiar_password"] or u["role"] not in roles:
        raise Rechazo(f"Tu usuario no puede {que} (inactivo, sin permiso o con contraseña temporal).")
    return u["username"]


def _packing(p: dict) -> tuple[str, int, str]:
    try:
        return str(p["prefijo"]), int(p["numero"]), str(p["modelo"])
    except (KeyError, TypeError, ValueError):
        raise Rechazo("Solicitud incompleta: falta el packing o el modelo.") from None


def _aplicar_veredicto(settings: Settings, fila: dict) -> None:
    p = fila["payload"]
    prefijo, numero, modelo = _packing(p)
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


def _rutas(fila: dict) -> list[str]:
    p = fila["payload"]
    return [str(r) for r in (p.get("ruta"), p.get("ruta_corregida")) if r]


def _aplicar_foto(settings: Settings, fila: dict, descargar: Descargar) -> None:
    p = fila["payload"]
    prefijo, numero, modelo = _packing(p)
    _usuario(settings, fila["usuario"])
    rutas = _rutas(fila)
    if not rutas or not p.get("sha256") or any(not r.startswith(f"{fila['usuario']}/") for r in rutas):
        raise Rechazo("Solicitud incompleta: falta la foto.")
    datos = descargar(rutas[0])
    if datos is None:
        raise Rechazo("La foto no terminó de subirse a internet; vuelve a tomarla.")
    if hashlib.sha256(datos).hexdigest() != p["sha256"]:
        raise Rechazo("La foto llegó dañada (no coincide con la que se tomó); vuelve a tomarla.")
    r = fotos.agregar(
        settings, "PACKING", modelo, str(p.get("tipo") or ""), datos, prefijo=prefijo, numero=numero,
        motivo=p.get("motivo") or None, foto_id=p.get("foto_id"),
    )
    if p.get("ruta_corregida"):
        corregida = descargar(str(p["ruta_corregida"]))
        # Sin la corregida (o dañada) queda el original, igual que si el celular no la hubiera calculado.
        if corregida is not None and hashlib.sha256(corregida).hexdigest() == p.get("sha256_corregida"):
            fotos.guardar_corregida(settings, "PACKING", modelo, str(p["tipo"]), r["indice_agregado"], corregida,
                                    prefijo=prefijo, numero=numero)


def _aplicar_descarga(settings: Settings, fila: dict) -> None:
    usuario = _usuario(settings, fila["usuario"], operaciones_sin_pc.ROLES, "registrar descargas")
    enviado = _instante(fila["creado_at"]).astimezone(LIMA).replace(tzinfo=None)
    operaciones_service.aplicar_envio(settings, fila["id"], fila["payload"], usuario, enviado)


def _avisar_rechazo(settings: Settings, fila: dict, motivo: Optional[str]) -> None:
    """Con la PC encendida ya nadie mira el modo sin PC: el rechazo llega por la campana y al celular, con lo escrito."""
    try:
        p = fila["payload"]
        packing = str(p.get("packing_id"))
        campos = p.get("campos") or {}
        envio = p.get("accion") or ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in campos.items())
        mensaje = f"{packing}: lo que registraste con la PC apagada no se guardó. {motivo} Enviaste: {envio}."
        with history_db.session(settings.META_DB_PATH) as conn:
            u = auth_service.get_user(conn, fila["usuario"])
            if u is None:
                return
            notification_service.notificar_usuario(conn, u["username"], "DESCARGA_RECHAZADA", mensaje,
                                                   f"/operaciones/{packing}", referencia=f"buzon:{fila['id']}")
        notification_service.push_a_usuario(settings, u["username"], "Operaciones", mensaje, f"/operaciones/{packing}",
                                            categoria=None)
    except Exception as exc:  # noqa: BLE001 -- la solicitud sigue en Supabase con su motivo
        logger.warning("Buzon: no se pudo avisar el rechazo de %s (%s)", fila.get("id"), type(exc).__name__)


def _resolver(settings: Settings, fila: dict, descargar: Descargar) -> tuple[str, Optional[str]]:
    try:
        if fila["tipo"] == "VEREDICTO":
            _aplicar_veredicto(settings, fila)
        elif fila["tipo"] == "FOTO":
            _aplicar_foto(settings, fila, descargar)
        elif fila["tipo"] == "DESCARGA":
            _aplicar_descarga(settings, fila)
        else:
            raise Rechazo("Tipo de solicitud no soportado.")
        return "APLICADO", None
    except (Rechazo, fotos.FotoFuenteError, operaciones_service.OperacionesError,
            operaciones_service.ConflictoError) as exc:
        return "RECHAZADO", str(exc)
    except Exception as exc:  # noqa: BLE001 -- nunca reintentar en bucle
        if fila["tipo"] == "DESCARGA" and isinstance(exc, sqlite3.OperationalError):
            raise  # base ocupada un momento: sigue PENDIENTE y se aplica en la proxima vuelta, en su orden
        logger.warning("Buzon: error inesperado en la solicitud %s (%s)", fila.get("id"), type(exc).__name__)
        return "RECHAZADO", "Error en la PC al aplicarlo. Vuelve a enviarlo o avisa al administrador."


def _cliente(settings: Settings) -> httpx.Client:
    llave = settings.SUPABASE_SERVICE_KEY
    return httpx.Client(
        base_url=settings.SUPABASE_URL.rstrip("/"), timeout=60,
        headers={"apikey": llave, "Authorization": f"Bearer {llave}", "Prefer": "return=minimal"},
    )


def _descargador(c: httpx.Client) -> Descargar:
    def descargar(ruta: str) -> Optional[bytes]:
        r = c.get(f"/storage/v1/object/authenticated/{BUCKET}/{ruta}")
        if r.status_code in (400, 404):  # Storage responde 400 "not_found" a un archivo que no existe
            return None
        r.raise_for_status()
        return r.content
    return descargar


def _borrar_archivos(c: httpx.Client, rutas: list[str]) -> None:
    if rutas:
        c.request("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": rutas}).raise_for_status()


def procesar_pendientes(settings: Settings) -> int:
    """Una vuelta: aplica las pendientes en orden de llegada, marca cada una y purga las viejas."""
    with _cliente(settings) as c:
        r = c.get("/rest/v1/buzon", params={"estado": "eq.PENDIENTE", "order": "id", "limit": "50"})
        r.raise_for_status()
        filas = r.json()
        descargar = _descargador(c)
        aplicadas: list[int] = []
        for fila in filas:
            try:
                estado, motivo = _resolver(settings, fila, descargar)
            except sqlite3.OperationalError:
                logger.warning("Buzon: base ocupada; la solicitud %s y las siguientes esperan.", fila["id"])
                break
            if fila["tipo"] == "DESCARGA" and estado == "APLICADO":
                aplicadas.append(fila["id"])
                logger.info("Buzon: solicitud %s de %s (DESCARGA %s) -> APLICADO", fila["id"], fila["usuario"],
                            fila["payload"].get("packing_id"))
                continue
            ahora = datetime.now(timezone.utc).isoformat()
            c.patch(
                "/rest/v1/buzon", params={"id": f"eq.{fila['id']}", "estado": "eq.PENDIENTE"},
                json={"estado": estado, "motivo": motivo, "procesado_at": ahora},
            ).raise_for_status()
            logger.info("Buzon: solicitud %s de %s (%s) -> %s %s", fila["id"], fila["usuario"], fila["tipo"],
                        estado, motivo or "")
            if fila["tipo"] == "DESCARGA":
                _avisar_rechazo(settings, fila, motivo)
            if fila["tipo"] == "FOTO" and estado == "APLICADO":
                try:
                    _borrar_archivos(c, _rutas(fila))
                except Exception as exc:  # noqa: BLE001 -- ya esta en BIGDATA; la purga de 30 dias lo reintenta
                    logger.warning("Buzon: no se pudo borrar la foto %s del bucket (%s)", fila["id"], type(exc).__name__)
        if aplicadas:
            _copiar_operaciones(settings, c)  # antes de borrar: quien mira sin PC nunca ve desaparecer lo suyo
            c.delete("/rest/v1/buzon", params={"id": f"in.({','.join(map(str, aplicadas))})"}).raise_for_status()
        limite = (datetime.now(timezone.utc) - timedelta(days=RETENCION_DIAS)).isoformat()
        viejas = {"estado": "neq.PENDIENTE", "procesado_at": f"lt.{limite}"}
        r = c.get("/rest/v1/buzon", params={**viejas, "tipo": "eq.FOTO", "select": "payload"})
        r.raise_for_status()
        _borrar_archivos(c, [ruta for f in r.json() for ruta in _rutas(f)])
        c.delete("/rest/v1/buzon", params=viejas).raise_for_status()
    return len(filas)


def _copiar_operaciones(settings: Settings, c: httpx.Client) -> None:
    """Un fallo al copiar no frena el buzon: se reintenta en la proxima vuelta."""
    if not settings.SUPABASE_OPERACIONES:
        return
    try:
        operaciones_sin_pc.copiar(settings, c)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Operaciones sin PC: no se pudo copiar a Supabase (%s)", type(exc).__name__)


def copiar_operaciones(settings: Settings) -> None:
    with _cliente(settings) as c:
        _copiar_operaciones(settings, c)


def _filas_espejo(settings: Settings) -> Optional[list[dict]]:
    """Filas de `packing_modelos` de los ultimos packings, o None si el Excel no cambio desde la ultima copia."""
    global _firma_espejo
    from app.services import togroup_pipeline_service as pipeline
    from app.services import zk_consulta_service
    from app.utils.normalization import normalize_modelo

    pipeline_dir, _venv = pipeline._requerir_pipeline_configurado(settings)
    cfg = pipeline._leer_config_packings(pipeline_dir)
    st = cfg["source_excel"].stat()
    firma = (st.st_mtime_ns, st.st_size)
    if firma == _firma_espejo:
        return None
    _tiene_new, filas = pipeline._leer_filas_packing_cacheado(
        cfg["source_excel"], st.st_mtime_ns, st.st_size, cfg["sheet"], cfg["header_row"], cfg["modelo_col"],
    )
    sin_p = lambda crudo: crudo[1:] if crudo[:1] in ("P", "p") else crudo  # noqa: E731
    # Por año y luego número: los de 2025 llegan a 115 y los de 2026 van por 93.
    packings = sorted({(sin_p(f.prefijo_real_crudo), f.pck) for f in filas if f.prefijo_real_crudo},
                      reverse=True)[:PACKINGS_ESPEJO]
    cache = zk_consulta_service.get_consulta_cache(settings)
    salida = []
    for prefijo, numero in packings:
        try:
            modelos = pipeline.resolver_modelos_packing_con_new(pipeline_dir, prefijo, numero, solo_new=False)
        except Exception:  # noqa: BLE001 -- un packing raro no frena la copia de los demas
            continue
        for orden, (modelo, es_new) in enumerate(modelos):
            zk = cache.filas_por_codigo_total_zk.get(normalize_modelo(modelo).normalized, [])
            salida.append({
                "prefijo": prefijo, "numero": numero, "modelo": modelo, "orden": orden, "es_new": es_new,
                "sku": zk[0].valores.get("SKU") if zk else None, "descripcion": zk[0].valores.get("NOMBRE") if zk else None,
            })
    _firma_espejo = firma
    return salida


def espejar_packings(settings: Settings) -> int:
    filas = _filas_espejo(settings)
    if filas is None:
        return 0
    with _cliente(settings) as c:
        # Se rehace entera: un packing que salio de los ultimos N no queda colgado.
        c.delete("/rest/v1/packing_modelos", params={"numero": "gte.0"}).raise_for_status()
        c.post("/rest/v1/packing_modelos", json=filas).raise_for_status()
    logger.info("Buzon: lista de %d modelos de los ultimos packings copiada a Supabase.", len(filas))
    return len(filas)


def _bucle(settings: Settings) -> None:
    global _firma_espejo
    while not _parar.wait(INTERVALO):
        for tarea in (procesar_pendientes, copiar_operaciones, espejar_packings):
            try:
                tarea(settings)
            except Exception as exc:  # noqa: BLE001 -- sin red o Supabase pausado: se reintenta en la proxima vuelta
                if tarea is espejar_packings:
                    _firma_espejo = None
                logger.warning("Buzon: %s fallo (%s)", tarea.__name__, type(exc).__name__)


def iniciar(settings: Settings) -> bool:
    if not (settings.SUPABASE_BUZON and settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY):
        return False
    _parar.clear()
    threading.Thread(target=_bucle, args=(settings,), name="supabase-buzon", daemon=True).start()
    return True


def detener() -> None:
    _parar.set()
