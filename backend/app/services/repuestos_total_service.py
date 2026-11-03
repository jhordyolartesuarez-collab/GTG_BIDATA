"""Ficha técnica de REPUESTOS TOTAL (2026-09-30).

Genera, de forma DETERMINISTA y sin E/S, los textos de la ficha de un repuesto
TOTAL (Aplicación, Recomendaciones, Observaciones -- cada uno entre 61 y 79
palabras) y los pares Campo/Valor, a partir de datos que ya se sacaron de las
dos fuentes:

* AMS (Part Infos): número de parte, unidad, peso (kg), fácil de dañar y el
  equipo al que pertenece el repuesto.
* togroup (modal "Compatible"): números de repuesto y códigos de equipo
  compatibles.

Es el mismo algoritmo con el que se llenó AVANCE_OLSU_P2026 (hoja PACKING 86
TOTAL), portado tal cual. Aislado de BD_PRODUCTOS/XLSM/ZK/Copilot: no lee ni
escribe ningún archivo, no abre la base auxiliar y nunca inventa un dato --
si falta uno de los obligatorios, la fila se rechaza con su motivo; los datos
opcionales que faltan (peso 0, sin compatibles en togroup) se marcan como
advertencia en vez de rellenarse.
"""
from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

#: Rango pedido por el usuario: más de 60 y menos de 80 palabras.
PALABRAS_MIN = 61
PALABRAS_MAX = 79
#: Objetivo al elegir entre las variantes de un texto, y ventana preferida.
_OBJETIVO = 70
_VENTANA_PREFERIDA = (62, 78)

MAX_MODELOS_COMPATIBLES = 12
MAX_PARTES_SIMILARES = 12
MAX_FILAS = 300

#: Correcciones de la descripción de ZK/packing (errores de tipeo conocidos).
_CORRECCIONES = {
    "swicth": "interruptor", "switch": "interruptor", "stator": "estator",
    "raniradora": "ranuradora", "metalico": "metálico", "modulo": "módulo",
    "carbon": "carbón", "oring": "anillo o-ring", "chuck": "mandril",
    "mandrill": "mandril", "piñon": "piñón", "boton": "botón",
    "amaladora": "amoladora", "demoldor": "demoledor", "torica": "tórica",
    "protabroca": "portabrocas", "plastica": "plástica", "proteccion": "protección",
    "electricos": "eléctricos", "contrlador": "controlador",
    "inalambrico": "inalámbrico", "inalambrica": "inalámbrica", "electrico": "eléctrico",
    "electrica": "eléctrica", "ceramica": "cerámica", "maquina": "máquina",
    "percusion": "percusión", "hidraulico": "hidráulico", "hidraulica": "hidráulica",
    "rotomartilo": "rotomartillo", "helice": "hélice",
}

_COLUMNAS_TSV = (
    "modelo", "descripcion", "numero_parte", "unidad", "peso_kg", "facil_danar",
    "equipo", "compatibles",
)


class EntradaInvalida(ValueError):
    """Una fila de entrada no se puede interpretar. El mensaje va al usuario."""


#: Dado un Modelo, devuelve su descripción (p. ej. la de ZK) o lanza
#: `EntradaInvalida` con el motivo. Se inyecta desde fuera para que este módulo
#: siga sin E/S: el servicio nunca abre ZK por su cuenta.
ResolverDescripcion = Callable[[str], str]


@dataclass(frozen=True)
class EntradaRepuesto:
    modelo: str
    descripcion: str
    numero_parte: str
    unidad: str
    peso_kg: Optional[float]
    facil_danar: bool
    #: Código del equipo dueño del repuesto (p. ej. "TWLC1256").
    codigo_equipo: str
    #: Del modal "Compatible" de togroup: números de repuesto y códigos de
    #: equipo, cada uno en su orden. Vacíos si el repuesto no está en togroup.
    compat_repuestos: tuple[str, ...] = ()
    compat_codigos: tuple[str, ...] = ()


