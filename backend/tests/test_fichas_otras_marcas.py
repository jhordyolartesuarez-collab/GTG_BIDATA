"""Fichas de otras marcas (2026-12-03): nota y fotos por packing, sin TOGroup. Todo en
tmp_path: nada toca los archivos ni la base reales."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

from app.services import control_packing_service as control
from app.services import copilot_bridge_service as bridge
from app.services import fichas_otras_marcas_service as otras
from app.services import foto_fuentes_service as ff
from app.services import history_db, zk_consulta_service
from app.services import togroup_pipeline_service as pipeline
from app.services.togroup_prompt_parser import parsear_respuesta_copilot
from app.services.togroup_response_normalizer import normalizar_etiquetas_sin_salto_de_linea
from tests.test_foto_fuentes import _con_packing_source, _jpg, cfg, sin_minimo_de_fotos  # noqa: F401
from tests.test_zk_consulta_service import build_zk

FICHA = (
    "ESPECIFICACIONES:\nVoltaje;220 V\nAPLICACION:\na\nRECOMENDACION:\nb\nOBSERVACION:\nc\n"
    "ACCESORIOS:\n1 llave\nEMPAQUE:\nCaja de color\nMEDIDA:\n10x10x10 cm\nPESO:\n2,1 kg"
)


@pytest.fixture
def s(cfg, tmp_path, monkeypatch):  # noqa: F811
    def fila(codigo, marca, familia="FAM"):
        return [codigo, f"S-{codigo}", f"Producto {codigo}", marca, familia, "SUB", "MAQ", "01", "VIGENTE"]

    zk = tmp_path / "zk.xlsx"
    build_zk(zk, total_zk_rows=[fila("ZX-9001", "SAFARI"), fila("ZX-9002", "BOSCH"), fila("ZX-9003", "TOTAL"),
                                fila("ZX-9004", "SAFARI", "REPUESTOS")], sistemas_rows=[])
    zk_consulta_service.invalidate_cache()
    s = _con_packing_source(cfg.model_copy(update={"ZK_PATH": zk}), tmp_path, "P2026", 98,
                            ["ZX-9001", "ZX-9002", "ZX-9003", "ZX-9004"])
    # La base de productos: vacía (todo «no está») salvo lo que cada prueba ponga.
    monkeypatch.setattr(otras.excel_reader, "get_bd_productos_cache",
                        lambda settings: SimpleNamespace(index_modelo={}, rows=[], column_map=None))
    monkeypatch.setattr(control, "tablero", lambda settings: [
        {"packing_id": f"P2026-{n}", "prefijo": "P2026", "numero": n, "emp": "SF", "proveedor": "X",
         "fecha_descarga": None, "estado": estado, "en_sistema": True}
        for n, estado in ((98, "Revisado CC"), (99, "En revisión"))])
    ff._RED.clear()
    return s


def _foto(s, modelo, tipo, color="red", numero=98):
    ff.agregar(s, "PACKING", modelo, tipo, _jpg(color), prefijo="P2026", numero=numero)
    ff._RED.clear()


def _escoger(s, modelo, **tipos):
    """`_escoger(s, "M", ALLI=[0])`: escoge esas posiciones."""
    grupos = otras.detalle(s, "P2026", 98, modelo)["grupos"]
    otras.guardar(s, "P2026", 98, modelo, usuario="J", fotos={
        t: [{"p": grupos[t][i]["packing_id"], "v": grupos[t][i]["v"]} for i in indices]
        for t, indices in tipos.items()})


def test_lista_solo_otras_marcas_sin_ficha_y_con_fotos(s):
    _foto(s, "ZX-9001", "ALLI")
    r = otras.lista(s, "P2026", 98)
    assert [m["modelo"] for m in r["modelos"]] == ["ZX-9001"]
    assert r["sin_fotos"] == ["ZX-9002"] and r["de_togroup"] == 1  # el repuesto no cuenta en nada
    assert r["modelos"][0]["estado"] == "FALTA" and r["modelos"][0]["motivo"] == "NO_ESTA"
    assert [p["packing_id"] for p in otras.packings(s)] == ["P2026-98"]


def test_guardar_una_cosa_no_pisa_la_otra_y_la_foto_borrada_deja_de_estar_escogida(s):
    _foto(s, "ZX-9001", "ALLI", "red")
    _foto(s, "ZX-9001", "ALLI", "blue")
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", nota="220v 800w")
    _escoger(s, "ZX-9001", ALLI=[1])
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", peso="2.1")
    d = otras.detalle(s, "P2026", 98, "ZX-9001")
    assert (d["nota"], d["peso"], d["faltan"]) == ("220v 800w", "2.1", [])
    assert [f["escogida"] for f in d["grupos"]["ALLI"]] == [False, True]
    ff.eliminar(s, "PACKING", "ZX-9001", "ALLI", 1, prefijo="P2026", numero=98)
    assert otras.detalle(s, "P2026", 98, "ZX-9001")["faltan"] == ["foto de producto"]


def test_peso_y_medida_salen_de_lo_que_midio_cca_hasta_que_alguien_los_cambia(s):
    _foto(s, "ZX-9001", "ALLI")
    ff.guardar_medidas(s, "PACKING", "ZX-9001", peso_kg="2,1", medidas="28x24x8", usuario="C",
                       prefijo="P2026", numero=98)
    d = otras.detalle(s, "P2026", 98, "ZX-9001")
    assert (d["peso"], d["medida"]) == ("2.1", "28 x 24 x 8")
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", peso="")
    assert otras.detalle(s, "P2026", 98, "ZX-9001")["peso"] == ""


def test_packing_anterior_presta_fotos_sin_copiarlas(s):
    _foto(s, "ZX-9001", "ALLI", numero=98)
    _foto(s, "ZX-9001", "ESPEC", numero=88)
    otras.guardar(s, "P2026", 88, "ZX-9001", usuario="J", nota="vieja")
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", nota="mía")
    d = otras.detalle(s, "P2026", 98, "ZX-9001")
    assert [(a["packing_id"], a["nota"], a["fotos"]["ESPEC"]) for a in d["anteriores"]] == [("P2026-88", "vieja", 1)]
    d = otras.traer(s, "P2026", 98, "ZX-9001", usuario="J", desde="P2026-88", grupos=["ESPEC"], con_nota=True)
    assert d["nota"] == "mía\n\nvieja"
    assert [(f["packing_id"], f["escogida"]) for f in d["grupos"]["ESPEC"]] == [("P2026-88", True)]
    # Prestadas: la carpeta del packing nuevo sigue sin fotos de especificaciones.
    assert ff._fotos(s.BIGDATA_DIR / "PACKING" / "P2026-98" / "ZX-9001", "ESPEC") == []
    d = otras.traer(s, "P2026", 98, "ZX-9001", usuario="J", desde="P2026-88", grupos=[], con_nota=True,
                    reemplazar_nota=True)
    assert d["nota"] == "vieja"


def test_enviar_manda_solo_lo_escogido_y_lo_pone_en_la_cola(s):
    for color in ("red", "blue", "green"):
        _foto(s, "ZX-9001", "ALLI", color)
    _foto(s, "ZX-9001", "ESPEC", numero=88)
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", nota="220v\n800w", peso="2.1", medida="28 x 24 x 8")
    with pytest.raises(otras.FichaOtrasMarcasError):  # falta la foto de producto
        otras.enviar(s, "P2026", 98, ["ZX-9001"], usuario="J")
    _escoger(s, "ZX-9001", ALLI=[0, 2])
    otras.traer(s, "P2026", 98, "ZX-9001", usuario="J", desde="P2026-88", grupos=["ESPEC"], con_nota=False)
    r = otras.enviar(s, "P2026", 98, ["ZX-9001", "ZX-9002"], usuario="J")
    assert r["enviados"] == 1 and [o["modelo"] for o in r["omitidos"]] == ["ZX-9002"]

    with history_db.session(s.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, r["batch_id"], "ZX-9001")
        # No cuenta como scrapeado ni como último lote de la otra pestaña.
        assert history_db.list_togroup_items_scrapeados_por_modelo(conn, "ZX-9001") == []
        assert history_db.get_ultimo_togroup_batch(conn) is None
    assert (item["estado"], item["copilot_queue_enabled"], item["peso"], item["medida"]) == (
        "ESPERANDO_COPILOT", 1, "2,1 kg", "28x24x8 cm")
    fuentes = json.loads(item["fuentes_json"])
    adjuntos = bridge._resolver_adjuntos_del_item(s, "ZX-9001", fuentes)
    assert [(a.nombre, len(PdfReader(str(a.ruta)).pages)) for a in adjuntos] == [
        ("ZX-9001_ALLI.pdf", 2), ("ZX-9001_ESPEC.pdf", 1)]
    prompt = pipeline.obtener_prompt(s, r["batch_id"], "ZX-9001")["prompt"]
    assert "220v\n800w\nPeso confirmado: 2,1 kg\nMedida confirmada: 28x24x8 cm" in prompt
    assert "MEDIDA:" in prompt and "MANUAL NO DISPONIBLE" in prompt
    # Re-preparar nunca cambia lo que escogió la persona.
    pipeline.repreparar_con_version(s, r["batch_id"], "ZX-9001", version="custom")
    assert pipeline.obtener_fuentes(s, r["batch_id"], "ZX-9001")["fuentes"]["imagen"]["ruta_relativa"] \
        == fuentes["imagen"]["ruta_relativa"]
    # Ya está en la IA: no se arma dos veces.
    assert otras.lista(s, "P2026", 98)["modelos"][0] | {"estado": "EN_IA", "en_cola": True}         == otras.lista(s, "P2026", 98)["modelos"][0]
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, r["batch_id"], "ZX-9001", estado="PROCESANDO_COPILOT")
    m = otras.lista(s, "P2026", 98)["modelos"][0]
    assert (m["estado"], m["en_cola"]) == ("EN_IA", False)
    with pytest.raises(otras.FichaOtrasMarcasError, match="Ya está en la IA"):
        otras.enviar(s, "P2026", 98, ["ZX-9001"], usuario="J")


def test_no_se_envia_un_packing_que_cca_no_termino(s):
    with pytest.raises(otras.FichaOtrasMarcasError, match="todavía no termina"):
        otras.enviar(s, "P2026", 99, ["ZX-9001"], usuario="J")


def test_respuesta_llena_lo_vacio_y_respeta_lo_confirmado(s):
    _foto(s, "ZX-9001", "ALLI")
    _escoger(s, "ZX-9001", ALLI=[0])
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", nota="220v", peso="9")
    batch = otras.enviar(s, "P2026", 98, ["ZX-9001"], usuario="J")["batch_id"]
    bridge._aplicar_respuesta(s, batch, "ZX-9001", "ZX-9001", FICHA, 0, None)
    with history_db.session(s.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, batch, "ZX-9001")
    assert (item["estado"], item["peso"], item["medida"], item["empaque"]) == (
        "LISTO", "9 kg", "10x10x10 cm", "Caja de color")
    assert otras.lista(s, "P2026", 98)["modelos"][0]["estado"] == "LISTA"


@pytest.mark.parametrize("url,reserva", [("gemini://" + "a" * 32, False), ("https://m365.cloud.microsoft/chat/x", True)])
def test_una_pregunta_solo_para_la_cola_si_hay_una_sesion_que_cuidar(s, monkeypatch, url, reserva):
    monkeypatch.setattr(bridge, "_workers", {})
    _foto(s, "ZX-9001", "ALLI")
    _escoger(s, "ZX-9001", ALLI=[0])
    otras.guardar(s, "P2026", 98, "ZX-9001", usuario="J", nota="220v")
    batch = otras.enviar(s, "P2026", 98, ["ZX-9001"], usuario="J")["batch_id"]
    bridge._aplicar_respuesta(s, batch, "ZX-9001", "ZX-9001", "AUDITORIA:\n¿110 o 220 V?", 0, url)
    assert otras.lista(s, "P2026", 98)["modelos"][0]["estado"] == "DECIDE"
    assert (bridge._estado(0).reservado_para is not None) is reserva


def test_medida_y_peso_solo_son_etiquetas_en_otras_marcas():
    r = parsear_respuesta_copilot(FICHA, otras_marcas=True)
    assert (r.medida, r.peso, r.empaque) == ("10x10x10 cm", "2,1 kg", "Caja de color")
    assert parsear_respuesta_copilot(FICHA.replace("2,1 kg", "NO APLICA"), otras_marcas=True).peso is None
    assert parsear_respuesta_copilot(FICHA.replace("2,1 kg", ""), otras_marcas=True).peso is None
    # TOTAL y JADEVER, igual que siempre: «PESO:» ahí es texto de la sección anterior.
    assert parsear_respuesta_copilot(FICHA).peso is None
    pegado = "EMPAQUE: Caja PESO: 2 kg"
    assert normalizar_etiquetas_sin_salto_de_linea(pegado)[0] == pegado
    assert normalizar_etiquetas_sin_salto_de_linea(pegado, otras_marcas=True)[0] == "EMPAQUE: Caja \nPESO: 2 kg"
