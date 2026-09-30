from app.models.audit import AuditPreviewRequest


def test_quita_apostrofo_inicial_de_excel():
    r = AuditPreviewRequest(filas=[{"valor4": "'10 A", "valor5": "10 A", "valor6": None, "valor7": "O'Brien"}])
    assert r.filas[0] == {"valor4": "10 A", "valor5": "10 A", "valor6": None, "valor7": "O'Brien"}
