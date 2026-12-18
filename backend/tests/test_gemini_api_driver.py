"""GeminiApiDriver contra una API simulada (nunca la real durante pytest)."""
import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.exceptions import TogroupCopilotAdjuntoRechazadoError, TogroupCopilotUrlConversacionNoDisponibleError
from app.services import gemini_api_driver
from app.services.gemini_api_driver import GeminiApiDriver

CLAVE = "clave-secreta-de-prueba"


FLASH, HYDROGEN = "gemini-3.5-flash-lite", "gemini-4-hydrogen"


@pytest.fixture(autouse=True)
def _cuotas_limpias():
    gemini_api_driver._sin_cuota.clear()
    yield
    gemini_api_driver._sin_cuota.clear()


def _settings(tmp_path, modelo=FLASH):
    return get_settings().model_copy(
        update={"DATA_DIR": tmp_path, "GEMINI_API_KEY": SecretStr(CLAVE), "GEMINI_MODEL": modelo})


def _cuota(cual):
    """429 de Google con el límite que se pasó."""
    return {"error": {"message": "quota", "details": [
        {"@type": "type.googleapis.com/google.rpc.Help", "links": []},
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
         "violations": [{"quotaId": f"GenerateRequests{cual}PerProjectPerModel-FreeTier"}]}]}}


def _api_por_modelo(monkeypatch, fallos):
    """`fallos[modelo]` = lista de (status, cuerpo) que responde antes de contestar bien. Devuelve los pedidos
    y las esperas."""
    pedidos, esperas = [], []

    def post(url, headers, json, timeout):
        modelo = url.split("/models/")[1].split(":")[0]
        pedidos.append(modelo)
        if fallos.get(modelo):
            status, cuerpo = fallos[modelo].pop(0)
            return httpx.Response(status, json=cuerpo)
        return httpx.Response(200, json={"candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": f"FICHA de {modelo}"}]}}]})

    monkeypatch.setattr(gemini_api_driver.httpx, "post", post)
    monkeypatch.setattr(gemini_api_driver.time, "sleep", esperas.append)
    return pedidos, esperas


def _ficha(d):
    d.nuevo_chat()
    d.enviar_prompt("x")
    return d.esperar_respuesta()


def test_sin_cuota_del_dia_sigue_flash_lite_y_no_vuelve_a_preguntar_hasta_manana(tmp_path, monkeypatch):
    pedidos, esperas = _api_por_modelo(monkeypatch, {HYDROGEN: [(429, _cuota("PerDay"))]})
    d = GeminiApiDriver(_settings(tmp_path, HYDROGEN))
    assert _ficha(d) == f"FICHA de {FLASH}" and d.modelo_usado == FLASH
    assert pedidos == [HYDROGEN, FLASH] and esperas == []  # sin esperar: hoy ya no se renueva
    _ficha(GeminiApiDriver(_settings(tmp_path, HYDROGEN)))  # otro worker también lo sabe
    assert pedidos[2:] == [FLASH]

    gemini_api_driver._sin_cuota[HYDROGEN] -= gemini_api_driver.timedelta(days=1)  # al día siguiente
    assert _ficha(d) == f"FICHA de {HYDROGEN}" and d.modelo_usado == HYDROGEN


def test_limite_por_minuto_espera_y_no_gasta_el_respaldo(tmp_path, monkeypatch):
    pedidos, esperas = _api_por_modelo(monkeypatch, {HYDROGEN: [(429, _cuota("PerMinute"))] * 2})
    d = GeminiApiDriver(_settings(tmp_path, HYDROGEN))
    assert _ficha(d) == f"FICHA de {HYDROGEN}"
    assert pedidos == [HYDROGEN] * 3 and esperas == [15, 45]
    assert gemini_api_driver._sin_cuota == {}


def test_saturado_pasa_solo_esa_ficha_al_respaldo(tmp_path, monkeypatch):
    pedidos, esperas = _api_por_modelo(monkeypatch, {HYDROGEN: [(503, {})] * 2})
    d = GeminiApiDriver(_settings(tmp_path, HYDROGEN))
    assert _ficha(d) == f"FICHA de {FLASH}"
    assert pedidos == [HYDROGEN, HYDROGEN, FLASH] and esperas == [15]
    assert _ficha(d) == f"FICHA de {HYDROGEN}"  # la siguiente vuelve a probar con el elegido


def test_si_fallan_los_dos_se_pausa_la_cola(tmp_path, monkeypatch):
    from app.core.exceptions import TogroupCopilotLimiteDiarioError

    pedidos, _ = _api_por_modelo(
        monkeypatch, {HYDROGEN: [(429, _cuota("PerDay"))], FLASH: [(429, _cuota("PerDay"))]})
    with pytest.raises(TogroupCopilotLimiteDiarioError, match="Flash Lite agotó su cuota"):
        _ficha(GeminiApiDriver(_settings(tmp_path, HYDROGEN)))
    assert pedidos == [HYDROGEN, FLASH]


def test_la_conversacion_sigue_con_el_otro_modelo(tmp_path, monkeypatch):
    _api_por_modelo(monkeypatch, {})
    d = GeminiApiDriver(_settings(tmp_path, HYDROGEN))
    _ficha(d)
    gemini_api_driver._sin_cuota[HYDROGEN] = gemini_api_driver._dia_cuota()
    d.enviar_prompt("corrige")
    assert d.esperar_respuesta() == f"FICHA de {FLASH}"
    assert [t["role"] for t in d._historial] == ["user", "model", "user", "model"]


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


