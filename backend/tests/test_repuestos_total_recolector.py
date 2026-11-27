"""Recolector AMS/togroup con un navegador FALSO (sin Selenium ni Chrome real):
valida la orquestación y el formato de fila, NO los selectores reales."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.services import repuestos_total_recolector as rec
from app.services import repuestos_total_service as svc

AMS_OK = {"ro": ["TP-1", "Estator", "PCS", "0,81 kg", "Yes"], "cargando": False,
          "filas": [["", "", ""], ["", "TWLC1256", "ROUTER", "TWLC1256-SP-55"]]}
MODAL = "Número de parte\nNúmero de repuesto\nCódigo\nTP-1\nR1\nTWLC1256"


class Navegador:
    """Responde cada función de repuestos_total_dom.js desde un dict (valor o callable)."""

    def __init__(self, respuestas):
        self.r = respuestas
        self.current_url = ""
        self.window_handles = ["ams", "tg"]
        self.switch_to = SimpleNamespace(window=lambda h: None)

    def get(self, url):
        self.current_url = url

    def execute_script(self, script, *args):
        nombre = re.search(r"return (\w+)\.apply", script)[1]
        v = self.r[nombre]
        return v(*args) if callable(v) else v


def _respuestas(**cambios):
    lecturas = iter([{"ro": [], "cargando": False, "filas": []}])
    base = {
        "amsPreparar": {"ok": True},
        "amsLeer": lambda: next(lecturas, AMS_OK),
        "amsBuscar": {"ok": True},
        "tgInstalarGancho": True,
        "tgListaClic": lambda codigo: {"ok": codigo == "TWLC1256", "n": 0},  # el EQUIPO de AMS, no el repuesto
        "tgListaCaptura": {"cap": "/part/123"},
        "tgListaEstado": {"cargando": False, "login": False, "vacio": False},
        "tgProductoBuscar": {"ok": True},
        "tgProductoFilas": {"hay": True, "n": 1, "total": 3, "cargando": False},
        "tgProductoCompatibleClic": {"ok": True},
        "tgModalLeer": {"texto": MODAL},
        "tgDiagnostico": {}, "amsDiagnostico": {},
        "amsCerrarAvisoClave": {"cerrado": False},
        "amsApi": {"error": "SIN_TOKEN"},  # la API se prueba aparte: acá, la vía de la página
    }
    return {**base, **cambios}


@pytest.fixture
def correr(monkeypatch):
    reloj = [0.0]
    monkeypatch.setattr(rec, "_reloj", lambda: reloj[0])
    monkeypatch.setattr(rec, "_dormir", lambda s: reloj.__setitem__(0, reloj[0] + s))
    monkeypatch.setattr(rec, "_nav", None)

    def _correr(respuestas, modelos=("TWLC1256-SP-55",), settings=None):
        nav = Navegador(respuestas)
        monkeypatch.setattr(rec, "_crear_navegador", lambda s: (nav, "ams", "tg"))
        rec._estado.update(corriendo=True, parar=False, total=len(modelos), hechos=0, filas=[], fallos=[], avisos=[])
        rec._correr(settings or SimpleNamespace(), list(modelos))
        return rec.estado()

    return _correr


def test_arma_la_fila_que_generar_acepta_con_descripcion_de_zk(correr):
    e = correr(_respuestas())
    assert e["fallos"] == [] and not e["corriendo"]
    assert e["filas"] == [
        "TWLC1256-SP-55\t\tTP-1\tPCS\t0.81\tYes\tTWLC1256;ROUTER\t"
        "Número de parte|Número de repuesto|Código|TP-1|R1|TWLC1256"]
    entradas, errores = svc.parsear_tsv(e["filas"][0], lambda m: "STATOR P/RANIRADORA TWLC1256")
    assert errores == [] and entradas[0].numero_parte == "TP-1"


def test_sin_resultados_en_togroup_da_fila_sin_compatibles_y_aviso(correr):
    e = correr(_respuestas(tgListaClic={"ok": False, "n": 0},
                           tgListaEstado={"cargando": False, "login": False, "vacio": True}))
    assert e["filas"][0].endswith("\tTWLC1256;ROUTER\t")
    assert "No está en togroup" in e["avisos"][0]["motivo"]


def test_togroup_sin_evidencia_no_da_fila(correr):
    e = correr(_respuestas(tgListaClic={"ok": False, "n": 0}))
    assert e["filas"] == [] and "revisá este modelo a mano" in e["fallos"][0]["motivo"]


def test_login_pedido_corta_toda_la_recoleccion(correr):
    e = correr(_respuestas(amsPreparar={"ok": False},
                           tgListaEstado={"cargando": False, "login": True, "vacio": False}),
               modelos=("A", "B"))
    assert len(e["fallos"]) == 1 and "AMS pide iniciar sesión" in e["fallos"][0]["motivo"]
    assert e["hechos"] == 0


def test_peso_en_otra_unidad_no_se_adivina():
    with pytest.raises(rec.Fallo, match="Peso de AMS no reconocido"):
        rec.interpretar_campos_ams(["TP-1", "x", "PCS", "810 g", "Yes"])


def test_todas_las_funciones_llamadas_existen_en_el_js():
    llamadas = set(re.findall(r'_js\(d, "(\w+)"', open(rec.__file__, encoding="utf-8").read()))
    assert llamadas and all(f"function {n}(" in rec._DOM_JS for n in llamadas)
    assert "export " not in rec._DOM_JS


_get_original = Navegador.get


def test_con_credenciales_inicia_sesion_sola_y_reintenta(correr):
    """AMS pide login: con REPUESTOS_AMS_* en settings completa usuario/clave,
    pulsa entrar y el modelo sale igual; la clave nunca va al estado."""
    from pydantic import SecretStr

    escrito, sesion = {}, {"ok": False}

    class Campo:
        def __init__(self, sel):
            self.sel = sel

        def clear(self):
            pass

        def send_keys(self, v):
            escrito[self.sel] = v

        def click(self):
            sesion["ok"] = True

    r = _respuestas(amsPreparar=lambda: {"ok": sesion["ok"]},
                    tgListaEstado=lambda: {"cargando": False, "login": not sesion["ok"], "vacio": False})
    Navegador.find_element = lambda self, by, sel: Campo(sel)
    Navegador.get = lambda self, url: setattr(self, "current_url", url if sesion["ok"] else "https://ams/#/user/login")
    try:
        e = correr(r, settings=SimpleNamespace(REPUESTOS_AMS_USUARIO="u", REPUESTOS_AMS_PASSWORD=SecretStr("clave")))
    finally:
        del Navegador.find_element
        Navegador.get = _get_original
    assert escrito == {"input[id$='_username']": "u", "input[id$='_password']": "clave"}
    assert e["fallos"] == [] and len(e["filas"]) == 1
    assert "clave" not in repr(e)


def test_chrome_nuevo_pide_sesion_en_ams_y_en_togroup_y_sale_igual(correr):
    """Lote 45a883f8 (2026-11-27): tras reiniciar el backend el Chrome del recolector abre
    sin sesión en los DOS sitios. Entraba a AMS, el reintento chocaba con el login de
    togroup y se cortaba todo el lote sin especificaciones."""
    from pydantic import SecretStr

    sesion = {"AMS": False, "togroup": False}

    def sitio(url):
        return "AMS" if url.startswith("https://ams") else "togroup"

    class Campo:
        def __init__(self, nav):
            self.nav = nav

        def clear(self):
            pass

        def send_keys(self, v):
            pass

        def click(self):
            sesion[sitio(self.nav.current_url)] = True

    nav = {}
    r = _respuestas(amsPreparar=lambda: {"ok": sesion["AMS"]},
                    tgListaClic=lambda codigo: {"ok": sesion["togroup"] and codigo == "TWLC1256", "n": 0},
                    tgListaEstado=lambda: {"cargando": False, "vacio": False,
                                           "login": not sesion[sitio(nav["d"].current_url)]})

    def get(self, url):
        nav["d"] = self
        self.current_url = "https://ams/#/user/login" if sitio(url) == "AMS" and not sesion["AMS"] else url

    Navegador.find_element = lambda self, by, sel: Campo(self)
    Navegador.get = get
    try:
        e = correr(r, settings=SimpleNamespace(
            REPUESTOS_AMS_USUARIO="u", REPUESTOS_AMS_PASSWORD=SecretStr("x"),
            REPUESTOS_TOGROUP_USUARIO="u", REPUESTOS_TOGROUP_PASSWORD=SecretStr("x")))
    finally:
        del Navegador.find_element
        Navegador.get = _get_original
    assert e["fallos"] == [] and len(e["filas"]) == 1
    assert sesion == {"AMS": True, "togroup": True}


def test_credenciales_malas_cortan_como_sin_credenciales(correr):
    from pydantic import SecretStr

    class Campo:
        def clear(self):
            pass

        def send_keys(self, v):
            pass

        def click(self):
            pass  # la página sigue pidiendo login

    r = _respuestas(amsPreparar={"ok": False},
                    tgListaEstado={"cargando": False, "login": True, "vacio": False})
    Navegador.find_element = lambda self, by, sel: Campo()
    try:
        e = correr(r, modelos=("A", "B"),
                   settings=SimpleNamespace(REPUESTOS_AMS_USUARIO="u", REPUESTOS_AMS_PASSWORD=SecretStr("x")))
    finally:
        del Navegador.find_element
    assert len(e["fallos"]) == 1 and "AMS pide iniciar sesión" in e["fallos"][0]["motivo"]
    assert e["hechos"] == 0


def test_aviso_de_cambiar_contrasena_de_ams_se_cierra_y_sigue(correr):
    """AMS pide cambiar la contraseña al entrar y el aviso tapa la página: se cierra
    (Cancel, en el JS) antes de buscar, y el modelo sale igual."""
    aviso = {"abierto": True}

    def cerrar():
        cerrado, aviso["abierto"] = aviso["abierto"], False
        return {"cerrado": cerrado}

    e = correr(_respuestas(amsCerrarAvisoClave=cerrar, amsPreparar=lambda: {"ok": not aviso["abierto"]}))
    assert e["fallos"] == [] and len(e["filas"]) == 1


def test_un_campo_de_contrasena_que_no_es_el_login_de_ams_no_recibe_credenciales(correr):
    """Fuera de #/user/login (p. ej. el aviso de cambiar contraseña) nunca se escribe la clave."""
    from pydantic import SecretStr

    Navegador.find_element = lambda self, by, sel: pytest.fail("no debía tocar ningún campo")
    try:
        e = correr(_respuestas(amsPreparar={"ok": False},
                               tgListaEstado={"cargando": False, "login": True, "vacio": False}),
                   settings=SimpleNamespace(REPUESTOS_AMS_USUARIO="u", REPUESTOS_AMS_PASSWORD=SecretStr("x")))
    finally:
        del Navegador.find_element
    assert "AMS pide iniciar sesión" in e["fallos"][0]["motivo"]


