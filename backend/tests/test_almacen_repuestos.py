"""Almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md).

Todo sobre una base auxiliar en tmp_path. Equipo: JSERNA (encargado, permiso
ALMACEN_REPUESTOS), MLUIS (calidad), TECNICO1 (rol SOLICITANTE), JOLARTE (admin).
"""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthorizationError
from app.main import app as fastapi_app
from app.services import almacen_repuestos_service as alm
from app.services import auth_service, history_db, notification_service, permisos_service

EQUIPO = {
    "JSERNA": ("CONTROL_CALIDAD", ["ALMACEN_REPUESTOS"]),
    "MLUIS": ("CONTROL_CALIDAD", []),
    "TECNICO1": ("SOLICITANTE", []),
    "JOLARTE": ("ADMINISTRADOR", []),
    "RDIAZ": ("GARANTIAS", []),
    "MKT": ("MARKETING", []),
}


def u(nombre: str) -> dict:
    return {"username": nombre, "role": EQUIPO[nombre][0]}


@pytest.fixture
def s(tmp_path) -> Settings:
    excel, zk = tmp_path / "excel.xlsm", tmp_path / "zk.xlsx"
    excel.write_bytes(b"x")
    zk.write_bytes(b"x")  # ZK ilegible: el almacén funciona igual, sin modelo
    settings = Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
                        SESSION_SECRET="pytest", AUTH_ENABLED=True)
    with history_db.session(settings.META_DB_PATH) as conn:
        for nombre, (rol, permisos) in EQUIPO.items():
            auth_service.create_user(conn, username=nombre, password="Clave-Larga-1", role=rol)
            for permiso in permisos:
                permisos_service.otorgar(conn, nombre, permiso, por="pytest")
    alm.alta(settings, u("JSERNA"), {"sku": "22749", "descripcion": "MUELA P/ESMERIL MD-200A", "estante": "2"})
    alm.alta(settings, u("JSERNA"), {"descripcion": "POLEA DEL CENTRO P/ ZJQ4116"})  # sin SKU -> 100001
    alm.registrar_ingreso(settings, u("JSERNA"), {"codigo": "22749", "cantidad": 5, "motivo": "COMPRA"})
    alm.registrar_ingreso(settings, u("JSERNA"), {"codigo": "100001", "cantidad": 2, "motivo": "COMPRA"})
    return settings


def _saldos(s):
    return {r["codigo"]: (r["saldo"], r["disponible"]) for r in alm.listar_repuestos(s)}


def _salida(**extra):
    return {"codigo": "22749", "cantidad": 2, "motivo": "GARANTIA", "ref_tipo": "TK", "ref_numero": "tk 6123",
            "solicitante": "TECNICO1", **extra}


def _pedir(s, quien="TECNICO1", cantidad=2, **extra):
    datos = {"area": "POST VENTA", "motivo": "GARANTIA", "ref_tipo": "TK", "ref_numero": "6123",
             "lineas": [{"codigo": "22749", "cantidad": cantidad}], **extra}
    solicitud, _ = alm.crear_solicitud(s, u(quien), datos)
    return solicitud


def _avisos(s, usuario):
    with history_db.session(s.META_DB_PATH) as conn:
        return [dict(f) for f in notification_service.listar(conn, usuario=usuario, rol=EQUIPO[usuario][0])]


# --- catálogo y kardex ------------------------------------------------------------

