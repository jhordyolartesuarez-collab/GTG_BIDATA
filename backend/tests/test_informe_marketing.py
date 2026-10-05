"""Informe de marketing (2026-10-01): réplica de la plantilla de Word -- A4
apaisado, una página por modelo, collage de fotos a todo el ancho y nota con la
sigla del área (CCA/BIDATA/ID). Mismos fixtures sintéticos que
test_informe_calidad.py: nada toca archivos ni bases reales."""
from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from app.services import foto_fuentes_service as ff
from app.services import informe_marketing_service as marketing
from tests.test_foto_fuentes import _con_packing_source, _con_zk, _jpg, cfg, sin_minimo_de_fotos  # noqa: F401


def _escenario(cfg, tmp_path):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-B", "24002")])
    return _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B"])


def test_nota_con_area_formato_de_la_plantilla():
    obs = {"veredicto": "OBSERVACION", "chips": ["Cambio de descripción (BIDATA)", "Caja Rota (CCA)"], "texto": "3000 a 3200"}
    assert marketing._nota(obs) == "3000 a 3200 - (BIDATA / CCA)"
    # Sin detalle escrito, la nota son los motivos sin la sigla repetida.
    sin_texto = {"veredicto": "OBSERVACION", "chips": ["Diferencia de Diseño (ID)"], "texto": ""}
    assert marketing._nota(sin_texto) == "Diferencia de Diseño - (ID)"
    assert marketing._nota({"veredicto": "CONFORME"}) == "sin observación"
    assert marketing._nota({}) == "pendiente de revisión"


def test_collage_llena_el_ancho_sin_salirse_ni_solaparse():
    ancho, alto_max = 1436, 850
    cajas, alto = marketing._geometria([1.5] * 6, ancho, alto_max)

    assert len(cajas) == 6 and alto <= alto_max
    for x, y, w, h in cajas:
        assert x >= 0 and x + w <= ancho and y >= 0 and y + h <= alto
    # Dos filas de 3: misma altura dentro de cada fila y la segunda justo debajo de la primera.
    assert len({c[3] for c in cajas[:3]}) == 1 and cajas[3][1] > cajas[0][1] + cajas[0][3]
    # Con fotos horizontales la fila ocupa todo el ancho (sin márgenes blancos de relleno).
    primera = cajas[:3]
    assert primera[0][0] <= 1 and primera[-1][0] + primera[-1][2] >= ancho - 1


def test_con_fotos_verticales_caben_mas_por_fila_y_el_collage_no_queda_angosto():
    razones = [0.6] * 7  # celular en vertical
    tres, _ = marketing._geometria(razones, 1436, 850, por_fila=3)
    mejor, _ = marketing._mejor_geometria(razones, 1436, 850)

    area = lambda cajas: sum(w * h for _, _, w, h in cajas)  # noqa: E731
    assert area(mejor) > area(tres) * 1.5
    assert max(x + w for x, _, w, _ in mejor) - min(x for x, _, _, _ in mejor) > 0.7 * 1436


def test_un_pdf_con_una_pagina_por_modelo_apaisado_y_parcial_si_falta_revisar(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    for color in ("green", "red", "blue", "green", "red"):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(color), prefijo="P2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-A", "ESPEC", _jpg("blue"), prefijo="P2026", numero=1)
    ff.guardar_medidas(s, "PACKING", "MOD-A", peso_kg="10,2", medidas="56.5x45x27", usuario="MLUIS", prefijo="P2026", numero=1)
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="CONFORME", chips=[], texto="", usuario="MLUIS", prefijo="P2026", numero=1)

    inf = marketing.construir_informe(s, "P2026", 1)

    assert inf.parcial is True  # MOD-B sin revisar
    assert inf.nombre == "Informe_marketing_P2026-1_PARCIAL.pdf"
    assert inf.paginas == 2
    lector = PdfReader(io.BytesIO(inf.pdf))
    assert len(lector.pages) == 2
    caja = lector.pages[0].mediabox
    assert float(caja.width) > float(caja.height)  # apaisado
    assert abs(float(caja.width) - 841.9) < 0.1 and abs(float(caja.height) - 595.3) < 0.2  # A4, como la plantilla
    assert lector.pages[0].images[0].image.size == (marketing.ANCHO, marketing.ALTO)
    # Sin perder calidad: cada foto va al PDF con su JPEG guardado, byte a byte.
    alli = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A" / "ALLI" / "originales"
    assert all(foto.read_bytes() in inf.pdf for foto in alli.glob("*.jpg"))
    assert len(lector.pages[0].images) == 1 + 6  # el fondo con el texto + 5 de Producto y 1 de Especificaciones


