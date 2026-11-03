"""QC-B (2026-09-25, plan de control de calidad sin WhatsApp/Word): informe PDF
del contenedor a partir de los veredictos del visor del packing, y el aviso a
los administradores cuando ya no queda ninguna hoja pendiente.

Mismos fixtures sintéticos que test_foto_fuentes.py (ZK, Excel de packings y
SAFARI en tmp_path, BIGDATA_DIR y META_DB_PATH aislados): nada toca los
archivos ni la base reales.
"""
from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from app.core.exceptions import DomainError
from app.services import foto_fuentes_service as ff
from app.services import history_db, notification_service
from app.services import informe_calidad_service as informe
from tests.test_foto_fuentes import _con_packing_source, _con_safari, _con_zk, _jpg, _png_rgb, cfg, sin_minimo_de_fotos  # noqa: F401


def _escenario(cfg, tmp_path):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-B", "24002"), ("MOD-C", "24003")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B", "MOD-C"])
    return _con_safari(s, tmp_path, {"24001": _png_rgb("blue"), "24002": _png_rgb("blue")})


def _revisar(s, modelo, veredicto, chips=(), texto="", usuario="MLUIS"):
    return ff.guardar_veredicto(
        s, "PACKING", modelo, veredicto=veredicto, chips=list(chips), texto=texto, usuario=usuario,
        prefijo="P2026", numero=1,
    )


def _paginas_pdf(contenido: bytes) -> int:
    return len(PdfReader(io.BytesIO(contenido)).pages)


def _notificaciones(s) -> list:
    with history_db.session(s.META_DB_PATH) as conn:
        return [dict(f) for f in notification_service.listar(conn)]


def test_informe_sin_revisar_sale_parcial_con_portada_conformes_y_pendientes(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)

    inf = informe.construir_informe(s, "P2026", 1)

    assert inf.resumen.total == 3 and inf.resumen.pendientes == 3 and inf.resumen.parcial is True
    assert inf.nombre == "Informe_calidad_P2026-1_PARCIAL.pdf"
    assert inf.pdf.startswith(b"%PDF")
    assert _paginas_pdf(inf.pdf) == 3  # portada + conformes (vacía) + pendientes


def test_informe_pone_cada_observacion_en_su_pagina_y_calcula_totales_y_revisores(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    for color in ("green", "red", "blue"):  # la 1ª es "Llegó"; las otras dos, evidencia
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(color), prefijo="P2026", numero=1)
    _revisar(s, "MOD-A", "OBSERVACION", ["Accesorio faltante (CCA)", "Caja Rota (CCA)"], "Falta el cable de alimentación", "MLUIS")
    _revisar(s, "MOD-B", "CONFORME", usuario="QJOSEPH")

    paginas, resumen, packing_id = informe.construir_paginas(s, "P2026", 1)

    assert packing_id == "P2026-1"
    assert (resumen.conformes, resumen.observaciones, resumen.pendientes) == (1, 1, 1)
    assert resumen.revisores == ["MLUIS", "QJOSEPH"]
    assert len(paginas) == 4  # portada + 1 observación + conformes + pendientes
    modelos = {m.modelo: m for m in informe._recolectar(s, "P2026", 1, False)}
    a = modelos["MOD-A"]
    assert a.evidencias_total == 2 and len(a.evidencias) == 2
    assert a.llegada is not None and a.llegada.name == "001.jpg"          # la 1ª de ALLI es "Llegó"
    assert [p.name for p in a.evidencias] == ["002.jpg", "003.jpg"]      # el resto es evidencia
    assert modelos["MOD-B"].evidencias == []                              # solo las observaciones llevan evidencia
    assert _paginas_pdf(informe.construir_informe(s, "P2026", 1).pdf) == 4


