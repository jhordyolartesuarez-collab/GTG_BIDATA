"""Comparación, clasificación, mapeo y selección de ACTUALIZAR DATA
(sección 24 del encargo).

Ninguna prueba de este archivo escribe sobre los Excel reales. Las que
ejercitan escritura usan una COPIA aislada en `tmp_path` como destino y
`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` únicamente en un objeto
`Settings` en memoria -- el `.env` real nunca se toca.
"""
from __future__ import annotations

import shutil
import zipfile

import openpyxl
import pytest

from app.models.actualizar_data import SeleccionProducto
from app.models.audit import AuditPreviewRequest
from app.services import actualizar_data_service as ads
from app.services import audit_service, excel_reader, preview_service, safe_save_service
from app.services import vigente_service, zk_consulta_service
from app.utils import xlsx_package
from tests.test_zk_consulta_service import build_zk

BD_HEADERS_BASE = [
    "Modelo", "Sku", "Descripción Corta", "Marca", "CODIGO FAMILIA", "FAMILIA",
    "CODIGO SUB-FAMILIA", "SUB-FAMILIA", "L.NEGOCIO", "ORDEN",
    "Aplicación", "Recomendaciones", "Observaciones",
]


def _bd_headers() -> list[str]:
    """Encabezados mínimos que `build_column_map` acepta: los 13 simples, las
    31 parejas Campo/Valor, Carac1..6 + Valor.1..5 y las 4 calculadas."""
    headers = list(BD_HEADERS_BASE)
    for n in range(1, 32):
        headers += [f"Campo{n}", f"Valor{n}"]
    for n in range(1, 7):
        headers.append(f"Carac{n}")
        if n <= 5:
            headers.append(f"Valor.{n}")
    headers += ["N° ORDEN", "AVANCE", "VIGENTE", "FT. WEB"]
    return headers


def build_bd(path, productos: list[dict]):
    """XLSM sintético con la hoja BD_PRODUCTOS. `productos` usa nombres lógicos."""
    headers = _bd_headers()
    idx = {h: i for i, h in enumerate(headers)}
    logical_to_header = {
        "modelo": "Modelo", "sku": "Sku", "descripcion": "Descripción Corta", "marca": "Marca",
        "codigo_familia": "CODIGO FAMILIA", "familia": "FAMILIA",
        "codigo_subfamilia": "CODIGO SUB-FAMILIA", "subfamilia": "SUB-FAMILIA",
        "lnegocio": "L.NEGOCIO", "orden": "ORDEN", "observaciones": "Observaciones",
        "campo1": "Campo1", "valor1": "Valor1", "norden": "N° ORDEN",
    }
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BD_PRODUCTOS"
    ws.append(headers)
    for p in productos:
        row = [None] * len(headers)
        # Todo producto necesita al menos una pareja Campo/Valor completa.
        row[idx["Campo1"]] = p.get("campo1", "Potencia")
        row[idx["Valor1"]] = p.get("valor1", "1000W")
        for logical, value in p.items():
            header = logical_to_header.get(logical)
            if header:
                row[idx[header]] = value
        ws.append(row)
    wb.save(path)
    wb.close()
    return path


@pytest.fixture(autouse=True)
def _clean_caches():
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    ads.clear_analisis_cache()
    yield
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    ads.clear_analisis_cache()


