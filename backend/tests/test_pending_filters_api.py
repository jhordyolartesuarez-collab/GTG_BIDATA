"""API de los filtros de pendientes y de los pendientes por agrupación
(fase 2026-08-25), contra BD_PRODUCTOS real.

La prueba central es `test_cada_cifra_del_dashboard_coincide_con_el_listado`:
es la que habría fallado con el defecto original, porque entonces pulsar
"Pendientes de Medidas" abría el listado ENTERO.
"""
from __future__ import annotations

import pytest

from app.services import pending_flags


def _total(client, **query) -> int:
    partes = []
    for clave, valor in query.items():
        if isinstance(valor, (list, tuple)):
            partes.extend(f"{clave}={v}" for v in valor)
        else:
            partes.append(f"{clave}={valor}")
    r = client.get("/api/products?page=1&page_size=1&" + "&".join(partes))
    assert r.status_code == 200, r.text
    return r.json()["data"]["total_items"]


# --- Catálogo ---------------------------------------------------------------

def test_catalogo_de_filtros_se_expone_completo(client):
    r = client.get("/api/dashboard/filtros")
    assert r.status_code == 200
    data = r.json()["data"]
    assert {f["id"] for f in data} == set(pending_flags.IDS)
    for f in data:
        assert f["etiqueta"] and f["tooltip"]
        assert f["severidad"] in {"error", "advertencia", "estado"}
        assert f["grupo"] in {"seccion", "campo_valor", "estado"}
    alias = {f["id"]: f["alias_de"] for f in data}
    assert alias["incompleto"] == "con_errores"
    assert alias["aplicacion"] is None


def test_el_catalogo_no_expone_rutas_ni_detalles_del_servidor(client):
    texto = client.get("/api/dashboard/filtros").text
    for prohibido in ("192.168.", "C:\\\\", "\\\\\\\\", ".xlsm", "Traceback"):
        assert prohibido not in texto


# --- Filtro del listado -----------------------------------------------------

def test_filtrar_por_pendiente_devuelve_solo_productos_con_esa_bandera(client):
    r = client.get("/api/products?pendiente=medidas&page_size=100")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total_items"] > 0
    assert all("medidas" in i["banderas"] for i in data["items"])


def test_un_filtro_desconocido_es_422_y_no_se_ignora_en_silencio(client):
    """Ignorarlo devolvería el catálogo entero con aspecto de subconjunto
    filtrado: el usuario creería estar viendo los productos de un pendiente."""
    r = client.get("/api/products?pendiente=no_existe")
    assert r.status_code == 422
    assert r.json()["success"] is False
    assert "no_existe" in r.text

    r = client.get("/api/products?pendiente=medidas&pendiente=no_existe")
    assert r.status_code == 422, "un id inválido invalida la petición aunque otro sea válido"


def test_varios_pendientes_son_OR_entre_ellos(client):
    medidas = _total(client, pendiente="medidas")
    peso = _total(client, pendiente="peso")
    union = _total(client, pendiente=["medidas", "peso"])
    assert max(medidas, peso) <= union <= medidas + peso
    assert union > 0


def test_pendiente_combinado_con_otro_filtro_es_AND(client):
    linea = "AUTOPARTES"
    solo_linea = _total(client, l_negocio=linea)
    solo_medidas = _total(client, pendiente="medidas")
    ambos = _total(client, l_negocio=linea, pendiente="medidas")
    assert ambos <= min(solo_linea, solo_medidas)

    r = client.get(f"/api/products?l_negocio={linea}&pendiente=medidas&page_size=100")
    for item in r.json()["data"]["items"]:
        assert item["l_negocio"] == linea
        assert "medidas" in item["banderas"]


def test_las_banderas_de_cada_fila_son_ids_del_catalogo(client):
    for item in client.get("/api/products?page_size=50").json()["data"]["items"]:
        assert set(item["banderas"]) <= set(pending_flags.IDS)


def test_sin_pendiente_el_listado_no_cambia(client, total_productos):
    assert _total(client) == total_productos


# --- La garantía central ----------------------------------------------------

