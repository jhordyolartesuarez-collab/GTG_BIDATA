"""Recolector de repuestos TOTAL desde AMS y togroup (2026-09-30).

Arma, por cada Modelo, la fila de 8 columnas que consume
`repuestos_total_service.parsear_tsv` (la Descripción va vacía: la completa
TOTAL_ZK). Recorre las páginas con Selenium sobre un Chrome con perfil
DEDICADO (`REPUESTOS_CHROME_PROFILE_DIR`, visible en la PC servidor). Si AMS o
togroup piden iniciar sesión y el `.env` trae `REPUESTOS_*_USUARIO/PASSWORD`,
inicia sesión solo (mismos campos que `bot_togroup.py`) y reintenta UNA vez;
sin credenciales, el login es manual en esa ventana, como antes.

Solo lee: escribe el modelo en los buscadores y pulsa Search/Buscar/Compatible
(`repuestos_total_dom.js`). No toca XLSM, ZK ni la base auxiliar. Ante
cualquier duda el modelo va a `fallos` con su motivo y no genera fila; "no
está en togroup" solo se concluye con evidencia (aviso de sin resultados, o una
lista que cargó y no trae el modelo). Las demás validaciones (modal de otro
repuesto, Yes/No, fórmulas) las hace `parsear_tsv` al generar.

Por API (2026-11-26): los datos de AMS se piden a la misma API que usa su
página (con el token de la sesión de esa pestaña) y los compatibles de togroup
se leen de la respuesta que la página del equipo ya recibió (registro de red de
Chrome), sin buscar en su lista ni abrir el modal. Solo se acepta lo que se
comprobó en vivo que da lo mismo que la página; cualquier otra forma
(`SinApi`) sigue por la página, como antes.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote, urlencode, urljoin

from app.core.config import Settings
from app.core.exceptions import TogroupRepuestosRecolectorOcupadoError, TogroupRepuestosTotalEntradaInvalidaError
from app.services.repuestos_total_service import MAX_FILAS

_log = logging.getLogger(__name__)

AMS_URL = "https://ams-de.totalbusiness.com/#/fitting/product/accessories/product"
_AMS_RUTA = "#/fitting/product/accessories/product"
TG_BASE = "https://web.togroup.com"
#: La API que llama la pestaña «Part Infos» de AMS al buscar un repuesto.
AMS_API_REPUESTO = "https://gatewayapi-de.rdmcenter.com/ams/product/fittingInfo"
#: Códigos de AMS -> lo que muestra su página, comprobados en vivo (2026-11-26, 4 repuestos).
#: ponytail: solo los vistos; un código nuevo sigue por la página hasta agregarlo acá.
_AMS_UNIDAD = {1: "pcs"}
_AMS_FACIL = {1: "Yes"}
#: Respuestas de la página de un equipo de togroup que traen sus repuestos.
_TG_RUTA_PARTES = re.compile(r"/web/parts/find\w*PartsList")
_ENCABEZADO_COMPAT = "Número de parte|Número de repuesto|Código"

_DOM_JS = re.sub(r"^export ", "", (Path(__file__).with_name("repuestos_total_dom.js")).read_text(encoding="utf-8"),
                 flags=re.MULTILINE)

#: Se reemplazan en las pruebas para no esperar de verdad.
_dormir: Callable[[float], None] = time.sleep
_reloj: Callable[[], float] = time.monotonic


class Fallo(Exception):
    """El modelo no se pudo recolectar; el mensaje va al usuario tal cual."""


class SinApi(Exception):
    """La API no dio algo que se sepa leer igual que la página: se sigue por la página."""


class SesionRequerida(Fallo):
    """AMS o togroup piden iniciar sesión: se corta la recolección entera (todos
    los modelos fallarían igual)."""

    def __init__(self, sitio: str, mensaje: str):
        super().__init__(mensaje)
        self.sitio = sitio


# --------------------------------------------------------------------------
# Lógica pura
# --------------------------------------------------------------------------

def limpiar(valor: Any) -> str:
    return re.sub(r"\s+", " ", str(valor if valor is not None else "")).strip()


def dividir_modelos(texto: str) -> list[str]:
    """Un modelo por línea; sin vacíos ni repetidos (sin distinguir mayúsculas)."""
    vistos: set[str] = set()
    modelos = []
    for linea in texto.splitlines():
        m = limpiar(linea)
        if m and m.upper() not in vistos:
            vistos.add(m.upper())
            modelos.append(m)
    return modelos


def interpretar_campos_ams(ro: list[str]) -> dict[str, str]:
    """Campos de solo lectura de AMS, en el orden en que los muestra la página:
    N.º de parte, Nombre, Unidad, Peso neto, Fácil de dañar."""
    v = [limpiar(x) for x in ro]
    if len(v) < 5:
        raise Fallo(f"AMS mostró {len(v)} campos de solo lectura (se esperaban 5).")
    numero_parte, _nombre, unidad, peso, facil = v[:5]
    if not numero_parte:
        raise Fallo("AMS no encontró el repuesto (N.º de parte vacío).")
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(?:kg)?", peso, flags=re.IGNORECASE)
    if peso and not m:
        raise Fallo(f"Peso de AMS no reconocido: «{peso}» (se espera un número en kg).")
    return {"numero_parte": numero_parte, "unidad": unidad, "peso": m[1].replace(",", ".") if m else "",
            "facil": facil}


def elegir_equipo(filas: list[list[str]]) -> Optional[str]:
    """Primera fila de "productos aplicables" de AMS -> `CÓDIGO;Nombre`. Ignora
    una primera celda que sea solo un índice numérico."""
    for fila in filas:
        celdas = [c for c in (limpiar(x) for x in fila) if c]
        if len(celdas) > 1 and re.fullmatch(r"\d{1,3}", celdas[0]):
            celdas = celdas[1:]
        if celdas:
            return f"{celdas[0]};{celdas[1] if len(celdas) > 1 else ''}"
    return None


def modal_a_pipes(texto: str) -> str:
    """innerText del modal "Compatible" -> celdas separadas por `|` (lo que lee
    `parsear_modal_compatibles`)."""
    return "|".join(c for c in (limpiar(x) for x in re.split(r"[\t\r\n]+", texto)) if c)


def fila_tsv(modelo: str, ams: dict[str, str], equipo: str, compat: str) -> str:
    celdas = [modelo, "", ams["numero_parte"], ams["unidad"], ams["peso"], ams["facil"], equipo, compat]
    if any(c.startswith('"') for c in celdas):
        # `parsear_tsv` lee con csv: una comilla inicial correría las columnas.
        raise Fallo("Un valor empieza por comillas: se leería mal al pegarlo.")
    return "\t".join(celdas)


def _numero(v: Any) -> str:
    """Número de la API como lo escribe la página (0.81 -> "0.81", 1.0 -> "1")."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise SinApi
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def interpretar_ams_api(j: Any, modelo: str) -> tuple[dict[str, str], str, int]:
    """Respuesta de `fittingInfo` -> lo mismo que lee la página: (campos, equipo,
    n.º de productos aplicables)."""
    if not isinstance(j, dict) or str(j.get("code")) != "0" or not isinstance(j.get("data"), dict):
        raise SinApi
    data = j["data"]
    lista = (data.get("fittingDetailPage") or {}).get("list")
    if not isinstance(lista, list):
        raise SinApi
    if not data.get("fittingPartNo") and not lista:
        raise Fallo("AMS no encontró el repuesto (N.º de parte vacío).")
    # Misma condición que la página: la tabla de productos trae ESTE repuesto exacto.
    if not data.get("fittingPartNo") or not any(
            isinstance(x, dict) and limpiar(x.get("fittingNo")).upper() == modelo.upper() for x in lista):
        raise SinApi
    unidad, facil = _AMS_UNIDAD.get(data.get("unit")), _AMS_FACIL.get(data.get("isEasyDamage"))
    if unidad is None or facil is None:
        raise SinApi
    ams = {"numero_parte": limpiar(data["fittingPartNo"]), "unidad": unidad, "peso": _numero(data.get("netWeight")),
           "facil": facil}
    equipo = f"{limpiar(lista[0].get('productNo'))};{limpiar(lista[0].get('productName'))}"
    if equipo.startswith(";"):
        raise SinApi
    return ams, equipo, len(lista)


