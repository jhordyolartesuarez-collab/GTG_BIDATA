import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import respuesta_en_segundo_plano as rsp

app = FastAPI()
app.add_middleware(rsp.RespuestaEnSegundoPlanoMiddleware, cookie_sesion="s")


@app.post("/api/lento")
def lento():
    time.sleep(0.6)
    return {"hecho": True}


@app.get("/api/rapido")
def rapido():
    return {"hecho": True}


def test_peticion_lenta_pasa_a_segundo_plano_y_se_retira_una_vez(monkeypatch):
    monkeypatch.setattr(rsp, "ESPERA_S", 0.1)
    cab = {"X-En-Segundo-Plano": "1"}
    with TestClient(app, cookies={"s": "sesion-a"}) as c:
        assert c.get("/api/rapido", headers=cab).json() == {"hecho": True}
        assert c.post("/api/lento").json() == {"hecho": True}  # sin cabecera: lo de siempre

        r = c.post("/api/lento", headers=cab)
        assert r.status_code == 202
        consulta = r.json()["data"]["consulta"]
        assert c.get(consulta).status_code == 202

        c.cookies.set("s", "sesion-b")
        assert c.get(consulta).status_code == 404  # otra sesión no lo ve
        c.cookies.set("s", "sesion-a")

        time.sleep(0.8)
        r = c.get(consulta)
        assert (r.status_code, r.json()) == (200, {"hecho": True})
        assert c.get(consulta).status_code == 404  # una sola vez
