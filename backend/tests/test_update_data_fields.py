"""Catalogo de campos y clasificaciones de ACTUALIZAR DATA (fase 2026-08-27).

Casi todo aqui prueba funciones PURAS, sin Excel ni base de datos: la regla de
que se puede sincronizar y como se clasifica una diferencia no necesita leer un
archivo para comprobarse. Las dos pruebas que si tocan el libro real lo hacen en
solo lectura, para demostrar que el catalogo y el mapeo verificado no se han
separado.
"""
from __future__ import annotations

import pytest

from app.services import update_data_fields as cat
from app.services.zk_consulta_service import AUTHORIZED_FIELDS, CONSULTA_FIELD_SOURCES


# --------------------------------------------------------------------------
# 1. El catalogo no puede separarse del mapeo verificado
# --------------------------------------------------------------------------

def test_el_catalogo_cubre_exactamente_los_campos_autorizados():
    assert cat.ids_autorizados() == AUTHORIZED_FIELDS
    assert cat.ids_autorizados() == {nombre for nombre, _, _ in CONSULTA_FIELD_SOURCES}


def test_cada_campo_declara_el_mismo_origen_que_el_mapeo_verificado():
    for nombre, hoja, encabezado in CONSULTA_FIELD_SOURCES:
        definicion = cat.campo(nombre)
        assert (definicion.hoja_zk, definicion.encabezado_zk) == (hoja, encabezado)


def test_un_campo_fuera_del_catalogo_es_un_error_explicito():
    with pytest.raises(KeyError):
        cat.campo("aplicacion")
    with pytest.raises(KeyError):
        cat.campo("norden")


def test_las_columnas_calculadas_estan_documentadas_y_fuera_del_catalogo():
    assert set(cat.CALCULADAS) == {"norden", "avance", "vigente", "ftweb"}
    assert not (set(cat.CALCULADAS) & cat.ids_autorizados())


def test_resolver_catalogo_usa_el_libro_real_y_no_encabezados_escritos_a_mano(settings):
    from app.services.excel_reader import get_bd_productos_cache

    catalogo = cat.resolver_catalogo(get_bd_productos_cache(settings).column_map)
    por_id = {c["id"]: c for c in catalogo}
    assert len(catalogo) == 9
    # Encabezados y columnas REALES, comprobados en docs/UPDATE_DATA_FIELD_MAPPING.md.
    assert por_id["sku"]["encabezado_bd"] == "Sku"
    assert por_id["sku"]["columna_bd"] == "B"
    assert por_id["orden"]["columna_bd"] == "J"
    assert por_id["lnegocio"]["encabezado_zk"] == "MAQUINARIA", "el nombre en ZK no coincide con el destino"
    assert por_id["codigo_familia"]["hoja_zk"] == "SISTEMAS"
    assert por_id["descripcion"]["hoja_zk"] == "TOTAL_ZK"


def test_resolver_catalogo_denuncia_si_el_catalogo_y_el_mapeo_se_separan(settings, monkeypatch):
    from app.services.excel_reader import get_bd_productos_cache

    monkeypatch.setattr(
        cat, "CONSULTA_FIELD_SOURCES", CONSULTA_FIELD_SOURCES + (("inventado", "TOTAL_ZK", "X"),)
    )
    with pytest.raises(RuntimeError, match="no coinciden"):
        cat.resolver_catalogo(get_bd_productos_cache(settings).column_map)


# --------------------------------------------------------------------------
# 2. Politicas por campo
# --------------------------------------------------------------------------

def test_todos_los_campos_usan_la_politica_de_vacio_confirmada():
    """La regla del 2026-08-07: un vacio de ZK nunca borra un dato productivo."""
    for nombre in cat.ids_autorizados():
        assert cat.campo(nombre).politica_vacio == "EMPTY_DOES_NOT_OVERWRITE"


def test_sku_exige_confirmacion_propia_por_ser_identidad():
    assert cat.campo("sku").requiere_confirmacion is True


def test_solo_lnegocio_afecta_a_una_columna_calculada():
    """Comprobado leyendo los servicios: `ft_web_service` depende de L.NEGOCIO,
    y `avance_service` no depende de ninguno de los nueve."""
    con_efecto = {n for n in cat.ids_autorizados() if cat.campo(n).afecta}
    assert con_efecto == {"lnegocio"}
    assert cat.campo("lnegocio").afecta == ("CL",)


def test_orden_admite_quedar_vacio_y_los_demas_no():
    assert cat.campo("orden").puede_quedar_vacio is True
    assert cat.campo("sku").puede_quedar_vacio is False


# --------------------------------------------------------------------------
# 3. Clasificacion de celda
# --------------------------------------------------------------------------