def compat_desde_api(respuestas: list[Any], modelo: str) -> tuple[str, Optional[str]]:
    """Respuestas `find*PartsList` de la página del equipo -> lo mismo que el modal
    «Compatible» (o su aviso). Visto en vivo (2026-11-26, 4 repuestos): el modal
    lista `shareparts` en su orden (repuestos y luego códigos) y la página no
    ofrece «Compatible» cuando `shareparts` es solo el propio repuesto."""
    filas = []
    for j in respuestas:
        if not isinstance(j, dict) or j.get("result") != "SUCCESS":
            continue
        info = j.get("info")
        lista = info.get("partsList") if isinstance(info, dict) else info
        filas += [x for x in (lista if isinstance(lista, list) else [])
                  if isinstance(x, dict) and limpiar(x.get("parts_no")).upper() == modelo.upper()]
    # Ninguna fila o filas distintas: que decida la página (que da su propio aviso o fallo).
    if len({json.dumps([x.get("item_no"), x.get("shareparts")], sort_keys=True) for x in filas}) != 1:
        raise SinApi
    item, share = limpiar(filas[0].get("item_no")), filas[0].get("shareparts")
    if not item or not isinstance(share, list) or not share or not all(isinstance(c, dict) for c in share):
        raise SinApi
    repuestos = [limpiar(c.get("parts_no")) for c in share]
    codigos = [limpiar(c.get("product_no")) for c in share]
    if not all(repuestos) or not all(codigos) or any(limpiar(c.get("item_no")) != item for c in share):
        raise SinApi
    if len(share) == 1:
        if repuestos[0].upper() != modelo.upper():
            raise SinApi
        return "", "togroup no muestra «Compatible» para este repuesto."
    return "|".join([_ENCABEZADO_COMPAT, item, *repuestos, *codigos]), None