def test_cada_cifra_del_dashboard_coincide_con_el_listado(client):
    """Para TODAS las banderas del catálogo, no solo las siete históricas."""
    resumen = client.get("/api/dashboard/complete").json()["data"]["summary"]
    assert set(resumen["pendientes"]) == set(pending_flags.IDS), (
        "el resumen debe traer el catálogo completo, y cada bandera presente aunque valga 0"
    )
    for bandera, esperado in resumen["pendientes"].items():
        assert _total(client, pendiente=bandera) == esperado, bandera


def test_los_siete_campos_historicos_siguen_siendo_los_mismos_numeros(client):
    """Se conservan por compatibilidad: son una COPIA del diccionario, no un
    segundo cálculo que pueda divergir."""
    resumen = client.get("/api/dashboard/complete").json()["data"]["summary"]
    for campo in ("aplicacion", "recomendaciones", "observaciones",
                  "accesorios", "medidas", "peso", "empaque"):
        assert resumen[f"pendientes_{campo}"] == resumen["pendientes"][campo], campo
    assert resumen["pendientes"]["con_errores"] == resumen["productos_con_errores_campo_valor"]
    assert resumen["pendientes"]["completo"] == resumen["productos_completos"]


# --- Pendientes por agrupación ---------------------------------------------

@pytest.mark.parametrize("agrupacion", ["marca", "familia", "subfamilia", "linea"])
def test_pendientes_por_agrupacion_responde_en_los_cuatro_ejes(client, agrupacion, total_productos):
    r = client.get(f"/api/dashboard/pendientes?agrupacion={agrupacion}")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["agrupacion"] == agrupacion
    assert len(data["grupos"]) > 0
    # Los grupos particionan el catálogo: cada producto cae en exactamente uno.
    assert sum(g["total"] for g in data["grupos"]) == total_productos
    # Orden descendente por total, igual que las agrupaciones de /complete.
    totales = [g["total"] for g in data["grupos"]]
    assert totales == sorted(totales, reverse=True)


@pytest.mark.parametrize("agrupacion", ["marca", "familia", "subfamilia", "linea"])
def test_la_suma_por_grupos_da_la_cifra_global_de_cada_bandera(client, agrupacion):
    resumen = client.get("/api/dashboard/complete").json()["data"]["summary"]["pendientes"]
    grupos = client.get(f"/api/dashboard/pendientes?agrupacion={agrupacion}").json()["data"]["grupos"]
    for bandera, esperado in resumen.items():
        suma = sum(g["pendientes"].get(bandera, 0) for g in grupos)
        assert suma == esperado, f"{agrupacion}/{bandera}"


def test_el_conteo_de_un_grupo_coincide_con_el_listado_filtrado_por_ambos(client):
    """Marca + pendiente a la vez: es el enlace que abre una celda de la tabla."""
    grupos = client.get("/api/dashboard/pendientes?agrupacion=marca").json()["data"]["grupos"]
    mayor = grupos[0]
    for bandera in ("medidas", "peso", "con_errores"):
        esperado = mayor["pendientes"].get(bandera, 0)
        assert _total(client, marca=mayor["nombre"], pendiente=bandera) == esperado, bandera


def test_una_agrupacion_desconocida_se_rechaza(client):
    r = client.get("/api/dashboard/pendientes?agrupacion=color")
    assert r.status_code == 422


def test_pendientes_no_expone_rutas_ni_hash_completo(client):
    """Mismo criterio que `/complete`: la metadata lleva huellas cortas."""
    data = client.get("/api/dashboard/pendientes?agrupacion=linea").json()["data"]
    texto = client.get("/api/dashboard/pendientes?agrupacion=linea").text
    assert len(data["metadata"]["xlsm_fingerprint"]) == 12
    assert len(data["metadata"]["zk_fingerprint"]) == 12
    for prohibido in ("192.168.", ".xlsm", "Traceback"):
        assert prohibido not in texto


def test_los_pendientes_por_grupo_no_viajan_en_complete(client):
    """Se sirven aparte a propósito: 688 grupos de subfamilia por 20
    contadores añadirían ~410 KB a la respuesta que la fase de 2026-08-06
    optimizó para el acceso remoto."""
    grupos = client.get("/api/dashboard/complete").json()["data"]["por_subfamilia"]
    assert grupos, "la agrupación sigue estando"
    assert "pendientes" not in grupos[0] or isinstance(grupos[0]["pendientes"], int), (
        "GroupBreakdown.pendientes es el CONTADOR histórico (un entero), no el desglose"
    )