def test_informe_completo_no_lleva_marca_parcial(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    _revisar(s, "MOD-A", "CONFORME")
    _revisar(s, "MOD-B", "OBSERVACION", ["Caja Rota (CCA)"])
    _revisar(s, "MOD-C", "CONFORME")

    inf = informe.construir_informe(s, "P2026", 1)

    assert inf.resumen.parcial is False and inf.resumen.pendientes == 0
    assert inf.nombre == "Informe_calidad_P2026-1.pdf"


def test_informe_es_de_solo_lectura_no_arma_pdf_ni_toca_bigdata(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green"), prefijo="P2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("red"), prefijo="P2026", numero=1)
    _revisar(s, "MOD-A", "OBSERVACION", ["Caja Rota (CCA)"])

    def foto_del_disco():
        return sorted(
            (str(p.relative_to(s.BIGDATA_DIR)), p.stat().st_mtime_ns) for p in s.BIGDATA_DIR.rglob("*") if p.is_file()
        )

    antes = foto_del_disco()
    informe.construir_informe(s, "P2026", 1)
    assert foto_del_disco() == antes  # ni un archivo nuevo ni modificado
    assert not (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A" / "ALLI" / "MOD-A_ALLI.pdf").exists()


def test_una_foto_de_evidencia_ilegible_no_rompe_el_informe(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    for color in ("green", "red"):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(color), prefijo="P2026", numero=1)
    (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A" / "ALLI" / "originales" / "002.jpg").write_bytes(b"no es una imagen")
    _revisar(s, "MOD-A", "OBSERVACION", ["Caja Rota (CCA)"])

    assert informe.construir_informe(s, "P2026", 1).pdf.startswith(b"%PDF")


def test_los_errores_del_informe_nunca_nombran_rutas_del_servidor(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    (tmp_path / "contenedores.xlsx").unlink()  # el Excel de packings desaparece: su error nombra la ruta

    with pytest.raises(DomainError) as exc_info:
        informe.construir_informe(s, "P2026", 1)

    assert str(tmp_path) not in exc_info.value.mensaje and str(tmp_path) not in str(exc_info.value)
    assert "<ruta>" in exc_info.value.mensaje
    # Las rutas de Windows suelen venir entre comillas (y pueden tener espacios).
    assert informe._sin_rutas("falló en 'C:\\Users\\Intel\\x y\\a.xlsx' y /srv/data/b.xlsx") == "falló en '<ruta>' y <ruta>"
    assert informe._sin_rutas("packing 2026-7/8 inexistente") == "packing 2026-7/8 inexistente"  # no toca texto normal


def test_aviso_al_quedar_sin_pendientes_es_unico_y_cuenta_las_observaciones(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    _revisar(s, "MOD-A", "OBSERVACION", ["Caja Rota (CCA)"])
    _revisar(s, "MOD-B", "OBSERVACION", ["Accesorio faltante (CCA)"])
    assert informe.avisar_si_revision_completa(s, "P2026", 1) is False  # MOD-C sigue pendiente
    assert _notificaciones(s) == []

    _revisar(s, "MOD-C", "CONFORME")
    assert informe.avisar_si_revision_completa(s, "P2026", 1) is True
    filas = _notificaciones(s)
    assert len(filas) == 1
    assert filas[0]["mensaje"] == "Packing P2026-1 revisado: 2 observaciones"
    assert filas[0]["tipo"] == "REVISION_CALIDAD_COMPLETA"
    assert filas[0]["enlace"] == "/fotos-fuentes/plantilla?prefijo=P2026&numero=1"

    assert informe.avisar_si_revision_completa(s, "P2026", 1) is False  # una sola vez por packing
    assert len(_notificaciones(s)) == 1


def test_aviso_singular_y_un_fallo_del_aviso_nunca_rompe_el_guardado(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    _revisar(s, "MOD-A", "OBSERVACION", ["Caja Rota (CCA)"])
    _revisar(s, "MOD-B", "CONFORME")
    _revisar(s, "MOD-C", "CONFORME")
    assert informe.avisar_si_revision_completa(s, "P2026", 1) is True
    assert _notificaciones(s)[0]["mensaje"] == "Packing P2026-1 revisado: 1 observación"

    # Packing que no existe: el aviso devuelve False (y loguea), no levanta.
    assert informe.avisar_si_revision_completa(s, "P2026", 999) is False


def test_api_informe_headers_401_y_el_ultimo_veredicto_dispara_el_aviso(client, cfg, tmp_path):  # noqa: F811
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    s = _escenario(cfg, tmp_path)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        def votar(modelo):
            r = client.post(
                f"/api/fotos-fuentes/packing/{modelo}/veredicto?prefijo=P2026&numero=1",
                json={"veredicto": "CONFORME"},
            )
            assert r.status_code == 200, r.text

        votar("MOD-A")
        votar("MOD-B")
        parcial = client.get("/api/fotos-fuentes/packing/P2026/1/informe")
        assert parcial.status_code == 200, parcial.text
        assert parcial.headers["content-type"] == "application/pdf"
        assert parcial.headers["content-disposition"] == 'attachment; filename="Informe_calidad_P2026-1_PARCIAL.pdf"'
        assert parcial.headers["cache-control"] == "private, no-store"
        assert parcial.content.startswith(b"%PDF")
        assert _notificaciones(s) == []  # falta MOD-C

        votar("MOD-C")  # el último: dispara el aviso (best effort, fuera del candado del guardado)
        assert [f["mensaje"] for f in _notificaciones(s)] == ["Packing P2026-1 revisado: 0 observaciones"]
        completo = client.get("/api/fotos-fuentes/packing/P2026/1/informe?todos=true")
        assert completo.status_code == 200

        # Packing inexistente: error normal del dominio, sin ninguna ruta del servidor.
        malo = client.get("/api/fotos-fuentes/packing/P2026/999/informe")
        assert malo.status_code >= 400
        assert str(tmp_path) not in malo.text and "BIGDATA" not in malo.text
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


# --- 2026-10-05: el informe incluye TODAS las fotos, con o sin observación -------

def _etiquetas_de_galeria(s, modelo):
    m = next(x for x in informe._recolectar(s, "P2026", 1, False) if x.modelo == modelo)
    return m, [e for e, _ in m.otras]


def test_fotos_pasadas_a_producto_tras_la_evidencia_salen_en_el_informe(cfg, tmp_path):  # noqa: F811
    """El caso real de Jhordy: la evidencia está en OBS, pero otras fotos se
    guardaron en Producto. Antes el informe solo tomaba OBS y esas se perdían."""
    s = _escenario(cfg, tmp_path)
    q = dict(prefijo="P2026", numero=1)
    for color in ("green", "red", "blue"):  # Producto: la 1ª es "Llegó", las otras 2 son extra
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(color), **q)
    ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("red"), **q)
    _revisar(s, "MOD-A", "OBSERVACION", ["Caja Rota (CCA)"])

    m, etiquetas = _etiquetas_de_galeria(s, "MOD-A")

    assert len(m.evidencias) == 1
    assert etiquetas == ["Producto 2", "Producto 3"]  # el "Llegó" (Producto 1) ya va arriba
    paginas, _, _ = informe.construir_paginas(s, "P2026", 1)
    assert len(paginas) == 1 + 1 + 1 + 1 + 1  # portada + observación + galería + conformes + pendientes


def test_mas_de_seis_evidencias_siguen_en_hojas_de_continuacion(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = dict(prefijo="P2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green"), **q)
    for i in range(11):
        ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg("red" if i % 2 else "blue"), **q)
    _revisar(s, "MOD-A", "OBSERVACION", ["Caja Rota (CCA)"])

    m, _ = _etiquetas_de_galeria(s, "MOD-A")
    assert len(m.evidencias) == 11 and m.evidencias_total == 11  # ya no se corta en 6

    paginas, _, _ = informe.construir_paginas(s, "P2026", 1)
    # 6 en la hoja principal + 5 en una hoja de continuación.
    assert len(paginas) == 1 + 1 + 1 + 1 + 1
    assert _paginas_pdf(informe.construir_informe(s, "P2026", 1).pdf) == len(paginas)


def test_modelos_conformes_y_pendientes_llevan_sus_fotos_en_el_anexo(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = dict(prefijo="P2026", numero=1)
    for color in ("green", "red", "blue"):
        ff.agregar(s, "PACKING", "MOD-B", "ALLI", _jpg(color), **q)
    ff.agregar(s, "PACKING", "MOD-B", "ESPEC", _jpg("red"), **q)
    ff.agregar(s, "PACKING", "MOD-C", "ALLI", _jpg("green"), **q)  # pendiente
    _revisar(s, "MOD-B", "CONFORME")

    _, etiquetas_b = _etiquetas_de_galeria(s, "MOD-B")
    _, etiquetas_c = _etiquetas_de_galeria(s, "MOD-C")

    assert etiquetas_b == ["Producto 1", "Producto 2", "Producto 3", "Especificaciones 1"]  # sin observación: TODO Producto
    assert etiquetas_c == ["Producto 1"]
    paginas, _, _ = informe.construir_paginas(s, "P2026", 1)
    assert len(paginas) == 1 + 1 + 1 + 2  # portada + conformes + pendientes + una hoja de anexo por modelo con fotos


def test_el_manual_solo_se_cuenta_y_no_llena_el_informe(cfg, tmp_path):  # noqa: F811
    s = _escenario(cfg, tmp_path)
    q = dict(prefijo="P2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-B", "ALLI", _jpg("green"), **q)
    for _ in range(12):
        ff.agregar(s, "PACKING", "MOD-B", "MAN", _jpg("red"), **q)

    m, etiquetas = _etiquetas_de_galeria(s, "MOD-B")

    assert m.manual_paginas == 12
    assert etiquetas == ["Producto 1"]  # las 12 páginas del manual no entran como fotos


def test_repuestos_fuera_de_informes_y_conteo_salvo_que_se_pidan(cfg, tmp_path):  # noqa: F811
    """2026-10-19: los repuestos los revisa importaciones -- "-SP-" en el modelo
    (TOTAL) o FAMILIA de repuestos en ZK, con o sin errores de tipeo."""
    assert ff.es_repuesto("TTAC1601-SP-1", None)
    assert ff.es_repuesto("X1", "SR0101 - REPUESTOS SERVICIO TÉCNICO")
    assert ff.es_repuesto("X1", "REPUSTOS AUTOPARTES")
    assert not ff.es_repuesto("X1", "SM0902 - TOTAL-HERRAMIENTAS ELÉCTRICAS")
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-A-SP-1", "24002")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-A-SP-1"])

    assert [m.modelo for m in informe._recolectar(s, "P2026", 1, False)] == ["MOD-A"]
    assert [m.modelo for m in informe._recolectar(s, "P2026", 1, False, repuestos=True)] == ["MOD-A", "MOD-A-SP-1"]
    assert [m.modelo for m in informe._recolectar(s, "P2026", 1, False, repuestos="solo")] == ["MOD-A-SP-1"]
    assert informe.resumen_revision(s, "P2026", 1)["total"] == 1
    assert {t["modelo"]: t["es_repuesto"] for t in ff.catalogo_packing(s, "P2026", 1)} == {"MOD-A": False, "MOD-A-SP-1": True}
