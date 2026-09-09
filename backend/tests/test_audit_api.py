"""Categoría F (Etapa 3): endpoints de auditoría previa vía TestClient.
Verifica explícitamente que ningún hash cambia y que no aparece ningún XLSM
nuevo fuera de temp/ (sección 22 del encargo)."""
from __future__ import annotations

import hashlib
from tests.conftest import EXCEL_ESPERADOS_EN_LA_RAIZ
from pathlib import Path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def test_preview_edit_endpoint(client, settings):
    r = client.post("/api/audit/preview-edit", json={"filas": [{"modelo": "241208", "sku": "10006"}]})
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["data"]["modo"] == "EDIT"
    assert body["data"]["manifest"]["status"] == "PREVIEW"


def test_preview_add_endpoint(client):
    r = client.post("/api/audit/preview-add", json={"filas": [{"modelo": "ZZZ-API-TEST", "sku": "888888"}]})
    assert r.status_code == 200
    assert r.json()["data"]["modo"] == "ADD"


def test_parse_tsv_endpoint_reconoce_encabezados_reales(client):
    """Etapa 6: diagnóstico de encabezados ANTES de correr la auditoría
    completa (usado por Agregar productos/Modo híbrido en el frontend)."""
    r = client.post("/api/audit/parse-tsv", json={"texto_pegado": "Modelo\tSku\tColumnaInventada\n241208\t10006\tX"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert "Modelo" in data["encabezados_reconocidos"]
    assert "Sku" in data["encabezados_reconocidos"]
    assert "ColumnaInventada" in data["encabezados_desconocidos"]
    assert data["cantidad_filas"] == 1


def test_parse_tsv_texto_vacio_reporta_criticas_faltantes(client):
    r = client.post("/api/audit/parse-tsv", json={"texto_pegado": ""})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["cantidad_filas"] == 0
    assert "Modelo" in data["encabezados_criticos_faltantes"]


def test_preview_hybrid_endpoint(client):
    r = client.post("/api/audit/preview-hybrid", json={"filas": [{"modelo": "241208", "sku": "10006"}]})
    assert r.status_code == 200
    assert r.json()["data"]["modo"] == "HYBRID"


def test_preview_texto_pegado(client):
    r = client.post("/api/audit/preview-edit", json={"texto_pegado": "Modelo\tSku\n241208\t10006"})
    assert r.status_code == 200
    assert r.json()["data"]["resumen"]["total_recibidos"] == 1


def test_preview_sin_datos_es_422(client):
    r = client.post("/api/audit/preview-edit", json={})
    assert r.status_code == 422


def test_hash_xlsm_no_cambia_tras_previews(client, settings):
    hash_antes = _sha256(settings.EXCEL_PATH)
    hash_zk_antes = _sha256(settings.ZK_PATH)

    client.post("/api/audit/preview-edit", json={"filas": [{"modelo": "241208", "sku": "10006"}]})
    client.post("/api/audit/preview-add", json={"filas": [{"modelo": "ZZZ-HASH-TEST", "sku": "777777"}]})
    client.post("/api/audit/preview-hybrid", json={"filas": [{"modelo": "241208", "sku": "10006"}]})

    assert _sha256(settings.EXCEL_PATH) == hash_antes
    assert _sha256(settings.ZK_PATH) == hash_zk_antes


def test_no_aparece_xlsm_nuevo_fuera_de_temp(settings):
    """Comprueba la raíz del proyecto: ningún .xlsm/.xlsx que no sea uno de los
    conocidos -- en particular, ninguno creado por los previews."""
    root = settings.PROJECT_ROOT
    en_raiz = {p.name for p in list(root.glob("*.xlsm")) + list(root.glob("*.xlsx"))}
    assert en_raiz == EXCEL_ESPERADOS_EN_LA_RAIZ


def test_no_existe_operacion_save_en_las_rutas_de_audit():
    import inspect
    import re

    from app.api.routes import audit as audit_routes

    source = inspect.getsource(audit_routes)
    codigo_sin_docstrings = re.sub(r'"""[\s\S]*?"""', "", source)
    assert ".save(" not in codigo_sin_docstrings
    assert "save_as" not in codigo_sin_docstrings


def test_no_existen_metodos_put_patch_delete_en_audit(client):
    spec = client.get("/openapi.json").json()
    for path, ops in spec["paths"].items():
        if path.startswith("/api/audit"):
            assert set(ops.keys()) == {"post"}