def test_familia_por_sku_o_por_el_modelo_que_nombra_la_descripcion():
    def f(**valores):
        return SimpleNamespace(valores=valores)
    zk = ({"22749": [f(FAMILIA="ESMERILES", MARCA="SAFARI")]},
          {"ZJQ4116": [f(FAMILIA="TALADROS", MARCA="SAFARI")], "EZ1": [f(FAMILIA="BOMBAS", MARCA="SAFARI")],
           "BASE": [f(FAMILIA="NEBLINEROS")]})
    assert alm._clasificacion(zk, "22749", "MUELA")["familia"] == "ESMERILES"
    # sin SKU: "BASE" no tiene dígito, no cuenta como modelo
    assert alm._clasificacion(zk, None, "BASE DE COLUMNA P/ ZJQ4116")["familia"] == "TALADROS"
    # dos modelos con familias distintas: no se adivina; la marca sí coincide
    assert alm._clasificacion(zk, None, "P/ ZJQ4116 Y EZ1") == {"familia": None, "subfamilia": None, "marca": "SAFARI"}
    assert alm._clasificacion(({}, {}), None, "P/ ZJQ4116")["familia"] is None  # ZK caído


def test_foto_propia_o_del_modelo_que_nombra_la_descripcion_marcada_como_referencia():
    def f(sku):
        return SimpleNamespace(valores={"SKU": sku})
    zk = ({}, {"TH308268": [f("6900002"), f("6900001")], "EZ1": [f("6900003")], "ZJ9": [f("6900009")]})
    fotos = frozenset({"22749", "6900002", "6900003"})
    assert alm._foto(zk, fotos, "22749", "P/ TH308268") == {"foto_sku": "22749", "foto_modelo": None}
    # sin SKU (o sin foto propia): la del producto del modelo, la primera de sus SKU que tenga foto
    assert alm._foto(zk, fotos, None, "2 SP 7 P/ TH308268") == {"foto_sku": "6900002", "foto_modelo": "TH308268"}
    assert alm._foto(zk, fotos, "11111", "CARBON P/ EZ1") == {"foto_sku": "6900003", "foto_modelo": "EZ1"}
    nada = {"foto_sku": None, "foto_modelo": None}
    assert alm._foto(zk, fotos, None, "P/ TH308268 Y EZ1") == nada  # dos modelos: no se adivina
    assert alm._foto(zk, fotos, None, "P/ ZJ9") == nada  # el modelo existe pero no tiene foto
    assert alm._foto(({}, {}), fotos, None, "P/ TH308268") == nada  # ZK caído


def test_skus_con_foto_lista_las_carpetas_y_tolera_que_falten(tmp_path, monkeypatch):
    monkeypatch.setattr(alm, "_fotos_cache", (0.0, frozenset()))
    (tmp_path / "123.png").write_bytes(b"x")
    (tmp_path / "456.JPG").write_bytes(b"x")
    (tmp_path / "789.txt").write_bytes(b"x")
    s = Settings(PRODUCT_IMAGES_SAFARI_DIR=tmp_path, PRODUCT_IMAGES_AUTOPARTES_DIR=tmp_path / "no-existe")
    assert alm._skus_con_foto(s) == {"123", "456"}


def test_stock_es_la_suma_del_kardex_y_el_codigo_sin_sku_es_correlativo(s):
    assert _saldos(s) == {"22749": (5, 5), "100001": (2, 2)}
    alm.registrar_salida(s, u("JSERNA"), _salida())
    k = alm.kardex(s, "22749")
    assert k["repuesto"]["saldo"] == 3
    assert [(m["tipo"], m["cantidad"], m["saldo_despues"]) for m in k["movimientos"]] == [("SALIDA", -2, 3), ("INGRESO", 5, 5)]
    assert k["movimientos"][0]["ref_numero"] == "TK6123"  # "tk 6123" normalizado


def test_kardex_inmutable_y_codigo_congelado_en_la_base(s):
    with history_db.session(s.META_DB_PATH) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="no se edita"):
            conn.execute("UPDATE repuesto_movimientos SET cantidad = 99")
        with pytest.raises(sqlite3.IntegrityError, match="no se borra"):
            conn.execute("DELETE FROM repuesto_movimientos")
        with pytest.raises(sqlite3.IntegrityError, match="no cambia nunca"):
            conn.execute("UPDATE repuestos SET codigo = '1' WHERE codigo = '100001'")