# --------------------------------------------------------------------------
# Páginas (Selenium)
# --------------------------------------------------------------------------

def _js(d, nombre: str, *args: Any) -> Any:
    return d.execute_script(f"{_DOM_JS}\nreturn {nombre}.apply(null, arguments);", *args)


def _esperar(fn: Callable[[], Any], pred: Callable[[Any], bool], timeout: float, motivo: str) -> Any:
    limite = _reloj() + timeout
    while _reloj() < limite:
        _cortar_si_detenido()
        try:
            r = fn()
        except Exception:  # noqa: BLE001 -- la página a medio cargar: se reintenta hasta el límite
            r = None
        if r is not None and pred(r):
            return r
        _dormir(0.3)
    raise Fallo(motivo)


def _pide_login(d) -> bool:
    return bool((_js(d, "tgListaEstado") or {}).get("login"))


def _sesion(sitio: str) -> SesionRequerida:
    return SesionRequerida(sitio,
        f"{sitio} pide iniciar sesión: iniciala en la ventana de Chrome del recolector "
        "(PC servidor) y volvé a Recolectar.")


#: Campos de login de cada sitio: los mismos que usa `bot_togroup.py`.
_LOGIN_CAMPOS = {
    "AMS": ("input[id$='_username']", "input[id$='_password']"),
    "togroup": ("#mobile", "#password"),
}


def _credenciales(settings: Settings, sitio: str) -> Optional[tuple[str, str]]:
    prefijo = "REPUESTOS_AMS" if sitio == "AMS" else "REPUESTOS_TOGROUP"
    usuario = getattr(settings, f"{prefijo}_USUARIO", "") or ""
    clave = getattr(settings, f"{prefijo}_PASSWORD", None)
    clave = clave.get_secret_value() if clave is not None else ""
    return (usuario, clave) if usuario and clave else None


