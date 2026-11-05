"""Orquestador de la auditoría previa (EDIT/ADD/HYBRID). 100% en memoria:
no crea respaldos, no escribe archivos, no reserva Nº ORDEN de forma
permanente, no modifica el Excel. Reutiliza los servicios de la Etapa 2
(validation_service, avance_service, ft_web_service, vigente_service) sin
duplicar su lógica.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from app.core.config import Settings
from app.models.audit import (
    AuditPreviewRequest,
    AuditPreviewResponse,
    AuditPreviewSummary,
    ColumnChange,
    OperationManifest,
    ProductAuditDetail,
)
from app.models.product import CampoValorItem, CaracItem, Product
from app.services import change_detection_service, hybrid_service, integrity_service, tsv_parser_service
from app.services.avance_service import calcular_avance_propuesto
from app.services.excel_reader import get_bd_productos_cache
from app.services.ft_web_service import calcular_ft_web_propuesto
from app.services.product_service import row_to_product
from app.services.production_path_guard import validate_write_target
from app.services.validation_service import validar_producto
from app.services.vigente_service import consultar_vigente


def _rows_from_request(settings: Settings, request: AuditPreviewRequest) -> list[dict]:
    if request.filas:
        return request.filas
    parsed = tsv_parser_service.parse_tsv(settings, request.texto_pegado or "")
    return parsed.filas


def rows_from_request(settings: Settings, request: AuditPreviewRequest) -> list[dict]:
    """Envoltorio público de `_rows_from_request` -- Etapa 5 (`preview_service`)
    necesita las filas YA resueltas (con TSV ya parseado) para poder
    reconstruir un `XmlWritePlan` determinista a partir de un preview
    persistido, sin duplicar la lógica de resolución aquí."""
    return _rows_from_request(settings, request)


def _build_synthetic_product(row: dict) -> Product:
    """Producto EN MEMORIA a partir de una fila propuesta (pegado o JSON),
    para reutilizar validation/avance/ft_web_service sin duplicar su lógica."""
    especificaciones = [
        CampoValorItem(
            numero=n, campo_header=f"Campo{n}", valor_header=f"Valor{n}",
            campo=row.get(f"campo{n}"), valor=row.get(f"valor{n}"),
        )
        for n in range(1, 32)
    ]
    caracteristicas = []
    for n in range(1, 7):
        valor_header = f"Valor.{n}" if n <= 5 else None
        caracteristicas.append(CaracItem(
            numero=n, carac_header=f"Carac{n}", valor_header=valor_header,
            carac=row.get(f"carac{n}"),
            valor=row.get(f"valorpunto{n}") if valor_header else None,
        ))
    return Product(
        excel_row=-1,
        modelo=row.get("modelo"), sku=row.get("sku"), descripcion=row.get("descripcion"),
        marca=row.get("marca"), codigo_familia=row.get("codigo_familia"), familia=row.get("familia"),
        codigo_subfamilia=row.get("codigo_subfamilia"), subfamilia=row.get("subfamilia"),
        l_negocio=row.get("lnegocio"), orden=row.get("orden"), aplicacion=row.get("aplicacion"),
        recomendaciones=row.get("recomendaciones"), observaciones=row.get("observaciones"),
        especificaciones=especificaciones, caracteristicas=caracteristicas,
        n_orden=None, avance_actual=None, vigente_actual=None, ft_web_actual=None,
        columnas_originales={},
    )


def _run_preview(settings: Settings, request: AuditPreviewRequest, modo: str) -> AuditPreviewResponse:
    validate_write_target(settings.EXCEL_PATH, settings, operation="preview")
    cache = get_bd_productos_cache(settings)
    column_map = cache.column_map
    rows = _rows_from_request(settings, request)

    seen_in_batch: dict[tuple, int] = {}
    detalle: list[ProductAuditDetail] = []

    for idx, row in enumerate(rows, start=1):
        modelo, sku = row.get("modelo"), row.get("sku")
        clasificacion, pos = hybrid_service.classify_entry(cache, modelo, sku, seen_in_batch)

        errores: list[str] = []
        advertencias: list[str] = []
        cambios: list[ColumnChange] = []
        excel_row: Optional[int] = None
        n_orden_actual: Optional[str] = None
        avance_actual: Optional[str] = None
        vigente_actual: Optional[str] = None
        ft_web_actual: Optional[str] = None

        if clasificacion == "DUPLICADO_EN_CARGA":
            key_norm = (str(modelo).strip().upper(), str(sku).strip().upper())
            primera_pos = seen_in_batch.get(key_norm, "?")
            detalle.append(ProductAuditDetail(
                indice_original=idx, modelo=modelo, sku=sku, clasificacion=clasificacion,
                errores=[f"Esta combinación Modelo+SKU ya apareció antes en la misma carga (posición {primera_pos})."],
                puede_guardarse=False,
            ))
            continue

        if clasificacion == "INVALIDO":
            detalle.append(ProductAuditDetail(
                indice_original=idx, modelo=modelo, sku=sku, clasificacion=clasificacion,
                errores=["Modelo y SKU son obligatorios."], puede_guardarse=False,
            ))
            continue

        seen_in_batch[(str(modelo).strip().upper(), str(sku).strip().upper())] = idx

        if clasificacion == "CONFLICTIVO":
            detalle.append(ProductAuditDetail(
                indice_original=idx, modelo=modelo, sku=sku, clasificacion=clasificacion,
                errores=["El Modelo y el SKU no corresponden al mismo producto existente (conflicto de identificación)."],
                puede_guardarse=False,
            ))
            continue

        if modo == "EDIT" and clasificacion == "NUEVO":
            detalle.append(ProductAuditDetail(
                indice_original=idx, modelo=modelo, sku=sku, clasificacion=clasificacion,
                errores=["El modo EDIT no admite productos nuevos (Modelo/SKU inexistentes); usa ADD o HYBRID."],
                puede_guardarse=False,
            ))
            continue

        if modo == "ADD" and clasificacion == "EXISTENTE":
            detalle.append(ProductAuditDetail(
                indice_original=idx, modelo=modelo, sku=sku, clasificacion=clasificacion,
                errores=["El modo ADD no admite productos existentes (Modelo/SKU ya existen); usa EDIT o HYBRID."],
                puede_guardarse=False,
            ))
            continue

        for calc in ("norden", "avance", "vigente", "ftweb"):
            if row.get(calc) not in (None, ""):
                advertencias.append(f"Se recibió un valor para la columna calculada '{calc}'; se ignora y se recalcula.")

        if clasificacion == "EXISTENTE":
            existing_row = cache.rows[pos]  # type: ignore[index]
            existing_product = row_to_product(existing_row, column_map)
            excel_row = existing_row.excel_row
            n_orden_actual = None if existing_product.n_orden is None else str(existing_product.n_orden)
            avance_actual = existing_product.avance_actual
            vigente_actual = existing_product.vigente_actual
            ft_web_actual = existing_product.ft_web_actual

            cambios, change_warnings = change_detection_service.detect_changes(existing_product, column_map, row)
            advertencias.extend(change_warnings)

            merged_product = existing_product.model_copy(deep=True)
            change_detection_service.apply_changes(merged_product, cambios)

            if not cambios:
                clasificacion = "SIN_CAMBIOS"
        else:  # NUEVO
            merged_product = _build_synthetic_product(row)

        validation = validar_producto(merged_product)
        errores_campo_valor = 0
        if validation.total_errores > 0:
            for issue in validation.issues:
                if issue.bloqueante:
                    errores.append(issue.mensaje)
                    errores_campo_valor += 1
            if clasificacion == "NUEVO":
                clasificacion = "INVALIDO"

        avance_preview = calcular_avance_propuesto(merged_product)
        ft_web_preview = calcular_ft_web_propuesto(merged_product, avance_preview.avance_propuesto)

        vigente_calc = consultar_vigente(settings, merged_product.modelo)
        if vigente_calc.estado in ("NO_ENCONTRADO", "ERROR_FUENTE", "AMBIGUO"):
            errores.append(
                f"No se pudo determinar VIGENTE para el Modelo '{merged_product.modelo}' "
                f"(estado: {vigente_calc.estado}). Una carga real debe bloquearse en este caso."
            )
        vigente_propuesto = vigente_calc.estado_original or vigente_calc.estado

        detalle.append(ProductAuditDetail(
            indice_original=idx,
            modelo=None if merged_product.modelo is None else str(merged_product.modelo),
            sku=None if merged_product.sku is None else str(merged_product.sku),
            clasificacion=clasificacion, excel_row=excel_row,
            n_orden_actual=n_orden_actual, n_orden_propuesto=None,
            cambios=cambios, errores=errores, advertencias=advertencias,
            avance_actual=avance_actual, avance_propuesto=avance_preview.avance_propuesto,
            vigente_actual=vigente_actual, vigente_propuesto=vigente_propuesto,
            ft_web_actual=ft_web_actual, ft_web_propuesto=ft_web_preview.ft_web_propuesto,
            puede_guardarse=len(errores) == 0,
            # Solo productos existentes con cambios: un alta sin Campo/Valor
            # sigue bloqueada (el escritor de filas nuevas la revalida).
            bloqueado_solo_por_campo_valor=(
                clasificacion == "EXISTENTE" and errores_campo_valor > 0 and len(errores) == errores_campo_valor
            ),
        ))

    nuevos_indices = [i for i, d in enumerate(detalle) if d.clasificacion == "NUEVO"]
    if nuevos_indices:
        reservados = hybrid_service.reserve_norden(cache, column_map, len(nuevos_indices))
        for pos_en_detalle, numero in zip(nuevos_indices, reservados):
            detalle[pos_en_detalle] = detalle[pos_en_detalle].model_copy(
                update={"n_orden_propuesto": f"{numero} (provisional, no reservado)"}
            )

    resumen = _build_summary(detalle)
    manifest = _build_manifest(settings, modo, resumen, request)
    return AuditPreviewResponse(modo=modo, resumen=resumen, detalle=detalle, manifest=manifest)


def _build_summary(detalle: list[ProductAuditDetail]) -> AuditPreviewSummary:
    nuevos = sum(1 for d in detalle if d.clasificacion == "NUEVO")
    modificados = sum(1 for d in detalle if d.clasificacion == "EXISTENTE")
    sin_cambios = sum(1 for d in detalle if d.clasificacion == "SIN_CAMBIOS")
    existentes = modificados + sin_cambios
    conflictivos = sum(1 for d in detalle if d.clasificacion == "CONFLICTIVO")
    duplicados = sum(1 for d in detalle if d.clasificacion == "DUPLICADO_EN_CARGA")
    invalidos = sum(1 for d in detalle if d.clasificacion == "INVALIDO")
    bloqueantes = sum(len(d.errores) for d in detalle)
    advertencias = sum(len(d.advertencias) for d in detalle)
    celdas_modificadas = sum(1 for d in detalle for c in d.cambios if c.tipo_cambio == "MODIFICADO")
    celdas_borradas = sum(1 for d in detalle for c in d.cambios if c.tipo_cambio == "BORRADO")
    celdas_nuevas = sum(1 for d in detalle for c in d.cambios if c.tipo_cambio == "NUEVO_VALOR")
    puede_guardarse = bool(detalle) and all(d.puede_guardarse for d in detalle)
    requiere_revision = (
        not puede_guardarse and bool(detalle)
        and all(d.puede_guardarse or d.bloqueado_solo_por_campo_valor or d.clasificacion == "SIN_CAMBIOS" for d in detalle)
        and any(d.bloqueado_solo_por_campo_valor for d in detalle)
    )

    return AuditPreviewSummary(
        total_recibidos=len(detalle), nuevos=nuevos, existentes=existentes, modificados=modificados,
        sin_cambios=sin_cambios, conflictivos=conflictivos, duplicados=duplicados, invalidos=invalidos,
        bloqueantes=bloqueantes, advertencias=advertencias, celdas_modificadas=celdas_modificadas,
        celdas_borradas=celdas_borradas, celdas_nuevas=celdas_nuevas, puede_guardarse=puede_guardarse,
        requiere_revision=requiere_revision,
    )


def _build_manifest(settings: Settings, modo: str, resumen: AuditPreviewSummary, request: AuditPreviewRequest) -> OperationManifest:
    excel_health = integrity_service.check_source_health(settings.EXCEL_PATH, compute_hash=True)
    zk_health = integrity_service.check_source_health(settings.ZK_PATH, compute_hash=True)
    return OperationManifest(
        operation_id=uuid.uuid4().hex,
        batch_id=uuid.uuid4().hex,
        timestamp=datetime.now().isoformat(),
        user=request.usuario,
        mode=modo,  # type: ignore[arg-type]
        source_hash_before=excel_health.hash_sha256,
        source_size_before=excel_health.tamano_bytes,
        source_mtime_before=excel_health.fecha_modificacion,
        zk_hash=zk_health.hash_sha256,
        backup_path=None,
        temporary_path=None,
        products_received=resumen.total_recibidos,
        products_new=resumen.nuevos,
        products_updated=resumen.modificados,
        products_invalid=resumen.invalidos,
        cells_changed=resumen.celdas_modificadas,
        cells_deleted=resumen.celdas_borradas,
        validation_result="OK" if resumen.puede_guardarse else "CON_ERRORES",
        status="PREVIEW",
        error=None,
        source_hash_after=None,
    )


def preview_edit(settings: Settings, request: AuditPreviewRequest) -> AuditPreviewResponse:
    return _run_preview(settings, request, "EDIT")


def preview_add(settings: Settings, request: AuditPreviewRequest) -> AuditPreviewResponse:
    return _run_preview(settings, request, "ADD")


def preview_hybrid(settings: Settings, request: AuditPreviewRequest) -> AuditPreviewResponse:
    return _run_preview(settings, request, "HYBRID")
