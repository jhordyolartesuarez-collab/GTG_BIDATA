"""GeminiApiDriver contra una API simulada (nunca la real durante pytest)."""
import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.exceptions import TogroupCopilotAdjuntoRechazadoError, TogroupCopilotUrlConversacionNoDisponibleError
from app.services import gemini_api_driver
from app.services.gemini_api_driver import GeminiApiDriver

CLAVE = "clave-secreta-de-prueba"


def _settings(tmp_path):
    return get_settings().model_copy(update={"DATA_DIR": tmp_path, "GEMINI_API_KEY": SecretStr(CLAVE)})


def _api(monkeypatch, status=200, texto="FICHA", fin="STOP", visto=None):
    def post(url, headers, json, timeout):
        if visto is not None:
            visto.append(json["contents"])
        cuerpo = {"candidates": [{"finishReason": fin, "content": {"parts": [{"text": "pensando", "thought": True}, {"text": texto}]}}]}
        if status != 200:
            cuerpo = {"error": {"message": f"fallo con {headers['x-goog-api-key']}"}}
        return httpx.Response(status, json=cuerpo)

    monkeypatch.setattr(gemini_api_driver.httpx, "post", post)
    monkeypatch.setattr(gemini_api_driver.time, "sleep", lambda _s: None)


def test_turno_reanudacion_y_borrado(tmp_path, monkeypatch):
    visto = []
    _api(monkeypatch, visto=visto)
    pdf = tmp_path / "manual.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    d.adjuntar_archivo(pdf)
    assert d.nombres_adjuntos_presentes() == ["manual.pdf"]
    d.enviar_prompt("hola")
    assert d.esperar_respuesta() == "FICHA"  # descarta el bloque de razonamiento
    url = d.url_actual()

    d2 = GeminiApiDriver(_settings(tmp_path))
    d2.abrir_chat(url)
    assert d2.esperar_mensaje_usuario()
    d2.enviar_prompt("corrige")
    d2.esperar_respuesta()
    assert [t["role"] for t in visto[-1]] == ["user", "model", "user"]  # la conversación se conserva
    assert "inline_data" in visto[-1][0]["parts"][0]  # y el adjunto del primer turno también

    d2.eliminar_chat(url)
    with pytest.raises(TogroupCopilotUrlConversacionNoDisponibleError):
        GeminiApiDriver(_settings(tmp_path)).abrir_chat(url)


def test_errores_no_filtran_la_clave_ni_aceptan_respuestas_cortadas(tmp_path, monkeypatch):
    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    d.enviar_prompt("x")
    _api(monkeypatch, status=403)
    with pytest.raises(RuntimeError) as exc:
        d.esperar_respuesta()
    assert CLAVE not in str(exc.value) and "403" in str(exc.value)
    _api(monkeypatch, fin="MAX_TOKENS")
    with pytest.raises(RuntimeError, match="MAX_TOKENS"):
        d.esperar_respuesta()


def test_adjunto_demasiado_grande_se_rechaza(tmp_path, monkeypatch):
    monkeypatch.setattr(gemini_api_driver, "_LIMITE_ADJUNTOS_BYTES", 3)
    pdf = tmp_path / "grande.pdf"
    pdf.write_bytes(b"1234")
    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    with pytest.raises(TogroupCopilotAdjuntoRechazadoError):
        d.adjuntar_archivo(pdf)