@pytest.fixture
def sintetico(settings, tmp_path):
    """BD_PRODUCTOS y ZK sintéticos con un caso por clasificación."""
    bd = build_bd(tmp_path / "bd.xlsm", [
        # sin cambios: coincide en los 9 campos
        dict(modelo="IGUAL", sku="1", descripcion="A", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
        # un solo campo distinto (descripción)
        dict(modelo="UNCAMPO", sku="2", descripcion="VIEJA", marca="M", codigo_familia="0002",
             familia="F", codigo_subfamilia="02", subfamilia="S", lnegocio="MAQUINARIA", orden="02"),
        # ceros iniciales: número en BD, texto en ZK
        dict(modelo="CEROS", sku="3", descripcion="C", marca="M", codigo_familia=187,
             familia="F", codigo_subfamilia=1, subfamilia="S", lnegocio="MAQUINARIA", orden=4),
        # ZK vacío sobre BD con valor -> DATOS_ZK_INCOMPLETOS, nunca borra
        dict(modelo="SINSIST", sku="4", descripcion="D", marca="M", codigo_familia="0582",
             familia="F", codigo_subfamilia="12", subfamilia="S", lnegocio="MAQUINARIA", orden="05"),
        # no está en ZK
        dict(modelo="SOLOBD", sku="5", descripcion="E", marca="M", codigo_familia="0003",
             familia="F", codigo_subfamilia="03", subfamilia="S", lnegocio="OTROS", orden="06"),
        # BD vacío, ZK con valor -> NUEVO_VALOR
        dict(modelo="VACIOBD", sku="6", descripcion=None, marca="M", codigo_familia="0004",
             familia="F", codigo_subfamilia="04", subfamilia="S", lnegocio="OTROS", orden="07"),
        # duplicado en ZK
        dict(modelo="DUPZK", sku="7", descripcion="G", marca="M", codigo_familia="0005",
             familia="F", codigo_subfamilia="05", subfamilia="S", lnegocio="OTROS", orden="08"),
    ])
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["IGUAL", "1", "A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
            ["UNCAMPO", "2", "NUEVA", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
            ["CEROS", "3", "C", "M", "F", "S", "MAQUINARIA", "04", "VIGENTE"],
            ["SINSIST", "4", "D", "M", "F", "S", "MAQUINARIA", "05", "VIGENTE"],
            ["VACIOBD", "6", "NUEVA-DESC", "M", "F", "S", "OTROS", "07", "VIGENTE"],
            ["DUPZK", "7", "G", "M", "F", "S", "OTROS", "08", "VIGENTE"],
            ["dupzk", "7", "G2", "M", "F", "S", "OTROS", "08", "VIGENTE"],
            ["SOLOZK", "99", "SOLO EN ZK", "M", "F", "S", "OTROS", "09", "VIGENTE"],
        ],
        sistemas_rows=[
            ["IGUAL", "1", "0001", "F", "01", "S", "A", ""],
            ["UNCAMPO", "2", "0002", "F", "02", "S", "B", ""],
            ["CEROS", "3", "0187", "F", "01", "S", "C", ""],
            # SINSIST ausente a propósito
            ["VACIOBD", "6", "0004", "F", "04", "S", "F", ""],
            ["DUPZK", "7", "0005", "F", "05", "S", "G", ""],
        ],
    )
    return settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })


def _por_clave(analisis):
    return {p.clave: p for p in analisis.productos}


# ---------------------------------------------------------- clasificaciones

def test_coincidente_sin_cambios(sintetico):
    p = _por_clave(ads.analizar(sintetico))["IGUAL"]
    assert p.clasificacion == "COINCIDENTE_SIN_CAMBIOS"
    assert p.cambios_seleccionables == 0
    assert all(c.tipo_cambio == "SIN_CAMBIO" for c in p.campos)


def test_coincidente_con_cambios_un_solo_campo(sintetico):
    p = _por_clave(ads.analizar(sintetico))["UNCAMPO"]
    assert p.clasificacion == "COINCIDENTE_CON_CAMBIOS"
    assert p.cambios_seleccionables == 1
    cambio = next(c for c in p.campos if c.tipo_cambio != "SIN_CAMBIO")
    assert cambio.campo == "descripcion"
    assert (cambio.valor_antes, cambio.valor_despues) == ("VIEJA", "NUEVA")
    assert cambio.tipo_cambio == "MODIFICADO"


