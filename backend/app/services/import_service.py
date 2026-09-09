"""Reimportación de un `.xlsx` exportado, y comparación de TRES VÍAS
(fase 2026-08-26).

Las tres vías, y por qué no bastan dos
--------------------------------------
Para cada celda hay tres valores en juego:

    A  el valor que se EXPORTÓ           (tabla `export_rows`, no el archivo)
    B  el valor PRODUCTIVO de ahora      (BD_PRODUCTOS, leído en este momento)
    C  el valor IMPORTADO                (la celda del archivo que sube el usuario)

Con dos vías (B vs C) un archivo editado hace tres horas pisa en silencio todo
lo que se guardó mientras tanto. Con A se puede distinguir lo único que
importa: *quién* movió la celda. Si solo la movió el usuario, se aplica. Si
solo se movió producción, se conserva. Si la movieron los dos a valores
distintos, es un conflicto y **se detiene**, no se elige por el usuario.

El archivo nunca es la autoridad
--------------------------------
`A` sale de SQLite, jamás del archivo -- el archivo es justo lo que el usuario
editó. La firma HMAC solo decide si el manifiesto se muestra como verificado;
la evidencia sale del `export_id` buscado en `exports`.

Un hash global distinto NO bloquea nada
---------------------------------------
El hash del XLSM cambia con cada guardado normal. Bloquear por eso haría
inservible la funcionalidad. Lo que protege es la comparación por fila y
celda; el cambio de hash se informa y su procedencia se reconstruye con
`operations.source_hash_after`.

Un solo pipeline
----------------
Este módulo NO escribe. Produce `fila_propuesta` por producto y esas filas
entran por el mismo `/api/audit/preview-hybrid` que usa el texto pegado, con
el mismo `preview_service`, el mismo dry-run y el mismo `safe_save_service`.
No hay una segunda vía de escritura ni un segundo Modo Híbrido.
"""
from __future__ import annotations

import io
import json
from datetime import date, datetime
from typing import Any, Iterable, Optional

import openpyxl

from app.core.config import Settings
from app.models.import_xlsx import (
    CeldaComparada,
    FilaComparada,
    ImportAnalysis,
    ManifiestoImportacion,
    ResumenImportacion,
)
from app.services import export_service, export_signature, history_db, integrity_service, tsv_parser_service
from app.services import xlsx_import_guard
from app.services.excel_reader import BDProductosCache, get_bd_productos_cache
from app.services.hybrid_service import classify_entry
from app.services.xlsx_import_guard import ImportRejected
from app.utils.editable_columns import CALCULATED_LOGICAL_NAMES, build_logical_to_header
from app.utils.normalization import normalize_modelo, normalize_sku

# --------------------------------------------------------------------------
# Lectura del archivo
# --------------------------------------------------------------------------

def _texto(valor: Any) -> Optional[str]:
    """Celda de `openpyxl` -> texto, o None si está vacía.

    El export escribe todo como texto, así que en un viaje de ida y vuelta
    limpio esto no hace nada. Hace falta igual porque el Excel del usuario
    puede haber convertido `0099` en un número: se muestra tal cual llega
    (`99`) y la comparación lo enseña como diferencia, que es justo lo que hay
    que ver. Nunca se "arregla" un valor por nuestra cuenta.
    """
    if valor is None:
        return None
    if isinstance(valor, bool):
        return "VERDADERO" if valor else "FALSO"
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, datetime):
        return valor.strftime("%Y-%m-%d %H:%M:%S" if (valor.hour or valor.minute or valor.second) else "%Y-%m-%d")
    if isinstance(valor, date):
        return valor.strftime("%Y-%m-%d")
    texto = str(valor).strip()
    return texto or None


