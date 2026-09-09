"""ALTA DESDE ZK: resuelve si un Modelo/SKU que no está en BD_PRODUCTOS tiene
una identidad segura en ZK_ORDENAMIENTO.xlsx desde la que arrancar un borrador
de alta. Solo lectura, sin coincidencias aproximadas y sin elegir nunca entre
duplicados -- cuando no puede decidir, bloquea.

Ajuste 2026-08-31: un CODIGO duplicado (dos filas físicas cuyo Modelo
normaliza igual, p.ej. por un espacio de más) ya NO bloquea una búsqueda por
SKU si ese SKU identifica una única fila -- una fila física no deja de ser
una sola cosa solo porque otra fila comparta su CODIGO. El bloqueo por
Modelo ambiguo sigue existiendo (`MODELO_AMBIGUO_EN_ZK`), pero ahora ofrece
`candidatos` (SKU + Descripción de cada fila) para que el usuario elija; al
elegir, el cliente repite la búsqueda por ese SKU, que este mismo módulo
resuelve a su fila exacta. Ver `zk_consulta_service.lookup_fila_exacta`.

Reutiliza `zk_consulta_service` (único lector de ZK) y `product_service`
(único lector de BD_PRODUCTOS). No crea otra vía de escritura: el alta real
la hace `audit_service.preview_add`, ya existente.
"""
from __future__ import annotations

from typing import Optional

from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, ExcelReadError, SheetNotFoundError
from app.models.add_from_zk import ZKCandidatoIdentidad, ZKIdentidadResultado
from app.services import product_service, zk_consulta_service
from app.utils.normalization import is_blank, normalize_modelo, normalize_sku


def _blank_to_none(value: Optional[str]) -> Optional[str]:
    return None if value is None or is_blank(value) else value


def _resultado_unico(
    cache: "zk_consulta_service.ZKConsultaCache", *, codigo: str, sku: Optional[str], modelo_mostrado: Optional[str],
) -> ZKIdentidadResultado:
    resultado = zk_consulta_service.lookup_fila_exacta(cache, codigo=codigo, sku=sku)
    datos: dict[str, Optional[str]] = {campo: valor.valor for campo, valor in resultado.campos.items()}
    # "modelo" se muestra tal como lo escribió/buscó el usuario (o, si llegó
    # solo por SKU, el CODIGO real de la fila resuelta) -- nunca se inventa
    # un valor: es exactamente lo que identificó al registro.
    datos["modelo"] = modelo_mostrado if modelo_mostrado is not None else codigo
    return ZKIdentidadResultado(
        clasificacion="SOLO_EN_ZK_COINCIDENCIA_UNICA",
        mensaje="Se encontró en ZK_ORDENAMIENTO.xlsx. Los datos se pueden usar para crear el producto.",
        datos=datos,
    )