def _iniciar_sesion(d, settings: Settings, sitio: str) -> bool:
    """Completa el login de la pestaña actual. True si la página dejó de pedirlo.
    Nunca escribe la contraseña en el log."""
    cred = _credenciales(settings, sitio)
    if cred is None:
        return False
    if sitio == "AMS" and "/user/login" not in d.current_url:
        # Otro campo de contraseña visible (p. ej. el aviso de cambiarla) no es el login.
        return False
    from selenium.webdriver.common.by import By  # import perezoso, como _abrir_chrome

    sel_usuario, sel_clave = _LOGIN_CAMPOS[sitio]
    try:
        for selector, valor in ((sel_usuario, cred[0]), (sel_clave, cred[1])):
            campo = d.find_element(By.CSS_SELECTOR, selector)
            campo.clear()
            campo.send_keys(valor)
        d.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
        _esperar(lambda: _pide_login(d), lambda r: r is False, 20, "")
    except Exception:  # noqa: BLE001 -- selector cambiado / credenciales malas: se cae al login manual
        _log.warning("repuestos-recolector: el inicio de sesión automático en %s no funcionó", sitio)
        return False
    if sitio == "togroup":
        # La SPA tarda en salir de /user/login; mirar la URL al instante dejaba pasar
        # /user/check (lote 0f9d8166, 2026-11-06: reintento y "pide iniciar sesión" genérico).
        try:
            _esperar(lambda: d.current_url, lambda u: "/user/login" not in u, 10, "")
        except Fallo:
            pass
    if sitio == "togroup" and "/user/check" in d.current_url:
        # Dispositivo nuevo: captcha + código por correo. Nunca se automatiza.
        raise SesionRequerida(sitio,
            "togroup pide verificar este dispositivo (captcha + código al correo): hacelo una vez a mano "
            "en la ventana de Chrome del recolector, con «Confiar en este dispositivo» marcado, y volvé a Recolectar.")
    if sitio == "AMS":
        try:  # el aviso de cambiar contraseña llega un momento después del login
            _esperar(lambda: _cerrar_aviso_clave_ams(d), bool, 8, "")
        except Fallo:
            pass
    return True


def _cerrar_aviso_clave_ams(d) -> bool:
    """El aviso "Change Password" de AMS se cierra con Cancel (nunca se cambia la
    contraseña desde acá). True si había uno y se cerró."""
    if (_js(d, "amsCerrarAvisoClave") or {}).get("cerrado"):
        _dormir(1.5)
        return True
    return False


def _consultar_ams(d, modelo: str) -> tuple[dict[str, str], str, int]:
    _cerrar_aviso_clave_ams(d)  # al cerrarlo AMS vuelve al tablero: por eso antes de mirar la URL
    try:
        consulta = urlencode({"pageNum": 1, "pageSize": 10, "fittingNo": modelo})
        return interpretar_ams_api((_js(d, "amsApi", f"{AMS_API_REPUESTO}?{consulta}") or {}).get("json"), modelo)
    except SinApi:
        pass  # sin token / respuesta distinta: la búsqueda de la página, como siempre
    if _AMS_RUTA not in d.current_url:
        d.get(AMS_URL)
        _dormir(1.5)
    try:
        _esperar(lambda: _js(d, "amsPreparar"), lambda r: r["ok"], 12, "AMS: no aparece la pestaña «Part Infos» / «Información De Repuestos».")
    except Fallo:
        if _pide_login(d):
            raise _sesion("AMS") from None
        raise
    _dormir(0.4)
    b = _js(d, "amsBuscar", modelo)
    if not b["ok"]:
        raise Fallo(f"AMS: {b['error']}")
    # Los campos conservan el repuesto anterior hasta que llega el nuevo: solo se
    # acepta la lectura cuando la tabla trae una fila con ESTE modelo exacto
    # (columna «Pieza de repuesto Número»).
    buscado = modelo.upper()

    def listo(r: dict) -> bool:
        return (not r["cargando"] and len(r["ro"]) >= 5
                and any(limpiar(c).upper() == buscado for fila in r["filas"] for c in fila))

    lectura = _esperar(lambda: _js(d, "amsLeer"), listo, 12,
                       "AMS no encontró el repuesto (la tabla no trae este modelo).")
    filas = [f for f in lectura["filas"] if any(limpiar(c) for c in f)]
    ams = interpretar_campos_ams(lectura["ro"])
    equipo = elegir_equipo(filas)
    if not equipo:
        raise Fallo("AMS no mostró productos aplicables para este repuesto.")
    return ams, equipo, len(filas)


