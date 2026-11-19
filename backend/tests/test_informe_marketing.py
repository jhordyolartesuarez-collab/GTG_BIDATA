"""Informe de marketing (2026-10-01): réplica de la plantilla de Word -- A4
apaisado, una página por modelo, collage de fotos a todo el ancho y nota con la
sigla del área (CCA/BIDATA/ID). Mismos fixtures sintéticos que
test_informe_calidad.py: nada toca archivos ni bases reales."""
from __future__ import annotations

import io

import pytest
from PIL import Image
from pypdf import PdfReader

from app.services import foto_fuentes_service as ff
from app.services import informe_marketing_service as marketing
from tests.test_foto_fuentes import _con_packing_source, _con_zk, _jpg, cfg, sin_minimo_de_fotos  # noqa: F401


def _escenario(cfg, tmp_path):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-B", "24002")])
    return _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B"])


def test_nota_con_area_formato_de_la_plantilla():
    obs = {"veredicto": "OBSERVACION", "chips": ["Cambio de descripción (BIDATA)", "Caja Rota (CCA)"], "texto": "3000 a 3200"}
    assert marketing._nota(obs) == "Cambio de descripción (BIDATA), Caja Rota (CCA): 3000 a 3200"
    # Sin detalle escrito, la nota son los motivos.
    sin_texto = {"veredicto": "OBSERVACION", "chips": ["Diferencia de Diseño (ID)"], "texto": ""}
    assert marketing._nota(sin_texto) == "Diferencia de Diseño (ID)"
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
    # Informe ID: sin observaciones de ID, igual entran los modelos nuevos o sin data en el Excel.
    ids = marketing.construir_informe(s, "P2026", 1, area="ID")
    assert ids.paginas == 2 and ids.nombre == "Informe_marketing_P2026-1_ID.pdf"
    ids_hojas = marketing._preparar(s, "P2026", 1, "ID", None).hojas
    assert [h.notas for h in ids_hojas] == [["sin observación de ID"]] * 2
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


def test_api_informe_en_segundo_plano_para_no_pasar_los_26_s_de_netlify(client, cfg, tmp_path):  # noqa: F811
    import time

    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app
    from app.services import trabajos_en_segundo_plano as trabajos

    s = _escenario(cfg, tmp_path)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="P2026", numero=1)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    cab = {"X-En-Segundo-Plano": "1"}

    def esperar(r):
        assert r.status_code == 202, r.text
        consulta = r.json()["data"]["consulta"]
        for _ in range(200):
            r = client.get(consulta)
            if r.status_code != 202:
                return r, consulta
            time.sleep(0.05)
        raise AssertionError("el trabajo no terminó")

    try:
        pdf, consulta = esperar(client.get("/api/fotos-fuentes/packing/P2026/1/informe-marketing", headers=cab))
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        assert pdf.headers["content-disposition"] == 'attachment; filename="Informe_marketing_P2026-1_PARCIAL.pdf"'
        assert client.get(consulta).status_code == 404  # se entrega una sola vez

        vista, _ = esperar(client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing/vista-previa", headers=cab))
        assert vista.status_code == 200 and vista.json()["data"]["paginas"]

        malo, _ = esperar(client.get("/api/fotos-fuentes/packing/P2026/999/informe-marketing", headers=cab))
        assert malo.status_code >= 400 and str(tmp_path) not in malo.text  # el error de siempre, traducido igual

        ajeno = trabajos.iniciar("OTRO", lambda: 1)
        assert client.get(f"/api/fotos-fuentes/trabajos/{ajeno}").status_code == 404  # solo quien lo pidió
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
    # 2026-10-19: el producto completo, sin la evidencia; la evidencia en su propia sección.
    assert [p.parent.parent.name for p in hoja.fotos] == ["ALLI", "ALLI"]
    assert [p.parent.parent.name for p in hoja.evidencia] == ["OBS"]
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

    assert marketing._nota(estado["observaciones"]) == "Observación de caja (CCA): doble cinta en 1 de 3 cajas revisadas"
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
        "Diferencia de Diseño (ID): Etiqueta con adhesivo, antes con encastre en 3 de 3 cajas revisadas",
        "Observación de caja (CCA): Maletín abierto, tapa doblada en 3 de 3 cajas revisadas",
    ]
    assert marketing._notas(obs, ("CCA",)) == ["Observación de caja (CCA): Maletín abierto, tapa doblada en 3 de 3 cajas revisadas"]
    # Informe de CCA: de evidencia solo la foto del maletín; la de ID no se cuela entre las del producto.
    hoja = marketing._recolectar(s, "P2026", 1, ("CCA",))[0]
    assert [p.parent.parent.name for p in hoja.fotos] == ["ALLI"]
    assert [(p.parent.parent.name, p.name) for p in hoja.evidencia] == [("OBS", "002.jpg")]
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

    # MOD-A: 7 de producto (hasta 6 por hoja con observación) y 5 de evidencia (hasta 4) -> dos hojas,
    # cada lista repartida parejo: 4 + 3 de producto y 3 + 2 de evidencia. MOD-B, una.
    assert inf.paginas == 3
    lector = PdfReader(io.BytesIO(inf.pdf))
    assert len(lector.pages) == 3
    assert len(lector.pages[0].images) == 1 + 4 + 3 and len(lector.pages[1].images) == 1 + 3 + 2
    hojas = [h for h in marketing._dividir(next(x for x in marketing._recolectar(s, "P2026", 1) if x.modelo == "MOD-A"))]
    assert [(h.parte, h.partes) for h in hojas] == [(1, 2), (2, 2)]
    assert sum(len(h.fotos) + len(h.evidencia) for h in hojas) == 12  # ni una menos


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


