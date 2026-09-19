"""Borradores por usuario sobre una base aislada en tmp_path (nunca la real)."""
from app.services import history_db, product_draft_service as svc


def test_guardar_listar_descartar_aislado_por_usuario_y_persiste(tmp_path):
    db = tmp_path / "meta.sqlite3"
    with history_db.session(db) as conn:
        svc.guardar(conn, "ana", "M1", {"A": "1"}, "Ficha individual")
        svc.guardar(conn, "ana", "M1", {"A": "2"}, "Fichas TOGroup")  # upsert
        svc.guardar(conn, "luis", "M1", {"A": "x"}, "Ficha individual")
    # sesion nueva == reinicio del backend: los borradores siguen ahi
    with history_db.session(db) as conn:
        ana = svc.listar(conn, "ana")
        assert [(d["modelo"], d["form"], d["origen"]) for d in ana] == [("M1", {"A": "2"}, "Fichas TOGroup")]
        assert svc.listar(conn, "luis")[0]["form"] == {"A": "x"}
        svc.descartar(conn, "ana", "M1")
        assert svc.listar(conn, "ana") == [] and len(svc.listar(conn, "luis")) == 1
        assert svc.version_productiva(conn) == ""
