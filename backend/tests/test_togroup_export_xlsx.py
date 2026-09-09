"""Exportación XLSX del lote (fase 2B.2, UNDÉCIMA PARTE).

Una columna INDEPENDIENTE por dato, texto plano y completo, sin HTML y sin
rutas del servidor. Medida y peso salen del Excel de TOGroup, nunca de
Copilot, y se exportan tal cual quedaron guardados.
"""
from __future__ import annotations

import io
from datetime import datetime

import openpyxl
import pytest

from app.services import history_db, togroup_pipeline_service as pipeline
from tests.test_copilot_bridge_service import _settings

ESPECIFICACIONES = "Exhibidor con soporte\nEstante de soporte\nValla del stand"
CHAT_URL = "https://m365.cloud.microsoft/chat/conversation/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


@pytest.fixture
def settings_con_lote(tmp_path):
    s = _settings(tmp_path)
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None,
            actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "21850", "modelo_resuelto": "PMST02B", "estado": "LISTO",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "21850", prompt_preparado=1, prompt_version="v2", preparado_en=ahora,
            fuentes_json='{"modelo": "PMST02B", "sku_ingresado": "21850", '
                         '"descripcion": "DISPLAY T2 - REPISA 90.5X35CM", "especificaciones": ["Exhibidor"], '
                         '"imagen": {"encontrada": true}, "manual": {"encontrada": false}, "observaciones": []}',
            especificaciones=ESPECIFICACIONES, aplicacion="Uso en exhibición.",
            recomendacion="Fijar a la pared.", observacion="NO APLICA",
            accesorios="2 brackets", empaque="Caja de carton",
            medida="91x38x11 cm", peso="3,05 kg",
            copilot_chat_url=CHAT_URL, copilot_intentos=1, copilot_execution_token="abc123",
            actualizado_at=ahora,
        )
    return s


def _hoja(settings):
    wb = openpyxl.load_workbook(io.BytesIO(pipeline.exportar_xlsx(settings, "b1")))
    return wb.active


def test_encabezados_una_columna_independiente_por_dato(settings_con_lote):
    ws = _hoja(settings_con_lote)
    encabezados = [c.value for c in ws[1]]
    assert encabezados == [
        "Codigo ingresado", "SKU", "Modelo", "Descripcion", "Estado scraping", "Estado Copilot",
        "Especificaciones", "Aplicacion", "Recomendacion", "Observacion", "Accesorios",
        "Empaque", "Medida", "Peso", "Auditoria pendiente", "Error", "Prompt version", "Chat ID",
    ]
    assert len(encabezados) == len(set(encabezados)), "ningún encabezado repetido"


def test_fila_pmst02b_completa_con_medida_y_peso_intactos(settings_con_lote):
    ws = _hoja(settings_con_lote)
    fila = dict(zip([c.value for c in ws[1]], [c.value for c in ws[2]]))
    assert fila["Codigo ingresado"] == "21850"
    assert fila["SKU"] == "21850"
    assert fila["Modelo"] == "PMST02B"
    assert fila["Descripcion"] == "DISPLAY T2 - REPISA 90.5X35CM"
    assert fila["Estado scraping"] == "Encontrado"
    assert fila["Estado Copilot"] == "Listo"
    assert fila["Medida"] == "91x38x11 cm"
    assert fila["Peso"] == "3,05 kg"
    assert fila["Prompt version"] == "v2"
    assert fila["Auditoria pendiente"] is None
    assert fila["Error"] is None


def test_los_saltos_de_linea_y_el_texto_completo_se_conservan(settings_con_lote):
    ws = _hoja(settings_con_lote)
    celda = ws.cell(row=2, column=7)
    assert celda.value == ESPECIFICACIONES  # completo, sin truncar
    assert celda.value.count("\n") == 2


def test_no_hay_html_ni_rutas_absolutas_en_ninguna_celda(settings_con_lote):
    ws = _hoja(settings_con_lote)
    for fila in ws.iter_rows(values_only=True):
        for valor in fila:
            if not isinstance(valor, str):
                continue
            assert "<" not in valor and "&nbsp;" not in valor, valor
            assert ":\\" not in valor and not valor.startswith("\\\\"), valor


def test_el_chat_se_exporta_como_identificador_sin_url_ni_credenciales(settings_con_lote):
    ws = _hoja(settings_con_lote)
    chat = ws.cell(row=2, column=18).value
    assert chat == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    assert "http" not in chat and "m365" not in chat


def test_una_url_base_no_se_exporta_como_si_fuera_una_conversacion(settings_con_lote):
    """TAC0501 quedó con la URL BASE (fase 2B.0, antes de la corrección 2):
    no tiene identificador de conversación y así se declara."""
    with history_db.session(settings_con_lote.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, "b1", "21850", copilot_chat_url="https://m365.cloud.microsoft/chat",
            actualizado_at=datetime.now().isoformat(),
        )
    assert _hoja(settings_con_lote).cell(row=2, column=18).value == "SIN CONVERSACION ESPECIFICA"


def test_el_archivo_generado_es_un_xlsx_valido_sin_formulas(settings_con_lote):
    contenido = pipeline.exportar_xlsx(settings_con_lote, "b1")
    assert contenido[:2] == b"PK"  # paquete OPC real
    ws = openpyxl.load_workbook(io.BytesIO(contenido)).active
    for fila in ws.iter_rows(values_only=True):
        for valor in fila:
            assert not (isinstance(valor, str) and valor.startswith("=")), valor