def test_valores_iguales_no_son_cambio():
    d = cat.clasificar_celda("marca", "TOTAL", "TOTAL")
    assert d.clasificacion == "SIN_CAMBIOS"
    assert not d.seleccionable


def test_los_dos_vacios_no_son_cambio():
    d = cat.clasificar_celda("marca", None, None)
    assert d.clasificacion == "SIN_CAMBIOS"


def test_un_valor_realmente_distinto_se_propone():
    d = cat.clasificar_celda("marca", "SAFARI", "TOTAL")
    assert d.clasificacion == "ACTUALIZAR_DESDE_ZK"
    assert d.severidad == "MEDIA"
    assert d.seleccionable
    assert d.normalizacion_aplicada is None


def test_destino_vacio_con_valor_en_zk_se_propone():
    d = cat.clasificar_celda("codigo_familia", None, "0582")
    assert d.clasificacion == "DESTINO_VACIO_FUENTE_CON_VALOR"
    assert d.seleccionable


def test_un_vacio_de_zk_nunca_borra_y_lo_dice():
    d = cat.clasificar_celda("marca", "TOTAL", None)
    assert d.clasificacion == "DESTINO_CON_VALOR_FUENTE_VACIA"
    assert not d.seleccionable
    assert "nunca borra" in d.motivo


@pytest.mark.parametrize(
    "antes,despues,fragmento",
    [
        ("187", "0187", "ceros iniciales"),
        ("2", "02", "ceros iniciales"),
        ("0", "00", "Mismo numero"),
        ("TOTAL", "total", "mayusculas"),
        ("GUANTES ", "GUANTES", "espacios"),
    ],
)
def test_una_diferencia_de_forma_se_marca_y_se_explica(antes, despues, fragmento):
    """El 96% del volumen real. Se sigue proponiendo -- ZK es la autoridad de
    formato -- pero con etiqueta propia y explicando POR QUE es equivalente."""
    d = cat.clasificar_celda("codigo_familia", antes, despues)
    assert d.clasificacion == "VALORES_EQUIVALENTES_NORMALIZADOS"
    assert d.severidad == "BAJA"
    assert d.seleccionable, "se sigue proponiendo: ZK conserva el formato correcto"
    assert fragmento in d.normalizacion_aplicada


def test_una_diferencia_de_forma_nunca_se_oculta():
    """Seccion 9: no se puede tratar como SIN_CAMBIOS."""
    d = cat.clasificar_celda("codigo_familia", "187", "0187")
    assert d.clasificacion != "SIN_CAMBIOS"
    assert d.normalizacion_aplicada


def test_un_cambio_de_sku_es_sensible_y_no_se_preselecciona():
    d = cat.clasificar_celda("sku", "26183", "26184")
    assert d.clasificacion == "CAMBIO_SENSIBLE"
    assert d.severidad == "ALTA"
    assert not d.seleccionable, "la identidad no se reasigna sola"
    assert "identidad" in d.motivo


def test_un_cambio_de_lnegocio_es_sensible_pero_seleccionable():
    d = cat.clasificar_celda("lnegocio", "MAQUINARIA", "AUTOPARTES")
    assert d.clasificacion == "CAMBIO_SENSIBLE"
    assert d.seleccionable
    assert "CL" in d.motivo


@pytest.mark.parametrize(
    "kwargs,esperada",
    [
        ({"producto_bloqueado": True}, "BLOQUEADO"),
        ({"conflicto_identidad": True}, "CONFLICTO_DE_IDENTIDAD"),
        ({"fuente_ambigua": True}, "FUENTE_AMBIGUA"),
    ],
)
def test_los_estados_bloqueantes_ganan_a_cualquier_comparacion(kwargs, esperada):
    d = cat.clasificar_celda("marca", "SAFARI", "TOTAL", **kwargs)
    assert d.clasificacion == esperada
    assert d.severidad == "BLOQUEANTE"
    assert not d.seleccionable


def test_el_espacio_literal_de_orden_es_un_valor_no_un_vacio():
    """La formula de CONSULTA produce `" "` cuando ZK esta vacio. Tratarlo como
    vacio haria que ORDEN nunca se propusiera."""
    d = cat.clasificar_celda("orden", None, " ")
    assert d.clasificacion == "DESTINO_VACIO_FUENTE_CON_VALOR"
    assert d.seleccionable


# --------------------------------------------------------------------------
# 4. Clasificacion de identidad
# --------------------------------------------------------------------------

def test_modelo_y_sku_coinciden():
    clasificacion, bloquea = cat.clasificar_identidad(modelo_en_zk=True, sku_bd="26183", sku_zk="26183")
    assert clasificacion == "COINCIDENCIA_EXACTA"
    assert not bloquea