def test_togroup_pide_verificar_dispositivo_corta_con_mensaje_claro(correr):
    """Tras la clave, togroup lleva a /user/check (captcha + código por correo): nunca se
    automatiza; se corta diciendo qué hacer."""
    from pydantic import SecretStr

    class Campo:
        def clear(self):
            pass

        def send_keys(self, v):
            pass

        def click(self):
            nav_actual.current_url = "https://web.togroup.com/user/check/ABC"

    nav_actual = None
    original = Navegador.__init__

    def init(self, r):
        nonlocal nav_actual
        original(self, r)
        nav_actual = self

    Navegador.__init__ = init
    Navegador.find_element = lambda self, by, sel: Campo()
    try:
        e = correr(_respuestas(tgListaClic={"ok": False, "n": 0},
                               tgListaEstado=lambda: {"cargando": False, "vacio": False,
                                                      "login": "/user/check" not in nav_actual.current_url}),
                   settings=SimpleNamespace(REPUESTOS_TOGROUP_USUARIO="u", REPUESTOS_TOGROUP_PASSWORD=SecretStr("x")))
    finally:
        Navegador.__init__ = original
        del Navegador.find_element
    assert len(e["fallos"]) == 1 and "verificar este dispositivo" in e["fallos"][0]["motivo"]