def test_nunca_stock_negativo_y_nada_queda_a_medias(s):
    with pytest.raises(alm.AlmacenConflictoError, match="Stock insuficiente"):
        alm.registrar_salida(s, u("JSERNA"), _salida(cantidad=6))
    assert _saldos(s)["22749"] == (5, 5)  # la salida rechazada no dejó rastro
    assert len(alm.kardex(s, "22749")["movimientos"]) == 1


@pytest.mark.parametrize("cambio, mensaje", [
    ({"ref_tipo": "NOTA", "ref_numero": None}, "nota"),
    ({"ref_numero": "61a"}, "Número de TK"),
    ({"motivo": "SEÑOR SEGUNDO"}, "Motivo no válido"),
    ({"solicitante": " "}, "quién lo recibe"),
    ({"cantidad": 0}, "entero mayor que 0"),
    ({"fecha": "2999-01-01"}, "futura"),
])
def test_salida_exige_referencia_motivo_y_datos_validos(s, cambio, mensaje):
    with pytest.raises(alm.AlmacenError, match=mensaje):
        alm.registrar_salida(s, u("JSERNA"), _salida(**cambio))


def test_solo_el_encargado_registra(s):
    for quien in ("MLUIS", "TECNICO1", "JOLARTE"):
        with pytest.raises(AuthorizationError):
            alm.registrar_salida(s, u(quien), _salida())
        with pytest.raises(AuthorizationError):
            alm.alta(s, u(quien), {"descripcion": "X"})


def test_anulacion_revierte_a_la_vista_y_solo_una_vez(s):
    mov = alm.registrar_salida(s, u("JSERNA"), _salida())
    alm.anular(s, u("JSERNA"), mov["id"], "Se tipeó mal el SKU")
    assert _saldos(s)["22749"] == (5, 5)
    with pytest.raises(alm.AlmacenConflictoError, match="ya está anulado"):
        alm.anular(s, u("JSERNA"), mov["id"], "otra vez")
    tipos = [m["tipo"] for m in alm.kardex(s, "22749")["movimientos"]]
    assert tipos == ["ANULACION", "SALIDA", "INGRESO"]


def test_ajuste_con_signo_y_nota_obligatoria(s):
    with pytest.raises(alm.AlmacenError, match="motivo del ajuste"):
        alm.registrar_ajuste(s, u("JSERNA"), {"codigo": "100001", "cantidad": -1})
    alm.registrar_ajuste(s, u("JSERNA"), {"codigo": "100001", "cantidad": -1, "nota": "Reconteo: 1 roto"})
    assert _saldos(s)["100001"] == (1, 1)


def test_editar_ficha_queda_auditado_y_baja_impide_moverlo(s):
    alm.editar(s, u("JSERNA"), "100001", {"estante": "5", "fila": "2", "activo": False})
    with history_db.session(s.META_DB_PATH) as conn:
        (cambio,) = conn.execute("SELECT * FROM repuesto_cambios").fetchall()
    assert cambio["usuario"] == "JSERNA" and '"estante": [null, "5"]' in cambio["cambios_json"]
    with pytest.raises(alm.AlmacenError, match="dado de baja"):
        alm.registrar_ingreso(s, u("JSERNA"), {"codigo": "100001", "cantidad": 1, "motivo": "COMPRA"})


# --- solicitudes ----------------------------------------------------------------

