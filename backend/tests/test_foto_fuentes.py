import io

import pytest
from PIL import Image
from pypdf import PdfReader

from app.services import foto_fuentes_service as ff


def _jpg(color="red"):
    b = io.BytesIO()
    Image.new("RGB", (300, 200), color).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def cfg(tmp_path, settings):
    """META_DB_PATH y BIGDATA_DIR aislados en tmp_path; EXCEL_PATH/ZK_PATH
    quedan los reales de solo lectura (mismo patrón que
    test_togroup_pipeline_service._settings_con_fuentes) -- necesarios para
    el "ya existe en BD" de `estado()`."""
    return settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BIGDATA_DIR": tmp_path / "BIGDATA",
    })


def test_man_espec_alli_generan_pdf_unido_en_modo_packing(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-1", "MAN", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-1", "MAN", _jpg("blue"), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-1", "ESPEC", _jpg(), prefijo="2026", numero=1, categoria="PLACA")
    ff.agregar(s, "PACKING", "AB-1", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-1", "ALLI", _jpg(), prefijo="2026", numero=1)

    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-1"
    assert len(PdfReader(root / "MAN" / "AB-1_MAN.pdf").pages) == 2
    assert (root / "ESPEC" / "AB-1_ESPEC.pdf").is_file()
    assert (root / "ALLI" / "AB-1_ALLI.pdf").is_file()

    estado = ff.estado(s, "AB-1", modo="PACKING", prefijo="2026", numero=1)
    assert estado["MAN"]["fotos"] == 2 and estado["ESPEC"]["fotos"] == 1 and estado["ALLI"]["fotos"] == 2
    assert estado["ESPEC"]["clasificacion"]["fotos"] == {"001.jpg": "PLACA"}
    assert estado["existe_en_bd"] is False

    # Borrar la primera de MAN reconstruye el PDF a 1 pagina, sin re-numerar
    # (la clasificacion de ESPEC queda intacta -- se borra por nombre, no por indice).
    ff.eliminar(s, "PACKING", "AB-1", "MAN", 0, prefijo="2026", numero=1)
    assert len(PdfReader(root / "MAN" / "AB-1_MAN.pdf").pages) == 1


def test_miniatura_rechaza_indice_fuera_de_rango_y_modelo_con_traversal(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-2b", "ALLI", _jpg(), prefijo="2026", numero=1)

    contenido = ff.obtener_miniatura(s, "PACKING", "AB-2b", "ALLI", 0, prefijo="2026", numero=1)
    assert Image.open(io.BytesIO(contenido)).format == "JPEG"

    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_miniatura(s, "PACKING", "AB-2b", "ALLI", 1, prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_miniatura(s, "PACKING", "../X", "ALLI", 0, prefijo="2026", numero=1)


def test_no_acepta_basura_ni_modelo_con_traversal(cfg):
    s = cfg
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(s, "PACKING", "X2", "ESPEC", b"no soy imagen", prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(s, "PACKING", "../X", "ESPEC", _jpg(), prefijo="2026", numero=1)


def test_importar_pdf_de_manual_bloquea_fotos_y_viceversa(cfg):
    s = cfg
    ff.importar_manual_pdf(s, "PACKING", "AB-3", b"%PDF-1.4 contenido", prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(s, "PACKING", "AB-3", "MAN", _jpg(), prefijo="2026", numero=1)

    ff.agregar(s, "PACKING", "AB-4", "MAN", _jpg(), prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.importar_manual_pdf(s, "PACKING", "AB-4", b"%PDF-1.4 x", prefijo="2026", numero=1)


def test_ultima_captura_se_decide_por_creada_at_nunca_por_mtime(cfg):
    """El caso concreto que pidió la orquestadora: agregar una foto a la
    captura VIEJA (P2026-1) después de crear la NUEVA (P2026-4) no debe
    cambiar la ganadora -- en Windows el mtime de P2026-1 cambiaría con esa
    foto, pero su `creada_at` (fijado al crear la carpeta) no."""
    s = cfg
    ff.agregar(s, "PACKING", "AB-5", "ALLI", _jpg(), prefijo="2026", numero=1)
    assert ff.ultima_captura(s, "AB-5")["packing_id"] == "P2026-1"

    ff.agregar(s, "PACKING", "AB-5", "ALLI", _jpg(), prefijo="2026", numero=4)
    assert ff.ultima_captura(s, "AB-5")["packing_id"] == "P2026-4"

    # Se retoma la captura VIEJA y se le agrega otra foto (le cambiaría el
    # mtime de carpeta) -- la última captura sigue siendo P2026-4.
    ff.agregar(s, "PACKING", "AB-5", "ALLI", _jpg("blue"), prefijo="2026", numero=1)
    assert ff.ultima_captura(s, "AB-5")["packing_id"] == "P2026-4"

    fuentes = ff.resolver_fuentes_bigdata(s, "AB-5")
    assert fuentes["captura"]["packing_id"] == "P2026-4"


def test_candado_independiente_dueno_conflicto_y_liberacion(cfg):
    s = cfg
    ff.tomar_candado(s, "AB-6", "device-A")
    assert ff.estado_candado(s, "AB-6", "device-A")["mio"] is True
    assert ff.estado_candado(s, "AB-6", "device-B")["mio"] is False

    # Otro dispositivo no puede tomarlo, ni subir, ni liberarlo sin forzar.
    with pytest.raises(ff.FotoFuenteCandadoError):
        ff.tomar_candado(s, "AB-6", "device-B")
    with pytest.raises(ff.FotoFuenteCandadoError):
        ff.agregar(s, "INDEPENDIENTE", "AB-6", "ALLI", _jpg(), device_id="device-B")
    with pytest.raises(ff.FotoFuenteCandadoError):
        ff.liberar_candado(s, "AB-6", "device-B")

    # El dueño sí puede subir; tomarlo de nuevo (mismo dueño) es idempotente.
    ff.agregar(s, "INDEPENDIENTE", "AB-6", "ALLI", _jpg(), device_id="device-A")
    primera_toma = ff.tomar_candado(s, "AB-6", "device-A")

    # Un admin (forzar=True) sí puede liberarlo aunque no sea el dueño.
    ff.liberar_candado(s, "AB-6", "device-B", forzar=True)
    assert ff.estado_candado(s, "AB-6", "device-A")["tomado"] is False

    # Tomarlo de nuevo crea una captura (carpeta) NUEVA, no reusa la anterior
    # (la carpeta se materializa recién en el primer archivo subido).
    segunda_toma = ff.tomar_candado(s, "AB-6", "device-A")
    assert segunda_toma["tomado_at"] != primera_toma["tomado_at"]
    ff.agregar(s, "INDEPENDIENTE", "AB-6", "ALLI", _jpg("blue"), device_id="device-A")
    capturas = ff.listar_capturas(s, "AB-6")
    assert len(capturas) == 2
    assert len({c["root"] for c in capturas}) == 2


def test_tomar_bigdata_captura_lock_nunca_pisa_al_dueno(cfg):
    """`tomar_bigdata_captura_lock` es INSERT + ON CONFLICT DO NOTHING, no
    DO UPDATE: simula la carrera real -- dos dispositivos pasan el SELECT de
    `tomar_candado` casi a la vez (el SELECT no bloquea), pero solo uno debe
    ganar el INSERT. Se llama la función de `history_db` directo, como pidió
    la orquestadora, en vez de pasar por `ff.tomar_candado` dos veces."""
    from app.services import history_db

    s = cfg
    ff.tomar_candado(s, "AB-8", "device-A")
    with history_db.session(s.META_DB_PATH) as conn:
        fila = history_db.tomar_bigdata_captura_lock(
            conn, modelo="AB-8", device_id="device-B",
            captura_ts="99999999-999999", ahora="2099-01-01T00:00:00",
        )
    assert fila["device_id"] == "device-A"
    assert ff.estado_candado(s, "AB-8", "device-B")["mio"] is False
    assert ff.estado_candado(s, "AB-8", "device-A")["mio"] is True
