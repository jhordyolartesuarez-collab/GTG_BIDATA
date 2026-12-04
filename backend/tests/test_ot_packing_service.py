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
