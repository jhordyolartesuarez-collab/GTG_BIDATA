from __future__ import annotations

import time

import pytest

from app.core.exceptions import TogroupCopilotAdjuntoInvalidoError
from app.services import togroup_attachment_service as attach


def _settings_con_basura_ui(settings, tmp_path):
    pipeline_dir = tmp_path / "pipeline"
    basura_ui = pipeline_dir / "BASURA_UI"
    basura_ui.mkdir(parents=True)
    return settings.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir}), basura_ui


def test_resuelve_imagen_valida(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    (carpeta / "MOD1_A.jpg").write_bytes(b"contenido imagen")

    adjunto = attach.resolver_adjunto_seguro(
        s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.jpg",
        extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
    )
    assert adjunto.nombre == "MOD1_A.jpg"
    assert adjunto.tamano_bytes == len(b"contenido imagen")
    assert adjunto.sha256 is not None


def test_rechaza_path_traversal(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    (tmp_path / "pipeline" / "config.json").write_text("{}", encoding="utf-8")

    with pytest.raises(TogroupCopilotAdjuntoInvalidoError):
        attach.resolver_adjunto_seguro(
            s, modelo="MOD1", ruta_relativa="../config.json",
            extensiones_permitidas=attach.EXTENSIONES_MANUAL,
        )


def test_rechaza_extension_no_permitida(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    (carpeta / "MOD1_A.exe").write_bytes(b"x")

    with pytest.raises(TogroupCopilotAdjuntoInvalidoError):
        attach.resolver_adjunto_seguro(
            s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.exe",
            extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
        )


def test_rechaza_archivo_ausente(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    (basura_ui / "MOD1_ALLI").mkdir()

    with pytest.raises(TogroupCopilotAdjuntoInvalidoError):
        attach.resolver_adjunto_seguro(
            s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.jpg",
            extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
        )


def test_rechaza_adjunto_de_otro_modelo(settings, tmp_path):
    """Clarificación de seguridad: el archivo debe pertenecer al MISMO
    modelo del item -- nunca se mezcla una fuente de otro producto."""
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    (carpeta / "MOD2_A.jpg").write_bytes(b"x")  # nombre de OTRO modelo

    with pytest.raises(TogroupCopilotAdjuntoInvalidoError):
        attach.resolver_adjunto_seguro(
            s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD2_A.jpg",
            extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
        )


def test_acepta_adjunto_de_modelo_con_barra_guardado_con_u2215(settings, tmp_path):
    """Caso real TB20078-SP-14/15: en disco el "/" va como "∕" (U+2215) y antes se
    rechazaba como "de otro modelo". Sigue rechazando un modelo distinto."""
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "TB20078-SP-14∕15_ALLI"
    carpeta.mkdir()
    (carpeta / "TB20078-SP-14∕15_ALLI.pdf").write_bytes(b"x")
    (carpeta / "TB20078-SP-16_ALLI.pdf").write_bytes(b"x")

    adjunto = attach.resolver_adjunto_seguro(
        s, modelo="TB20078-SP-14/15", ruta_relativa="TB20078-SP-14∕15_ALLI/TB20078-SP-14∕15_ALLI.pdf",
        extensiones_permitidas=attach.EXTENSIONES_MANUAL,
    )
    assert adjunto.nombre == "TB20078-SP-14∕15_ALLI.pdf"
    with pytest.raises(TogroupCopilotAdjuntoInvalidoError):
        attach.resolver_adjunto_seguro(
            s, modelo="TB20078-SP-14/15", ruta_relativa="TB20078-SP-14∕15_ALLI/TB20078-SP-16_ALLI.pdf",
            extensiones_permitidas=attach.EXTENSIONES_MANUAL,
        )


def test_snapshot_incluye_los_campos_pedidos(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    (carpeta / "MOD1_A.jpg").write_bytes(b"x" * 10)
    adjunto = attach.resolver_adjunto_seguro(
        s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.jpg",
        extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
    )
    snapshot = attach.construir_snapshot_adjuntos("MOD1", [adjunto])
    assert snapshot["modelo"] == "MOD1"
    fila = snapshot["archivos"][0]
    assert fila["nombre"] == "MOD1_A.jpg"
    assert fila["tamano_bytes"] == 10
    assert fila["estado_carga"] == "PENDIENTE"
    assert fila["sha256"]


def test_toctou_detecta_archivo_sin_cambios(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    (carpeta / "MOD1_A.jpg").write_bytes(b"contenido")
    adjunto = attach.resolver_adjunto_seguro(
        s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.jpg",
        extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
    )
    assert attach.verificar_adjunto_sin_cambios(adjunto) is True


def test_toctou_detecta_archivo_modificado(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    ruta = carpeta / "MOD1_A.jpg"
    ruta.write_bytes(b"contenido original")
    adjunto = attach.resolver_adjunto_seguro(
        s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.jpg",
        extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
    )
    time.sleep(0.01)
    ruta.write_bytes(b"contenido MODIFICADO despues del snapshot, mas largo")

    assert attach.verificar_adjunto_sin_cambios(adjunto) is False


def test_toctou_detecta_archivo_borrado(settings, tmp_path):
    s, basura_ui = _settings_con_basura_ui(settings, tmp_path)
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    ruta = carpeta / "MOD1_A.jpg"
    ruta.write_bytes(b"contenido")
    adjunto = attach.resolver_adjunto_seguro(
        s, modelo="MOD1", ruta_relativa="MOD1_ALLI/MOD1_A.jpg",
        extensiones_permitidas=attach.EXTENSIONES_IMAGEN,
    )
    ruta.unlink()

    assert attach.verificar_adjunto_sin_cambios(adjunto) is False
