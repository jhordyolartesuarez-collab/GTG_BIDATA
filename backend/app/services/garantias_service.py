"""Sistema de Garantías (TK y OT) de la LAN, SOLO LECTURA (2026-11-25, docs/ALMACEN_REPUESTOS.md).

Para que el almacén vea la OT o el TK de cada solicitud (producto, problema, estado, técnico
y repuestos ya cargados en la OT). El sistema no tiene API: se leen las mismas páginas de
detalle que ve una persona, con un usuario propio (GARANTIAS_USUARIO). Reglas:
- Solo GET a las dos páginas de detalle; el único POST es el inicio de sesión. Nunca se envía
  un formulario del sistema (la página del TK es de edición: se lee, nunca se guarda).
- Apagado por defecto (GARANTIAS_URL vacío) y a mejor esfuerzo: caído, lento o sin sesión,
  la solicitud funciona igual, solo sin el detalle. Timeout corto, fuera de toda transacción.
- Nunca devuelve datos del cliente (documento, celular, dirección, razón social): solo lee
  los campos de `_CAMPOS`.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from html.parser import HTMLParser
from typing import Optional

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class GarantiasNoDisponible(Exception):
    """Apagado, caído o sin sesión: el mensaje se muestra tal cual."""


_PAGINAS = {"OT": "OrdenTrabajoV.php", "TK": "modificar.php"}
# Nuestro nombre -> `name` del campo en su página. Lo demás de la página (cliente incluido) se ignora.
_CAMPOS = {
    "OT": {"estado": "estado", "tecnico": "OTtecnico", "ticket": "DocOrigen", "sku": "sku", "producto": "descripcion",
           "marca": "Marca", "modelo": "Modelo", "cantidad": "Cantidad", "problema": "Problema", "solucion": "Solucion",
           "fecha": "fecha"},
    "TK": {"estado": "estado", "tecnico": "tecnico", "ot": "OrdenServicio", "sku": "sku", "producto": "descripcion",
           "marca": "Marca", "cantidad": "Cantidad", "tipo_solicitud": "tipoSolicitud", "tipo_problema": "tipoproblema",
           "problema": "problema", "tipo_solucion": "TipoSolucion", "solucion": "Solucion", "fecha": "fecha"},
}
_SIN_ELEGIR = {"seleccionar opción", "seleccionar opcion", "elige…"}
_TTL = 60.0


class _Lector(HTMLParser):
    """Valores del formulario por `name` (input, textarea, opción elegida de un select; el
    primero gana si se repite) y las filas de repuestos de la OT (`tbody#Resul-Cot`)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.valores: dict[str, str] = {}
        self.filas: list[list[str]] = []
        self._textarea: Optional[str] = None
        self._select: Optional[str] = None
        self._opcion = False
        self._tabla = False
        self._celda: Optional[list[str]] = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        a = dict(attrs)
        nombre = a.get("name")
        if tag == "input" and nombre:
            self.valores.setdefault(nombre, a.get("value") or "")
        elif tag == "textarea" and nombre and nombre not in self.valores:
            self._textarea = nombre
            self.valores[nombre] = ""
        elif tag == "select":
            self._select = nombre
        elif tag == "option":
            self._opcion = bool(self._select) and "selected" in a
        elif tag == "tbody" and a.get("id") == "Resul-Cot":
            self._tabla = True
        elif self._tabla and tag == "tr":
            self.filas.append([])
        elif self._tabla and tag == "td":
            self._celda = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "textarea":
            self._textarea = None
        elif tag == "select":
            self._select = None
        elif tag == "option":
            self._opcion = False
        elif tag == "tbody":
            self._tabla = False
        elif tag == "td" and self._celda is not None and self.filas:
            self.filas[-1].append(" ".join("".join(self._celda).split()))
            self._celda = None

    def handle_data(self, data: str) -> None:
        if self._textarea:
            self.valores[self._textarea] += data
        elif self._opcion and self._select:
            self.valores.setdefault(self._select, data.strip())
        elif self._celda is not None:
            self._celda.append(data)


def _limpio(valor: str) -> str:
    texto = " ".join(valor.split())[:500]
    return "" if texto.lower() in _SIN_ELEGIR else texto


def leer(tipo: str, html: str) -> Optional[dict]:
    """Lo que interesa de la página de detalle, o None si el número no existe (página vacía)."""
    lector = _Lector()
    lector.feed(html)
    datos = {campo: _limpio(lector.valores.get(nombre, "")) for campo, nombre in _CAMPOS[tipo].items()}
    if not (datos["sku"] or datos["producto"]):
        return None
    if tipo == "OT":
        datos["repuestos"] = [{"codigo": f[0], "descripcion": f[1], "cantidad": f[2]} for f in lector.filas if len(f) >= 3 and f[0]]
    return datos


_cliente: Optional[httpx.Client] = None
_candado = threading.Lock()
_cache: dict[tuple[str, str], tuple[float, Optional[dict]]] = {}  # ponytail: sin poda; si crece, borrar lo vencido al guardar


def _nuevo_cliente() -> httpx.Client:
    return httpx.Client(timeout=5.0, follow_redirects=False)