# --- Vista previa editable (2026-10-07) ----------------------------------------

def _escenario_obs(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    for color in ("green", "red", "blue"):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(color), prefijo="P2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("blue"), prefijo="P2026", numero=1, motivo="Caja Rota (CCA)")
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"],
                         texto="Caja golpeada", usuario="MLUIS", prefijo="P2026", numero=1)
    return s


def _textos_de(pagina: dict, clave: str) -> list[str]:
    return [t["texto"] for t in pagina["textos"] if t["clave"] == clave]


def test_leer_textos_valida_largo_tipo_y_limpia_saltos():
    t = marketing.leer_textos({"titulo": "  Informe\nde   marzo ", "modelos": {"MOD-A": {"notas": ["Nota: a", None]}}})
    assert t.titulo == "Informe de marzo" and t.subtitulo is None
    assert t.modelos["MOD-A"] == {"encabezado": None, "etiqueta": None, "notas": ["Nota: a", ""],
                                  "quitado": False, "fotos_quitadas": frozenset()}
    assert marketing.leer_textos(None) == marketing.TextosInforme()
    for malo in ("texto", {"titulo": 5}, {"titulo": "x" * 151}, {"modelos": []},
                 {"modelos": {"M": {"notas": ["n"] * 11}}}, {"modelos": {"M": {"etiqueta": "x" * 61}}},
                 {"modelos": {"M": {"quitado": "si"}}}, {"modelos": {"M": {"fotos_quitadas": "ALLI:0:1"}}},
                 {"modelos": {"M": {"fotos_quitadas": [3]}}}):
        with pytest.raises(ff.FotoFuenteError):
            marketing.leer_textos(malo)