def test_flujo_completo_reserva_entrega_y_devolucion(s):
    sol = _pedir(s, cantidad=3)
    assert sol["estado"] == "ENVIADA" and sol["acciones"] == ["CANCELAR"]
    assert [a["mensaje"] for a in _avisos(s, "JSERNA")] == ["TECNICO1 pide 1 repuesto(s) · TK6123"]

    vista_jserna = alm.detalle(s, u("JSERNA"), sol["id"])
    assert vista_jserna["acciones"] == ["APROBAR", "RECHAZAR"]
    sol, _ = alm.ejecutar(s, u("JSERNA"), sol["id"], "APROBAR", {"cantidades": {"22749": 2}})
    assert sol["estado"] == "APROBADA"
    assert _saldos(s)["22749"] == (5, 3)  # 2 reservados, el stock aún no baja
    with pytest.raises(alm.AlmacenConflictoError, match="disponible"):
        alm.registrar_salida(s, u("JSERNA"), _salida(cantidad=4))  # pisaría la reserva

    sol, _ = alm.ejecutar(s, u("JSERNA"), sol["id"], "ENTREGAR", {})
    assert sol["estado"] == "ENTREGADA" and _saldos(s)["22749"] == (3, 3)
    salida = alm.kardex(s, "22749")["movimientos"][0]
    assert (salida["tipo"], salida["cantidad"], salida["solicitud_id"], salida["solicitante"]) == \
        ("SALIDA", -2, sol["id"], "TECNICO1")

    with pytest.raises(alm.AlmacenError, match="se entregaron 2"):
        alm.ejecutar(s, u("JSERNA"), sol["id"], "DEVOLVER", {"codigo": "22749", "cantidad": 3})
    alm.ejecutar(s, u("JSERNA"), sol["id"], "DEVOLVER", {"codigo": "22749", "cantidad": 1, "comentario": "sobró"})
    assert _saldos(s)["22749"] == (4, 4)
    eventos = [m["texto"] for m in alm.mensajes(s, u("TECNICO1"), sol["id"]) if m["tipo"] == "EVENTO"]
    assert len(eventos) == 4 and eventos[1].startswith("Aprobó en parte")


def test_no_se_pide_mas_de_lo_disponible_ni_sin_referencia_valida_para_el_area(s):
    with pytest.raises(alm.AlmacenConflictoError, match="hay 5 disponible"):
        _pedir(s, cantidad=6)
    with pytest.raises(alm.AlmacenError, match="Tipo de referencia no válido"):
        _pedir(s, area="SERVICIO TECNICO")  # Servicio Técnico usa OT
    sol = _pedir(s, area="OTRA AREA", ref_tipo="NOTA", ref_numero=None, nota="Para el taller de Ate")
    assert sol["ref_tipo"] == "NOTA" and sol["ref_numero"] is None


def test_rechazo_no_mueve_stock_y_avisa_con_motivo(s):
    sol = _pedir(s)
    with pytest.raises(alm.AlmacenError, match="motivo del rechazo"):
        alm.ejecutar(s, u("JSERNA"), sol["id"], "RECHAZAR", {})
    sol, avisos = alm.ejecutar(s, u("JSERNA"), sol["id"], "RECHAZAR", {"comentario": "No es garantía"})
    assert sol["estado"] == "RECHAZADA" and _saldos(s)["22749"] == (5, 5)
    assert _avisos(s, "TECNICO1")[0]["mensaje"] == "JSERNA rechazó tu solicitud: No es garantía"
    assert [p[0] for p in avisos.push] == ["TECNICO1"]


def test_la_bandeja_trae_lo_pedido_para_verlo_sin_abrir_la_solicitud(s):
    _pedir(s, cantidad=3)
    (sol,) = alm.listar_solicitudes(s, u("TECNICO1"))
    assert [(l["codigo"], l["cantidad_pedida"], l["estante"]) for l in sol["lineas"]] == [("22749", 3, "2")]
    assert sol["lineas"][0]["foto_sku"] is None  # sin carpetas de fotos configuradas


