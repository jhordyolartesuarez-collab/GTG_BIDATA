"""Categoría B (Etapa 3): detección de cambios. Usa datos reales de solo
lectura para el mapeo de columnas y productos sintéticos en memoria para los
valores -- ninguna prueba modifica el Excel."""
from __future__ import annotations

from tests.conftest import product_to_full_row

from app.services.change_detection_service import apply_changes, detect_changes
from app.services.excel_reader import get_bd_productos_cache


def test_sin_cambio(settings, make_product):
    product = make_product()
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    changes, warnings = detect_changes(product, column_map, proposed)
    assert changes == []
    assert warnings == []


def test_modificacion(settings, make_product):
    product = make_product()
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["aplicacion"] = "Aplicación nueva de prueba"
    changes, _ = detect_changes(product, column_map, proposed)
    assert len(changes) == 1
    assert changes[0].columna == "aplicacion"
    assert changes[0].tipo_cambio == "MODIFICADO"


def test_borrado_por_celda_vacia(settings, make_product):
    product = make_product()
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["observaciones"] = None
    changes, _ = detect_changes(product, column_map, proposed)
    assert len(changes) == 1
    assert changes[0].tipo_cambio == "BORRADO"
    assert changes[0].valor_propuesto is None
    assert changes[0].valor_anterior is not None  # el valor anterior se registra, pero no se conserva


def test_nuevo_valor(settings, make_product):
    product = make_product(marca=None)
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["marca"] = "MARCA NUEVA"
    changes, _ = detect_changes(product, column_map, proposed)
    assert any(c.columna == "marca" and c.tipo_cambio == "NUEVO_VALOR" for c in changes)


def test_diferencia_numero_texto_no_es_falso_positivo(settings, make_product):
    """orden=1 (int en Excel) vs '1' (texto pegado) debe verse como SIN_CAMBIO."""
    product = make_product(orden=1)
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["orden"] = "1"
    changes, _ = detect_changes(product, column_map, proposed)
    assert changes == []


def test_espacios_externos_no_generan_falso_cambio(settings, make_product):
    """La comparación usa strip() -- ' 220 V' vs '220 V' se considera SIN_CAMBIO,
    para evitar ruido por copiar/pegar con espacios accidentales al inicio/fin."""
    product = make_product()
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["aplicacion"] = f" {product.aplicacion} "
    changes, _ = detect_changes(product, column_map, proposed)
    assert changes == []


def test_columnas_calculadas_recibidas_generan_advertencia_y_se_ignoran(settings, make_product):
    product = make_product()
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["avance"] = "Falta todo"
    proposed["norden"] = "99999"
    changes, warnings = detect_changes(product, column_map, proposed)
    assert not any(c.columna in ("avance", "norden") for c in changes)
    assert len(warnings) == 2


def test_campo_valor_pair_modificado(settings, make_product):
    from tests.conftest import set_pair

    product = make_product()
    set_pair(product.especificaciones, 1, "Voltaje", "220V")
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["valor1"] = "110V"
    changes, _ = detect_changes(product, column_map, proposed)
    assert any(c.columna == "valor1" and c.tipo_cambio == "MODIFICADO" for c in changes)


def test_apply_changes_deja_producto_consistente(settings, make_product):
    product = make_product()
    column_map = get_bd_productos_cache(settings).column_map
    proposed = product_to_full_row(product)
    proposed["marca"] = "MARCA MODIFICADA"
    proposed["observaciones"] = None
    changes, _ = detect_changes(product, column_map, proposed)
    merged = product.model_copy(deep=True)
    apply_changes(merged, changes)
    assert merged.marca == "MARCA MODIFICADA"
    assert merged.observaciones is None
    assert merged.descripcion == product.descripcion  # sin cambio, se preserva
