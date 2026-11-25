"""Casos de Fotos de fuentes (Fase 4, 2026-10-06; docs/CASOS_FOTOS_FUENTES.md).

Todo sobre una base auxiliar y un BIGDATA en tmp_path. Equipo real del
encargo: EVENTURA (AUTORIDAD_CASOS), JSERNA (INFORMES_OT), MLUIS y QJOSEPH
(calidad), JOLARTE (administrador: colaborador, sin autoridad final).
"""
from __future__ import annotations

import asyncio
import io
import json
import threading

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import auth_service, casos_service, casos_tiempo_real, history_db, notification_service
from app.services import permisos_service
from app.services.casos_service import CasoError, CasoPermisoError, CasoVersionError
from app.services.foto_fuentes_service import FotoFuenteError

EQUIPO = {
    "EVENTURA": ("CONTROL_CALIDAD", ["AUTORIDAD_CASOS"]),
    "JSERNA": ("CONTROL_CALIDAD", ["INFORMES_OT"]),
    "MLUIS": ("CONTROL_CALIDAD", []),
    "QJOSEPH": ("CONTROL_CALIDAD", []),
    "JOLARTE": ("ADMINISTRADOR", []),
}
PACKING = ("P2026", 88)


def u(nombre: str) -> dict:
    return {"username": nombre, "role": EQUIPO[nombre][0]}


def _observacion(settings: Settings, modelo: str, veredicto: str = "OBSERVACION") -> None:
    carpeta = settings.BIGDATA_DIR / "PACKING" / "P2026-88" / modelo
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "observaciones.json").write_text(json.dumps({
        "chips": ["Caja Rota (CCA)"] if veredicto == "OBSERVACION" else [],
        "texto": "Llegaron 3 cajas golpeadas" if veredicto == "OBSERVACION" else "",
        "detalles": {"Caja Rota (CCA)": "esquina aplastada"} if veredicto == "OBSERVACION" else {},
        "veredicto": veredicto, "revisado_por": "MLUIS", "revisado_at": "2026-10-06T12:00:00+00:00",
    }), encoding="utf-8")


@pytest.fixture
def s(tmp_path) -> Settings:
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
                        BIGDATA_DIR=tmp_path / "bigdata", SESSION_SECRET="pytest", AUTH_ENABLED=True)
    with history_db.session(settings.META_DB_PATH) as conn:
        for nombre, (rol, permisos) in EQUIPO.items():
            auth_service.create_user(conn, username=nombre, password="Clave-Larga-1", role=rol)
            for permiso in permisos:
                permisos_service.otorgar(conn, nombre, permiso, por="pytest")
    _observacion(settings, "M00001")
    return settings


def _crear(s, quien="MLUIS", modelo="M00001"):
    caso, creado, _ = casos_service.crear_desde_observacion(s, u(quien), *PACKING, modelo)
    return caso


def _accion(s, quien, caso, accion, comentario=None, datos=None, cliente_id=None):
    nuevo, _ = casos_service.ejecutar_accion(
        s, u(quien), caso["id"], accion, version=caso["version"], comentario=comentario, datos=datos,
        cliente_id=cliente_id,
    )
    return nuevo


def _eventos(s, caso_id):
    return casos_service.detalle(s, u("MLUIS"), caso_id)["eventos"]


def _notificaciones(s, usuario):
    with history_db.session(s.META_DB_PATH) as conn:
        return [dict(f) for f in notification_service.listar(conn, usuario=usuario, rol=EQUIPO[usuario][0])]


MOVIMIENTO_ATE_A_CANGALLO = {"codigo": "M00001", "sku": "S000001", "cantidad": 3, "sede_actual": "ATE CENTRAL",
                             "sede_destino": "CANGALLO", "motivo": "Reponer stock dañado"}


# --- creación -------------------------------------------------------------------