def test_cada_uno_ve_solo_lo_suyo_y_el_estado_se_revalida(s):
    sol = _pedir(s)
    with pytest.raises(alm.AlmacenNoEncontradoError):
        alm.detalle(s, u("MLUIS"), sol["id"])
    assert alm.listar_solicitudes(s, u("MLUIS"), todas=True) == []
    assert len(alm.listar_solicitudes(s, u("JSERNA"), todas=True)) == 1
    with pytest.raises(AuthorizationError):
        alm.ejecutar(s, u("TECNICO1"), sol["id"], "APROBAR", {})
    alm.ejecutar(s, u("TECNICO1"), sol["id"], "CANCELAR", {})
    with pytest.raises(alm.AlmacenConflictoError, match="No se puede aprobar"):
        alm.ejecutar(s, u("JSERNA"), sol["id"], "APROBAR", {})


def test_chat_avisa_a_la_otra_parte(s):
    sol = _pedir(s)
    alm.enviar_mensaje(s, u("JSERNA"), sol["id"], "¿Es para el MD-200A de la tienda?")
    _, avisos = alm.enviar_mensaje(s, u("TECNICO1"), sol["id"], "Sí, el de Cangallo")
    assert [p[0] for p in avisos.push] == ["JSERNA"]
    chat = avisos.push[0][4]
    assert (chat["quien"], chat["texto"]) == ("TECNICO1", "Sí, el de Cangallo")
    assert chat["responder"] == f"/api/almacen/solicitudes/{sol['id']}/mensajes"
    assert chat["leer"].startswith("/api/notifications/") and chat["leer"].endswith("/leer")
    # Una respuesta desde el aviso que se manda dos veces: un mensaje y un aviso.
    uno, avisos = alm.enviar_mensaje(s, u("TECNICO1"), sol["id"], "Gracias", "num-1")
    dos, repetidos = alm.enviar_mensaje(s, u("TECNICO1"), sol["id"], "Gracias", "num-1")
    assert uno["id"] == dos["id"] and len(avisos.push) == 1 and repetidos.push == []
    textos = [m["texto"] for m in alm.mensajes(s, u("JSERNA"), sol["id"]) if m["tipo"] == "MENSAJE"]
    assert textos == ["¿Es para el MD-200A de la tienda?", "Sí, el de Cangallo", "Gracias"]
    assert _avisos(s, "TECNICO1")[0]["enlace"] == f"/almacen/solicitudes/{sol['id']}"


def test_mencion_avisa_y_deja_ver_y_responder_esa_solicitud(s):
    sol = _pedir(s)
    with pytest.raises(alm.AlmacenNoEncontradoError):
        alm.detalle(s, u("RDIAZ"), sol["id"])
    # @rdiaz sin mayúsculas; MKT no alcanza el almacén, @nadie no existe y uno no se avisa a sí mismo.
    _, avisos = alm.enviar_mensaje(s, u("JSERNA"), sol["id"], "Se entregó a @rdiaz (@MKT @nadie @JSERNA)")
    assert sorted(p[0] for p in avisos.push) == ["RDIAZ", "TECNICO1"]
    assert _avisos(s, "RDIAZ")[0]["mensaje"].startswith("JSERNA te mencionó: Se entregó")
    assert {"foto_sku", "foto_modelo"} <= alm.detalle(s, u("RDIAZ"), sol["id"])["lineas"][0].keys()
    assert [x["id"] for x in alm.listar_solicitudes(s, u("RDIAZ"))] == [sol["id"]]
    # La interfaz sugiere al escribir @ los mismos que el servidor acepta.
    sugeridos = alm.catalogos(s, u("RDIAZ"))["mencionables"]
    assert "RDIAZ" in sugeridos and "JSERNA" in sugeridos and "MKT" not in sugeridos
    _, avisos = alm.enviar_mensaje(s, u("RDIAZ"), sol["id"], "Recibido")
    assert [p[0] for p in avisos.push] == ["TECNICO1"]
    # Mencionar a quien ya recibe el aviso no lo duplica.
    _, avisos = alm.enviar_mensaje(s, u("JSERNA"), sol["id"], "@tecnico1 listo")
    assert [(p[0], p[2]) for p in avisos.push] == [("TECNICO1", "JSERNA te mencionó: @tecnico1 listo")]
    with pytest.raises(alm.AlmacenNoEncontradoError):
        alm.detalle(s, u("MLUIS"), sol["id"])


