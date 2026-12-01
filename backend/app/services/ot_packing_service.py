"""OT de Garantías desde una observación de Control Packing (fase 2, 2026-12-01; docs/OT_GARANTIAS.md).

Lo que es de GTG: el usuario de Garantías de cada persona (cifrado), lo que se precarga desde la
observación (empresa de importaciones, SKU de ZK, fotos y videos de la evidencia) y el registro de
cada pedido en `ot_packing`. Lo que va a Garantías lo manda `garantias_ot_service`.
- Crear corre en segundo plano: el proxy de Netlify corta a los ~26 s y los videos tardan más. La
  pantalla consulta el pedido hasta que termina.
- Nunca se reintenta solo. Un pedido ENVIANDO de más de 10 min (backend reiniciado a mitad) se
  muestra INCIERTA: hay que mirar en Garantías antes de pedir otra.
- La contraseña nunca sale del servidor ni va a un log.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import descarga_contenedores_service as dc
from app.services import foto_fuentes_service as ff
from app.services import garantias_ot_service as gar
from app.services import history_db

logger = logging.getLogger(__name__)

RAZON_SOCIAL = {"SF": "SAFARI IMPORT S.A.C", "IE": "IMPORT EXPORT SAFARI S.A.C."}
_INCIERTA_TRAS = timedelta(minutes=10)


class OTPackingError(DomainError):
    codigo = "OT_GARANTIAS_INVALIDA"
    status_code = 400


class OTApagadaError(DomainError):
    codigo = "OT_GARANTIAS_APAGADA"
    status_code = 503


class OTSinUsuarioError(DomainError):
    codigo = "OT_GARANTIAS_SIN_USUARIO"
    status_code = 409


class OTNoEncontradaError(DomainError):
    codigo = "OT_GARANTIAS_NO_ENCONTRADA"
    status_code = 404


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _activo(settings: Settings) -> bool:
    return bool(settings.GARANTIAS_CLAVE_CIFRADO.get_secret_value().strip() and settings.GARANTIAS_URL.strip())


def _fernet(settings: Settings) -> Fernet:
    if not _activo(settings):
        raise OTApagadaError("Crear OT en Garantías no está activado en este servidor.")
    try:
        return Fernet(settings.GARANTIAS_CLAVE_CIFRADO.get_secret_value().strip().encode())
    except ValueError as exc:
        raise OTApagadaError("La clave de cifrado de Garantías del servidor no es válida.") from exc


# --- Mi usuario de Garantías ----------------------------------------------------

def mi_usuario(settings: Settings, user) -> dict:
    """Sin la contraseña: nunca se devuelve, ni cifrada."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute("SELECT usuario_garantias, estado, probado_at FROM garantias_usuarios WHERE username = ?",
                            (user["username"],)).fetchone()
    return {"activo": _activo(settings), "configurado": fila is not None, **(dict(fila) if fila else {})}


def guardar_mi_usuario(settings: Settings, user, usuario_garantias: str, clave: str) -> dict:
    """Entra una vez a Garantías con esos datos; solo si entra, se guardan (la clave cifrada)."""
    fernet = _fernet(settings)
    usuario_garantias = usuario_garantias.strip()
    if not usuario_garantias or not clave:
        raise OTPackingError("Escribe tu usuario y tu contraseña de Garantías.")
    try:
        gar.probar_usuario(settings.GARANTIAS_URL, usuario_garantias, clave)
    except gar.OTError as exc:
        raise OTPackingError(str(exc)) from exc
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute(
            "INSERT INTO garantias_usuarios (username, usuario_garantias, clave_cifrada, estado, probado_at) "
            "VALUES (?, ?, ?, 'CONECTADO', ?) ON CONFLICT(username) DO UPDATE SET usuario_garantias = excluded.usuario_garantias, "
            "clave_cifrada = excluded.clave_cifrada, estado = 'CONECTADO', probado_at = excluded.probado_at",
            (user["username"], usuario_garantias, fernet.encrypt(clave.encode()).decode(), _ahora()),
        )
    return mi_usuario(settings, user)


