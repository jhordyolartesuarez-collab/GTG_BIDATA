"""Indicadores agregados de solo lectura, calculados dinámicamente sobre TODOS
los productos cargados en caché -- nunca rangos fijos como los que tiene el
Excel en COMPLETITUD/RESUMEN_DASH (ver docs/AUDITORIA_EXCEL.md sección 14,
hallazgo #3: `$D$2:$D$7542` deja fuera hasta 38 filas reales).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, ExcelReadError
from app.core.logging import get_logger
from app.models.dashboard import (
    CampoValorDetalle,
    CampoValorIncidencia,
    DashboardComplete,
    DashboardMetadata,
    DashboardSummary,
    GroupBreakdown,
    GroupPending,
    PendingByGroup,
    PendingFilterDef,
    ProductoConErroresCampoValor,
)
from app.models.preview import AvancePreview, FtWebPreview
from app.models.product import Product
from app.services import pending_flags
from app.services.avance_service import calcular_avance_propuesto
from app.services import excel_reader
from app.services.excel_reader import get_bd_productos_cache
from app.services.ft_web_service import calcular_ft_web_propuesto
from app.services.excel_reader import BDProductosCache
from app.services.product_service import row_to_product
from app.services.vigente_service import ZKCache, VigenteResult, consultar_vigente, get_zk_cache

Evaluado = tuple[Product, AvancePreview, FtWebPreview, VigenteResult]

logger = get_logger()


#: Las dos cachés de origen ya resueltas. La del ZK puede ser None si la
#: fuente no está disponible; en ese caso `consultar_vigente` resuelve por su
#: cuenta y devuelve ERROR_FUENTE, igual que antes de esta optimización.
Fuentes = tuple["BDProductosCache", Optional["ZKCache"]]


def _resolver_fuentes(settings: Settings) -> Fuentes:
    """Resuelve AMBAS cachés de origen una sola vez por construcción.

    Cada `get_*_cache` cuesta dos accesos al sistema de archivos
    (`Path.resolve()` + `Path.stat()`). Resolverlas aquí y reutilizarlas es lo
    que baja el dashboard de 15.156 accesos a 4: dos por libro, una sola vez.
    """
    bd = get_bd_productos_cache(settings)
    try:
        zk = get_zk_cache(settings)
    except (ExcelFileNotFoundError, ExcelReadError):
        # No es fatal aquí: cada producto obtendrá ERROR_FUENTE, que es el
        # comportamiento previo. Quien necesite la huella del ZK volverá a
        # pedirla y recibirá la excepción entonces.
        zk = None
    return bd, zk


def _iter_evaluated_products(settings: Settings, fuentes: Optional[Fuentes] = None) -> Iterator[Evaluado]:
    bd_cache, zk_cache = fuentes if fuentes is not None else _resolver_fuentes(settings)
    for row in bd_cache.rows:
        product = row_to_product(row, bd_cache.column_map)
        avance = calcular_avance_propuesto(product)
        ft_web = calcular_ft_web_propuesto(product, avance.avance_propuesto)
        vigente = consultar_vigente(settings, product.modelo, cache=zk_cache)
        yield product, avance, ft_web, vigente


#: Se conserva el nombre porque lo importan pruebas existentes; la
#: implementación vive ahora en `pending_flags`, junto al resto de la
#: definición de las banderas, para no tener dos copias del mismo acceso.
_valor_caracteristica = pending_flags.valor_carac


def _build_breakdown(nombre: str, total: int, completos: int) -> GroupBreakdown:
    """Único sitio donde se calculan los porcentajes de un grupo, para que
    resumen y dashboard completo no puedan divergir. Grupo vacío -> 0.0, sin
    dividir entre cero. Completos + pendientes == total por construcción."""
    pendientes = total - completos
    return GroupBreakdown(
        nombre=nombre,
        total=total,
        completos=completos,
        pendientes=pendientes,
        porcentaje_completo=round(100 * completos / total, 2) if total else 0.0,
        porcentaje_pendiente=round(100 * pendientes / total, 2) if total else 0.0,
    )


_AGRUPAR_ATRIBUTOS = ("marca", "familia", "subfamilia", "l_negocio")


def _fingerprint(mtime: float, size: int) -> str:
    return hashlib.sha256(f"{mtime}:{size}".encode()).hexdigest()[:12]


def _a_producto_con_errores(product: Product, bloqueantes) -> ProductoConErroresCampoValor:
    """Único sitio donde se construye la entrada de detalle de un producto.

    `bloqueantes` viene siempre de `validation_service.validar_campo_valor`
    (a través de `avance.errores_bloqueantes`): no hay aquí ninguna segunda
    definición de qué es un error Campo/Valor.
    """
    return ProductoConErroresCampoValor(
        modelo=str(product.modelo) if product.modelo is not None else "",
        sku=str(product.sku) if product.sku is not None else "",
        excel_row=product.excel_row,
        descripcion=product.descripcion,
        marca=product.marca,
        familia=product.familia,
        l_negocio=product.l_negocio,
        cantidad_incidencias=len(bloqueantes),
        tipos=list(dict.fromkeys(i.codigo for i in bloqueantes)),
        incidencias=[
            CampoValorIncidencia(
                tipo=i.codigo, numero_pareja=i.numero_pareja,
                columna_campo=i.columna_campo, columna_valor=i.columna_valor, mensaje=i.mensaje,
            )
            for i in bloqueantes
        ],
    )


@dataclass
class ConjuntoDashboard:
    """Resumen+agrupaciones y detalle Campo/Valor como UNA sola unidad.

    Los dos salen de la MISMA pasada y de la misma firma de origen, se
    guardan juntos y se sustituyen juntos. Es lo que hace imposible el
    estado incoherente "resumen nuevo con detalle anterior" (o al revés):
    no hay dos objetos que publicar por separado, hay uno.

    `detalle` se guarda COMPLETO (todos los productos afectados con todas
    sus incidencias, sin filtrar ni limitar). El filtro por tipo y el límite
    se aplican al servir, sobre esta copia ya calculada.
    """
    completo: DashboardComplete
    detalle: CampoValorDetalle
    #: agrupación ("marca"/"familia"/"subfamilia"/"l_negocio") -> nombre del
    #: grupo -> id de bandera -> cuántos productos del grupo la tienen. Sale
    #: de la misma pasada; se sirve por `/api/dashboard/pendientes`.
    pendientes_por_grupo: dict[str, dict[str, dict[str, int]]] = field(default_factory=dict)

    def coherente(self) -> bool:
        """Invariantes que ligan resumen y detalle. Una caché que no las
        cumpla se descarta: es preferible reconstruir a servir dos mitades
        que no se corresponden."""
        s = self.completo.summary
        d = self.detalle
        if s.productos_con_errores_campo_valor != d.total_productos_afectados:
            return False
        if s.total_incidencias_campo_valor != d.total_incidencias:
            return False
        if len(d.productos) != d.total_productos_afectados:
            return False
        if sum(p.cantidad_incidencias for p in d.productos) != d.total_incidencias:
            return False
        # Un producto afectado aparece UNA sola vez.
        claves = [(p.modelo, p.sku, p.excel_row) for p in d.productos]
        if len(set(claves)) != len(claves):
            return False

        # Los grupos de una agrupación PARTICIONAN el catálogo (cada producto
        # cae en exactamente uno), así que la suma de una bandera sobre los
        # grupos tiene que dar el mismo número que la cifra global. Es la
        # garantía estructural de "el conteo de la tarjeta == el total del
        # listado al pulsarla", comprobada aquí y no solo por una prueba.
        for por_grupo in self.pendientes_por_grupo.values():
            sumas: dict[str, int] = {}
            for conteos in por_grupo.values():
                for bandera, n in conteos.items():
                    sumas[bandera] = sumas.get(bandera, 0) + n
            if sumas.get("con_errores", 0) != s.productos_con_errores_campo_valor:
                return False
            if sumas.get("completo", 0) != s.productos_completos:
                return False
            if sumas.get("aplicacion", 0) != s.pendientes_aplicacion:
                return False
        return True


def _calcular_conjunto_sin_cache(settings: Settings) -> ConjuntoDashboard:
    """Una sola pasada sobre los productos evaluados: antes, resumen +
    4 agrupaciones recorrían `_iter_evaluated_products` (con VLOOKUP de
    VIGENTE por producto) 5 veces de forma independiente -- ~3.7s cada una,
    ~18s en total, causa real de la lentitud observada vía Tailscale Funnel
    (ver docs/DASHBOARD_REMOTE_OPTIMIZATION.md). Aquí se recorre una vez.

    Desde 2026-08-19 esa misma pasada construye también el detalle
    Campo/Valor: antes `detalle_campo_valor` volvía a recorrer los 7.577
    productos por su cuenta y sin caché ninguna, lo que costaba ~120 s
    contra el origen productivo cada vez que alguien abría el desglose.
    """
    t0 = time.perf_counter()

    # Las dos cachés se resuelven UNA vez para toda la construcción: el
    # recorrido y las huellas de más abajo reutilizan estas mismas.
    fuentes = _resolver_fuentes(settings)

    total = 0
    completos = 0
    ft_web_actual_si = ft_web_actual_no = 0
    ft_web_prop_si = ft_web_prop_no = 0
    vigente_n = descontinuado_n = no_determinado_n = 0
    con_errores = 0
    total_incidencias = 0
    pendientes: dict[str, int] = defaultdict(int)
    grupos: dict[str, dict[str, dict[str, int]]] = {
        attr: defaultdict(lambda: {"total": 0, "completos": 0}) for attr in _AGRUPAR_ATRIBUTOS
    }
    # Pendientes DETALLADOS por grupo (sección 10 del encargo de 2026-08-25).
    # Se acumulan en esta misma pasada, así que no cuestan un recorrido extra;
    # no viajan en `/complete` (serían ~410 KB por los 687 grupos de
    # subfamilia, y esa respuesta es justo la que se optimizó en 2026-08-06)
    # sino en `/api/dashboard/pendientes`, que los sirve ya calculados.
    banderas_por_grupo: dict[str, dict[str, dict[str, int]]] = {
        attr: defaultdict(lambda: defaultdict(int)) for attr in _AGRUPAR_ATRIBUTOS
    }
    # Detalle Campo/Valor, construido en esta misma pasada.
    detalle_productos: list[ProductoConErroresCampoValor] = []
    por_tipo: dict[str, int] = defaultdict(int)

    for product, avance, ft_web, vigente in _iter_evaluated_products(settings, fuentes):
        total += 1
        bloqueantes = avance.errores_bloqueantes
        tiene_errores = bool(bloqueantes)
        if tiene_errores:
            con_errores += 1
            total_incidencias += len(bloqueantes)
            for incidencia in bloqueantes:
                por_tipo[incidencia.codigo] += 1
            detalle_productos.append(_a_producto_con_errores(product, bloqueantes))
        else:
            completos += 1

        actual_ft = (product.ft_web_actual or "").strip().upper()
        if actual_ft == "SI":
            ft_web_actual_si += 1
        elif actual_ft == "NO":
            ft_web_actual_no += 1
        if ft_web.ft_web_propuesto == "SI":
            ft_web_prop_si += 1
        elif ft_web.ft_web_propuesto == "NO":
            ft_web_prop_no += 1

        if vigente.estado == "VIGENTE":
            vigente_n += 1
        elif vigente.estado == "DESCONTINUADO":
            descontinuado_n += 1
        else:
            no_determinado_n += 1

        # Las siete cifras de "Pendientes por sección" salían de siete `if`
        # escritos aquí. Ahora salen del MISMO catálogo que filtra el listado
        # (`pending_flags`), que es lo que garantiza que el número de una
        # tarjeta y el total al pulsarla no puedan divergir: no hay dos
        # definiciones que mantener sincronizadas, hay una.
        banderas = pending_flags.evaluar(product, avance)
        for bandera in banderas:
            pendientes[bandera] += 1

        for attr in _AGRUPAR_ATRIBUTOS:
            nombre = getattr(product, attr) or "(sin especificar)"
            g = grupos[attr][nombre]
            g["total"] += 1
            if not tiene_errores:
                g["completos"] += 1
            del_grupo = banderas_por_grupo[attr][nombre]
            for bandera in banderas:
                del_grupo[bandera] += 1

    summary = DashboardSummary(
        total_productos=total,
        productos_completos=completos,
        productos_pendientes=total - completos,
        ft_web_actual_si=ft_web_actual_si,
        ft_web_actual_no=ft_web_actual_no,
        ft_web_propuesto_si=ft_web_prop_si,
        ft_web_propuesto_no=ft_web_prop_no,
        vigente=vigente_n,
        descontinuado=descontinuado_n,
        vigente_no_determinado=no_determinado_n,
        productos_con_errores_campo_valor=con_errores,
        total_incidencias_campo_valor=total_incidencias,
        pendientes_aplicacion=pendientes["aplicacion"],
        pendientes_recomendaciones=pendientes["recomendaciones"],
        pendientes_observaciones=pendientes["observaciones"],
        pendientes_accesorios=pendientes["accesorios"],
        pendientes_medidas=pendientes["medidas"],
        pendientes_peso=pendientes["peso"],
        pendientes_empaque=pendientes["empaque"],
        # Orden estable del catálogo, y todas las banderas presentes aunque
        # valgan 0: una bandera ausente y una bandera en cero no significan lo
        # mismo para quien lee la respuesta.
        pendientes={bandera: pendientes[bandera] for bandera in pending_flags.IDS_ORDENADOS},
    )

    def _to_breakdowns(attr: str) -> list[GroupBreakdown]:
        return [
            _build_breakdown(nombre, g["total"], g["completos"])
            for nombre, g in sorted(grupos[attr].items(), key=lambda kv: -kv[1]["total"])
        ]

    # Huellas: se reutilizan las cachés ya resueltas arriba en vez de volver a
    # pedirlas. Si el ZK no estaba disponible, se pide ahora para que el fallo
    # aflore aquí igual que antes de esta optimización.
    bd_cache, zk_cache = fuentes
    if zk_cache is None:
        zk_cache = get_zk_cache(settings)
    calc_ms = (time.perf_counter() - t0) * 1000

    completo = DashboardComplete(
        summary=summary,
        por_marca=_to_breakdowns("marca"),
        por_familia=_to_breakdowns("familia"),
        por_subfamilia=_to_breakdowns("subfamilia"),
        por_linea_negocio=_to_breakdowns("l_negocio"),
        metadata=DashboardMetadata(
            generated_at=datetime.now(timezone.utc).isoformat(),
            calc_ms=round(calc_ms, 1),
            cached=False,
            xlsm_fingerprint=_fingerprint(bd_cache.mtime, bd_cache.size),
            zk_fingerprint=_fingerprint(zk_cache.mtime, zk_cache.size),
        ),
    )
    detalle = CampoValorDetalle(
        total_productos_afectados=con_errores,
        total_incidencias=total_incidencias,
        por_tipo=dict(sorted(por_tipo.items(), key=lambda kv: -kv[1])),
        productos=detalle_productos,
        tipo_filtrado=None,
    )
    return ConjuntoDashboard(
        completo=completo,
        detalle=detalle,
        # A `dict` normales: un `defaultdict` que se sigue expandiendo al
        # LEERLO es una trampa en una estructura cacheada y compartida.
        pendientes_por_grupo={
            attr: {nombre: dict(conteos) for nombre, conteos in por_nombre.items()}
            for attr, por_nombre in banderas_por_grupo.items()
        },
    )


_complete_cache_by_path: dict[str, tuple[ConjuntoDashboard, tuple[str, str]]] = {}
_complete_cache_lock = threading.Lock()

# Recálculos en segundo plano en curso, por ruta. Evita que N peticiones
# concurrentes con la caché vencida lancen N reconstrucciones del mismo
# dashboard -- mismo problema que el "double-checked locking" ya resuelve
# para la caché en memoria, aquí aplicado a la revalidación asíncrona.
_refreshing: set[str] = set()
_refresh_lock = threading.Lock()


def _path_key(settings: Settings) -> str:
    return f"{settings.EXCEL_PATH.resolve()}|{settings.ZK_PATH.resolve()}"


# --------------------------------------------------------------------------
# Caché PERSISTENTE (fase 2026-08-13)
#
# La caché en memoria se pierde en cada arranque del backend, y reconstruirla
# cuesta el camino completo en frío: 4,6 s de parseo del XLSM + 1,8 s de ZK +
# 4,1 s de agregación (medido sobre los 7.577 productos productivos). Hasta
# ahora el usuario esperaba esos ~11 s mirando una pantalla vacía cada vez
# que se reiniciaba el servicio.
#
# Se persiste el último dashboard válido en disco y se sirve de inmediato al
# arrancar, marcándolo `stale` si la huella del origen ya no coincide,
# mientras un hilo recalcula por detrás. El Excel sigue siendo la fuente
# autoritativa: esta caché NUNCA decide nada, solo evita esperar.
# --------------------------------------------------------------------------

#: 4 (2026-08-19): el archivo pasa a contener también el detalle Campo/Valor,
#: para que resumen y detalle se publiquen como una sola unidad coherente.
#: 5 (2026-08-25): incorpora los pendientes detallados por grupo. Subirla
#: invalida los archivos de versiones anteriores -- que es lo correcto: una
#: caché v4 no tiene esos conteos y servirlos vacíos sería mentir.
#: Subirla invalida los archivos de versiones anteriores.
_CACHE_VERSION = 5


def _cache_file(settings: Settings) -> Path:
    """Un archivo por ruta de origen. El nombre lleva un hash de la ruta, no
    la ruta en claro: el directorio de datos no debe filtrar dónde vive el
    Excel de producción."""
    clave = hashlib.sha256(_path_key(settings).encode("utf-8")).hexdigest()[:16]
    return settings.DATA_DIR / f"dashboard_cache_{clave}.json"


def _persist_cache(settings: Settings, conjunto: ConjuntoDashboard, content_key: tuple[str, str]) -> None:
    """Escritura ATÓMICA: se escribe un temporal en el mismo directorio y se
    renombra con `os.replace()`. Así un fallo a media escritura nunca deja un
    archivo truncado ocupando el lugar del último caché válido -- el rename
    es atómico dentro del mismo volumen, o no ocurre.

    Resumen y detalle viajan en el MISMO archivo y en el mismo rename: no
    existe ningún instante en el que el disco tenga uno nuevo y el otro
    anterior. Un fallo antes del rename deja intacta la generación previa.
    """
    destino = _cache_file(settings)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": _CACHE_VERSION,
            "content_key": list(content_key),
            "persisted_at": datetime.now(timezone.utc).isoformat(),
            "dashboard": conjunto.completo.model_dump(mode="json"),
            "detalle": conjunto.detalle.model_dump(mode="json"),
            "pendientes_por_grupo": conjunto.pendientes_por_grupo,
        }
        tmp = destino.with_name(destino.name + f".tmp_{os.getpid()}")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, destino)
    except OSError as exc:
        # Nunca es fatal: la caché persistente es una optimización, no una
        # fuente de datos. Se registra sin exponer la ruta completa.
        logger.warning("No se pudo persistir la caché del dashboard: %s", exc.__class__.__name__)


def _load_persisted(settings: Settings) -> Optional[tuple[ConjuntoDashboard, tuple[str, str]]]:
    """Devuelve (conjunto, content_key) o None. Se descarta -- en silencio y
    sin propagar excepción al usuario -- una caché inexistente, truncada,
    con JSON inválido, de otra versión, sin detalle, con firma mal formada o
    INCOHERENTE entre resumen y detalle. Nunca sustituye a datos válidos:
    quien la pide conserva lo que ya tuviera y se reconstruye."""
    origen = _cache_file(settings)
    try:
        payload = json.loads(origen.read_text(encoding="utf-8"))
        if payload.get("version") != _CACHE_VERSION:
            return None
        content_key = tuple(payload["content_key"])
        if len(content_key) != 2 or not all(isinstance(x, str) for x in content_key):
            return None
        conjunto = ConjuntoDashboard(
            completo=DashboardComplete.model_validate(payload["dashboard"]),
            detalle=CampoValorDetalle.model_validate(payload["detalle"]),
            pendientes_por_grupo=payload["pendientes_por_grupo"],
        )
        if not conjunto.coherente():
            logger.warning("Caché persistente del dashboard descartada (resumen y detalle incoherentes)")
            return None
        return conjunto, content_key  # type: ignore[return-value]
    except (OSError, ValueError, KeyError, TypeError, ValidationError) as exc:
        logger.warning("Caché persistente del dashboard descartada (%s)", exc.__class__.__name__)
        return None


def calcular_completo(settings: Settings, force_reload: bool = False) -> DashboardComplete:
    """Envuelve `_calcular_completo_sin_cache` con una caché en memoria de
    proceso, invalidada por RUTA (EXCEL_PATH+ZK_PATH normalizados) y, dentro
    de esa ruta, por huella de contenido (mtime+tamaño) -- mismo patrón de
    "double-checked locking" que `excel_reader.get_bd_productos_cache` /
    `vigente_service.get_zk_cache` (Etapa 6). Evita recalcular el dashboard
    completo en cada refetch de TanStack Query o doble-render de
    React.StrictMode mientras la fuente no haya cambiado.

    Corrección (fase de endurecimiento SMB, 2026-08-06): antes la clave de
    esta caché era SOLO la huella de contenido `(mtime, tamaño)`, sin la
    ruta -- dos archivos DISTINTOS en rutas distintas pueden compartir
    exactamente esa huella si uno se copió del otro con `shutil.copy2`
    (preserva mtime), como ocurre al preparar una copia de prueba o una
    incorporación a producción; sin la ruta en la clave, esta caché podía
    devolver silenciosamente el dashboard de la ruta ANTERIOR. Mismo defecto
    de fondo que `excel_reader` ya corrigió en esta misma fase -- aquí la
    ruta se agrega como primer nivel de clave y la huella de contenido
    sigue decidiendo si esa entrada de ruta sigue vigente."""
    conjunto, flags = _conjunto_y_flags(settings, force_reload=force_reload, swr=False)
    return _completo_con_flags(conjunto, flags)


#: Flags de `DashboardMetadata` que decide el resolutor, no el cálculo.
Flags = dict[str, bool]


def _completo_con_flags(conjunto: ConjuntoDashboard, flags: Flags) -> DashboardComplete:
    """Copia SOLO el resumen+agrupaciones y le aplica los metadatos.

    Se copia únicamente esta mitad, no el conjunto entero: el detalle no viaja
    en esta respuesta y copiarlo aquí sería trabajo puro por petición.
    """
    completo = conjunto.completo.model_copy(deep=True)
    for nombre, valor in flags.items():
        setattr(completo.metadata, nombre, valor)
    return completo


def _conjunto_y_flags(
    settings: Settings, force_reload: bool = False, swr: bool = True,
) -> tuple[ConjuntoDashboard, Flags]:
    """Resuelve el conjunto vigente y devuelve la instancia **cacheada** junto
    con los metadatos que le corresponden.

    Devuelve la instancia guardada, SIN copiar: quien la reciba solo debe
    leerla. Copiar aquí obligaría a duplicar en cada petición también la mitad
    que el llamador no va a usar -- y el resumen lleva 687 grupos de
    subfamilia, así que esa copia costaba cientos de milisegundos en el camino
    del detalle. Cada punto de entrada copia lo suyo y nada más.

    Con `swr=False` no se sirve nada desactualizado: se calcula si hace falta.
    """
    global _complete_cache_by_path

    path_key = _path_key(settings)
    content_key = _content_key(settings)

    if not force_reload:
        existing = _complete_cache_by_path.get(path_key)
        if existing is not None and existing[1] == content_key:
            return existing[0], {"cached": True}

    if swr and not force_reload:
        anterior = _complete_cache_by_path.get(path_key)
        persistido = False
        if anterior is None:
            cargado = _load_persisted(settings)
            if cargado is not None:
                anterior = cargado
                persistido = True
                # Se instala en memoria aunque esté desactualizada: es el
                # "último dato válido" del que hablan los requisitos, y evita
                # releer el disco en cada petición mientras se revalida.
                with _complete_cache_lock:
                    _complete_cache_by_path.setdefault(path_key, cargado)
        if anterior is not None:
            solicitar_refresco(settings)
            return anterior[0], {
                "cached": True,
                "stale": anterior[1] != content_key,
                "actualizando": esta_refrescando(settings),
                "persistido": persistido,
            }

    with _complete_cache_lock:
        existing = _complete_cache_by_path.get(path_key)
        if not force_reload and existing is not None and existing[1] == content_key:
            return existing[0], {"cached": True}

        resultado = _calcular_conjunto_sin_cache(settings)
        _complete_cache_by_path[path_key] = (resultado, content_key)

    _persist_cache(settings, resultado, content_key)
    return resultado, {"cached": False}


def _content_key(settings: Settings) -> tuple[str, str]:
    """Firma del origen a partir de `os.stat` (mtime + tamaño), SIN abrir ni
    parsear los libros.

    Esto es lo que hace utilizable la caché persistente. La primera versión
    de esta función derivaba la firma de `get_bd_productos_cache()` /
    `get_zk_cache()`, lo que obligaba a parsear el XLSM (4,6 s) y el ZK
    (1,8 s) ANTES de poder decidir si bastaba con servir la caché de disco --
    es decir, se pagaba el coste completo justo en el camino que existía para
    evitarlo (medido: 6,3 s en el arranque en frío en vez de milisegundos).
    La huella siempre fue solo mtime+tamaño; leer el contenido nunca hizo
    falta para calcularla.
    """
    bd_mtime, bd_size = excel_reader._file_signature(settings.EXCEL_PATH)
    zk_mtime, zk_size = vigente_service_file_signature(settings.ZK_PATH)
    return (_fingerprint(bd_mtime, bd_size), _fingerprint(zk_mtime, zk_size))


def vigente_service_file_signature(path: Path) -> tuple[float, int]:
    """Firma del ZK. `vigente_service` no expone una función equivalente a
    `excel_reader._file_signature`, y añadirla allí solo para esto sería
    tocar un módulo que no lo necesita: `os.stat` es la misma operación."""
    st = path.stat()
    return st.st_mtime, st.st_size


def _refrescar_en_segundo_plano(settings: Settings, path_key: str) -> None:
    """Recalcula y actualiza memoria + disco sin bloquear a nadie.

    Si falla (ZK inaccesible, red caída a mitad), NO toca la caché existente:
    se conserva el último dashboard válido y se registra el error. Esto es
    justo lo que exige "si la reconstrucción falla, conservar el último caché
    válido e informar"."""
    try:
        t0 = time.perf_counter()
        content_key = _content_key(settings)
        resultado = _calcular_conjunto_sin_cache(settings)
        # Publicación en UNA asignación: resumen y detalle nuevos entran a la
        # vez. Un lector concurrente ve la generación anterior completa o la
        # nueva completa, nunca una mezcla.
        with _complete_cache_lock:
            _complete_cache_by_path[path_key] = (resultado, content_key)
        _persist_cache(settings, resultado, content_key)
        logger.info("Dashboard revalidado en segundo plano en %.0f ms", (time.perf_counter() - t0) * 1000)
    except Exception as exc:  # noqa: BLE001 -- un hilo de fondo nunca debe morir en silencio
        logger.warning(
            "Falló la revalidación en segundo plano del dashboard (%s); se conserva el último dato válido",
            exc.__class__.__name__,
        )
    finally:
        with _refresh_lock:
            _refreshing.discard(path_key)