def _leer_libro(contenido: bytes, limite_filas: int) -> tuple[list, list[tuple[int, list]], int, Optional[dict]]:
    """Devuelve (encabezados, [(fila_de_hoja, celdas)], filas_vacías, manifiesto).

    `read_only=True` importa: sin eso `openpyxl` construye el libro entero en
    memoria. `data_only=True` no sirve de nada aquí porque el guardián ya
    rechazó cualquier fórmula; se deja por si el orden cambia algún día.
    """
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    try:
        nombre = (
            export_service.HOJA_PRODUCTOS
            if export_service.HOJA_PRODUCTOS in wb.sheetnames
            else wb.sheetnames[0]
        )
        hoja = wb[nombre]
        iterador: Iterable = hoja.iter_rows(values_only=True)
        encabezados = [_texto(c) for c in next(iter(iterador), ()) or ()]
        if not any(encabezados):
            raise ImportRejected(
                "SIN_ENCABEZADOS",
                "La primera fila de la hoja no tiene encabezados. No se puede saber qué es cada columna.",
            )

        filas: list[tuple[int, list]] = []
        vacias = 0
        for numero, celdas in enumerate(iterador, start=2):
            valores = [_texto(c) for c in celdas]
            if not any(v for v in valores):
                vacias += 1
                continue
            for v in valores:
                if v is not None and len(v) > xlsx_import_guard.MAX_TEXTO_CELDA:
                    raise ImportRejected(
                        "TEXTO_EXCESIVO",
                        f"Una celda de la fila {numero} supera los {xlsx_import_guard.MAX_TEXTO_CELDA} "
                        "caracteres que admite Excel.",
                    )
            filas.append((numero, valores))
            if len(filas) > limite_filas:
                raise ImportRejected(
                    "DEMASIADOS_PRODUCTOS",
                    f"El archivo trae más de {limite_filas} productos y ese es el límite por importación. "
                    "Divídelo en varios archivos.",
                )

        manifiesto = (
            export_service.leer_manifiesto(wb[export_service.HOJA_METADATA])
            if export_service.HOJA_METADATA in wb.sheetnames
            else None
        )
        return encabezados, filas, vacias, manifiesto
    finally:
        wb.close()


# --------------------------------------------------------------------------
# La comparación de tres vías -- función pura
# --------------------------------------------------------------------------

def clasificar_celda(
    a: Optional[str], b: Optional[str], c: Optional[str], *, hay_evidencia: bool
) -> tuple[str, Optional[str], str, str, bool, bool]:
    """(clasificación, propuesto, decisión, origen, requiere_decisión, bloqueante).

    Sin `A` (archivo que no corresponde a ninguna exportación registrada) no se
    puede afirmar quién movió la celda. Entonces nada se aplica solo: un valor
    distinto queda PENDIENTE y una celda vaciada **no propone borrado**, porque
    un borrado exige la evidencia del valor exportado.
    """
    if not hay_evidencia:
        if c == b:
            return "NO_CHANGE", b, "CONSERVAR_PRODUCTIVO", "PRODUCTIVO", False, False
        if c is None:
            return "USER_CLEARED_SIN_EVIDENCIA", b, "CONSERVAR_PRODUCTIVO", "PRODUCTIVO", True, False
        return "USER_CHANGED_SIN_EVIDENCIA", None, "PENDIENTE", "SIN_RESOLVER", True, False

    if c == a:
        if b == a:
            return "NO_CHANGE", b, "CONSERVAR_PRODUCTIVO", "PRODUCTIVO", False, False
        return "SOURCE_CHANGED_USER_UNCHANGED", b, "CONSERVAR_PRODUCTIVO", "PRODUCTIVO", False, False

    if c is None:
        if b == a:
            return "USER_CLEARED_SOURCE_UNCHANGED", None, "CONFIRMAR_BORRADO", "IMPORTADO", False, False
        return "USER_CLEARED_SOURCE_CHANGED", None, "PENDIENTE", "SIN_RESOLVER", True, True

    if b == a:
        return "USER_CHANGED_SOURCE_UNCHANGED", c, "ACEPTAR_IMPORTADO", "IMPORTADO", False, False
    if c == b:
        return "USER_CHANGED_SOURCE_CHANGED_SAME_VALUE", b, "CONSERVAR_PRODUCTIVO", "PRODUCTIVO", False, False
    return "USER_CHANGED_SOURCE_CHANGED_DIFFERENT", None, "PENDIENTE", "SIN_RESOLVER", True, True