def _pagina(settings: Settings, tipo: str, numero: str) -> str:
    """GET de la página de detalle; si redirige al inicio (sin sesión), entra una vez y reintenta."""
    global _cliente
    base = settings.GARANTIAS_URL.strip().rstrip("/")
    if not base:
        raise GarantiasNoDisponible("La conexión con Garantías no está configurada.")
    # ponytail: una sola sesión compartida y en serie; si las consultas crecen, un cliente por hilo.
    with _candado:
        try:
            _cliente = _cliente or _nuevo_cliente()
            for intento in range(2):
                r = _cliente.get(f"{base}/{_PAGINAS[tipo]}", params={"tk": numero})
                if r.status_code == 200:
                    return r.text
                if not r.is_redirect or intento:
                    break
                _cliente.post(f"{base}/php/login.php", data={
                    "usuario": settings.GARANTIAS_USUARIO,
                    "password": settings.GARANTIAS_PASSWORD.get_secret_value(),
                    "submit": "Ingresar",
                })
        except httpx.HTTPError as exc:
            logger.warning("Garantías no responde (%s)", type(exc).__name__)
            raise GarantiasNoDisponible("El sistema de Garantías no responde ahora.") from exc
    raise GarantiasNoDisponible("No se pudo entrar a Garantías con el usuario configurado.")


def consultar(settings: Settings, tipo: str, numero: str) -> Optional[dict]:
    """La OT o el TK («OT3064», «3064», «TK0000007866»...) tal como está en Garantías, o None
    si no existe. Cada número se guarda 1 minuto. Lanza GarantiasNoDisponible."""
    digitos = re.sub(r"\D", "", numero or "")
    if not digitos or len(digitos) > 10:
        return None
    clave = (tipo, digitos.zfill(10))
    guardado = _cache.get(clave)
    if guardado and time.monotonic() - guardado[0] < _TTL:
        return guardado[1]
    datos = leer(tipo, _pagina(settings, tipo, clave[1]))
    if datos is not None:
        datos = {"tipo": tipo, "numero": f"{tipo}{clave[1]}", **datos}
    _cache[clave] = (time.monotonic(), datos)
    return datos


# --- Guía de repuestos (2026-12-01): el cliente, con el usuario de QUIEN exporta ----------------
# Excepción deliberada a «nunca devuelve datos del cliente»: la guía que el almacén llenaba a mano
# lleva RUC/DNI y razón social. Se leen con el usuario de Garantías de esa persona (lo mismo que ya
# ve en Garantías), solo para quien tiene el permiso del almacén, y no se guardan en GTG.
_PAGINA_CLIENTE = {**_PAGINAS, "PR": "proformaV.php"}
_TECNICO = {"OT": "OTtecnico", "TK": "tecnico", "PR": ""}


def _campos(cliente: httpx.Client, base: str, tipo: str, digitos: str) -> Optional[dict[str, str]]:
    r = cliente.get(f"{base}/{_PAGINA_CLIENTE[tipo]}", params={"tk": digitos.zfill(10)})
    if r.status_code != 200:
        raise GarantiasNoDisponible("Garantías cerró la sesión a mitad de la lectura; vuelve a intentar.")
    lector = _Lector()
    lector.feed(r.text)
    v = {nombre: _limpio(valor) for nombre, valor in lector.valores.items()}
    return v if (v.get("sku") or v.get("descripcion")) else None


def _cliente_guia() -> httpx.Client:
    return httpx.Client(timeout=10.0, follow_redirects=False)


def _sin_tecnico(nombre: str) -> bool:
    return nombre.lower() in ("", "sin tecnico", "sin técnico")


def clientes(base_url: str, usuario: str, clave: str, refs: list[str]) -> dict[str, Optional[dict]]:
    """{"TK7653": {documento, razon_social, tecnico} | None si no existe}. Entra una vez con ese
    usuario y lee solo páginas de detalle (GET). Un TK sin técnico toma el de su OT. Lanza
    garantias_ot_service.UsuarioRechazado o GarantiasNoDisponible."""
    from app.services.garantias_ot_service import _entrar  # mismo inicio de sesión que «OT en Garantías»

    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise GarantiasNoDisponible("La conexión con Garantías no está configurada.")
    salida: dict[str, Optional[dict]] = {}
    try:
        with _cliente_guia() as cliente:  # uno propio por pedido: la sesión es de esa persona
            _entrar(cliente, base, usuario, clave)
            for ref in refs:
                tipo, digitos = ref[:2], ref[2:]
                v = _campos(cliente, base, tipo, digitos)
                if v is None:
                    salida[ref] = None
                    continue
                tecnico = v.get(_TECNICO[tipo], "")
                ot = re.sub(r"\D", "", v.get("OrdenServicio", "")) if tipo == "TK" else ""
                if _sin_tecnico(tecnico) and ot:
                    tecnico = (_campos(cliente, base, "OT", ot) or {}).get("OTtecnico", "")
                salida[ref] = {"documento": v.get("CodCliente", ""), "razon_social": v.get("RazonSocial", ""),
                               "tecnico": "" if _sin_tecnico(tecnico) else tecnico}
    except httpx.HTTPError as exc:
        logger.warning("Garantías no responde (%s)", type(exc).__name__)
        raise GarantiasNoDisponible("El sistema de Garantías no responde ahora.") from exc
    return salida