def test_vista_previa_es_la_misma_maqueta_que_el_pdf_y_sin_rutas(cfg, tmp_path, monkeypatch):  # noqa: F811
    import json

    s = _escenario_obs(cfg, tmp_path)
    vista = marketing.vista_previa(s, "P2026", 1)
    assert vista["ancho"] == marketing.ANCHO and vista["parcial"] is True  # MOD-B sin revisar
    assert vista["portada"]["titulo"] == vista["portada"]["titulo_original"] == marketing._TITULO
    primera = vista["paginas"][0]
    assert _textos_de(primera, "titulo") == [marketing._TITULO] and _textos_de(primera, "subtitulo") == ["Packing 1"]
    assert _textos_de(primera, "encabezado") == ["Modelo: MOD-A - SKU: 24001"]
    assert _textos_de(primera, "nota") == ["Nota: Caja Rota (CCA): Caja golpeada"]
    assert _textos_de(primera, "parcial") == ["INFORME PARCIAL"]
    # Fotos por (tipo, índice, versión): el producto completo arriba y, debajo de "OBSERVACIÓN",
    # solo la evidencia (OBS) y enseguida la nota.
    assert [(f["tipo"], f["indice"]) for f in primera["fotos"]] == [("ALLI", 0), ("ALLI", 1), ("ALLI", 2), ("OBS", 0)]
    etiqueta = next(t for t in primera["textos"] if t["clave"] == "observacion")
    nota = next(t for t in primera["textos"] if t["clave"] == "nota")
    producto, evidencia = primera["fotos"][:3], primera["fotos"][3]
    assert etiqueta["texto"] == "OBSERVACIÓN"
    assert max(f["y"] + f["h"] for f in producto) < etiqueta["y"] < evidencia["y"]
    assert evidencia["y"] + evidencia["h"] < nota["y"]
    assert all(f["v"] for f in primera["fotos"])
    assert str(tmp_path) not in json.dumps(vista) and "BIGDATA" not in json.dumps(vista)

    # El PDF dibuja exactamente los textos de la vista previa.
    dibujados: list[list[str]] = []
    original = marketing._dibujar
    monkeypatch.setattr(marketing, "_dibujar", lambda m: (dibujados.append([t.texto for t in m.textos]), original(m))[1])
    marketing.construir_informe(s, "P2026", 1)
    assert dibujados == [[t["texto"] for t in p["textos"]] for p in vista["paginas"]]


def test_lo_editado_va_al_pdf_y_a_la_vista_previa_pero_no_toca_lo_guardado(cfg, tmp_path):  # noqa: F811
    s = _escenario_obs(cfg, tmp_path)
    obs_path = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A" / "observaciones.json"
    antes = obs_path.read_bytes()
    sin_editar = marketing.construir_informe(s, "P2026", 1).pdf
    textos = marketing.leer_textos({
        "titulo": "INFORME DE CALIDAD – MARZO", "subtitulo": "Contenedor 86",
        "modelos": {
            "MOD-A": {"encabezado": "Taladro MOD-A", "etiqueta": "", "notas": ["Nota: caja cambiada en almacén", "Revisado por QA"]},
            "NO-EXISTE": {"encabezado": "se ignora"},
        },
    })
    vista = marketing.vista_previa(s, "P2026", 1, textos=textos)
    primera = vista["paginas"][0]
    assert _textos_de(primera, "titulo") == ["INFORME DE CALIDAD – MARZO"]
    assert _textos_de(primera, "subtitulo") == ["Contenedor 86"]
    assert _textos_de(primera, "encabezado") == ["Taladro MOD-A"]
    assert _textos_de(primera, "etiqueta") == []  # vacía = se quita "PRODUCTO NUEVO"
    assert _textos_de(primera, "nota") == ["Nota: caja cambiada en almacén", "Revisado por QA"]
    modelo_a = next(m for m in vista["modelos"] if m["modelo"] == "MOD-A")
    assert modelo_a["notas_originales"] == ["Nota: Caja Rota (CCA): Caja golpeada"] and modelo_a["etiqueta_original"] == "PRODUCTO NUEVO"
    # Lo que no se edita sigue igual: el pie y la marca de parcial.
    assert _textos_de(primera, "parcial") == ["INFORME PARCIAL"] and _textos_de(primera, "pie") == ["P2026-1 · 1 de 2"]

    editado = marketing.construir_informe(s, "P2026", 1, textos=textos)
    assert editado.pdf != sin_editar and editado.nombre == "Informe_marketing_P2026-1_PARCIAL.pdf"
    assert obs_path.read_bytes() == antes  # nunca cambia la observación guardada