def _consultar_togroup(d, modelo: str, codigo_equipo: str) -> tuple[str, Optional[str]]:
    """(compatibles con `|`, aviso). Compatibles vacío solo con evidencia.

    Buscar el repuesto en togroup lista el EQUIPO al que pertenece (verificado en
    vivo 2026-09-30): se entra al equipo que dio AMS y ahí se filtra el repuesto."""
    url_lista = f"{TG_BASE}/part?keywords={quote(modelo)}"
    red = _vaciar_red(d)  # lo que llegue desde acá es de este modelo
    d.get(url_lista)
    _js(d, "tgInstalarGancho")
    # 1) Lista de resultados: UN solo clic sobre el equipo exacto.
    clic = None
    limite = _reloj() + 20
    while _reloj() < limite:
        _cortar_si_detenido()
        r = _js(d, "tgListaClic", codigo_equipo) or {}
        if r.get("ambiguo"):
            raise Fallo(f"togroup: {r['ambiguo']} resultados distintos coinciden con el equipo {codigo_equipo}; revisalo a mano.")
        if r.get("ok"):
            clic = r
            break
        _dormir(0.4)
    if not clic:
        est = _js(d, "tgListaEstado") or {}
        if est.get("login"):
            raise _sesion("togroup")
        if not est.get("cargando") and est.get("vacio"):
            return "", "No está en togroup (la búsqueda no devolvió resultados)."
        raise Fallo("togroup no mostró el resultado ni un aviso de «sin resultados»; revisá este modelo a mano.")
    destino = None
    limite = _reloj() + 6
    while not destino and _reloj() < limite:
        cap = _js(d, "tgListaCaptura") or {}
        if cap.get("cap"):
            destino = urljoin(TG_BASE, cap["cap"])
        elif cap.get("url") and cap["url"] != url_lista.split("?")[0] and re.search(r"/part/[^/?#]+", cap["url"]):
            destino = cap["url"]
        else:
            _dormir(0.25)
    if not destino:
        raise Fallo("togroup no abrió la página del producto al pulsar el resultado.")
    if not destino.startswith(f"{TG_BASE}/part/"):
        raise Fallo("togroup devolvió una dirección inesperada.")
    if destino.split("#")[0] != d.current_url.split("#")[0]:
        d.get(destino)
    _dormir(0.5)
    if red:
        try:
            return _compat_por_api(d, modelo)
        except SinApi:
            pass  # la búsqueda en la página y el modal, como siempre
    # 2) Página del producto: filtrar por el modelo y abrir «Compatible» de SU fila.
    # Primero que termine de cargar: una búsqueda antes de eso se pierde, y el
    # spinner de la carga no es el de la búsqueda.
    _esperar(lambda: _js(d, "tgProductoFilas", modelo), lambda r: not r["cargando"] and r["total"] > 0, 15,
             "togroup: la lista de partes del equipo no cargó; revisá este modelo a mano.")
    _esperar(lambda: _js(d, "tgProductoBuscar", modelo), lambda r: r["ok"], 12,
             "togroup: no aparece el buscador del producto.")
    # La lista es virtual (solo dibuja lo visible): "está" solo si aparece la fila
    # exacta, "no está" solo si la lista filtrada quedó vacía con aviso de sin datos.
    try:
        filas = _esperar(lambda: _js(d, "tgProductoFilas", modelo), lambda r: not r["cargando"] and r["hay"], 12, "")
    except Fallo:
        est = _js(d, "tgListaEstado") or {}
        r = _js(d, "tgProductoFilas", modelo) or {}
        if est.get("login"):
            raise _sesion("togroup") from None
        if r.get("total") == 0 and not est.get("cargando") and est.get("vacio"):
            return "", "No está en togroup (el equipo no lista este repuesto)."
        raise Fallo("togroup: la búsqueda del repuesto en el equipo no dio un resultado claro; "
                    "revisá este modelo a mano.") from None
    if filas["n"] > 1:
        raise Fallo(f"togroup: {filas['n']} filas coinciden con el modelo; revisalo a mano.")
    c = _js(d, "tgProductoCompatibleClic", modelo)
    if not c["ok"]:
        if c["error"] == "TG_SIN_ENLACE_COMPATIBLE":
            return "", "togroup no muestra «Compatible» para este repuesto."
        raise Fallo(f"togroup: {c['error']}")
    # 3) Modal: se acepta cuando el texto quedó igual en dos lecturas seguidas.
    previo = None
    limite = _reloj() + 10
    while _reloj() < limite:
        _cortar_si_detenido()
        t = ((_js(d, "tgModalLeer") or {}).get("texto") or "").strip()
        if t and t == previo:
            return modal_a_pipes(t), None
        previo = t or None
        _dormir(0.4)
    raise Fallo("togroup: el modal de compatibles no se abrió o no se estabilizó.")


