"""Buzon (etapas 2 y 3): la decision de aplicar o rechazar cada solicitud, sin red (la tabla real se probo aparte)."""
import hashlib
import io

import pytest
from PIL import Image

from app.services import auth_service, history_db
from app.services import foto_fuentes_service as ff
from app.services import supabase_buzon as buzon


@pytest.fixture
def cfg(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(ff, "MIN_FOTOS_VEREDICTO", 0)
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3", "BIGDATA_DIR": tmp_path / "BIGDATA"})
    with history_db.session(s.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="MLUIS", password="clave-segura-1", role="CONTROL_CALIDAD")
        auth_service.create_user(conn, username="EVENTURA", password="clave-segura-2", role="CONTROL_CALIDAD",
                                 debe_cambiar_password=True)
    return s


def _fila(usuario="mluis", creado="2026-10-16T12:00:00.12345+00:00", **payload):
    p = {"prefijo": "2026", "numero": 93, "modelo": "AB-1", "veredicto": "OBSERVACION",
         "chips": ["Caja Rota (CCA)"], "texto": "golpe", **payload}
    return {"id": 1, "usuario": usuario, "tipo": "VEREDICTO", "payload": p, "creado_at": creado}


def _obs(s):
    return ff._leer_observaciones(s.BIGDATA_DIR / "PACKING" / "P2026-93" / "AB-1")


def _sin_archivos(_ruta):
    return None


def _jpg():
    b = io.BytesIO()
    Image.new("RGB", (300, 200), "red").save(b, "JPEG")
    return b.getvalue()


def _foto(datos, usuario="mluis", **extra):
    p = {"prefijo": "2026", "numero": 90, "modelo": "AB-1", "tipo": "ALLI", "foto_id": "abc123",
         "ruta": f"{usuario}/P2026-90/abc123.jpg", "sha256": hashlib.sha256(datos).hexdigest(), **extra}
    return {"id": 2, "usuario": usuario, "tipo": "FOTO", "payload": p, "creado_at": "2026-10-16T12:00:00+00:00"}


def _alli(s):
    return ff._fotos(s.BIGDATA_DIR / "PACKING" / "P2026-90" / "AB-1", "ALLI")


def test_foto_verificada_se_guarda_una_sola_vez_aunque_se_reaplique(cfg):
    datos = _jpg()
    archivos = {"mluis/P2026-90/abc123.jpg": datos}
    assert buzon._resolver(cfg, _foto(datos), archivos.get) == ("APLICADO", None)
    assert buzon._resolver(cfg, _foto(datos), archivos.get) == ("APLICADO", None)  # mismo foto_id: no duplica
    assert len(_alli(cfg)) == 1


@pytest.mark.parametrize("fila, archivos, texto", [
    (_foto(b"x"), {}, "no terminó de subirse"),
    (_foto(b"lo que se tomo"), {"mluis/P2026-90/abc123.jpg": b"otra cosa"}, "dañada"),
    (_foto(b"x", ruta="otro/P2026-90/abc123.jpg"), {"otro/P2026-90/abc123.jpg": b"x"}, "falta la foto"),
])
def test_foto_que_no_llego_entera_o_ajena_se_rechaza_sin_guardar(cfg, fila, archivos, texto):
    estado, motivo = buzon._resolver(cfg, fila, archivos.get)
    assert estado == "RECHAZADO" and texto in motivo
    assert _alli(cfg) == []


def test_aplica_con_el_usuario_del_token_y_la_hora_del_envio_y_reaplicar_es_identico(cfg):
    assert buzon._resolver(cfg, _fila(), _sin_archivos) == ("APLICADO", None)
    obs = _obs(cfg)
    assert obs["revisado_por"] == "MLUIS" and obs["veredicto"] == "OBSERVACION"
    assert obs["revisado_at"] == "2026-10-16T12:00:00.123450+00:00"
    # Si fallo marcar APLICADO, la proxima vuelta la reaplica: mismo resultado, no un conflicto consigo misma.
    assert buzon._resolver(cfg, _fila(), _sin_archivos) == ("APLICADO", None)
    assert _obs(cfg) == obs


def test_no_pisa_una_revision_hecha_en_la_pc_despues_del_envio(cfg):
    ff.guardar_veredicto(cfg, "PACKING", "AB-1", veredicto="CONFORME", chips=[], texto="", usuario="JOLARTE",
                         prefijo="2026", numero=93)  # ahora: despues del envio de las 12:00
    estado, motivo = buzon._resolver(cfg, _fila(), _sin_archivos)
    assert estado == "RECHAZADO" and "JOLARTE" in motivo
    assert _obs(cfg)["veredicto"] == "CONFORME"


@pytest.mark.parametrize("fila, texto", [
    (_fila(usuario="eventura"), "contraseña temporal"),
    (_fila(usuario="nadie"), "no puede revisar"),
    (_fila(veredicto="OBSERVACION", chips=[]), "al menos un motivo"),
    ({**_fila(), "tipo": "OTRO"}, "no soportado"),
    ({**_fila(), "payload": {"modelo": "AB-1"}}, "incompleta"),
])
def test_rechaza_con_motivo_legible_sin_tocar_nada(cfg, fila, texto):
    estado, motivo = buzon._resolver(cfg, fila, _sin_archivos)
    assert estado == "RECHAZADO" and texto in motivo
    assert "veredicto" not in _obs(cfg)


def test_error_inesperado_queda_rechazado_no_pendiente(cfg, monkeypatch):
    def _rompe(*a, **k):
        raise OSError("red caida")
    monkeypatch.setattr(ff, "guardar_veredicto", _rompe)
    estado, motivo = buzon._resolver(cfg, _fila(), _sin_archivos)
    assert estado == "RECHAZADO" and "Vuelve a enviarlo" in motivo and "red" not in motivo
