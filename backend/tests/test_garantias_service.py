"""Sistema de Garantías, solo lectura (2026-11-25). Sin red: httpx.MockTransport imita sus páginas."""
from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.services import garantias_service as g

OT = """<form><input name="estado" value="EN PROCESO"><input name="OTtecnico" value="JPEREZ">
<input name="DocOrigen" value="TK0000007866"><input name="sku" value="6900123"><input name="descripcion" value="TALADRO  13MM">
<input name="Marca" value="SAFARI"><input name="Modelo" value="TH308268"><input name="Cantidad" value="1">
<input name="ruc" value="20123456789"><input name="celular" value="999888777"><input name="direccion" value="AV. X 123">
<textarea name="Problema">No enciende
 al presionar</textarea><textarea name="Solucion"></textarea>
<select name="TipoSolucion"><option value="">Seleccionar Opción</option></select></form>
<table><tbody id="Resul-Cot"><tr><td>10016</td><td>221308-CB CEPILLO DE CARBON</td><td>2</td><td>1</td><td>5</td>
<td>10</td><td>10</td><td><i></i></td><td><i></i></td></tr></tbody></table>"""

TK = """<input name="estado" value="ABIERTO"><input name="OrdenServicio" value="OT0000003064"><input name="sku" value="6900123">
<input name="descripcion" value="TALADRO"><select name="tipoSolicitud"><option value="">Seleccionar Opción</option>
<option selected value="2">GARANTIA</option></select><select name="TipoSolucion"><option value="">Seleccionar Opción</option>
<option value="1">Cambio</option><option selected value="3">Envio Respuesto</option></select>
<textarea name="problema">Carbones gastados</textarea>"""
VACIA = '<input name="sku" value=""><input name="descripcion" value="">'


def _ajustes(url="http://garantias.test/garantias"):
    return SimpleNamespace(GARANTIAS_URL=url, GARANTIAS_USUARIO="lector", GARANTIAS_PASSWORD=SecretStr("clave"))


@pytest.fixture
def servidor(monkeypatch):
    """Sesión por cookie como el sistema real: sin cookie, 302 al inicio; el login la entrega."""
    pedidos: list[httpx.Request] = []
    paginas = {("OrdenTrabajoV.php", "0000003064"): OT, ("modificar.php", "0000007866"): TK}

    def responder(req: httpx.Request) -> httpx.Response:
        pedidos.append(req)
        if req.url.path.endswith("/php/login.php"):
            ok = b"usuario=lector" in req.content and b"password=clave" in req.content
            return httpx.Response(302, headers={"location": "../inicio.php", **({"set-cookie": "PHPSESSID=abc; path=/"} if ok else {})})
        if "PHPSESSID=abc" not in req.headers.get("cookie", ""):
            return httpx.Response(302, headers={"location": "../garantias/index.php"})
        return httpx.Response(200, text=paginas.get((req.url.path.rsplit("/", 1)[-1], req.url.params["tk"]), VACIA))

    monkeypatch.setattr(g, "_cliente", None)
    monkeypatch.setattr(g, "_cache", {})
    monkeypatch.setattr(g, "_nuevo_cliente", lambda: httpx.Client(transport=httpx.MockTransport(responder), follow_redirects=False))
    return pedidos


def test_ot_entra_una_vez_y_lee_solo_lo_del_producto_y_sus_repuestos(servidor):
    ot = g.consultar(_ajustes(), "OT", "OT3064")
    assert ot == {
        "tipo": "OT", "numero": "OT0000003064", "estado": "EN PROCESO", "tecnico": "JPEREZ", "ticket": "TK0000007866",
        "sku": "6900123", "producto": "TALADRO 13MM", "marca": "SAFARI", "modelo": "TH308268", "cantidad": "1",
        "problema": "No enciende al presionar", "solucion": "", "fecha": "",
        "repuestos": [{"codigo": "10016", "descripcion": "221308-CB CEPILLO DE CARBON", "cantidad": "2"}],
    }
    assert not {"20123456789", "999888777", "AV. X 123"} & set(map(str, ot.values()))  # nunca datos del cliente
    # Sin sesión -> login -> reintento; nada más que GET salvo el login.
    assert [(r.method, r.url.path.rsplit("/", 1)[-1]) for r in servidor] == [
        ("GET", "OrdenTrabajoV.php"), ("POST", "login.php"), ("GET", "OrdenTrabajoV.php")]
    g.consultar(_ajustes(), "OT", "3064")  # mismo número: del caché de 1 minuto
    assert len(servidor) == 3


