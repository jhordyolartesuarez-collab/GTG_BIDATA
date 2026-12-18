"""OT de Garantías desde una observación de Control Packing (fase 2, 2026-12-01; docs/OT_GARANTIAS.md).

Lo que es de GTG: el usuario de Garantías de cada persona (cifrado), lo que se precarga desde la
observación (empresa de importaciones, SKU de ZK, fotos y videos de la evidencia) y el registro de
cada pedido en `ot_packing`. Lo que va a Garantías lo manda `garantias_ot_service`.
- Crear corre en segundo plano: el proxy de Netlify corta a los ~26 s y los videos tardan más. La
  pantalla consulta el pedido hasta que termina.
- Nunca se reintenta solo. Un pedido ENVIANDO de más de 10 min (backend reiniciado a mitad) se
  muestra INCIERTA: hay que mirar en Garantías antes de pedir otra.
- La contraseña nunca sale del servidor ni va a un log.
- Control (2026-12-04): `listar` muestra todas las OT pedidas desde GTG y quién las pidió. Al pedirla se puede
  mencionar a otras personas; les llega el aviso cuando la OT queda creada (o incierta), para no perderla de vista.
- Estado en Garantías (2026-12-04): `leer_estados` abre, con el usuario lector del servidor, la página de detalle de
  cada OT que no está Cerrada ni Anulada (cada `OT_ESTADO_CADA_MIN` y con «Leer ahora»). Solo lee: nunca cambia nada
  en Garantías. Terminado avisa a Importaciones; Anulado deja pedir otra OT para ese modelo.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import descarga_contenedores_service as dc
from app.services import foto_fuentes_service as ff
from app.services import garantias_ot_service as gar
from app.services import garantias_service, history_db, notification_service

logger = logging.getLogger(__name__)

ENLACE_CONTROL = "/ot-garantias"
RAZON_SOCIAL = {"SF": "SAFARI IMPORT S.A.C", "IE": "IMPORT EXPORT SAFARI S.A.C."}
_INCIERTA_TRAS = timedelta(minutes=10)
#: Quienes reciben avisos y ven los packings (MARKETING no recibe avisos).
ROLES_MENCIONABLES = ("ADMINISTRADOR", "CONTROL_CALIDAD", "GARANTIAS", "IMPORTACIONES")
MAX_MENCIONADOS = 10
_MAX_LISTA = 300
#: Los estados de una OT en Garantías, en su orden. Cerrado y Anulado ya no cambian: no se vuelven a leer.
ESTADOS_GARANTIAS = ("Abierto", "Proceso", "Terminado", "Cerrado", "Anulado")
_FINALES = ("Cerrado", "Anulado")
_LEER_AHORA_CADA = timedelta(seconds=20)  # «Leer ahora» seguido no vuelve a abrir todas las páginas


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


def _pedido_dict(fila: sqlite3.Row, historial: Optional[list[dict]] = None) -> dict:
    """ANULADA no se guarda: es una CREADA que Garantías anuló (`estado_garantias`). Ya no cuenta como vigente."""
    p = {k: fila[k] for k in ("id", "modelo", "empresa", "estado", "ot", "codigo", "cantidad", "problema", "creado_por",
                              "usuario_garantias", "creado_at", "terminado_at", "estado_garantias", "estado_leido_at")}
    if p["estado"] == "CREADA" and p["estado_garantias"] == "Anulado":
        p["estado"] = "ANULADA"
    p["historial"] = historial or []
    p["packing"] = fila["packing_id"][1:]
    p["detalle"] = json.loads(fila["detalle_json"]) if fila["detalle_json"] else {}
    p["mencionados"] = json.loads(fila["mencionados_json"]) if fila["mencionados_json"] else []
    if p["estado"] == "ENVIANDO" and datetime.now(timezone.utc) - datetime.fromisoformat(fila["creado_at"]) > _INCIERTA_TRAS:
        p["estado"] = "INCIERTA"
        p["detalle"] = {"error": "Se cortó a mitad de camino: revisa en Garantías si la OT se creó antes de pedir otra."}
    return p


def _ultimo_pedido(conn, packing_id: str, modelo: str) -> Optional[dict]:
    """El vigente y, si no hay, el último que no cuenta (FALLIDA o anulada en Garantías) para mostrar qué pasó."""
    fila = conn.execute(
        "SELECT * FROM ot_packing WHERE packing_id = ? AND modelo = ? "
        "ORDER BY (estado = 'FALLIDA' OR COALESCE(estado_garantias, '') = 'Anulado'), id DESC LIMIT 1",
        (packing_id, modelo)).fetchone()
    return _pedido_dict(fila, _historial(conn, [fila["id"]]).get(fila["id"])) if fila else None


def _historial(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict]]:
    por_pedido: dict[int, list[dict]] = {}
    for i in range(0, len(ids), 500):  # tope de variables de SQLite
        trozo = ids[i:i + 500]
        for f in conn.execute(f"SELECT pedido_id, estado, visto_at FROM ot_packing_estados WHERE pedido_id IN "
                              f"({','.join('?' * len(trozo))}) ORDER BY id", trozo):
            por_pedido.setdefault(f["pedido_id"], []).append({"estado": f["estado"], "visto_at": f["visto_at"]})
    return por_pedido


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


def mencionables(conn: sqlite3.Connection) -> list[str]:
    return [f["username"] for f in conn.execute(
        f"SELECT username FROM users WHERE active = 1 AND role IN ({', '.join('?' * len(ROLES_MENCIONABLES))}) "
        "ORDER BY username", ROLES_MENCIONABLES)]


def _validar_mencionados(conn: sqlite3.Connection, pedidos: list[str], autor: str) -> list[str]:
    """Los nombres tal como están en `users`; uno que no existe o no recibe avisos se rechaza (no se ignora)."""
    por_clave = {n.lower(): n for n in mencionables(conn)}
    nombres = list(dict.fromkeys(por_clave.get(str(n).strip().lstrip("@").lower(), "") for n in pedidos))
    if "" in nombres:
        raise OTPackingError("Solo se puede mencionar a usuarios activos que reciben avisos de los packings.")
    if len(nombres) > MAX_MENCIONADOS:
        raise OTPackingError(f"Puedes mencionar hasta {MAX_MENCIONADOS} personas.")
    return [n for n in nombres if n != autor]


def preparar(settings: Settings, user, prefijo: str, numero: int, modelo: str) -> dict:
    packing_id, modelo, root, obs = _observacion(settings, prefijo, numero, modelo)
    empresa = _empresa(settings, packing_id)
    sku, descripcion = _identidad_zk(settings, modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        pedido = _ultimo_pedido(conn, packing_id, modelo)
        personas = [n for n in mencionables(conn) if n != user["username"]]
    return {"mencionables": personas, 
        "packing": packing_id[1:], "modelo": modelo, "empresa": empresa, "ruc": gar.RUC_POR_EMPRESA.get(empresa or ""),
        "razon_social": RAZON_SOCIAL.get(empresa or ""), "codigo": sku, "descripcion": descripcion,
        "problema": _problema_sugerido(obs), "fotos": len(ff.fotos_evidencia(root)),
        "videos": len(ff._videos(root, "OBS")), "pedido": pedido, "mi_usuario": mi_usuario(settings, user),
        # Para elegir a mano cuando importaciones no lo dice (pedido de Jhordy, 2026-12-18).
        "empresas": {e: {"ruc": ruc, "razon_social": RAZON_SOCIAL[e]} for e, ruc in gar.RUC_POR_EMPRESA.items()},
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
          problema: str, mencionados: Optional[list[str]] = None, empresa: Optional[str] = None) -> tuple[dict, bool]:
    """Registra el pedido (ENVIANDO) y devuelve (pedido, nuevo). Si `nuevo`, quien llama corre
    `ejecutar` en segundo plano. Si ya hay uno vigente para el modelo, devuelve ese: nunca dos.
    `empresa` (SF o IE) es la que eligió la persona: solo cuenta si importaciones no la dice."""
    _fernet(settings)
    packing_id, modelo, root, _ = _observacion(settings, prefijo, numero, modelo)
    empresa = _empresa(settings, packing_id) or empresa
    if empresa not in gar.RUC_POR_EMPRESA:
        raise OTPackingError("Importaciones no dice si el packing es de SF o de IE: elige a cuál va la OT.")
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
        nombres = _validar_mencionados(conn, mencionados or [], user["username"])
        vigente = _ultimo_pedido(conn, packing_id, modelo)
        if vigente and vigente["estado"] not in ("FALLIDA", "ANULADA"):
            return vigente, False
        try:
            cur = conn.execute(
                "INSERT INTO ot_packing (packing_id, modelo, empresa, codigo, cantidad, problema, estado, "
                "creado_por, usuario_garantias, creado_at, mencionados_json) VALUES (?, ?, ?, ?, ?, ?, 'ENVIANDO', ?, ?, ?, ?)",
                (packing_id, modelo, empresa, datos.codigo, cantidad, problema.strip(), user["username"],
                 cred["usuario_garantias"], _ahora(), json.dumps(nombres) if nombres else None))
        except sqlite3.IntegrityError:  # otra persona lo pidió un instante antes
            return _ultimo_pedido(conn, packing_id, modelo), False
        fila = conn.execute("SELECT * FROM ot_packing WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _pedido_dict(fila), True


def _terminar(settings: Settings, pedido_id: int, estado: str, *, ot: Optional[str] = None, **detalle) -> None:
    ahora = _ahora()
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE ot_packing SET estado = ?, ot = ?, detalle_json = ?, terminado_at = ? WHERE id = ?",
                     (estado, ot, json.dumps(detalle, ensure_ascii=False), ahora, pedido_id))
        if estado == "CREADA":  # GTG la crea con estado Abierto (1): ese es su primer paso
            conn.execute("UPDATE ot_packing SET estado_garantias = 'Abierto', estado_leido_at = ? WHERE id = ?",
                         (ahora, pedido_id))
            conn.execute("INSERT INTO ot_packing_estados (pedido_id, estado, visto_at) VALUES (?, 'Abierto', ?)",
                         (pedido_id, ahora))


def _avisar_mencionados(settings: Settings, pedido_id: int) -> None:
    """Campana + celular a los mencionados cuando la OT existe o puede existir (CREADA o INCIERTA). Una FALLIDA
    no creó nada: la ve quien la pidió en su pantalla. Mejor esfuerzo: un aviso caído no cambia la OT."""
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            p = _pedido_dict(conn.execute("SELECT * FROM ot_packing WHERE id = ?", (pedido_id,)).fetchone())
            if p["estado"] == "CREADA":
                titulo, texto = f"🛠️ OT{int(p['ot'])} en Garantías", f"{p['creado_por']} creó la OT{int(p['ot'])} y te mencionó"
            elif p["estado"] == "INCIERTA":
                titulo, texto = "🛠️ OT incierta", f"{p['creado_por']} te mencionó en una OT que hay que revisar en Garantías"
            else:
                return
            texto += f" · Packing {p['packing']} · {p['modelo']}"
            for nombre in p["mencionados"]:
                notification_service.notificar_usuario(conn, nombre, "OT_GARANTIAS", texto, ENLACE_CONTROL,
                                                       referencia=f"ot:{pedido_id}")
        for nombre in p["mencionados"]:
            notification_service.push_a_usuario(settings, nombre, titulo, texto, ENLACE_CONTROL, categoria=None)
    except Exception:  # noqa: BLE001 -- ver docstring
        logger.warning("Pedido de OT %s: no se pudo avisar a los mencionados", pedido_id, exc_info=True)


def ejecutar(settings: Settings, pedido_id: int) -> None:
    """Manda la OT y después avisa a los mencionados (`_avisar_mencionados`)."""
    _ejecutar(settings, pedido_id)
    _avisar_mencionados(settings, pedido_id)


def _ejecutar(settings: Settings, pedido_id: int) -> None:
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
        return _pedido_dict(fila, _historial(conn, [pedido_id]).get(pedido_id))


def listar(settings: Settings, *, leyendo: bool = False) -> dict:
    """Todas las OT pedidas desde GTG, la más reciente primero (las últimas `_MAX_LISTA`), con su estado en
    Garantías y cuándo se leyó. `leyendo`: se acaba de pedir «Leer ahora»."""
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute("SELECT * FROM ot_packing ORDER BY id DESC LIMIT ?", (_MAX_LISTA,)).fetchall()
        historial = _historial(conn, [f["id"] for f in filas])
    return {"pedidos": [_pedido_dict(f, historial.get(f["id"])) for f in filas], "tope": _MAX_LISTA,
            "leido_at": _lectura["leido_at"], "error": _lectura["error"],
            "leyendo": leyendo or _leyendo.locked()}


# --- Estado en Garantías -----------------------------------------------------------

_leyendo = threading.Lock()
_lectura: dict[str, Optional[str]] = {"leido_at": None, "error": None, "pedida_at": None}
_parar = threading.Event()


def _normalizar(texto: Optional[str]) -> Optional[str]:
    """«Proceso», «EN PROCESO», «Anulado »… -> el nombre de `ESTADOS_GARANTIAS`. Otro texto: None (no se adivina)."""
    limpio = " ".join((texto or "").split()).lower().removeprefix("en ")
    return next((e for e in ESTADOS_GARANTIAS if e.lower() == limpio), None)


def pedir_lectura() -> bool:
    """¿Toca leer ahora? Falso si ya hay una lectura en curso o la anterior se pidió hace menos de 20 s."""
    ahora = datetime.now(timezone.utc)
    pedida = _lectura["pedida_at"]
    if _leyendo.locked() or (pedida and ahora - datetime.fromisoformat(pedida) < _LEER_AHORA_CADA):
        return False
    _lectura["pedida_at"] = ahora.isoformat(timespec="seconds")
    return True


def leer_estados(settings: Settings) -> int:
    """Lee en Garantías el estado de cada OT creada que todavía puede cambiar y guarda los cambios. Devuelve
    cuántas cambiaron. Garantías caído: se detiene, deja el último estado leído y no avisa nada. Un número que
    Garantías no encuentra, o un estado que no es de los cinco, se deja como estaba."""
    if not _leyendo.acquire(blocking=False):
        return 0  # otra lectura en curso
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            filas = conn.execute(
                "SELECT id, ot FROM ot_packing WHERE estado = 'CREADA' AND ot IS NOT NULL "
                f"AND COALESCE(estado_garantias, '') NOT IN ({','.join('?' * len(_FINALES))}) ORDER BY id",
                _FINALES).fetchall()
        cambios = 0
        for f in filas:  # fuera de toda transacción: cada página puede tardar
            try:
                datos = garantias_service.consultar(settings, "OT", f["ot"])
            except garantias_service.GarantiasNoDisponible as exc:
                _lectura["error"] = str(exc)
                logger.warning("Estado de las OT: Garantías no responde; se deja lo último leído")
                return cambios
            estado = _normalizar(datos.get("estado") if datos else None)
            if estado is None:
                logger.warning("Estado de la OT %s: %s", f["ot"], "no existe en Garantías" if datos is None
                               else "estado desconocido, se deja como estaba")
                continue
            cambios += _cambiar_estado(settings, f["id"], estado)
        _lectura.update(leido_at=_ahora(), error=None)
        return cambios
    finally:
        _leyendo.release()


def _cambiar_estado(settings: Settings, pedido_id: int, estado: str) -> bool:
    """Guarda el estado leído. Solo si cambió: lo anota en el historial y avisa. El UPDATE condicionado hace que
    cada cambio se anote y se avise una sola vez, aunque dos lecturas lo vean a la vez."""
    ahora = _ahora()
    with history_db.session(settings.META_DB_PATH) as conn:
        # Sin estado anterior = OT de antes del 2026-12-04: lo leído se anota sin avisar (sería noticia vieja).
        antes = conn.execute("SELECT estado_garantias FROM ot_packing WHERE id = ?", (pedido_id,)).fetchone()[0]
        cur = conn.execute(
            "UPDATE ot_packing SET estado_garantias = ?, estado_leido_at = ? WHERE id = ? "
            "AND COALESCE(estado_garantias, '') != ?", (estado, ahora, pedido_id, estado))
        if cur.rowcount == 0:
            conn.execute("UPDATE ot_packing SET estado_leido_at = ? WHERE id = ?", (ahora, pedido_id))
            return False
        ya_terminada = conn.execute("SELECT 1 FROM ot_packing_estados WHERE pedido_id = ? AND estado = 'Terminado'",
                                    (pedido_id,)).fetchone() is not None
        conn.execute("INSERT INTO ot_packing_estados (pedido_id, estado, visto_at) VALUES (?, ?, ?)",
                     (pedido_id, estado, ahora))
        p = _pedido_dict(conn.execute("SELECT * FROM ot_packing WHERE id = ?", (pedido_id,)).fetchone())
        aviso = _aviso_de_estado(conn, p, estado, ya_terminada) if antes else None
        if aviso:
            destinatarios, titulo, texto = aviso
            for nombre in destinatarios:
                notification_service.notificar_usuario(conn, nombre, "OT_GARANTIAS", texto, ENLACE_CONTROL,
                                                       referencia=f"ot:{pedido_id}:{estado}")
    for nombre in aviso[0] if aviso else []:  # el push, ya confirmada la base
        notification_service.push_a_usuario(settings, nombre, titulo, texto, ENLACE_CONTROL, categoria=None)
    return True


def _aviso_de_estado(conn: sqlite3.Connection, p: dict, estado: str,
                     ya_terminada: bool) -> Optional[tuple[list[str], str, str]]:
    """Terminado (la primera vez): Importaciones, quien la pidió y los mencionados. Anulado: quien la pidió y los
    mencionados. Abierto, Proceso y Cerrado no avisan: se ven en la pantalla."""
    numero, donde = f"OT{int(p['ot'])}", f"Packing {p['packing']} · {p['modelo']}"
    personas = [p["creado_por"], *p["mencionados"]]
    if estado == "Terminado" and not ya_terminada:
        importaciones = [f["username"] for f in conn.execute(
            "SELECT username FROM users WHERE active = 1 AND role = 'IMPORTACIONES' ORDER BY username")]
        return (list(dict.fromkeys([*importaciones, *personas])), f"✅ {numero} terminada",
                f"{numero} terminada en Garantías · {donde}")
    if estado == "Anulado":
        return (list(dict.fromkeys(personas)), f"🛠️ {numero} anulada",
                f"{numero} anulada en Garantías: ya se puede crear otra · {donde}")
    return None


def _bucle(settings: Settings) -> None:
    espera = 60  # la primera, al minuto de arrancar
    while not _parar.wait(espera):
        try:
            leer_estados(settings)
        except Exception:  # noqa: BLE001 -- la siguiente vuelta lo intenta de nuevo
            logger.exception("Estado de las OT: la lectura falló")
        espera = settings.OT_ESTADO_CADA_MIN * 60


def iniciar(settings: Settings) -> bool:
    """Lectura periódica en un hilo propio. Apagada sin usuario lector o con OT_ESTADO_CADA_MIN = 0."""
    if settings.OT_ESTADO_CADA_MIN <= 0 or not (settings.GARANTIAS_URL.strip() and settings.GARANTIAS_USUARIO.strip()):
        return False
    _parar.clear()
    threading.Thread(target=_bucle, args=(settings,), name="ot-estado-garantias", daemon=True).start()
    return True


def detener() -> None:
    _parar.set()
