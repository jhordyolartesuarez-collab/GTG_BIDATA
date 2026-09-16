"""ACTUALIZAR DATA: compara BD_PRODUCTOS contra ZK y clasifica las diferencias.

Automatiza el procedimiento manual de pegar Modelos en ZK!CONSULTA y copiar de
vuelta los nueve campos resueltos. La lógica de CONSULTA se reproduce en
`zk_consulta_service` (verificada contra los valores cacheados reales).

NO existe un segundo pipeline de escritura. Este módulo solo produce (a) el
análisis de solo lectura y (b) las `filas` que alimentan el pipeline EDIT ya
existente: `audit_service.preview_edit` -> `preview_service.create_preview` ->
`safe_save_service.execute`. Todo el guardado seguro (integridad, lock,
respaldo, temporal, escritor XML quirúrgico, verificación, reemplazo atómico,
historial, rollback, reconciliación) se hereda sin duplicar una sola línea.

Decisiones de negocio confirmadas por el usuario el 2026-08-07, tras la
auditoría de fuentes (`docs/ACTUALIZAR_DATA_AUDITORIA_FUENTES.md`):

  1. Comparación TEXTUAL ESTRICTA. `187` (número en BD_PRODUCTOS) y `'0187'`
     (texto en ZK) son DISTINTOS: ZK es la autoridad de formato, y el cero
     inicial se recupera. Afecta a CODIGO FAMILIA, CODIGO SUB-FAMILIA y ORDEN.
  2. ORDEN cuando ZK está vacío se escribe como el ESPACIO literal `" "`, fiel a
     la fórmula de CONSULTA (`IF(...="", " ", ...)`). 230 filas de BD_PRODUCTOS
     ya lo contienen.
  3. Un vacío de ZK NUNCA borra un valor existente: se clasifica
     DATOS_ZK_INCOMPLETOS, se muestra el valor actual y no se preselecciona.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.models.actualizar_data import (
    AnalisisResponse,
    AnalisisResumen,
    CampoComparado,
    FuenteEstado,
    ProductoComparado,
    SoloEnZkItem,
)
from app.services import integrity_service, update_data_fields, vigente_service, zk_consulta_service
from app.services.excel_reader import BDProductosCache, get_bd_productos_cache
from app.services.zk_consulta_service import (
    AUTHORIZED_FIELDS,
    CONSULTA_FIELD_SOURCES,
    TOTAL_ZK_DESCRIPCION_HEADER as _TOTAL_ZK_DESCRIPCION_HEADER,
    TOTAL_ZK_SKU_HEADER as _TOTAL_ZK_SKU_HEADER,
    ZKConsultaCache,
)
from app.utils.column_mapping import ColumnMap
from app.utils.editable_columns import build_logical_to_header
from app.utils.normalization import normalize_modelo

#: Se versiona para que un preview creado con una regla de comparación distinta
#: nunca se aplique con otra. Cambiar cualquier decisión de negocio de arriba
#: OBLIGA a subir esta versión.
ALGORITHM_VERSION = "ACTUALIZAR_DATA/1.0.0-textual-estricta"


class ActualizarDataError(DomainError):
    """Error de dominio de ACTUALIZAR DATA. Mensaje siempre en español.

    Hereda de `DomainError` para que `app/main.py` lo traduzca a una respuesta
    400 con el envoltorio estándar `success/data/errors`, en vez de propagarse
    como un 500 con traceback.
    """

    codigo = "ACTUALIZAR_DATA_INVALIDO"
    status_code = 400


def ensure_only_authorized_fields(campos) -> None:
    """Sección 10: solo los nueve campos de CONSULTA son modificables.

    Se comprueba en cada frontera (selección del usuario y construcción de
    filas), no una sola vez, porque es la única barrera que impide que esta
    función toque Modelo, Nº ORDEN, AVANCE, VIGENTE, FT.WEB, Campo/Valor o
    Carac/Valor.
    """
    no_autorizados = sorted(set(campos) - AUTHORIZED_FIELDS)
    if no_autorizados:
        raise ActualizarDataError(
            "ACTUALIZAR DATA no puede modificar estas columnas: "
            f"{', '.join(no_autorizados)}. Solo se permiten: {', '.join(sorted(AUTHORIZED_FIELDS))}."
        )


def _text(value: Any) -> Optional[str]:
    """Texto de una celda de BD_PRODUCTOS preservando su forma visible.

    Un entero se muestra sin decimales (241208.0 -> '241208'), igual que Excel.
    NO se recorta el interior ni se rellenan ceros: la comparación es textual
    estricta por decisión del usuario, así que `187` != `'0187'` a propósito.
    """
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    text = str(value)
    return text if text != "" else None


def _blank(value: Optional[str]) -> bool:
    return value is None or value.strip() == ""


@dataclass
class Analisis:
    """Resultado completo, cacheado en memoria de proceso para paginar sin
    recalcular. Nunca se persiste: el objeto persistente es el preview
    inmutable, creado más tarde y solo con lo que el usuario seleccione."""
    analisis_id: str
    generado_en: str
    usuario: Optional[str]
    excel_fingerprint: str
    zk_fingerprint: str
    excel: FuenteEstado
    zk: FuenteEstado
    resumen: AnalisisResumen
    productos: list[ProductoComparado]
    #: clave normalizada -> posición en `productos` (para resolver la selección)
    indice: dict[str, int]
    #: Presentes en TOTAL_ZK y ausentes de BD_PRODUCTOS -- solo lectura, sin
    #: candidatas de plan (no hay fila que actualizar). Sección "Solo en ZK".
    solo_en_zk: list[SoloEnZkItem] = field(default_factory=list)
    #: clave normalizada -> fila completa actual de BD_PRODUCTOS por nombre lógico
    filas_actuales: dict[str, dict[str, Optional[str]]] = field(default_factory=dict)
    duracion_ms: float = 0.0
    version_algoritmo: str = ALGORITHM_VERSION


# ponytail: caché en memoria de proceso, sin límite de tamaño. Un análisis pesa
# ~7.500 productos; el uso real es de uno o dos vivos a la vez y se descartan al
# reiniciar. Upgrade path si algún día se acumulan: expirar por antigüedad igual
# que los previews (PREVIEW_EXPIRE_MINUTES).
_analisis_cache: dict[str, Analisis] = {}


def get_analisis(analisis_id: str) -> Analisis:
    analisis = _analisis_cache.get(analisis_id)
    if analisis is None:
        raise ActualizarDataError(
            f"No existe un análisis con id '{analisis_id}'. Vuelve a ejecutar «Analizar cambios»."
        )
    return analisis


def clear_analisis_cache() -> None:
    _analisis_cache.clear()


def _fuente_estado(path, redacted: str) -> tuple[FuenteEstado, str]:
    health = integrity_service.check_source_health(path, compute_hash=True)
    estado = FuenteEstado(
        ruta_redactada=redacted,
        existe=bool(health.hash_sha256),
        hash_sha256=health.hash_sha256,
        tamano_bytes=health.tamano_bytes,
        fecha_modificacion=health.fecha_modificacion,
    )
    return estado, (health.hash_sha256 or "")


def _current_row_values(row_values: dict, column_map: ColumnMap) -> dict[str, Optional[str]]:
    """Fila de BD_PRODUCTOS -> {nombre lógico: texto}, para TODAS las columnas
    editables. Se conserva completa (no solo los nueve campos) porque
    `audit_service` en modo EDIT compara columna a columna: enviar una fila
    parcial haría que todo lo omitido se detectara como BORRADO."""
    header_by_logical = build_logical_to_header(column_map)
    return {
        logical: _text(row_values.get(header))
        for logical, header in header_by_logical.items()
    }


def analizar(settings: Settings, usuario: Optional[str] = None) -> Analisis:
    """Compara los 7.500+ productos contra ZK. Solo lectura: no crea preview,
    no toca ningún archivo, no reserva nada."""
    t0 = time.perf_counter()

    excel_estado, excel_fp = _fuente_estado(settings.EXCEL_PATH, "Información de datos técnicos.xlsm")
    zk_estado, zk_fp = _fuente_estado(settings.ZK_PATH, "ZK_ORDENAMIENTO.xlsx")

    bd: BDProductosCache = get_bd_productos_cache(settings)
    zk: ZKConsultaCache = zk_consulta_service.get_consulta_cache(settings)
    # CK sale de otra hoja de ZK y de otro cargador. Se resuelve UNA vez y se
    # pasa a cada consulta: `consultar_vigente` sin cache cuesta dos accesos al
    # sistema de archivos por llamada, y sobre SMB eso convierte una pasada de
    # segundos en una de minutos (ver el docstring de `get_zk_cache`).
    zk_vigente = vigente_service.get_zk_cache(settings)

    column_map = bd.column_map
    header_by_logical = build_logical_to_header(column_map)
    modelo_header = header_by_logical["modelo"]
    sku_header = header_by_logical["sku"]
    desc_header = header_by_logical["descripcion"]

    # Claves de BD_PRODUCTOS: duplicados y colisiones de normalización.
    conteo_bd: dict[str, int] = {}
    originales_bd: dict[str, set[str]] = {}
    for row in bd.rows:
        n = normalize_modelo(row.values.get(modelo_header))
        if not n.normalized:
            continue
        conteo_bd[n.normalized] = conteo_bd.get(n.normalized, 0) + 1
        originales_bd.setdefault(n.normalized, set()).add(n.original_str)
    duplicados_bd = {k for k, v in conteo_bd.items() if v > 1}
    colisiones_bd = {k for k, v in originales_bd.items() if len(v) > 1}

    productos: list[ProductoComparado] = []
    indice: dict[str, int] = {}
    filas_actuales: dict[str, dict[str, Optional[str]]] = {}
    cambios_por_campo: dict[str, int] = {name: 0 for name, _, _ in CONSULTA_FIELD_SOURCES}

    for row in bd.rows:
        normalized = normalize_modelo(row.values.get(modelo_header))
        clave = normalized.normalized
        if not clave:
            continue

        comparado = _comparar_producto(
            clave=clave,
            modelo_original=normalized.original_str,
            row_values=row.values,
            excel_row=row.excel_row,
            header_by_logical=header_by_logical,
            sku_header=sku_header,
            desc_header=desc_header,
            zk=zk,
            duplicado_bd=clave in duplicados_bd,
            colision_bd=clave in colisiones_bd,
            cambios_por_campo=cambios_por_campo,
            zk_vigente=zk_vigente,
            settings=settings,
            row=row,
            column_map=column_map,
        )

        if clave not in indice:
            indice[clave] = len(productos)
            filas_actuales[clave] = _current_row_values(row.values, column_map)
        productos.append(comparado)

    # SOLO_EN_ZK: presentes en TOTAL_ZK y ausentes de BD_PRODUCTOS. No se
    # agregan automáticamente (sección 9): se cuentan y se listan aparte para
    # que el usuario decida usar el flujo existente «Agregar productos».
    claves_bd = set(conteo_bd)
    solo_en_zk = [
        SoloEnZkItem(
            clave=k,
            sku=_text(zk.total_zk[k][1].get(_TOTAL_ZK_SKU_HEADER)),
            descripcion=_text(zk.total_zk[k][1].get(_TOTAL_ZK_DESCRIPCION_HEADER)),
        )
        for k in zk.total_zk
        if k not in claves_bd
    ]

    resumen = _build_resumen(productos, zk, solo_en_zk, cambios_por_campo)
    duracion = (time.perf_counter() - t0) * 1000

    analisis = Analisis(
        analisis_id=uuid.uuid4().hex,
        generado_en=datetime.now().isoformat(),
        usuario=usuario,
        excel_fingerprint=excel_fp,
        zk_fingerprint=zk_fp,
        excel=excel_estado,
        zk=zk_estado,
        resumen=resumen,
        productos=productos,
        indice=indice,
        solo_en_zk=solo_en_zk,
        filas_actuales=filas_actuales,
        duracion_ms=duracion,
    )
    _analisis_cache[analisis.analisis_id] = analisis
    return analisis


def _comparar_producto(
    *, clave: str, modelo_original: str, row_values: dict, excel_row: int,
    header_by_logical: dict[str, str], sku_header: str, desc_header: str,
    zk: ZKConsultaCache, duplicado_bd: bool, colision_bd: bool,
    cambios_por_campo: dict[str, int], zk_vigente, settings: Settings, row, column_map: ColumnMap,
) -> ProductoComparado:
    base = dict(
        clave=clave, modelo=modelo_original, modelo_original=modelo_original,
        sku=_text(row_values.get(sku_header)), descripcion=_text(row_values.get(desc_header)),
        excel_row=excel_row,
    )

    # Bloqueos que impiden comparar siquiera. Se evalúan antes que nada y nunca
    # eligen "la primera coincidencia" como haría VLOOKUP.
    if colision_bd:
        return ProductoComparado(
            **base, clasificacion="CONFLICTO_DE_NORMALIZACION",
            errores=[
                "Dos valores de Modelo distintos producen la misma clave normalizada "
                f"'{clave}' en BD_PRODUCTOS. Se bloquea la clave completa."
            ],
        )
    if duplicado_bd:
        return ProductoComparado(
            **base, clasificacion="DUPLICADO_EN_BD_PRODUCTOS",
            errores=[f"El Modelo '{clave}' aparece en más de una fila de BD_PRODUCTOS; se bloquean todas."],
        )
    if clave in zk.colisiones:
        return ProductoComparado(
            **base, clasificacion="CONFLICTO_DE_NORMALIZACION",
            errores=[
                f"En ZK, los valores {zk.colisiones[clave]} colapsan en la misma clave normalizada "
                f"'{clave}'. Se bloquea la clave."
            ],
        )
    if clave in zk.duplicados_total_zk or clave in zk.duplicados_sistemas:
        hojas = []
        if clave in zk.duplicados_total_zk:
            hojas.append(f"TOTAL_ZK ({zk.duplicados_total_zk[clave]} veces)")
        if clave in zk.duplicados_sistemas:
            hojas.append(f"SISTEMAS ({zk.duplicados_sistemas[clave]} veces)")
        return ProductoComparado(
            **base, clasificacion="DUPLICADO_EN_ZK",
            errores=[
                f"El código '{clave}' está duplicado en ZK: {', '.join(hojas)}. "
                "No se elige ni la primera ni la última coincidencia: se bloquea la clave."
            ],
        )

    resultado = zk_consulta_service.lookup(zk, modelo_original)
    if not resultado.encontrado_en_total_zk:
        return ProductoComparado(
            **base, clasificacion="SOLO_EN_BD_PRODUCTOS",
            advertencias=[
                f"El Modelo '{modelo_original}' no existe en ZK!TOTAL_ZK. "
                "No se modifica ni se borra ningún dato; se muestra solo para revisión."
            ],
        )

    campos: list[CampoComparado] = []
    advertencias: list[str] = []
    hay_incompletos = False
    seleccionables = 0

    for nombre, _hoja, _enc in CONSULTA_FIELD_SOURCES:
        lookup_field = resultado.campos[nombre]
        antes = _text(row_values.get(header_by_logical[nombre]))
        despues = lookup_field.valor

        # Regla 3: un vacío de ZK nunca borra un valor existente.
        #
        # La condición es `despues is None` (ZK no tiene dato), NO `_blank(despues)`:
        # el sentinel de ORDEN es un ESPACIO literal, y `" ".strip() == ""`, así que
        # usar `_blank` haría que la regla 3 anulara la regla 2 y ORDEN nunca llegara
        # a proponerse. `_cell_to_text` ya colapsa "" y las cadenas de solo espacios
        # de ZK a None, de modo que `None` significa inequívocamente "ZK no aporta
        # valor" y `" "` significa "CONSULTA produce un espacio".
        if despues is None and not _blank(antes):
            hay_incompletos = True
            motivo = (
                f"El código no existe en la hoja {lookup_field.hoja_origen} de ZK"
                if lookup_field.clave_ausente
                else f"La celda {lookup_field.encabezado_origen} está vacía en ZK"
            )
            advertencia = (
                f"{motivo}; se conserva el valor actual y no se propone ningún cambio. "
                "Un vacío de ZK nunca borra un dato existente."
            )
            advertencias.append(f"{header_by_logical[nombre]}: {advertencia}")
            diferencia = update_data_fields.clasificar_celda(nombre, antes, None)
            campos.append(CampoComparado(
                campo=nombre, encabezado=header_by_logical[nombre],
                valor_antes=antes, valor_despues=None, tipo_cambio="SIN_CAMBIO",
                hoja_zk=lookup_field.hoja_origen, encabezado_zk=lookup_field.encabezado_origen,
                fila_zk=lookup_field.fila_origen, advertencia=advertencia, seleccionable=False,
                clasificacion=diferencia.clasificacion, severidad=diferencia.severidad,
            ))
            continue

        if despues is None and _blank(antes):
            tipo = "SIN_CAMBIO"
        elif antes == despues:
            tipo = "SIN_CAMBIO"
        elif _blank(antes):
            tipo = "NUEVO_VALOR"
        else:
            tipo = "MODIFICADO"

        # `tipo_cambio` se conserva tal cual (lo consume la interfaz desde el
        # 2026-08-07). La clasificacion DETALLADA la decide el catalogo central,
        # que es quien sabe si la diferencia es de dato o solo de formato y si
        # el campo exige confirmacion propia.
        diferencia = update_data_fields.clasificar_celda(nombre, antes, despues)
        definicion = update_data_fields.campo(nombre)
        es_cambio = tipo != "SIN_CAMBIO"
        if es_cambio:
            cambios_por_campo[nombre] = cambios_por_campo.get(nombre, 0) + 1
        # Un cambio de SKU es un cambio real y se cuenta, pero no se
        # preselecciona: la identidad no se reasigna sola (seccion 11).
        if diferencia.seleccionable:
            seleccionables += 1

        campos.append(CampoComparado(
            campo=nombre, encabezado=header_by_logical[nombre],
            valor_antes=antes, valor_despues=despues, tipo_cambio=tipo,
            hoja_zk=lookup_field.hoja_origen, encabezado_zk=lookup_field.encabezado_origen,
            fila_zk=lookup_field.fila_origen, seleccionable=diferencia.seleccionable,
            clasificacion=diferencia.clasificacion, severidad=diferencia.severidad,
            normalizacion_aplicada=diferencia.normalizacion_aplicada,
            requiere_confirmacion=definicion.requiere_confirmacion,
        ))

    if not resultado.encontrado_en_sistemas:
        advertencias.append(
            "El código no está en ZK!SISTEMAS, que es el origen de CODIGO FAMILIA y "
            "CODIGO SUB-FAMILIA; esos dos campos no pueden actualizarse para este producto."
        )

    if seleccionables:
        clasificacion = "COINCIDENTE_CON_CAMBIOS"
    elif hay_incompletos:
        clasificacion = "DATOS_ZK_INCOMPLETOS"
    else:
        clasificacion = "COINCIDENTE_SIN_CAMBIOS"

    ck_actual, ck_propuesto, ck_clasificacion, ck_bloquea = _proyectar_ck(
        settings, zk_vigente, modelo_original, row_values, header_by_logical
    )
    cl_actual, cl_propuesto = _proyectar_cl(campos, row, column_map, row_values, header_by_logical)

    if ck_bloquea:
        advertencias.append(
            f"VIGENTE no se pudo determinar contra ZK ({ck_clasificacion}); este producto queda "
            "bloqueado hasta resolverlo. Nunca se escribe un VIGENTE que no se pudo comprobar."
        )

    return ProductoComparado(
        **base, clasificacion=clasificacion,
        fila_total_zk=resultado.fila_total_zk, fila_sistemas=resultado.fila_sistemas,
        campos=campos, advertencias=advertencias, cambios_seleccionables=seleccionables,
        identidad="COINCIDENCIA_EXACTA" if resultado.encontrado_en_total_zk else "MODELO_NO_ENCONTRADO_EN_ZK",
        ck_actual=ck_actual, ck_propuesto=ck_propuesto, ck_clasificacion=ck_clasificacion,
        cl_actual=cl_actual, cl_propuesto=cl_propuesto,
    )


def _proyectar_ck(settings, zk_vigente, modelo_original, row_values, header_by_logical):
    """CK se CONSULTA a ZK, nunca se lee de la columna almacenada.

    Desde la migracion de columnas calculadas, CK es un valor guardado: puede
    haberse quedado atras si ZK cambio despues, asi que compararlo consigo mismo
    no diria nada.
    """
    ck_actual = _text(row_values.get(header_by_logical["vigente"]))
    resultado = vigente_service.consultar_vigente(settings, modelo_original, cache=zk_vigente)
    clasificacion, propuesto, bloquea = update_data_fields.clasificar_ck(
        ck_actual, resultado.estado, resultado.estado_original
    )
    return ck_actual, propuesto, clasificacion, bloquea


def _proyectar_cl(campos, row, column_map, row_values, header_by_logical):
    """CL solo se recalcula si cambia L.NEGOCIO.

    `ft_web_service` depende de L.NEGOCIO y del AVANCE propuesto, y ningun campo
    sincronizado influye en AVANCE (comprobado en `avance_service`). De modo que
    si L.NEGOCIO no se mueve, CL tampoco: recalcularlo para los 7.622 productos
    seria pagar por una respuesta que ya se conoce.
    """
    cl_actual = _text(row_values.get(header_by_logical["ftweb"]))
    cambio_lnegocio = next(
        (c for c in campos if c.campo == "lnegocio" and c.seleccionable and c.valor_despues is not None),
        None,
    )
    if cambio_lnegocio is None:
        return cl_actual, cl_actual

    from app.services.avance_service import calcular_avance_propuesto
    from app.services.ft_web_service import calcular_ft_web_propuesto
    from app.services.product_service import row_to_product

    producto = row_to_product(row, column_map).model_copy(
        update={"l_negocio": cambio_lnegocio.valor_despues}
    )
    avance = calcular_avance_propuesto(producto)
    return cl_actual, calcular_ft_web_propuesto(producto, avance.avance_propuesto).ft_web_propuesto


def _build_resumen(
    productos: list[ProductoComparado], zk: ZKConsultaCache, solo_en_zk: list[str],
    cambios_por_campo: dict[str, int],
) -> AnalisisResumen:
    def n(clasificacion: str) -> int:
        return sum(1 for p in productos if p.clasificacion == clasificacion)

    celdas_cambio = sum(
        1 for p in productos for c in p.campos if c.tipo_cambio != "SIN_CAMBIO"
    )
    celdas_sel = sum(1 for p in productos for c in p.campos if c.seleccionable)

    # Desglose por clasificacion: es lo unico que permite distinguir «corregir
    # el formato de 14.000 codigos» de «cambiaron 482 datos». Sin esto los
    # cambios que importan quedan enterrados bajo los que solo recuperan un
    # cero inicial.
    por_clasificacion: dict[str, int] = {}
    for p in productos:
        for c in p.campos:
            if c.clasificacion and c.clasificacion != "SIN_CAMBIOS":
                por_clasificacion[c.clasificacion] = por_clasificacion.get(c.clasificacion, 0) + 1

    ck_por_clasificacion: dict[str, int] = {}
    for p in productos:
        if p.ck_clasificacion:
            ck_por_clasificacion[p.ck_clasificacion] = ck_por_clasificacion.get(p.ck_clasificacion, 0) + 1
    ck_bloqueantes = sum(
        v for k, v in ck_por_clasificacion.items() if k in update_data_fields.CK_BLOQUEANTES
    )
    cl_cambia = sum(1 for p in productos if p.cl_actual != p.cl_propuesto)

    return AnalisisResumen(
        total_bd_productos=len(productos),
        total_zk_total_zk=zk.filas_total_zk,
        total_zk_sistemas=zk.filas_sistemas,
        coincidentes_sin_cambios=n("COINCIDENTE_SIN_CAMBIOS"),
        coincidentes_con_cambios=n("COINCIDENTE_CON_CAMBIOS"),
        solo_en_bd_productos=n("SOLO_EN_BD_PRODUCTOS"),
        solo_en_zk=len(solo_en_zk),
        duplicados_bd=n("DUPLICADO_EN_BD_PRODUCTOS"),
        duplicados_zk=n("DUPLICADO_EN_ZK"),
        conflictos_normalizacion=n("CONFLICTO_DE_NORMALIZACION"),
        datos_zk_incompletos=n("DATOS_ZK_INCOMPLETOS"),
        errores_de_fuente=n("ERROR_DE_FUENTE"),
        celdas_con_cambio=celdas_cambio,
        celdas_seleccionables=celdas_sel,
        bloqueantes=sum(len(p.errores) for p in productos),
        advertencias=sum(len(p.advertencias) for p in productos),
        cambios_por_campo=cambios_por_campo,
        celdas_por_clasificacion=por_clasificacion,
        ck_por_clasificacion=ck_por_clasificacion,
        cl_cambia=cl_cambia,
        ck_bloqueantes=ck_bloqueantes,
    )


def to_response(analisis: Analisis, entorno: str) -> AnalisisResponse:
    return AnalisisResponse(
        analisis_id=analisis.analisis_id, generado_en=analisis.generado_en,
        usuario=analisis.usuario, entorno=entorno, version_algoritmo=analisis.version_algoritmo,
        excel=analisis.excel, zk=analisis.zk, resumen=analisis.resumen,
        duracion_ms=analisis.duracion_ms,
    )


# --------------------------------------------------------------------------
# Selección -> filas para el pipeline EDIT existente
# --------------------------------------------------------------------------

def build_rows_from_selection(
    settings: Settings, analisis: Analisis, seleccion,
) -> tuple[list[dict], int, list[str]]:
    """Convierte la selección del usuario en `filas` para `audit_service`.

    Cada fila es el producto EXISTENTE COMPLETO con únicamente los campos
    seleccionados sustituidos por el valor de ZK. Enviar una fila parcial sería
    un error grave: `change_detection_service` compara columna a columna, así
    que cualquier columna omitida se detectaría como BORRADO y se vaciaría en
    el Excel. Por eso se parte siempre de `filas_actuales`.

    Revalida los fingerprints de ambas fuentes antes de construir nada: si el
    XLSM o ZK cambiaron desde el análisis, el resultado ya no es fiable.
    """
    _assert_sources_unchanged(settings, analisis)

    filas: list[dict] = []
    celdas = 0
    campos_usados: set[str] = set()

    for item in seleccion:
        clave = normalize_modelo(item.clave).normalized
        pos = analisis.indice.get(clave)
        if pos is None:
            raise ActualizarDataError(
                f"El producto '{item.clave}' no forma parte del análisis '{analisis.analisis_id}'."
            )
        producto = analisis.productos[pos]
        if producto.errores:
            raise ActualizarDataError(
                f"El producto '{item.clave}' está bloqueado ({producto.clasificacion}) y no puede seleccionarse: "
                f"{producto.errores[0]}"
            )

        ensure_only_authorized_fields(item.campos)

        por_campo = {c.campo: c for c in producto.campos}
        fila = dict(analisis.filas_actuales[clave])

        for nombre in item.campos:
            campo = por_campo.get(nombre)
            if campo is None:
                raise ActualizarDataError(
                    f"El campo '{nombre}' no fue comparado para el producto '{item.clave}'."
                )
            if not campo.seleccionable:
                raise ActualizarDataError(
                    f"El campo '{nombre}' del producto '{item.clave}' no es seleccionable "
                    f"({campo.tipo_cambio}{'; ' + campo.advertencia if campo.advertencia else ''})."
                )
            fila[nombre] = campo.valor_despues
            campos_usados.add(nombre)
            celdas += 1

        # Defensa en profundidad: las columnas calculadas nunca viajan en la
        # fila. `audit_service` ya las ignora, pero enviarlas generaría una
        # advertencia inútil y dejaría rastro de una intención equivocada.
        for calculada in ("norden", "avance", "vigente", "ftweb"):
            fila.pop(calculada, None)

        filas.append(fila)

    if not filas:
        raise ActualizarDataError("La selección está vacía: no hay ningún cambio que auditar.")
    return filas, celdas, sorted(campos_usados)


def _assert_sources_unchanged(settings: Settings, analisis: Analisis) -> None:
    excel_now = integrity_service.compute_sha256(settings.EXCEL_PATH) if settings.EXCEL_PATH.exists() else None
    zk_now = integrity_service.compute_sha256(settings.ZK_PATH) if settings.ZK_PATH.exists() else None
    if excel_now != analisis.excel_fingerprint:
        raise ActualizarDataError(
            "PREVIEW_SOURCE_CHANGED: 'Información de datos técnicos.xlsm' cambió desde que se generó el "
            "análisis. Vuelve a ejecutar «Analizar cambios»."
        )
    if zk_now != analisis.zk_fingerprint:
        raise ActualizarDataError(
            "PREVIEW_SOURCE_CHANGED: 'ZK_ORDENAMIENTO.xlsx' cambió desde que se generó el análisis. "
            "Vuelve a ejecutar «Analizar cambios»."
        )
