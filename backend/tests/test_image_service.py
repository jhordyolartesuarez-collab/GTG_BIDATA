"""Pruebas de app/services/image_service.py -- SIEMPRE contra carpetas
sintéticas en tmp_path, nunca contra los repositorios reales de OneDrive
(sección 38 del encargo: "Usa fixtures temporales. No modifiques
repositorios reales.")."""
from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.exceptions import InvalidSkuError
from app.services import image_service

PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
JPG_MAGIC = b"\xff\xd8\xff" + b"\x00" * 20


@pytest.fixture
def image_dirs(tmp_path):
    safari = tmp_path / "safari"
    autopartes = tmp_path / "autopartes"
    safari.mkdir()
    autopartes.mkdir()
    backup = safari / "_backup_originales"
    backup.mkdir()
    return safari, autopartes, backup


@pytest.fixture
def image_settings(tmp_path, image_dirs):
    safari, autopartes, _backup = image_dirs
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk,
        PRODUCT_IMAGES_SAFARI_DIR=safari, PRODUCT_IMAGES_AUTOPARTES_DIR=autopartes,
    )


def test_sku_valido_numerico_pasa(image_settings):
    assert image_service.validar_sku("24928") == "24928"


@pytest.mark.parametrize(
    "sku_malicioso",
    ["../24928", "24928/../../etc", "..\\24928", "/etc/passwd", "24928.png", "24928 (1)", "", "  ", "*"],
)
def test_sku_invalido_rechazado_path_traversal(image_settings, sku_malicioso):
    with pytest.raises(InvalidSkuError):
        image_service.validar_sku(sku_malicioso)


def test_imagen_png_encontrada(image_dirs, image_settings):
    safari, _autopartes, _backup = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "24928")
    assert result.status == "ENCONTRADA"
    assert result.content_type == "image/png"
    assert result.carpeta == "safari"
    assert result.path is not None and result.path.name == "24928.png"


def test_imagen_jpg_encontrada(image_dirs, image_settings):
    safari, _autopartes, _backup = image_dirs
    (safari / "555.jpg").write_bytes(JPG_MAGIC)
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "555")
    assert result.status == "ENCONTRADA"
    assert result.content_type == "image/jpeg"


def test_imagen_ausente(image_settings):
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "999999")
    assert result.status == "NO_ENCONTRADA"
    assert result.path is None


def test_imagen_de_cero_bytes(image_dirs, image_settings):
    """Hallazgo real de la auditoría: 234 archivos de 0 bytes en el
    repositorio -- deben distinguirse de una imagen real, nunca servirse."""
    safari, _autopartes, _backup = image_dirs
    (safari / "1111.png").write_bytes(b"")
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "1111")
    assert result.status == "VACIA"
    assert result.path is None


def test_archivo_ilegible_firma_no_coincide(image_dirs, image_settings):
    safari, _autopartes, _backup = image_dirs
    (safari / "2222.png").write_bytes(b"esto no es un PNG real, solo texto plano")
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "2222")
    assert result.status == "ILEGIBLE"
    assert result.path is None