def solicitar_refresco(settings: Settings) -> bool:
    """Lanza la revalidación en segundo plano si no hay ya una en curso.
    Devuelve True si esta llamada la lanzó.

    Se invoca (a) cuando se sirve un dashboard `stale` y (b) justo después de
    un guardado real, para que los datos nuevos estén listos antes incluso de
    que el usuario vuelva al dashboard."""
    path_key = _path_key(settings)
    with _refresh_lock:
        if path_key in _refreshing:
            return False
        _refreshing.add(path_key)

    hilo = threading.Thread(
        target=_refrescar_en_segundo_plano, args=(settings, path_key),
        name="dashboard-revalidacion", daemon=True,
    )
    hilo.start()
    return True


def esta_refrescando(settings: Settings) -> bool:
    with _refresh_lock:
        return _path_key(settings) in _refreshing


def calcular_completo_swr(settings: Settings, force_reload: bool = False) -> DashboardComplete:
    """Punto de entrada del endpoint: NUNCA deja al usuario esperando el
    recálculo completo si existe un dashboard válido anterior.

    Orden de preferencia:
      1. Caché en memoria vigente -> se devuelve tal cual.
      2. Caché en memoria o en disco de una versión ANTERIOR del origen -> se
         devuelve marcada `stale` + `actualizando`, y se lanza el recálculo en
         segundo plano. El usuario ve datos coherentes al instante y el aviso
         "Actualizando datos…".
      3. No hay nada válido (primer arranque de verdad) -> se calcula de forma
         síncrona, porque una pantalla vacía es peor que una espera.

    `force_reload=True` (botón Reintentar) salta al cálculo síncrono: el
    usuario pidió explícitamente el dato fresco y espera a que llegue.
    """
    conjunto, flags = _conjunto_y_flags(settings, force_reload=force_reload, swr=True)
    return _completo_con_flags(conjunto, flags)