# --- API ---------------------------------------------------------------------------

@pytest.fixture
def api(s):
    previos = dict(fastapi_app.dependency_overrides)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    quien = {"nombre": "TECNICO1"}
    fastapi_app.dependency_overrides[get_current_user] = lambda: u(quien["nombre"])
    client = TestClient(fastapi_app, base_url="http://127.0.0.1")

    def como(nombre):
        quien["nombre"] = nombre
        return client
    yield como
    fastapi_app.dependency_overrides.clear()
    fastapi_app.dependency_overrides.update(previos)


def test_api_solicitante_consulta_pide_y_ve_su_campana(api):
    r = api("TECNICO1").get("/api/almacen/repuestos")
    assert r.status_code == 200 and {x["codigo"] for x in r.json()["data"]["repuestos"]} == {"22749", "100001"}
    r = api("TECNICO1").post("/api/almacen/solicitudes", json={
        "area": "CALIDAD", "motivo": "GARANTIA", "ref_tipo": "OT", "ref_numero": "2045",
        "lineas": [{"codigo": "100001", "cantidad": 1}]})
    assert r.status_code == 200, r.text
    sid = r.json()["data"]["solicitud"]["id"]
    assert api("TECNICO1").post("/api/almacen/salidas", json=_salida()).status_code == 403
    assert api("JSERNA").post(f"/api/almacen/solicitudes/{sid}/acciones/aprobar", json={}).status_code == 200
    assert api("TECNICO1").get("/api/notifications").status_code == 200
    # El rol SOLICITANTE no alcanza nada más del sistema.
    for ruta in ("/api/ot-packing/mi-usuario", "/api/products", "/api/dashboard/summary", "/api/drafts", "/api/exports",
                 "/api/fotos-fuentes/push/clave", "/api/notifications/vapid-public-key", "/api/history/operations"):
        assert api("TECNICO1").get(ruta).status_code == 403, ruta



def test_api_garantias_apagada_responde_sin_detalle(api):
    r = api("TECNICO1").get("/api/almacen/garantias/OT/3064")
    assert r.status_code == 200 and r.json()["data"] == {
        "disponible": False, "motivo": "La conexión con Garantías no está configurada.", "referencia": None}
    assert api("TECNICO1").get("/api/almacen/garantias/XX/3064").status_code == 422

def test_el_chat_del_packing_nunca_avisa_a_un_solicitante(s, monkeypatch):
    enviados = []
    monkeypatch.setattr(notification_service, "_push", lambda _s, _c, subs, _p: enviados.extend(x["usuario"] for x in subs))
    with history_db.session(s.META_DB_PATH) as conn:
        for usuario, rol in (("TECNICO1", "SOLICITANTE"), ("MKT", "MARKETING"), ("IMPORTA", "IMPORTACIONES"),
                             ("MLUIS", "CONTROL_CALIDAD"), ("JOLARTE", "ADMINISTRADOR")):
            notification_service.guardar_suscripcion(conn, f"https://push/{usuario}", "p", "a", usuario, rol)
        notification_service.push_equipo(s, conn, "Packing", "hola", "/x", excluir_usuario="JOLARTE")
    assert sorted(enviados) == ["IMPORTA", "MKT", "MLUIS"]


def test_linea_mal_formada_es_400_no_500(s):
    with pytest.raises(alm.AlmacenError, match="código y cantidad"):
        _pedir(s, lineas=["abc"])


def test_api_excel_respeta_el_filtro_y_su_orden(api):
    import io

    import openpyxl
    r = api("TECNICO1").post("/api/almacen/excel", json={"codigos": ["100001", "noexiste", "22749"]})
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    filas = list(ws.iter_rows(values_only=True))
    assert filas[0][:4] == ("CODIGO", "SKU", "MODELO", "DESCRIPCION")
    assert [f[0] for f in filas[1:]] == ["100001", "22749"]
    assert filas[1][1] == "SIN SKU"