@dataclass
class FichaRepuesto:
    modelo: str
    descripcion: str
    aplicacion: str
    recomendaciones: str
    observaciones: str
    campos: list[tuple[str, str]]
    palabras: tuple[int, int, int]
    advertencias: list[str] = field(default_factory=list)
    #: Problemas que impiden usar la ficha sin mirarla (texto fuera de rango,
    #: pieza sin identificar). Las demás advertencias son informativas.
    criticas: list[str] = field(default_factory=list)

    @property
    def estado(self) -> str:
        return "OK" if not self.criticas else "REVISAR"

    @property
    def advertencias_criticas(self) -> list[str]:
        return self.criticas

    def a_dict(self) -> dict[str, Any]:
        return {
            "modelo": self.modelo, "descripcion": self.descripcion,
            "aplicacion": self.aplicacion, "recomendaciones": self.recomendaciones,
            "observaciones": self.observaciones,
            "campos": [{"campo": c, "valor": v} for c, v in self.campos],
            "palabras": {
                "aplicacion": self.palabras[0], "recomendaciones": self.palabras[1],
                "observaciones": self.palabras[2],
            },
            "estado": self.estado, "advertencias": self.advertencias,
        }


# --------------------------------------------------------------------------
# Texto
# --------------------------------------------------------------------------

def contar_palabras(texto: str) -> int:
    return len(texto.split())


def _norm(texto: str) -> str:
    t = texto.lower()
    t = re.sub(r"(?:\banillo\s+)?\bo[\"“”']?\s?ring\b", "anillo o-ring", t)
    t = re.sub(r"[a-zñ]+", lambda m: _CORRECCIONES.get(m.group(0), m.group(0)), t)
    return re.sub(r"\s+", " ", t).strip()


def separar_descripcion(descripcion: str) -> tuple[str, str]:
    """`"STATOR P/RANIRADORA TWLC1256"` -> (`"estator"`, `"ranuradora"`).

    La pieza es lo anterior a "P/"; el equipo, lo posterior sin el código de
    modelo final. Sin "P/", toda la descripción es la pieza y no hay equipo."""
    d = re.sub(r"\s+", " ", descripcion).strip()
    # "P/" solo cuenta si empieza una palabra ("CAP/..." no es "pieza para").
    m = re.search(r"(?<![^\s])P/ ?", d, re.IGNORECASE)
    pieza, equipo = d, ""
    if m:
        pieza = d[: m.start()].strip()
        equipo = d[m.end():]
    equipo = re.sub(r" ?\b[A-Z]{1,6}\d[\w\-/.]*$", "", equipo, flags=re.IGNORECASE)
    return _norm(pieza), _norm(equipo)


def _frase_modelos(codigos: list[str]) -> str:
    c = codigos[:3]
    if len(c) == 1:
        return "el modelo " + c[0]
    if len(codigos) > 3:
        return "los modelos " + ", ".join(c) + " y otros modelos compatibles"
    return "los modelos " + ", ".join(c[:-1]) + " y " + c[-1]


def _elegir(candidatos: list[str]) -> tuple[str, int]:
    """La variante más cercana a 70 palabras; empata la primera. Fuera de la
    ventana preferida penaliza fuerte, así solo gana una fuera de rango si
    ninguna variante entra."""
    mejor: Optional[tuple[int, str, int]] = None
    for t in candidatos:
        w = contar_palabras(t)
        s = abs(w - _OBJETIVO) + (100 if w < _VENTANA_PREFERIDA[0] or w > _VENTANA_PREFERIDA[1] else 0)
        if mejor is None or s < mejor[0]:
            mejor = (s, t, w)
    assert mejor is not None
    return mejor[1], mejor[2]


def _peso_texto(peso_kg: Optional[float]) -> Optional[str]:
    if peso_kg is None:
        return None
    g = round(peso_kg * 1000)
    if g <= 0:
        return None
    if g >= 1000:
        return f"{_num(g / 1000)} kg"
    return f"{g} g"


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _unidad(unidad: str) -> str:
    u = unidad.strip()
    if re.fullmatch(r"pcs", u, re.IGNORECASE):
        return "pzas"
    if re.fullmatch(r"set", u, re.IGNORECASE):
        return "juego"
    return u or "pzas"