def test_tk_lee_la_opcion_elegida_de_cada_lista_y_no_existe_es_none(servidor):
    tk = g.consultar(_ajustes(), "TK", "TK7866")
    assert tk["tipo_solicitud"] == "GARANTIA" and tk["tipo_solucion"] == "Envio Respuesto" and tk["ot"] == "OT0000003064"
    assert tk["problema"] == "Carbones gastados" and "repuestos" not in tk
    assert g.consultar(_ajustes(), "TK", "123") is None
    assert g.consultar(_ajustes(), "TK", "sin numero") is None
    assert all(r.method == "GET" for r in servidor if not r.url.path.endswith("/php/login.php"))


def test_apagado_caido_o_sin_usuario_no_rompe_nada(servidor, monkeypatch):
    with pytest.raises(g.GarantiasNoDisponible, match="no está configurada"):
        g.consultar(_ajustes(url=""), "OT", "3064")
    with pytest.raises(g.GarantiasNoDisponible, match="No se pudo entrar"):
        g.consultar(SimpleNamespace(**{**vars(_ajustes()), "GARANTIAS_PASSWORD": SecretStr("mala")}), "OT", "3064")

    def caido(_req):
        raise httpx.ConnectTimeout("lento")
    monkeypatch.setattr(g, "_cliente", httpx.Client(transport=httpx.MockTransport(caido)))
    with pytest.raises(g.GarantiasNoDisponible, match="no responde"):
        g.consultar(_ajustes(), "TK", "7866")


# --- Guía de repuestos: cliente leído con el usuario de quien exporta (2026-12-01) ----------------
TK_CLIENTE = """<input name="CodCliente" value="10123456781"><input name="RazonSocial" value="CLIENTE DE PRUEBA UNO">
<input name="sku" value="25471"><input name="OrdenServicio" value="OT0000002893">
<select name="tecnico"><option value="">Seleccionar Opción</option><option value="1">Tecnico Uno</option></select>"""
OT_CON_TECNICO = """<input name="CodCliente" value="10123456781"><input name="sku" value="25471">
<select name="OTtecnico"><option value="">Seleccionar Opción</option><option selected value="1">Tecnico Uno</option></select>"""
OT_SIN_TECNICO = """<input name="CodCliente" value="40000001"><input name="RazonSocial" value="CLIENTE DE PRUEBA TRES">
<input name="sku" value="19243"><select name="OTtecnico"><option selected value="9">Sin Tecnico</option></select>"""
PR_CLIENTE = """<input name="Profor" value="PR0000000317"><input name="CodCliente" value="10987654321">
<input name="RazonSocial" value="CLIENTE DE PRUEBA DOS"><input name="sku" value="23956">"""


def test_guia_entra_una_vez_con_su_usuario_y_trae_cliente_y_tecnico(monkeypatch):
    from app.services.garantias_ot_service import UsuarioRechazado

    pedidos: list[httpx.Request] = []
    paginas = {("modificar.php", "0000007653"): TK_CLIENTE, ("OrdenTrabajoV.php", "0000002893"): OT_CON_TECNICO,
               ("OrdenTrabajoV.php", "0000002985"): OT_SIN_TECNICO, ("proformaV.php", "0000000317"): PR_CLIENTE}

    def responder(req: httpx.Request) -> httpx.Response:
        pedidos.append(req)
        if req.url.path.endswith("/php/login.php"):
            ok = b"usuario=jserna" in req.content and b"password=suya" in req.content
            return httpx.Response(302, headers={"location": "../inicio.php", "set-cookie": "PHPSESSID=j; path=/"} if ok
                                  else {"location": "../index.php?ps=error"})
        if "PHPSESSID=j" not in req.headers.get("cookie", ""):
            return httpx.Response(302, headers={"location": "../garantias/index.php"})
        return httpx.Response(200, text=paginas.get((req.url.path.rsplit("/", 1)[-1], req.url.params["tk"]), VACIA))

    monkeypatch.setattr(g, "_cliente_guia", lambda: httpx.Client(transport=httpx.MockTransport(responder),
                                                                  follow_redirects=False))
    base = "http://garantias.test/garantias/"
    assert g.clientes(base, "jserna", "suya", ["TK7653", "PR317", "OT2985", "TK9999"]) == {
        "TK7653": {"documento": "10123456781", "razon_social": "CLIENTE DE PRUEBA UNO", "tecnico": "Tecnico Uno"},
        "PR317": {"documento": "10987654321", "razon_social": "CLIENTE DE PRUEBA DOS", "tecnico": ""},
        "OT2985": {"documento": "40000001", "razon_social": "CLIENTE DE PRUEBA TRES", "tecnico": ""},
        "TK9999": None,
    }
    assert [p.method for p in pedidos].count("POST") == 1 and all(p.method == "GET" for p in pedidos[1:])
    with pytest.raises(UsuarioRechazado):
        g.clientes(base, "jserna", "mala", ["TK7653"])
    with pytest.raises(g.GarantiasNoDisponible):
        g.clientes("", "jserna", "suya", ["TK7653"])