def _vaciar_red(d) -> bool:
    """Descarta el registro de red acumulado. False si este Chrome no lo lleva
    (abierto antes de este cambio): entonces todo va por la página."""
    try:
        d.get_log("performance")
        return True
    except Exception:  # noqa: BLE001
        return False


def _compat_por_api(d, modelo: str) -> tuple[str, Optional[str]]:
    pedidas: set[str] = set()
    respuestas: list[Any] = []

    def leer() -> list[Any]:
        for ent in d.get_log("performance"):
            try:
                msg = json.loads(ent["message"])["message"]
            except (KeyError, TypeError, ValueError):
                continue
            p = msg.get("params") or {}
            if msg.get("method") == "Network.requestWillBeSent" and _TG_RUTA_PARTES.search(
                    str((p.get("request") or {}).get("url", ""))):
                pedidas.add(p.get("requestId"))
            elif msg.get("method") == "Network.loadingFinished" and p.get("requestId") in pedidas:
                try:
                    respuestas.append(json.loads(
                        d.execute_cdp_cmd("Network.getResponseBody", {"requestId": p["requestId"]})["body"]))
                except Exception:  # noqa: BLE001 -- cuerpo ya liberado / no es JSON
                    pass
        return respuestas

    limite = _reloj() + 10
    while not leer():
        if _reloj() >= limite:
            raise SinApi
        _cortar_si_detenido()
        _dormir(0.3)
    _dormir(0.5)  # la página pide dos listas casi juntas
    return compat_desde_api(leer(), modelo)


# --------------------------------------------------------------------------
# Navegador y trabajo en segundo plano
# --------------------------------------------------------------------------

def _abrir_chrome(settings: Settings):
    """Chrome con el perfil dedicado y dos pestañas: AMS y togroup."""
    from selenium import webdriver  # import perezoso, como copilot_selenium_driver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.remote.remote_connection import RemoteConnection

    opciones = Options()
    opciones.add_argument(f"--user-data-dir={settings.REPUESTOS_CHROME_PROFILE_DIR}")
    opciones.add_argument("--start-maximized")
    # Registro de red: de ahí se leen las respuestas que ya recibió la página de togroup.
    opciones.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    opciones.add_experimental_option("perfLoggingPrefs", {"enableNetwork": True, "enablePage": False})
    Path(settings.LOG_DIR).mkdir(parents=True, exist_ok=True)
    servicio = Service(log_output=str(Path(settings.LOG_DIR) / "chromedriver_repuestos.log"),
                       service_args=["--log-level=WARNING"])
    d = webdriver.Chrome(options=opciones, service=servicio)
    # Mismo motivo que en copilot_selenium_driver: una ventana cerrada a mano no
    # debe dejar un comando colgado para siempre.
    RemoteConnection.set_timeout(settings.COPILOT_COMMAND_TIMEOUT_SECONDS)
    d.get(AMS_URL)
    ams = d.current_window_handle
    d.switch_to.new_window("tab")
    d.get(f"{TG_BASE}/part")
    return d, ams, d.current_window_handle


#: Se reemplaza en las pruebas por un navegador falso.
_crear_navegador = _abrir_chrome

# ponytail: estado en memoria de un solo proceso -- un reinicio del backend lo
# pierde (se vuelve a Recolectar). Pasar a la base auxiliar si hiciera falta
# retomar lotes largos.
_lock = threading.Lock()
_nav: Optional[tuple[Any, str, str]] = None
_estado: dict[str, Any] = {"corriendo": False, "parar": False, "total": 0, "hechos": 0, "actual": "",
                           "filas": [], "fallos": [], "avisos": []}


def _cortar_si_detenido() -> None:
    if _estado["parar"]:
        raise Fallo("Detenido por el usuario.")


def _navegador(settings: Settings):
    global _nav
    if _nav is not None:
        d, ams, tg = _nav
        try:
            if {ams, tg} <= set(d.window_handles):
                return _nav
        except Exception:  # noqa: BLE001 -- ventana cerrada a mano: se abre otra
            pass
        try:
            d.quit()
        except Exception:  # noqa: BLE001
            pass
        _nav = None
    _nav = _crear_navegador(settings)
    return _nav