def _unidad_texto(unidad: str) -> str:
    """Singular para "se comercializa por ___"; el Campo "Unidad" sigue como pzas/juego."""
    u = _unidad(unidad)
    return "pieza" if u == "pzas" else u


def _si(flag: int, texto: str) -> str:
    return texto if flag else ""


def _modelos_ordenados(e: EntradaRepuesto) -> list[str]:
    """El equipo propio primero y luego los compatibles de togroup, sin repetir."""
    codigo = e.codigo_equipo.strip()
    codigos = list(dict.fromkeys(e.compat_codigos)) or [codigo]
    return [codigo] + [c for c in codigos if c != codigo]


def _campos(e: EntradaRepuesto) -> list[tuple[str, str]]:
    """Pares Campo/Valor de la ficha: solo datos de AMS y togroup, nada redactado."""
    campos = [("Modelo compatible", c) for c in _modelos_ordenados(e)[:MAX_MODELOS_COMPATIBLES]]
    campos.append(("Número de parte", e.numero_parte))
    similares: list[str] = []
    vistos_similares = {e.modelo.casefold()}
    for r in e.compat_repuestos:
        if r.casefold() not in vistos_similares:
            vistos_similares.add(r.casefold())
            similares.append(r)
    campos += [("Número de parte similar", r) for r in similares[:MAX_PARTES_SIMILARES]]
    campos.append(("Fácil de dañar", "Sí" if e.facil_danar else "No"))
    campos.append(("Unidad", _unidad(e.unidad)))
    campos.append(("Peso", _peso_texto(e.peso_kg) or "No especificado"))
    return campos


def datos_para_copilot(e: EntradaRepuesto) -> list[str]:
    """Especificaciones del prompt de Copilot para un -SP- (2026-11-03): los DATOS
    del repuesto, una línea «Campo: Valor» cada uno. Nunca los textos de
    `generar_ficha` -- la ficha la redacta Copilot con la plantilla de repuestos."""
    pieza, equipo = separar_descripcion(e.descripcion)
    lineas = [f"Pieza: {pieza}"] if pieza else []
    lineas.append(f"Equipo: {(equipo + ' ') if equipo else ''}{e.codigo_equipo.strip()}")
    if not e.compat_codigos:
        lineas.append("Compatibles en togroup: sin datos (compatible solo con el equipo propio)")
    return lineas + [f"{c}: {v}" for c, v in _campos(e)]


