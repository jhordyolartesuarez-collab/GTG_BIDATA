"""Informe de marketing (2026-10-01): PDF horizontal, una página por modelo,
nota con la sigla del área (CCA/BIDATA/ID). Mismos fixtures sintéticos que
test_informe_calidad.py: nada toca archivos ni bases reales."""
from __future__ import annotations

import io

from pypdf import PdfReader

from app.services import foto_fuentes_service as ff
from app.services import informe_marketing_service as marketing
from tests.test_foto_fuentes import _con_packing_source, _con_zk, _jpg, cfg  # noqa: F401


def _escenario(cfg, tmp_path):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-B", "24002")])
    return _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B"])


def test_nota_con_area_formato_del_pdf_manual():
    obs = {"veredicto": "OBSERVACION", "chips": ["Cambio de descripción (BIDATA)", "Caja Rota (CCA)"], "texto": "3000 a 3200"}
    assert marketing._areas_y_nota(obs) == (["BIDATA", "CCA"], "3000 a 3200 - (BIDATA / CCA)")
    # Sin detalle escrito, la nota son los motivos sin la sigla repetida.
    sin_texto = {"veredicto": "OBSERVACION", "chips": ["Diferencia de Diseño (ID)"], "texto": ""}
    assert marketing._areas_y_nota(sin_texto) == (["ID"], "Diferencia de Diseño - (ID)")
    assert marketing._areas_y_nota({"veredicto": "CONFORME"}) == ([], "sin observación")
    assert marketing._areas_y_nota({}) == ([], "pendiente de revisión")


def test_una_pagina_por_modelo_horizontal_y_parcial_si_falta_revisar(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="P2026", numero=1)
    ff.guardar_medidas(s, "PACKING", "MOD-A", peso_kg="10,2", medidas="56.5x45x27", usuario="MLUIS", prefijo="P2026", numero=1)
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="CONFORME", chips=[], texto="", usuario="MLUIS", prefijo="P2026", numero=1)

    inf = marketing.construir_informe(s, "P2026", 1)

    assert inf.parcial is True  # MOD-B sin revisar
    assert inf.nombre == "Informe_marketing_P2026-1_PARCIAL.pdf"
    paginas = PdfReader(io.BytesIO(inf.pdf)).pages
    assert len(paginas) == 2
    assert float(paginas[0].mediabox.width) > float(paginas[0].mediabox.height)  # apaisado