def test_se_crea_desde_la_observacion_con_sus_datos(s):
    caso = _crear(s)
    assert caso["estado"] == "REPORTADO" and caso["creado_por"] == "MLUIS"
    assert caso["packing_id"] == "P2026-88" and caso["modelo"] == "M00001"
    assert caso["motivo"] == "Caja Rota (CCA)"
    assert "esquina aplastada" in caso["observacion"] and "3 cajas golpeadas" in caso["observacion"]
    assert caso["responsable"] == "EVENTURA"  # la autoridad, por defecto
    assert caso["observacion_origen"]["revisado_por"] == "MLUIS"
    (evento,) = _eventos(s, caso["id"])
    assert evento["tipo"] == "CREADO" and evento["usuario"] == "MLUIS" and evento["estado_nuevo"] == "REPORTADO"
    # EVENTURA recibe "te toca"; quien lo creó, no.
    (aviso,) = _notificaciones(s, "EVENTURA")
    assert aviso["enlace"] == f"/fotos-fuentes/casos/{caso['id']}" and "por revisar" in aviso["mensaje"]
    assert _notificaciones(s, "MLUIS") == []


@pytest.mark.parametrize("veredicto", ["CONFORME", None])
def test_solo_se_abre_desde_una_observacion(s, veredicto):
    if veredicto:
        _observacion(s, "M00002", veredicto)
    with pytest.raises(CasoError, match="observación"):
        _crear(s, modelo="M00002")


