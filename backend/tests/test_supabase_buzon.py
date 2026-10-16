"""Buzon (etapa 2): la decision de aplicar o rechazar cada solicitud, sin red (la tabla real se probo aparte)."""
import pytest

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


def test_aplica_con_el_usuario_del_token_y_la_hora_del_envio_y_reaplicar_es_identico(cfg):
    assert buzon._resolver(cfg, _fila()) == ("APLICADO", None)
    obs = _obs(cfg)
    assert obs["revisado_por"] == "MLUIS" and obs["veredicto"] == "OBSERVACION"
    assert obs["revisado_at"] == "2026-10-16T12:00:00.123450+00:00"
    # Si fallo marcar APLICADO, la proxima vuelta la reaplica: mismo resultado, no un conflicto consigo misma.
    assert buzon._resolver(cfg, _fila()) == ("APLICADO", None)
    assert _obs(cfg) == obs


def test_no_pisa_una_revision_hecha_en_la_pc_despues_del_envio(cfg):
    ff.guardar_veredicto(cfg, "PACKING", "AB-1", veredicto="CONFORME", chips=[], texto="", usuario="JOLARTE",
                         prefijo="2026", numero=93)  # ahora: despues del envio de las 12:00
    estado, motivo = buzon._resolver(cfg, _fila())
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
    estado, motivo = buzon._resolver(cfg, fila)
    assert estado == "RECHAZADO" and texto in motivo
    assert "veredicto" not in _obs(cfg)


def test_error_inesperado_queda_rechazado_no_pendiente(cfg, monkeypatch):
    def _rompe(*a, **k):
        raise OSError("red caida")
    monkeypatch.setattr(ff, "guardar_veredicto", _rompe)
    estado, motivo = buzon._resolver(cfg, _fila())
    assert estado == "RECHAZADO" and "Vuelve a enviarlo" in motivo and "red" not in motivo
