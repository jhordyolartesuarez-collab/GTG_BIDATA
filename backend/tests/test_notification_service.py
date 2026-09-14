"""Notificaciones in-app + push real (fase 2026-09-04). Todo sobre una base
SQLite aislada en `tmp_path` -- nunca la base operativa. `pywebpush.webpush`
se mockea siempre: estas pruebas verifican QUÉ hace `notification_service`
con el resultado de `webpush`, nunca la red real."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from pywebpush import WebPushException

from app.services import history_db, notification_service


@pytest.fixture
def db(tmp_path):
    return tmp_path / "meta.sqlite3"


class _RespuestaFalsa:
    def __init__(self, status_code):
        self.status_code = status_code
        self.headers = {}
        self.text = ""


def test_crear_listar_marcar_leida(db):
    with history_db.session(db) as conn:
        fila = notification_service.crear(conn, "RECONCILIACION_PENDIENTE", "mensaje", "/ruta", referencia="op1")
        assert fila["leido_at"] is None

        listado = notification_service.listar(conn)
        assert len(listado) == 1 and listado[0]["id"] == fila["id"]

        leida = notification_service.marcar_leida(conn, fila["id"], usuario="JOLARTE")
        assert leida["leido_at"] is not None
        assert leida["leido_por"] == "JOLARTE"


def test_existe_referencia(db):
    with history_db.session(db) as conn:
        assert notification_service.existe_referencia(conn, "batch1:lote-listo") is False
        notification_service.crear(conn, "TIPO", "mensaje", referencia="batch1:lote-listo")
        assert notification_service.existe_referencia(conn, "batch1:lote-listo") is True
        # Otra referencia, aunque el mismo batch, no cuenta como existente.
        assert notification_service.existe_referencia(conn, "batch1:otra-cosa") is False


def test_enviar_sin_suscripciones_solo_crea_notificacion(db):
    with history_db.session(db) as conn:
        with patch("app.services.notification_service.webpush") as mock_webpush:
            notification_service.enviar(_settings_dummy(), conn, "TIPO", "mensaje")
        mock_webpush.assert_not_called()
        assert len(notification_service.listar(conn)) == 1


def test_enviar_empuja_a_cada_suscripcion(db):
    with history_db.session(db) as conn:
        notification_service.guardar_suscripcion(conn, "https://push.example/a", "p1", "a1")
        notification_service.guardar_suscripcion(conn, "https://push.example/b", "p2", "a2")
        with patch("app.services.notification_service.webpush") as mock_webpush:
            notification_service.enviar(_settings_dummy(), conn, "TIPO", "mensaje", "/ruta")
        assert mock_webpush.call_count == 2
        endpoints_llamados = {c.kwargs["subscription_info"]["endpoint"] for c in mock_webpush.call_args_list}
        assert endpoints_llamados == {"https://push.example/a", "https://push.example/b"}


def test_enviar_poda_suscripcion_muerta_410(db):
    with history_db.session(db) as conn:
        notification_service.guardar_suscripcion(conn, "https://push.example/muerta", "p", "a")
        with patch("app.services.notification_service.webpush",
                    side_effect=WebPushException("gone", response=_RespuestaFalsa(410))):
            notification_service.enviar(_settings_dummy(), conn, "TIPO", "mensaje")
        restantes = conn.execute("SELECT * FROM web_push_subscriptions").fetchall()
    assert restantes == []


def test_enviar_no_poda_suscripcion_por_error_transitorio(db):
    with history_db.session(db) as conn:
        notification_service.guardar_suscripcion(conn, "https://push.example/viva", "p", "a")
        with patch("app.services.notification_service.webpush",
                    side_effect=WebPushException("server error", response=_RespuestaFalsa(500))):
            notification_service.enviar(_settings_dummy(), conn, "TIPO", "mensaje")
        restantes = conn.execute("SELECT * FROM web_push_subscriptions").fetchall()
    assert len(restantes) == 1


def _settings_dummy():
    class _S:
        VAPID_PRIVATE_KEY = "clave-de-prueba"
    return _S()
