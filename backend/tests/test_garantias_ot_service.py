"""Crear OT en Garantías: contra un Garantías simulado (httpx.MockTransport), nunca el real."""
from __future__ import annotations

import io
from datetime import date

import httpx
import pytest
from PIL import Image

from app.services import garantias_ot_service as ot

BASE = "http://garantias.test/garantias"


def _datos(**cambios) -> ot.DatosOT:
    base = dict(packing="2026-86", empresa="SF", codigo="31876", cantidad=3, problema='Disco de 4 1/2" con rebaba', fecha=date(2026, 12, 1))
    return ot.DatosOT(**{**base, **cambios})


def _jpeg(color="red", tam=(400, 300)) -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", tam, color).save(salida, "JPEG")
    return salida.getvalue()


def _garantias(login_ok=True, respuesta_ot='"3121"', falla_subida=False, producto='{"descripcion":"TALADRO","Marca":"TOTAL","modelo":"TDLI12415"}'):
    llamadas: list[httpx.Request] = []

    def responder(req: httpx.Request) -> httpx.Response:
        llamadas.append(req)
        ruta = req.url.path.rsplit("/", 1)[-1]
        if ruta == "login.php":
            return httpx.Response(302, headers={"location": "../inicio.php" if login_ok else "../index.php?ps=error"})
        if ruta == "mostrar-producto.php":
            return httpx.Response(200, text=producto)
        if ruta == "buscar-contacto.php":
            return httpx.Response(200, text='"<option value=0000000011>Contacto A<option value=0000000012 selected>Contacto B"')
        if ruta == "nuevo-OrdenTrabajo.php":
            return httpx.Response(200, text=respuesta_ot)
        if ruta == "recibirImg.php":
            if falla_subida:
                raise httpx.ReadTimeout("lento", request=req)
            return httpx.Response(200, text="")
        if ruta == "impri-imgOT.php":
            return httpx.Response(200, json={"ImgNomAnt1": "0000003121A1.jpg"})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(responder), follow_redirects=False), llamadas


def _rutas(llamadas):
    return [r.url.path.rsplit("/", 1)[-1] for r in llamadas]


def test_parametros_fijos_de_calidad_y_empresa_por_prefijo():
    p = ot.parametros_ot(_datos(), "0000000012", 2)
    assert p["origen"] == "0" and p["estado"] == "1" and p["vendedor"] == "43" and p["DocOrigen"] == ""
    assert p["IDCliente"] == "RUC20505172419" and p["sku"] == "31876" and p["Cantidad"] == "3"
    assert p["Problema"] == 'Packing 2026-86: Disco de 4 1/2" con rebaba'
    assert p["CantVidOT"] == "2" and p["fecha"] == "2026-12-01"
    assert ot.parametros_ot(_datos(empresa="IE"), "1", 0)["IDCliente"] == "RUC20509622451"


@pytest.mark.parametrize("cambio", [dict(empresa="UL"), dict(codigo="31 876"), dict(cantidad=0), dict(problema="  ")])
def test_datos_invalidos_no_llegan_a_garantias(cambio):
    cliente, llamadas = _garantias()
    with pytest.raises(ot.OTError):
        ot.crear_ot(BASE, "u", "c", _datos(**cambio), cliente=cliente)
    assert llamadas == []


def test_contacto_es_el_que_deja_elegido_el_formulario():
    assert ot.contacto_elegido('"<option value=0000000011>Contacto A<option value=0000000012 selected>x"') == "0000000012"
    assert ot.contacto_elegido('"<option value=0000000021>Contacto C<option value=0000000022>Contacto D"') == "0000000021"
    assert ot.contacto_elegido('""0""') is None


def test_collage_junta_todas_las_fotos_en_un_jpeg():
    imagen = Image.open(io.BytesIO(ot.collage([_jpeg() for _ in range(6)])))
    assert imagen.format == "JPEG" and imagen.size == (1800, 900)  # 3 columnas x 2 filas
    with pytest.raises(ot.OTError):
        ot.collage([b"no es imagen"])


def test_crea_la_ot_y_sube_collage_y_videos():
    cliente, llamadas = _garantias()
    r = ot.crear_ot(BASE, "mluis", "clave", _datos(), fotos=[_jpeg(), _jpeg("blue")],
                    videos=[("v1.mp4", b"video1"), ("v2.mp4", b"video2")], cliente=cliente)
    assert r.ot == "0000003121" and r.collage_subido is True and r.videos_enviados == 2 and r.avisos == []
    assert _rutas(llamadas) == ["login.php", "mostrar-producto.php", "buscar-contacto.php",
                                "nuevo-OrdenTrabajo.php", "recibirImg.php", "impri-imgOT.php"]
    creacion = llamadas[3].url.params
    assert creacion["PerContac"] == "0000000012" and creacion["Problema"].startswith("Packing 2026-86: ")
    subida = llamadas[4].content
    assert b'name="IDOTFI"\r\n\r\n0000003121' in subida
    assert b'name="imageAn1"; filename="collage.jpg"' in subida
    assert b'name="VideoOT2"; filename="v2.mp4"' in subida and b'name="VideoOT3"; filename=""' in subida
    assert "Packing 2026-86: evidencia de la observación (2 fotos).".encode() in subida


def test_usuario_rechazado_no_crea_nada():
    cliente, llamadas = _garantias(login_ok=False)
    with pytest.raises(ot.UsuarioRechazado):
        ot.crear_ot(BASE, "u", "mala", _datos(), cliente=cliente)
    assert "nuevo-OrdenTrabajo.php" not in _rutas(llamadas)


def test_codigo_inexistente_no_crea_nada():
    cliente, llamadas = _garantias(producto='{"descripcion":null}')
    with pytest.raises(ot.OTError, match="31876"):
        ot.crear_ot(BASE, "u", "c", _datos(), cliente=cliente)
    assert "nuevo-OrdenTrabajo.php" not in _rutas(llamadas)


@pytest.mark.parametrize("respuesta", ['"NOGRAVAR"', '"Error SQL"', '""'])
def test_si_garantias_no_da_numero_no_hay_ot_ni_subida(respuesta):
    cliente, llamadas = _garantias(respuesta_ot=respuesta)
    with pytest.raises(ot.OTError):
        ot.crear_ot(BASE, "u", "c", _datos(), fotos=[_jpeg()], cliente=cliente)
    assert "recibirImg.php" not in _rutas(llamadas)


def test_si_falla_la_subida_la_ot_se_informa_y_nunca_se_reintenta():
    cliente, llamadas = _garantias(falla_subida=True)
    r = ot.crear_ot(BASE, "u", "c", _datos(), fotos=[_jpeg()], cliente=cliente)
    assert r.ot == "0000003121" and r.collage_subido is False and r.avisos
    assert _rutas(llamadas).count("nuevo-OrdenTrabajo.php") == 1
    assert _rutas(llamadas).count("recibirImg.php") == 1