#: Nombre público de la agrupación -> atributo interno del producto. La
#: interfaz nunca envía "l_negocio" en crudo ni necesita conocerlo.
AGRUPACIONES: dict[str, str] = {
    "marca": "marca", "familia": "familia", "subfamilia": "subfamilia", "linea": "l_negocio",
}


def catalogo_filtros() -> list[PendingFilterDef]:
    """El catálogo tal cual lo define `pending_flags`. No se reordena ni se
    reescribe aquí: este servicio solo lo expone."""
    return [
        PendingFilterDef(
            id=f.id, etiqueta=f.etiqueta, tooltip=f.tooltip, severidad=f.severidad, grupo=f.grupo,
            alias_de=pending_flags.ALIAS.get(f.id), campo_editor=f.campo_editor,
        )
        for f in pending_flags.CATALOGO
    ]


def pendientes_por_agrupacion(settings: Settings, agrupacion: str) -> PendingByGroup:
    """Todos los pendientes de la sección 8, agrupados por marca / familia /
    subfamilia / línea de negocio.

    Sale de la MISMA pasada canónica cacheada que el resumen: aquí no se abre
    ningún Excel ni se recorre ningún producto. Por eso los conteos no pueden
    diferir de los del dashboard -- son literalmente los mismos números, no una
    segunda agregación equivalente.

    Se sirve aparte de `/complete` y no dentro porque los 687 grupos de
    subfamilia por 20 contadores añadirían ~410 KB a la respuesta que la fase
    de 2026-08-06 optimizó para el acceso remoto; quien no abre esta vista no
    paga su peso.
    """
    atributo = AGRUPACIONES[agrupacion]
    conjunto, flags = _conjunto_y_flags(settings, swr=True)

    por_nombre = conjunto.pendientes_por_grupo.get(atributo, {})
    totales = {
        b.nombre: b.total
        for b in getattr(conjunto.completo, f"por_{'linea_negocio' if atributo == 'l_negocio' else atributo}")
    }

    grupos = [
        GroupPending(nombre=nombre, total=totales.get(nombre, 0), pendientes=dict(conteos))
        for nombre, conteos in por_nombre.items()
    ]
    # Mismo orden que las agrupaciones de `/complete`: descendente por total.
    grupos.sort(key=lambda g: (-g.total, g.nombre))

    metadata = conjunto.completo.metadata.model_copy(deep=True)
    for nombre, valor in flags.items():
        setattr(metadata, nombre, valor)
    return PendingByGroup(agrupacion=agrupacion, grupos=grupos, metadata=metadata)