# --------------------------------------------------------------------------
# Contexto: firma, exportación registrada, fuente obsoleta
# --------------------------------------------------------------------------

def _estado_firma(settings: Settings, manifiesto: Optional[dict]) -> str:
    if not manifiesto or not manifiesto.get(export_signature.CAMPO_FIRMA):
        return "AUSENTE"
    firma = manifiesto[export_signature.CAMPO_FIRMA]
    return "VALIDA" if export_signature.verificar(settings.EXPORT_SIGNING_SECRET, manifiesto, firma) else "INVALIDA"


def _discrepancias(manifiesto: dict, registro) -> list[str]:
    """Qué dice el archivo que no coincide con `exports`. Manda la base.

    Nunca se incluye un hash completo en el texto: la interfaz no los muestra.
    """
    comparaciones = [
        ("source_hash", "el hash del libro de origen"),
        ("header_fingerprint", "la huella de los encabezados"),
        ("exported_by", "el usuario que exportó"),
        ("rules_version", "la versión de reglas"),
    ]
    detalles = [
        f"El archivo declara {etiqueta} y no coincide con el registro de la exportación."
        for clave, etiqueta in comparaciones
        if manifiesto.get(clave) and str(manifiesto[clave]) != str(registro[clave.replace("exported_by", "usuario")])
    ]
    if manifiesto.get("total_rows") and str(manifiesto["total_rows"]) != str(registro["total_rows"]):
        detalles.append("El archivo declara una cantidad de productos distinta de la que se exportó.")
    return detalles