def test_filtro_por_area_deja_solo_los_modelos_con_observaciones_de_esa_area(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"], texto="",
                         usuario="MLUIS", prefijo="P2026", numero=1)
    ff.guardar_veredicto(s, "PACKING", "MOD-B", veredicto="OBSERVACION", chips=["Cambio de descripción (BIDATA)"], texto="",
                         usuario="MLUIS", prefijo="P2026", numero=1)

    inf = marketing.construir_informe(s, "P2026", 1, area="cca")

    assert inf.paginas == 1 and inf.nombre == "Informe_marketing_P2026-1_CCA.pdf"
    juntos = marketing.construir_informe(s, "P2026", 1, area="CCA,BIDATA")
    assert juntos.paginas == 2 and juntos.nombre == "Informe_marketing_P2026-1_CCA_BIDATA.pdf"
    try:
        marketing.construir_informe(s, "P2026", 1, area="ID")
        raise AssertionError("debió avisar que no hay modelos de ID")
    except ff.FotoFuenteNoEncontradaError as exc:
        assert "ID" in exc.mensaje
    try:
        marketing.construir_informe(s, "P2026", 1, area="OTRA")
        raise AssertionError("debió rechazar un área desconocida")
    except ff.FotoFuenteError:
        pass


def test_un_modelo_que_no_es_nuevo_y_no_tiene_nada_no_sale_en_el_informe(cfg, tmp_path):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="P2026", numero=1)

    hojas = marketing._recolectar(s, "P2026", 1)

    assert [h.modelo for h in hojas] == ["MOD-A"] and hojas[0].es_new and len(hojas[0].fotos) == 1


def test_api_informe_marketing_headers_y_sin_rutas_del_servidor_en_los_errores(client, cfg, tmp_path):  # noqa: F811
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    s = _escenario(cfg, tmp_path)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="P2026", numero=1)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        r = client.get("/api/fotos-fuentes/packing/P2026/1/informe-marketing")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/pdf"
        assert r.headers["content-disposition"] == 'attachment; filename="Informe_marketing_P2026-1_PARCIAL.pdf"'
        assert r.headers["cache-control"] == "private, no-store"
        assert r.content.startswith(b"%PDF")

        malo = client.get("/api/fotos-fuentes/packing/P2026/999/informe-marketing")
        assert malo.status_code >= 400
        assert str(tmp_path) not in malo.text and "BIGDATA" not in malo.text
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


def test_la_evidencia_de_la_observacion_va_en_su_carpeta_y_sale_tras_el_producto(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = {"prefijo": "P2026", "numero": 1}
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green"), **q)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("blue"), **q)  # foto vieja de "evidencia" en Producto
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A"
    assert [p.parent.parent.name for p in ff.fotos_evidencia(root)] == ["ALLI"]  # sin OBS: lo viejo de Producto

    ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("red"), **q)
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=["Observación de caja (CCA)"],
                         texto="doble cinta", usuario="MLUIS", **q)

    assert ff.estado(s, "MOD-A", modo="PACKING", **q)["OBS"]["fotos"] == 1
    assert [p.parent.parent.name for p in ff.fotos_evidencia(root)] == ["OBS"]
    assert "doble cinta" in (root / "OBS" / "observacion.txt").read_text(encoding="utf-8")
    hoja = next(h for h in marketing._recolectar(s, "P2026", 1) if h.modelo == "MOD-A")
    assert [p.parent.parent.name for p in hoja.fotos] == ["ALLI", "OBS", "ALLI"]
    assert set(ff.resolver_fuentes_bigdata(s, "MOD-A")["archivos"]) == {"MAN", "ESPEC", "ALLI"}  # OBS nunca va a Copilot

    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="CONFORME", chips=[], texto="", usuario="MLUIS", **q)
    assert not (root / "OBS" / "observacion.txt").exists()


def test_copilot_solo_recibe_observaciones_del_producto_nunca_las_del_envio():
    from app.services.togroup_pipeline_service import _texto_observaciones_calidad as prompt

    assert prompt({"chips": ["Caja Rota (CCA)", "Accesorio faltante (CCA)"], "texto": "falta cargador en 1 caja"}) == []
    assert prompt({"chips": ["Caja Rota (CCA)", "Agregar a la web (ID)"], "texto": "trae base magnética",
                   "cajas_revisadas": 3, "cajas_con_observacion": 1}) == [
        "Observaciones de calidad al recibir: Agregar a la web (ID); trae base magnética"]