def test_togroup_check_que_llega_con_retraso_igual_se_detecta(correr):
    """La página sigue en /user/login un momento después de enviar la clave y recién
    después pasa a /user/check: se espera esa navegación antes de decidir."""
    from pydantic import SecretStr

    urls = iter(["https://web.togroup.com/user/login"] * 3)
    estado = {"enviado": False}

    class Nav(Navegador):
        @property
        def current_url(self):
            if estado["enviado"]:
                return next(urls, "https://web.togroup.com/user/check/XYZ")
            return self._url

        @current_url.setter
        def current_url(self, v):
            self._url = v

    class Campo:
        def clear(self):
            pass

        def send_keys(self, v):
            pass

        def click(self):
            estado["enviado"] = True

    Nav.find_element = lambda self, by, sel: Campo()
    original = Navegador
    globals()["Navegador"] = Nav  # el fixture `correr` construye el navegador con este nombre
    try:
        e = correr(_respuestas(tgListaClic={"ok": False, "n": 0},
                               tgListaEstado=lambda: {"cargando": False, "vacio": False, "login": not estado["enviado"]}),
                   settings=SimpleNamespace(REPUESTOS_TOGROUP_USUARIO="u", REPUESTOS_TOGROUP_PASSWORD=SecretStr("x")))
    finally:
        globals()["Navegador"] = original
    assert len(e["fallos"]) == 1 and "verificar este dispositivo" in e["fallos"][0]["motivo"]