def _construir_manifiesto(
    settings: Settings, conn, manifiesto_archivo: Optional[dict], encabezados: list, usuario: str,
) -> tuple[ManifiestoImportacion, Optional[Any], dict[int, Any], list[str]]:
    advertencias: list[str] = []
    estado_firma = _estado_firma(settings, manifiesto_archivo)
    export_id = (manifiesto_archivo or {}).get("export_id") or None
    registro = history_db.get_export(conn, export_id) if export_id else None
    filas_exportadas: dict[int, Any] = {}

    if export_id and registro is None:
        advertencias.append(
            "El archivo dice venir de una exportación que no existe en el registro. Se trata como una "
            "tabla genérica: no hay valores originales con los que comparar."
        )
    if registro is not None and registro["estado"] == "INVALIDATED":
        raise ImportRejected(
            "EXPORTACION_INVALIDADA",
            "Esta exportación fue anulada y no se puede reimportar. Vuelve a exportar los productos.",
        )
    if registro is not None and registro["usuario"] != usuario:
        advertencias.append(
            "El archivo procede de una exportación de otro usuario. No se usan sus valores originales; "
            "vuelve a exportar los productos para poder comparar contra lo que tú exportaste."
        )
        registro = None
    if registro is not None and registro["estado"] == "EXPIRED":
        advertencias.append(
            "La exportación venció. Se compara igual contra los valores que se exportaron, pero revisa "
            "los cambios con más atención: el archivo describe un estado antiguo."
        )

    if registro is not None:
        filas_exportadas = {f["posicion"]: f for f in history_db.get_export_rows(conn, registro["export_id"])}

    contexto = "SIN_EXPORTACION"
    if registro is not None:
        contexto = "EXPORTACION_VERIFICADA" if estado_firma == "VALIDA" else "EXPORTACION_REGISTRADA"
    if estado_firma == "INVALIDA":
        advertencias.append(
            "La metadata del archivo fue modificada después de exportarlo. Los datos se comparan contra el "
            "registro del servidor, que es el que manda."
        )

    huella_archivo = export_signature.header_fingerprint([h or "" for h in encabezados])
    detalles: list[str] = []
    encabezados_coinciden = True
    fuente_obsoleta = False
    zk_cambiado = False
    operaciones: list[dict] = []
    reconstruida = True

    if registro is not None:
        detalles = _discrepancias(manifiesto_archivo or {}, registro)
        encabezados_coinciden = huella_archivo == registro["header_fingerprint"]
        if not encabezados_coinciden:
            advertencias.append(
                "Los encabezados del archivo no son los que se exportaron. Las columnas se reconocen igual "
                "por su nombre, pero revisa que no falte ninguna."
            )
        hash_actual = integrity_service.compute_sha256(settings.EXCEL_PATH)
        fuente_obsoleta = registro["source_hash"] != hash_actual
        zk_cambiado = registro["zk_hash"] != integrity_service.compute_sha256(settings.ZK_PATH)
        if fuente_obsoleta:
            filas, reconstruida = history_db.cadena_de_reemplazos(
                conn, str(settings.EXCEL_PATH), registro["source_hash"]
            )
            operaciones = [
                {
                    "operation_id": f["operation_id"], "usuario": f["usuario"], "modo": f["modo"],
                    "fin": f["fin"], "celdas_modificadas": f["celdas_modificadas"],
                    "celdas_borradas": f["celdas_borradas"],
                }
                for f in filas
            ]
            advertencias.append(
                f"El libro cambió desde que exportaste: {len(operaciones)} guardado(s) registrado(s) desde "
                "entonces. No bloquea nada; lo que protege es la comparación celda a celda."
                if reconstruida
                else "El libro cambió desde que exportaste y el historial no explica cómo. Revisa los "
                     "cambios con especial atención antes de continuar."
            )
        if zk_cambiado:
            advertencias.append("ZK cambió desde la exportación: VIGENTE se vuelve a consultar, nunca se reutiliza.")

    return (
        ManifiestoImportacion(
            contexto=contexto,  # type: ignore[arg-type]
            estado_firma=estado_firma,  # type: ignore[arg-type]
            export_id=export_id,
            export_encontrado=registro is not None,
            export_estado=None if registro is None else registro["estado"],
            exportado_por=None if registro is None else registro["usuario"],
            exportado_en=None if registro is None else registro["created_at"],
            total_rows_declarado=_entero((manifiesto_archivo or {}).get("total_rows")),
            rules_version=(manifiesto_archivo or {}).get("rules_version"),
            schema_version=(manifiesto_archivo or {}).get("schema_version"),
            metadata_discrepante=bool(detalles),
            detalles_discrepancia=detalles,
            encabezados_coinciden=encabezados_coinciden,
            fuente_obsoleta=fuente_obsoleta,
            zk_cambiado=zk_cambiado,
            operaciones_desde_la_exportacion=operaciones,
            procedencia_reconstruida=reconstruida,
        ),
        registro,
        filas_exportadas,
        advertencias,
    )


def _entero(valor) -> Optional[int]:
    try:
        return int(str(valor))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Punto de entrada
# --------------------------------------------------------------------------

