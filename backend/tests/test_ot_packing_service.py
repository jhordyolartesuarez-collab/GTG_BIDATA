"""OT desde una observación de packing: base auxiliar y BIGDATA en tmp_path; Garantías nunca se toca
(`garantias_ot_service` se reemplaza por dobles)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from app.core.config import Settings
from app.services import garantias_ot_service as gar
from app.services import history_db
from app.services import ot_packing_service as svc

MLUIS = {"username": "MLUIS", "role": "CONTROL_CALIDAD"}
PACKING = ("P2026", 86)


@pytest.fixture
def s(tmp_path, monkeypatch) -> Settings:
    for nombre in ("excel.xlsm", "zk.xlsx"):
        (tmp_path / nombre).write_bytes(b"x")
    settings = Settings(EXCEL_PATH=tmp_path / "excel.xlsm", ZK_PATH=tmp_path / "zk.xlsx",
                        META_DB_PATH=tmp_path / "meta.sqlite3", BIGDATA_DIR=tmp_path / "bigdata",
                        GARANTIAS_URL="http://garantias.test/garantias",
                        GARANTIAS_CLAVE_CIFRADO=Fernet.generate_key().decode())
    root = settings.BIGDATA_DIR / "PACKING" / "P2026-86" / "M00001"
    root.mkdir(parents=True)
    (root / "observaciones.json").write_text(json.dumps({
        "veredicto": "OBSERVACION", "chips": ["Caja Rota (CCA)"], "texto": "3 cajas golpeadas",
        "detalles": {"Caja Rota (CCA)": "esquina aplastada"}}), encoding="utf-8")
    (root / "f1.jpg").write_bytes(b"foto1")
    (root / "v1.mp4").write_bytes(b"video1")
    monkeypatch.setattr(svc.ff, "fotos_evidencia", lambda r: [r / "f1.jpg"])
    monkeypatch.setattr(svc.ff, "_videos", lambda r, grupo: [r / "v1.mp4"])
    monkeypatch.setattr(svc.dc, "contenedores", lambda st, p: [{"emp": "SF"}, {"emp": "SF "}])
    monkeypatch.setattr(svc, "_identidad_zk", lambda st, m: ("31876", "TALADRO"))
    monkeypatch.setattr(gar, "probar_usuario", lambda base, u, c: None)
    return settings


def _crear(s, **cambios):
    datos = dict(codigo="31876", cantidad=3, problema="Caja rota")
    return svc.crear(s, MLUIS, *PACKING, "M00001", **{**datos, **cambios})


def _clave_guardada(s):
    with history_db.session(s.META_DB_PATH) as conn:
        return conn.execute("SELECT clave_cifrada FROM garantias_usuarios").fetchone()[0]


def test_usuario_se_guarda_cifrado_y_nunca_se_devuelve(s):
    r = svc.guardar_mi_usuario(s, MLUIS, " mluis ", "secreta-1")
    assert r == {**r, "activo": True, "configurado": True, "usuario_garantias": "mluis", "estado": "CONECTADO"}
    assert "secreta-1" not in json.dumps(r) and "clave_cifrada" not in r
    cifrada = _clave_guardada(s)
    assert "secreta-1" not in cifrada
    assert Fernet(s.GARANTIAS_CLAVE_CIFRADO.get_secret_value()).decrypt(cifrada.encode()) == b"secreta-1"
    assert svc.quitar_mi_usuario(s, MLUIS)["configurado"] is False


def test_usuario_rechazado_por_garantias_no_se_guarda(s, monkeypatch):
    def rechaza(*a):
        raise gar.UsuarioRechazado("Garantías no aceptó ese usuario o contraseña.")
    monkeypatch.setattr(gar, "probar_usuario", rechaza)
    with pytest.raises(svc.OTPackingError):
        svc.guardar_mi_usuario(s, MLUIS, "mluis", "mala")
    assert svc.mi_usuario(s, MLUIS)["configurado"] is False


def test_sin_clave_de_cifrado_esta_apagado(s):
    apagado = s.model_copy(update={"GARANTIAS_CLAVE_CIFRADO": type(s.GARANTIAS_CLAVE_CIFRADO)("")})
    assert svc.mi_usuario(apagado, MLUIS)["activo"] is False
    with pytest.raises(svc.OTApagadaError):
        svc.guardar_mi_usuario(apagado, MLUIS, "mluis", "x")
    with pytest.raises(svc.OTApagadaError):
        _crear(apagado)


def test_preparar_trae_empresa_sku_y_problema_de_la_observacion(s):
    p = svc.preparar(s, MLUIS, *PACKING, "M00001")
    assert (p["packing"], p["empresa"], p["ruc"], p["codigo"]) == ("2026-86", "SF", "20505172419", "31876")
    assert p["problema"] == "- Caja Rota (CCA): esquina aplastada\n3 cajas golpeadas"
    assert (p["fotos"], p["videos"], p["pedido"]) == (1, 1, None)


def test_sin_usuario_o_sin_empresa_clara_no_se_pide_nada(s, monkeypatch):
    with pytest.raises(svc.OTSinUsuarioError):
        _crear(s)
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    monkeypatch.setattr(svc.dc, "contenedores", lambda st, p: [{"emp": "SF"}, {"emp": "IE"}])
    with pytest.raises(svc.OTPackingError, match="SF o de IE"):
        _crear(s)
    with pytest.raises(svc.OTPackingError, match="SF o de IE"):
        _crear(s, empresa="XX")
    with pytest.raises(svc.OTPackingError):
        svc.preparar(s, MLUIS, *PACKING, "M99999")  # sin observación


def test_crea_una_sola_vez_con_el_usuario_de_quien_la_pide(s, monkeypatch):
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    llamadas = []

    def crear_ot(base, usuario, clave, datos, *, fotos, videos):
        llamadas.append((usuario, clave, datos, fotos, videos))
        return gar.ResultadoOT(ot="0000003121", producto={"descripcion": "TALADRO"}, collage_subido=True, videos_enviados=1)
    monkeypatch.setattr(gar, "crear_ot", crear_ot)

    pedido, nuevo = _crear(s)
    assert nuevo and pedido["estado"] == "ENVIANDO"
    assert _crear(s, cantidad=9) == (pedido, False)  # doble clic: el mismo pedido, nunca dos
    svc.ejecutar(s, pedido["id"])
    final = svc.pedido(s, pedido["id"])
    assert final["estado"] == "CREADA" and final["ot"] == "0000003121" and final["detalle"]["videos_enviados"] == 1
    usuario, clave, datos, fotos, videos = llamadas[0]
    assert (usuario, clave, datos.packing, datos.empresa, datos.cantidad) == ("mluis", "secreta-1", "2026-86", "SF", 3)
    assert fotos == [b"foto1"] and videos == [("v1.mp4", b"video1")]
    assert _crear(s)[0]["id"] == pedido["id"] and len(llamadas) == 1


def test_contrasena_rechazada_falla_y_pide_corregir_el_usuario(s, monkeypatch):
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "vieja")

    def rechaza(*a, **k):
        raise gar.UsuarioRechazado("Garantías no aceptó ese usuario o contraseña.")
    monkeypatch.setattr(gar, "crear_ot", rechaza)
    pedido, _ = _crear(s)
    svc.ejecutar(s, pedido["id"])
    assert svc.pedido(s, pedido["id"])["estado"] == "FALLIDA"
    assert svc.mi_usuario(s, MLUIS)["estado"] == "RECHAZADA"
    with pytest.raises(svc.OTSinUsuarioError):
        _crear(s)


def test_error_inesperado_queda_incierta_y_no_se_vuelve_a_pedir(s, monkeypatch):
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    monkeypatch.setattr(gar, "crear_ot", lambda *a, **k: 1 / 0)
    pedido, _ = _crear(s)
    svc.ejecutar(s, pedido["id"])
    assert svc.pedido(s, pedido["id"])["estado"] == "INCIERTA"
    assert _crear(s) == (svc.pedido(s, pedido["id"]), False)


def test_enviando_de_hace_mas_de_10_minutos_se_muestra_incierta(s):
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    pedido, _ = _crear(s)
    antes = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat(timespec="seconds")
    with history_db.session(s.META_DB_PATH) as conn:
        conn.execute("UPDATE ot_packing SET creado_at = ? WHERE id = ?", (antes, pedido["id"]))
    assert svc.pedido(s, pedido["id"])["estado"] == "INCIERTA"


def test_credencial_para_leer_con_su_usuario_y_rechazada_se_pide_de_nuevo(s):
    with pytest.raises(svc.OTSinUsuarioError):
        svc.credencial(s, "MLUIS")
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    assert svc.credencial(s, "MLUIS") == ("mluis", "secreta-1")
    svc.marcar_rechazada(s, "MLUIS")
    with pytest.raises(svc.OTSinUsuarioError):
        svc.credencial(s, "MLUIS")


def test_los_mencionados_quedan_en_la_ot_y_les_avisa_cuando_se_crea(s, monkeypatch):
    from app.services import auth_service, notification_service

    with history_db.session(s.META_DB_PATH) as conn:
        for nombre, rol in (("MLUIS", "CONTROL_CALIDAD"), ("JSERNA", "CONTROL_CALIDAD"), ("GARANT1", "GARANTIAS"),
                            ("MKT", "MARKETING")):
            auth_service.create_user(conn, username=nombre, password="Clave-Larga-1", role=rol)
    empujados = []
    monkeypatch.setattr(notification_service, "push_a_usuario", lambda st, n, t, m, e, **k: empujados.append((n, t)))
    monkeypatch.setattr(gar, "crear_ot", lambda *a, **k: gar.ResultadoOT(
        ot="0000003121", producto={}, collage_subido=True, videos_enviados=1))
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    assert svc.preparar(s, MLUIS, *PACKING, "M00001")["mencionables"] == ["GARANT1", "JSERNA"]  # sin MARKETING ni sí mismo

    with pytest.raises(svc.OTPackingError):
        _crear(s, mencionados=["MKT"])  # MARKETING no recibe avisos: se rechaza, no se ignora
    pedido, _ = _crear(s, mencionados=["@jserna", "garant1", "MLUIS", "JSERNA"])
    assert pedido["mencionados"] == ["JSERNA", "GARANT1"]
    svc.ejecutar(s, pedido["id"])

    with history_db.session(s.META_DB_PATH) as conn:
        avisos = {f["destinatario"]: f["mensaje"] for f in conn.execute("SELECT * FROM notifications")}
    assert set(avisos) == {"JSERNA", "GARANT1"}
    assert avisos["JSERNA"] == "MLUIS creó la OT3121 y te mencionó · Packing 2026-86 · M00001"
    assert sorted(empujados) == [("GARANT1", "🛠️ OT3121 en Garantías"), ("JSERNA", "🛠️ OT3121 en Garantías")]
    fila = svc.listar(s)["pedidos"][0]
    assert (fila["creado_por"], fila["ot"], fila["packing"], fila["modelo"], fila["mencionados"]) == (
        "MLUIS", "0000003121", "2026-86", "M00001", ["JSERNA", "GARANT1"])


def test_una_ot_fallida_no_avisa_a_los_mencionados(s, monkeypatch):
    from app.services import auth_service

    with history_db.session(s.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="JSERNA", password="Clave-Larga-1", role="CONTROL_CALIDAD")

    def falla(*a, **k):
        raise gar.OTError("Garantías no conoce ese código.")
    monkeypatch.setattr(gar, "crear_ot", falla)
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    pedido, _ = _crear(s, mencionados=["JSERNA"])
    svc.ejecutar(s, pedido["id"])
    assert svc.pedido(s, pedido["id"])["estado"] == "FALLIDA"
    with history_db.session(s.META_DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 0


def _ot_creada(s, monkeypatch, ot="0000003121", **cambios):
    monkeypatch.setattr(gar, "crear_ot", lambda *a, **k: gar.ResultadoOT(
        ot=ot, producto={}, collage_subido=True, videos_enviados=1))
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    pedido, _ = _crear(s, **cambios)
    svc.ejecutar(s, pedido["id"])
    return pedido["id"]


def test_el_estado_de_garantias_se_lee_anota_y_avisa_a_importaciones_una_vez(s, monkeypatch):
    from app.services import auth_service, garantias_service, notification_service

    with history_db.session(s.META_DB_PATH) as conn:
        for nombre, rol in (("MLUIS", "CONTROL_CALIDAD"), ("JSERNA", "CONTROL_CALIDAD"), ("IMP1", "IMPORTACIONES"),
                            ("IMP2", "IMPORTACIONES")):
            auth_service.create_user(conn, username=nombre, password="Clave-Larga-1", role=rol)
    empujados = []
    monkeypatch.setattr(notification_service, "push_a_usuario", lambda st, n, t, m, e, **k: empujados.append((n, t)))
    pid = _ot_creada(s, monkeypatch, mencionados=["JSERNA"])
    creada = svc.pedido(s, pid)
    assert creada["estado_garantias"] == "Abierto" and [h["estado"] for h in creada["historial"]] == ["Abierto"]
    empujados.clear()

    en_garantias = {"estado": "Proceso"}
    leidas = []

    def consultar(st, tipo, numero):
        leidas.append(numero)
        return {"sku": "31876", **en_garantias}
    monkeypatch.setattr(garantias_service, "consultar", consultar)
    assert svc.leer_estados(s) == 1 and empujados == []  # En proceso no avisa
    en_garantias["estado"] = "  TERMINADO "
    assert svc.leer_estados(s) == 1
    assert sorted(empujados) == [("IMP1", "✅ OT3121 terminada"), ("IMP2", "✅ OT3121 terminada"),
                                 ("JSERNA", "✅ OT3121 terminada"), ("MLUIS", "✅ OT3121 terminada")]
    assert svc.leer_estados(s) == 0 and len(empujados) == 4  # sin cambio: ni historial ni aviso
    with history_db.session(s.META_DB_PATH) as conn:
        assert conn.execute("SELECT mensaje FROM notifications WHERE destinatario = 'IMP1'").fetchone()[0] == (
            "OT3121 terminada en Garantías · Packing 2026-86 · M00001")

    en_garantias["estado"] = "Cerrado"
    svc.leer_estados(s)
    final = svc.listar(s)
    fila = final["pedidos"][0]
    assert [h["estado"] for h in fila["historial"]] == ["Abierto", "Proceso", "Terminado", "Cerrado"]
    assert fila["estado"] == "CREADA" and final["leido_at"] and final["error"] is None
    leidas.clear()
    svc.leer_estados(s)
    assert leidas == []  # Cerrada ya no se vuelve a leer


def test_una_ot_anulada_en_garantias_deja_pedir_otra_y_avisa_a_quien_la_pidio(s, monkeypatch):
    from app.services import auth_service, garantias_service, notification_service

    with history_db.session(s.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="IMP1", password="Clave-Larga-1", role="IMPORTACIONES")
    empujados = []
    monkeypatch.setattr(notification_service, "push_a_usuario", lambda st, n, t, m, e, **k: empujados.append((n, m)))
    pid = _ot_creada(s, monkeypatch)
    assert _crear(s)[1] is False  # vigente: no se pide otra
    monkeypatch.setattr(garantias_service, "consultar", lambda st, t, n: {"sku": "31876", "estado": "Anulado"})
    svc.leer_estados(s)
    assert empujados == [("MLUIS", "OT3121 anulada en Garantías: ya se puede crear otra · Packing 2026-86 · M00001")]
    assert svc.preparar(s, MLUIS, *PACKING, "M00001")["pedido"]["estado"] == "ANULADA"

    nuevo, es_nuevo = _crear(s)
    assert es_nuevo and nuevo["id"] != pid
    assert svc.preparar(s, MLUIS, *PACKING, "M00001")["pedido"]["id"] == nuevo["id"]  # la vigente gana a la anulada


def test_con_garantias_caido_queda_lo_ultimo_leido_sin_avisar(s, monkeypatch):
    from app.services import garantias_service

    pid = _ot_creada(s, monkeypatch)

    def caido(*a):
        raise garantias_service.GarantiasNoDisponible("El sistema de Garantías no responde ahora.")
    monkeypatch.setattr(garantias_service, "consultar", caido)
    assert svc.leer_estados(s) == 0
    assert svc.pedido(s, pid)["estado_garantias"] == "Abierto"
    assert svc.listar(s)["error"] == "El sistema de Garantías no responde ahora."
    monkeypatch.setattr(garantias_service, "consultar", lambda st, t, n: {"sku": "1", "estado": "Otra cosa"})
    svc.leer_estados(s)  # un estado que no es de los cinco no se adivina
    assert svc.pedido(s, pid)["estado_garantias"] == "Abierto"


def test_una_ot_de_antes_sin_estado_se_anota_sin_avisar(s, monkeypatch):
    from app.services import garantias_service, notification_service

    empujados = []
    monkeypatch.setattr(notification_service, "push_a_usuario", lambda *a, **k: empujados.append(a))
    pid = _ot_creada(s, monkeypatch)
    with history_db.session(s.META_DB_PATH) as conn:  # como quedaron las OT creadas antes de leer el estado
        conn.execute("UPDATE ot_packing SET estado_garantias = NULL WHERE id = ?", (pid,))
        conn.execute("DELETE FROM ot_packing_estados")
    monkeypatch.setattr(garantias_service, "consultar", lambda st, t, n: {"sku": "1", "estado": "Anulado"})
    assert svc.leer_estados(s) == 1
    assert svc.pedido(s, pid)["estado"] == "ANULADA" and empujados == []


def test_sin_empresa_en_importaciones_va_la_que_se_elige_y_si_la_dice_manda_importaciones(s, monkeypatch):
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    assert svc.preparar(s, MLUIS, *PACKING, "M00001")["empresas"]["IE"] == {
        "ruc": "20509622451", "razon_social": "IMPORT EXPORT SAFARI S.A.C."}
    monkeypatch.setattr(svc.dc, "contenedores", lambda st, p: [])
    assert _crear(s, empresa="IE")[0]["empresa"] == "IE"


def test_si_importaciones_dice_la_empresa_no_se_cambia_a_mano(s):
    svc.guardar_mi_usuario(s, MLUIS, "mluis", "secreta-1")
    assert _crear(s, empresa="IE")[0]["empresa"] == "SF"
