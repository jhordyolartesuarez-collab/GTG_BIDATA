"""Listado paginado/filtrado de productos y opciones de filtro (Etapa 6).

Reutiliza `excel_reader`/`product_service`/`validation_service` -- no
reimplementa ninguna regla de negocio, solo pagina/filtra sobre la caché ya
existente. Filtra y ordena en memoria (7,571 productos caben cómodos; no se
justifica una base de datos ni un índice adicional para este volumen).
"""
from __future__ import annotations

from typing import Optional

from app.core.config import Settings
from app.models.listing import FacetOptions, OrdenListado, PagedProductList, ProductListItem
from app.services import pending_flags
from app.services.avance_service import calcular_avance_propuesto
from app.services.excel_reader import BDProductosCache, get_bd_productos_cache
from app.services.product_service import row_to_product
from app.utils.normalization import is_blank

# ponytail: cachea los ~7,571 ProductListItem ya evaluados (incluye
# validación Campo/Valor, ~1s en frío) atados a la IDENTIDAD del objeto de
# BDProductosCache -- get_bd_productos_cache() devuelve SIEMPRE el mismo
# objeto mientras la caché de Excel siga vigente, y uno nuevo tras recargar
# (TTL o cambio de archivo), así que `id(cache)` es una clave de invalidación
# barata y correcta sin duplicar la lógica de TTL de excel_reader. Si el
# volumen de productos creciera un orden de magnitud, upgrade path: mover
# esta evaluación a un índice invertido por filtro en excel_reader.
_items_cache: Optional[tuple[int, list[ProductListItem]]] = None


def _all_items(cache: BDProductosCache) -> list[ProductListItem]:
    global _items_cache
    if _items_cache is not None and _items_cache[0] == id(cache):
        return _items_cache[1]

    items: list[ProductListItem] = []
    for row in cache.rows:
        product = row_to_product(row, cache.column_map)
        # `calcular_avance_propuesto` ya llama por dentro a
        # `validar_campo_valor` y devuelve sus errores bloqueantes, así que
        # sustituye a la llamada que había aquí en vez de sumarse a ella: una
        # sola validación por producto, igual que antes, y de paso queda
        # disponible la comparación con el AVANCE almacenado que necesita la
        # bandera `avance_pendiente`.
        avance = calcular_avance_propuesto(product)
        banderas = pending_flags.evaluar(product, avance)
        items.append(ProductListItem(
            excel_row=row.excel_row,
            modelo=str(product.modelo) if product.modelo is not None else "",
            sku=str(product.sku) if product.sku is not None else "",
            descripcion=product.descripcion,
            marca=product.marca,
            familia=product.familia,
            subfamilia=product.subfamilia,
            l_negocio=product.l_negocio,
            n_orden=str(product.n_orden) if product.n_orden is not None else None,
            avance_actual=product.avance_actual,
            vigente_actual=product.vigente_actual,
            ft_web_actual=product.ft_web_actual,
            tiene_errores_campo_valor=bool(avance.errores_bloqueantes),
            banderas=sorted(banderas),
        ))
    _items_cache = (id(cache), items)
    return items


def _matches_text(item: ProductListItem, query: str, q_campo: Optional[str] = None) -> bool:
    """`q_campo` acota la búsqueda al campo que el usuario eligió en el
    selector Modelo/SKU de la pantalla de búsqueda. Sin él (comportamiento
    previo, intacto) busca en Modelo + SKU + Descripción a la vez."""
    q = query.strip().upper()
    if not q:
        return True
    if q_campo == "modelo":
        campos = (item.modelo,)
    elif q_campo == "sku":
        campos = (item.sku,)
    elif q_campo == "auto":
        # Automático (2026-10-01): lo escrito puede ser Modelo o SKU -- hay Modelos
        # numéricos (p. ej. 201802), así que nunca se asume por la forma del texto.
        campos = (item.modelo, item.sku)
    else:
        campos = (item.modelo, item.sku, item.descripcion)
    haystack = " ".join(v for v in campos if v).upper()
    return q in haystack