def test_api_errores_de_dominio_con_codigo_estable(api):
    r = api("JSERNA").post("/api/almacen/salidas", json=_salida(cantidad=50))
    assert r.status_code == 409 and r.json()["errors"][0]["codigo"] == "ALMACEN_CONFLICTO"
    assert api("JSERNA").get("/api/almacen/repuestos/999/kardex").status_code == 404


def test_correcciones_de_la_carga_inicial_sin_tocar_los_excel(tmp_path):
    import openpyxl
    from app.services import almacen_repuestos_migracion as mig
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CORRECCIONES"
    ws.append(["TABLA", "FILA", "CAMPO", "VALOR", "MOTIVO"])
    for fila in (["Tabla6", 169, "SKU/ID", 23206, ""], ["Tabla6", 170, "_DESCARTAR", 1, ""],
                 ["Tabla5", "NUEVA:1", "Descripción", "ACEITE", ""], ["Tabla5", "NUEVA:1", "SKU/ID", 100677, ""],
                 ["Tabla2", 34, "CODIGO_DESTINO", 100677, ""]):
        ws.append(fila)
    wb.save(tmp_path / "e.xlsx")
    tablas = {"Tabla6": [{"_fila": 169, "SKU/ID": "SSS"}, {"_fila": 170}], "Tabla5": [], "Tabla2": [{"_fila": 34}]}
    mig._corregir(tablas, tmp_path / "e.xlsx")
    assert tablas["Tabla6"] == [{"_fila": 169, "SKU/ID": 23206}, {"_fila": 170, "_DESCARTAR": 1}]
    assert tablas["Tabla5"] == [{"_fila": "NUEVA:1", "DESCRIPCION": "ACEITE", "SKU/ID": 100677}]
    assert tablas["Tabla2"][0]["CODIGO_DESTINO"] == 100677
    assert mig._descripcion({"DESCRIPCION": "#N/A"}) == ""


def test_la_copia_del_ensayo_se_puede_borrar_al_terminar(s, tmp_path):
    """WinError 32 real (2026-10-22): la copia quedaba abierta y el temporal no se borraba."""
    import importlib.util
    ruta = __import__("pathlib").Path(__file__).resolve().parents[1] / "scripts" / "cargar_almacen_repuestos.py"
    spec = importlib.util.spec_from_file_location("cargar_almacen_repuestos", ruta)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    copia = tmp_path / "copia.sqlite3"
    script.copiar_base(s.META_DB_PATH, copia)
    conn = sqlite3.connect(copia)
    assert conn.execute("SELECT COUNT(*) FROM repuestos").fetchone()[0] == 2
    conn.close()
    copia.unlink()  # falla en Windows si alguna conexión siguiera abierta


# --- Guía de repuestos (2026-12-01) ---------------------------------------------------------