def test_modelo_coincide_pero_el_sku_difiere_bloquea():
    clasificacion, bloquea = cat.clasificar_identidad(modelo_en_zk=True, sku_bd="26183", sku_zk="99999")
    assert clasificacion == "MODELO_COINCIDE_SKU_DIFIERE"
    assert bloquea, "no se reasigna una identidad automaticamente"


def test_modelo_ausente_de_zk_no_bloquea_pero_se_reporta():
    clasificacion, bloquea = cat.clasificar_identidad(modelo_en_zk=False, sku_bd="1", sku_zk=None)
    assert clasificacion == "MODELO_NO_ENCONTRADO_EN_ZK"
    assert not bloquea, "no se modifica ni se borra nada; solo se muestra"


@pytest.mark.parametrize(
    "kwargs,esperada",
    [
        ({"colision_normalizacion": True}, "IDENTIDAD_AMBIGUA"),
        ({"modelo_duplicado_en_zk": True}, "MODELO_DUPLICADO_EN_ZK"),
        ({"sku_duplicado_en_zk": True}, "SKU_DUPLICADO_EN_ZK"),
    ],
)
def test_duplicados_y_colisiones_bloquean_la_clave(kwargs, esperada):
    clasificacion, bloquea = cat.clasificar_identidad(
        modelo_en_zk=True, sku_bd="1", sku_zk="1", **kwargs
    )
    assert clasificacion == esperada
    assert bloquea, "nunca se elige la primera coincidencia como haria un VLOOKUP"


def test_sin_sku_en_algun_lado_se_confirma_solo_por_modelo():
    clasificacion, bloquea = cat.clasificar_identidad(modelo_en_zk=True, sku_bd="26183", sku_zk=None)
    assert clasificacion == "COINCIDENCIA_MODELO_SKU"
    assert not bloquea


# --------------------------------------------------------------------------
# 5. CK -- VIGENTE
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "actual,estado,original,esperada,propuesto,bloquea",
    [
        ("VIGENTE", "VIGENTE", "VIGENTE", "SIN_CAMBIO", "VIGENTE", False),
        ("VIGENTE", "DESCONTINUADO", "DESCONTINUADO", "VIGENTE_A_DESCONTINUADO", "DESCONTINUADO", False),
        ("DESCONTINUADO", "VIGENTE", "VIGENTE", "DESCONTINUADO_A_VIGENTE", "VIGENTE", False),
        (None, "VIGENTE", "VIGENTE", "ESTADO_NUEVO", "VIGENTE", False),
        ("", "DESCONTINUADO", "DESCONTINUADO", "ESTADO_NUEVO", "DESCONTINUADO", False),
        ("LO QUE SEA", "VIGENTE", "VIGENTE", "ESTADO_NUEVO", "VIGENTE", False),
    ],
)
def test_transiciones_de_ck(actual, estado, original, esperada, propuesto, bloquea):
    assert cat.clasificar_ck(actual, estado, original) == (esperada, propuesto, bloquea)


@pytest.mark.parametrize(
    "estado,esperada",
    [
        ("ERROR_FUENTE", "NO_DETERMINADO"),
        ("NO_ENCONTRADO", "MODELO_NO_ENCONTRADO"),
        ("AMBIGUO", "AMBIGUO"),
    ],
)
def test_un_ck_que_no_se_puede_afirmar_bloquea_y_no_propone_nada(estado, esperada):
    clasificacion, propuesto, bloquea = cat.clasificar_ck("VIGENTE", estado, None)
    assert clasificacion == esperada
    assert propuesto is None, "nunca se inventa un VIGENTE"
    assert bloquea
    assert esperada in cat.CK_BLOQUEANTES


def test_ck_almacenado_nunca_gana_a_zk():
    """Si CK dice VIGENTE y ZK dice DESCONTINUADO, manda ZK."""
    _clasificacion, propuesto, _b = cat.clasificar_ck("VIGENTE", "DESCONTINUADO", "DESCONTINUADO")
    assert propuesto == "DESCONTINUADO"


def test_el_mismo_espacio_literal_en_los_dos_lados_no_es_un_cambio():
    """Fallo real encontrado al correr contra el libro productivo: 230 filas
    tienen el espacio literal de ORDEN en BD y ZK produce el mismo espacio.
    Como `" ".strip()` es vacio, caian en la rama de "destino vacio" y se
    proponian como cambio. Dos valores iguales no son un cambio."""
    d = cat.clasificar_celda("orden", " ", " ")
    assert d.clasificacion == "SIN_CAMBIOS"
    assert not d.seleccionable
