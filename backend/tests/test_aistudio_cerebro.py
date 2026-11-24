"""Cerebro de IA elegible en caliente (Copilot / Google AI Studio) -- sin Chrome real."""
import pytest

from app.core.exceptions import TogroupCopilotNoConfiguradoError
from app.services import copilot_bridge_service as bridge
from app.services.aistudio_selenium_driver import AiStudioSeleniumDriver, es_url_prompt
from tests.test_copilot_bridge_service import _reset_bridge_workers, _settings


def test_cada_adjunto_sube_solo_su_archivo(tmp_path):
    """El input de AI Studio es `multiple`: WebDriver acumula archivos entre
    send_keys y AI Studio resubía los anteriores (A.jpg dos veces)."""
    pasos = []

    class Input:
        def send_keys(self, ruta):
            pasos.append(("send_keys", ruta))

    class Navegador:
        def find_elements(self, *_):
            return [Input()]

        def execute_script(self, js, *_):
            pasos.append(("vaciar", js))

    driver = AiStudioSeleniumDriver(_settings(tmp_path))
    driver._webdriver = Navegador()
    driver.adjuntar_archivo(tmp_path / "A.jpg")
    driver.adjuntar_archivo(tmp_path / "UNIDO.pdf")
    assert [p[0] for p in pasos] == ["vaciar", "send_keys", "vaciar", "send_keys"]
    assert "value = ''" in pasos[0][1]


@pytest.fixture(autouse=True)
def _limpio():
    _reset_bridge_workers()
    yield
    _reset_bridge_workers()


def test_url_de_prompt_guardado():
    assert es_url_prompt("https://aistudio.google.com/prompts/1AbCdEfGhIjKlMnOpQrStUvWxYz012345")
    assert not es_url_prompt("https://aistudio.google.com/prompts/new_chat")
    assert not es_url_prompt("https://aistudio.google.com/library")
    assert not es_url_prompt("https://evil.example/prompts/1AbCdEfGhIjKlMnOpQrStUvWxYz012345")
    assert not es_url_prompt("http://aistudio.google.com/prompts/1AbCdEfGhIjKlMnOpQrStUvWxYz012345")


def test_cada_conversacion_vuelve_a_su_cerebro():
    assert bridge._cerebro_de_url("https://aistudio.google.com/prompts/abc") == "aistudio"
    assert bridge._cerebro_de_url("https://m365.cloud.microsoft/chat/conversation/x") == "copilot"
    assert bridge._cerebro_de_url("gemini://abc") == "gemini"


def test_cambiar_cerebro_y_driver_del_cerebro_pedido(tmp_path, monkeypatch):
    settings = _settings(tmp_path, AISTUDIO_CHROME_PROFILE_DIR=tmp_path / "perfil-aistudio")
    assert bridge.cerebro_activo(settings) == "copilot"  # sin elegir: AI_BRAIN del .env

    creados, cerrados = [], []

    class Fake:
        def __init__(self, s):
            creados.append((s.AI_BRAIN, s.AISTUDIO_CHROME_PROFILE_DIR))

        def abrir_sesion(self):
            pass

        def cerrar(self):
            cerrados.append(True)

    monkeypatch.setattr(bridge, "_crear_driver", Fake)
    bridge._abrir_driver(settings, 0)
    assert bridge.cambiar_cerebro(settings, "aistudio", "qa")["cerebro"] == "aistudio"
    bridge._abrir_driver(settings, 0)  # el de Copilot se cierra y se abre AI Studio
    bridge._abrir_driver(settings, 1)  # worker 1: perfil hermano propio
    bridge._abrir_driver(settings, 0, bridge._cerebro_de_url("https://m365.cloud.microsoft/chat/conversation/x"))
    assert creados == [
        ("copilot", tmp_path / "perfil-aistudio"),
        ("aistudio", tmp_path / "perfil-aistudio"),
        ("aistudio", tmp_path / "perfil-aistudio_w1"),
        ("copilot", tmp_path / "perfil-aistudio"),
    ]
    assert len(cerrados) == 2


def test_no_se_elige_un_cerebro_sin_perfil(tmp_path):
    settings = _settings(tmp_path)  # sin AISTUDIO_CHROME_PROFILE_DIR
    with pytest.raises(TogroupCopilotNoConfiguradoError):
        bridge.cambiar_cerebro(settings, "aistudio", "qa")
    assert bridge.cerebro_activo(settings) == "copilot"