def test_sin_data_busca_el_modelo_con_su_barra_real(cfg, monkeypatch):  # noqa: F811
    # El packing guarda "TG1∕2" (U+2215); BD_PRODUCTOS, "TG1/2". Antes salía "sin data" en el informe ID.
    from app.services import product_service

    monkeypatch.setattr(product_service, "get_by_modelo", lambda _s, m: object() if m == "TG1/2" else None)
    assert marketing.sin_data(cfg, "TG1∕2") is False
    assert marketing.sin_data(cfg, "OTRO") is True


def test_quitar_un_modelo_o_una_foto_rearma_el_informe_sin_borrar_nada(cfg, tmp_path):  # noqa: F811
    s = _escenario_obs(cfg, tmp_path)
    antes = marketing.vista_previa(s, "P2026", 1)
    fotos_antes = antes["paginas"][0]["fotos"]
    textos = marketing.leer_textos({"modelos": {
        "MOD-A": {"fotos_quitadas": [fotos_antes[1]["clave"]]},  # ALLI 1
        "MOD-B": {"quitado": True},
    }})

    vista = marketing.vista_previa(s, "P2026", 1, textos=textos)

    assert [m["modelo"] for m in vista["modelos"]] == ["MOD-A"] and len(vista["paginas"]) == 1
    fotos = vista["paginas"][0]["fotos"]
    assert [(f["tipo"], f["indice"]) for f in fotos] == [("ALLI", 0), ("ALLI", 2), ("OBS", 0)]
    assert fotos[0]["w"] > fotos_antes[0]["w"]  # las que quedan se reacomodan a todo el ancho
    assert marketing.construir_informe(s, "P2026", 1, textos=textos).paginas == 1
    assert len(ff._rutas_mostrar(s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A", "ALLI")) == 3  # nada se borra del disco
    todos = marketing.leer_textos({"modelos": {"MOD-A": {"quitado": True}, "MOD-B": {"quitado": True}}})
    with pytest.raises(ff.FotoFuenteError):
        marketing.vista_previa(s, "P2026", 1, textos=todos)


def test_una_nota_que_no_entra_avisa_que_se_recorta(cfg, tmp_path):  # noqa: F811
    s = _escenario_obs(cfg, tmp_path)
    larga = marketing.leer_textos({"modelos": {"MOD-A": {"notas": ["Nota: " + "texto muy largo " * 35] * 2}}})
    pagina = marketing.vista_previa(s, "P2026", 1, textos=larga)["paginas"][0]
    assert pagina["notas_recortadas"] is True and len(_textos_de(pagina, "nota")) == 5


def test_api_vista_previa_y_pdf_editado(client, cfg, tmp_path):  # noqa: F811
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    s = _escenario_obs(cfg, tmp_path)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        r = client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing/vista-previa?area=CCA")
        assert r.status_code == 200, r.text
        datos = r.json()["data"]
        assert [p["modelo"] for p in datos["paginas"]] == ["MOD-A"] and datos["areas"] == ["CCA"]
        assert _textos_de(datos["paginas"][0], "subtitulo") == ["Packing 1 – observaciones CCA"]

        cuerpo = {"textos": {"titulo": "Solo CCA", "modelos": {"MOD-A": {"notas": ["Nota: cambiada"]}}}}
        r = client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing/vista-previa?area=CCA", json=cuerpo)
        assert _textos_de(r.json()["data"]["paginas"][0], "titulo") == ["Solo CCA"]

        pdf = client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing?area=CCA", json=cuerpo)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        assert pdf.headers["content-disposition"] == 'attachment; filename="Informe_marketing_P2026-1_CCA_PARCIAL.pdf"'
        assert pdf.headers["cache-control"] == "private, no-store"

        malo = client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing", json={"textos": {"titulo": "x" * 500}})
        assert malo.status_code == 400 and "demasiado largo" in malo.text and str(tmp_path) not in malo.text
        anidado = client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing/vista-previa",
                              content=b"[" * 100_000 + b"]" * 100_000, headers={"Content-Type": "application/json"})
        enorme = client.post("/api/fotos-fuentes/packing/P2026/1/informe-marketing/vista-previa",
                             content=b'{"textos": {"titulo": "' + b"x" * 2_000_000 + b'"}}', headers={"Content-Type": "application/json"})
        assert anidado.status_code == 400 and enorme.status_code == 400 and "demasiado largos" in enorme.text

        foto = datos["paginas"][0]["fotos"][0]
        url = f"/api/fotos-fuentes/packing/MOD-A/{foto['tipo']}/{foto['indice']}/miniatura?prefijo=P2026&numero=1&v={foto['v']}"
        chica, grande = client.get(url), client.get(url + "&grande=true")
        assert chica.status_code == grande.status_code == 200
        from PIL import Image
        assert max(Image.open(io.BytesIO(grande.content)).size) > max(Image.open(io.BytesIO(chica.content)).size)
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


# --- Peso del informe: original / medio / bajo (2026-10-09) -----------------

def _jpg_pesada(semilla=0):
    """Foto grande con ruido (pesa como una de celular), para comparar pesos."""
    import random

    azar = random.Random(semilla)
    img = Image.new("RGB", (2400, 1800))
    img.putdata([(azar.randrange(256), azar.randrange(256), azar.randrange(256)) for _ in range(2400 * 1800)])
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def test_calidad_medio_y_bajo_pesan_menos_que_el_original_sin_zip(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    for i in range(3):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg_pesada(i), prefijo="P2026", numero=1)

    pesos = {c: len(marketing.construir_informe(s, "P2026", 1, calidad=c).pdf) for c in ("original", "medio", "bajo")}

    assert pesos["bajo"] < pesos["medio"] < pesos["original"]
    assert marketing.construir_informe(s, "P2026", 1).pdf == marketing.construir_informe(s, "P2026", 1, calidad="original").pdf
    medio = marketing.construir_informe(s, "P2026", 1, calidad="medio").pdf
    assert medio.startswith(b"%PDF") and not medio.startswith(b"PK")
    assert len(PdfReader(io.BytesIO(medio)).pages) == 2  # mismas hojas, solo fotos más livianas
    with pytest.raises(ff.FotoFuenteError):
        marketing.construir_informe(s, "P2026", 1, calidad="ultra")


def test_opciones_peso_solo_ofrece_versiones_mas_livianas(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    for i in range(3):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg_pesada(i), prefijo="P2026", numero=1)

    opciones = marketing.opciones_peso(s, "P2026", 1)

    assert [o["calidad"] for o in opciones] == ["original", "medio", "bajo"]
    assert opciones[0]["bytes"] > opciones[1]["bytes"] > opciones[2]["bytes"]
    real = len(marketing.construir_informe(s, "P2026", 1).pdf)
    assert abs(opciones[0]["bytes"] - real) / real < 0.15  # estimación razonable del original


def test_api_informe_opciones_y_calidad(client, cfg, tmp_path):  # noqa: F811
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    s = _escenario(cfg, tmp_path)
    for i in range(2):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg_pesada(i), prefijo="P2026", numero=1)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        for informe in ("marketing", "calidad"):
            r = client.get(f"/api/fotos-fuentes/packing/P2026/1/informe-opciones?informe={informe}")
            assert r.status_code == 200, r.text
            op = r.json()["data"]["opciones"]
            assert op[0]["calidad"] == "original" and all(o["bytes"] < op[0]["bytes"] for o in op[1:])
        chico = client.get("/api/fotos-fuentes/packing/P2026/1/informe-marketing?calidad=bajo")
        grande = client.get("/api/fotos-fuentes/packing/P2026/1/informe-marketing")
        assert len(chico.content) < len(grande.content)
        assert client.get("/api/fotos-fuentes/packing/P2026/1/informe-marketing?calidad=zip").status_code == 400
        assert client.get("/api/fotos-fuentes/packing/P2026/1/informe-opciones?informe=otro").status_code == 400
        cal = client.get("/api/fotos-fuentes/packing/P2026/1/informe?calidad=medio")
        assert cal.status_code == 200 and cal.content.startswith(b"%PDF")
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)