def test_no_se_duplica_ni_con_dos_personas_a_la_vez(s):
    resultados = []

    def abrir(quien):
        resultados.append(casos_service.crear_desde_observacion(s, u(quien), *PACKING, "M00001"))

    hilos = [threading.Thread(target=abrir, args=(n,)) for n in ("MLUIS", "QJOSEPH", "JSERNA", "JOLARTE")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert len({r[0]["id"] for r in resultados}) == 1
    assert sum(1 for r in resultados if r[1]) == 1
    with history_db.session(s.META_DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM casos").fetchone()[0] == 1


# --- flujos completos -------------------------------------------------------------

def test_movimiento_de_ate_central_a_cangallo_con_ot_hasta_el_cierre(s):
    caso = _crear(s, "QJOSEPH")
    caso = _accion(s, "EVENTURA", caso, "tomar_revision")
    caso = _accion(s, "MLUIS", caso, "solicitar_movimiento", datos=MOVIMIENTO_ATE_A_CANGALLO)
    assert caso["estado"] == "MOVIMIENTO_SOLICITADO" and caso["sede_destino"] == "CANGALLO" and caso["cantidad"] == 3
    caso = _accion(s, "EVENTURA", caso, "aprobar_movimiento", comentario="Ok, enviar hoy")
    caso = _accion(s, "JSERNA", caso, "iniciar_ejecucion")
    caso = _accion(s, "JSERNA", caso, "terminar_ejecucion")
    assert caso["estado"] == "INFORME_PENDIENTE"
    caso = _accion(s, "JSERNA", caso, "enviar_informe", datos={
        "solucion_aplicada": "Se trasladaron 3 unidades", "ot_numero": "OT-2026-1234"})
    assert caso["estado"] == "PENDIENTE_VISTO_BUENO" and caso["ot_numero"] == "OT-2026-1234" and caso["sin_ot"] is False
    caso = _accion(s, "EVENTURA", caso, "devolver_informe", comentario="Falta indicar la guía de remisión")
    assert caso["estado"] == "INFORME_PENDIENTE"
    caso = _accion(s, "JSERNA", caso, "enviar_informe", datos={"solucion_aplicada": "Se trasladaron 3 unidades, guía 001-55"})
    caso = _accion(s, "EVENTURA", caso, "dar_visto_bueno")
    assert caso["estado"] == "APROBADO" and caso["visto_bueno_por"] == "EVENTURA" and caso["visto_bueno_at"]
    caso = _accion(s, "EVENTURA", caso, "cerrar")
    assert caso["estado"] == "CERRADO" and caso["cerrado_por"] == "EVENTURA" and caso["cerrado_at"]

    # Auditoría: cada decisión con usuario, estados antes/después, comentario y datos cambiados.
    decisiones = [e for e in _eventos(s, caso["id"]) if e["tipo"] == "DECISION"]
    assert [(e["usuario"], e["accion"], e["estado_anterior"], e["estado_nuevo"]) for e in decisiones] == [
        ("EVENTURA", "tomar_revision", "REPORTADO", "EN_REVISION"),
        ("MLUIS", "solicitar_movimiento", "EN_REVISION", "MOVIMIENTO_SOLICITADO"),
        ("EVENTURA", "aprobar_movimiento", "MOVIMIENTO_SOLICITADO", "MOVIMIENTO_APROBADO"),
        ("JSERNA", "iniciar_ejecucion", "MOVIMIENTO_APROBADO", "EN_EJECUCION"),
        ("JSERNA", "terminar_ejecucion", "EN_EJECUCION", "INFORME_PENDIENTE"),
        ("JSERNA", "enviar_informe", "INFORME_PENDIENTE", "PENDIENTE_VISTO_BUENO"),
        ("EVENTURA", "devolver_informe", "PENDIENTE_VISTO_BUENO", "INFORME_PENDIENTE"),
        ("JSERNA", "enviar_informe", "INFORME_PENDIENTE", "PENDIENTE_VISTO_BUENO"),
        ("EVENTURA", "dar_visto_bueno", "PENDIENTE_VISTO_BUENO", "APROBADO"),
        ("EVENTURA", "cerrar", "APROBADO", "CERRADO"),
    ]
    solicitud = decisiones[1]
    assert solicitud["cambios"]["sede_destino"] == [None, "CANGALLO"] and solicitud["cambios"]["cantidad"] == [None, 3]
    assert decisiones[6]["comentario"] == "Falta indicar la guía de remisión"
    assert all(e["creado_at"] for e in decisiones)


def test_movimiento_de_cangallo_a_ate_rechazado_y_solucion_en_la_misma_sede_sin_ot(s):
    caso = _crear(s)
    caso = _accion(s, "QJOSEPH", caso, "solicitar_movimiento", datos={
        **MOVIMIENTO_ATE_A_CANGALLO, "sede_actual": "CANGALLO", "sede_destino": "ATE CENTRAL"})
    assert caso["sede_actual"] == "CANGALLO" and caso["sede_destino"] == "ATE CENTRAL"
    caso = _accion(s, "EVENTURA", caso, "rechazar_movimiento", comentario="Se resuelve acá, no hace falta mover")
    assert caso["estado"] == "MOVIMIENTO_RECHAZADO"
    caso = _accion(s, "EVENTURA", caso, "decidir_misma_sede")
    assert caso["estado"] == "SOLUCION_MISMA_SEDE"
    caso = _accion(s, "EVENTURA", caso, "iniciar_ejecucion")
    caso = _accion(s, "JSERNA", caso, "terminar_ejecucion")
    caso = _accion(s, "JSERNA", caso, "enviar_informe", datos={"solucion_aplicada": "Cambio de caja", "sin_ot": True})
    assert caso["sin_ot"] is True and caso["ot_numero"] is None
    caso = _accion(s, "EVENTURA", caso, "dar_visto_bueno")
    caso = _accion(s, "EVENTURA", caso, "cerrar")
    assert caso["estado"] == "CERRADO"


def test_pedir_informacion_y_responderla(s):
    caso = _crear(s, "QJOSEPH")
    caso = _accion(s, "EVENTURA", caso, "pedir_informacion", comentario="@QJOSEPH ¿cuántas cajas exactamente?")
    assert caso["estado"] == "REQUIERE_INFORMACION"
    caso = _accion(s, "QJOSEPH", caso, "responder_informacion", comentario="Son 3 de 10", datos={"cantidad": 3})
    assert caso["estado"] == "EN_REVISION" and caso["cantidad"] == 3


# --- validaciones ---------------------------------------------------------------------

@pytest.mark.parametrize("datos,mensaje", [
    ({**MOVIMIENTO_ATE_A_CANGALLO, "sede_destino": "ATE CENTRAL"}, "distinta"),
    ({k: v for k, v in MOVIMIENTO_ATE_A_CANGALLO.items() if k != "cantidad"}, "cantidad"),
    ({**MOVIMIENTO_ATE_A_CANGALLO, "sede_destino": "LIMA"}, "Sede desconocida"),
    ({**MOVIMIENTO_ATE_A_CANGALLO, "cantidad": 0}, "entre 1"),
])
def test_un_movimiento_incompleto_o_raro_se_rechaza(s, datos, mensaje):
    caso = _crear(s)
    with pytest.raises(CasoError, match=mensaje):
        _accion(s, "MLUIS", caso, "solicitar_movimiento", datos=datos)
    assert casos_service.detalle(s, u("MLUIS"), caso["id"])["estado"] == "REPORTADO"  # nada a medias


@pytest.mark.parametrize("accion,estado", [
    ("rechazar_movimiento", "MOVIMIENTO_SOLICITADO"), ("pedir_informacion", "EN_REVISION"),
    ("devolver_informe", "PENDIENTE_VISTO_BUENO"), ("cerrar_sin_tratamiento", "EN_REVISION"),
])
def test_las_decisiones_negativas_exigen_motivo(s, accion, estado):
    caso = _poner_en(s, estado)
    with pytest.raises(CasoError, match="comentario"):
        _accion(s, "EVENTURA", caso, accion)


def test_el_informe_exige_solucion_y_ot_o_sin_ot(s):
    caso = _poner_en(s, "INFORME_PENDIENTE")
    with history_db.session(s.META_DB_PATH) as conn:
        conn.execute("UPDATE casos SET solucion_aplicada = NULL, sin_ot = NULL WHERE id = ?", (caso["id"],))
    caso = casos_service.detalle(s, u("JSERNA"), caso["id"])
    with pytest.raises(CasoError, match="solución aplicada"):
        _accion(s, "JSERNA", caso, "enviar_informe")
    with pytest.raises(CasoError, match="Orden de Trabajo"):
        _accion(s, "JSERNA", caso, "enviar_informe", datos={"solucion_aplicada": "x"})
    with pytest.raises(CasoError, match="Orden de Trabajo no válido"):
        _accion(s, "JSERNA", caso, "enviar_informe", datos={"solucion_aplicada": "x", "ot_numero": "<script>"})


def test_una_edicion_con_version_vieja_no_pisa_la_de_otro(s):
    caso = _crear(s)
    casos_service.editar_datos(s, u("MLUIS"), caso["id"], version=caso["version"], cambios={"cantidad": 2})
    with pytest.raises(CasoVersionError):
        casos_service.editar_datos(s, u("QJOSEPH"), caso["id"], version=caso["version"], cambios={"cantidad": 5})
    assert casos_service.detalle(s, u("MLUIS"), caso["id"])["cantidad"] == 2


def test_los_datos_del_movimiento_se_congelan_al_aprobarlo(s):
    caso = _poner_en(s, "MOVIMIENTO_APROBADO")
    with pytest.raises(CasoError, match="no se puede cambiar"):
        casos_service.editar_datos(s, u("EVENTURA"), caso["id"], version=caso["version"], cambios={"cantidad": 99})


def test_un_caso_cerrado_no_recibe_nada(s):
    caso = _poner_en(s, "CERRADO")
    with pytest.raises(CasoError, match="cerrado"):
        casos_service.comentar(s, u("MLUIS"), caso["id"], "hola")
    with pytest.raises(CasoError, match="cerrado"):
        casos_service.agregar_evidencia(s, u("MLUIS"), caso["id"], _jpeg())
    with pytest.raises(CasoError):
        casos_service.editar_datos(s, u("EVENTURA"), caso["id"], version=caso["version"], cambios={"prioridad": "ALTA"})
    # ...y se puede abrir uno nuevo para la misma observación.
    assert _crear(s)["id"] != caso["id"]


# --- matriz de permisos por persona -----------------------------------------------

_DATOS_LISTOS = {**MOVIMIENTO_ATE_A_CANGALLO, "solucion_aplicada": "Hecho", "sin_ot": 1}


def _poner_en(s, estado: str) -> dict:
    """Arma un caso directamente en `estado` con todos los datos completos
    (preparación de la prueba, no un camino del sistema)."""
    caso = _crear(s)
    with history_db.session(s.META_DB_PATH) as conn:
        conn.execute(
            "UPDATE casos SET estado = ?, codigo = ?, sku = ?, cantidad = ?, sede_actual = ?, sede_destino = ?, "
            "motivo = ?, solucion_aplicada = ?, sin_ot = ? WHERE id = ?",
            (estado, *[_DATOS_LISTOS[k] for k in ("codigo", "sku", "cantidad", "sede_actual", "sede_destino",
                                                    "motivo", "solucion_aplicada", "sin_ot")], caso["id"]),
        )
    return casos_service.detalle(s, u("MLUIS"), caso["id"])


_QUIEN = {
    "PARTICIPANTE": set(EQUIPO),
    "AUTORIDAD": {"EVENTURA"},
    "INFORMES": {"JSERNA"},
    "AUTORIDAD_O_INFORMES": {"EVENTURA", "JSERNA"},
}
_MATRIZ = [
    (accion, sorted(regla.desde)[0], persona, persona in _QUIEN[regla.quien])
    for accion, regla in casos_service.ACCIONES.items() for persona in EQUIPO
]


@pytest.mark.parametrize("accion,estado,persona,permitido", _MATRIZ,
                         ids=[f"{a}-{p}-{'si' if ok else 'no'}" for a, _, p, ok in _MATRIZ])
def test_matriz_de_quien_decide_que(s, accion, estado, persona, permitido):
    caso = _poner_en(s, estado)
    comentario = "motivo de prueba"
    if permitido:
        assert _accion(s, persona, caso, accion, comentario=comentario)["estado"] == casos_service.ACCIONES[accion].hacia
    else:
        with pytest.raises(CasoPermisoError):
            _accion(s, persona, caso, accion, comentario=comentario)


def test_jserna_cierra_casos_y_te_toca_no_cuenta_el_cierre_sin_tratamiento(s):
    caso = _poner_en(s, "REPORTADO")
    assert _accion(s, "JSERNA", caso, "cerrar_sin_tratamiento", comentario="No procede")["cerrado_por"] == "JSERNA"
    caso = _poner_en(s, "INFORME_PENDIENTE")  # le toca a JSERNA (el informe), no a EVENTURA
    assert casos_service.detalle(s, u("JSERNA"), caso["id"])["te_toca"] is True
    assert casos_service.detalle(s, u("EVENTURA"), caso["id"])["te_toca"] is False


def test_jolarte_colabora_pero_no_tiene_la_decision_final(s):
    caso = _poner_en(s, "PENDIENTE_VISTO_BUENO")
    detalle = casos_service.detalle(s, u("JOLARTE"), caso["id"])
    assert detalle["acciones"] == []
    casos_service.comentar(s, u("JOLARTE"), caso["id"], "Revisé el contenedor, coincide")


@pytest.mark.parametrize("persona,campo,permitido", [
    ("MLUIS", "cantidad", True), ("QJOSEPH", "codigo", True), ("JOLARTE", "observacion", True),
    ("MLUIS", "prioridad", False), ("JSERNA", "responsable", False), ("EVENTURA", "prioridad", True),
    ("MLUIS", "solucion_propuesta", False), ("EVENTURA", "solucion_propuesta", False),
    ("JSERNA", "solucion_propuesta", True),
])
def test_quien_cambia_cada_dato(s, persona, campo, permitido):
    caso = _crear(s)
    valor = {"cantidad": 4, "codigo": "C-1", "observacion": "x", "prioridad": "ALTA", "responsable": "MLUIS",
             "solucion_propuesta": "Cambiar la caja"}[campo]
    if permitido:
        nuevo = casos_service.editar_datos(s, u(persona), caso["id"], version=caso["version"], cambios={campo: valor})
        assert nuevo[campo] == valor
        (cambio,) = [e for e in _eventos(s, caso["id"]) if e["tipo"] == "DATOS"]
        assert cambio["usuario"] == persona and cambio["cambios"][campo][1] == valor
    else:
        with pytest.raises(CasoPermisoError):
            casos_service.editar_datos(s, u(persona), caso["id"], version=caso["version"], cambios={campo: valor})


# --- comentarios, menciones y notificaciones --------------------------------------

def test_mencion_notifica_a_quien_se_menciona_con_autor_y_comentario(s):
    caso = _crear(s)
    casos_service.comentar(s, u("QJOSEPH"), caso["id"], "@jserna @mluis @QJOSEPH @nadie mira la caja 3")
    for nombre in ("JSERNA", "MLUIS"):
        (aviso,) = _notificaciones(s, nombre)
        assert "QJOSEPH te mencionó" in aviso["mensaje"] and "mira la caja 3" in aviso["mensaje"]
        assert aviso["enlace"] == f"/fotos-fuentes/casos/{caso['id']}"
    assert _notificaciones(s, "QJOSEPH") == []  # nunca a uno mismo
    evento = [e for e in _eventos(s, caso["id"]) if e["tipo"] == "COMENTARIO"][0]
    assert evento["menciones"] == ["JSERNA", "MLUIS", "QJOSEPH"]


def test_menciones_seguidas_no_apilan_avisos_sin_leer(s):
    caso = _crear(s)
    for i in range(5):
        casos_service.comentar(s, u("QJOSEPH"), caso["id"], f"@MLUIS mensaje {i}")
    (aviso,) = _notificaciones(s, "MLUIS")
    assert "mensaje 4" in aviso["mensaje"]
    with history_db.session(s.META_DB_PATH) as conn:
        notification_service.marcar_leida(conn, aviso["id"], usuario="MLUIS", rol="CONTROL_CALIDAD")
    casos_service.comentar(s, u("QJOSEPH"), caso["id"], "@MLUIS otra cosa")
    assert len(_notificaciones(s, "MLUIS")) == 2  # la leída queda; la nueva es aparte


def test_un_reintento_con_el_mismo_cliente_id_no_duplica(s):
    caso = _crear(s)
    a, _ = casos_service.comentar(s, u("MLUIS"), caso["id"], "hola", cliente_id="envio-0001")
    b, _ = casos_service.comentar(s, u("MLUIS"), caso["id"], "hola", cliente_id="envio-0001")
    assert a["id"] == b["id"]
    assert len([e for e in _eventos(s, caso["id"]) if e["tipo"] == "COMENTARIO"]) == 1
    caso = casos_service.detalle(s, u("MLUIS"), caso["id"])
    _accion(s, "EVENTURA", caso, "tomar_revision", cliente_id="decision-001")
    assert _accion(s, "EVENTURA", caso, "tomar_revision", cliente_id="decision-001")["estado"] == "EN_REVISION"


def test_la_campana_de_calidad_solo_ve_lo_suyo_y_la_del_admin_tambien_lo_global(s):
    caso = _crear(s)
    casos_service.comentar(s, u("QJOSEPH"), caso["id"], "@JOLARTE ojo")
    with history_db.session(s.META_DB_PATH) as conn:
        notification_service.crear(conn, "RECONCILIACION_PENDIENTE", "global de administración")
    assert [n["mensaje"] for n in _notificaciones(s, "EVENTURA")] != []
    assert all("global" not in n["mensaje"] for n in _notificaciones(s, "EVENTURA"))
    mensajes_admin = [n["mensaje"] for n in _notificaciones(s, "JOLARTE")]
    assert any("global" in m for m in mensajes_admin) and any("te mencionó" in m for m in mensajes_admin)
    # Nadie marca ni borra lo de otro.
    (ajena,) = _notificaciones(s, "EVENTURA")
    with history_db.session(s.META_DB_PATH) as conn:
        notification_service.marcar_leida(conn, ajena["id"], usuario="MLUIS", rol="CONTROL_CALIDAD")
        notification_service.descartar(conn, ajena["id"], usuario="MLUIS", rol="CONTROL_CALIDAD")
    assert _notificaciones(s, "EVENTURA")[0]["leido_at"] is None


# --- evidencias -----------------------------------------------------------------------

def _jpeg(tamano=(800, 600)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", tamano, (200, 50, 50)).save(buf, "JPEG")
    return buf.getvalue()


def test_evidencia_valida_se_guarda_con_nombre_del_servidor(s):
    caso = _crear(s)
    r = casos_service.agregar_evidencia(s, u("QJOSEPH"), caso["id"], _jpeg((4000, 3000)), cliente_id="foto-000001")
    ruta = casos_service.ruta_evidencia(s, caso["id"], r["id"])
    assert ruta.parent == (s.BIGDATA_DIR / "CASOS" / str(caso["id"])).resolve()
    assert max(Image.open(ruta).size) == 2000  # reducida como toda foto de fuentes
    assert casos_service.agregar_evidencia(s, u("QJOSEPH"), caso["id"], _jpeg(), cliente_id="foto-000001")["repetida"]
    detalle = casos_service.detalle(s, u("MLUIS"), caso["id"])
    assert len(detalle["evidencias"]) == 1 and "archivo" not in detalle["evidencias"][0]
    assert str(s.BIGDATA_DIR) not in json.dumps(detalle, default=str)


@pytest.mark.parametrize("contenido", [b"no soy una imagen", b"%PDF-1.4 ...", b"<svg onload=alert(1)>"])
def test_lo_que_no_es_una_foto_se_rechaza(s, contenido):
    caso = _crear(s)
    with pytest.raises(FotoFuenteError):
        casos_service.agregar_evidencia(s, u("MLUIS"), caso["id"], contenido)
    assert not (s.BIGDATA_DIR / "CASOS" / str(caso["id"])).exists() or not any(
        (s.BIGDATA_DIR / "CASOS" / str(caso["id"])).iterdir())


# --- tiempo real ------------------------------------------------------------------------

def _leer_stream(s, *, caso_id=None, desde=None, segundos=1.5, durante=None) -> list[str]:
    async def correr():
        mensajes = []
        async for m in casos_tiempo_real.stream(s.META_DB_PATH, caso_id=caso_id, desde=desde, duracion_maxima=segundos):
            mensajes.append(m)
            if durante and len(mensajes) == 1:
                await asyncio.to_thread(durante)
        return mensajes
    return asyncio.run(correr())


def _ids(mensajes):
    return [int(m.split("\n")[0][4:]) for m in mensajes if m.startswith("id: ")]


def test_el_stream_entrega_cada_evento_una_vez_y_retoma_sin_duplicar(s):
    caso = _crear(s)
    casos_service.comentar(s, u("MLUIS"), caso["id"], "uno")
    primeros = _leer_stream(s, caso_id=caso["id"], desde=0)
    assert primeros[0] == "retry: 3000\n\n"
    ids = _ids(primeros)
    assert len(ids) == 2 and ids == sorted(ids)

    # Se "corta la red": mientras tanto pasan dos cosas; al reconectar con el
    # último id recibido (Last-Event-ID) llegan esas dos, una sola vez.
    casos_service.comentar(s, u("QJOSEPH"), caso["id"], "dos")
    casos_service.comentar(s, u("JSERNA"), caso["id"], "tres")
    retomado = _ids(_leer_stream(s, caso_id=caso["id"], desde=ids[-1]))
    assert len(retomado) == 2 and not set(retomado) & set(ids)


def test_el_stream_empuja_lo_nuevo_mientras_esta_abierto(s):
    caso = _crear(s)
    mensajes = _leer_stream(s, caso_id=caso["id"], segundos=2.5,
                            durante=lambda: casos_service.comentar(s, u("EVENTURA"), caso["id"], "en vivo"))
    datos = [json.loads(m.split("data: ", 1)[1]) for m in mensajes if m.startswith("id: ")]
    assert [d["comentario"] for d in datos] == ["en vivo"]


def test_presencia_de_quien_esta_escribiendo(s):
    caso = _crear(s)
    casos_tiempo_real.marcar_presencia(caso["id"], "MLUIS", True)
    try:
        mensajes = _leer_stream(s, caso_id=caso["id"], segundos=1)
        presencia = [m for m in mensajes if m.startswith("event: presencia")]
        assert presencia and json.loads(presencia[0].split("data: ", 1)[1])["usuarios"] == ["MLUIS"]
    finally:
        casos_tiempo_real.marcar_presencia(caso["id"], "MLUIS", False)


# --- API ----------------------------------------------------------------------------------

@pytest.fixture
def api(s, monkeypatch):
    """Cliente con la identidad que se pida (usuario simulado) sobre la base aislada."""
    monkeypatch.setattr(casos_tiempo_real, "DURACION_MAXIMA", 0.5)
    previos = dict(fastapi_app.dependency_overrides)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    quien = {"nombre": "MLUIS"}
    fastapi_app.dependency_overrides[get_current_user] = lambda: u(quien["nombre"])
    client = TestClient(fastapi_app, base_url="http://127.0.0.1")

    def como(nombre):
        quien["nombre"] = nombre
        return client
    yield como
    fastapi_app.dependency_overrides.clear()
    fastapi_app.dependency_overrides.update(previos)


def test_api_flujo_basico_y_403_del_servidor(api):
    r = api("MLUIS").post("/api/casos", json={"prefijo": "P2026", "numero": 88, "modelo": "M00001"})
    assert r.status_code == 200 and r.json()["data"]["creado"] is True
    caso = r.json()["data"]["caso"]
    detalle = api("MLUIS").get(f"/api/casos/{caso['id']}").json()["data"]
    assert [a["accion"] for a in detalle["acciones"]] == ["solicitar_movimiento"]
    # La interfaz no muestra el botón, pero el servidor igual lo rechaza.
    r = api("MLUIS").post(f"/api/casos/{caso['id']}/acciones/tomar_revision", json={"version": detalle["version"]})
    assert r.status_code == 403
    r = api("EVENTURA").post(f"/api/casos/{caso['id']}/acciones/tomar_revision", json={"version": detalle["version"]})
    assert r.status_code == 200 and r.json()["data"]["estado"] == "EN_REVISION"
    r = api("QJOSEPH").post(f"/api/casos/{caso['id']}/acciones/decidir_misma_sede", json={"version": 99})
    assert r.status_code == 403
    r = api("EVENTURA").post(f"/api/casos/{caso['id']}/acciones/decidir_misma_sede", json={"version": 1})
    assert r.status_code == 409  # versión vieja
    assert api("JSERNA").get("/api/casos?mios=1").json()["data"]["casos"] == []
    assert len(api("EVENTURA").get("/api/casos?mios=1").json()["data"]["casos"]) == 1


def test_api_evidencia_cruda_y_su_miniatura(api):
    caso = api("MLUIS").post("/api/casos", json={"prefijo": "P2026", "numero": 88, "modelo": "M00001"}).json()["data"]["caso"]
    r = api("QJOSEPH").post(f"/api/casos/{caso['id']}/evidencias", content=_jpeg(),
                            headers={"Content-Type": "image/jpeg", "X-Cliente-Id": "foto-api-0001"})
    assert r.status_code == 200
    evid = r.json()["data"]["id"]
    # La interfaz manda el id del envío por query: un reintento no duplica la foto.
    r = api("QJOSEPH").post(f"/api/casos/{caso['id']}/evidencias?cliente_id=foto-api-0001", content=_jpeg(),
                            headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 200 and r.json()["data"] == {"id": evid, "repetida": True}
    mini = api("MLUIS").get(f"/api/casos/{caso['id']}/evidencias/{evid}/miniatura")
    assert mini.status_code == 200 and mini.headers["content-type"] == "image/jpeg"
    r = api("MLUIS").post(f"/api/casos/{caso['id']}/evidencias", content=b"<svg/>", headers={"Content-Type": "image/svg+xml"})
    assert r.status_code == 400
    assert api("MLUIS").get(f"/api/casos/{caso['id']}/evidencias/999/original").status_code == 404


def test_api_stream_es_sse_y_retoma_desde_last_event_id(api):
    caso = api("MLUIS").post("/api/casos", json={"prefijo": "P2026", "numero": 88, "modelo": "M00001"}).json()["data"]["caso"]
    r = api("MLUIS").get(f"/api/casos/stream?caso={caso['id']}&desde=0")
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "event: caso" in r.text and "retry: 3000" in r.text
    r2 = api("MLUIS").get(f"/api/casos/stream?caso={caso['id']}", headers={"Last-Event-ID": str(10 ** 9)})
    assert "event: caso" not in r2.text


def test_api_comentario_con_mencion_llega_a_la_campana_del_mencionado(api):
    caso = api("MLUIS").post("/api/casos", json={"prefijo": "P2026", "numero": 88, "modelo": "M00001"}).json()["data"]["caso"]
    api("MLUIS").post(f"/api/casos/{caso['id']}/comentarios", json={"texto": "@JSERNA el informe", "cliente_id": "c-000000001"})
    campana = api("JSERNA").get("/api/notifications").json()["data"]
    assert campana["no_leidas"] == 1 and "MLUIS te mencionó" in campana["notificaciones"][0]["mensaje"]
    # Las rutas de push de ADMINISTRACIÓN siguen siendo solo de administrador.
    assert api("JSERNA").get("/api/notifications/vapid-public-key").status_code == 403


def test_api_un_rol_ajeno_no_entra(api, s):
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "OTRO", "role": "LECTOR"}
    assert TestClient(fastapi_app, base_url="http://127.0.0.1").get("/api/casos").status_code == 403