def test_guia_salidas_vigentes_con_la_referencia_escrita_en_la_nota(s):
    from app.core.exceptions import AuthorizationError as Prohibido

    alm.registrar_salida(s, u("JSERNA"), _salida(cantidad=1, fecha="2026-11-02"))
    alm.registrar_salida(s, u("JSERNA"), _salida(cantidad=1, fecha="2026-11-03", ref_tipo="NOTA", ref_numero=None,
                                                 nota="TK 7711 de romina", motivo="SERVICIO TECNICO"))
    anulada = alm.registrar_salida(s, u("JSERNA"), _salida(cantidad=1, fecha="2026-11-04"))
    alm.anular(s, u("JSERNA"), anulada["id"], "me equivoqué de código")
    alm.registrar_salida(s, u("JSERNA"), _salida(cantidad=1, fecha="2026-10-31"))  # fuera del periodo
    alm.registrar_salida(s, u("JSERNA"), _salida(codigo="100001", cantidad=1, fecha="2026-11-05"))  # sin SKU
    filas = alm.guia(s, u("JSERNA"), "2026-11-01", "2026-11-30")
    assert [(f["fecha"], f["sku"], f["referencia"], f["cantidad"], f["motivo"], f["salida"], f["solicitante"])
            for f in filas] == [
        ("2026-11-02", "22749", "TK6123", 1, "Reparacion por Garantia", "Almacen Repuesto", "TECNICO1"),
        ("2026-11-03", "22749", "TK7711", 1, "Servicio tecnico", "Almacen Repuesto", "TECNICO1"),
        ("2026-11-05", None, "TK6123", 1, "Reparacion por Garantia", "Almacen Repuesto", "TECNICO1"),
    ]
    with pytest.raises(Prohibido):
        alm.guia(s, u("MLUIS"), None, None)
    with pytest.raises(alm.AlmacenError):
        alm.guia(s, u("JSERNA"), "2026-11-30", "2026-11-01")


def test_excel_de_la_guia_con_la_plantilla_y_sin_formulas(s):
    import io
    from datetime import datetime

    import openpyxl
    filas = [{"fecha": "2026-11-02", "codigo": "22749", "descripcion": "MUELA", "cantidad": 1, "referencia": "TK7653",
              "documento": "10123456781", "razon_social": "=HYPERLINK(\"x\")", "salida": "Almacen Repuesto",
              "motivo": "Reparacion por Garantia", "solicitante": "JSERNA", "tecnico": "Tecnico Uno", "nota": None},
             {"fecha": "2026-11-03", "codigo": "100001", "cantidad": 2, "referencia": "PR317", "documento": "04144992"}]
    ws = openpyxl.load_workbook(io.BytesIO(alm.excel_guia(filas))).active
    assert [c.value for c in ws[1]][:12] == ["N°", "FECHA", "CODIGO", "DESCRIPCION", "CANTIDAD", "TK / OT / PROFORMA",
                                             "RUC / DNI", "RAZON SOCIAL", "SALIDA", "MOTIVO", "A SOLICITUD", "TECNICO"]
    assert [c.value for c in ws[2]][:12] == [1, datetime(2026, 11, 2), 22749, "MUELA", 1, 7653, 10123456781,
                                             "=HYPERLINK(\"x\")", "Almacen Repuesto", "Reparacion por Garantia",
                                             "JSERNA", "Tecnico Uno"]
    assert ws["H2"].data_type == "s" and ws["F1"].fill.fgColor.rgb == "00FFFF00"
    assert [ws["F3"].value, ws["G3"].value, ws["I3"].value] == ["PR317", "04144992", "Almacen Repuesto"]


def test_api_guia_solo_para_el_encargado(api):
    fila = {"fecha": "2026-11-02", "codigo": "22749", "cantidad": 1}
    assert api("MLUIS").get("/api/almacen/guia").status_code == 403
    assert api("MLUIS").post("/api/almacen/guia/excel", json={"filas": [fila]}).status_code == 403
    assert api("MLUIS").post("/api/almacen/guia/garantias", json={"refs": ["TK7653"]}).status_code == 403
    assert api("JSERNA").get("/api/almacen/guia", params={"desde": "2026-11-01"}).json()["data"] == {"filas": []}
    r = api("JSERNA").post("/api/almacen/guia/excel", json={"filas": [fila]})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert api("JSERNA").post("/api/almacen/guia/excel", json={"filas": [{**fila, "fecha": "2026-13-40"}]}).status_code == 422
    # Sin la clave de cifrado del servidor, «OT en Garantías» y la guía quedan sin Garantías (no se cae nada).
    assert api("JSERNA").post("/api/almacen/guia/garantias", json={"refs": ["TK7653"]}).status_code == 503
