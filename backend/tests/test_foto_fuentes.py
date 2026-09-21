import io

import pytest
from PIL import Image
from pypdf import PdfReader

from app.services import foto_fuentes_service as ff
from app.services import togroup_pipeline_service as pipeline


def _jpg(color="red"):
    b = io.BytesIO()
    Image.new("RGB", (300, 200), color).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda s: (tmp_path, None))
    return tmp_path / "BASURA_UI"


def test_man_espec_alli_generan_lo_que_consume_el_pipeline(cfg):
    ff.agregar(None, "AB-1", "MAN", _jpg()); ff.agregar(None, "AB-1", "MAN", _jpg("blue"))
    ff.agregar(None, "AB-1", "ESPEC", _jpg())
    ff.agregar(None, "AB-1", "ALLI", _jpg()); ff.agregar(None, "AB-1", "ALLI", _jpg())
    assert len(PdfReader(cfg / "AB-1_MAN" / "AB-1_UNIDO.pdf").pages) == 2
    assert (cfg / "AB-1_ESPEC" / "AB-1_ESPEC_UNIDO.pdf").is_file()
    assert pipeline._encontrar_imagen(cfg, "AB-1")[1] == "OK"
    assert pipeline._encontrar_manual(cfg, "AB-1")[1] == "OK"
    assert pipeline._encontrar_espec(cfg, "AB-1")[1] == "OK"
    ff.eliminar(None, "AB-1", "ALLI", 0)  # borra la A: la B pasa a ser A
    assert pipeline._encontrar_imagen(cfg, "AB-1")[1] == "OK"
    ff.eliminar(None, "AB-1", "MAN", 0); ff.eliminar(None, "AB-1", "MAN", 0)
    assert not (cfg / "AB-1_MAN" / "AB-1_UNIDO.pdf").exists()


def test_no_pisa_fuente_de_portal_ni_acepta_basura(cfg):
    (cfg / "X1_MAN").mkdir(parents=True); (cfg / "X1_MAN" / "X1_UNIDO.pdf").write_bytes(b"%PDF")
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(None, "X1", "MAN", _jpg())
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(None, "X2", "ESPEC", b"no soy imagen")
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(None, "../X", "ESPEC", _jpg())