def test_cuota_agotada_pausa_la_cola_sin_filtrar_la_clave(tmp_path, monkeypatch):
    from app.core.exceptions import TogroupCopilotLimiteDiarioError

    for status in (429, 503):  # cuota agotada / modelo saturado
        d = GeminiApiDriver(_settings(tmp_path))
        d.nuevo_chat()
        d.enviar_prompt("x")
        _api(monkeypatch, status=status)
        with pytest.raises(TogroupCopilotLimiteDiarioError) as exc:
            d.esperar_respuesta()
        assert CLAVE not in str(exc.value)
        # Sin navegador, el paso es lo único que muestra que avanza (estado_bridge lo expone).
        assert d.paso == "Esperando la respuesta de Gemini 3.5 Flash Lite (intento 4 de 4)"


def test_conexion_colgada_reintenta_y_si_no_vuelve_pausa_la_cola(tmp_path, monkeypatch):
    from app.core.exceptions import TogroupCopilotLimiteDiarioError

    _api(monkeypatch)
    responde, tiempos = gemini_api_driver.httpx.post, []

    def post(fallos):
        def _post(url, headers, json, timeout):
            tiempos.append(timeout)
            if len(tiempos) <= fallos:
                raise httpx.ConnectTimeout("handshake")
            return responde(url, headers, json, timeout)
        tiempos.clear()
        monkeypatch.setattr(gemini_api_driver.httpx, "post", _post)

    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    d.enviar_prompt("x")
    post(fallos=1)
    assert d.esperar_respuesta() == "FICHA" and len(tiempos) == 2
    # Abrir la conexión nunca espera lo que una respuesta: eso paraba toda la cola.
    assert tiempos[0].connect == 15 and tiempos[0].read > 100

    d.enviar_prompt("x")
    post(fallos=99)
    with pytest.raises(TogroupCopilotLimiteDiarioError, match="No se pudo conectar"):
        d.esperar_respuesta()
    assert len(tiempos) == 4


def test_respuesta_que_no_llega_no_se_reintenta_sola(tmp_path, monkeypatch):
    intentos = []

    def post(**_k):
        intentos.append(1)
        raise httpx.ReadTimeout("lenta")

    monkeypatch.setattr(gemini_api_driver.httpx, "post", lambda url, **k: post(**k))
    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    d.enviar_prompt("x")
    with pytest.raises(RuntimeError, match="ReadTimeout"):
        d.esperar_respuesta()
    assert len(intentos) == 1  # ya pudo haber salido


def test_pdf_grande_se_achica_en_memoria_sin_tocar_el_archivo(tmp_path, monkeypatch):
    import io
    import random

    from PIL import Image
    from pypdf import PdfReader

    ruido = Image.frombytes("RGB", (2400, 1800), random.Random(1).randbytes(2400 * 1800 * 3))
    pdf = tmp_path / "MODELO_UNIDO.pdf"
    ruido.save(pdf, "PDF", quality=95)
    original = pdf.read_bytes()
    monkeypatch.setattr(gemini_api_driver, "_UMBRAL_PDF_BYTES", len(original) // 3)

    achicado = gemini_api_driver.comprimir_pdf(original, len(original) // 3)
    assert len(achicado) <= len(original) // 3
    assert len(PdfReader(io.BytesIO(achicado)).pages) == 1

    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    d.adjuntar_archivo(pdf)
    assert pdf.read_bytes() == original  # el archivo en disco no se toca
    assert d._adjuntos[0][2] <= len(original) // 3
    # Lo que pypdf no entiende vuelve tal cual (después decide el límite de 14 MB).
    assert gemini_api_driver.comprimir_pdf(b"no es un pdf", 1) == b"no es un pdf"


def test_adjunto_demasiado_grande_se_rechaza(tmp_path, monkeypatch):
    monkeypatch.setattr(gemini_api_driver, "_LIMITE_ADJUNTOS_BYTES", 3)
    pdf = tmp_path / "grande.pdf"
    pdf.write_bytes(b"1234")
    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    with pytest.raises(TogroupCopilotAdjuntoRechazadoError):
        d.adjuntar_archivo(pdf)


def test_al_reanudar_los_adjuntos_previos_cuentan_para_el_tope(tmp_path, monkeypatch):
    """La auditoría por fotos adjunta un PDF más a una conversación que ya lleva el
    manual del primer envío: Gemini recibe todo junto. Se rechaza ANTES de enviar
    (la auditoría vuelve al humano) en vez de que la API lo corte ya enviado."""
    monkeypatch.setattr(gemini_api_driver, "_LIMITE_ADJUNTOS_BYTES", 1000)
    manual, fotos = tmp_path / "M_UNIDO.pdf", tmp_path / "M_FOTOS_EQUIPO.pdf"
    manual.write_bytes(b"%PDF" + b"x" * 696)
    fotos.write_bytes(b"%PDF" + b"y" * 396)

    d = GeminiApiDriver(_settings(tmp_path))
    d.nuevo_chat()
    d.adjuntar_archivo(manual)
    d.enviar_prompt("ficha")
    _api(monkeypatch, texto="AUDITORIA: ¿cuál?")
    d.esperar_respuesta()

    d.abrir_chat(d.url_actual())  # reanudación: el historial trae el manual en base64
    with pytest.raises(TogroupCopilotAdjuntoRechazadoError, match="ya le mandó a Gemini"):
        d.adjuntar_archivo(fotos)
    d.nuevo_chat()  # sin historial, el mismo PDF entra
    d.adjuntar_archivo(fotos)