def detalle_campo_valor(
    settings: Settings, *, tipo: Optional[str] = None, limite: int = 500,
) -> CampoValorDetalle:
    """Desglose del indicador "Errores Campo/Valor" (fase 2026-08-13).

    La tarjeta del dashboard cuenta PRODUCTOS ÚNICOS; aquí se listan sus
    incidencias una por una. Un producto con cinco incidencias aparece UNA
    vez en `productos` y suma 5 a `total_incidencias`: los dos números son
    distintos a propósito y nunca deben mezclarse.

    `tipo` filtra por código normalizado; el producto se incluye si tiene al
    menos una incidencia de ese tipo, y solo se listan las de ese tipo.

    Desde 2026-08-19 se sirve de la caché: el detalle sale de la misma pasada
    canónica que el resumen, así que aquí NO se abre ningún Excel ni se
    recorren de nuevo los productos. Antes esta función hacía su propio
    recorrido completo y sin caché -- ~120 s contra el origen productivo cada
    vez que alguien abría el desglose.

    Los totales (`total_productos_afectados`, `total_incidencias`, `por_tipo`)
    son SIEMPRE los globales, no los del subconjunto filtrado: el filtro
    afecta a qué productos se listan, nunca a las cifras del indicador.
    """
    conjunto, _flags = _conjunto_y_flags(settings, swr=True)
    completo = conjunto.detalle  # instancia cacheada: aquí solo se LEE

    productos: list[ProductoConErroresCampoValor] = []
    for producto in completo.productos:
        if len(productos) >= limite:
            break
        mostrar = [i for i in producto.incidencias if tipo is None or i.tipo == tipo]
        if not mostrar:
            continue
        # `cantidad_incidencias` y `tipos` se conservan del producto entero:
        # el detalle nunca oculta que un producto tiene más problemas de los
        # que la selección actual muestra. `model_copy` crea una instancia
        # nueva, así que nada de lo devuelto comparte estado con la caché.
        productos.append(producto.model_copy(update={"incidencias": list(mostrar)}, deep=True))

    return CampoValorDetalle(
        total_productos_afectados=completo.total_productos_afectados,
        total_incidencias=completo.total_incidencias,
        por_tipo=dict(completo.por_tipo),
        productos=productos,
        tipo_filtrado=tipo,
    )