def analizar(settings: Settings, contenido: bytes, *, usuario: str) -> ImportAnalysis:
    xlsx_import_guard.validar(contenido)
    limite = settings.MAX_BULK_SEARCH_ITEMS
    encabezados, filas_crudas, filas_vacias, manifiesto_archivo = _leer_libro(contenido, limite)

    parsed = tsv_parser_service.parse_matriz(settings, encabezados, [celdas for _, celdas in filas_crudas])
    if parsed.encabezados_criticos_faltantes:
        raise ImportRejected(
            "FALTAN_COLUMNAS_CRITICAS",
            "El archivo no trae la columna " + " ni ".join(parsed.encabezados_criticos_faltantes)
            + ". Sin ellas no se puede saber de qué producto es cada fila.",
        )

    cache = get_bd_productos_cache(settings)
    with history_db.session(settings.META_DB_PATH) as conn:
        manifiesto, registro, filas_exportadas, advertencias = _construir_manifiesto(
            settings, conn, manifiesto_archivo, encabezados, usuario
        )

    por_identidad = {
        (normalize_modelo(f["modelo"]).normalized, normalize_sku(f["sku"]).normalized): f
        for f in filas_exportadas.values()
    }
    # Identidades que TRAE el archivo. Sirven para no confundir "el usuario
    # renombró esta fila" con "el usuario insertó una fila nueva en medio":
    # si el producto que se exportó en esa posición sigue apareciendo en otra
    # parte del archivo, esta fila simplemente es otra, no su reemplazo.
    identidades_del_archivo = {
        (normalize_modelo(r.get("modelo")).normalized, normalize_sku(r.get("sku")).normalized)
        for r in parsed.filas
    }
    logical_a_header = build_logical_to_header(cache.column_map)
    editables = {l: h for l, h in logical_a_header.items() if l not in CALCULATED_LOGICAL_NAMES}

    filas: list[FilaComparada] = []
    seen: dict[tuple, int] = {}
    for indice, ((posicion, _celdas), row) in enumerate(zip(filas_crudas, parsed.filas), start=1):
        filas.append(
            _comparar_fila(
                cache, row, indice=indice, posicion=posicion, seen=seen,
                filas_exportadas=filas_exportadas, por_identidad=por_identidad,
                identidades_del_archivo=identidades_del_archivo,
                editables=editables, logical_a_header=logical_a_header,
            )
        )

    if parsed.encabezados_desconocidos:
        advertencias.append(
            f"{len(parsed.encabezados_desconocidos)} columna(s) del archivo no corresponden a ninguna del "
            "libro y se ignoran por completo."
        )

    return ImportAnalysis(
        manifiesto=manifiesto,
        resumen=_resumir(filas, filas_vacias, parsed),
        filas=filas,
        advertencias=advertencias,
    )


