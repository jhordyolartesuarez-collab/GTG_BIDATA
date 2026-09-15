from __future__ import annotations

from app.services.copilot_url_utils import es_url_conversacion_especifica, id_conversacion

_UUID = "67f18a66-e868-458e-972d-741ff2d9fff2"
_URL_VALIDA = f"https://m365.cloud.microsoft/chat/conversation/{_UUID}"


def test_url_valida():
    assert es_url_conversacion_especifica(_URL_VALIDA) is True


def test_url_valida_con_slash_final():
    assert es_url_conversacion_especifica(_URL_VALIDA + "/") is True


def test_url_base_sin_conversacion_rechazada():
    assert es_url_conversacion_especifica("https://m365.cloud.microsoft/chat") is False


def test_url_vacia_o_none_rechazada():
    assert es_url_conversacion_especifica("") is False
    assert es_url_conversacion_especifica(None) is False


def test_host_distinto_rechazado():
    assert es_url_conversacion_especifica(f"https://evil.example.com/chat/conversation/{_UUID}") is False


def test_scheme_distinto_rechazado():
    assert es_url_conversacion_especifica(f"http://m365.cloud.microsoft/chat/conversation/{_UUID}") is False


def test_uuid_invalido_rechazado():
    assert es_url_conversacion_especifica("https://m365.cloud.microsoft/chat/conversation/no-es-un-uuid") is False


def test_uuid_sin_guiones_rechazado():
    sin_guiones = _UUID.replace("-", "")
    assert es_url_conversacion_especifica(f"https://m365.cloud.microsoft/chat/conversation/{sin_guiones}") is False


def test_query_params_rechazados():
    assert es_url_conversacion_especifica(_URL_VALIDA + "?fromcode=abc") is False


def test_query_es_ssr_aceptada():
    """`?es=SSR` lo agrega Microsoft del lado de la SPA -- confirmado por
    envío real controlado, 2026-09-08. Único query string aceptado."""
    assert es_url_conversacion_especifica(_URL_VALIDA + "?es=SSR") is True


def test_query_desconocida_con_misma_clave_rechazada():
    """No se abre la validación a cualquier valor de `es` -- solo el
    literal `SSR` confirmado."""
    assert es_url_conversacion_especifica(_URL_VALIDA + "?es=otro") is False


def test_fragment_rechazado():
    assert es_url_conversacion_especifica(_URL_VALIDA + "#seccion") is False


def test_contaminacion_html_rechazada():
    """El texto puede llegar contaminado si alguna vez se leyera de un
    atributo/anchor por error -- nunca debe aceptarse."""
    for contaminado in (
        f'<a href="{_URL_VALIDA}">link</a>',
        f"{_URL_VALIDA} ",
        f" {_URL_VALIDA}",
        f"{_URL_VALIDA}.",
        f"{_URL_VALIDA}\n",
        f'href="{_URL_VALIDA}"',
    ):
        assert es_url_conversacion_especifica(contaminado) is False


def test_url_de_otra_conversacion_no_coincide_con_la_esperada():
    otra_uuid = "11111111-2222-3333-4444-555555555555"
    otra_url = f"https://m365.cloud.microsoft/chat/conversation/{otra_uuid}"
    assert es_url_conversacion_especifica(otra_url) is True  # es válida en sí misma...
    assert otra_url != _URL_VALIDA  # ...pero no es la MISMA conversación (comparación por igualdad, no por este validador)


# --------------------------------------------------------------------------
# id_conversacion (fase 2026-09-15, borrado de chats): extrae el uuid de una
# URL YA validada -- nunca de una que no pasó `es_url_conversacion_especifica`.
# --------------------------------------------------------------------------

def test_id_conversacion_url_valida():
    assert id_conversacion(_URL_VALIDA) == _UUID


def test_id_conversacion_con_slash_final():
    assert id_conversacion(_URL_VALIDA + "/") == _UUID


def test_id_conversacion_con_query_ssr():
    assert id_conversacion(_URL_VALIDA + "?es=SSR") == _UUID


def test_id_conversacion_url_base_es_none():
    assert id_conversacion("https://m365.cloud.microsoft/chat") is None


def test_id_conversacion_url_invalida_es_none():
    assert id_conversacion("https://evil.example.com/chat/conversation/" + _UUID) is None
    assert id_conversacion("") is None