# --------------------------------------------------------------------------
# Endpoints legacy (/summary, /by-brand, /by-family, /by-subfamily,
# /by-business-line) -- fase 2026-08-20
#
# Estas cinco funciones tenían su PROPIO cálculo: `calcular_resumen` repetía
# el bucle completo del resumen y `_agrupar_por` repetía la agregación, cada
# una recorriendo `_iter_evaluated_products` por su cuenta, sin caché, con su
# VLOOKUP de VIGENTE por producto y sus 15.156 accesos al sistema de archivos
# (~3,7 s cada una en local, mucho peor contra el origen productivo). Eran una
# segunda definición de las mismas métricas: dos sitios donde arreglar un
# defecto y dos sitios desde donde divergir.
#
# Ahora se derivan del MISMO resultado canónico cacheado que sirve
# `/complete`, por el mismo resolutor (`_conjunto_y_flags`). Con la caché
# vigente no se abre ningún Excel, no se recorre ningún producto y no se
# vuelve a llamar a `validar_campo_valor`: solo se lee lo ya calculado. La
# equivalencia con `/complete` deja de ser algo que haya que mantener y pasa a
# ser estructural -- salen del mismo objeto.
#
# Los contratos HTTP no cambian: mismos códigos, misma estructura, mismos
# campos, mismo orden (descendente por total, de la pasada canónica), mismos
# porcentajes y mismo trato de grupos vacíos, porque `_build_breakdown` ya era
# el único sitio donde se calculaban.
#
# Las rutas siguen publicadas y marcadas `deprecated=True` en FastAPI. Ningún
# consumidor real las usa hoy: la interfaz llama solo a `/complete` y
# `/campo-valor-detalle` (`frontend/src/features/dashboard/DashboardPage.tsx`);
# los envoltorios `resumen`/`porMarca`/`porFamilia`/`porSubfamilia`/
# `porLineaNegocio` de `frontend/src/api/dashboard.ts` solo aparecen en los
# mocks de `LoginFlow.test.tsx`. Se conservan por compatibilidad.
# --------------------------------------------------------------------------

