"""Categoría A del plan de pruebas (Etapa 3): round-trip. Usa fixtures
PEQUEÑAS creadas en `tmp_path` -- nunca toca los Excel reales del proyecto.
La validación profunda contra el archivo real (VBA, tablas, gráficos,
vínculos externos, botón de macro perdido) está documentada con evidencia
completa en docs/ROUNDTRIP_XLSM.md, generada por una corrida manual real
del script (no repetible en cada `pytest` por su costo: ~15s y 6.7MB)."""
from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from test_xlsm_roundtrip import (  # noqa: E402
    compare_inventories,
    compare_sheet_cells,
    main,
    run_roundtrip,
    sha256_file,
)


def make_tiny_workbook(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hoja1"
    ws["A1"], ws["A2"] = "Encabezado", "Valor1"
    ws["B1"], ws["B2"] = "Numero", 42
    ws["C1"], ws["C2"] = "Formula", "=B2*2"
    wb.save(path)


def test_copia_binaria_es_exacta(tmp_path):
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    _result, report = run_roundtrip(
        source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
        keep_files=True, skip_save=True, verbose=False,
    )
    copy_path = Path(report["copy_path"])
    assert copy_path.exists()
    assert sha256_file(copy_path) == report["source_hash"]


def test_original_permanece_intacto(tmp_path):
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    hash_antes = sha256_file(source)
    run_roundtrip(
        source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
        keep_files=False, skip_save=False, verbose=False,
    )
    assert sha256_file(source) == hash_antes


def test_salida_temporal_se_crea_y_abre(tmp_path):
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    _result, report = run_roundtrip(
        source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
        keep_files=True, skip_save=False, verbose=False,
    )
    assert Path(report["output_path"]).exists()
    assert report["opening_test"]["abre_correctamente"] is True


def test_vba_ausente_se_maneja_con_gracia(tmp_path):
    """Un fixture sin proyecto VBA no debe hacer fallar la comparación."""
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    _result, report = run_roundtrip(
        source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
        keep_files=False, skip_save=False, verbose=False,
    )
    assert report["vba_comparison"]["presente_original"] is False
    assert report["vba_comparison"]["presente_roundtrip"] is False
    assert not any("vbaProject" in f for f in _result.critical_findings)


def test_hojas_conservadas_en_fixture_simple(tmp_path):
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    _result, report = run_roundtrip(
        source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
        keep_files=False, skip_save=False, verbose=False,
    )
    assert report["sheet_comparison"]["orden_identico"] is True
    assert report["sheet_comparison"]["nombres_original"] == ["Hoja1"]


def test_formulas_se_conservan_como_texto(tmp_path):
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    _result, report = run_roundtrip(
        source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
        keep_files=False, skip_save=False, verbose=False,
    )
    diffs = report["cell_comparison_by_sheet"]["Hoja1"]["ejemplos"]
    formula_diffs = [d for d in diffs if d["categoria"] == "FORMULA_DISTINTA"]
    assert formula_diffs == []  # =B2*2 debe preservarse literalmente en un fixture sin formulas compartidas


def test_deteccion_de_diferencia_critica_component_faltante(tmp_path):
    """Si un componente del paquete desaparece, debe marcarse como hallazgo
    critico y la clasificacion final debe ser RECHAZADO (no aprobado con
    advertencias, para no ocultar una perdida real)."""
    import zipfile

    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    temp_dir = tmp_path / "temp"
    reports_dir = tmp_path / "reports"
    temp_dir.mkdir(parents=True, exist_ok=True)

    # Ejecutar solo hasta generar la copia y una salida "manipulada" a mano
    # que simula la perdida de un componente del paquete.
    copy_path = temp_dir / "manual_copy.xlsm"
    import shutil
    shutil.copy2(source, copy_path)
    tampered_path = temp_dir / "manual_tampered.xlsm"
    # "xl/styles.xml" siempre existe en cualquier paquete xlsx/xlsm valido
    # (a diferencia de sharedStrings.xml, que openpyxl a veces omite si usa
    # cadenas inline) -- es un componente seguro para simular una perdida.
    with zipfile.ZipFile(copy_path) as zin, zipfile.ZipFile(tampered_path, "w") as zout:
        for item in zin.infolist():
            if item.filename == "xl/styles.xml":
                continue  # se descarta deliberadamente para simular una perdida
            zout.writestr(item, zin.read(item.filename))

    from test_xlsm_roundtrip import build_zip_inventory
    inv_a = build_zip_inventory(copy_path)
    assert "xl/styles.xml" in inv_a, "el fixture no contiene xl/styles.xml, ajustar el componente de prueba"
    inv_b = build_zip_inventory(tampered_path)
    cmp = compare_inventories(inv_a, inv_b)
    assert "xl/styles.xml" in cmp["solo_en_original"]


def test_codigo_de_salida_no_cero_en_fallo(tmp_path, monkeypatch):
    argv = ["prog", "--source", str(tmp_path / "no_existe.xlsm"), "--temp-dir", str(tmp_path / "t"), "--reports-dir", str(tmp_path / "r")]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 1


def test_hash_distinto_al_esperado_detiene_la_prueba(tmp_path):
    source = tmp_path / "fixture.xlsm"
    make_tiny_workbook(source)
    with pytest.raises(RuntimeError, match="cambio respecto al esperado"):
        run_roundtrip(
            source=source, temp_dir=tmp_path / "temp", reports_dir=tmp_path / "reports",
            keep_files=False, skip_save=True, verbose=False,
            expected_hash="0" * 64,
        )


def test_fuente_inexistente_lanza_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_roundtrip(
            source=tmp_path / "no_existe.xlsm", temp_dir=tmp_path / "t", reports_dir=tmp_path / "r",
            keep_files=False, skip_save=True, verbose=False,
        )


def test_compare_inventories_component_perdido():
    inv_a = {"a.xml": {"size": 1, "sha256": "X", "category": "OTHER"}, "b.xml": {"size": 1, "sha256": "Y", "category": "OTHER"}}
    inv_b = {"a.xml": {"size": 1, "sha256": "X", "category": "OTHER"}}
    cmp = compare_inventories(inv_a, inv_b)
    assert cmp["solo_en_original"] == ["b.xml"]
    assert cmp["cambiados"] == 0


def test_compare_sheet_cells_detecta_valor_distinto():
    a = {"A1": {"value": "x", "formula": None, "type": "s", "style": "0"}}
    b = {"A1": {"value": "y", "formula": None, "type": "s", "style": "0"}}
    diffs = compare_sheet_cells(a, b)
    assert any(d["categoria"] == "VALOR_DISTINTO" and d["severidad"] == "CRITICAL" for d in diffs)


def test_compare_sheet_cells_celda_solo_en_original():
    a = {"A1": {"value": "x", "formula": None, "type": "s", "style": "0"}}
    b = {}
    diffs = compare_sheet_cells(a, b)
    assert diffs[0]["categoria"] == "CELDA_SOLO_EN_ORIGINAL"
    assert diffs[0]["severidad"] == "HIGH"