def test_comparacion_textual_estricta_detecta_ceros_iniciales(sintetico):
    """Decisión del usuario (2026-08-07): `187` (número en BD) y `'0187'`
    (texto en ZK) son DISTINTOS -- ZK es la autoridad de formato."""
    p = _por_clave(ads.analizar(sintetico))["CEROS"]
    assert p.clasificacion == "COINCIDENTE_CON_CAMBIOS"
    por_campo = {c.campo: c for c in p.campos}
    assert (por_campo["codigo_familia"].valor_antes, por_campo["codigo_familia"].valor_despues) == ("187", "0187")
    assert (por_campo["codigo_subfamilia"].valor_antes, por_campo["codigo_subfamilia"].valor_despues) == ("1", "01")
    assert (por_campo["orden"].valor_antes, por_campo["orden"].valor_despues) == ("4", "04")


def test_vacio_de_zk_nunca_borra_un_valor_existente(sintetico):
    """SINSIST está en TOTAL_ZK pero no en SISTEMAS: CODIGO FAMILIA y CODIGO
    SUB-FAMILIA no pueden resolverse. Se conserva el valor actual."""
    p = _por_clave(ads.analizar(sintetico))["SINSIST"]
    por_campo = {c.campo: c for c in p.campos}
    for nombre in ("codigo_familia", "codigo_subfamilia"):
        c = por_campo[nombre]
        assert c.tipo_cambio == "SIN_CAMBIO"
        assert c.seleccionable is False
        assert c.valor_despues is None
        assert c.valor_antes is not None  # el valor actual se muestra
        assert "conserva el valor actual" in (c.advertencia or "")
    assert p.clasificacion == "DATOS_ZK_INCOMPLETOS"
    assert any("SISTEMAS" in a for a in p.advertencias)


def test_solo_en_bd_productos_no_se_toca(sintetico):
    p = _por_clave(ads.analizar(sintetico))["SOLOBD"]
    assert p.clasificacion == "SOLO_EN_BD_PRODUCTOS"
    assert p.campos == []
    assert p.cambios_seleccionables == 0


def test_solo_en_zk_se_cuenta_y_no_se_agrega(sintetico):
    a = ads.analizar(sintetico)
    assert a.resumen.solo_en_zk == 1
    assert "SOLOZK" not in _por_clave(a)  # nunca se crea un producto nuevo


def test_bd_vacio_con_valor_en_zk_es_nuevo_valor(sintetico):
    p = _por_clave(ads.analizar(sintetico))["VACIOBD"]
    c = next(c for c in p.campos if c.campo == "descripcion")
    assert c.tipo_cambio == "NUEVO_VALOR"
    assert c.valor_antes is None and c.valor_despues == "NUEVA-DESC"
    assert c.seleccionable is True


def test_duplicado_en_zk_bloquea_la_clave_sin_elegir_coincidencia(sintetico):
    p = _por_clave(ads.analizar(sintetico))["DUPZK"]
    assert p.clasificacion in ("DUPLICADO_EN_ZK", "CONFLICTO_DE_NORMALIZACION")
    assert p.errores
    assert p.cambios_seleccionables == 0
    assert p.campos == []


def test_duplicado_en_bd_productos_bloquea_todas_las_filas(settings, tmp_path):
    bd = build_bd(tmp_path / "bd.xlsm", [
        dict(modelo="REPE", sku="1", descripcion="A", orden="01"),
        dict(modelo="REPE", sku="2", descripcion="B", orden="02"),
    ])
    zk = build_zk(tmp_path / "zk.xlsx",
                  [["REPE", "1", "Z", "M", "F", "S", "OTROS", "09", "VIGENTE"]], [])
    s = settings.model_copy(update={"EXCEL_PATH": bd, "ZK_PATH": zk,
                                    "META_DB_PATH": tmp_path / "m.sqlite3",
                                    "PRODUCTION_ROOT": None, "ENFORCE_PRODUCTION_PATH_GUARD": False})
    a = ads.analizar(s)
    afectados = [p for p in a.productos if p.clave == "REPE"]
    assert len(afectados) == 2
    assert all(p.clasificacion == "DUPLICADO_EN_BD_PRODUCTOS" and p.errores for p in afectados)