# --------------------------------------------------------------------------
# Vía API (2026-11-26): respuestas con la forma real, recortadas, de la 2.a
# corrida de prueba; lo esperado es lo que dio la página para esos repuestos.
# --------------------------------------------------------------------------

def _ams_json(**data):
    base = {"fittingPartNo": "AA048S00050", "fittingName": "Stator", "unit": 1, "netWeight": 0.81, "isEasyDamage": 1,
            "fittingDetailPage": {"total": 1, "list": [
                {"productNo": "TWLC1256", "productName": "Cortadora De Cerámica", "fittingNo": "TWLC1256-SP-55"}]}}
    return {"code": "0", "message": "Successful operation", "data": {**base, **data}}


def _partes(*shareparts, parts_no="TWLC1256-SP-55"):
    fila = {"item_no": "AA048S00050", "parts_no": parts_no, "is_easy_damage": 0, "net_weight": 0.81,
            "shareparts": [{"item_no": "AA048S00050", "parts_no": r, "product_no": c} for r, c in shareparts]}
    return {"result": "SUCCESS", "info": {"partsList": [{"item_no": "X", "parts_no": "OTRO-SP-1", "shareparts": []}, fila]}}


COMPAT_TWLC = ("Número de parte|Número de repuesto|Código|AA048S00050|TWLC1256-SP-55|TG11512526-SP-33|"
               "TG11515026-SP-33|TWLC1256|TG11512526|TG11515026")
SHARE_TWLC = (("TWLC1256-SP-55", "TWLC1256"), ("TG11512526-SP-33", "TG11512526"), ("TG11515026-SP-33", "TG11515026"))


def test_ams_por_api_da_lo_mismo_que_la_pagina():
    assert rec.interpretar_ams_api(_ams_json(), "twlc1256-sp-55") == (
        {"numero_parte": "AA048S00050", "unidad": "pcs", "peso": "0.81", "facil": "Yes"},
        "TWLC1256;Cortadora De Cerámica", 1)
    assert rec.interpretar_ams_api(_ams_json(netWeight=2.0), "TWLC1256-SP-55")[0]["peso"] == "2"


def test_ams_api_sin_el_repuesto_es_el_mismo_fallo_y_sin_esperar():
    with pytest.raises(rec.Fallo, match="AMS no encontró el repuesto"):
        rec.interpretar_ams_api(_ams_json(fittingPartNo=None, unit=None, netWeight=None, isEasyDamage=None,
                                          fittingDetailPage={"total": 0, "list": []}), "TX-SP-1")


