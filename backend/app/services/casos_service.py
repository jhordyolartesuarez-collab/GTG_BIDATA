"""Casos de Fotos de fuentes (Fase 4, 2026-10-06; docs/CASOS_FOTOS_FUENTES.md).

Un caso nace de una OBSERVACIÓN de calidad del visor de un packing (packing +
modelo con veredicto OBSERVACION en su `observaciones.json`) y concentra en
un solo lugar los datos, las evidencias, los comentarios con menciones y las
decisiones, en vez de conversaciones sueltas.

Quién hace qué (lo decide SIEMPRE este módulo; la interfaz solo muestra lo
que `acciones_disponibles` / `campos_editables` le devuelven, y cada pedido
se vuelve a validar aquí):

- Cualquier participante (rol ADMINISTRADOR o CONTROL_CALIDAD): abrir el
  caso desde la observación, comentar y mencionar, subir evidencias, cargar
  códigos/cantidades/sedes/motivo/observación mientras el caso está en
  evaluación, solicitar un movimiento entre ATE CENTRAL y CANGALLO, y
  responder cuando se pide información.
- Permiso funcional AUTORIDAD_CASOS (EVENTURA): todas las decisiones --
  revisar, pedir información, solución en la misma sede, aprobar o rechazar
  el movimiento, devolver el informe, dar el visto bueno final y cerrar --,
  además de prioridad y responsable.
- Permiso funcional INFORMES_OT (JSERNA): solución propuesta y aplicada,
  número de Orden de Trabajo del otro sistema (o "sin OT": hay casos que no
  la llevan) y enviar el informe al visto bueno.
- Ejecutar (iniciar/terminar la ejecución) y cerrar (con o sin tratamiento,
  2026-11-25): AUTORIDAD_CASOS o INFORMES_OT.

Ser ADMINISTRADOR no da ninguna de estas autoridades por sí solo.

Toda acción importante deja una fila en `caso_eventos` (usuario, fecha y
hora, acción, estado anterior y nuevo, comentario, datos modificados con su
valor antes y después): es la auditoría, el historial que se ve y la fuente
del tiempo real. Nunca toca el XLSM, el ZK ni BD_PRODUCTOS.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, DomainError
from app.services import casos_tiempo_real, history_db, notification_service, permisos_service
from app.services import foto_fuentes_service as ff


class CasoError(DomainError):
    codigo = "CASO_INVALIDO"
    status_code = 400


class CasoNoEncontradoError(DomainError):
    codigo = "CASO_NO_ENCONTRADO"
    status_code = 404


class CasoVersionError(DomainError):
    """Otro usuario cambió el caso entre que se cargó y se envió el cambio."""
    codigo = "CASO_CAMBIO_ENTRE_TANTO"
    status_code = 409


class CasoPermisoError(AuthorizationError):
    pass


SEDES = ("ATE CENTRAL", "CANGALLO")
PRIORIDADES = ("BAJA", "NORMAL", "ALTA", "URGENTE")
ESTADOS: dict[str, str] = {
    "REPORTADO": "Reportado",
    "EN_REVISION": "En revisión",
    "REQUIERE_INFORMACION": "Requiere información",
    "SOLUCION_MISMA_SEDE": "Solución en la misma sede",
    "MOVIMIENTO_SOLICITADO": "Movimiento solicitado",
    "MOVIMIENTO_APROBADO": "Movimiento aprobado",
    "MOVIMIENTO_RECHAZADO": "Movimiento rechazado",
    "EN_EJECUCION": "En ejecución",
    "INFORME_PENDIENTE": "Informe pendiente",
    "PENDIENTE_VISTO_BUENO": "Pendiente de visto bueno",
    "APROBADO": "Aprobado",
    "CERRADO": "Cerrado",
}
ABIERTOS = frozenset(ESTADOS) - {"CERRADO"}
ROLES_PARTICIPANTES = ("ADMINISTRADOR", "CONTROL_CALIDAD")
AUTORIDAD = "AUTORIDAD_CASOS"
INFORMES = "INFORMES_OT"

PARTICIPANTE, SOLO_AUTORIDAD, SOLO_INFORMES, AUTORIDAD_O_INFORMES = (
    "PARTICIPANTE", "AUTORIDAD", "INFORMES", "AUTORIDAD_O_INFORMES",
)

_MAX_COMENTARIO = 2000
_MENCION = re.compile(r"@([A-Za-z0-9_.\-]{2,40})")


@dataclass(frozen=True)
class Actor:
    username: str
    role: str
    permisos: frozenset[str] = field(default_factory=frozenset)

    def puede(self, quien: str) -> bool:
        if self.role not in ROLES_PARTICIPANTES:
            return False
        if quien == PARTICIPANTE:
            return True
        if quien == SOLO_AUTORIDAD:
            return AUTORIDAD in self.permisos
        if quien == SOLO_INFORMES:
            return INFORMES in self.permisos
        if quien == AUTORIDAD_O_INFORMES:
            return AUTORIDAD in self.permisos or INFORMES in self.permisos
        return False


def actor_de(conn: sqlite3.Connection, user) -> Actor:
    return Actor(user["username"], user["role"], frozenset(permisos_service.de_usuario(conn, user["username"])))


# --- Reglas: acciones (cambian el estado) ------------------------------------

@dataclass(frozen=True)
class Regla:
    desde: frozenset[str]
    hacia: str
    quien: str
    etiqueta: str
    comentario_obligatorio: bool = False
    #: Validación extra sobre el caso YA con los `datos` del mismo envío aplicados.
    requisitos: Optional[Callable[[dict], Optional[str]]] = None


def _requisitos_movimiento(caso: dict) -> Optional[str]:
    faltan = [n for n, ok in (
        ("código o SKU", caso.get("codigo") or caso.get("sku")),
        ("cantidad", caso.get("cantidad")),
        ("sede actual", caso.get("sede_actual")),
        ("sede de destino", caso.get("sede_destino")),
        ("motivo", caso.get("motivo")),
    ) if not ok]
    if faltan:
        return f"Para solicitar el movimiento falta: {', '.join(faltan)}."
    if caso["sede_actual"] == caso["sede_destino"]:
        return "La sede de destino debe ser distinta de la sede actual (ATE CENTRAL <-> CANGALLO)."
    return None


def _requisitos_informe(caso: dict) -> Optional[str]:
    if not caso.get("solucion_aplicada"):
        return "Para enviar el informe falta la solución aplicada."
    if not caso.get("ot_numero") and not caso.get("sin_ot"):
        return "Indica el número de Orden de Trabajo o marca que este caso no lleva OT."
    return None


_EVALUACION = frozenset({"REPORTADO", "EN_REVISION", "MOVIMIENTO_RECHAZADO"})

ACCIONES: dict[str, Regla] = {
    "tomar_revision": Regla(frozenset({"REPORTADO"}), "EN_REVISION", SOLO_AUTORIDAD, "Tomar en revisión"),
    "pedir_informacion": Regla(frozenset({"REPORTADO", "EN_REVISION", "MOVIMIENTO_SOLICITADO"}),
                               "REQUIERE_INFORMACION", SOLO_AUTORIDAD, "Pedir información", True),
    "responder_informacion": Regla(frozenset({"REQUIERE_INFORMACION"}), "EN_REVISION", PARTICIPANTE,
                                   "Enviar la información pedida", True),
    "decidir_misma_sede": Regla(_EVALUACION, "SOLUCION_MISMA_SEDE", SOLO_AUTORIDAD, "Solucionar en la misma sede"),
    "solicitar_movimiento": Regla(_EVALUACION, "MOVIMIENTO_SOLICITADO", PARTICIPANTE,
                                  "Solicitar movimiento entre sedes", requisitos=_requisitos_movimiento),
    "aprobar_movimiento": Regla(frozenset({"MOVIMIENTO_SOLICITADO"}), "MOVIMIENTO_APROBADO", SOLO_AUTORIDAD,
                                "Aprobar movimiento", requisitos=_requisitos_movimiento),
    "rechazar_movimiento": Regla(frozenset({"MOVIMIENTO_SOLICITADO"}), "MOVIMIENTO_RECHAZADO", SOLO_AUTORIDAD,
                                 "Rechazar movimiento", True),
    "iniciar_ejecucion": Regla(frozenset({"SOLUCION_MISMA_SEDE", "MOVIMIENTO_APROBADO"}), "EN_EJECUCION",
                               AUTORIDAD_O_INFORMES, "Iniciar ejecución"),
    "terminar_ejecucion": Regla(frozenset({"EN_EJECUCION"}), "INFORME_PENDIENTE", AUTORIDAD_O_INFORMES,
                                "Terminar ejecución"),
    "enviar_informe": Regla(frozenset({"INFORME_PENDIENTE"}), "PENDIENTE_VISTO_BUENO", SOLO_INFORMES,
                            "Enviar informe al visto bueno", requisitos=_requisitos_informe),
    "devolver_informe": Regla(frozenset({"PENDIENTE_VISTO_BUENO"}), "INFORME_PENDIENTE", SOLO_AUTORIDAD,
                              "Devolver el informe", True),
    "dar_visto_bueno": Regla(frozenset({"PENDIENTE_VISTO_BUENO"}), "APROBADO", SOLO_AUTORIDAD,
                             "Dar visto bueno final", requisitos=_requisitos_informe),
    "cerrar": Regla(frozenset({"APROBADO"}), "CERRADO", AUTORIDAD_O_INFORMES, "Cerrar caso"),
    "cerrar_sin_tratamiento": Regla(ABIERTOS - {"APROBADO"}, "CERRADO", AUTORIDAD_O_INFORMES,
                                    "Cerrar sin tratamiento", True),
}


# --- Reglas: campos editables -------------------------------------------------

def _texto(maximo: int) -> Callable[[Any], Optional[str]]:
    def validar(valor: Any) -> Optional[str]:
        if valor is None:
            return None
        texto = str(valor).strip()
        if len(texto) > maximo:
            raise CasoError(f"Texto demasiado largo (máximo {maximo} caracteres).")
        return texto or None
    return validar


def _cantidad(valor: Any) -> Optional[int]:
    if valor in (None, ""):
        return None
    try:
        numero = int(str(valor).strip())
    except ValueError:
        raise CasoError("La cantidad debe ser un número entero.") from None
    if not 1 <= numero <= 1_000_000:
        raise CasoError("La cantidad debe estar entre 1 y 1.000.000.")
    return numero


def _sede(valor: Any) -> Optional[str]:
    if valor in (None, ""):
        return None
    sede = str(valor).strip().upper()
    if sede not in SEDES:
        raise CasoError(f"Sede desconocida: debe ser {' o '.join(SEDES)}.")
    return sede


def _prioridad(valor: Any) -> str:
    prioridad = str(valor or "").strip().upper()
    if prioridad not in PRIORIDADES:
        raise CasoError(f"Prioridad desconocida: {', '.join(PRIORIDADES)}.")
    return prioridad


_OT_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ./_\-]{0,39}$")


def _ot(valor: Any) -> Optional[str]:
    if valor in (None, ""):
        return None
    ot = str(valor).strip()
    if not _OT_OK.match(ot):
        raise CasoError("Número de Orden de Trabajo no válido (letras, números, guiones; hasta 40).")
    return ot


def _booleano(valor: Any) -> Optional[int]:
    if valor is None:
        return None
    if isinstance(valor, bool):
        return int(valor)
    raise CasoError("Valor sí/no no válido.")


_ESTADOS_SOLUCION = ABIERTOS - {"PENDIENTE_VISTO_BUENO", "APROBADO"}
_ESTADOS_INFORME = frozenset({"EN_EJECUCION", "INFORME_PENDIENTE"})
_DATOS = frozenset({"REPORTADO", "EN_REVISION", "REQUIERE_INFORMACION", "MOVIMIENTO_RECHAZADO"})


@dataclass(frozen=True)
class Campo:
    quien: str
    estados: frozenset[str]
    validar: Callable[[Any], Any]
    etiqueta: str


CAMPOS: dict[str, Campo] = {
    "codigo": Campo(PARTICIPANTE, _DATOS, _texto(40), "Código"),
    "sku": Campo(PARTICIPANTE, _DATOS, _texto(40), "SKU"),
    "descripcion": Campo(PARTICIPANTE, _DATOS, _texto(300), "Descripción"),
    "cantidad": Campo(PARTICIPANTE, _DATOS, _cantidad, "Cantidad observada"),
    "sede_actual": Campo(PARTICIPANTE, _DATOS, _sede, "Sede actual"),
    "sede_destino": Campo(PARTICIPANTE, _DATOS, _sede, "Sede de destino"),
    "motivo": Campo(PARTICIPANTE, _DATOS, _texto(300), "Motivo"),
    "observacion": Campo(PARTICIPANTE, _DATOS, _texto(2000), "Observación detallada"),
    "prioridad": Campo(SOLO_AUTORIDAD, ABIERTOS, _prioridad, "Prioridad"),
    "responsable": Campo(SOLO_AUTORIDAD, ABIERTOS, _texto(40), "Responsable asignado"),
    "solucion_propuesta": Campo(SOLO_INFORMES, _ESTADOS_SOLUCION, _texto(2000), "Solución propuesta"),
    "solucion_aplicada": Campo(SOLO_INFORMES, _ESTADOS_INFORME, _texto(2000), "Solución aplicada"),
    "ot_numero": Campo(SOLO_INFORMES, _ESTADOS_INFORME, _ot, "Número de Orden de Trabajo"),
    "sin_ot": Campo(SOLO_INFORMES, _ESTADOS_INFORME, _booleano, "Sin Orden de Trabajo"),
}


def acciones_disponibles(actor: Actor, caso: dict) -> list[dict]:
    return [
        {"accion": nombre, "etiqueta": r.etiqueta, "comentario_obligatorio": r.comentario_obligatorio,
         "estado_nuevo": r.hacia}
        for nombre, r in ACCIONES.items()
        if caso["estado"] in r.desde and actor.puede(r.quien)
    ]


def campos_editables(actor: Actor, caso: dict) -> list[str]:
    return [n for n, c in CAMPOS.items() if caso["estado"] in c.estados and actor.puede(c.quien)]


def te_toca(actor: Actor, caso: dict) -> bool:
    """Hay algo que SOLO esta persona (o su autoridad) puede mover ahora. Cerrar sin
    tratamiento no cuenta: se puede en casi todo estado y marcaría todos los casos."""
    if any(ACCIONES[a["accion"]].quien != PARTICIPANTE for a in acciones_disponibles(actor, caso)
           if a["accion"] != "cerrar_sin_tratamiento"):
        return True
    return caso["estado"] == "REQUIERE_INFORMACION" and caso["creado_por"] == actor.username


# --- Consultas de apoyo -------------------------------------------------------

def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fila_a_dict(fila: sqlite3.Row) -> dict:
    caso = dict(fila)
    caso["sin_ot"] = bool(caso["sin_ot"]) if caso["sin_ot"] is not None else None
    caso["estado_texto"] = ESTADOS.get(caso["estado"], caso["estado"])
    origen = caso.pop("observacion_origen_json", None)
    caso["observacion_origen"] = json.loads(origen) if origen else None
    return caso


def _caso(conn: sqlite3.Connection, caso_id: int) -> dict:
    fila = conn.execute("SELECT * FROM casos WHERE id = ?", (caso_id,)).fetchone()
    if fila is None:
        raise CasoNoEncontradoError("El caso no existe.")
    return _fila_a_dict(fila)


def participantes(conn: sqlite3.Connection) -> list[dict]:
    """Personas que pueden participar y ser mencionadas: activas, con rol de
    administración o calidad. Solo nombre, rol y permisos funcionales."""
    filas = conn.execute(
        f"SELECT username, role FROM users WHERE active = 1 AND role IN ({','.join('?' * len(ROLES_PARTICIPANTES))}) "
        "ORDER BY username", ROLES_PARTICIPANTES,
    ).fetchall()
    return [{"username": f["username"], "role": f["role"], "permisos": permisos_service.de_usuario(conn, f["username"])}
            for f in filas]


def _con_permiso(conn: sqlite3.Connection, permiso: str) -> list[str]:
    return [f["username"] for f in conn.execute(
        "SELECT p.username FROM permisos_funcionales p JOIN users u ON u.username = p.username "
        "WHERE p.permiso = ? AND u.active = 1 ORDER BY p.username", (permiso,),
    )]


def _menciones(conn: sqlite3.Connection, texto: Optional[str]) -> list[str]:
    """@USUARIO -> nombre canónico de un participante (sin distinguir
    mayúsculas). Un @algo que no es participante queda como texto."""
    if not texto:
        return []
    por_minuscula = {p["username"].lower(): p["username"] for p in participantes(conn)}
    vistos: list[str] = []
    for token in _MENCION.findall(texto):
        nombre = por_minuscula.get(token.lower())
        if nombre and nombre not in vistos:
            vistos.append(nombre)
    return vistos


def _evento_repetido(conn: sqlite3.Connection, usuario: str, cliente_id: Optional[str]) -> Optional[sqlite3.Row]:
    if not cliente_id:
        return None
    return conn.execute(
        "SELECT * FROM caso_eventos WHERE usuario = ? AND cliente_id = ?", (usuario, cliente_id),
    ).fetchone()


def _validar_cliente_id(cliente_id: Optional[str]) -> Optional[str]:
    if cliente_id is None:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,64}", cliente_id):
        raise CasoError("Identificador de envío no válido.")
    return cliente_id


def _registrar(
    conn: sqlite3.Connection, caso_id: int, tipo: str, usuario: str, *, accion: Optional[str] = None,
    estado_anterior: Optional[str] = None, estado_nuevo: Optional[str] = None, comentario: Optional[str] = None,
    cambios: Optional[dict] = None, menciones: Optional[list[str]] = None, cliente_id: Optional[str] = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO caso_eventos (caso_id, tipo, accion, usuario, creado_at, estado_anterior, estado_nuevo, "
        "comentario, cambios_json, menciones_json, cliente_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (caso_id, tipo, accion, usuario, _ahora(), estado_anterior, estado_nuevo, comentario,
         json.dumps(cambios, ensure_ascii=False) if cambios else None,
         json.dumps(menciones, ensure_ascii=False) if menciones else None, cliente_id),
    )
    return int(cur.lastrowid)


def _guardar(conn: sqlite3.Connection, caso_id: int, version: int, valores: dict) -> None:
    """UPDATE con control de versión: si otro usuario cambió el caso entre
    medio, no se pisa nada (409)."""
    valores = {**valores, "actualizado_at": _ahora()}
    columnas = ", ".join(f"{k} = ?" for k in valores)
    cur = conn.execute(
        f"UPDATE casos SET {columnas}, version = version + 1 WHERE id = ? AND version = ?",
        (*valores.values(), caso_id, version),
    )
    if cur.rowcount == 0:
        raise CasoVersionError("Otra persona cambió este caso hace un momento. Se recargó con lo último: revisa y vuelve a intentar.")


@dataclass
class Avisos:
    """Notificaciones in-app ya escritas en la transacción; los push se
    mandan DESPUÉS de confirmar (`enviar_push`)."""
    push: list[tuple[str, str, str, str]] = field(default_factory=list)

    def avisar(self, conn: sqlite3.Connection, destinatario: str, tipo: str, mensaje: str, caso: dict) -> None:
        enlace = f"/fotos-fuentes/casos/{caso['id']}"
        notification_service.notificar_usuario(
            conn, destinatario, tipo, mensaje, enlace, referencia=f"CASO:{caso['id']}",
        )
        self.push.append((destinatario, f"Caso #{caso['id']} · {caso['modelo']}", mensaje, enlace))

    def enviar_push(self, settings: Settings) -> None:
        for destinatario, titulo, mensaje, enlace in self.push:
            notification_service.push_a_usuario(settings, destinatario, titulo, mensaje, enlace)


def _extracto(texto: Optional[str], largo: int = 120) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= largo else texto[: largo - 1] + "…"


def _avisar_menciones(conn, avisos: Avisos, caso: dict, autor: str, menciones: list[str], texto: Optional[str]) -> None:
    for nombre in menciones:
        if nombre != autor:
            avisos.avisar(conn, nombre, "CASO_MENCION",
                          f"💬 {autor} te mencionó en el caso #{caso['id']} ({caso['modelo']}): «{_extracto(texto)}»", caso)


#: Quién tiene el siguiente paso al llegar a cada estado.
_TE_TOCA = {
    "REPORTADO": (AUTORIDAD, None, "por revisar"),
    "MOVIMIENTO_SOLICITADO": (AUTORIDAD, None, "movimiento por aprobar o rechazar"),
    "REQUIERE_INFORMACION": (None, "creador", "piden información"),
    "SOLUCION_MISMA_SEDE": (INFORMES, None, "solución en la misma sede: por ejecutar"),
    "MOVIMIENTO_APROBADO": (INFORMES, None, "movimiento aprobado: por ejecutar"),
    "MOVIMIENTO_RECHAZADO": (None, "creador", "movimiento rechazado"),
    "INFORME_PENDIENTE": (INFORMES, None, "informe por elaborar"),
    "PENDIENTE_VISTO_BUENO": (AUTORIDAD, None, "informe por dar visto bueno"),
    "APROBADO": (INFORMES, "creador", "visto bueno dado"),
    "CERRADO": (INFORMES, "creador", "caso cerrado"),
}


def _avisar_siguiente(conn, avisos: Avisos, caso: dict, autor: str, ya_avisados: set[str]) -> None:
    permiso, creador, texto = _TE_TOCA.get(caso["estado"], (None, None, ""))
    destinatarios = set(_con_permiso(conn, permiso)) if permiso else set()
    if creador:
        destinatarios.add(caso["creado_por"])
    for nombre in sorted(destinatarios - {autor} - ya_avisados):
        avisos.avisar(conn, nombre, "CASO_SIGUIENTE_PASO",
                      f"📋 Caso #{caso['id']} ({caso['modelo']}): {texto} · {ESTADOS[caso['estado']]} (por {autor})", caso)


def _identidad_zk(settings: Settings, modelo: str) -> tuple[Optional[str], Optional[str]]:
    """SKU y descripción del modelo desde ZK (misma fuente que el catálogo
    del packing). Si ZK no responde, quedan vacíos: nunca se inventan."""
    try:
        from app.services import zk_consulta_service
        from app.utils.normalization import normalize_modelo

        filas = zk_consulta_service.get_consulta_cache(settings).filas_por_codigo_total_zk.get(
            normalize_modelo(modelo.replace("∕", "/")).normalized, [])  # ver foto_fuentes_service._BARRA
    except Exception:  # noqa: BLE001 -- sin ZK el caso se abre igual, sin esos datos
        return None, None
    if not filas:
        return None, None
    sku, nombre = filas[0].valores.get("SKU"), filas[0].valores.get("NOMBRE")
    return (str(sku).strip() if sku is not None else None, str(nombre).strip() if nombre is not None else None)


# --- Operaciones ---------------------------------------------------------------

def crear_desde_observacion(
    settings: Settings, user, prefijo: str, numero: int, modelo: str, *, cliente_id: Optional[str] = None,
) -> tuple[dict, bool, Avisos]:
    """Abre (o devuelve, si ya hay uno abierto) el caso de la observación de
    `modelo` en el packing. Devuelve (caso, creado_ahora, avisos)."""
    cliente_id = _validar_cliente_id(cliente_id)
    modelo = ff._validar_modelo(modelo)
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    obs = ff._leer_observaciones(settings.BIGDATA_DIR / "PACKING" / packing_id / modelo)
    if obs.get("veredicto") != "OBSERVACION":
        raise CasoError("Un caso se abre desde una observación (⚠ Observación) de este modelo en este packing.")
    sku, descripcion = _identidad_zk(settings, modelo)
    detalles = obs.get("detalles") or {}
    observacion = "\n".join(
        [f"- {chip}: {detalles[chip]}" for chip in obs.get("chips", []) if detalles.get(chip)]
        + ([obs["texto"]] if obs.get("texto") else [])
    ) or None
    avisos = Avisos()
    with history_db.session(settings.META_DB_PATH) as conn:
        actor = actor_de(conn, user)
        if not actor.puede(PARTICIPANTE):
            raise CasoPermisoError("No participas en los casos de Fotos de fuentes.")
        existente = conn.execute(
            "SELECT id FROM casos WHERE packing_id = ? AND modelo = ? AND estado != 'CERRADO'", (packing_id, modelo),
        ).fetchone()
        if existente is not None:
            return _caso(conn, existente["id"]), False, avisos
        ahora = _ahora()
        try:
            cur = conn.execute(
                "INSERT INTO casos (packing_id, prefijo, numero, modelo, sku, descripcion, motivo, observacion, "
                "estado, observacion_origen_json, creado_por, creado_at, actualizado_at, responsable) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'REPORTADO', ?, ?, ?, ?, ?)",
                (packing_id, prefijo.strip(), numero, modelo, sku, descripcion,
                 ", ".join(obs.get("chips", [])) or None, observacion, json.dumps(obs, ensure_ascii=False),
                 actor.username, ahora, ahora, (_con_permiso(conn, AUTORIDAD) or [None])[0]),
            )
        except sqlite3.IntegrityError:  # otra persona lo abrió en el mismo instante
            existente = conn.execute(
                "SELECT id FROM casos WHERE packing_id = ? AND modelo = ? AND estado != 'CERRADO'",
                (packing_id, modelo),
            ).fetchone()
            return _caso(conn, existente["id"]), False, avisos
        caso_id = int(cur.lastrowid)
        revisor = obs.get("revisado_por") or "-"
        _registrar(conn, caso_id, "CREADO", actor.username, accion="crear", estado_nuevo="REPORTADO",
                   comentario=f"Abierto desde la observación de {revisor} en {packing_id}.", cliente_id=cliente_id)
        caso = _caso(conn, caso_id)
        _avisar_siguiente(conn, avisos, caso, actor.username, set())
    casos_tiempo_real.avisar_cambio()
    return caso, True, avisos


def caso_abierto_de(settings: Settings, prefijo: str, numero: int, modelo: str) -> Optional[dict]:
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute(
            "SELECT id, estado FROM casos WHERE packing_id = ? AND modelo = ? AND estado != 'CERRADO'",
            (packing_id, ff._validar_modelo(modelo)),
        ).fetchone()
    return {"id": fila["id"], "estado": fila["estado"], "estado_texto": ESTADOS[fila["estado"]]} if fila else None


def casos_abiertos_del_packing(conn: sqlite3.Connection, packing_id: str) -> dict[str, dict]:
    """{modelo: {id, estado, estado_texto}} -- para las tarjetas del visor."""
    return {
        f["modelo"]: {"id": f["id"], "estado": f["estado"], "estado_texto": ESTADOS[f["estado"]]}
        for f in conn.execute(
            "SELECT id, modelo, estado FROM casos WHERE packing_id = ? AND estado != 'CERRADO'", (packing_id,),
        )
    }


def listar(
    settings: Settings, user, *, estado: Optional[str] = None, packing: Optional[str] = None,
    solo_mios: bool = False, incluir_cerrados: bool = False, limite: int = 300,
) -> list[dict]:
    if estado is not None and estado not in ESTADOS:
        raise CasoError("Estado desconocido.")
    condiciones, params = [], []
    if estado:
        condiciones.append("estado = ?")
        params.append(estado)
    elif not incluir_cerrados:
        condiciones.append("estado != 'CERRADO'")
    if packing:
        condiciones.append("packing_id = ?")
        params.append(packing.strip())
    donde = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    with history_db.session(settings.META_DB_PATH) as conn:
        actor = actor_de(conn, user)
        filas = conn.execute(
            f"SELECT * FROM casos {donde} ORDER BY actualizado_at DESC LIMIT ?", (*params, limite),
        ).fetchall()
        casos = []
        for fila in filas:
            caso = _fila_a_dict(fila)
            caso.pop("observacion_origen", None)
            caso["te_toca"] = te_toca(actor, caso)
            if solo_mios and not (caso["te_toca"] or caso["responsable"] == actor.username):
                continue
            casos.append(caso)
    return casos


def detalle(settings: Settings, user, caso_id: int) -> dict:
    with history_db.session(settings.META_DB_PATH) as conn:
        actor = actor_de(conn, user)
        caso = _caso(conn, caso_id)
        eventos = [casos_tiempo_real.evento_publico(f) for f in conn.execute(
            "SELECT * FROM caso_eventos WHERE caso_id = ? ORDER BY id", (caso_id,))]
        evidencias = [dict(f) for f in conn.execute(
            "SELECT id, evento_id, bytes, subido_por, subido_at FROM caso_evidencias WHERE caso_id = ? ORDER BY id",
            (caso_id,))]
        gente = participantes(conn)
    mencionados = sorted({m for e in eventos for m in e["menciones"]})
    return {
        **caso,
        "eventos": eventos,
        "evidencias": evidencias,
        "acciones": acciones_disponibles(actor, caso),
        "campos_editables": campos_editables(actor, caso),
        "te_toca": te_toca(actor, caso),
        "participantes": gente,
        "mencionados": mencionados,
        "ultimo_evento_id": eventos[-1]["id"] if eventos else 0,
    }


def _aplicar_campos(actor: Actor, caso: dict, cambios: dict, *, conn: sqlite3.Connection) -> tuple[dict, dict]:
    """Valida permiso, estado y formato de cada campo. Devuelve (valores para
    el UPDATE, diff {campo: [antes, despues]} solo de lo que cambia)."""
    if not isinstance(cambios, dict):
        raise CasoError("Cambios no válidos.")
    valores, diff = {}, {}
    for nombre, valor in cambios.items():
        regla = CAMPOS.get(nombre)
        if regla is None:
            raise CasoError(f"Campo desconocido: '{nombre}'.")
        if not actor.puede(regla.quien):
            raise CasoPermisoError(f"No puedes cambiar «{regla.etiqueta}» en este caso.")
        if caso["estado"] not in regla.estados:
            raise CasoError(f"«{regla.etiqueta}» no se puede cambiar en el estado «{ESTADOS[caso['estado']]}».")
        nuevo = regla.validar(valor)
        if nombre == "responsable" and nuevo is not None:
            nombres = {p["username"].lower(): p["username"] for p in participantes(conn)}
            if nuevo.lower() not in nombres:
                raise CasoError("El responsable debe ser una persona del equipo.")
            nuevo = nombres[nuevo.lower()]
        valores[nombre] = nuevo
    # Coherencia OT: un número quita "sin OT"; "sin OT" quita el número.
    if valores.get("ot_numero"):
        valores["sin_ot"] = 0
    elif valores.get("sin_ot"):
        valores["ot_numero"] = None
    for nombre, nuevo in valores.items():
        antes = caso.get(nombre)
        antes = int(antes) if nombre == "sin_ot" and antes is not None else antes
        if antes != nuevo:
            diff[nombre] = [antes, nuevo]
    return {k: valores[k] for k in diff}, diff


def editar_datos(
    settings: Settings, user, caso_id: int, *, version: int, cambios: dict, cliente_id: Optional[str] = None,
) -> dict:
    cliente_id = _validar_cliente_id(cliente_id)
    with history_db.session(settings.META_DB_PATH) as conn:
        actor = actor_de(conn, user)
        if _evento_repetido(conn, actor.username, cliente_id):
            return _caso(conn, caso_id)
        caso = _caso(conn, caso_id)
        valores, diff = _aplicar_campos(actor, caso, cambios, conn=conn)
        if not diff:
            return caso
        _guardar(conn, caso_id, version, valores)
        _registrar(conn, caso_id, "DATOS", actor.username, accion="editar_datos", estado_anterior=caso["estado"],
                   estado_nuevo=caso["estado"], cambios=diff, cliente_id=cliente_id)
        caso = _caso(conn, caso_id)
    casos_tiempo_real.avisar_cambio()
    return caso


def ejecutar_accion(
    settings: Settings, user, caso_id: int, accion: str, *, version: int, comentario: Optional[str] = None,
    datos: Optional[dict] = None, cliente_id: Optional[str] = None,
) -> tuple[dict, Avisos]:
    cliente_id = _validar_cliente_id(cliente_id)
    regla = ACCIONES.get(accion)
    if regla is None:
        raise CasoError(f"Acción desconocida: '{accion}'.")
    comentario = _texto(_MAX_COMENTARIO)(comentario)
    if regla.comentario_obligatorio and not comentario:
        raise CasoError(f"«{regla.etiqueta}» necesita un comentario o motivo.")
    avisos = Avisos()
    with history_db.session(settings.META_DB_PATH) as conn:
        actor = actor_de(conn, user)
        if _evento_repetido(conn, actor.username, cliente_id):
            return _caso(conn, caso_id), avisos
        caso = _caso(conn, caso_id)
        if not actor.puede(regla.quien):
            raise CasoPermisoError(f"«{regla.etiqueta}» no te corresponde en este caso.")
        if caso["estado"] not in regla.desde:
            raise CasoError(f"«{regla.etiqueta}» no se puede hacer con el caso en «{ESTADOS[caso['estado']]}».")
        valores, diff = _aplicar_campos(actor, caso, datos or {}, conn=conn)
        propuesto = {**caso, **{k: (bool(v) if k == "sin_ot" and v is not None else v) for k, v in valores.items()}}
        if regla.requisitos and (falta := regla.requisitos(propuesto)):
            raise CasoError(falta)
        valores["estado"] = regla.hacia
        if accion == "dar_visto_bueno":
            valores["visto_bueno_por"], valores["visto_bueno_at"] = actor.username, _ahora()
        if regla.hacia == "CERRADO":
            valores["cerrado_por"], valores["cerrado_at"] = actor.username, _ahora()
        _guardar(conn, caso_id, version, valores)
        menciones = _menciones(conn, comentario)
        _registrar(conn, caso_id, "DECISION", actor.username, accion=accion, estado_anterior=caso["estado"],
                   estado_nuevo=regla.hacia, comentario=comentario, cambios=diff or None, menciones=menciones,
                   cliente_id=cliente_id)
        caso = _caso(conn, caso_id)
        _avisar_menciones(conn, avisos, caso, actor.username, menciones, comentario)
        _avisar_siguiente(conn, avisos, caso, actor.username, set(menciones))
    casos_tiempo_real.avisar_cambio()
    return caso, avisos


def comentar(settings: Settings, user, caso_id: int, texto: str, *, cliente_id: Optional[str] = None) -> tuple[dict, Avisos]:
    cliente_id = _validar_cliente_id(cliente_id)
    texto = _texto(_MAX_COMENTARIO)(texto)
    if not texto:
        raise CasoError("El comentario está vacío.")
    avisos = Avisos()
    with history_db.session(settings.META_DB_PATH) as conn:
        actor = actor_de(conn, user)
        repetido = _evento_repetido(conn, actor.username, cliente_id)
        if repetido is not None:
            return casos_tiempo_real.evento_publico(repetido), avisos
        caso = _caso(conn, caso_id)
        if not actor.puede(PARTICIPANTE):
            raise CasoPermisoError("No participas en los casos de Fotos de fuentes.")
        if caso["estado"] == "CERRADO":
            raise CasoError("El caso está cerrado: ya no recibe comentarios.")
        menciones = _menciones(conn, texto)
        evento_id = _registrar(conn, caso_id, "COMENTARIO", actor.username, accion="comentar", comentario=texto,
                               menciones=menciones, cliente_id=cliente_id)
        conn.execute("UPDATE casos SET actualizado_at = ? WHERE id = ?", (_ahora(), caso_id))
        _avisar_menciones(conn, avisos, caso, actor.username, menciones, texto)
        evento = casos_tiempo_real.evento_publico(
            conn.execute("SELECT * FROM caso_eventos WHERE id = ?", (evento_id,)).fetchone())
    casos_tiempo_real.avisar_cambio()
    return evento, avisos


def _carpeta_evidencias(settings: Settings, caso_id: int) -> Path:
    return settings.BIGDATA_DIR / "CASOS" / str(int(caso_id))


def agregar_evidencia(
    settings: Settings, user, caso_id: int, datos: bytes, *, cliente_id: Optional[str] = None,
) -> dict:
    """Valida que sea una imagen de verdad (Pillow), la orienta, la reduce a
    2000 px y la recodifica a JPEG (quita metadatos), con el mismo
    `_normalizar` de las fotos de fuentes. El nombre lo genera el servidor."""
    cliente_id = _validar_cliente_id(cliente_id)
    if not datos:
        raise CasoError("La foto llegó vacía.")
    jpeg = ff._normalizar(datos)  # FotoFuenteError (400) si no es una imagen
    carpeta = _carpeta_evidencias(settings, caso_id)
    archivo = f"{uuid.uuid4().hex}.jpg"
    escrito = False
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            actor = actor_de(conn, user)
            if _evento_repetido(conn, actor.username, cliente_id):
                fila = conn.execute(
                    "SELECT v.id FROM caso_evidencias v JOIN caso_eventos e ON e.id = v.evento_id "
                    "WHERE e.usuario = ? AND e.cliente_id = ?", (actor.username, cliente_id)).fetchone()
                return {"id": fila["id"] if fila else None, "repetida": True}
            caso = _caso(conn, caso_id)
            if not actor.puede(PARTICIPANTE):
                raise CasoPermisoError("No participas en los casos de Fotos de fuentes.")
            if caso["estado"] == "CERRADO":
                raise CasoError("El caso está cerrado: ya no recibe evidencias.")
            carpeta.mkdir(parents=True, exist_ok=True)
            ff._reemplazar(carpeta / archivo, jpeg)
            escrito = True
            evento_id = _registrar(conn, caso_id, "EVIDENCIA", actor.username, accion="agregar_evidencia",
                                   cliente_id=cliente_id)
            cur = conn.execute(
                "INSERT INTO caso_evidencias (caso_id, evento_id, archivo, bytes, sha256, subido_por, subido_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (caso_id, evento_id, archivo, len(jpeg), hashlib.sha256(jpeg).hexdigest(), actor.username, _ahora()),
            )
            conn.execute("UPDATE casos SET actualizado_at = ? WHERE id = ?", (_ahora(), caso_id))
            evidencia_id = int(cur.lastrowid)
    except Exception:
        if escrito:
            (carpeta / archivo).unlink(missing_ok=True)
        raise
    casos_tiempo_real.avisar_cambio()
    return {"id": evidencia_id, "repetida": False}


def ruta_evidencia(settings: Settings, caso_id: int, evidencia_id: int) -> Path:
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute(
            "SELECT archivo FROM caso_evidencias WHERE id = ? AND caso_id = ?", (evidencia_id, caso_id),
        ).fetchone()
    if fila is None:
        raise CasoNoEncontradoError("La evidencia no existe.")
    ruta = (_carpeta_evidencias(settings, caso_id) / fila["archivo"]).resolve()
    if settings.BIGDATA_DIR.resolve() not in ruta.parents or not ruta.is_file():
        raise CasoNoEncontradoError("La evidencia no está disponible.")
    return ruta