def test_conflicto_de_normalizacion_en_bd_bloquea(settings, tmp_path):
    """Dos Modelos con distinta caja colapsan en la misma clave."""
    bd = build_bd(tmp_path / "bd.xlsm", [
        dict(modelo="Mix", sku="1", descripcion="A", orden="01"),
        dict(modelo="MIX", sku="2", descripcion="B", orden="02"),
    ])
    zk = build_zk(tmp_path / "zk.xlsx", [["MIX", "1", "Z", "M", "F", "S", "OTROS", "09", "VIGENTE"]], [])
    s = settings.model_copy(update={"EXCEL_PATH": bd, "ZK_PATH": zk,
                                    "META_DB_PATH": tmp_path / "m.sqlite3",
                                    "PRODUCTION_ROOT": None, "ENFORCE_PRODUCTION_PATH_GUARD": False})
    a = ads.analizar(s)
    afectados = [p for p in a.productos if p.clave == "MIX"]
    assert all(p.clasificacion == "CONFLICTO_DE_NORMALIZACION" for p in afectados)


def test_orden_vacio_en_zk_propone_el_espacio_literal(settings, tmp_path):
    bd = build_bd(tmp_path / "bd.xlsm", [dict(modelo="SINORD", sku="1", descripcion="A", orden="99")])
    zk = build_zk(tmp_path / "zk.xlsx",
                  [["SINORD", "1", "A", None, None, None, None, None, "VIGENTE"]], [])
    s = settings.model_copy(update={"EXCEL_PATH": bd, "ZK_PATH": zk,
                                    "META_DB_PATH": tmp_path / "m.sqlite3",
                                    "PRODUCTION_ROOT": None, "ENFORCE_PRODUCTION_PATH_GUARD": False})
    p = _por_clave(ads.analizar(s))["SINORD"]
    orden = next(c for c in p.campos if c.campo == "orden")
    assert orden.valor_despues == " "
    assert orden.tipo_cambio == "MODIFICADO"  # '99' -> ' ' es un cambio real


# --------------------------------------------------- mapeo, campo por campo

@pytest.mark.parametrize("campo,zk_col_total,zk_col_sist,valor_zk", [
    ("sku", "SKU", None, "777"),
    ("descripcion", "NOMBRE", None, "DESCRIPCION ZK"),
    ("marca", "MARCA", None, "MARCA ZK"),
    ("familia", "FAMILIA", None, "FAMILIA ZK"),
    ("subfamilia", "SUB-FAMILIA", None, "SUBFAMILIA ZK"),
    ("lnegocio", "MAQUINARIA", None, "AUTOPARTES"),
    ("orden", "ORDEN", None, "42"),
    ("codigo_familia", None, "Cod_Familia", "0999"),
    ("codigo_subfamilia", None, "CodSub", "99"),
])
def test_cada_uno_de_los_nueve_campos_se_mapea_desde_su_origen(
    settings, tmp_path, campo, zk_col_total, zk_col_sist, valor_zk
):
    """Una prueba por campo (sección 24). El producto es idéntico salvo en el
    campo bajo prueba, así que solo ese debe proponer cambio."""
    base = dict(modelo="MAP", sku="1", descripcion="D", marca="M", codigo_familia="0001",
                familia="F", codigo_subfamilia="01", subfamilia="S",
                lnegocio="MAQUINARIA", orden="01")
    bd = build_bd(tmp_path / "bd.xlsm", [base])

    total = {"CODIGO": "MAP", "SKU": "1", "NOMBRE": "D", "MARCA": "M", "FAMILIA": "F",
             "SUB-FAMILIA": "S", "MAQUINARIA": "MAQUINARIA", "ORDEN": "01", "ESTADO": "VIGENTE"}
    sist = {"modelo": "MAP", "sku": "1", "Cod_Familia": "0001", "Familia": "F",
            "CodSub": "01", "SubFamilia": "S", "nombre": "D", "Ordenamiento": ""}
    if zk_col_total:
        total[zk_col_total] = valor_zk
    if zk_col_sist:
        sist[zk_col_sist] = valor_zk

    zk = build_zk(
        tmp_path / "zk.xlsx",
        [[total[h] for h in ["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA",
                             "MAQUINARIA", "ORDEN", "ESTADO"]]],
        [[sist[h] for h in ["modelo", "sku", "Cod_Familia", "Familia", "CodSub",
                            "SubFamilia", "nombre", "Ordenamiento"]]],
    )
    s = settings.model_copy(update={"EXCEL_PATH": bd, "ZK_PATH": zk,
                                    "META_DB_PATH": tmp_path / "m.sqlite3",
                                    "PRODUCTION_ROOT": None, "ENFORCE_PRODUCTION_PATH_GUARD": False})
    p = _por_clave(ads.analizar(s))["MAP"]
    cambios = [c for c in p.campos if c.tipo_cambio != "SIN_CAMBIO"]
    assert [c.campo for c in cambios] == [campo]
    assert cambios[0].valor_despues == valor_zk


