"""Chat del packing (2026-10-02): avisos push al equipo. `webpush` se reemplaza
por un doble: nunca sale nada a un servicio real. Base auxiliar aislada."""
from __future__ import annotations

from app.services import history_db, notification_service, packing_chat_service
from tests.test_foto_fuentes import cfg  # noqa: F401


def _suscribir(conn, endpoint, usuario, rol):
    notification_service.guardar_suscripcion(conn, endpoint, "p", "a", usuario, rol)


def test_el_chat_avisa_a_todos_menos_a_quien_escribe_y_el_equipo_no_recibe_avisos_de_admin(cfg, monkeypatch):  # noqa: F811
    enviados: list[str] = []
    monkeypatch.setattr(notification_service, "webpush", lambda subscription_info, **_: enviados.append(subscription_info["endpoint"]))
    with history_db.session(cfg.META_DB_PATH) as conn:
        _suscribir(conn, "cel-jserna", "JSERNA", "CONTROL_CALIDAD")
        _suscribir(conn, "cel-mluis", "MLUIS", "CONTROL_CALIDAD")
        _suscribir(conn, "pc-jolarte", "JOLARTE", "ADMINISTRADOR")
        notification_service.guardar_suscripcion(conn, "viejo-admin", "p", "a")  # anterior: sin usuario

    mensaje = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="Maletín abierto", modelo="TIDLI16665")
    packing_chat_service.avisar(cfg, "P2026", 88, mensaje)
    assert sorted(enviados) == ["cel-mluis", "pc-jolarte", "viejo-admin"]

    enviados.clear()
    with history_db.session(cfg.META_DB_PATH) as conn:
        notification_service.enviar(cfg, conn, "PRUEBA", "Solo para administración")
    assert sorted(enviados) == ["pc-jolarte", "viejo-admin"]


def test_un_push_caido_nunca_rompe_el_chat(cfg, monkeypatch):  # noqa: F811
    def falla(**_):
        raise RuntimeError("sin red")

    monkeypatch.setattr(notification_service, "webpush", falla)
    with history_db.session(cfg.META_DB_PATH) as conn:
        _suscribir(conn, "cel", "MLUIS", "CONTROL_CALIDAD")
    mensaje = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="hola")
    packing_chat_service.avisar(cfg, "P2026", 88, mensaje)  # no levanta
    assert [m["texto"] for m in packing_chat_service.listar(cfg, "P2026", 88)] == ["hola"]