def estado() -> dict[str, Any]:
    with _lock:
        return {k: (list(v) if isinstance(v, list) else v) for k, v in _estado.items() if k != "parar"}


def parar() -> dict[str, Any]:
    _estado["parar"] = True
    return estado()


def iniciar(settings: Settings, texto: str) -> dict[str, Any]:
    modelos = dividir_modelos(texto)
    if not modelos:
        raise TogroupRepuestosTotalEntradaInvalidaError("No hay modelos: pegá uno por línea.")
    if len(modelos) > MAX_FILAS:
        raise TogroupRepuestosTotalEntradaInvalidaError(f"Máximo {MAX_FILAS} modelos por vez.")
    with _lock:
        if _estado["corriendo"]:
            raise TogroupRepuestosRecolectorOcupadoError("Ya hay una recolección en curso; esperá o detenela.")
        _estado.update(corriendo=True, parar=False, total=len(modelos), hechos=0, actual="",
                       filas=[], fallos=[], avisos=[])
    threading.Thread(target=_correr, args=(settings, modelos), daemon=True, name="repuestos-recolector").start()
    return estado()


def _correr(settings: Settings, modelos: list[str]) -> None:
    try:
        try:
            d, ams_h, tg_h = _navegador(settings)
        except Exception:  # noqa: BLE001 -- el motivo técnico va al log, nunca a la interfaz
            _log.warning("repuestos-recolector: no se pudo abrir Chrome", exc_info=True)
            _estado["fallos"].append({"modelo": "(inicio)", "motivo": "No se pudo abrir el Chrome del recolector."})
            return
        for modelo in modelos:
            if _estado["parar"]:
                break
            _estado["actual"] = modelo
            try:
                # Un inicio de sesión por SITIO: con Chrome recién abierto piden los dos
                # (AMS y luego togroup); si un sitio lo vuelve a pedir, se corta.
                logueados: set[str] = set()
                while True:
                    try:
                        _procesar(d, ams_h, tg_h, modelo)
                        break
                    except SesionRequerida as exc:
                        if exc.sitio in logueados or not _iniciar_sesion(d, settings, exc.sitio):
                            raise
                        logueados.add(exc.sitio)
            except SesionRequerida as exc:
                _estado["fallos"].append({"modelo": modelo, "motivo": str(exc)})
                break
            except Fallo as exc:
                _estado["fallos"].append({"modelo": modelo, "motivo": str(exc)})
                _log_diagnostico(d, modelo, str(exc))
            except Exception:  # noqa: BLE001 -- ventana cerrada / Chrome colgado
                _log.warning("repuestos-recolector: error de navegador en %s", modelo, exc_info=True)
                _estado["fallos"].append({"modelo": modelo, "motivo": (
                    "El Chrome del recolector se cerró o no responde; volvé a Recolectar.")})
                break
            _estado["hechos"] += 1
    finally:
        with _lock:
            _estado.update(corriendo=False, actual="")


def _procesar(d, ams_h: str, tg_h: str, modelo: str) -> None:
    d.switch_to.window(ams_h)
    ams, equipo, n_productos = _consultar_ams(d, modelo)
    d.switch_to.window(tg_h)
    compat, aviso = _consultar_togroup(d, modelo, equipo.split(";")[0])
    _estado["filas"].append(fila_tsv(modelo, ams, equipo, compat))
    if aviso:
        _estado["avisos"].append({"modelo": modelo, "motivo": aviso})
    if n_productos > 1:
        _estado["avisos"].append({"modelo": modelo, "motivo": (
            f"AMS lista {n_productos} productos aplicables; se usó el primero "
            f"({equipo.split(';')[0]}).")})


def _log_diagnostico(d, modelo: str, motivo: str) -> None:
    """Resumen de la página (sin valores editables ni contraseñas) en el log,
    para ajustar los selectores de `repuestos_total_dom.js`."""
    try:
        diag = _js(d, "amsDiagnostico" if "ams-de." in d.current_url else "tgDiagnostico")
    except Exception:  # noqa: BLE001
        diag = None
    _log.info("repuestos-recolector: %s -> %s; pagina=%s", modelo, motivo, diag)
