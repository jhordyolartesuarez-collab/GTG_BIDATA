"""Chat del packing (2026-10-02): avisos push al equipo. `webpush` se reemplaza
por un doble: nunca sale nada a un servicio real. Base auxiliar aislada."""
from __future__ import annotations

import json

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

    mensaje, _ = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="Maletín abierto", modelo="TIDLI16665")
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
    mensaje, _ = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="hola")
    packing_chat_service.avisar(cfg, "P2026", 88, mensaje)  # no levanta
    assert [m["texto"] for m in packing_chat_service.listar(cfg, "P2026", 88)] == ["hola"]


def test_el_aviso_espera_al_celular_sin_conexion_y_dice_quien_y_donde_responder(cfg, monkeypatch):  # noqa: F811
    envios: list[dict] = []
    monkeypatch.setattr(notification_service, "webpush", lambda **k: envios.append(k))
    with history_db.session(cfg.META_DB_PATH) as conn:
        _suscribir(conn, "cel", "MLUIS", "CONTROL_CALIDAD")
    mensaje, _ = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="😀" * 200, modelo="TIDLI16665")
    packing_chat_service.avisar(cfg, "P2026", 88, mensaje)
    envio = envios[0]
    # ttl 0 (lo que pone pywebpush solo) = se pierde si el celular no tiene conexion; el tope de 4 s no se toca.
    assert (envio["ttl"], envio["headers"], envio["timeout"]) == (86400, {"Urgency": "high"}, 4)
    assert envio["vapid_claims"] == {"sub": "https://app.gtgbidata.org"}  # Apple rechaza un remitente que no existe
    assert len(envio["data"].encode("utf-8")) < 3500  # un push cifrado no admite mas de ~4 KB
    datos = json.loads(envio["data"])
    assert datos["titulo"].startswith("💬 Packing")  # un service worker anterior sigue mostrando lo de siempre
    assert datos["chat"]["id"] == "packing:P2026-88"
    assert datos["chat"]["quien"] == "JSERNA · TIDLI16665"
    assert datos["chat"]["responder"] == "/api/fotos-fuentes/packing/P2026/88/chat"
    assert datos["chat"]["mensaje_id"] == mensaje["id"]


def test_una_respuesta_mandada_dos_veces_se_guarda_una(cfg):  # noqa: F811
    primero, nuevo = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="ya voy", cliente_id="abc")
    repetido, otra_vez = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="ya voy", cliente_id="abc")
    assert (nuevo, otra_vez, repetido) == (True, False, primero)
    _, de_otro = packing_chat_service.enviar(cfg, "P2026", 88, usuario="MLUIS", texto="yo tambien", cliente_id="abc")
    _, sin_id = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="ya voy")
    assert (de_otro, sin_id) == (True, True)
    assert len(packing_chat_service.listar(cfg, "P2026", 88)) == 3


def test_una_base_anterior_gana_la_columna_sin_perder_mensajes(tmp_path):
    db = tmp_path / "vieja.sqlite3"
    with history_db.session(db) as conn:
        conn.execute("DROP INDEX idx_packing_mensajes_cliente")
        conn.execute("ALTER TABLE packing_mensajes DROP COLUMN cliente_id")
        conn.execute("INSERT INTO packing_mensajes (packing_id, usuario, texto, creado_at) VALUES ('P2026-88', 'A', 'hola', 'x')")
        conn.execute("PRAGMA user_version = 1")
    with history_db.session(db) as conn:
        fila = conn.execute("SELECT texto, cliente_id FROM packing_mensajes").fetchone()
    assert (fila["texto"], fila["cliente_id"]) == ("hola", None)


def test_una_mencion_deja_aviso_en_la_campana_y_llega_aunque_el_chat_este_silenciado(cfg, monkeypatch):  # noqa: F811
    from app.services import auth_service

    envios: list[dict] = []
    monkeypatch.setattr(notification_service, "webpush", lambda **k: envios.append(k))
    with history_db.session(cfg.META_DB_PATH) as conn:
        for nombre, rol in (("JSERNA", "CONTROL_CALIDAD"), ("MLUIS", "CONTROL_CALIDAD"), ("PEDRO", "SOLICITANTE")):
            auth_service.create_user(conn, username=nombre, password="Clave-Larga-1", role=rol)
        _suscribir(conn, "cel-mluis", "MLUIS", "CONTROL_CALIDAD")
        conn.execute("INSERT INTO chat_ajustes (usuario, chat, silenciado_hasta) VALUES ('MLUIS', 'packing:P2026-88', '9999')")

    # @pedro no conversa en los packings: queda como texto. @jserna es quien escribe: no se avisa a sí mismo.
    mensaje, _ = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="@mluis mira esto @pedro @jserna")
    packing_chat_service.avisar(cfg, "P2026", 88, mensaje)
    with history_db.session(cfg.META_DB_PATH) as conn:
        avisos = [dict(f) for f in conn.execute("SELECT destinatario, tipo, mensaje, enlace FROM notifications")]
    assert [(a["destinatario"], a["tipo"]) for a in avisos] == [("MLUIS", "MENCION_CHAT")]
    assert "JSERNA te mencionó en el packing 2026-88" in avisos[0]["mensaje"] and "chat=1" in avisos[0]["enlace"]
    # Silenciado el chat, el aviso del equipo no le llega, pero la mención sí (una sola vez).
    assert [json.loads(e["data"])["titulo"] for e in envios] == ["💬 JSERNA te mencionó"]

    envios.clear()
    reenviado, _ = packing_chat_service.enviar(cfg, "P2026", 88, usuario="JSERNA", texto="@mluis otra", reenviado=True)
    packing_chat_service.avisar(cfg, "P2026", 88, reenviado)
    assert envios == []  # un @ reenviado no avisa
