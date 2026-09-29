"""Solicitudes de cambio de descripción para WhatsApp (2026-09-29): nacen de
items LISTO con `descripcion_corregida`, se editan (y con ellas la ficha),
se marcan ENVIADA a mano y pasan a APLICADA solas cuando ZK coincide."""
from __future__ import annotations

import json

import pytest

from app.core.exceptions import DescripcionSolicitudNoEditableError
from app.services import descripcion_solicitud_service as ds
from app.services import history_db, zk_consulta_service
from tests.test_copilot_bridge_service import _item, _preparar_item_esperando_copilot, _settings
from tests.test_zk_consulta_service import build_zk


def _listo(settings, codigo, anterior, corregida):
    _preparar_item_esperando_copilot(settings, f"b-{codigo}", codigo, codigo)
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, f"b-{codigo}", codigo, estado="LISTO", descripcion_corregida=corregida,
            fuentes_json=json.dumps({"sku_ingresado": f"SKU-{codigo}", "descripcion": anterior}),
        )


def test_ciclo_completo(tmp_path):
    settings = _settings(tmp_path)
    build_zk(settings.ZK_PATH, total_zk_rows=[
        ["MOD-A", "1", "NUEVA A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["MOD-B", "2", "VIEJA B", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
    ], sistemas_rows=[])
    zk_consulta_service.invalidate_cache()
    _listo(settings, "MOD-A", "VIEJA A", "NUEVA A")  # ZK ya la trae -> APLICADA sola
    _listo(settings, "MOD-B", "VIEJA B", "NUEVA  B")
    _listo(settings, "MOD-C", "IGUAL", "igual")  # no cambió nada -> sin solicitud

    with history_db.session(settings.META_DB_PATH) as conn:
        (b,) = ds.listar(settings, conn)
        assert (b["modelo"], b["sku"], b["descripcion_anterior"], b["estado"]) == ("MOD-B", "SKU-MOD-B", "VIEJA B", "PENDIENTE")

        ds.editar(conn, b["id"], "  NUEVA   B2 ")
    assert _item(settings, "b-MOD-B", "MOD-B")["descripcion_corregida"] == "NUEVA B2"  # la ficha también

    with history_db.session(settings.META_DB_PATH) as conn:
        assert ds.listar(settings, conn)[0]["descripcion_nueva"] == "NUEVA B2"  # sincronizar no la pisa
        assert ds.marcar_enviadas(conn, [b["id"]], "JOLARTE") == 1
        (b,) = ds.listar(settings, conn)
        assert (b["estado"], b["enviada_por"]) == ("ENVIADA", "JOLARTE")
        with pytest.raises(DescripcionSolicitudNoEditableError):
            ds.editar(conn, b["id"], "otra")