def _comparar_fila(
    cache: BDProductosCache, row: dict, *, indice: int, posicion: int,
    seen: dict, filas_exportadas: dict, por_identidad: dict, identidades_del_archivo: set,
    editables: dict, logical_a_header: dict,
) -> FilaComparada:
    modelo, sku = row.get("modelo"), row.get("sku")
    clave = (normalize_modelo(modelo).normalized, normalize_sku(sku).normalized)

    # La identidad manda sobre el número de fila: primero se busca la fila
    # exportada por Modelo+SKU (aunque el usuario haya movido filas dentro del
    # archivo) y solo si no aparece se mira la posición.
    exportada = por_identidad.get(clave)
    identidad_cambiada = False
    if exportada is None:
        en_posicion = filas_exportadas.get(posicion)
        # Solo es un cambio de identidad si el producto que ocupaba esta
        # posición DESAPARECIÓ del archivo. Si sigue en otra fila, lo que pasó
        # es que se insertaron o movieron filas, y esta es sencillamente otra.
        if en_posicion is not None and _identidad(en_posicion) not in identidades_del_archivo:
            identidad_cambiada = True
            exportada = en_posicion

    base = FilaComparada(
        posicion=posicion, indice=indice, modelo=modelo, sku=sku,
        modelo_exportado=None if exportada is None else exportada["modelo"],
        sku_exportado=None if exportada is None else exportada["sku"],
        excel_row_exportada=None if exportada is None else exportada["excel_row"],
        clasificacion="INVALIDO",
    )

    if identidad_cambiada:
        # El resto de la fila SÍ se compara, pero contra la identidad que se
        # exportó -- nunca contra la que el usuario escribió encima. Así la
        # resolución "restaurar la identidad exportada" tiene algo que aplicar
        # y sigue siendo una decisión explícita: la fila queda bloqueada hasta
        # que alguien la tome. Nada se reasigna solo.
        row = {**row, "modelo": exportada["modelo"], "sku": exportada["sku"]}
        modelo, sku = exportada["modelo"], exportada["sku"]
        clave = (normalize_modelo(modelo).normalized, normalize_sku(sku).normalized)

    clasificacion, pos = classify_entry(cache, modelo, sku, seen)
    if clasificacion == "DUPLICADO_EN_CARGA":
        return base.model_copy(update={
            "clasificacion": clasificacion, "bloqueante": True,
            "errores": [f"Esta combinación Modelo+SKU ya apareció antes en el mismo archivo (fila {seen.get(clave)})."],
        })
    if clasificacion == "INVALIDO":
        return base.model_copy(update={
            "clasificacion": clasificacion, "bloqueante": True,
            "errores": ["Modelo y SKU son obligatorios."],
        })
    seen[clave] = posicion
    if clasificacion == "CONFLICTIVO":
        return base.model_copy(update={
            "clasificacion": clasificacion, "bloqueante": True,
            "errores": ["El Modelo y el SKU no corresponden al mismo producto (conflicto de identificación)."],
        })

    if clasificacion == "NUEVO":
        if exportada is not None:
            return base.model_copy(update={
                "clasificacion": "SOURCE_PRODUCT_MISSING", "bloqueante": True,
                "requiere_resolucion": "PRODUCTO_AUSENTE",
                "errores": [
                    "Este producto existía cuando exportaste y ya no está en el libro. No se vuelve a crear "
                    "solo: decide qué hacer con él antes de continuar."
                ],
                "celdas": _celdas_calculadas(row, logical_a_header, productivo=None),
                # Solo se aplica si alguien elige "tratarlo como producto
                # nuevo"; hasta entonces la fila está bloqueada.
                "fila_propuesta": {l: row.get(l) for l in editables if l in row},
            })
        # Producto nuevo: no hay A ni B con los que comparar. Lo audita el
        # pipeline común igual que una fila pegada.
        propuesta = {l: row.get(l) for l in editables if l in row}
        return base.model_copy(update={
            "clasificacion": "NUEVO",
            "advertencias": ["Producto nuevo: no hay valor productivo ni exportado con el que compararlo."],
            "celdas": _celdas_calculadas(row, logical_a_header, productivo=None),
            "fila_propuesta": propuesta,
        })

    fila_actual = cache.rows[pos]  # type: ignore[index]
    productivo = {l: _texto(fila_actual.values.get(h)) for l, h in logical_a_header.items()}
    hay_evidencia = exportada is not None
    originales = {} if exportada is None else _valores_exportados(exportada)

    celdas = _celdas_calculadas(row, logical_a_header, productivo=productivo)
    sin_cambio = 0
    # Toda columna editable arranca con el valor PRODUCTIVO. Sin esto, una
    # columna que el archivo no trae llegaría vacía al detector de cambios y se
    # leería como un borrado (regla: columna ausente = no modificar).
    propuesta: dict[str, Optional[str]] = {l: productivo.get(l) for l in editables}

    for logical in editables:
        if logical not in row:
            continue
        clasif, propuesto, decision, origen, requiere, bloqueante = clasificar_celda(
            originales.get(logical), productivo.get(logical), row.get(logical), hay_evidencia=hay_evidencia,
        )
        propuesta[logical] = productivo.get(logical) if decision == "PENDIENTE" else propuesto
        if clasif == "NO_CHANGE":
            sin_cambio += 1
            continue
        celdas.append(CeldaComparada(
            columna=logical, encabezado=logical_a_header[logical],
            exportado_original=originales.get(logical), productivo_actual=productivo.get(logical),
            importado=row.get(logical), propuesto_final=propuesto,
            clasificacion=clasif, decision=decision, origen=origen,  # type: ignore[arg-type]
            requiere_decision=requiere, bloqueante=bloqueante,
        ))

    movida = exportada is not None and exportada["excel_row"] != fila_actual.excel_row
    fila = base.model_copy(update={
        "clasificacion": "ROW_MOVED" if movida else clasificacion,
        "excel_row": fila_actual.excel_row,
        # Las NO_CHANGE se CUENTAN y no se listan: 500 productos x 90 columnas
        # son 45.000 celdas y la inmensa mayoría no tiene nada que decir.
        "celdas": celdas,
        "celdas_sin_cambio": sin_cambio,
        "fila_propuesta": propuesta,
        "advertencias": (
            ["El producto ya no está en la misma fila del libro; se localizó por Modelo y SKU."] if movida else []
        ),
        "bloqueante": any(c.bloqueante for c in celdas),
    })
    if not identidad_cambiada:
        return fila
    return fila.model_copy(update={
        "clasificacion": "IDENTITY_CHANGED",
        "bloqueante": True,
        "requiere_resolucion": "IDENTIDAD",
        "errores": [
            f"Esta fila se exportó como '{exportada['modelo']}' / '{exportada['sku']}' y el archivo trae "
            f"'{base.modelo}' / '{base.sku}'. La identidad de un producto no se reasigna sola: corrígela en "
            "el archivo, o descarta la fila, o aplica el resto de sus cambios conservando la identidad "
            "exportada."
        ],
    })