def listar_productos(
    settings: Settings, *,
    page: int = 1, page_size: int = 50,
    marca: Optional[str] = None, familia: Optional[str] = None, subfamilia: Optional[str] = None,
    l_negocio: Optional[str] = None, ft_web_actual: Optional[str] = None, vigente_actual: Optional[str] = None,
    con_errores: Optional[bool] = None, pendiente: Optional[list[str]] = None,
    q: Optional[str] = None, q_campo: Optional[str] = None,
    orden: OrdenListado = "excel_row",
) -> PagedProductList:
    """`pendiente` acepta varios ids del catálogo de `pending_flags`.

    Semántica (sección 12 del encargo de 2026-08-25): **OR dentro del grupo**
    -- un producto entra si tiene AL MENOS UNA de las banderas pedidas -- y
    **AND entre grupos distintos**: `marca=TILER&pendiente=medidas` devuelve
    los TILER a los que además les faltan medidas.
    """
    cache = get_bd_productos_cache(settings)
    items: list[ProductListItem] = []
    pedidas = set(pendiente or ())

    for item in _all_items(cache):
        if pedidas and pedidas.isdisjoint(item.banderas):
            continue
        if marca and (item.marca or "").strip().upper() != marca.strip().upper():
            continue
        if familia and (item.familia or "").strip().upper() != familia.strip().upper():
            continue
        if subfamilia and (item.subfamilia or "").strip().upper() != subfamilia.strip().upper():
            continue
        if l_negocio and (item.l_negocio or "").strip().upper() != l_negocio.strip().upper():
            continue
        if ft_web_actual and (item.ft_web_actual or "").strip().upper() != ft_web_actual.strip().upper():
            continue
        if vigente_actual and (item.vigente_actual or "").strip().upper() != vigente_actual.strip().upper():
            continue
        if q and not _matches_text(item, q, q_campo):
            continue
        if con_errores is not None and item.tiene_errores_campo_valor != con_errores:
            continue
        items.append(item)

    key_fn = {
        "modelo": lambda i: i.modelo, "sku": lambda i: i.sku, "marca": lambda i: i.marca or "",
        "familia": lambda i: i.familia or "", "excel_row": lambda i: i.excel_row,
    }[orden]
    items.sort(key=key_fn)
    if q and q_campo == "auto":
        # Estable: dentro de cada grupo se conserva el orden de arriba. Primero la
        # coincidencia exacta de Modelo o SKU, luego las que empiezan igual, luego el resto.
        buscado = q.strip().upper()

        def relevancia(i: ProductListItem) -> int:
            m, k = (i.modelo or "").upper(), str(i.sku or "").upper()
            return 0 if buscado in (m, k) else 1 if m.startswith(buscado) or k.startswith(buscado) else 2

        items.sort(key=relevancia)

    total_items = len(items)
    page = max(1, page)
    page_size = max(1, min(page_size, 500))
    total_pages = max(1, (total_items + page_size - 1) // page_size)
    start = (page - 1) * page_size
    page_items = items[start:start + page_size]

    return PagedProductList(items=page_items, page=page, page_size=page_size, total_items=total_items, total_pages=total_pages)


def opciones_filtro(settings: Settings) -> FacetOptions:
    cache = get_bd_productos_cache(settings)
    marcas: set[str] = set()
    familias: set[str] = set()
    subfamilias: set[str] = set()
    lineas: set[str] = set()

    for item in _all_items(cache):
        if not is_blank(item.marca):
            marcas.add(item.marca.strip())
        if not is_blank(item.familia):
            familias.add(item.familia.strip())
        if not is_blank(item.subfamilia):
            subfamilias.add(item.subfamilia.strip())
        if not is_blank(item.l_negocio):
            lineas.add(item.l_negocio.strip())

    return FacetOptions(
        marcas=sorted(marcas), familias=sorted(familias), subfamilias=sorted(subfamilias), lineas_negocio=sorted(lineas),
    )