def _canonico(settings: Settings) -> DashboardComplete:
    """Resumen+agrupaciones vigentes, del mismo resolutor que `/complete`.

    Devuelve la instancia CACHEADA: quien la reciba solo debe leerla. Las
    funciones de abajo copian la lista que les toca (barata) y nada más.
    """
    conjunto, _flags = _conjunto_y_flags(settings, swr=True)
    return conjunto.completo


def calcular_resumen(settings: Settings) -> DashboardSummary:
    """Resumen del resultado canónico. Ver nota de la sección."""
    return _canonico(settings).summary


def resumen_por_marca(settings: Settings) -> list[GroupBreakdown]:
    return list(_canonico(settings).por_marca)


def resumen_por_familia(settings: Settings) -> list[GroupBreakdown]:
    return list(_canonico(settings).por_familia)


def resumen_por_subfamilia(settings: Settings) -> list[GroupBreakdown]:
    """Subfamilias: 687 grupos, el mayor de los cuatro.

    Hoy se derivan del canónico como los demás porque `por_subfamilia` ya
    viaja en él. Cuando salga de `/complete` para aligerar la respuesta
    principal, esta función es el único punto que hay que cambiar a un
    cálculo perezoso con su propia caché -- la ruta no se entera.
    """
    return list(_canonico(settings).por_subfamilia)


def resumen_por_linea_negocio(settings: Settings) -> list[GroupBreakdown]:
    return list(_canonico(settings).por_linea_negocio)


def invalidate_cache(settings: Optional[Settings] = None) -> None:
    """Sin argumento: limpia TODAS las entradas (uso en pruebas/aislamiento).
    Con `settings`: invalida únicamente la entrada de esa ruta."""
    global _complete_cache_by_path
    with _complete_cache_lock:
        if settings is None:
            _complete_cache_by_path = {}
        else:
            _complete_cache_by_path.pop(_path_key(settings), None)