def credencial(settings: Settings, username: str) -> tuple[str, str]:
    """(usuario, contraseña) de Garantías de esa persona, para leer con SU usuario (Guía de repuestos)."""
    fernet = _fernet(settings)
    with history_db.session(settings.META_DB_PATH) as conn:
        cred = conn.execute("SELECT usuario_garantias, clave_cifrada, estado FROM garantias_usuarios WHERE username = ?",
                            (username,)).fetchone()
    if cred is None or cred["estado"] != "CONECTADO":
        raise OTSinUsuarioError("Guarda tu usuario de Garantías para traer RUC, razón social y técnico.")
    try:
        return cred["usuario_garantias"], fernet.decrypt(cred["clave_cifrada"].encode()).decode()
    except InvalidToken as exc:
        raise OTSinUsuarioError("Tu usuario de Garantías ya no se puede leer: vuelve a guardarlo.") from exc


def marcar_rechazada(settings: Settings, username: str) -> None:
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE garantias_usuarios SET estado = 'RECHAZADA' WHERE username = ?", (username,))


def quitar_mi_usuario(settings: Settings, user) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("DELETE FROM garantias_usuarios WHERE username = ?", (user["username"],))
    return mi_usuario(settings, user)


# --- Observación -> datos de la OT ---------------------------------------------

def _observacion(settings: Settings, prefijo: str, numero: int, modelo: str) -> tuple[str, str, Path, dict]:
    modelo = ff._validar_modelo(modelo)
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    root = settings.BIGDATA_DIR / "PACKING" / packing_id / modelo
    obs = ff._leer_observaciones(root)
    if obs.get("veredicto") != "OBSERVACION":
        raise OTPackingError("La OT se crea desde una observación (⚠ Observación) de este modelo en este packing.")
    return packing_id, modelo, root, obs


def _empresa(settings: Settings, packing_id: str) -> Optional[str]:
    """SF / IE según la columna EMP de importaciones; None si no está o hay más de una."""
    try:
        empresas = {str(f.get("emp") or "").strip().upper() for f in dc.contenedores(settings, packing_id)}
    except Exception:  # noqa: BLE001 -- sin importaciones no se adivina la empresa
        logger.warning("No se pudo leer la empresa del packing %s en importaciones", packing_id, exc_info=True)
        return None
    empresas.discard("")
    return empresas.pop() if len(empresas) == 1 else None


def _problema_sugerido(obs: dict) -> str:
    """Lo que ya se escribió en la observación, igual que lo arma un caso."""
    detalles = obs.get("detalles") or {}
    return "\n".join([f"- {c}: {detalles[c]}" for c in obs.get("chips", []) if detalles.get(c)]
                     + ([obs["texto"]] if obs.get("texto") else []))


def _pedido_dict(fila: sqlite3.Row) -> dict:
    p = {k: fila[k] for k in ("id", "estado", "ot", "codigo", "cantidad", "problema", "creado_por",
                              "usuario_garantias", "creado_at", "terminado_at")}
    p["detalle"] = json.loads(fila["detalle_json"]) if fila["detalle_json"] else {}
    if p["estado"] == "ENVIANDO" and datetime.now(timezone.utc) - datetime.fromisoformat(fila["creado_at"]) > _INCIERTA_TRAS:
        p["estado"] = "INCIERTA"
        p["detalle"] = {"error": "Se cortó a mitad de camino: revisa en Garantías si la OT se creó antes de pedir otra."}
    return p


def _ultimo_pedido(conn, packing_id: str, modelo: str) -> Optional[dict]:
    """El vigente (no FALLIDA) y, si no hay, el último fallido para mostrar por qué falló."""
    fila = conn.execute(
        "SELECT * FROM ot_packing WHERE packing_id = ? AND modelo = ? ORDER BY estado = 'FALLIDA', id DESC LIMIT 1",
        (packing_id, modelo)).fetchone()
    return _pedido_dict(fila) if fila else None