def resolver_identidad_zk(
    settings: Settings, modelo: Optional[str] = None, sku: Optional[str] = None
) -> ZKIdentidadResultado:
    modelo = _blank_to_none(modelo)
    sku = _blank_to_none(sku)

    if modelo is None and sku is None:
        return ZKIdentidadResultado(
            clasificacion="IDENTIDAD_INCOMPLETA",
            mensaje="Se necesita al menos un Modelo o un SKU para consultar ZK_ORDENAMIENTO.xlsx.",
        )

    if modelo is not None and product_service.get_by_modelo(settings, modelo) is not None:
        return ZKIdentidadResultado(clasificacion="EXISTE_EN_BD", mensaje="El producto ya existe en BD_PRODUCTOS.")
    if sku is not None and product_service.get_by_sku(settings, sku) is not None:
        return ZKIdentidadResultado(clasificacion="EXISTE_EN_BD", mensaje="El producto ya existe en BD_PRODUCTOS.")

    try:
        cache = zk_consulta_service.get_consulta_cache(settings)
    except (ExcelFileNotFoundError, ExcelReadError, SheetNotFoundError):
        return ZKIdentidadResultado(
            clasificacion="ZK_NO_DISPONIBLE",
            mensaje="No se pudo consultar ZK_ORDENAMIENTO.xlsx en este momento. Inténtalo de nuevo más tarde.",
        )

    key_m = normalize_modelo(modelo).normalized if modelo is not None else None
    key_s = normalize_sku(sku).normalized if sku is not None else None

    # 1) SKU duplicado (aparece en más de una fila física, sin importar su
    # CODIGO) bloquea siempre -- regla 2 del ajuste.
    filas_sku = cache.filas_por_sku_total_zk.get(key_s, []) if key_s else []
    if len(filas_sku) > 1:
        return ZKIdentidadResultado(
            clasificacion="SKU_AMBIGUO_EN_ZK",
            mensaje=(
                f"El SKU '{sku}' aparece en {len(filas_sku)} filas distintas de ZK_ORDENAMIENTO.xlsx; "
                "no se puede elegir automáticamente cuál usar."
            ),
            total_coincidencias=len(filas_sku),
        )
    fila_sku = filas_sku[0] if len(filas_sku) == 1 else None

    # 2) Modelo Y SKU juntos: solo se permite si el SKU resuelto pertenece a
    # la MISMA fila que el Modelo pedido -- regla 4 del ajuste. Un CODIGO
    # ambiguo del lado del Modelo no importa aquí: el SKU ya identificó una
    # fila física concreta: o coincide con ese Modelo, o no.
    if key_m is not None and fila_sku is not None:
        if fila_sku.codigo_normalizado != key_m:
            return ZKIdentidadResultado(
                clasificacion="MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS",
                mensaje=(
                    f"El Modelo '{modelo}' y el SKU '{sku}' corresponden a registros distintos en "
                    "ZK_ORDENAMIENTO.xlsx."
                ),
            )
        return _resultado_unico(cache, codigo=key_m, sku=key_s, modelo_mostrado=modelo)

    # 3) Solo SKU (o el Modelo dado no aporta nada útil): el SKU manda y
    # resuelve su fila exacta -- regla 1 del ajuste. No bloquea solo porque
    # esa fila comparta CODIGO con otra: eso es asunto de una búsqueda por
    # Modelo, no de esta búsqueda por SKU.
    if fila_sku is not None:
        return _resultado_unico(cache, codigo=fila_sku.codigo_normalizado, sku=key_s, modelo_mostrado=modelo)

    if key_m is None:
        return ZKIdentidadResultado(
            clasificacion="NO_EXISTE_EN_BD_NI_ZK",
            mensaje="No se encontró ningún producto con esa identidad en BD_PRODUCTOS ni en ZK_ORDENAMIENTO.xlsx.",
        )

    # 4) A partir de aquí decide el Modelo (el SKU, si vino, no resolvió
    # nada y se ignora -- igual que si nunca se hubiera dado).
    filas_modelo = cache.filas_por_codigo_total_zk.get(key_m, [])
    if len(filas_modelo) > 1:
        # Modelo ambiguo en TOTAL_ZK -- regla 3: se ofrece el selector con
        # SKU + Descripción de cada fila en vez de bloquear sin más. Elegir
        # una vuelve a entrar por el camino de SKU de arriba.
        candidatos = zk_consulta_service.candidatos_por_codigo(cache, key_m)
        return ZKIdentidadResultado(
            clasificacion="MODELO_AMBIGUO_EN_ZK",
            mensaje=(
                f"El Modelo '{modelo}' aparece {len(filas_modelo)} veces en ZK_ORDENAMIENTO.xlsx. "
                "Elegí el SKU del producto que buscás para continuar."
            ),
            total_coincidencias=len(filas_modelo),
            candidatos=[ZKCandidatoIdentidad(**c) for c in candidatos],
        )
    if len(filas_modelo) == 1:
        return _resultado_unico(
            cache, codigo=key_m, sku=zk_consulta_service.sku_de_fila(filas_modelo[0]), modelo_mostrado=modelo,
        )

    # 5) Nada en TOTAL_ZK -- caso raro, presente solo en SISTEMAS (ver el
    # docstring de zk_consulta_service sobre las dos tablas fuente de
    # CONSULTA: un Modelo puede existir en una y no en la otra).
    filas_sistemas = cache.filas_por_codigo_sistemas.get(key_m, [])
    if len(filas_sistemas) > 1:
        return ZKIdentidadResultado(
            clasificacion="MODELO_AMBIGUO_EN_ZK",
            mensaje=(
                f"El Modelo '{modelo}' aparece {len(filas_sistemas)} veces en ZK_ORDENAMIENTO.xlsx; no "
                "se puede elegir automáticamente cuál usar. Resuélvelo manualmente en ZK antes de crear "
                "el producto."
            ),
            total_coincidencias=len(filas_sistemas),
        )
    if len(filas_sistemas) == 1:
        return _resultado_unico(cache, codigo=key_m, sku=None, modelo_mostrado=modelo)

    return ZKIdentidadResultado(
        clasificacion="NO_EXISTE_EN_BD_NI_ZK",
        mensaje="No se encontró ningún producto con esa identidad en BD_PRODUCTOS ni en ZK_ORDENAMIENTO.xlsx.",
    )


def resolver_identidad_zk_auto(settings: Settings, valor: Optional[str]) -> ZKIdentidadResultado:
    """Variante para búsqueda masiva con tipo "auto": prueba el mismo texto
    primero como Modelo y, solo si ahí no hay ningún indicio (ni único ni
    ambiguo), como SKU. A propósito NUNCA llama `resolver_identidad_zk` con
    ambos a la vez aquí -- eso compara un Modelo CONTRA un SKU de la MISMA
    fila (sección 7), y un único texto de entrada masiva no declara esa
    relación; tratarlo así generaría "registros distintos" por coincidencias
    de columnas sin relación entre sí.
    """
    por_modelo = resolver_identidad_zk(settings, modelo=valor, sku=None)
    if por_modelo.clasificacion != "NO_EXISTE_EN_BD_NI_ZK":
        return por_modelo
    return resolver_identidad_zk(settings, modelo=None, sku=valor)