def test_cajas_revisadas_salen_en_la_nota_y_se_validan(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = {"prefijo": "P2026", "numero": 1}
    estado = ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=["Observación de caja (CCA)"],
                                  texto="doble cinta", usuario="MLUIS", cajas_revisadas="3", cajas_con_observacion=1, **q)

    assert marketing._nota(estado["observaciones"]) == "doble cinta en 1 de 3 cajas revisadas - (CCA)"
    for revisadas, con_obs in (("2", "3"), ("x", None), ("0", None)):
        try:
            ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"], texto="",
                                 usuario="MLUIS", cajas_revisadas=revisadas, cajas_con_observacion=con_obs, **q)
            raise AssertionError(f"debió rechazar {revisadas}/{con_obs}")
        except ff.FotoFuenteError:
            pass
    conforme = ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="CONFORME", chips=[], texto="", usuario="MLUIS",
                                    cajas_revisadas=3, **q)
    assert "cajas_revisadas" not in conforme["observaciones"]


def test_detalle_por_motivo_separa_areas_fotos_y_lo_que_llega_a_copilot(cfg, tmp_path):  # noqa: F811
    from app.services.togroup_pipeline_service import _texto_observaciones_calidad as prompt

    s = _escenario(cfg, tmp_path)
    q = {"prefijo": "P2026", "numero": 1}
    diseno, caja = "Diferencia de Diseño (ID)", "Observación de caja (CCA)"
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green"), **q)
    ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("red"), motivo=diseno, **q)
    ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("blue"), motivo=caja, **q)
    estado = ff.guardar_veredicto(
        s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=[diseno, caja], texto="", usuario="MLUIS",
        detalles={diseno: "Etiqueta con adhesivo, antes con encastre", caja: "Maletín abierto, tapa doblada", "Otro": "x"},
        cajas_revisadas=3, cajas_con_observacion=3, **q,
    )
    obs = estado["observaciones"]
    assert set(obs["detalles"]) == {diseno, caja}  # solo los motivos marcados

    assert marketing._notas(obs) == [
        "Etiqueta con adhesivo, antes con encastre en 3 de 3 cajas revisadas - (ID)",
        "Maletín abierto, tapa doblada en 3 de 3 cajas revisadas - (CCA)",
    ]
    assert marketing._notas(obs, ("CCA",)) == ["Maletín abierto, tapa doblada en 3 de 3 cajas revisadas - (CCA)"]
    # Informe de CCA: solo la foto del maletín (además de Producto).
    hoja = marketing._recolectar(s, "P2026", 1, ("CCA",))[0]
    assert [p.parent.parent.name for p in hoja.fotos] == ["ALLI", "OBS"] and hoja.fotos[1].name == "002.jpg"
    # Copilot: solo lo del producto, con su detalle; nada del maletín.
    assert prompt(obs) == ["Observaciones de calidad al recibir: Diferencia de Diseño (ID): Etiqueta con adhesivo, antes con encastre"]
    txt = (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A" / "OBS" / "observacion.txt").read_text(encoding="utf-8")
    assert "- Observación de caja (CCA): Maletín abierto, tapa doblada" in txt
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), motivo=diseno, **q)  # el motivo es solo para evidencia


# --- 2026-10-05: ninguna foto se descarta --------------------------------------

def test_mas_de_nueve_fotos_siguen_en_hojas_de_continuacion_del_mismo_modelo(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = {"prefijo": "P2026", "numero": 1}
    for i in range(7):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green" if i % 2 else "red"), **q)
    for _ in range(5):
        ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("blue"), **q)
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"], texto="", usuario="MLUIS", **q)

    inf = marketing.construir_informe(s, "P2026", 1)

    assert inf.paginas == 3  # MOD-A: 12 fotos = 6 + 6 en dos hojas; MOD-B, una
    lector = PdfReader(io.BytesIO(inf.pdf))
    assert len(lector.pages) == 3
    assert len(lector.pages[0].images) == 1 + 6 and len(lector.pages[1].images) == 1 + 6
    hojas = [h for h in marketing._dividir(next(x for x in marketing._recolectar(s, "P2026", 1) if x.modelo == "MOD-A"))]
    assert [(h.parte, h.partes) for h in hojas] == [(1, 2), (2, 2)]
    assert sum(len(h.fotos) for h in hojas) == 12  # ni una menos


def test_el_manual_solo_rellena_los_huecos_de_la_primera_hoja(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = {"prefijo": "P2026", "numero": 1}
    for _ in range(3):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green"), **q)
    for _ in range(30):
        ff.agregar(s, "PACKING", "MOD-A", "MAN", _jpg("red"), **q)

    hoja = next(h for h in marketing._recolectar(s, "P2026", 1) if h.modelo == "MOD-A")

    assert len(hoja.fotos) == marketing._MAX_FOTOS  # 3 de Producto + 6 páginas de manual, nunca las 30
    assert len(marketing._dividir(hoja)) == 1