def _identidad_zk(settings: Settings, modelo: str) -> tuple[Optional[str], Optional[str]]:
    """SKU y descripción del modelo desde ZK (la misma fuente que el catálogo del packing). Si ZK no
    responde quedan vacíos y la persona escribe el código: nunca se inventan."""
    try:
        from app.services import zk_consulta_service
        from app.utils.normalization import normalize_modelo

        filas = zk_consulta_service.get_consulta_cache(settings).filas_por_codigo_total_zk.get(
            normalize_modelo(modelo.replace("∕", "/")).normalized, [])  # ver foto_fuentes_service._BARRA
    except Exception:  # noqa: BLE001 -- sin ZK la OT se prepara igual, sin esos datos
        return None, None
    if not filas:
        return None, None
    sku, nombre = filas[0].valores.get("SKU"), filas[0].valores.get("NOMBRE")
    return (str(sku).strip() if sku is not None else None, str(nombre).strip() if nombre is not None else None)


def preparar(settings: Settings, user, prefijo: str, numero: int, modelo: str) -> dict:
    packing_id, modelo, root, obs = _observacion(settings, prefijo, numero, modelo)
    empresa = _empresa(settings, packing_id)
    sku, descripcion = _identidad_zk(settings, modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        pedido = _ultimo_pedido(conn, packing_id, modelo)
    return {
        "packing": packing_id[1:], "modelo": modelo, "empresa": empresa, "ruc": gar.RUC_POR_EMPRESA.get(empresa or ""),
        "razon_social": RAZON_SOCIAL.get(empresa or ""), "codigo": sku, "descripcion": descripcion,
        "problema": _problema_sugerido(obs), "fotos": len(ff.fotos_evidencia(root)),
        "videos": len(ff._videos(root, "OBS")), "pedido": pedido, "mi_usuario": mi_usuario(settings, user),
    }


def collage(settings: Settings, prefijo: str, numero: int, modelo: str) -> bytes:
    """El mismo collage que irá a Imagen Antes 1, para verlo antes de guardar."""
    _, _, root, _ = _observacion(settings, prefijo, numero, modelo)
    fotos = ff.fotos_evidencia(root)
    if not fotos:
        raise OTNoEncontradaError("La observación no tiene fotos de evidencia.")
    try:
        return gar.collage([p.read_bytes() for p in fotos])
    except gar.OTError as exc:
        raise OTPackingError(str(exc)) from exc


# --- Crear -----------------------------------------------------------------------

def crear(settings: Settings, user, prefijo: str, numero: int, modelo: str, *, codigo: str, cantidad: int,
          problema: str) -> tuple[dict, bool]:
    """Registra el pedido (ENVIANDO) y devuelve (pedido, nuevo). Si `nuevo`, quien llama corre
    `ejecutar` en segundo plano. Si ya hay uno vigente para el modelo, devuelve ese: nunca dos."""
    _fernet(settings)
    packing_id, modelo, root, _ = _observacion(settings, prefijo, numero, modelo)
    empresa = _empresa(settings, packing_id)
    if empresa not in gar.RUC_POR_EMPRESA:
        raise OTPackingError("Importaciones no dice si el packing es de SF o de IE: no se sabe a qué cliente va la OT.")
    datos = gar.DatosOT(packing=packing_id[1:], empresa=empresa, codigo=codigo.strip(), cantidad=cantidad,
                        problema=problema, fecha=date.today())
    try:
        gar.validar(datos)
    except gar.OTError as exc:
        raise OTPackingError(str(exc)) from exc
    if len(ff._videos(root, "OBS")) > gar.MAX_VIDEOS:
        raise OTPackingError(f"Garantías acepta hasta {gar.MAX_VIDEOS} videos por OT.")
    with history_db.session(settings.META_DB_PATH) as conn:
        cred = conn.execute("SELECT usuario_garantias, estado FROM garantias_usuarios WHERE username = ?",
                            (user["username"],)).fetchone()
        if cred is None or cred["estado"] != "CONECTADO":
            raise OTSinUsuarioError("Primero guarda tu usuario de Garantías: la OT queda a tu nombre.")
        vigente = _ultimo_pedido(conn, packing_id, modelo)
        if vigente and vigente["estado"] != "FALLIDA":
            return vigente, False
        try:
            cur = conn.execute(
                "INSERT INTO ot_packing (packing_id, modelo, empresa, codigo, cantidad, problema, estado, "
                "creado_por, usuario_garantias, creado_at) VALUES (?, ?, ?, ?, ?, ?, 'ENVIANDO', ?, ?, ?)",
                (packing_id, modelo, empresa, datos.codigo, cantidad, problema.strip(), user["username"],
                 cred["usuario_garantias"], _ahora()))
        except sqlite3.IntegrityError:  # otra persona lo pidió un instante antes
            return _ultimo_pedido(conn, packing_id, modelo), False
        fila = conn.execute("SELECT * FROM ot_packing WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _pedido_dict(fila), True


def _terminar(settings: Settings, pedido_id: int, estado: str, *, ot: Optional[str] = None, **detalle) -> None:
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE ot_packing SET estado = ?, ot = ?, detalle_json = ?, terminado_at = ? WHERE id = ?",
                     (estado, ot, json.dumps(detalle, ensure_ascii=False), _ahora(), pedido_id))


def ejecutar(settings: Settings, pedido_id: int) -> None:
    """Manda la OT a Garantías con el usuario de quien la pidió. Segundo plano, sin reintentos."""
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            p = conn.execute("SELECT * FROM ot_packing WHERE id = ?", (pedido_id,)).fetchone()
            cred = conn.execute("SELECT * FROM garantias_usuarios WHERE username = ?", (p["creado_por"],)).fetchone()
        if cred is None:
            raise OTPackingError("Quitaste tu usuario de Garantías antes de que saliera la OT.")
        clave = _fernet(settings).decrypt(cred["clave_cifrada"].encode()).decode()
        root = settings.BIGDATA_DIR / "PACKING" / p["packing_id"] / p["modelo"]
        fotos = [f.read_bytes() for f in ff.fotos_evidencia(root)]
        videos = [(v.name, v.read_bytes()) for v in ff._videos(root, "OBS")]
        datos = gar.DatosOT(packing=p["packing_id"][1:], empresa=p["empresa"], codigo=p["codigo"],
                            cantidad=p["cantidad"], problema=p["problema"], fecha=date.today())
    except Exception as exc:  # noqa: BLE001 -- todavía no se tocó Garantías: no hay OT
        logger.warning("Pedido de OT %s: no se pudo preparar (%s)", pedido_id, type(exc).__name__)
        mensaje = str(exc) if isinstance(exc, DomainError) else (
            "Tu usuario de Garantías ya no se puede leer: vuelve a guardarlo." if isinstance(exc, InvalidToken)
            else "No se pudo preparar la OT en GTG; no se mandó nada a Garantías.")
        _terminar(settings, pedido_id, "FALLIDA", error=mensaje)
        return
    try:
        r = gar.crear_ot(settings.GARANTIAS_URL, cred["usuario_garantias"], clave, datos, fotos=fotos, videos=videos)
    except gar.UsuarioRechazado as exc:
        with history_db.session(settings.META_DB_PATH) as conn:
            conn.execute("UPDATE garantias_usuarios SET estado = 'RECHAZADA' WHERE username = ?", (p["creado_por"],))
        _terminar(settings, pedido_id, "FALLIDA", error=f"{exc} Corrígelo en «Mi usuario de Garantías».")
    except gar.OTError as exc:
        _terminar(settings, pedido_id, "FALLIDA", error=str(exc))
    except Exception:  # noqa: BLE001 -- no se sabe en qué paso quedó: nunca se reintenta
        logger.exception("Pedido de OT %s: error inesperado", pedido_id)
        _terminar(settings, pedido_id, "INCIERTA",
                  error="No se sabe si Garantías creó la OT: revísala allá antes de pedir otra.")
    else:
        _terminar(settings, pedido_id, "CREADA", ot=r.ot, collage_subido=r.collage_subido,
                  videos_enviados=r.videos_enviados, avisos=r.avisos, producto=r.producto)


def pedido(settings: Settings, pedido_id: int) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute("SELECT * FROM ot_packing WHERE id = ?", (pedido_id,)).fetchone()
    if fila is None:
        raise OTNoEncontradaError("Ese pedido de OT no existe.")
    return _pedido_dict(fila)