# ------------------------------------------------------------- resumen/API

def test_resumen_cuenta_cada_clasificacion_y_los_campos(sintetico):
    r = ads.analizar(sintetico).resumen
    assert r.total_bd_productos == 7
    assert r.coincidentes_sin_cambios == 1
    assert r.solo_en_bd_productos == 1
    assert r.solo_en_zk == 1
    assert r.datos_zk_incompletos == 1
    assert r.celdas_con_cambio == r.celdas_seleccionables
    assert r.cambios_por_campo["descripcion"] >= 1
    assert set(r.cambios_por_campo) == ads.AUTHORIZED_FIELDS


def test_analisis_no_modifica_ningun_archivo(sintetico):
    import hashlib

    def h(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    antes = (h(sintetico.EXCEL_PATH), h(sintetico.ZK_PATH))
    ads.analizar(sintetico)
    assert (h(sintetico.EXCEL_PATH), h(sintetico.ZK_PATH)) == antes


def test_get_analisis_inexistente_falla_con_mensaje_util():
    with pytest.raises(ads.ActualizarDataError) as exc:
        ads.get_analisis("no-existe")
    assert "Analizar cambios" in str(exc.value)


# -------------------------------------------------------------- selección

def test_seleccion_produce_la_fila_completa_no_solo_los_campos_elegidos(sintetico):
    """Crítico: enviar una fila parcial haría que `change_detection_service`
    detectara BORRADO en toda columna omitida y la vaciara en el Excel."""
    a = ads.analizar(sintetico)
    filas, celdas, campos = ads.build_rows_from_selection(
        sintetico, a, [SeleccionProducto(clave="UNCAMPO", campos=["descripcion"])]
    )
    assert celdas == 1 and campos == ["descripcion"]
    fila = filas[0]
    assert fila["descripcion"] == "NUEVA"
    assert fila["modelo"] == "UNCAMPO"          # se conserva
    assert fila["campo1"] == "Potencia"          # columnas ajenas conservadas
    assert fila["valor1"] == "1000W"
    assert len(fila) > 80                         # la fila editable completa


def test_seleccion_nunca_incluye_columnas_calculadas(sintetico):
    a = ads.analizar(sintetico)
    filas, _c, _f = ads.build_rows_from_selection(
        sintetico, a, [SeleccionProducto(clave="UNCAMPO", campos=["descripcion"])]
    )
    for calculada in ("norden", "avance", "vigente", "ftweb"):
        assert calculada not in filas[0]


@pytest.mark.parametrize("prohibida", [
    "modelo", "norden", "avance", "vigente", "ftweb",
    "observaciones", "aplicacion", "recomendaciones", "campo1", "valor1", "carac1",
])
def test_columna_no_autorizada_es_rechazada(sintetico, prohibida):
    a = ads.analizar(sintetico)
    with pytest.raises(ads.ActualizarDataError) as exc:
        ads.build_rows_from_selection(
            sintetico, a, [SeleccionProducto(clave="UNCAMPO", campos=[prohibida])]
        )
    assert prohibida in str(exc.value)


def test_campo_sin_cambio_no_es_seleccionable(sintetico):
    a = ads.analizar(sintetico)
    with pytest.raises(ads.ActualizarDataError) as exc:
        ads.build_rows_from_selection(sintetico, a, [SeleccionProducto(clave="IGUAL", campos=["marca"])])
    assert "no es seleccionable" in str(exc.value)


def test_campo_con_zk_vacio_no_es_seleccionable(sintetico):
    """No se puede forzar el borrado de un valor que ZK no puede resolver."""
    a = ads.analizar(sintetico)
    with pytest.raises(ads.ActualizarDataError):
        ads.build_rows_from_selection(
            sintetico, a, [SeleccionProducto(clave="SINSIST", campos=["codigo_familia"])]
        )


def test_producto_bloqueado_no_puede_seleccionarse(sintetico):
    a = ads.analizar(sintetico)
    with pytest.raises(ads.ActualizarDataError) as exc:
        ads.build_rows_from_selection(sintetico, a, [SeleccionProducto(clave="DUPZK", campos=["descripcion"])])
    assert "bloqueado" in str(exc.value)


def test_producto_inexistente_en_el_analisis_es_rechazado(sintetico):
    a = ads.analizar(sintetico)
    with pytest.raises(ads.ActualizarDataError):
        ads.build_rows_from_selection(sintetico, a, [SeleccionProducto(clave="FANTASMA", campos=["descripcion"])])


def test_seleccion_de_varios_productos_y_varias_celdas(sintetico):
    a = ads.analizar(sintetico)
    filas, celdas, campos = ads.build_rows_from_selection(sintetico, a, [
        SeleccionProducto(clave="UNCAMPO", campos=["descripcion"]),
        SeleccionProducto(clave="CEROS", campos=["codigo_familia", "codigo_subfamilia", "orden"]),
    ])
    assert len(filas) == 2 and celdas == 4
    assert campos == ["codigo_familia", "codigo_subfamilia", "descripcion", "orden"]


def test_xlsm_cambiado_tras_el_analisis_bloquea(sintetico):
    a = ads.analizar(sintetico)
    with open(sintetico.EXCEL_PATH, "ab") as fh:
        fh.write(b"\x00")
    with pytest.raises(ads.ActualizarDataError) as exc:
        ads.build_rows_from_selection(sintetico, a, [SeleccionProducto(clave="UNCAMPO", campos=["descripcion"])])
    assert "PREVIEW_SOURCE_CHANGED" in str(exc.value)


def test_zk_cambiado_tras_el_analisis_bloquea(sintetico):
    a = ads.analizar(sintetico)
    with open(sintetico.ZK_PATH, "ab") as fh:
        fh.write(b"\x00")
    with pytest.raises(ads.ActualizarDataError) as exc:
        ads.build_rows_from_selection(sintetico, a, [SeleccionProducto(clave="UNCAMPO", campos=["descripcion"])])
    assert "PREVIEW_SOURCE_CHANGED" in str(exc.value)
    assert "ZK_ORDENAMIENTO" in str(exc.value)


# --------------------------------------------- escritura sobre copia aislada

@pytest.fixture
def copia_real(settings, tmp_path):
    """Copia AISLADA y SANEADA del XLSM real. Nunca se escribe sobre el original.

    El paquete se reensambla al copiarlo para que el origen de la prueba sea
    siempre un OPC coherente y con la forma textual que Power Query acepta,
    sea cual sea el estado de producción en ese momento. Sin este saneo la
    prueba mide el estado del archivo productivo en vez del comportamiento
    del código: el 2026-08-19 producción quedó con `<ns0:Types>` y eso hacía
    fallar la aserción de "solo cambia sheet1.xml", porque el escritor
    corregía además esa forma -- correctamente.
    """
    crudo = tmp_path / "crudo.xlsm"
    dest = tmp_path / "copia.xlsm"
    shutil.copy2(settings.EXCEL_PATH, crudo)
    xlsx_package.build_package_with_replacements(crudo, dest, {})
    assert xlsx_package.referencias_colgantes(dest) == []
    assert xlsx_package.incompatibilidades_de_forma(dest) == []
    crudo.unlink()
    zk_dest = tmp_path / "zk.xlsx"
    shutil.copy2(settings.ZK_PATH, zk_dest)
    return settings.model_copy(update={
        "EXCEL_PATH": dest, "ZK_PATH": zk_dest,
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "META_DB_PATH": tmp_path / "meta.sqlite3",
        "WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True,
        "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False, "LOCK_EXPIRE_SECONDS": 60,
    })


def _leer_fila(path, excel_row: int):
    """Fila `excel_row` de BD_PRODUCTOS. Usa UN solo iterador: crear uno nuevo
    para saltar el encabezado y otro para recorrer desplazaría la numeración."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_vba=True)
    try:
        rows = wb["BD_PRODUCTOS"].iter_rows(values_only=True)
        for numero, row in enumerate(rows, start=1):
            if numero == excel_row:
                return row
    finally:
        wb.close()
    raise AssertionError(f"La fila {excel_row} no existe en BD_PRODUCTOS.")


def _preview_desde_seleccion(s, seleccion, usuario="pytest"):
    a = ads.analizar(s, usuario=usuario)
    filas, celdas, _campos = ads.build_rows_from_selection(s, a, seleccion)
    req = AuditPreviewRequest(usuario=usuario, filas=filas)
    aud = audit_service.preview_edit(s, req)
    return preview_service.create_preview(s, req, aud), aud, celdas



def test_commit_escribe_solo_las_celdas_seleccionadas_y_conserva_el_vba(copia_real):
    """Ciclo completo sobre una copia real: el pipeline de escritura existente
    se reutiliza tal cual, no hay un segundo pipeline."""
    a = ads.analizar(copia_real, usuario="pytest")
    objetivo = next(p for p in a.productos if any(c.campo == "descripcion" and c.seleccionable for c in p.campos))
    seleccion = [SeleccionProducto(clave=objetivo.clave, campos=["descripcion"])]

    preview_id, aud, celdas = _preview_desde_seleccion(copia_real, seleccion)
    assert celdas == 1
    assert aud.resumen.celdas_borradas == 0, "ACTUALIZAR DATA nunca debe borrar una celda"
    assert aud.resumen.celdas_modificadas == 1

    from app.services import integrity_service
    hash_antes = integrity_service.compute_sha256(copia_real.EXCEL_PATH)

    result = safe_save_service.execute(
        copia_real, preview_id, source_path=copia_real.EXCEL_PATH,
        user="pytest", dry_run=False, allow_replace=True,
    )
    assert result.status == "COMPLETED"
    assert integrity_service.compute_sha256(copia_real.EXCEL_PATH) != hash_antes

    backup = copia_real.BACKUP_DIR / result.data["backup_path"].split("\\")[-1]
    with zipfile.ZipFile(backup) as zb, zipfile.ZipFile(copia_real.EXCEL_PATH) as zc:
        assert set(zb.namelist()) == set(zc.namelist())
        distintas = [n for n in zb.namelist() if zb.read(n) != zc.read(n)]
        assert distintas == ["xl/worksheets/sheet1.xml"]
        assert zb.read("xl/vbaProject.bin") == zc.read("xl/vbaProject.bin")


@pytest.fixture
def copia_prefijada(copia_real, tmp_path):
    """La misma copia aislada, con `[Content_Types].xml` en la forma
    `<ns0:Types xmlns:ns0="...">` en que quedó el XLSM productivo el
    2026-08-19 tras reserializarlo con ElementTree."""
    origen = copia_real.EXCEL_PATH
    with zipfile.ZipFile(origen) as z:
        entradas = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}
    ct = entradas["[Content_Types].xml"]
    entradas["[Content_Types].xml"] = (
        ct.replace(b"<Types xmlns=", b"<ns0:Types xmlns:ns0=")
        .replace(b"<Default", b"<ns0:Default")
        .replace(b"<Override", b"<ns0:Override")
        .replace(b"</Types>", b"</ns0:Types>")
    )
    with zipfile.ZipFile(origen, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, data in entradas.items():
            info = zipfile.ZipInfo(nombre, date_time=infos[nombre].date_time)
            info.compress_type = infos[nombre].compress_type
            z.writestr(info, data)
    assert xlsx_package.incompatibilidades_de_forma(origen)
    return copia_real


def test_commit_sobre_origen_con_ns0_corrige_ademas_content_types(copia_prefijada):
    """Regresión de la segunda incidencia del 2026-08-19.

    Si el origen trae `<ns0:Types>` -- XML válido, aceptado por ElementTree y
    por System.IO.Packaging, pero rechazado por Power Query con "No se
    encuentra la etiqueta Types requerida" -- el escritor debe corregir esa
    forma ADEMÁS de escribir la celda. Es el único caso en que
    `[Content_Types].xml` cambia legítimamente en un UPDATE, y el VBA sigue
    intacto byte a byte.
    """
    a = ads.analizar(copia_prefijada, usuario="pytest")
    objetivo = next(p for p in a.productos if any(c.campo == "descripcion" and c.seleccionable for c in p.campos))
    seleccion = [SeleccionProducto(clave=objetivo.clave, campos=["descripcion"])]
    preview_id, _aud, _celdas = _preview_desde_seleccion(copia_prefijada, seleccion)

    result = safe_save_service.execute(
        copia_prefijada, preview_id, source_path=copia_prefijada.EXCEL_PATH,
        user="pytest", dry_run=False, allow_replace=True,
    )
    assert result.status == "COMPLETED"

    backup = copia_prefijada.BACKUP_DIR / result.data["backup_path"].split("\\")[-1]
    with zipfile.ZipFile(backup) as zb, zipfile.ZipFile(copia_prefijada.EXCEL_PATH) as zc:
        assert set(zb.namelist()) == set(zc.namelist())
        distintas = sorted(n for n in zb.namelist() if zb.read(n) != zc.read(n))
        assert distintas == ["[Content_Types].xml", "xl/worksheets/sheet1.xml"]
        assert zb.read("xl/vbaProject.bin") == zc.read("xl/vbaProject.bin")
        assert b"ns0:" in zb.read("[Content_Types].xml"), "el respaldo conserva el origen tal cual"
        ct = zc.read("[Content_Types].xml")
        assert b"ns0:" not in ct
        assert ct[ct.find(b"?>") + 2:].lstrip().startswith(b"<Types")
    assert xlsx_package.incompatibilidades_de_forma(copia_prefijada.EXCEL_PATH) == []



def test_commit_escribe_ceros_iniciales_como_texto_y_no_toca_modelo_ni_norden(copia_real):
    a = ads.analizar(copia_real, usuario="pytest")
    objetivo = next(p for p in a.productos if any(c.campo == "orden" and c.seleccionable for c in p.campos))
    esperado = next(c.valor_despues for c in objetivo.campos if c.campo == "orden")
    fila = objetivo.excel_row

    # Los encabezados se localizan por el mapeo lógico, nunca por literal: el
    # encabezado real de Nº ORDEN lleva un carácter que no conviene incrustar.
    cm = excel_reader.get_bd_productos_cache(copia_real).column_map
    col = {name: cm.col(name) - 1 for name in ("modelo", "norden", "orden")}

    original = _leer_fila(copia_real.EXCEL_PATH, fila)
    modelo_antes, norden_antes = original[col["modelo"]], original[col["norden"]]
    assert original[col["orden"]] != esperado, "el valor ya estaba escrito: la prueba no probaría nada"

    preview_id, _aud, _c = _preview_desde_seleccion(
        copia_real, [SeleccionProducto(clave=objetivo.clave, campos=["orden"])]
    )
    result = safe_save_service.execute(
        copia_real, preview_id, source_path=copia_real.EXCEL_PATH,
        user="pytest", dry_run=False, allow_replace=True,
    )
    assert result.status == "COMPLETED"

    excel_reader.invalidate_cache()
    despues = _leer_fila(copia_real.EXCEL_PATH, fila)

    assert despues[col["orden"]] == esperado
    assert isinstance(despues[col["orden"]], str)      # texto, nunca número
    assert despues[col["modelo"]] == modelo_antes       # Modelo intacto
    assert despues[col["norden"]] == norden_antes       # Nº ORDEN intacto
