"""Catalogo central de ACTUALIZAR DATA: que campo se puede sincronizar, con que
politica, y como se clasifica cada diferencia (fase 2026-08-27).

Por que este modulo NO repite el mapeo
--------------------------------------
El mapeo ZK -> BD_PRODUCTOS ya vive en `zk_consulta_service.CONSULTA_FIELD_SOURCES`
y esta verificado contra los archivos reales (docs/UPDATE_DATA_FIELD_MAPPING.md).
Aqui se DECORA ese mapeo con la politica de cada campo; los encabezados y la
columna de destino se resuelven del `ColumnMap` real, nunca se escriben a mano.
Si manana ZK cambia de estructura, cambia en un sitio y este catalogo lo sigue.

Que afecta a que -- comprobado leyendo los servicios, no supuesto
-----------------------------------------------------------------
- `avance_service` (CJ) depende de Aplicacion, Recomendaciones, Observaciones,
  las 31 parejas Campo/Valor y Carac1..4. **Ninguno de los nueve campos que ZK
  sincroniza esta en esa lista**, asi que ACTUALIZAR DATA nunca mueve CJ por si
  mismo. Se recalcula igual y se comprueba que salga identico.
- `ft_web_service` (CL) depende de L.NEGOCIO y del AVANCE propuesto.
  **`lnegocio` SI se sincroniza**, de modo que cambiarlo puede cambiar CL.
- `vigente_service` (CK) depende solo del Modelo, que no se sincroniza nunca.
  CK se recalcula contra ZK porque desde la migracion es un valor almacenado y
  ya no se actualiza solo.

La comparacion es TEXTUAL ESTRICTA (decision del usuario del 2026-08-07): ZK es
la autoridad de formato y `187` no es lo mismo que `0187`. Este modulo no
cambia esa regla; le pone nombre. `VALORES_EQUIVALENTES_NORMALIZADOS` marca
las diferencias que son solo de forma para que puedan verse y filtrarse aparte
de las que cambian el dato -- son el 96% del volumen y sin separarlas las que
importan quedan enterradas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Optional

from app.services.zk_consulta_service import CONSULTA_FIELD_SOURCES
from app.utils.column_mapping import ColumnMap
from app.utils.editable_columns import build_logical_to_header

#: Que hacer cuando ZK no aporta valor para una celda que en BD_PRODUCTOS SI
#: tiene contenido. Por defecto, nada: un vacio de ZK no borra un dato
#: productivo sin una regla explicita que lo diga.
PoliticaVacio = Literal[
    "EMPTY_DOES_NOT_OVERWRITE",
    "EMPTY_CAN_CLEAR",
    "EMPTY_REQUIRES_CONFIRMATION",
    "EMPTY_IS_INVALID",
]

ClasificacionCelda = Literal[
    "SIN_CAMBIOS",
    "ACTUALIZAR_DESDE_ZK",
    "DESTINO_VACIO_FUENTE_CON_VALOR",
    "DESTINO_CON_VALOR_FUENTE_VACIA",
    "VALORES_EQUIVALENTES_NORMALIZADOS",
    "CONFLICTO_DE_IDENTIDAD",
    "FUENTE_AMBIGUA",
    "CAMBIO_SENSIBLE",
    "BLOQUEADO",
    "IGNORADO_POR_POLITICA",
]

Severidad = Literal["NINGUNA", "INFORMATIVA", "BAJA", "MEDIA", "ALTA", "BLOQUEANTE"]

ClasificacionIdentidad = Literal[
    "COINCIDENCIA_EXACTA",
    "COINCIDENCIA_MODELO_SKU",
    "MODELO_COINCIDE_SKU_DIFIERE",
    "SKU_COINCIDE_MODELO_DIFIERE",
    "MODELO_NO_ENCONTRADO_EN_ZK",
    "MODELO_DUPLICADO_EN_ZK",
    "SKU_DUPLICADO_EN_ZK",
    "IDENTIDAD_AMBIGUA",
    "PRODUCTO_SOLO_EN_BD_PRODUCTOS",
    "PRODUCTO_SOLO_EN_ZK",
]


@dataclass(frozen=True)
class CampoSincronizable:
    """Un campo del catalogo. `encabezado_bd` y `columna_bd` NO viven aqui: se
    resuelven del libro real en `resolver_catalogo`."""

    id: str
    encabezado_zk: str
    hoja_zk: str
    tipo: str
    normalizacion: str
    fuente_confiable: str
    puede_sobrescribir: bool
    puede_quedar_vacio: bool
    politica_vacio: PoliticaVacio
    #: Exige una confirmacion propia, aparte de la seleccion normal.
    requiere_confirmacion: bool
    #: Columnas calculadas cuyo valor puede moverse si este campo cambia.
    afecta: tuple[str, ...]
    nota: str = ""


#: `CODIGO_CON_CEROS` no es decorativo: marca los campos donde ZK conserva el
#: cero inicial que Excel perdio al guardarlos como numero. Es lo que hace que
#: la diferencia sea de FORMA y no de dato.
_TIPO_CODIGO = "CODIGO_CON_CEROS"
_TIPO_TEXTO = "TEXTO"

_POLITICAS: dict[str, CampoSincronizable] = {
    "sku": CampoSincronizable(
        id="sku", encabezado_zk="SKU", hoja_zk="TOTAL_ZK", tipo=_TIPO_TEXTO,
        normalizacion="Sin recorte interior; comparacion textual estricta.",
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=True, afecta=(),
        nota=(
            "Parte de la IDENTIDAD del producto. Se compara y se muestra, pero nunca se "
            "preselecciona: exige confirmacion propia (seccion 11 del encargo)."
        ),
    ),
    "descripcion": CampoSincronizable(
        id="descripcion", encabezado_zk="NOMBRE", hoja_zk="TOTAL_ZK", tipo=_TIPO_TEXTO,
        normalizacion="Comparacion textual estricta; los espacios de los extremos se muestran.",
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
    ),
    "marca": CampoSincronizable(
        id="marca", encabezado_zk="MARCA", hoja_zk="TOTAL_ZK", tipo=_TIPO_TEXTO,
        normalizacion="Comparacion textual estricta.",
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
    ),
    "codigo_familia": CampoSincronizable(
        id="codigo_familia", encabezado_zk="Cod_Familia", hoja_zk="SISTEMAS", tipo=_TIPO_CODIGO,
        normalizacion="ZK conserva el cero inicial; BD_PRODUCTOS lo perdio al guardarlo como numero.",
        fuente_confiable="ZK!SISTEMAS", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
        nota="Un producto ausente de SISTEMAS no puede actualizar este campo.",
    ),
    "familia": CampoSincronizable(
        id="familia", encabezado_zk="FAMILIA", hoja_zk="TOTAL_ZK", tipo=_TIPO_TEXTO,
        normalizacion="Comparacion textual estricta.",
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
    ),
    "codigo_subfamilia": CampoSincronizable(
        id="codigo_subfamilia", encabezado_zk="CodSub", hoja_zk="SISTEMAS", tipo=_TIPO_CODIGO,
        normalizacion="ZK conserva el cero inicial; BD_PRODUCTOS lo perdio al guardarlo como numero.",
        fuente_confiable="ZK!SISTEMAS", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
        nota="Un producto ausente de SISTEMAS no puede actualizar este campo.",
    ),
    "subfamilia": CampoSincronizable(
        id="subfamilia", encabezado_zk="SUB-FAMILIA", hoja_zk="TOTAL_ZK", tipo=_TIPO_TEXTO,
        normalizacion="Comparacion textual estricta.",
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
    ),
    "lnegocio": CampoSincronizable(
        id="lnegocio", encabezado_zk="MAQUINARIA", hoja_zk="TOTAL_ZK", tipo=_TIPO_TEXTO,
        normalizacion="Comparacion textual estricta.",
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=False,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=("CL",),
        nota=(
            "UNICO campo sincronizado que alimenta un calculo: `ft_web_service` decide FT. WEB "
            "a partir de L.NEGOCIO. Cambiarlo puede mover CL, y por eso su cambio se marca como "
            "sensible aunque no toque la identidad."
        ),
    ),
    "orden": CampoSincronizable(
        id="orden", encabezado_zk="ORDEN", hoja_zk="TOTAL_ZK", tipo=_TIPO_CODIGO,
        normalizacion=(
            "ZK conserva el cero inicial. Cuando ZK esta vacio, la formula de CONSULTA produce "
            "un ESPACIO literal, no vacio."
        ),
        fuente_confiable="ZK!TOTAL_ZK", puede_sobrescribir=True, puede_quedar_vacio=True,
        politica_vacio="EMPTY_DOES_NOT_OVERWRITE", requiere_confirmacion=False, afecta=(),
        nota=(
            "NO es `Nº ORDEN` (CI). Son dos columnas distintas: esta es un dato descriptivo de "
            "ZK; CI es el correlativo interno, que esta funcion no toca jamas."
        ),
    ),
}

#: Columnas calculadas: nunca se importan de ZK, se recalculan.
CALCULADAS = {
    "norden": "Se conserva del productivo. Una fila nueva la recibe del servidor (maximo + 1).",
    "avance": "Se recalcula con avance_service. Ningun campo sincronizado influye en el.",
    "vigente": "Se consulta con vigente_service contra ZK. Nunca se toma de CK almacenado.",
    "ftweb": "Se recalcula con ft_web_service. Cambia si cambia L.NEGOCIO.",
}


def campo(nombre: str) -> CampoSincronizable:
    if nombre not in _POLITICAS:
        raise KeyError(f"'{nombre}' no esta en el catalogo de campos sincronizables.")
    return _POLITICAS[nombre]


def ids_autorizados() -> frozenset[str]:
    return frozenset(_POLITICAS)


def resolver_catalogo(column_map: ColumnMap) -> list[dict]:
    """Catalogo + encabezado y columna REALES del libro.

    Se comprueba de paso que el catalogo y el mapeo verificado no se hayan
    separado: si alguien anade un campo aqui y se olvida de
    `CONSULTA_FIELD_SOURCES` (o al reves), esto lo dice en vez de dejar el
    catalogo mintiendo en silencio.
    """
    from openpyxl.utils import get_column_letter

    del_mapeo = {nombre: (hoja, enc) for nombre, hoja, enc in CONSULTA_FIELD_SOURCES}
    if set(del_mapeo) != set(_POLITICAS):
        faltan = sorted(set(del_mapeo) ^ set(_POLITICAS))
        raise RuntimeError(
            "El catalogo de ACTUALIZAR DATA y el mapeo verificado no coinciden: " + ", ".join(faltan)
        )

    header_by_logical = build_logical_to_header(column_map)
    catalogo = []
    for nombre, hoja, encabezado in CONSULTA_FIELD_SOURCES:
        definicion = _POLITICAS[nombre]
        if (definicion.hoja_zk, definicion.encabezado_zk) != (hoja, encabezado):
            raise RuntimeError(
                f"El campo '{nombre}' declara origen {definicion.hoja_zk}!{definicion.encabezado_zk} "
                f"pero el mapeo verificado dice {hoja}!{encabezado}."
            )
        col = column_map.single.get(nombre)
        catalogo.append({
            "id": definicion.id,
            "encabezado_zk": definicion.encabezado_zk,
            "hoja_zk": definicion.hoja_zk,
            "encabezado_bd": header_by_logical.get(nombre),
            "columna_bd": get_column_letter(col) if col else None,
            "tipo": definicion.tipo,
            "normalizacion": definicion.normalizacion,
            "fuente_confiable": definicion.fuente_confiable,
            "puede_sobrescribir": definicion.puede_sobrescribir,
            "puede_quedar_vacio": definicion.puede_quedar_vacio,
            "politica_vacio": definicion.politica_vacio,
            "requiere_confirmacion": definicion.requiere_confirmacion,
            "afecta": list(definicion.afecta),
            "nota": definicion.nota,
        })
    return catalogo


# --------------------------------------------------------------------------
# Clasificacion de una celda -- funcion pura
# --------------------------------------------------------------------------

_SOLO_DIGITOS = re.compile(r"-?\d+(?:\.0+)?$")


@dataclass(frozen=True)
class DiferenciaCelda:
    clasificacion: ClasificacionCelda
    severidad: Severidad
    #: Por que dos valores distintos representan el mismo dato, cuando aplica.
    #: Nunca se oculta una diferencia: se explica.
    normalizacion_aplicada: Optional[str]
    #: La celda puede preseleccionarse para aplicar.
    seleccionable: bool
    motivo: Optional[str] = None


def _equivalencia(antes: str, despues: str) -> Optional[str]:
    """Describe por que dos textos distintos son el mismo dato, o None."""
    a, d = antes.strip(), despues.strip()
    if a == d:
        return "Solo cambian los espacios de los extremos."
    if a and d and a.lstrip("0") == d.lstrip("0") and a.lstrip("0") != "":
        return f"Mismo codigo con ceros iniciales distintos ({a} = {d})."
    if _SOLO_DIGITOS.match(a) and _SOLO_DIGITOS.match(d):
        try:
            if float(a) == float(d):
                return f"Mismo numero escrito de otra forma ({a} = {d})."
        except ValueError:
            pass
    if a.upper() == d.upper():
        return "Mismo texto con distintas mayusculas."
    return None


def clasificar_celda(
    nombre_campo: str,
    valor_bd: Optional[str],
    valor_zk: Optional[str],
    *,
    fuente_ambigua: bool = False,
    producto_bloqueado: bool = False,
    conflicto_identidad: bool = False,
) -> DiferenciaCelda:
    """Clasifica UNA celda. Sin E/S: toda la regla vive aqui y se puede probar sola.

    `valor_zk is None` significa "ZK no aporta valor". Es distinto del espacio
    literal `" "` de ORDEN, que SI es un valor que CONSULTA produce.
    """
    definicion = campo(nombre_campo)

    if producto_bloqueado:
        return DiferenciaCelda("BLOQUEADO", "BLOQUEANTE", None, False,
                               "El producto esta bloqueado; ninguna de sus celdas se puede aplicar.")
    if conflicto_identidad:
        return DiferenciaCelda("CONFLICTO_DE_IDENTIDAD", "BLOQUEANTE", None, False,
                               "La identidad del producto no se pudo resolver contra ZK.")
    if fuente_ambigua:
        return DiferenciaCelda("FUENTE_AMBIGUA", "BLOQUEANTE", None, False,
                               "ZK ofrece mas de un valor para esta clave; no se elige ninguno.")
    if not definicion.puede_sobrescribir:
        return DiferenciaCelda("IGNORADO_POR_POLITICA", "INFORMATIVA", None, False,
                               f"El campo '{nombre_campo}' no se puede sobrescribir desde ZK.")

    # La igualdad se comprueba ANTES que nada. Sin esto, las 230 filas cuyo
    # ORDEN es el espacio literal `" "` en los dos lados caian en la rama de
    # "destino vacio" y se proponian como cambio, cuando son identicas. Dos
    # valores iguales no son un cambio, por vacios que parezcan.
    if valor_bd == valor_zk:
        return DiferenciaCelda("SIN_CAMBIOS", "NINGUNA", None, False)

    bd_vacio = valor_bd is None or valor_bd.strip() == ""

    # ZK no aporta valor.
    if valor_zk is None:
        if bd_vacio:
            return DiferenciaCelda("SIN_CAMBIOS", "NINGUNA", None, False)
        politica = definicion.politica_vacio
        if politica == "EMPTY_CAN_CLEAR":
            return DiferenciaCelda("DESTINO_CON_VALOR_FUENTE_VACIA", "ALTA", None, True,
                                   "La politica de este campo permite que un vacio de ZK borre el destino.")
        if politica == "EMPTY_REQUIRES_CONFIRMATION":
            return DiferenciaCelda("DESTINO_CON_VALOR_FUENTE_VACIA", "ALTA", None, False,
                                   "Borrar exige confirmacion explicita para este campo.")
        if politica == "EMPTY_IS_INVALID":
            return DiferenciaCelda("BLOQUEADO", "BLOQUEANTE", None, False,
                                   "Este campo no admite quedar vacio y ZK no aporta valor.")
        return DiferenciaCelda(
            "DESTINO_CON_VALOR_FUENTE_VACIA", "INFORMATIVA", None, False,
            "ZK no aporta valor; se conserva el actual. Un vacio de ZK nunca borra un dato existente.",
        )

    if bd_vacio:
        return DiferenciaCelda("DESTINO_VACIO_FUENTE_CON_VALOR", "MEDIA", None, True,
                               "El destino esta vacio y ZK aporta un valor.")

    equivalencia = _equivalencia(valor_bd, valor_zk)
    if equivalencia is not None:
        # Se sigue proponiendo -- ZK es la autoridad de formato -- pero con su
        # propia etiqueta, para que no se confunda con un cambio de dato.
        return DiferenciaCelda("VALORES_EQUIVALENTES_NORMALIZADOS", "BAJA", equivalencia, True)

    if definicion.requiere_confirmacion or definicion.afecta:
        motivo = (
            "Forma parte de la identidad del producto."
            if definicion.requiere_confirmacion
            else f"Cambiarlo puede mover {', '.join(definicion.afecta)}."
        )
        return DiferenciaCelda("CAMBIO_SENSIBLE", "ALTA", None,
                               not definicion.requiere_confirmacion, motivo)

    return DiferenciaCelda("ACTUALIZAR_DESDE_ZK", "MEDIA", None, True)


# --------------------------------------------------------------------------
# Clasificacion de la identidad -- funcion pura
# --------------------------------------------------------------------------

def clasificar_identidad(
    *,
    modelo_en_zk: bool,
    sku_bd: Optional[str],
    sku_zk: Optional[str],
    modelo_duplicado_en_zk: bool = False,
    sku_duplicado_en_zk: bool = False,
    colision_normalizacion: bool = False,
) -> tuple[ClasificacionIdentidad, bool]:
    """(clasificacion, bloquea). Nunca hace coincidencias aproximadas ni
    reasigna una identidad: cuando no puede decidir, bloquea."""
    if colision_normalizacion:
        return "IDENTIDAD_AMBIGUA", True
    if modelo_duplicado_en_zk:
        return "MODELO_DUPLICADO_EN_ZK", True
    if sku_duplicado_en_zk:
        return "SKU_DUPLICADO_EN_ZK", True
    if not modelo_en_zk:
        return "MODELO_NO_ENCONTRADO_EN_ZK", False

    bd = (sku_bd or "").strip().upper()
    zk = (sku_zk or "").strip().upper()
    if not bd or not zk:
        # Sin los dos SKU no se puede confirmar la coincidencia secundaria; el
        # Modelo ya coincide, asi que no se bloquea: se dice lo que se sabe.
        return "COINCIDENCIA_MODELO_SKU", False
    if bd == zk:
        return "COINCIDENCIA_EXACTA", False
    return "MODELO_COINCIDE_SKU_DIFIERE", True


# --------------------------------------------------------------------------
# CK -- VIGENTE. Clasificacion de la transicion, funcion pura
# --------------------------------------------------------------------------

ClasificacionCK = Literal[
    "SIN_CAMBIO",
    "VIGENTE_A_DESCONTINUADO",
    "DESCONTINUADO_A_VIGENTE",
    "ESTADO_NUEVO",
    "NO_DETERMINADO",
    "AMBIGUO",
    "MODELO_NO_ENCONTRADO",
]

#: Los tres estados en los que CK no se puede afirmar. Bloquean la
#: actualizacion del producto: escribir un VIGENTE que no se pudo determinar
#: seria inventarlo (seccion 13 del encargo).
CK_BLOQUEANTES: frozenset[str] = frozenset(
    {"NO_DETERMINADO", "AMBIGUO", "MODELO_NO_ENCONTRADO"}
)

_ESTADOS_CK_CONOCIDOS = {"VIGENTE", "DESCONTINUADO"}


def clasificar_ck(ck_actual: Optional[str], estado_zk: str, estado_original_zk: Optional[str]):
    """(clasificacion, ck_propuesto, bloquea).

    `estado_zk` es el `VigenteResult.estado` de `vigente_service`, que ya
    resolvio ZK. Aqui NO se vuelve a consultar nada ni se reimplementa la regla:
    solo se compara con lo que hoy tiene almacenado la columna CK.

    CK almacenado NUNCA es la fuente. Desde la migracion es un valor calculado,
    de modo que puede haber quedado atras si ZK cambio despues.
    """
    if estado_zk == "ERROR_FUENTE":
        return "NO_DETERMINADO", None, True
    if estado_zk == "NO_ENCONTRADO":
        return "MODELO_NO_ENCONTRADO", None, True
    if estado_zk == "AMBIGUO":
        return "AMBIGUO", None, True

    propuesto = (estado_original_zk or estado_zk).strip()
    actual = (ck_actual or "").strip()

    if actual.upper() == propuesto.upper():
        return "SIN_CAMBIO", propuesto, False
    if actual.upper() not in _ESTADOS_CK_CONOCIDOS:
        # Vacio, o un valor que no es ninguno de los dos estados conocidos.
        return "ESTADO_NUEVO", propuesto, False
    if actual.upper() == "VIGENTE" and propuesto.upper() == "DESCONTINUADO":
        return "VIGENTE_A_DESCONTINUADO", propuesto, False
    if actual.upper() == "DESCONTINUADO" and propuesto.upper() == "VIGENTE":
        return "DESCONTINUADO_A_VIGENTE", propuesto, False
    return "ESTADO_NUEVO", propuesto, False