def test_preferencia_autopartes_cuando_l_negocio_autopartes(image_dirs, image_settings):
    safari, autopartes, _backup = image_dirs
    (safari / "3333.png").write_bytes(PNG_MAGIC)
    (autopartes / "3333.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "3333", l_negocio="AUTOPARTES")
    assert result.carpeta == "autopartes"
    assert result.status == "AMBIGUA"
    assert result.advertencia is not None


def test_preferencia_safari_para_otras_lineas_de_negocio(image_dirs, image_settings):
    safari, autopartes, _backup = image_dirs
    (safari / "4444.png").write_bytes(PNG_MAGIC)
    (autopartes / "4444.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    for l_negocio in ("MERCHANDISING", "OTROS", "REPUESTOS", "MAQUINARIA", None):
        result = image_service.resolve_image(image_settings, "4444", l_negocio=l_negocio)
        assert result.carpeta == "safari"


def test_fallback_entre_carpetas_si_no_esta_en_la_prioritaria(image_dirs, image_settings):
    safari, autopartes, _backup = image_dirs
    (autopartes / "5555.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "5555", l_negocio="SAFARI_GENERICO")
    assert result.status == "ENCONTRADA"
    assert result.carpeta == "autopartes"


def test_no_ambiguo_cuando_solo_una_carpeta_tiene_el_sku(image_dirs, image_settings):
    safari, _autopartes, _backup = image_dirs
    (safari / "6666.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "6666")
    assert result.status == "ENCONTRADA"
    assert result.advertencia is None


def test_exclusion_de_backup_originales(image_dirs, image_settings):
    """Un SKU que SOLO existe en _backup_originales nunca debe encontrarse --
    esa subcarpeta nunca se consulta, sin importar lo que contenga."""
    _safari, _autopartes, backup = image_dirs
    (backup / "7777.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    result = image_service.resolve_image(image_settings, "7777")
    assert result.status == "NO_ENCONTRADA"


def test_carpetas_no_configuradas_no_falla(tmp_path):
    """PRODUCT_IMAGES_*_DIR ausentes (None) -- el servicio debe degradar a
    NO_ENCONTRADA, nunca lanzar una excepción no controlada."""
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=excel, ZK_PATH=zk)
    image_service.invalidate_cache()
    result = image_service.resolve_image(settings, "1")
    assert result.status == "NO_ENCONTRADA"


def test_cambio_de_mtime_invalida_cache(image_dirs, image_settings):
    import time

    safari, _autopartes, _backup = image_dirs
    path = safari / "8888.png"
    path.write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    first = image_service.resolve_image(image_settings, "8888")
    assert first.status == "ENCONTRADA"

    # Reemplaza el contenido por uno vacío -- simula el archivo cambiando en
    # disco sin que el proceso reinicie ni se llame invalidate_cache().
    time.sleep(0.02)
    path.write_bytes(b"")
    second = image_service.resolve_image(image_settings, "8888")
    assert second.status == "VACIA"


def test_cache_separada_por_sku_y_l_negocio(image_dirs, image_settings):
    safari, autopartes, _backup = image_dirs
    (safari / "9999.png").write_bytes(PNG_MAGIC)
    (autopartes / "9999.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()
    r_default = image_service.resolve_image(image_settings, "9999")
    r_autopartes = image_service.resolve_image(image_settings, "9999", l_negocio="AUTOPARTES")
    assert r_default.carpeta == "safari"
    assert r_autopartes.carpeta == "autopartes"


def test_dos_configuraciones_de_carpeta_no_se_contaminan(tmp_path):
    """Regresión (fase de endurecimiento SMB, 2026-08-06): antes de esta
    corrección, la clave de caché era solo `sku|l_negocio`, sin las carpetas
    configuradas -- dos `Settings` con `PRODUCT_IMAGES_SAFARI_DIR` distintos
    podían compartir una entrada para el mismo SKU, sirviendo la imagen de
    la configuración ANTERIOR en vez de resolver de nuevo."""
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")

    safari_a = tmp_path / "safari_a"
    safari_a.mkdir()
    (safari_a / "7777.png").write_bytes(PNG_MAGIC)
    settings_a = Settings(EXCEL_PATH=excel, ZK_PATH=zk, PRODUCT_IMAGES_SAFARI_DIR=safari_a)

    safari_b = tmp_path / "safari_b"
    safari_b.mkdir()  # SKU 7777 NO existe aquí -- config distinta, mismo SKU
    settings_b = Settings(EXCEL_PATH=excel, ZK_PATH=zk, PRODUCT_IMAGES_SAFARI_DIR=safari_b)

    image_service.invalidate_cache()
    r_a = image_service.resolve_image(settings_a, "7777")
    r_b = image_service.resolve_image(settings_b, "7777")
    assert r_a.status == "ENCONTRADA"
    assert r_b.status == "NO_ENCONTRADA"  # si compartieran caché, heredaría "ENCONTRADA" de A

    # Releer A después de B -- debe seguir encontrando la suya.
    r_a_otra_vez = image_service.resolve_image(settings_a, "7777")
    assert r_a_otra_vez.status == "ENCONTRADA"
    image_service.invalidate_cache()


def test_concurrencia_no_corrompe_resultados(image_dirs, image_settings):
    import concurrent.futures

    safari, _autopartes, _backup = image_dirs
    for n in range(20):
        (safari / f"{20000 + n}.png").write_bytes(PNG_MAGIC)
    image_service.invalidate_cache()

    def lookup(n):
        return image_service.resolve_image(image_settings, str(20000 + n))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lookup, range(20)))
    assert all(r.status == "ENCONTRADA" for r in results)