def _identidad(fila_exportada) -> tuple[str, str]:
    return (
        normalize_modelo(fila_exportada["modelo"]).normalized,
        normalize_sku(fila_exportada["sku"]).normalized,
    )


def _valores_exportados(fila_exportada) -> dict[str, Optional[str]]:
    """Valor **A** por columna. Se recorta igual que B y C.

    El export ya guarda los valores recortados, pero un registro anterior a esa
    corrección puede traer `"Medida "`. Recortarlo aquí evita que un archivo
    exportado antes muestre cambios que nadie hizo.
    """
    return {
        clave: (str(valor).strip() or None) if valor is not None else None
        for clave, valor in json.loads(fila_exportada["valores_json"]).items()
    }


def _celdas_calculadas(row: dict, logical_a_header: dict, productivo: Optional[dict]) -> list[CeldaComparada]:
    """CI:CL. Se MUESTRAN cuando el usuario las tocó y se descartan siempre.

    No se emiten cuando el valor importado coincide con el productivo: eso es
    la referencia exportada volviendo intacta, y llenaría la auditoría de ruido.
    """
    celdas = []
    for logical in ("norden", "avance", "vigente", "ftweb"):
        if logical not in row:
            continue
        importado = row.get(logical)
        confiable = None if productivo is None else productivo.get(logical)
        if importado == confiable:
            continue
        celdas.append(CeldaComparada(
            columna=logical, encabezado=logical_a_header.get(logical, logical),
            productivo_actual=confiable, importado=importado,
            propuesto_final=confiable, clasificacion="CALCULADAS_IGNORADAS",
            decision="CONSERVAR_PRODUCTIVO", origen="PRODUCTIVO",
            calculada=True, valor_confiable=confiable,
        ))
    return celdas


def _resumir(filas: list[FilaComparada], filas_vacias: int, parsed) -> ResumenImportacion:
    celdas = [c for f in filas for c in f.celdas]
    conflicto = [c for c in celdas if c.bloqueante]
    pendientes = [c for c in celdas if c.decision == "PENDIENTE"]
    return ResumenImportacion(
        filas_leidas=len(filas),
        filas_vacias=filas_vacias,
        productos_existentes=sum(1 for f in filas if f.clasificacion in ("EXISTENTE", "ROW_MOVED")),
        productos_nuevos=sum(1 for f in filas if f.clasificacion == "NUEVO"),
        filas_bloqueantes=sum(1 for f in filas if f.bloqueante),
        celdas_comparadas=len(celdas) + sum(f.celdas_sin_cambio for f in filas),
        celdas_sin_cambio=sum(f.celdas_sin_cambio for f in filas),
        celdas_a_aplicar=sum(1 for c in celdas if c.decision == "ACEPTAR_IMPORTADO"),
        celdas_borrado_propuesto=sum(1 for c in celdas if c.decision == "CONFIRMAR_BORRADO"),
        celdas_conflicto=len(conflicto),
        celdas_pendientes=len(pendientes),
        celdas_calculadas_ignoradas=sum(1 for c in celdas if c.calculada),
        encabezados_desconocidos=parsed.encabezados_desconocidos,
        encabezados_faltantes=parsed.encabezados_criticos_faltantes,
        puede_continuar=not any(f.bloqueante for f in filas) and not pendientes,
    )