def generar_ficha(e: EntradaRepuesto) -> FichaRepuesto:
    pieza, equipo = separar_descripcion(e.descripcion)
    codigo = e.codigo_equipo.strip()
    ordenados = _modelos_ordenados(e)
    mp = _frase_modelos(ordenados)

    sin_bateria = bool(re.search(r"LI\d", codigo)) or bool(
        re.search(r"inal[aá]mbric|bater", equipo, re.IGNORECASE))
    texto_equipo = f"{equipo} {pieza}"
    a_gasolina = bool(re.search(
        r"motoguad|generador|motobomba|guada[nñ]a|motosierra|gasolina", texto_equipo, re.IGNORECASE)
    ) and not re.search(r"el[eé]ctric", texto_equipo, re.IGNORECASE)
    seguridad = (
        "apagado y con la batería retirada" if sin_bateria
        else "apagado y frío" if a_gasolina
        else "apagado y desconectado de cualquier fuente de energía")

    peso = _peso_texto(e.peso_kg)
    und_texto = _unidad_texto(e.unidad)
    equipo_frase = f"{equipo or 'herramienta'} {codigo}"

    k = [
        f"Este repuesto {pieza} para {equipo_frase} de la marca TOTAL está diseñado para su uso en equipos "
        f"compatibles con {mp}. Es un componente de reemplazo de la línea de Repuestos TOTAL"
        f"{_si(ideal, ', ideal para mantenimiento preventivo y correctivo')}. "
        "Su función principal es restaurar el funcionamiento óptimo del equipo cuando la pieza original "
        f"presenta desgaste o falla{_si(gar, ', garantizando la continuidad operativa de la herramienta')}."
        f"{_si(ext, ' Su diseño facilita una instalación rápida y segura.')}"
        for ideal in (1, 0) for gar in (1, 0) for ext in (0, 1)
    ]
    l = [
        f"Se recomienda verificar la compatibilidad exclusiva con {mp} antes de la instalación. "
        f"Asegúrese de que el equipo esté {seguridad} antes de realizar el cambio de pieza."
        f"{_si(cons, ' Conserve el empaque original para futuras referencias.')} "
        f"{'Utilice herramientas adecuadas y, de ser posible, solicite' if herr else 'Solicite'} "
        "que la instalación sea realizada por personal técnico capacitado o siguiendo las instrucciones "
        f"del manual del equipo.{_si(ext, ' Evite forzar la pieza durante el montaje.')}"
        for herr in (1, 0) for ext in (0, 1) for cons in (1, 0)
    ]
    cuidado = (
        "Atención: este componente es fácil de dañar, por lo que se recomienda manipularlo con cuidado "
        "durante el transporte y la instalación." if e.facil_danar
        else "Se recomienda manipularlo con cuidado durante el transporte y la instalación para evitar "
             "daños innecesarios.")
    m_ = [
        f"Este repuesto {'tiene un peso de ' + peso if peso else 'no tiene un peso registrado'} y se "
        f"comercializa por {und_texto}. {cuidado} Compatible únicamente con {mp} de TOTAL."
        f"{_si(acc, ' No incluye accesorios adicionales salvo que se especifique lo contrario.')}"
        f"{_si(ver, ' Verifique el estado del repuesto al momento de recibirlo.')}"
        f"{_si(alm, ' Almacénelo en un lugar seco, protegido de la humedad y de los golpes.')}"
        for alm in (0, 1) for ver in (1, 0) for acc in (1, 0)
    ]
    (ta, wa), (tl, wl), (tm, wm) = _elegir(k), _elegir(l), _elegir(m_)

    campos = _campos(e)

    adv: list[str] = []
    criticas: list[str] = []
    for nombre, w in (("Aplicación", wa), ("Recomendaciones", wl), ("Observaciones", wm)):
        if not PALABRAS_MIN <= w <= PALABRAS_MAX:
            criticas.append(f"Texto fuera de rango: {nombre} tiene {w} palabras (debe estar entre "
                            f"{PALABRAS_MIN} y {PALABRAS_MAX}).")
    if not pieza:
        criticas.append("No se pudo separar la pieza de la descripción (se espera «PIEZA P/EQUIPO CÓDIGO»).")
    if not e.compat_codigos:
        adv.append("Sin compatibles en togroup: solo se lista el modelo propio.")
    else:
        if codigo.casefold() not in {c.casefold() for c in e.compat_codigos}:
            adv.append(f"El equipo {codigo} no aparece entre los códigos compatibles de togroup.")
        if e.modelo.casefold() not in {r.casefold() for r in e.compat_repuestos}:
            adv.append("El modelo no aparece entre los números de repuesto del modal de togroup.")
    if peso is None:
        adv.append("Peso 0 o ausente en AMS: se escribió «No especificado».")
    adv = criticas + adv
    return FichaRepuesto(
        modelo=e.modelo, descripcion=e.descripcion, aplicacion=ta, recomendaciones=tl,
        observaciones=tm, campos=campos, palabras=(wa, wl, wm), advertencias=adv, criticas=criticas)


# --------------------------------------------------------------------------
# Entrada
# --------------------------------------------------------------------------