@pytest.mark.parametrize("cambio", [{"unit": 2}, {"isEasyDamage": 0}, {"netWeight": None}, {"netWeight": "0.81"},
                                    {"fittingDetailPage": {"list": [{"productNo": "TWLC1256", "fittingNo": "OTRO"}]}}])
def test_ams_api_con_algo_no_comprobado_sigue_por_la_pagina(cambio):
    with pytest.raises(rec.SinApi):
        rec.interpretar_ams_api(_ams_json(**cambio), "TWLC1256-SP-55")
    with pytest.raises(rec.SinApi):
        rec.interpretar_ams_api({"code": "401", "data": None}, "TWLC1256-SP-55")


def test_compatibles_por_api_igual_al_modal_y_al_aviso():
    # La página pide findNewPartsList y findPartsList: la misma fila dos veces no es ambigua.
    assert rec.compat_desde_api([_partes(*SHARE_TWLC), _partes(*SHARE_TWLC)], "TWLC1256-SP-55") == (COMPAT_TWLC, None)
    solo = _partes(("TDLI206686-SP-9/12/14", "TDLI206686"), parts_no="TDLI206686-SP-9/12/14")
    assert rec.compat_desde_api([solo], "TDLI206686-SP-9/12/14") == (
        "", "togroup no muestra «Compatible» para este repuesto.")
    texto, _ = rec.compat_desde_api([_partes(*SHARE_TWLC)], "TWLC1256-SP-55")
    assert svc.parsear_modal_compatibles(texto, "AA048S00050")[1] == ("TWLC1256", "TG11512526", "TG11515026")


@pytest.mark.parametrize("respuestas", [
    [],
    [{"result": "FAIL", "info": None}],
    [_partes(*SHARE_TWLC, parts_no="OTRO-SP-2")],  # el equipo no lo lista: lo decide la página
    [_partes(*SHARE_TWLC), _partes(*SHARE_TWLC[:2])],  # dos filas distintas
    [_partes()],  # shareparts vacío
    [_partes(("OTRO-SP-9", "OTRO"))],  # solo uno, y no es este repuesto
])
def test_compatibles_por_api_sin_certeza_sigue_por_la_pagina(respuestas):
    with pytest.raises(rec.SinApi):
        rec.compat_desde_api(respuestas, "TWLC1256-SP-55")


def test_por_api_no_busca_en_las_paginas(correr):
    """Con token de AMS y registro de red, la fila sale igual sin usar los
    buscadores ni el modal (que acá fallarían)."""
    import json

    cuerpo = json.dumps(_partes(*SHARE_TWLC))
    eventos = [{"message": json.dumps({"message": m})} for m in (
        {"method": "Network.requestWillBeSent",
         "params": {"requestId": "7", "request": {"url": "https://totalwebapi.togroup.com/web/parts/findNewPartsList"}}},
        {"method": "Network.requestWillBeSent", "params": {"requestId": "8", "request": {"url": "https://x/otra"}}},
        {"method": "Network.loadingFinished", "params": {"requestId": "8"}},
        {"method": "Network.loadingFinished", "params": {"requestId": "7"}},
    )]
    lecturas = iter([[], eventos])
    Navegador.get_log = lambda self, tipo: next(lecturas, [])
    Navegador.execute_cdp_cmd = lambda self, cmd, p: {"body": cuerpo} if p["requestId"] == "7" else pytest.fail(p)
    nunca = lambda *a: pytest.fail("no debía usar la página")  # noqa: E731
    try:
        e = correr(_respuestas(amsApi={"json": _ams_json()}, amsBuscar=nunca, amsLeer=nunca,
                               tgProductoBuscar=nunca, tgProductoFilas=nunca, tgModalLeer=nunca))
    finally:
        del Navegador.get_log, Navegador.execute_cdp_cmd
    assert e["fallos"] == [] and e["avisos"] == []
    assert e["filas"] == [f"TWLC1256-SP-55		AA048S00050	pcs	0.81	Yes	TWLC1256;Cortadora De Cerámica	{COMPAT_TWLC}"]
