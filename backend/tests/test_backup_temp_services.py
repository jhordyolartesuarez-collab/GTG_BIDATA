"""Categoría G (Etapa 3): backup y archivo temporal. SOLO fixtures en
`tmp_path` -- nunca se prueba contra backups reales ni contra el Excel real."""
from __future__ import annotations

import pytest

from app.services import backup_service, temp_file_service


def _make_fixture(path, content=b"contenido de prueba xlsm"):
    path.write_bytes(content)
    return path


# --- backup_service --------------------------------------------------------

def test_copia_exacta(tmp_path):
    source = _make_fixture(tmp_path / "origen.xlsm")
    result = backup_service.create_backup(source, tmp_path / "backups")
    assert result.verified is True
    assert result.backup_path.read_bytes() == source.read_bytes()


def test_hash_correcto(tmp_path):
    source = _make_fixture(tmp_path / "origen.xlsm")
    result = backup_service.create_backup(source, tmp_path / "backups")
    assert result.source_hash == result.backup_hash
    assert len(result.source_hash) == 64  # SHA-256 en hex


def test_nombre_incluye_fecha_hora(tmp_path):
    source = _make_fixture(tmp_path / "origen.xlsm")
    result = backup_service.create_backup(source, tmp_path / "backups")
    assert "_backup_" in result.backup_path.name
    assert result.backup_path.name.startswith("origen_backup_")


def test_colision_de_nombre_se_resuelve(tmp_path, monkeypatch):
    """Fuerza que el nombre 'timestamped' ya exista, para probar el manejo de colisión."""
    source = _make_fixture(tmp_path / "origen.xlsm")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    fixed_name = "origen_backup_20260101_000000_000000.xlsm"
    (backup_dir / fixed_name).write_bytes(b"backup previo, no debe sobrescribirse")

    monkeypatch.setattr(backup_service, "_timestamped_name", lambda src, n=0: fixed_name if n == 0 else f"{fixed_name}.{n}")
    result = backup_service.create_backup(source, backup_dir)
    assert result.backup_path.name != fixed_name
    assert (backup_dir / fixed_name).read_bytes() == b"backup previo, no debe sobrescribirse"  # intacto


def test_origen_inexistente_lanza_error(tmp_path):
    with pytest.raises(backup_service.BackupError):
        backup_service.create_backup(tmp_path / "no_existe.xlsm", tmp_path / "backups")


def test_falta_de_espacio_no_deja_backup_parcial(tmp_path, monkeypatch):
    source = _make_fixture(tmp_path / "origen.xlsm")
    backup_dir = tmp_path / "backups"

    def fake_copy2(_src, _dst):
        (tmp_path / "backups" / "origen_backup_parcial.xlsm").write_bytes(b"x")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup_service.shutil, "copy2", fake_copy2)
    with pytest.raises(backup_service.BackupError, match="No se pudo copiar"):
        backup_service.create_backup(source, backup_dir)


def test_cleanup_policy_preview_no_borra_nada(tmp_path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for i in range(5):
        (backup_dir / f"origen_backup_2026010{i}_000000_000000.xlsm").write_bytes(b"x")
    candidatos = backup_service.cleanup_policy_preview(backup_dir, keep_last=2)
    assert len(candidatos) == 3
    assert all(p.exists() for p in backup_service.list_backups(backup_dir))  # nada se borro


# --- temp_file_service -------------------------------------------------------

def test_nombre_temporal_valido():
    name = temp_file_service.build_temp_name("Información de datos técnicos", ".xlsm")
    assert name.endswith(".xlsm")
    assert "_tmp_" in name


def test_extension_invalida_rechazada():
    with pytest.raises(temp_file_service.TempFileError):
        temp_file_service.build_temp_name("archivo", ".exe")


def test_ruta_dentro_del_directorio_permitido(tmp_path):
    resolved = temp_file_service.resolve_within_allowed_dir(tmp_path, "archivo_tmp.xlsm")
    assert resolved.parent == tmp_path.resolve()


def test_path_traversal_bloqueado(tmp_path):
    with pytest.raises(temp_file_service.TempFileError, match="path traversal"):
        temp_file_service.resolve_within_allowed_dir(tmp_path, "../../fuera_del_directorio.xlsm")


def test_path_traversal_con_ruta_absoluta_bloqueado(tmp_path):
    otro_dir = tmp_path.parent / "otro_directorio_ajeno.xlsm"
    with pytest.raises(temp_file_service.TempFileError):
        temp_file_service.resolve_within_allowed_dir(tmp_path, str(otro_dir))


def test_validate_extension_ok(tmp_path):
    temp_file_service.validate_extension(tmp_path / "archivo.xlsm")
    temp_file_service.validate_extension(tmp_path / "archivo.xlsx")


def test_validate_extension_rechaza_otro_tipo(tmp_path):
    with pytest.raises(temp_file_service.TempFileError):
        temp_file_service.validate_extension(tmp_path / "archivo.txt")


def test_ensure_no_overwrite_permite_archivo_nuevo(tmp_path):
    temp_file_service.ensure_no_overwrite(tmp_path / "no_existe_todavia.xlsm")  # no debe lanzar


def test_ensure_no_overwrite_bloquea_archivo_existente(tmp_path):
    existente = tmp_path / "ya_existe.xlsm"
    existente.write_bytes(b"x")
    with pytest.raises(temp_file_service.TempFileError):
        temp_file_service.ensure_no_overwrite(existente)


def test_compute_hash(tmp_path):
    f = _make_fixture(tmp_path / "f.xlsm")
    assert len(temp_file_service.compute_hash(f)) == 64


def test_verify_can_open_archivo_zip_valido(tmp_path):
    import zipfile
    f = tmp_path / "valido.xlsm"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("a.txt", "contenido")
    assert temp_file_service.verify_can_open(f) is True


def test_verify_can_open_archivo_no_zip(tmp_path):
    f = _make_fixture(tmp_path / "invalido.xlsm", b"esto no es un zip")
    assert temp_file_service.verify_can_open(f) is False


def test_cleanup_borra_y_confirma(tmp_path):
    f = _make_fixture(tmp_path / "temporal.xlsm")
    assert temp_file_service.cleanup(f) is True
    assert not f.exists()
    assert temp_file_service.cleanup(f) is False  # ya no existe, no es error