def parsear_modal_compatibles(texto: str, numero_parte: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Texto del modal "Compatible" de togroup (celdas separadas por `|` o por
    tabulación/salto de línea): `Número de parte|Número de repuesto|Código|`
    seguido de la parte, N repuestos y N códigos. Devuelve (repuestos, códigos).

    Si el texto no calza con esa forma (N desigual, sin la parte esperada) se
    rechaza -- nunca se adivina qué celda es qué."""
    if not texto.strip():
        return (), ()
    celdas = [c.strip() for c in re.split(r"[|\t\r\n]+", texto) if c.strip()]
    if celdas[:3] == ["Número de parte", "Número de repuesto", "Código"]:
        celdas = celdas[3:]
    if not celdas or celdas[0] != numero_parte.strip():
        raise EntradaInvalida(
            "El texto de compatibles no empieza por el número de parte de AMS "
            f"({numero_parte.strip()}); revisá que sea el modal del repuesto correcto.")
    if any(c[:1] in ("=", "+", "-", "@") for c in celdas):
        raise EntradaInvalida("Un valor de compatibles empieza por =, +, - o @: Excel lo tomaría como fórmula.")
    resto = celdas[1:]
    if not resto or len(resto) % 2:
        raise EntradaInvalida(
            "El texto de compatibles debe traer tantos números de repuesto como códigos de equipo.")
    n = len(resto) // 2
    return tuple(resto[:n]), tuple(resto[n:])


def _parsear_peso(txt: str) -> Optional[float]:
    t = txt.strip().replace(",", ".")
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        raise EntradaInvalida(f"Peso no numérico: «{txt.strip()}» (se espera kg, ej. 0.81).") from None
    if not math.isfinite(v):
        raise EntradaInvalida(f"Peso no numérico: «{txt.strip()}» (se espera kg, ej. 0.81).")
    if v < 0:
        raise EntradaInvalida("El peso no puede ser negativo.")
    if v > 100000:
        raise EntradaInvalida("Peso fuera de rango (¿está en kg?).")
    return v


def _parsear_facil_danar(txt: str) -> bool:
    t = txt.strip().lower()
    if t in ("yes", "sí", "si", "true", "1", "y"):
        return True
    if t in ("no", "false", "0", "n"):
        return False
    raise EntradaInvalida(
        f"«Fácil de dañar» debe ser Yes/No, no «{txt.strip()}»." if t else "Falta «Fácil de dañar» (Yes/No).")


def _es_encabezado(celdas: list[str]) -> bool:
    return bool(celdas) and celdas[0].strip().lower() in ("modelo", "model")


def parsear_tsv(
    texto: str, resolver_descripcion: Optional[ResolverDescripcion] = None,
) -> tuple[list[EntradaRepuesto], list[dict[str, Any]]]:
    """Filas pegadas desde Excel, una por repuesto, columnas separadas por
    tabulación: Modelo, Descripción, N.º de parte AMS, Unidad, Peso (kg),
    Fácil de dañar (Yes/No), Equipo (`CÓDIGO;Nombre` tal como sale en AMS),
    Compatibles (texto del modal de togroup, vacío si no está en togroup).
    Si la Descripción viene vacía y hay `resolver_descripcion` (ZK), se completa
    con la de ese Modelo; nunca se elige entre varias ni se adivina.
    Una primera línea de encabezados se ignora. Devuelve (entradas, errores);
    una fila con error no detiene a las demás y nunca se completa a ojo."""
    entradas: list[EntradaRepuesto] = []
    errores: list[dict[str, Any]] = []
    vistos: set[str] = set()
    # `csv` (y no `split`) porque Excel entrecomilla las celdas con saltos de
    # línea al copiar -- el texto del modal de togroup suele venir así.
    try:
        filas = list(csv.reader(io.StringIO(texto), delimiter="\t", quotechar='"'))
    except csv.Error as exc:
        raise EntradaInvalida(f"No se pudo leer el texto pegado ({exc}). Revisá las comillas.") from exc
    con_datos = [f for f in filas if any(c.strip() for c in f)]
    if len(con_datos) > MAX_FILAS + (1 if con_datos and _es_encabezado([c.strip() for c in con_datos[0]]) else 0):
        raise EntradaInvalida(f"Máximo {MAX_FILAS} filas por vez.")
    primera = True
    for n, fila in enumerate(filas, start=1):
        if not any(c.strip() for c in fila):
            continue
        celdas = [c.strip() for c in fila]
        if primera and _es_encabezado(celdas):
            primera = False
            continue
        primera = False
        try:
            if len(celdas) < 7:
                raise EntradaInvalida(
                    f"Faltan columnas: se esperan 8 separadas por tabulación ({', '.join(_COLUMNAS_TSV)}).")
            if len(celdas) > 8:
                raise EntradaInvalida("Sobran columnas: se esperan exactamente 8.")
            celdas += [""] * (8 - len(celdas))
            for i, valor in enumerate(celdas):
                if i != 4 and valor[:1] in ("=", "+", "-", "@"):
                    raise EntradaInvalida(
                        "Un valor empieza por =, +, - o @: Excel lo tomaría como fórmula al pegarlo.")
            modelo, desc, parte, unidad, peso, facil, equipo, compat = celdas[:8]
            for nombre, valor in (("Modelo", modelo), ("N.º de parte", parte), ("Equipo", equipo)):
                if not valor:
                    raise EntradaInvalida(f"Falta {nombre}.")
            if not desc:
                if resolver_descripcion is None:
                    raise EntradaInvalida("Falta Descripción.")
                desc = resolver_descripcion(modelo).strip()
                if not desc:
                    raise EntradaInvalida("La descripción de ZK está vacía; pegala en la columna Descripción.")
            clave = modelo.upper()
            if clave in vistos:
                raise EntradaInvalida("Modelo repetido en la lista.")
            codigo = equipo.split(";")[0].strip()
            if not codigo:
                raise EntradaInvalida("Equipo sin código (se espera «CÓDIGO;Nombre»).")
            repuestos, codigos = parsear_modal_compatibles(compat, parte)
            entradas.append(EntradaRepuesto(
                modelo=modelo, descripcion=desc, numero_parte=parte, unidad=unidad,
                peso_kg=_parsear_peso(peso), facil_danar=_parsear_facil_danar(facil),
                codigo_equipo=codigo, compat_repuestos=repuestos, compat_codigos=codigos))
            vistos.add(clave)
        except EntradaInvalida as exc:
            errores.append({"linea": n, "modelo": celdas[0] if celdas else "", "motivo": str(exc)})
    return entradas, errores


def generar_lote(texto: str, resolver_descripcion: Optional[ResolverDescripcion] = None) -> dict[str, Any]:
    entradas, errores = parsear_tsv(texto, resolver_descripcion)
    rechazadas_al_leer = len(errores)
    fichas: list[FichaRepuesto] = []
    for e in entradas:
        try:
            fichas.append(generar_ficha(e))
        except Exception:  # noqa: BLE001 -- un fallo inesperado es error de ESA fila, no tumba el lote
            errores.append({"linea": 0, "modelo": e.modelo, "motivo": "No se pudo generar la ficha de este repuesto."})
    return {
        "fichas": [f.a_dict() for f in fichas],
        "errores": errores,
        "resumen": {
            "recibidas": len(entradas) + rechazadas_al_leer, "generadas": len(fichas),
            "rechazadas": len(errores), "a_revisar": sum(1 for f in fichas if f.estado != "OK"),
        },
        "tsv": a_tsv(fichas),
    }


def a_tsv(fichas: list[FichaRepuesto]) -> str:
    """Pegable en Excel: Modelo, Aplicación, Recomendaciones, Observaciones y
    luego Campo/Valor en pares (sin encabezado, para pegar bajo los propios).
    Los textos no llevan tabulaciones ni saltos de línea."""
    def limpio(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip()
    filas = []
    for f in fichas:
        celdas = [f.modelo, f.aplicacion, f.recomendaciones, f.observaciones]
        for campo, valor in f.campos:
            celdas += [campo, valor]
        filas.append("\t".join(limpio(c) for c in celdas))
    return "\n".join(filas)
