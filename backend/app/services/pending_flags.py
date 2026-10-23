"""Catálogo ÚNICO de banderas de pendientes: la definición de cada filtro del
dashboard y del listado vive aquí y en ningún otro sitio.

Ninguna regla de negocio se redefine en este módulo. `evaluar` solo LEE lo que
ya calcularon los servicios existentes:

  * `validation_service.validar_campo_valor` -> los códigos Campo/Valor
    (llegan aquí dentro de `avance.errores_bloqueantes`, ya filtrados).
  * `avance_service.calcular_avance_propuesto` -> si el AVANCE almacenado
    coincide con el que la regla aprobada propone.
  * `validation_service.validar_carac_valor` -> las advertencias Carac/Valor.
  * Las columnas CK/CL ya almacenadas -> VIGENTE / DESCONTINUADO / FT.WEB.

Si mañana cambia una regla, cambia en SU servicio y esto la sigue sin tocarse.
Ese es el motivo de que sea una función pura sin E/S: no puede desincronizarse
de la fuente porque no guarda ninguna copia de la fuente.

Sobre VIGENTE / DESCONTINUADO / FT.WEB
--------------------------------------
Se leen de las columnas ALMACENADAS (CK y CL), no de una consulta a ZK. Desde
la migración global del 2026-08-25 esas columnas SON el valor calculado por
GTG.BIDATA para las 7.622 filas, así que hoy coinciden exactamente con la
consulta en vivo. Es además lo que el dashboard ya hacía antes de esta fase:
sus tarjetas VIGENTE/DESCONTINUADO/FT.WEB enlazan desde siempre a
`?vigente_actual=…` / `?ft_web_actual=…`, que filtran por el valor almacenado.
Leerlo igual aquí es lo que garantiza que el conteo de una tarjeta y el total
del listado al pulsarla den el MISMO número.

`DashboardSummary.vigente` / `.descontinuado` siguen saliendo de la consulta
en vivo a ZK y no se tocan: son un indicador distinto (¿qué dice ZK hoy?), no
el mismo con otra implementación. Pueden separarse si ZK cambia y todavía no
se ha corrido el refresco global -- ver docs/EXCEL_EXPORT_IMPORT_FUTURO.md §2.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.models.preview import AvancePreview
from app.models.product import Product
from app.services.validation_service import validar_carac_valor
from app.utils.normalization import is_blank


@dataclass(frozen=True)
class FiltroPendiente:
    """Un filtro del catálogo. `tooltip` es la definición en lenguaje llano:
    la interfaz la muestra tal cual y NO escribe la suya, para que no haya dos
    descripciones de la misma regla que puedan divergir."""

    id: str
    etiqueta: str
    tooltip: str
    #: "error" (bloquea subir el producto) | "advertencia" (informativo) |
    #: "estado" (ni bueno ni malo: describe en qué situación está el producto).
    #: La interfaz deriva el color de aquí; los colores son tokens de CSS y no
    #: viajan desde el servidor.
    severidad: str
    #: Dónde le corresponde salir en la interfaz. No es cosmética: es lo que
    #: impide que esta fase reintroduzca por la puerta de atrás los
    #: indicadores que la unificación del 2026-08-13 retiró a propósito.
    #:
    #:   "seccion"     -> "Pendientes por sección" del dashboard.
    #:   "campo_valor" -> taxonomía de errores Campo/Valor. Ya tiene su propio
    #:                    desglose ("Ver desglose de errores Campo/Valor"), y
    #:                    el dashboard muestra UNA sola cifra de errores que
    #:                    cuenta productos únicos. Volver a listar aquí sus
    #:                    subtipos sería el doble conteo que aquella fase
    #:                    eliminó. Como FILTRO sí existe en todas partes.
    #:   "estado"      -> VIGENTE / FT.WEB / completo…: ya tienen su tarjeta.
    grupo: str
    #: Campo del editor de producto donde se corrige (el `id` del input en
    #: ProductEditPage): lo usa "Llévame a corregirlo" de la mascota
    #: (docs/MASCOTA.md). None = no se corrige a mano (calculado o estado).
    #: Para la familia Campo/Valor apunta a la primera pareja; el editor salta
    #: a la que tenga el error marcado.
    campo_editor: Optional[str] = None


#: Orden de presentación. Es también el orden en que la interfaz pinta los
#: contadores de cada agrupación.
CATALOGO: tuple[FiltroPendiente, ...] = (
    FiltroPendiente("aplicacion", "Pendientes de Aplicación",
                    "La columna Aplicación está vacía.", "advertencia", "seccion",
                    campo_editor="aplicacion"),
    FiltroPendiente("recomendaciones", "Pendientes de Recomendaciones",
                    "La columna Recomendaciones está vacía.", "advertencia", "seccion",
                    campo_editor="recomendaciones"),
    FiltroPendiente("observaciones", "Pendientes de Observaciones",
                    "La columna Observaciones está vacía.", "advertencia", "seccion",
                    campo_editor="observaciones"),
    FiltroPendiente("accesorios", "Pendientes de Accesorios",
                    "Valor.1 (accesorios) está vacío.", "advertencia", "seccion",
                    campo_editor="valorpunto1"),
    FiltroPendiente("medidas", "Pendientes de Medidas",
                    "Valor.2 (medidas) está vacío.", "advertencia", "seccion",
                    campo_editor="valorpunto2"),
    FiltroPendiente("peso", "Pendientes de Peso",
                    "Valor.3 (peso) está vacío.", "advertencia", "seccion",
                    campo_editor="valorpunto3"),
    FiltroPendiente("empaque", "Pendientes de Empaque",
                    "Valor.4 (empaque) está vacío.", "advertencia", "seccion",
                    campo_editor="valorpunto4"),
    FiltroPendiente("avance_pendiente", "AVANCE desactualizado",
                    "El AVANCE almacenado no coincide con el que proponen las reglas vigentes.",
                    "advertencia", "seccion"),
    FiltroPendiente("especificaciones", "Pendientes de Especificaciones",
                    "El producto no tiene ninguna pareja Campo/Valor completa.", "error", "campo_valor",
                    campo_editor="campo1"),
    FiltroPendiente("campo_sin_valor", "Campo sin Valor",
                    "Alguna columna Campo tiene contenido y su Valor está vacío.", "error", "campo_valor",
                    campo_editor="campo1"),
    FiltroPendiente("valor_sin_campo", "Valor sin Campo",
                    "Alguna columna Valor tiene contenido y su Campo está vacío.", "error", "campo_valor",
                    campo_editor="campo1"),
    FiltroPendiente("sin_especificaciones", "Sin especificaciones",
                    "El producto no tiene ninguna pareja Campo/Valor completa.", "error", "campo_valor",
                    campo_editor="campo1"),
    FiltroPendiente("hueco_intermedio", "Hueco intermedio",
                    "Hay una pareja Campo/Valor vacía antes de otra posterior con datos.",
                    "error", "campo_valor",
                    campo_editor="campo1"),
    FiltroPendiente("con_advertencias", "Con advertencias",
                    "Alguna pareja Carac/Valor está a medias (informativo, no bloquea).",
                    "advertencia", "campo_valor",
                    campo_editor="carac1"),
    FiltroPendiente("ft_web_no", "FT. WEB = NO",
                    "La columna FT. WEB almacenada vale NO.", "estado", "estado"),
    FiltroPendiente("vigente", "VIGENTE",
                    "La columna VIGENTE almacenada vale VIGENTE.", "estado", "estado"),
    FiltroPendiente("descontinuado", "DESCONTINUADO",
                    "La columna VIGENTE almacenada vale DESCONTINUADO.", "estado", "estado"),
    FiltroPendiente("completo", "Completo",
                    "El producto no tiene ningún error Campo/Valor.", "estado", "estado"),
    FiltroPendiente("incompleto", "Incompleto",
                    "El producto tiene al menos un error Campo/Valor.", "error", "estado"),
    FiltroPendiente("con_errores", "Con errores",
                    "El producto tiene al menos un error Campo/Valor.", "error", "estado"),
)

IDS: frozenset[str] = frozenset(f.id for f in CATALOGO)

#: Orden estable, para iterar contadores sin depender del orden de un `set`.
IDS_ORDENADOS: tuple[str, ...] = tuple(f.id for f in CATALOGO)

#: Sinónimos EXACTOS: mismo predicado, tres nombres distintos en el encargo.
#: Se conservan los tres ids porque son los que pide la sección 8, pero la
#: regla se evalúa UNA vez y se copia -- nunca se calcula dos veces ni puede
#: dar resultados distintos. Documentado para que nadie los "arregle" creyendo
#: que son indicadores diferentes.
ALIAS: dict[str, str] = {
    "incompleto": "con_errores",
    "especificaciones": "sin_especificaciones",
}

#: Código de `validation_service` -> id de bandera.
_POR_CODIGO: dict[str, str] = {
    "FIELD_WITHOUT_VALUE": "campo_sin_valor",
    "VALUE_WITHOUT_FIELD": "valor_sin_campo",
    "NO_TECHNICAL_SPECIFICATIONS": "sin_especificaciones",
    "INTERMEDIATE_PAIR_GAP": "hueco_intermedio",
}

#: Número de Carac/Valor -> id de bandera. Los mismos cuatro que ya usa
#: `avance_service` para redactar el AVANCE (Carac1/Valor.1 = accesorios, …).
_POR_CARAC: tuple[tuple[int, str], ...] = (
    (1, "accesorios"), (2, "medidas"), (3, "peso"), (4, "empaque"),
)


def valor_carac(product: Product, numero: int) -> Optional[str]:
    for item in product.caracteristicas:
        if item.numero == numero:
            return item.valor
    return None


def evaluar(product: Product, avance: AvancePreview) -> frozenset[str]:
    """Todas las banderas de un producto, en una pasada y sin E/S.

    `avance` debe venir de `avance_service.calcular_avance_propuesto(product)`:
    trae ya resueltos los errores Campo/Valor y la comparación con el AVANCE
    almacenado, así que este módulo no vuelve a validar nada.
    """
    flags: set[str] = set()

    if is_blank(product.aplicacion):
        flags.add("aplicacion")
    if is_blank(product.recomendaciones):
        flags.add("recomendaciones")
    if is_blank(product.observaciones):
        flags.add("observaciones")

    for numero, bandera in _POR_CARAC:
        if is_blank(valor_carac(product, numero)):
            flags.add(bandera)

    codigos = {issue.codigo for issue in avance.errores_bloqueantes}
    for codigo, bandera in _POR_CODIGO.items():
        if codigo in codigos:
            flags.add(bandera)

    if avance.errores_bloqueantes:
        flags.add("con_errores")
    else:
        flags.add("completo")

    if not avance.coincide_con_actual:
        flags.add("avance_pendiente")

    if validar_carac_valor(product):
        flags.add("con_advertencias")

    estado_vigente = (product.vigente_actual or "").strip().upper()
    if estado_vigente == "VIGENTE":
        flags.add("vigente")
    elif estado_vigente == "DESCONTINUADO":
        flags.add("descontinuado")

    if (product.ft_web_actual or "").strip().upper() == "NO":
        flags.add("ft_web_no")

    # Los sinónimos se copian del canónico: nunca se evalúan por separado.
    for alias, canonico in ALIAS.items():
        if canonico in flags:
            flags.add(alias)

    return frozenset(flags)


def validar_ids(ids: list[str]) -> list[str]:
    """Devuelve los ids desconocidos. Un filtro que no existe debe ser un error
    explícito del cliente (422), nunca un filtro ignorado en silencio que
    devuelva el catálogo entero como si no se hubiera pedido nada."""
    return [i for i in ids if i not in IDS]
