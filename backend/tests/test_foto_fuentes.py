import io
import json
from types import SimpleNamespace
import threading

import pytest
from openpyxl import Workbook
from PIL import Image
from pypdf import PdfReader

from app.services import foto_fuentes_service as ff
from app.services import image_service, zk_consulta_service
from tests.test_zk_consulta_service import build_zk


def _jpg(color="red"):
    b = io.BytesIO()
    Image.new("RGB", (300, 200), color).save(b, "JPEG")
    return b.getvalue()


def _png_rgb(color):
    b = io.BytesIO()
    Image.new("RGB", (20, 20), color).save(b, "PNG")
    return b.getvalue()


def _png_rgba_con_basura_bajo_transparencia():
    """Reproduce `TFBLI2123_A.png`: RGBA con la mitad opaca AZUL y la mitad
    TOTALMENTE TRANSPARENTE pero con RGB basura ROJO debajo -- un
    `convert("RGB")` directo dejaría esa basura roja a la vista en vez de
    fondo blanco."""
    img = Image.new("RGBA", (20, 20))
    for x in range(20):
        for y in range(20):
            img.putpixel((x, y), (0, 0, 255, 255) if x < 10 else (255, 0, 0, 0))
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def _con_safari(base_settings, tmp_path, imagenes: dict[str, bytes]):
    """`cfg` + `PRODUCT_IMAGES_SAFARI_DIR` sintético, `imagenes` = {sku: bytes
    PNG/JPG}. Fase 7: `foto_referencia` ahora resuelve por SKU en SAFARI, no
    más en BASURA_UI. `image_service.invalidate_cache()` mismo motivo que
    `zk_consulta_service.invalidate_cache()` en `_con_zk`."""
    safari = tmp_path / "safari"
    safari.mkdir(exist_ok=True)
    for sku, datos in imagenes.items():
        (safari / f"{sku}.png").write_bytes(datos)
    image_service.invalidate_cache()
    return base_settings.model_copy(update={"PRODUCT_IMAGES_SAFARI_DIR": safari})


def _pdf(s, modelo, tipo):
    """Fase 6: el PDF se arma en DIFERIDO (ver `_marcar_pdf_pendiente`/
    `_asegurar_pdf` en foto_fuentes_service.py) -- el archivo puede no
    existir todavía si nadie lo pidió. Pasar siempre por el lector real
    (`resolver_fuentes_bigdata`), nunca leer `<root>/<tipo>/<modelo>_<tipo>.pdf`
    directo del disco."""
    return ff.resolver_fuentes_bigdata(s, modelo)["archivos"][tipo]


_MIN_FOTOS_REAL = ff.MIN_FOTOS_VEREDICTO


@pytest.fixture(autouse=True)
def sin_minimo_de_fotos(monkeypatch):
    """Las pruebas de veredicto que no son de la regla de fotos mínimas no suben
    3 fotos por modelo; esa regla tiene su propia prueba."""
    monkeypatch.setattr(ff, "MIN_FOTOS_VEREDICTO", 0)


@pytest.fixture
def cfg(tmp_path, settings):
    """META_DB_PATH y BIGDATA_DIR aislados en tmp_path; EXCEL_PATH/ZK_PATH
    quedan los reales de solo lectura (mismo patrón que
    test_togroup_pipeline_service._settings_con_fuentes) -- necesarios para
    el "ya existe en BD" de `estado()`."""
    return settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BIGDATA_DIR": tmp_path / "BIGDATA",
        "DATA_DIR": tmp_path / "data",  # caché de miniaturas
    })


def _con_zk(base_settings, tmp_path, modelos: list[tuple[str, str]]):
    """`cfg` + ZK_ORDENAMIENTO.xlsx SINTÉTICO con `modelos` = [(CODIGO, SKU), ...]
    -- necesario desde que el candado independiente resuelve contra ZK real
    (fase 2.1). `invalidate_cache()`: la caché de `zk_consulta_service` es
    por ruta resuelta, y cada prueba usa una ruta nueva bajo `tmp_path`, pero
    se invalida igual (mismo patrón que test_togroup_pipeline_service.py)."""
    zk_path = tmp_path / "zk_sintetico.xlsx"
    build_zk(
        zk_path,
        total_zk_rows=[
            [codigo, sku, f"Producto {codigo}", "MARCA", "FAM", "SUB", "MAQUINARIA", "01", "VIGENTE"]
            for codigo, sku in modelos
        ],
        sistemas_rows=[],
    )
    zk_consulta_service.invalidate_cache()
    return base_settings.model_copy(update={"ZK_PATH": zk_path})


def _con_packing_source(base_settings, tmp_path, prefijo: str, numero: int, modelos: list[str]):
    """`cfg` + Excel de contenedores SINTÉTICO con `modelos` como filas NEW
    del packing `prefijo-numero` -- mismo layout exacto que
    test_togroup_pipeline_service.test_resolver_modelos_packing_replica_el_filtro_original
    (fila libre x3, encabezado en la 4, `Nª PCK`/`Nª DESC PCK`/`NEW`)."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir(exist_ok=True)
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {
            "source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL",
            "header_row": 4, "modelo_col": "CODIGO",
        },
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    ws.append([]); ws.append([]); ws.append([])
    ws.append(["Item", "CODIGO", "X", "Y", "Nª PCK", "Nª DESC PCK", "Descripcion", "NEW"])
    for i, modelo in enumerate(modelos, start=1):
        ws.append([i, modelo, None, None, numero, f"{prefijo}-{numero}-{i:03d}", f"desc {modelo}", "NEW"])
    wb.save(tmp_path / "contenedores.xlsx")
    return base_settings.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        # `_requerir_pipeline_configurado` exige los dos -- nunca se
        # ejecuta de verdad en estas pruebas (nada invoca el venv).
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
    })


def test_man_espec_alli_generan_pdf_unido_en_modo_packing(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-1", "MAN", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-1", "MAN", _jpg("blue"), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-1", "ESPEC", _jpg(), prefijo="2026", numero=1, categoria="PLACA")
    ff.agregar(s, "PACKING", "AB-1", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-1", "ALLI", _jpg(), prefijo="2026", numero=1)

    assert len(PdfReader(_pdf(s, "AB-1", "MAN")).pages) == 2
    assert _pdf(s, "AB-1", "ESPEC") is not None
    assert _pdf(s, "AB-1", "ALLI") is not None

    estado = ff.estado(s, "AB-1", modo="PACKING", prefijo="2026", numero=1)
    assert estado["MAN"]["fotos"] == 2 and estado["ESPEC"]["fotos"] == 1 and estado["ALLI"]["fotos"] == 2
    assert estado["ESPEC"]["clasificacion"]["fotos"] == {"001.jpg": "PLACA"}
    assert estado["existe_en_bd"] is False

    # Borrar la primera de MAN reconstruye el PDF a 1 pagina, sin re-numerar
    # (la clasificacion de ESPEC queda intacta -- se borra por nombre, no por indice).
    ff.eliminar(s, "PACKING", "AB-1", "MAN", 0, prefijo="2026", numero=1)
    assert len(PdfReader(_pdf(s, "AB-1", "MAN")).pages) == 1


def test_agregar_devuelve_el_indice_que_creo_esa_llamada(cfg):
    """En modo packing dos dispositivos pueden subir al mismo modelo sin
    candado -- el índice que importa es el de la foto de ESTA llamada, nunca
    `estado(...)[tipo].fotos - 1` recalculado después (otro dispositivo pudo
    subir otra foto entre medio)."""
    s = cfg
    r1 = ff.agregar(s, "PACKING", "AB-9", "MAN", _jpg(), prefijo="2026", numero=1)
    assert r1["indice_agregado"] == 0
    # "Otro dispositivo" sube una foto más antes de que el primero mande la corregida.
    ff.agregar(s, "PACKING", "AB-9", "MAN", _jpg("blue"), prefijo="2026", numero=1)
    r3 = ff.agregar(s, "PACKING", "AB-9", "MAN", _jpg("green"), prefijo="2026", numero=1)
    assert r3["indice_agregado"] == 2


def test_reintento_con_el_mismo_foto_id_no_duplica_la_foto(cfg):
    """La respuesta se perdió y el celular reintenta (cola con copia en el celular): la misma foto
    no puede quedar dos veces; una foto distinta, o la misma id ya borrada, sí se guarda."""
    s = cfg
    kw = dict(prefijo="2026", numero=1)
    r1 = ff.agregar(s, "PACKING", "AB-11", "MAN", _jpg(), foto_id="abc123", **kw)
    r2 = ff.agregar(s, "PACKING", "AB-11", "MAN", _jpg(), foto_id="abc123", **kw)
    assert r1["indice_agregado"] == r2["indice_agregado"] == 0
    assert r2["MAN"]["fotos"] == 1
    r3 = ff.agregar(s, "PACKING", "AB-11", "MAN", _jpg("blue"), foto_id="otra99", **kw)
    assert r3["indice_agregado"] == 1
    ff.eliminar(s, "PACKING", "AB-11", "MAN", 0, **kw)  # borrada a propósito: se puede volver a subir
    r4 = ff.agregar(s, "PACKING", "AB-11", "MAN", _jpg(), foto_id="abc123", **kw)
    assert r4["MAN"]["fotos"] == 2
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(s, "PACKING", "AB-11", "MAN", _jpg(), foto_id="../x", **kw)


def test_video_reintentado_con_el_mismo_foto_id_no_se_duplica(cfg):
    import asyncio

    s = cfg
    mp4 = b"\x00\x00\x00ftypmp42" + b"\x00" * 64

    async def trozos():
        yield mp4

    async def subir():
        return await ff.agregar_video(s, "PACKING", "AB-12", trozos(), prefijo="2026", numero=1, foto_id="vid-001")

    asyncio.run(subir())
    asyncio.run(subir())  # reintento: la respuesta de la primera se perdió
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-12" / "VIDEO"
    assert len(list(root.glob("*.mp4"))) == 1


def test_corregida_se_usa_en_pdf_y_miniatura_sin_tocar_el_original(cfg):
    s = cfg
    r = ff.agregar(s, "PACKING", "AB-10", "MAN", _jpg("red"), prefijo="2026", numero=1)
    indice = r["indice_agregado"]
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-10"
    original_bytes = (root / "MAN" / "originales" / "001.jpg").read_bytes()

    ff.guardar_corregida(s, "PACKING", "AB-10", "MAN", indice, _jpg("blue"), prefijo="2026", numero=1)

    # El original en disco no cambió.
    assert (root / "MAN" / "originales" / "001.jpg").read_bytes() == original_bytes
    assert (root / "MAN" / "corregidas" / "001.jpg").is_file()
    # El PDF y la miniatura reflejan la corregida (azul), no el original (rojo).
    pagina_pdf = Image.open(io.BytesIO(_pdf_primera_pagina_como_jpg(_pdf(s, "AB-10", "MAN"))))
    assert _color_dominante(pagina_pdf) == "blue"
    miniatura = Image.open(io.BytesIO(ff.obtener_miniatura(s, "PACKING", "AB-10", "MAN", indice, prefijo="2026", numero=1)))
    assert _color_dominante(miniatura) == "blue"

    with pytest.raises(ff.FotoFuenteError):
        ff.guardar_corregida(s, "PACKING", "AB-10", "MAN", 5, _jpg(), prefijo="2026", numero=1)

    # Borrar la foto borra también su corregida.
    ff.eliminar(s, "PACKING", "AB-10", "MAN", indice, prefijo="2026", numero=1)
    assert not (root / "MAN" / "corregidas" / "001.jpg").exists()


def test_miniatura_version_cambia_con_corregida_y_v_vieja_da_409_tras_eliminar(cfg):
    """Fase 6, ajuste explícito de la orquestadora: `versiones[i]` (expuesta
    en `estado()`) cambia cuando llega una corregida para esa foto -- y una
    `v` vieja que apuntaba a un índice que ahora es OTRA foto (tras
    `eliminar` una de más adelante) tira 409, nunca sirve la miniatura
    equivocada bajo una URL que se creía `immutable`."""
    s = cfg
    ff.agregar(s, "PACKING", "AB-14", "MAN", _jpg("red"), prefijo="2026", numero=1)
    r = ff.agregar(s, "PACKING", "AB-14", "MAN", _jpg("blue"), prefijo="2026", numero=1)
    indice_segunda = r["indice_agregado"]

    estado_antes = ff.estado(s, "AB-14", modo="PACKING", prefijo="2026", numero=1)
    v_antes = estado_antes["MAN"]["versiones"][indice_segunda]
    assert v_antes is not None
    ff.obtener_miniatura(s, "PACKING", "AB-14", "MAN", indice_segunda, prefijo="2026", numero=1, v=v_antes)  # ok

    # Llega una corregida para esa misma foto -- la versión de ESE índice cambia.
    ff.guardar_corregida(s, "PACKING", "AB-14", "MAN", indice_segunda, _jpg("green"), prefijo="2026", numero=1)
    estado_despues = ff.estado(s, "AB-14", modo="PACKING", prefijo="2026", numero=1)
    v_despues = estado_despues["MAN"]["versiones"][indice_segunda]
    assert v_despues != v_antes

    with pytest.raises(ff.FotoFuenteVersionDesactualizadaError) as exc_info:
        ff.obtener_miniatura(s, "PACKING", "AB-14", "MAN", indice_segunda, prefijo="2026", numero=1, v=v_antes)
    assert exc_info.value.status_code == 409

    # Borrar la PRIMERA foto corre a la segunda (ahora corregida/verde) al
    # índice 0 -- la `v` vieja del índice 0 (que era la roja) ya no
    # corresponde a lo que hay ahí.
    v_indice_0_antes = estado_despues["MAN"]["versiones"][0]
    ff.eliminar(s, "PACKING", "AB-14", "MAN", 0, prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteVersionDesactualizadaError):
        ff.obtener_miniatura(s, "PACKING", "AB-14", "MAN", 0, prefijo="2026", numero=1, v=v_indice_0_antes)


def _color_dominante(img):
    r, g, b = img.convert("RGB").resize((1, 1)).getpixel((0, 0))
    return max((("red", r), ("green", g), ("blue", b)), key=lambda t: t[1])[0]


def _pdf_primera_pagina_como_jpg(ruta) -> bytes:
    from pypdf import PdfReader

    reader = PdfReader(ruta)
    imagenes = list(reader.pages[0].images)
    return imagenes[0].data


def test_mover_foto_intercambia_originales_corregidas_y_clasificacion(cfg):
    """Solo una de las dos fotos tiene `corregida` (pedido explícito de la
    orquestadora) -- el intercambio no debe fallar ni inventar un archivo
    para la que no la tiene."""
    s = cfg
    ff.agregar(s, "PACKING", "AB-13", "ESPEC", _jpg("red"), prefijo="2026", numero=1, categoria="PLACA")
    r = ff.agregar(s, "PACKING", "AB-13", "ESPEC", _jpg("blue"), prefijo="2026", numero=1, categoria="STICKER")
    indice_segunda = r["indice_agregado"]
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-13"

    # Solo la SEGUNDA foto ("002.jpg") tiene corregida.
    ff.guardar_corregida(s, "PACKING", "AB-13", "ESPEC", indice_segunda, _jpg("green"), prefijo="2026", numero=1)
    assert (root / "ESPEC" / "corregidas" / "002.jpg").is_file()
    assert not (root / "ESPEC" / "corregidas" / "001.jpg").exists()

    ff.mover_foto(s, "PACKING", "AB-13", "ESPEC", indice_segunda, "arriba", prefijo="2026", numero=1)

    # La corregida "viajó" con su foto: ahora en 001, no en 002.
    assert (root / "ESPEC" / "corregidas" / "001.jpg").is_file()
    assert not (root / "ESPEC" / "corregidas" / "002.jpg").exists()
    # La clasificación viajó junto con cada foto.
    estado = ff.estado(s, "AB-13", modo="PACKING", prefijo="2026", numero=1)
    assert estado["ESPEC"]["clasificacion"]["fotos"] == {"001.jpg": "STICKER", "002.jpg": "PLACA"}
    # El PDF refleja el nuevo orden: página 1 ahora es la corregida (verde).
    pagina1 = Image.open(io.BytesIO(_pdf_primera_pagina_como_jpg(_pdf(s, "AB-13", "ESPEC"))))
    assert _color_dominante(pagina1) == "green"

    with pytest.raises(ff.FotoFuenteError):
        ff.mover_foto(s, "PACKING", "AB-13", "ESPEC", 0, "arriba", prefijo="2026", numero=1)  # ya es la primera
    with pytest.raises(ff.FotoFuenteError):
        ff.mover_foto(s, "PACKING", "AB-13", "ESPEC", 0, "algo-raro", prefijo="2026", numero=1)


def test_miniatura_rechaza_indice_fuera_de_rango_y_modelo_con_traversal(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-2b", "ALLI", _jpg(), prefijo="2026", numero=1)

    contenido = ff.obtener_miniatura(s, "PACKING", "AB-2b", "ALLI", 0, prefijo="2026", numero=1)
    assert Image.open(io.BytesIO(contenido)).format == "JPEG"

    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_miniatura(s, "PACKING", "AB-2b", "ALLI", 1, prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_miniatura(s, "PACKING", "../X", "ALLI", 0, prefijo="2026", numero=1)


def test_agregar_concurrente_no_pisa_fotos_de_otro_dispositivo(cfg):
    """Regresión del candado global (`_con_candado`): en modo packing dos
    dispositivos suben al mismo modelo/tipo a la vez, SIN candado de modelo
    (a propósito, ver docstring del módulo). Sin el lock, ambos podían
    calcular el mismo `n = int(fotos[-1].stem) + 1` y el segundo pisaba el
    archivo del primero, sin error -- acá tienen que quedar 2 fotos."""
    s = cfg
    barrera = threading.Barrier(2)
    errores: list[Exception] = []

    def subir(color):
        barrera.wait()
        try:
            ff.agregar(s, "PACKING", "AB-11", "ALLI", _jpg(color), prefijo="2026", numero=1)
        except Exception as exc:  # pragma: no cover - se reporta en el assert de abajo
            errores.append(exc)

    hilos = [threading.Thread(target=subir, args=(color,)) for color in ("red", "blue")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert not errores
    estado = ff.estado(s, "AB-11", modo="PACKING", prefijo="2026", numero=1)
    assert estado["ALLI"]["fotos"] == 2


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


def test_pdf_se_arma_en_diferido_recien_al_pedirlo(cfg):
    """Fase 6: `agregar` ya NO rearma el PDF en el momento (medido: 0.43s la
    foto 1, 1.64s la 40, bajo el `_LOCK` global que bloquea a TODOS los
    dispositivos del packing) -- solo marca "pendiente" borrando el PDF
    vigente (`_marcar_pdf_pendiente`). Recién se arma cuando alguien lo pide
    de verdad (`resolver_fuentes_bigdata` -> `_asegurar_pdf`)."""
    s = cfg
    for color in ("red", "blue", "green"):
        ff.agregar(s, "PACKING", "AB-30", "MAN", _jpg(color), prefijo="2026", numero=1)

    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-30"
    assert not (root / "MAN" / "AB-30_MAN.pdf").exists()  # todavía pendiente, nadie lo pidió

    fuentes = ff.resolver_fuentes_bigdata(s, "AB-30")
    assert len(PdfReader(fuentes["archivos"]["MAN"]).pages) == 3
    assert (root / "MAN" / "AB-30_MAN.pdf").is_file()  # ahora sí

    # Pedirlo de nuevo sin ninguna mutación de por medio no lo vuelve a
    # armar -- mismo archivo en disco.
    mtime_antes = (root / "MAN" / "AB-30_MAN.pdf").stat().st_mtime_ns
    ff.resolver_fuentes_bigdata(s, "AB-30")
    assert (root / "MAN" / "AB-30_MAN.pdf").stat().st_mtime_ns == mtime_antes


def test_man_importado_nunca_se_toca_al_mutar_otro_grupo(cfg):
    """Ajuste explícito de la orquestadora: un PDF de manual IMPORTADO
    (marcador `.importado`) ES el PDF -- no hay fotos de las que rearmarlo.
    Ninguna mutación de OTRO grupo (ni ningún camino que llegue a MAN) lo
    puede borrar ni rearmar; tiene que quedar byte a byte igual."""
    s = cfg
    contenido_original = b"%PDF-1.4 contenido original del manual importado"
    ff.importar_manual_pdf(s, "PACKING", "AB-31", contenido_original, prefijo="2026", numero=1)
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-31"
    ruta_man = root / "MAN" / "AB-31_MAN.pdf"
    assert ruta_man.read_bytes() == contenido_original

    # Mutaciones de OTROS grupos -- ninguna debería tocar MAN.
    ff.agregar(s, "PACKING", "AB-31", "ESPEC", _jpg(), prefijo="2026", numero=1, categoria="PLACA")
    ff.agregar(s, "PACKING", "AB-31", "ALLI", _jpg(), prefijo="2026", numero=1)
    r = ff.agregar(s, "PACKING", "AB-31", "ALLI", _jpg("blue"), prefijo="2026", numero=1)
    ff.guardar_corregida(s, "PACKING", "AB-31", "ALLI", r["indice_agregado"], _jpg("green"), prefijo="2026", numero=1)
    ff.mover_foto(s, "PACKING", "AB-31", "ALLI", 0, "abajo", prefijo="2026", numero=1)
    ff.eliminar(s, "PACKING", "AB-31", "ESPEC", 0, prefijo="2026", numero=1)
    assert ruta_man.read_bytes() == contenido_original

    # El lector (resolver_fuentes_bigdata / _asegurar_pdf) tampoco lo toca.
    fuentes = ff.resolver_fuentes_bigdata(s, "AB-31")
    assert fuentes["archivos"]["MAN"] == ruta_man
    assert ruta_man.read_bytes() == contenido_original

    # mover_a_grupo hacia MAN se rechaza de entrada (destino importado) --
    # ningún camino llega a rearmar/pisar el importado.
    with pytest.raises(ff.FotoFuenteError):
        ff.mover_a_grupo(s, "PACKING", "AB-31", "ALLI", 0, "MAN", prefijo="2026", numero=1)
    assert ruta_man.read_bytes() == contenido_original


def test_asegurar_pdf_bajo_el_mismo_lock_no_pierde_una_foto_concurrente(cfg, monkeypatch):
    """Ajuste explícito de la orquestadora: `_asegurar_pdf` (lado lector)
    corre bajo el MISMO `_LOCK` que `agregar` (lado mutador). Sin esto, un
    `agregar` que entra justo mientras se arma el PDF podría terminar con un
    PDF que YA NO incluye la foto recién subida -- y nadie la volvería a
    marcar pendiente (esa foto ya se subió; ningún mutador posterior la
    toca de nuevo), quedando perdida para siempre del PDF."""
    s = cfg
    ff.agregar(s, "PACKING", "AB-32", "MAN", _jpg("red"), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-32", "MAN", _jpg("blue"), prefijo="2026", numero=1)

    original = ff._rearmar_pdf
    entro_a_armar = threading.Event()
    seguir_armando = threading.Event()
    resultado: dict = {}

    def _rearmar_pdf_lento(root, modelo, tipo):
        # `resolver_fuentes_bigdata` llama `_asegurar_pdf` para los 3 tipos
        # (MAN/ESPEC/ALLI) -- acá solo hay fotos en MAN, así que es el único
        # que de verdad entra a rearmar (los otros dos, sin fotos, ni
        # siquiera llegan a este monkeypatch -- `_fotos` vacío hace que
        # `_rearmar_pdf` real solo haga `unlink`, pero acá NUNCA se llega a
        # eso porque `destino.is_file()` ya es False y no hay nada pendiente
        # que journalear). Solo interesa medir el caso MAN.
        if tipo != "MAN":
            original(root, modelo, tipo)
            return
        entro_a_armar.set()
        assert seguir_armando.wait(timeout=5), "el hilo lector no se liberó -- ¿_asegurar_pdf no tomó el lock?"
        original(root, modelo, tipo)
        # Todavía DENTRO de `_asegurar_pdf` acá -- sigue bajo su `_LOCK`, así
        # que leer el PDF recién armado en este punto exacto es seguro: el
        # mutador (más abajo) sigue bloqueado esperando el mismo lock y no
        # puede haberlo borrado todavía. Leerlo DESPUÉS de los `join()` sería
        # tarde -- el mutador ya lo habría vuelto a marcar pendiente.
        destino = ff._pdf_destino(root, modelo, tipo)
        resultado["paginas_durante_el_armado"] = len(PdfReader(destino).pages)

    monkeypatch.setattr(ff, "_rearmar_pdf", _rearmar_pdf_lento)

    hilo_lector = threading.Thread(target=lambda: ff.resolver_fuentes_bigdata(s, "AB-32"))
    hilo_lector.start()
    assert entro_a_armar.wait(timeout=5)  # ya está armando, con _LOCK tomado

    # "Otro dispositivo" sube una foto más MIENTRAS se arma -- tiene que
    # quedar bloqueado por el mismo _LOCK hasta que el lector termine.
    hilo_mutador = threading.Thread(
        target=lambda: ff.agregar(s, "PACKING", "AB-32", "MAN", _jpg("green"), prefijo="2026", numero=1)
    )
    hilo_mutador.start()

    seguir_armando.set()  # el lector arma con las 2 fotos que había al entrar
    hilo_lector.join(timeout=5)
    hilo_mutador.join(timeout=5)

    assert resultado["paginas_durante_el_armado"] == 2

    # La 3ª foto, subida DESPUÉS de que el lector soltara el lock, volvió a
    # marcar el PDF pendiente -- el PRÓXIMO lector arma las 3, nunca se
    # queda pisado en 2 para siempre.
    fuentes_finales = ff.resolver_fuentes_bigdata(s, "AB-32")
    assert len(PdfReader(fuentes_finales["archivos"]["MAN"]).pages) == 3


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


def test_candado_independiente_dueno_conflicto_y_liberacion(cfg, tmp_path):
    s = _con_zk(cfg, tmp_path, [("AB-6", "SKU-AB-6")])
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

    # Fase 3: tomarlo de nuevo por DEFECTO continúa la ÚLTIMA captura
    # independiente ya existente -- ya no crea una nueva en silencio (eso
    # hacía parecer que "se perdió todo" al retomar). Sigue siendo un
    # `tomado_at` nuevo (la fila del candado sí se reescribe), pero la
    # CARPETA (captura_ts) es la misma.
    segunda_toma = ff.tomar_candado(s, "AB-6", "device-A")
    assert segunda_toma["tomado_at"] != primera_toma["tomado_at"]
    ff.agregar(s, "INDEPENDIENTE", "AB-6", "ALLI", _jpg("blue"), device_id="device-A")
    capturas = ff.listar_capturas(s, "AB-6")
    assert len(capturas) == 1


def test_tomar_candado_nueva_fuerza_captura_distinta(cfg, tmp_path):
    """`nueva=True` (botón explícito "Empezar captura nueva") es la ÚNICA
    forma de generar una carpeta distinta aunque ya exista una captura
    independiente previa para el modelo."""
    s = _con_zk(cfg, tmp_path, [("AB-12", "SKU-AB-12")])
    ff.tomar_candado(s, "AB-12", "device-A")
    ff.agregar(s, "INDEPENDIENTE", "AB-12", "ALLI", _jpg(), device_id="device-A")
    ff.liberar_candado(s, "AB-12", "device-A")

    ff.tomar_candado(s, "AB-12", "device-A", nueva=True)
    ff.agregar(s, "INDEPENDIENTE", "AB-12", "ALLI", _jpg("blue"), device_id="device-A")

    capturas = ff.listar_capturas(s, "AB-12")
    assert len(capturas) == 2
    assert len({c["root"] for c in capturas}) == 2


def test_tomar_bigdata_captura_lock_nunca_pisa_al_dueno(cfg, tmp_path):
    """`tomar_bigdata_captura_lock` es INSERT + ON CONFLICT DO NOTHING, no
    DO UPDATE: simula la carrera real -- dos dispositivos pasan el SELECT de
    `tomar_candado` casi a la vez (el SELECT no bloquea), pero solo uno debe
    ganar el INSERT. Se llama la función de `history_db` directo, como pidió
    la orquestadora, en vez de pasar por `ff.tomar_candado` dos veces."""
    from app.services import history_db

    s = _con_zk(cfg, tmp_path, [("AB-8", "SKU-AB-8")])
    ff.tomar_candado(s, "AB-8", "device-A")
    with history_db.session(s.META_DB_PATH) as conn:
        fila = history_db.tomar_bigdata_captura_lock(
            conn, modelo="AB-8", device_id="device-B",
            captura_ts="99999999-999999", ahora="2099-01-01T00:00:00",
        )
    assert fila["device_id"] == "device-A"
    assert ff.estado_candado(s, "AB-8", "device-B")["mio"] is False
    assert ff.estado_candado(s, "AB-8", "device-A")["mio"] is True


def test_independiente_con_sku_resuelve_a_modelo_real(cfg, tmp_path):
    """Bug real 2026-09-22: el usuario escribió el SKU '23419' y el modo
    independiente lo tomó como modelo literal, creando
    BIGDATA/INDEPENDIENTE/23419. Con ZK de por medio, tiene que resolver al
    modelo real antes de tomar el candado o crear cualquier carpeta."""
    s = _con_zk(cfg, tmp_path, [("XL-20011022", "23419")])

    estado = ff.estado_candado(s, "23419", "device-A")
    assert estado == {"modelo": "XL-20011022", "tomado": False}

    tomado = ff.tomar_candado(s, "23419", "device-A")
    assert tomado["modelo"] == "XL-20011022"
    ff.agregar(s, "INDEPENDIENTE", "XL-20011022", "ALLI", _jpg(), device_id="device-A")

    assert not (s.BIGDATA_DIR / "INDEPENDIENTE" / "23419").exists()
    assert (s.BIGDATA_DIR / "INDEPENDIENTE" / "XL-20011022").is_dir()


def test_independiente_codigo_inexistente_o_ambiguo_no_crea_nada(cfg, tmp_path):
    s = _con_zk(cfg, tmp_path, [("DUP", "1"), ("DUP", "2")])  # mismo CODIGO dos veces -> ambiguo

    with pytest.raises(ff.FotoFuenteError):
        ff.estado_candado(s, "NOEXISTE", "device-A")
    with pytest.raises(ff.FotoFuenteError):
        ff.tomar_candado(s, "NOEXISTE", "device-A")
    with pytest.raises(ff.FotoFuenteError):
        ff.tomar_candado(s, "DUP", "device-A")  # ambiguo, tampoco crea nada

    assert not s.BIGDATA_DIR.exists()
    from app.services import history_db
    with history_db.session(s.META_DB_PATH) as conn:
        assert history_db.get_bigdata_captura_lock(conn, "NOEXISTE") is None
        assert history_db.get_bigdata_captura_lock(conn, "DUP") is None


def test_liberar_candado_usa_la_clave_exacta_sin_resolver(cfg, tmp_path):
    """Ajuste explícito de la orquestadora: `liberar_candado` NUNCA resuelve
    -- si resolviera, un candado tomado con un SKU que hoy ya no resuelve
    igual (o que se liberó con el modelo real directamente) quedaría
    imposible de soltar desde la app."""
    s = _con_zk(cfg, tmp_path, [("XL-1", "SKU-1")])
    ff.tomar_candado(s, "SKU-1", "device-A")  # toma, resuelve y guarda bajo "XL-1"

    # Liberar con el SKU (sin resolver) no encuentra el candado real bajo
    # "XL-1" -- no libera nada, pero tampoco rompe.
    ff.liberar_candado(s, "SKU-1", "device-A")
    assert ff.estado_candado(s, "SKU-1", "device-A")["tomado"] is True

    # Liberar con la clave EXACTA (el modelo ya resuelto) sí funciona.
    ff.liberar_candado(s, "XL-1", "device-A")
    assert ff.estado_candado(s, "SKU-1", "device-A")["tomado"] is False


def test_resolver_codigos_independiente_masivo(cfg, tmp_path):
    s = _con_zk(cfg, tmp_path, [("XL-1", "SKU-1"), ("XL-2", "SKU-2")])

    resultados = ff.resolver_codigos_independiente(s, ["SKU-1", "XL-2", "NOEXISTE"])

    assert resultados[0] == {"codigo": "SKU-1", "modelo": "XL-1", "error": None}
    assert resultados[1] == {"codigo": "XL-2", "modelo": "XL-2", "error": None}
    assert resultados[2]["modelo"] is None
    assert resultados[2]["error"]


def test_catalogo_packing_ordena_por_fila_de_zk(cfg, tmp_path):
    """Fase 3, Tanda B. El packing trae los modelos en el orden B, A, SINZK
    -- el catálogo tiene que salir ordenado por FILA DE ZK (A antes que B,
    ninguno de los dos es el orden del packing) y el que no tiene fila en ZK
    va al final, marcado."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A"), ("MOD-B", "SKU-B"), ("MOD-C", "SKU-C")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-B", "MOD-A", "MOD-C", "MOD-SINZK"])

    tarjetas = ff.catalogo_packing(s, "P2026", 1)

    assert [t["modelo"] for t in tarjetas] == ["MOD-A", "MOD-B", "MOD-C", "MOD-SINZK"]
    assert tarjetas[0]["sku"] == "SKU-A" and tarjetas[0]["descripcion"] == "Producto MOD-A"
    assert tarjetas[3]["excel_row"] is None


def test_catalogo_packing_referencia_es_siempre_portal_y_llegada_es_de_este_packing(cfg, tmp_path):
    """Fase 7 (reemplaza la Fase 5): "Referencia" (antigua) es SIEMPRE la
    foto del repositorio SAFARI por SKU, nunca una foto de BIGDATA. "Llegó"
    (nueva) es la PRIMERA foto ALLI de la captura de ESTE packing puntual --
    nunca `ultima_captura` (que podría ser una captura independiente
    posterior, de otro contexto): se prueba agregando una captura
    independiente MÁS RECIENTE con una foto ALLI distinta, y confirmando que
    "Llegó" sigue siendo la del packing."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-B", "24002")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B"])
    s = _con_safari(s, tmp_path, {"24001": _png_rgb("blue")})
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg("green"), prefijo="2026", numero=1)

    # Captura independiente MÁS RECIENTE del mismo modelo -- sería la que
    # gana `ultima_captura`, pero "Llegó" no debe usarla.
    ff.tomar_candado(s, "MOD-A", "device-1")
    ff.agregar(s, "INDEPENDIENTE", "MOD-A", "ALLI", _jpg("red"), device_id="device-1")
    assert ff.ultima_captura(s, "MOD-A")["modo"] == "INDEPENDIENTE"

    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}
    assert tarjetas["MOD-A"]["tiene_referencia"] is True
    assert tarjetas["MOD-A"]["tiene_llegada"] is True
    assert tarjetas["MOD-B"]["tiene_referencia"] is False
    assert tarjetas["MOD-B"]["tiene_llegada"] is False

    azul = Image.open(io.BytesIO(ff.obtener_foto_referencia(s, "MOD-A"))).convert("RGB").resize((1, 1)).getpixel((0, 0))
    verde = Image.open(io.BytesIO(ff.obtener_foto_llegada(s, "2026", 1, "MOD-A"))).convert("RGB").resize((1, 1)).getpixel((0, 0))
    assert azul[2] > azul[0] and azul[2] > azul[1]  # azul domina (portal)
    assert verde[1] > verde[0] and verde[1] > verde[2]  # verde domina (packing, no la roja independiente)

    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_foto_referencia(s, "MOD-B")
    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_foto_llegada(s, "2026", 1, "MOD-B")


def test_foto_referencia_version_desactualizada_da_409_y_sin_foto_da_404(cfg, tmp_path):
    """Fase 6: URL versionada `?v=` -- coincide, sirve normal (y puede
    cachearse `immutable` un año del lado del cliente); no coincide, 409 (el
    cliente tiene una URL vieja, nunca se sirve contenido nuevo bajo ella);
    sin foto, 404 SIEMPRE, incluso pidiendo una versión."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])
    s = _con_safari(s, tmp_path, {"24001": _png_rgb("blue")})

    tarjeta = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}["MOD-A"]
    assert tarjeta["referencia_v"] is not None

    ff.obtener_foto_referencia(s, "MOD-A", v=tarjeta["referencia_v"])  # versión correcta, no tira nada

    with pytest.raises(ff.FotoFuenteVersionDesactualizadaError) as exc_info:
        ff.obtener_foto_referencia(s, "MOD-A", v="123")  # versión vieja/inventada
    assert exc_info.value.status_code == 409

    with pytest.raises(ff.FotoFuenteNoEncontradaError) as exc_info2:
        ff.obtener_foto_referencia(s, "MOD-B-SIN-FOTO", v="123")
    assert exc_info2.value.status_code == 404


def test_referencia_prefiere_safari_y_el_scrapeo_es_respaldo(cfg, tmp_path):
    """2026-11-26 (invierte 2026-10-01): SAFARI (lo que muestra nuestra página) gana siempre;
    la `<MODELO>_ALLI/<MODELO>_A.*` del scrapeo solo cubre lo que SAFARI no tiene."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-NEW", "24009")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-NEW"])
    s = _con_safari(s, tmp_path, {"24001": _png_rgb("blue")})
    for modelo, color in (("MOD-NEW", "green"), ("MOD-A", "red")):  # MOD-A tiene SAFARI azul Y scrapeo rojo
        carpeta = s.TOGROUP_PIPELINE_DIR / "BASURA_UI" / f"{modelo}_ALLI"
        carpeta.mkdir(parents=True)
        (carpeta / f"{modelo}_A.jpg").write_bytes(_jpg(color))

    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}
    assert tarjetas["MOD-NEW"]["tiene_referencia"] is True
    verde = Image.open(io.BytesIO(ff.obtener_foto_referencia(s, "MOD-NEW"))).convert("RGB").resize((1, 1)).getpixel((0, 0))
    azul = Image.open(io.BytesIO(ff.obtener_foto_referencia(s, "MOD-A"))).convert("RGB").resize((1, 1)).getpixel((0, 0))
    assert verde[1] > verde[0] and verde[1] > verde[2]  # sin SAFARI, responde el scrapeo
    assert azul[2] > azul[0] and azul[2] > azul[1]  # SAFARI gana sobre el scrapeo
    # La pasarela sigue con la del scrapeo detrás de la de SAFARI.
    assert [p.name for p in ff.fotos_referencia(s, "MOD-A")][1:] == ["MOD-A_A.jpg"]


def test_a_rgb_compone_sobre_blanco_en_vez_de_dejar_basura_bajo_alfa_0():
    """Unidad del helper -- pixel opaco pasa igual, pixel transparente sale
    BLANCO (nunca la basura roja que tenía debajo)."""
    rgb = ff._a_rgb(Image.open(io.BytesIO(_png_rgba_con_basura_bajo_transparencia())))
    assert rgb.mode == "RGB"
    assert rgb.getpixel((2, 2)) == (0, 0, 255)  # mitad opaca azul, sin cambios
    assert rgb.getpixel((15, 2)) == (255, 255, 255)  # mitad "transparente" -- blanco, no la basura roja


def test_referencia_rgba_con_basura_bajo_transparencia_sale_blanca_no_roja(cfg, tmp_path):
    """Fase 7: BUG real reproducido con `TFBLI2123_A.png` (RGBA con rayas de
    colores bajo los píxeles totalmente transparentes) -- la miniatura de
    "Referencia" (ahora resuelta en SAFARI por SKU, ver
    `test_catalogo_packing_referencia_es_siempre_portal_...`) tiene que
    mostrar blanco ahí, nunca la basura."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001")])
    s = _con_safari(s, tmp_path, {"24001": _png_rgba_con_basura_bajo_transparencia()})

    # JPEG (calidad 80, `_miniatura_desde`) mete algo de ruido en los bordes
    # -- se admite una tolerancia chica, nunca la basura roja (que dejaría
    # un canal rojo alto en vez de bajo).
    miniatura = Image.open(io.BytesIO(ff.obtener_foto_referencia(s, "MOD-A"))).convert("RGB")
    transparente = miniatura.resize((20, 20)).getpixel((15, 2))
    opaco = miniatura.resize((20, 20)).getpixel((2, 2))
    assert all(c > 240 for c in transparente)  # blanco (con margen de ruido JPEG), nunca la basura roja
    assert opaco[2] > opaco[0] and opaco[2] > opaco[1]  # azul sigue dominando


def test_modelo_con_barra_se_ve_y_cruza_con_zk(cfg, tmp_path):
    """Packing 2026-94: un repuesto "X-SP-15/25" tumbaba todo el catálogo.
    Ahora va como "X-SP-15∕25" (carpeta y URL válidas) y cruza con ZK por el real."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A"), ("TG1-SP-15/25", "SKU-B")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "TG1-SP-15/25", "MAL*X"])

    tarjetas = ff.catalogo_packing(s, "P2026", 1)

    assert [t["modelo"] for t in tarjetas] == ["MOD-A", "TG1-SP-15∕25"]
    assert tarjetas[1]["sku"] == "SKU-B" and tarjetas[1]["es_repuesto"]
    assert ff.resolver_codigos_independiente(s, ["SKU-B"])[0]["modelo"] == "TG1-SP-15∕25"
    ff.agregar(s, "PACKING", "TG1-SP-15∕25", "MAN", _jpg(), prefijo="P2026", numero=1)
    assert ff.catalogo_packing(s, "P2026", 1)[1]["fotos_packing"] == 1


def test_catalogo_packing_trae_la_evidencia_de_la_observacion(cfg, tmp_path):
    """2026-11-28: la tarjeta trae las fotos OBS de ESTE packing, para verlas sin entrar al modelo."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])
    assert ff.catalogo_packing(s, "P2026", 1)[0]["evidencia"] == {"versiones": [], "videos": 0}

    ff.agregar(s, "PACKING", "MOD-A", "OBS", _jpg(), prefijo="P2026", numero=1, motivo="Diferencia de Diseño (ID)")
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="P2026", numero=1)

    evidencia = ff.catalogo_packing(s, "P2026", 1)[0]["evidencia"]
    assert len(evidencia["versiones"]) == 1 and evidencia["versiones"][0]  # solo la de OBS, con su versión
    assert evidencia["videos"] == 0


def test_catalogo_packing_todos_incluye_no_new_con_es_new_correcto(cfg, tmp_path, monkeypatch):
    """Fase 6, Tanda C: por defecto (`solo_new=True`, "Solo nuevos") el
    comportamiento es EXACTO al de siempre. `solo_new=False` ("Todos")
    también trae los modelos que no están NEW hoy, cada uno con su propio
    `es_new`."""
    s = _con_zk(cfg, tmp_path, [("MOD-NEW", "SKU-N"), ("MOD-VIEJO", "SKU-V")])
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir(exist_ok=True)
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {
            "source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL",
            "header_row": 4, "modelo_col": "CODIGO",
        },
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    ws.append([]); ws.append([]); ws.append([])
    ws.append(["Item", "CODIGO", "X", "Y", "Nª PCK", "Nª DESC PCK", "Descripcion", "NEW"])
    ws.append([1, "MOD-NEW", None, None, 1, "P2026-1-001", "desc", "NEW"])
    ws.append([2, "MOD-VIEJO", None, None, 1, "P2026-1-002", "desc", "USADO"])
    wb.save(tmp_path / "contenedores.xlsx")
    s = s.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
    })

    # 2026-12-12: lo que no existe en BD_PRODUCTOS es NEW aunque el Excel de contenedores no lo diga.
    from app.services import excel_reader
    assert [t["modelo"] for t in ff.catalogo_packing(s, "P2026", 1)] == ["MOD-NEW", "MOD-VIEJO"]
    monkeypatch.setattr(excel_reader, "get_bd_productos_cache", lambda _s: SimpleNamespace(index_modelo={"MOD-VIEJO": 0}))

    solo_nuevos = ff.catalogo_packing(s, "P2026", 1)
    assert [t["modelo"] for t in solo_nuevos] == ["MOD-NEW"]
    assert solo_nuevos[0]["es_new"] is True

    todos = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1, solo_new=False)}
    assert set(todos) == {"MOD-NEW", "MOD-VIEJO"}
    assert todos["MOD-NEW"]["es_new"] is True
    assert todos["MOD-VIEJO"]["es_new"] is False


def test_foto_grande_es_mas_grande_que_la_miniatura(cfg, tmp_path):
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])
    # Más grande que las dos miniaturas (400/1600) -- si la foto de origen
    # fuera más chica que 1600, `Image.thumbnail` nunca agranda y la prueba
    # no distinguiría "chica" de "grande" (ambas quedarían en el tamaño
    # original, sin comprimir).
    grande_origen = io.BytesIO()
    Image.new("RGB", (2000, 1500), "green").save(grande_origen, "JPEG")
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", grande_origen.getvalue(), prefijo="2026", numero=1)

    chica = Image.open(io.BytesIO(ff.obtener_foto_llegada(s, "2026", 1, "MOD-A")))
    grande = Image.open(io.BytesIO(ff.obtener_foto_llegada(s, "2026", 1, "MOD-A", grande=True)))
    assert max(grande.size) > max(chica.size)


def test_catalogo_packing_estado_rojo_verde_ambar(cfg, tmp_path):
    """ROJO: nada capturado. VERDE: hay foto de Producto (sola alcanza, desde
    2026-10-01). Todo lo demás (sin Producto): ÁMBAR. Calculado sobre la captura de ESTE
    packing -- nunca `ultima_captura`."""
    s = _con_zk(cfg, tmp_path, [("MOD-ROJO", "S1"), ("MOD-AMBAR", "S2"), ("MOD-VERDE", "S3"), ("MOD-SINPLACA", "S4")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-ROJO", "MOD-AMBAR", "MOD-VERDE", "MOD-SINPLACA"])

    ff.agregar(s, "PACKING", "MOD-AMBAR", "ESPEC", _jpg(), prefijo="2026", numero=1)  # sin Producto

    ff.agregar(s, "PACKING", "MOD-VERDE", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-VERDE", "ESPEC", _jpg(), prefijo="2026", numero=1)

    ff.agregar(s, "PACKING", "MOD-SINPLACA", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.guardar_nota_espec(s, "PACKING", "MOD-SINPLACA", sin_placa=True, nota="", prefijo="2026", numero=1)

    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}
    assert tarjetas["MOD-ROJO"]["estado"] == "rojo"
    assert tarjetas["MOD-AMBAR"]["estado"] == "ambar"
    assert tarjetas["MOD-VERDE"]["estado"] == "verde"
    assert tarjetas["MOD-SINPLACA"]["estado"] == "verde"
    # Solo foto de Producto, sin Especificaciones ni "sin placa": verde.
    ff.agregar(s, "PACKING", "MOD-ROJO", "ALLI", _jpg(), prefijo="2026", numero=1)
    assert {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}["MOD-ROJO"]["estado"] == "verde"


def test_catalogo_packing_expone_observaciones_de_calidad(cfg, tmp_path):
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])

    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}
    assert tarjetas["MOD-A"]["observaciones"] == {"chips": [], "texto": ""}

    ff.guardar_observaciones(
        s, "PACKING", "MOD-A", chips=["Accesorio faltante (CCA)", "Caja Rota (CCA)"], texto="Faltó el cargador",
        usuario="QC", prefijo="2026", numero=1,
    )
    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}
    assert tarjetas["MOD-A"]["observaciones"] == {"chips": ["Accesorio faltante (CCA)", "Caja Rota (CCA)"], "texto": "Faltó el cargador"}
    # Las observaciones no cambian el color -- sigue rojo, sin ninguna fuente.
    assert tarjetas["MOD-A"]["estado"] == "rojo"


def test_guardar_observaciones_rechaza_chip_desconocido_y_recorta_texto(cfg, tmp_path):
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])

    with pytest.raises(ff.FotoFuenteError):
        ff.guardar_observaciones(s, "PACKING", "MOD-A", chips=["Inventado"], texto="", usuario="QC", prefijo="2026", numero=1)

    estado = ff.guardar_observaciones(
        s, "PACKING", "MOD-A", chips=[], texto="x" * 600, usuario="QC", prefijo="2026", numero=1,
    )
    assert len(estado["observaciones"]["texto"]) == 500


def test_catalogo_packing_incluye_contadores_por_tipo(cfg, tmp_path):
    """Fase 4: cada tarjeta trae MAN/ESPEC/ALLI de la última captura, sin
    ninguna captura los 3 quedan en 0 -- reusa `_estado_capturas`, nunca
    reimplementa el conteo."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "SKU-A"), ("MOD-B", "SKU-B")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B"])
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "MOD-A", "MAN", _jpg(), prefijo="2026", numero=1)

    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}

    assert tarjetas["MOD-A"]["alli"] == 2 and tarjetas["MOD-A"]["man"] == 1 and tarjetas["MOD-A"]["espec"] == 0
    assert tarjetas["MOD-B"]["man"] == 0 and tarjetas["MOD-B"]["espec"] == 0 and tarjetas["MOD-B"]["alli"] == 0


def test_estado_capturas_expone_categorias_espec_alineadas_por_indice(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-20", "ESPEC", _jpg("red"), prefijo="2026", numero=1, categoria="PLACA")
    ff.agregar(s, "PACKING", "AB-20", "ESPEC", _jpg("blue"), prefijo="2026", numero=1)  # sin categoría

    estado = ff.estado(s, "AB-20", modo="PACKING", prefijo="2026", numero=1)

    assert estado["ESPEC"]["categorias"] == ["PLACA", None]


def test_establecer_categoria_espec_pone_cambia_y_borra(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-21", "ESPEC", _jpg(), prefijo="2026", numero=1)

    estado = ff.establecer_categoria_espec(s, "PACKING", "AB-21", 0, "STICKER", prefijo="2026", numero=1)
    assert estado["ESPEC"]["categorias"] == ["STICKER"]

    estado = ff.establecer_categoria_espec(s, "PACKING", "AB-21", 0, "TABLA", prefijo="2026", numero=1)
    assert estado["ESPEC"]["categorias"] == ["TABLA"]

    estado = ff.establecer_categoria_espec(s, "PACKING", "AB-21", 0, None, prefijo="2026", numero=1)
    assert estado["ESPEC"]["categorias"] == [None]

    with pytest.raises(ff.FotoFuenteError):
        ff.establecer_categoria_espec(s, "PACKING", "AB-21", 0, "NO-EXISTE", prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.establecer_categoria_espec(s, "PACKING", "AB-21", 5, "PLACA", prefijo="2026", numero=1)


def test_mover_a_grupo_rearma_los_dos_pdf_y_lleva_corregida_y_clasificacion(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-22", "ESPEC", _jpg("red"), prefijo="2026", numero=1)
    r = ff.agregar(s, "PACKING", "AB-22", "ESPEC", _jpg("blue"), prefijo="2026", numero=1, categoria="PLACA")
    indice = r["indice_agregado"]
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-22"
    ff.guardar_corregida(s, "PACKING", "AB-22", "ESPEC", indice, _jpg("green"), prefijo="2026", numero=1)
    assert (root / "ESPEC" / "corregidas" / "002.jpg").is_file()

    estado = ff.mover_a_grupo(s, "PACKING", "AB-22", "ESPEC", indice, "ALLI", prefijo="2026", numero=1)

    # Se fue de ESPEC la foto con PLACA -- queda solo la roja (001), que
    # nunca tuvo categoría.
    assert estado["ESPEC"]["fotos"] == 1 and estado["ESPEC"]["categorias"] == [None]
    assert estado["ALLI"]["fotos"] == 1
    # La corregida viajó con la foto -- ya no está en ESPEC, sí en ALLI.
    assert not (root / "ESPEC" / "corregidas" / "002.jpg").exists()
    assert (root / "ALLI" / "corregidas" / "001.jpg").is_file()
    # Los 2 PDF quedan coherentes con lo que hay en cada carpeta.
    pagina_alli = Image.open(io.BytesIO(_pdf_primera_pagina_como_jpg(_pdf(s, "AB-22", "ALLI"))))
    assert _color_dominante(pagina_alli) == "green"  # la corregida, no el original azul
    pagina_espec = Image.open(io.BytesIO(_pdf_primera_pagina_como_jpg(_pdf(s, "AB-22", "ESPEC"))))
    assert _color_dominante(pagina_espec) == "red"

    # Entra a ESPEC de vuelta SIN inventar categoría (perdió el PLACA que
    # tenía antes de salir) -- pero la corregida sigue viajando con ella.
    estado = ff.mover_a_grupo(s, "PACKING", "AB-22", "ALLI", 0, "ESPEC", prefijo="2026", numero=1)
    assert estado["ESPEC"]["fotos"] == 2 and estado["ESPEC"]["categorias"] == [None, None]
    assert estado["ALLI"]["fotos"] == 0
    assert (root / "ESPEC" / "corregidas" / "002.jpg").is_file()


def test_mover_a_grupo_rechaza_mismo_tipo_y_destino_importado(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-23", "ALLI", _jpg(), prefijo="2026", numero=1)
    ff.importar_manual_pdf(s, "PACKING", "AB-23", b"%PDF-1.4 fake", prefijo="2026", numero=1)

    with pytest.raises(ff.FotoFuenteError):
        ff.mover_a_grupo(s, "PACKING", "AB-23", "ALLI", 0, "ALLI", prefijo="2026", numero=1)
    with pytest.raises(ff.FotoFuenteError):
        ff.mover_a_grupo(s, "PACKING", "AB-23", "ALLI", 0, "MAN", prefijo="2026", numero=1)  # MAN ya es PDF importado


# --- Descarga del PDF de fuentes (visor en ventana propia, Tanda B) ---------

def test_descarga_pdf_arma_el_pendiente_y_el_nombre_sale_limpio(cfg):
    s = cfg
    for color in ("red", "blue"):
        ff.agregar(s, "PACKING", "AB-40", "MAN", _jpg(color), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB 41", "ALLI", _jpg(), prefijo="2026", numero=1)

    # El PDF está pendiente (nadie lo pidió) -- la descarga lo arma, y el
    # tipo se acepta sin importar mayúsculas.
    contenido, nombre = ff.obtener_pdf_fuente(s, "2026", 1, "AB-40", "man")
    assert nombre == "AB-40_MAN.pdf"
    assert len(PdfReader(io.BytesIO(contenido)).pages) == 2

    # Modelo con espacio (lo permite `_MODELO_OK`): el nombre de descarga no.
    _, nombre2 = ff.obtener_pdf_fuente(s, "2026", 1, "AB 41", "ALLI")
    assert nombre2 == "AB_41_ALLI.pdf"


def test_descarga_pdf_es_de_solo_lectura_y_rechaza_lo_invalido(cfg):
    s = cfg
    # Sin captura: 404 y NO se crea la carpeta (a diferencia de `_resolver_captura`).
    with pytest.raises(ff.FotoFuenteNoEncontradaError) as sin_captura:
        ff.obtener_pdf_fuente(s, "2026", 1, "AB-50", "MAN")
    assert sin_captura.value.status_code == 404
    assert not (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-50").exists()

    ff.agregar(s, "PACKING", "AB-50", "MAN", _jpg(), prefijo="2026", numero=1)
    # Captura existente pero sin fotos de ese grupo: 404, no un PDF vacío.
    with pytest.raises(ff.FotoFuenteNoEncontradaError):
        ff.obtener_pdf_fuente(s, "2026", 1, "AB-50", "ALLI")
    # Conjunto cerrado de tipos y modelo sin traversal.
    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_pdf_fuente(s, "2026", 1, "AB-50", "../MAN")
    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_pdf_fuente(s, "2026", 1, "..", "MAN")
    with pytest.raises(ff.FotoFuenteError):
        ff.obtener_pdf_fuente(s, "2026", 1, "AB-50/../../x", "MAN")


def test_descarga_pdf_por_api_headers_y_errores_sin_rutas_del_servidor(client, cfg):
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    ff.agregar(cfg, "PACKING", "AB-60", "MAN", _jpg(), prefijo="2026", numero=1)
    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    try:
        ok = client.get("/api/fotos-fuentes/packing/P2026/1/pdf/AB-60/MAN")
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "application/pdf"
        assert ok.headers["content-disposition"] == 'attachment; filename="AB-60_MAN.pdf"'
        assert ok.headers["cache-control"] == "private, no-store"
        assert ok.content.startswith(b"%PDF")

        for ruta, esperado in (
            ("/api/fotos-fuentes/packing/P2026/1/pdf/AB-60/ALLI", 404),   # sin fotos de ese grupo
            ("/api/fotos-fuentes/packing/P2026/1/pdf/AB-99/MAN", 404),    # sin captura
            ("/api/fotos-fuentes/packing/P2026/1/pdf/AB-60/XYZ", 400),    # tipo fuera del conjunto cerrado
        ):
            r = client.get(ruta)
            assert r.status_code == esperado, ruta
            # Ni la ruta de BIGDATA ni ninguna del servidor en el error.
            assert str(cfg.BIGDATA_DIR) not in r.text
            assert "BIGDATA" not in r.text
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)


# --- Veredicto de calidad por modelo (QC-A) ---------------------------------

def _obs(s, modelo):
    return json.loads((s.BIGDATA_DIR / "PACKING" / "P2026-1" / modelo / "observaciones.json").read_text(encoding="utf-8"))


def test_no_se_revisa_un_modelo_con_dos_fotos_de_fuentes_o_menos(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(ff, "MIN_FOTOS_VEREDICTO", _MIN_FOTOS_REAL)
    s = _con_packing_source(_con_zk(cfg, tmp_path, [("AB-80", "1")]), tmp_path, "P2026", 1, ["AB-80"])
    q = {"prefijo": "P2026", "numero": 1}
    conforme = dict(veredicto="CONFORME", chips=[], texto="", usuario="MLUIS", **q)
    with pytest.raises(ff.FotoFuenteError, match="tiene 0"):
        ff.guardar_veredicto(s, "PACKING", "AB-80", **conforme)
    assert not (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-80").exists()  # el rechazo no deja una captura vacía

    for tipo in ("ALLI", "ESPEC", "OBS"):  # la evidencia (OBS) no cuenta
        ff.agregar(s, "PACKING", "AB-80", tipo, _jpg(), **q)
    with pytest.raises(ff.FotoFuenteError, match="tiene 2"):
        ff.guardar_veredicto(s, "PACKING", "AB-80", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"], texto="",
                             usuario="MLUIS", **q)
    assert ff.catalogo_packing(s, "P2026", 1)[0]["fotos_packing"] == 2

    ff.agregar(s, "PACKING", "AB-80", "MAN", _jpg(), **q)
    assert ff.guardar_veredicto(s, "PACKING", "AB-80", **conforme)["observaciones"]["veredicto"] == "CONFORME"


def test_veredicto_conforme_y_observacion_guardan_revisor_y_fecha_utc(cfg):
    from datetime import datetime, timedelta

    s = cfg
    estado = ff.guardar_veredicto(
        s, "PACKING", "AB-70", veredicto="OBSERVACION", chips=["Accesorio faltante (CCA)", "Caja Rota (CCA)"],
        texto="  Falta el cable  ", usuario="MLUIS", prefijo="2026", numero=1,
    )
    obs = estado["observaciones"]
    assert obs["veredicto"] == "OBSERVACION" and obs["revisado_por"] == "MLUIS"
    assert obs["chips"] == ["Accesorio faltante (CCA)", "Caja Rota (CCA)"] and obs["texto"] == "Falta el cable"
    revisado = datetime.fromisoformat(obs["revisado_at"])
    assert revisado.utcoffset() == timedelta(0)  # UTC explícito, no hora local

    # CONFORME pisa la observación anterior: sin chips ni nota, con SU revisor.
    obs2 = ff.guardar_veredicto(
        s, "PACKING", "AB-70", veredicto="CONFORME", chips=["Caja Rota (CCA)"], texto="ignorado", usuario="QJOSEPH",
        prefijo="2026", numero=1,
    )["observaciones"]
    assert obs2["veredicto"] == "CONFORME" and obs2["chips"] == [] and obs2["texto"] == ""
    assert obs2["revisado_por"] == "QJOSEPH"
    assert _obs(s, "AB-70") == obs2

    # PENDIENTE quita la revisión hecha por error: vuelve a pendiente, sin revisor.
    ff.guardar_veredicto(s, "PACKING", "AB-70", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"], texto="", usuario="MLUIS",
                         prefijo="2026", numero=1)
    ff.guardar_veredicto(s, "PACKING", "AB-70", veredicto="PENDIENTE", chips=[], texto="", usuario="MLUIS", prefijo="2026", numero=1)
    assert _obs(s, "AB-70") == {"chips": [], "texto": ""}
    assert not (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-70" / "OBS" / "observacion.txt").exists()


def test_veredicto_invalido_se_rechaza_sin_crear_la_carpeta_del_modelo(cfg):
    s = cfg
    casos = [
        dict(veredicto="", chips=[]),
        dict(veredicto="APROBADO", chips=[]),
        dict(veredicto="OBSERVACION", chips=[]),                      # exige al menos un chip
        dict(veredicto="OBSERVACION", chips=["Chip inventado"]),
        dict(veredicto="conforme", chips=[]),                         # conjunto cerrado, sin normalizar
    ]
    for caso in casos:
        with pytest.raises(ff.FotoFuenteError):
            ff.guardar_veredicto(s, "PACKING", "AB-71", texto="", usuario="MLUIS", prefijo="2026", numero=1, **caso)
    assert not (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-71").exists()


def test_archivos_viejos_sin_veredicto_son_pendientes_y_el_formulario_viejo_conserva_el_veredicto(cfg):
    s = cfg
    # Archivo de antes de QC-A: solo chips + texto.
    ff.guardar_observaciones(s, "PACKING", "AB-72", chips=["Caja Rota (CCA)"], texto="viejo", usuario="QC", prefijo="2026", numero=1)
    viejo = _obs(s, "AB-72")
    assert viejo == {"chips": ["Caja Rota (CCA)"], "texto": "viejo"}  # sin campos nuevos: sigue idéntico
    assert "veredicto" not in ff.estado(s, "AB-72", modo="PACKING", prefijo="2026", numero=1)["observaciones"]

    ff.guardar_veredicto(s, "PACKING", "AB-72", veredicto="OBSERVACION", chips=["Caja Rota (CCA)"], texto="", usuario="MLUIS",
                         prefijo="2026", numero=1)
    # Editar chips/nota desde CapturaPanel no borra quién ni cuándo revisó...
    ff.guardar_observaciones(s, "PACKING", "AB-72", chips=["Caja Rota (CCA)", "Accesorio faltante (CCA)"], texto="nota", usuario="QC", prefijo="2026", numero=1)
    obs = _obs(s, "AB-72")
    assert obs["veredicto"] == "OBSERVACION" and obs["revisado_por"] == "MLUIS" and obs["texto"] == "nota"
    # ...pero tampoco puede dejar una OBSERVACION sin ningún motivo.
    with pytest.raises(ff.FotoFuenteError):
        ff.guardar_observaciones(s, "PACKING", "AB-72", chips=[], texto="", usuario="QC", prefijo="2026", numero=1)
    assert _obs(s, "AB-72")["chips"] == ["Caja Rota (CCA)", "Accesorio faltante (CCA)"]


def test_el_formulario_del_producto_conserva_detalles_y_cajas_de_la_hoja(cfg):
    """2026-12-04: guardar desde CapturaPanel borraba lo escrito en la hoja (detalle por motivo y cajas)."""
    s, q = cfg, {"prefijo": "2026", "numero": 1}
    calidad, caja = "Calidad Producto (CCA)", "Caja Rota (CCA)"
    ff.guardar_veredicto(s, "PACKING", "AB-73", veredicto="OBSERVACION", chips=[calidad, caja], texto="", usuario="MLUIS",
                         detalles={calidad: "Pintura descascarada", caja: "Esquina rota"}, cajas_revisadas=3,
                         cajas_con_observacion=1, **q)
    ff.guardar_observaciones(s, "PACKING", "AB-73", chips=[calidad], texto="nota", usuario="QC", **q)
    obs = _obs(s, "AB-73")
    assert obs["detalles"] == {calidad: "Pintura descascarada"}  # el motivo desmarcado se lleva su detalle
    assert (obs["cajas_revisadas"], obs["cajas_con_observacion"], obs["texto"]) == (3, 1, "nota")


def test_veredicto_por_api_toma_el_revisor_de_la_sesion_no_del_cuerpo(client, cfg):
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        r = client.post(
            "/api/fotos-fuentes/packing/AB-73/veredicto?prefijo=P2026&numero=1",
            json={"veredicto": "OBSERVACION", "chips": ["Caja Rota (CCA)"], "texto": "x", "revisado_por": "otro-usuario"},
        )
        assert r.status_code == 200, r.text
        obs = r.json()["data"]["observaciones"]
        assert obs["veredicto"] == "OBSERVACION" and obs["revisado_por"] == "test-suite"  # usuario de la fixture

        # Regresión (2026-09-25): `POST .../observaciones` (formulario de CapturaPanel)
        # respondía 400 "Tipo desconocido 'observaciones'" desde la Fase 5 porque la
        # ruta genérica `/{modo}/{modelo}/{tipo}` (`agregar`) estaba declarada antes
        # y se la comía. Las rutas de 3 segmentos con nombre propio van primero.
        viejo = client.post("/api/fotos-fuentes/packing/AB-73/observaciones?prefijo=P2026&numero=1",
                            json={"chips": ["Caja Rota (CCA)", "Accesorio faltante (CCA)"], "texto": "nota"})
        assert viejo.status_code == 200, viejo.text
        assert viejo.json()["data"]["observaciones"]["veredicto"] == "OBSERVACION"  # lo conserva

        malo = client.post("/api/fotos-fuentes/packing/AB-74/veredicto?prefijo=P2026&numero=1",
                           json={"veredicto": "OBSERVACION", "chips": []})
        assert malo.status_code == 400
        assert str(cfg.BIGDATA_DIR) not in malo.text
        assert not (cfg.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-74").exists()
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


def test_observaciones_con_nombres_viejos_se_leen_traducidas_sin_reescribir_el_archivo(cfg):
    s = cfg
    ff.guardar_observaciones(s, "PACKING", "AB-80", chips=[], texto="", usuario="QC", prefijo="2026", numero=1)
    ruta = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-80" / "observaciones.json"
    viejo = {"chips": ["Diferencia de diseño", "Otro"], "texto": "x", "veredicto": "OBSERVACION"}
    ruta.write_text(json.dumps(viejo, ensure_ascii=False), encoding="utf-8")

    leido = ff.estado(s, "AB-80", modo="PACKING", prefijo="2026", numero=1)["observaciones"]
    assert leido["chips"] == ["Diferencia de Diseño (ID)", "Otro"]  # "Otro" no tiene equivalente: se lee tal cual
    assert json.loads(ruta.read_text(encoding="utf-8")) == viejo  # leer nunca reescribe

    # El cliente reenvía lo que leyó: lo obsoleto se descarta, lo viejo se traduce, lo desconocido se rechaza.
    ff.guardar_observaciones(s, "PACKING", "AB-80", chips=["Cambio de descripción", "Otro"], texto="x", usuario="QC", prefijo="2026", numero=1)
    assert _obs(s, "AB-80")["chips"] == ["Cambio de descripción (BIDATA)"]
    with pytest.raises(ff.FotoFuenteError):
        ff.guardar_observaciones(s, "PACKING", "AB-80", chips=["Inventado"], texto="", usuario="QC", prefijo="2026", numero=1)


def test_medidas_por_api_dejan_un_excel_por_packing_y_validan_numeros(client, cfg):
    import io

    import openpyxl
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        # Regresión de orden de rutas: `/medidas` no puede caer en `agregar`.
        r = client.post("/api/fotos-fuentes/packing/AB-73/medidas?prefijo=P2026&numero=1",
                        json={"peso_kg": "12,5", "medidas": "40X30,5*20"})
        assert r.status_code == 200, r.text
        assert r.json()["data"]["medidas"]["peso_kg"] == 12.5
        assert r.json()["data"]["medidas"]["medidas"] == "40 x 30.5 x 20"

        malo = client.post("/api/fotos-fuentes/packing/AB-73/medidas?prefijo=P2026&numero=1", json={"medidas": "40x30"})
        assert malo.status_code == 400
        assert client.post("/api/fotos-fuentes/packing/AB-73/medidas?prefijo=P2026&numero=1",
                           json={"peso_kg": "abc"}).status_code == 400

        x = client.get("/api/fotos-fuentes/packing/P2026/1/pesos-medidas")
        assert x.status_code == 200, x.text
        filas = list(openpyxl.load_workbook(io.BytesIO(x.content)).active.iter_rows(values_only=True))
        assert filas[0] == ("SKU", "MODELO", "PESO (kg)", "MEDIDAS (cm)", "CAJA")
        assert filas[1][1:] == ("AB-73", 12.5, "40 x 30.5 x 20", None)

        # Historial por API (2026-12-12): tampoco puede caer en las rutas de fotos.
        client.post("/api/fotos-fuentes/packing/AB-73/observaciones?prefijo=P2026&numero=1",
                    json={"chips": ["Data nueva (BIDATA)"], "texto": ""})
        h = client.get("/api/fotos-fuentes/packing/AB-73/observaciones/historial?prefijo=P2026&numero=1")
        assert h.status_code == 200, h.text
        assert [(x["usuario"], x["accion"]) for x in h.json()["data"]] == [("test-suite", "PUSO")]
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


def test_varias_cajas_cada_una_con_su_foto_sus_medidas_y_su_peso(cfg):
    import openpyxl

    s, q = cfg, {"prefijo": "2026", "numero": 1}
    medir = lambda cajas, **k: ff.guardar_medidas(  # noqa: E731
        s, "PACKING", "AB-95", peso_kg=None, medidas=None, usuario="MLUIS", cajas=cajas, **q, **k)["medidas"]
    m = medir([{"id": "a", "nombre": "Guardafango", "peso_kg": "2,5", "medidas": "40x30x20"}, {"id": "b"}])
    assert m["peso_kg"] is None and m["medidas"] is None  # falta pesar una: no hay total a medias
    ff.agregar(s, "PACKING", "AB-95", "ALLI", _jpg(), **q)
    est = ff.agregar(s, "PACKING", "AB-95", "ALLI", _jpg(), caja="b", **q)
    assert est["medidas"]["cajas"][1]["fotos"] == [est["ALLI"]["versiones"][1]]
    # La foto de una caja que el servidor todavía no conoce no se pierde: crea la caja.
    est = ff.agregar(s, "PACKING", "AB-95", "ALLI", _jpg(), caja="c", foto_id="f-123", **q)
    est = ff.agregar(s, "PACKING", "AB-95", "ALLI", _jpg(), caja="c", foto_id="f-123", **q)  # reintento
    assert [len(c.get("fotos", [])) for c in est["medidas"]["cajas"]] == [0, 1, 1]

    # El cliente no puede tocar las fotos; reordenar no las suelta de su caja.
    est = ff.mover_foto(s, "PACKING", "AB-95", "ALLI", 1, "arriba", **q)
    m = medir([{"id": "b", "peso_kg": 1, "fotos": ["falsa"]}, {"id": "a", "peso_kg": 2.5, "medidas": "40x30x20"}])
    assert m["peso_kg"] == 3.5 and m["cajas"][0]["fotos"] == [est["ALLI"]["versiones"][0]]

    filas = list(openpyxl.load_workbook(ff.excel_pesos_medidas_path(s, "2026", 1)).active.iter_rows(values_only=True))
    assert [f[1:] for f in filas[1:]] == [("AB-95", 1, None, "1 de 2"), ("AB-95", 2.5, "40 x 30 x 20", "2 de 2")]

    # Una pantalla vieja no pisa las cajas, y volver a una sola caja es a propósito.
    with pytest.raises(ff.FotoFuenteError, match="varias cajas"):
        ff.guardar_medidas(s, "PACKING", "AB-95", peso_kg="9", medidas="", usuario="X", **q)
    for malo in ([{"id": "a"}, {"id": "a"}], [{"id": "../x"}], [{"id": "a", "medidas": "40x30"}], "no"):
        with pytest.raises(ff.FotoFuenteError):
            medir(malo)
    with pytest.raises(ff.FotoFuenteError):
        ff.agregar(s, "PACKING", "AB-95", "MAN", _jpg(), caja="a", **q)
    assert "cajas" not in medir([])


def test_historial_de_observaciones_dice_quien_puso_cambio_y_quito(cfg):
    import sqlite3

    from app.services import history_db

    s, q = cfg, {"prefijo": "2026", "numero": 1}
    ver = lambda: [(h["usuario"], h["accion"]) for h in reversed(ff.historial_observaciones(s, "PACKING", "AB-96", **q))]  # noqa: E731
    root = s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-96"
    # Una observación de antes del historial: se anota con quien la dio, no se pierde al quitarla.
    ff.guardar_observaciones(s, "PACKING", "AB-96", chips=[], texto="", usuario="QC", **q)
    (root / "observaciones.json").write_text(json.dumps(
        {"chips": ["Caja Rota (CCA)"], "texto": "", "veredicto": "OBSERVACION", "revisado_por": "ANA",
         "revisado_at": "2026-12-01T00:00:00+00:00"}), encoding="utf-8")
    ff.guardar_veredicto(s, "PACKING", "AB-96", veredicto="PENDIENTE", chips=[], texto="", usuario="BETO", **q)
    assert ver() == [("ANA", "PUSO"), ("BETO", "QUITO")]
    # Lo que se quitó sigue a la vista, y guardar lo mismo dos veces la misma persona no ensucia.
    assert ff.historial_observaciones(s, "PACKING", "AB-96", **q)[0]["datos"]["chips"] == ["Caja Rota (CCA)"]
    for quien in ("ANA", "ANA", "BETO"):
        ff.guardar_observaciones(s, "PACKING", "AB-96", chips=["Data nueva (BIDATA)"], texto="", usuario=quien, **q)
    ff.guardar_observaciones(s, "PACKING", "AB-96", chips=["Data nueva (BIDATA)"], texto="x", usuario="BETO", **q)
    assert ver()[2:] == [("ANA", "PUSO"), ("BETO", "CONFIRMO"), ("BETO", "CAMBIO")]
    with pytest.raises(sqlite3.IntegrityError), history_db.session(s.META_DB_PATH) as conn:
        conn.execute("DELETE FROM observaciones_historial")


def test_videos_por_api_se_guardan_se_ven_con_range_y_se_borran(client, cfg):
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    q = "?prefijo=P2026&numero=1"
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"x" * 5000
    try:
        # Regresión de orden de rutas: `/VIDEO` no puede caer en `agregar` (fotos).
        r = client.post(f"/api/fotos-fuentes/packing/AB-90/VIDEO{q}", content=mp4)
        assert r.status_code == 200, r.text
        assert r.json()["data"]["VIDEO"]["videos"] == 1
        assert client.post(f"/api/fotos-fuentes/packing/AB-90/VIDEO{q}", content=b"no es video").status_code == 400

        v = client.get(f"/api/fotos-fuentes/packing/AB-90/VIDEO/0{q}", headers={"Range": "bytes=0-99"})
        assert v.status_code == 206 and v.content == mp4[:100] and v.headers["content-type"] == "video/mp4"

        b = client.post(f"/api/fotos-fuentes/packing/AB-90/VIDEO/eliminar/0{q}")
        assert b.status_code == 200 and b.json()["data"]["VIDEO"]["videos"] == 0
        assert client.get(f"/api/fotos-fuentes/packing/AB-90/VIDEO/0{q}").status_code == 404
        assert not list((cfg.BIGDATA_DIR / "PACKING").rglob("*.tmp"))  # el rechazado no deja basura
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


def test_chat_del_packing_guarda_quien_escribe_y_se_sondea_desde_el_ultimo_id(client, cfg):
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    try:
        ruta = "/api/fotos-fuentes/packing/P2026/88/chat"
        a = client.post(ruta, json={"texto": "Revisen la etiqueta del maletín", "modelo": "TIDLI16665"})
        assert a.status_code == 200, a.text
        primero = a.json()["data"]
        assert primero["usuario"] and primero["modelo"] == "TIDLI16665"
        client.post(ruta, json={"texto": "Listo, ya la fotografié", "usuario": "SUPLANTADO"})
        assert client.post(ruta, json={"texto": "   "}).status_code == 400
        assert client.post(ruta, json={"texto": "x", "modelo": "../etc"}).status_code == 400

        todos = client.get(ruta).json()["data"]["mensajes"]
        assert [m["texto"] for m in todos] == ["Revisen la etiqueta del maletín", "Listo, ya la fotografié"]
        assert todos[1]["usuario"] == primero["usuario"]  # sale de la sesión, nunca del cuerpo
        nuevos = client.get(ruta, params={"desde": primero["id"]}).json()["data"]["mensajes"]
        assert [m["texto"] for m in nuevos] == ["Listo, ya la fotografié"]
        assert client.get("/api/fotos-fuentes/packing/P2026/85/chat").json()["data"]["mensajes"] == []
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)


# --- Foto a tamaño original desde la web (2026-10-05) ----------------------

def test_foto_original_por_api_sirve_el_archivo_guardado_sin_reducir(client, cfg):
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    grande = io.BytesIO()
    Image.new("RGB", (1800, 1200), "green").save(grande, "JPEG")
    ff.agregar(cfg, "PACKING", "AB-70", "MAN", grande.getvalue(), prefijo="2026", numero=1)
    v = ff._estado_capturas(cfg.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-70")["MAN"]["versiones"][0]
    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        base = "/api/fotos-fuentes/PACKING/AB-70/MAN/0"
        ok = client.get(f"{base}/original?prefijo=2026&numero=1")
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "image/jpeg"
        assert ok.headers["cache-control"] == "private, no-store"  # sin `v`: nunca cacheada
        assert ok.headers["x-content-type-options"] == "nosniff"
        assert Image.open(io.BytesIO(ok.content)).size == (1800, 1200)  # NO la miniatura de 240 px

        versionada = client.get(f"{base}/original?prefijo=2026&numero=1&v={v}")
        assert versionada.status_code == 200
        assert versionada.headers["cache-control"] == "private, max-age=31536000, immutable"

        for url, esperado in (
            (f"{base}/original?prefijo=2026&numero=1&v=1", 409),                          # versión vieja
            ("/api/fotos-fuentes/PACKING/AB-70/MAN/5/original?prefijo=2026&numero=1", 404),  # índice fuera de rango
            ("/api/fotos-fuentes/PACKING/AB-70/XYZ/0/original?prefijo=2026&numero=1", 400),  # grupo desconocido
        ):
            r = client.get(url)
            assert r.status_code == esperado, url
            assert str(cfg.BIGDATA_DIR) not in r.text and "BIGDATA" not in r.text
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)


def test_foto_original_usa_la_corregida_si_existe_y_llegada_original_es_la_primera_de_producto(cfg):
    s = cfg
    ff.agregar(s, "PACKING", "AB-71", "ALLI", _jpg("red"), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-71", "ALLI", _jpg("green"), prefijo="2026", numero=1)
    ff.guardar_corregida(s, "PACKING", "AB-71", "ALLI", 1, _jpg("blue"), prefijo="2026", numero=1)

    ruta0, tipo0 = ff.ruta_foto_original(s, "PACKING", "AB-71", "ALLI", 0, prefijo="2026", numero=1)
    ruta1, _ = ff.ruta_foto_original(s, "PACKING", "AB-71", "ALLI", 1, prefijo="2026", numero=1)
    llegada, _ = ff.ruta_llegada_original(s, "P2026", 1, "AB-71")

    assert tipo0 == "image/jpeg" and ruta0.parent.name == "originales"
    assert ruta1.parent.name == "corregidas"  # la que se ve en el PDF y la miniatura
    assert llegada == ruta0                    # "Llegó" = la 1ª de Producto
    with pytest.raises(ff.FotoFuenteNoEncontradaError):
        ff.ruta_llegada_original(s, "P2026", 1, "AB-NO-EXISTE")
    with pytest.raises(ff.FotoFuenteError):
        ff.ruta_foto_original(s, "PACKING", "../X", "ALLI", 0, prefijo="2026", numero=1)


def test_pasarela_catalogo_lista_todas_las_fotos_de_referencia_y_de_llegada(cfg, tmp_path):
    """2026-10-12: la tarjeta pasa de UNA foto ALLI a todas (por modelo): la 1ª sigue siendo
    la de siempre (`MODELO_A`) y cada foto lleva su versión."""
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A"])
    carpeta = s.TOGROUP_PIPELINE_DIR / "BASURA_UI" / "MOD-A_ALLI"
    carpeta.mkdir(parents=True)
    (carpeta / "MOD-A_B.jpg").write_bytes(_jpg("blue"))
    (carpeta / "MOD-A_A.jpg").write_bytes(_jpg("red"))
    (carpeta / "MOD-A_C.jpg").write_bytes(_jpg("green"))
    for color in ("green", "blue", "red"):
        ff.agregar(s, "PACKING", "MOD-A", "ALLI", _jpg(color), prefijo="2026", numero=1)

    t = ff.catalogo_packing(s, "P2026", 1)[0]
    assert len(t["referencia_vs"]) == 3 and len(t["llegada_vs"]) == 3
    assert t["referencia_vs"][0] == t["referencia_v"] and t["llegada_vs"][0] == t["llegada_v"]
    assert [p.name for p in ff.fotos_referencia(s, "MOD-A")][0] == "MOD-A_A.jpg"  # la de siempre va primero
    assert len({p.name for p in ff.fotos_referencia(s, "MOD-A")}) == 3

    def color(b):
        return Image.open(io.BytesIO(b)).convert("RGB").resize((1, 1)).getpixel((0, 0))

    azul = color(ff.obtener_foto_llegada(s, "2026", 1, "MOD-A", i=1, v=t["llegada_vs"][1]))
    assert azul[2] > azul[0] and azul[2] > azul[1]
    with pytest.raises(ff.FotoFuenteNoEncontradaError):
        ff.obtener_foto_llegada(s, "2026", 1, "MOD-A", i=3)
    with pytest.raises(ff.FotoFuenteVersionDesactualizadaError):
        ff.obtener_foto_referencia(s, "MOD-A", i=2, v="123")


def test_referencia_encuentra_la_carpeta_del_scrapeo_con_nombre_limpio(cfg, tmp_path):
    """2026-11-26, P2026-122: el scraper guarda "TGT11336-SP-H.P" como `TGT11336-SP-H_P_ALLI/
    TGT11336-SP-H_P_A.jpg` ("/" y "." pasan a "_"); la web buscaba el nombre crudo y no la veía."""
    modelos = ["TGT11336-SP-H.P", "TB20078-SP-14/15"]
    s = _con_zk(cfg, tmp_path, [(m, f"2400{i}") for i, m in enumerate(modelos)])
    s = _con_packing_source(s, tmp_path, "P2026", 1, modelos)
    for limpio in ("TGT11336-SP-H_P", "TB20078-SP-14_15"):
        carpeta = s.TOGROUP_PIPELINE_DIR / "BASURA_UI" / f"{limpio}_ALLI"
        carpeta.mkdir(parents=True)
        (carpeta / f"{limpio}_B.jpg").write_bytes(_jpg("blue"))
        (carpeta / f"{limpio}_A.jpg").write_bytes(_jpg("red"))

    tarjetas = {t["modelo"]: t for t in ff.catalogo_packing(s, "P2026", 1)}
    assert set(tarjetas) == {"TGT11336-SP-H.P", "TB20078-SP-14∕15"}
    for modelo, t in tarjetas.items():
        assert t["tiene_referencia"] is True and len(t["referencia_vs"]) == 2
        assert ff.fotos_referencia(s, modelo)[0].name.endswith("_A.jpg")  # la "A" sigue primero
        rojo = Image.open(io.BytesIO(ff.obtener_foto_referencia(s, modelo))).convert("RGB").resize((1, 1)).getpixel((0, 0))
        assert rojo[0] > rojo[1] and rojo[0] > rojo[2]


def test_estado_en_vivo_cambia_la_firma_y_muestra_quien_revisa(cfg, tmp_path):
    from app.services import fotos_fuentes_presencia as presencia

    s = cfg
    ff.agregar(s, "PACKING", "AB-71", "ALLI", _jpg("red"), prefijo="2026", numero=1)
    antes = ff.estado_en_vivo(s, "2026", 1, "ANA")
    assert antes["revisando"] == {}
    assert ff.estado_en_vivo(s, "2026", 1, "ANA")["firma"] == antes["firma"]  # sin cambios, misma firma

    ff.agregar(s, "PACKING", "AB-71", "ALLI", _jpg("green"), prefijo="2026", numero=1)
    despues = ff.estado_en_vivo(s, "2026", 1, "ANA")
    assert despues["firma"] != antes["firma"]

    presencia.marcar("P2026-1", "AB-71", "LUIS")
    presencia.marcar("P2026-1", "AB-71", "ANA")
    try:
        assert ff.estado_en_vivo(s, "2026", 1, "ANA")["revisando"] == {"AB-71": ["LUIS"]}  # nunca uno mismo
    finally:
        presencia.salir("P2026-1", "AB-71", "LUIS")
        presencia.salir("P2026-1", "AB-71", "ANA")


def test_vivo_reusa_la_lectura_y_una_foto_nueva_llega_al_instante_con_su_miniatura(cfg, monkeypatch):
    """2026-10-19 (fotos lentas): `/vivo` lee las carpetas una vez por cambio, no en cada
    sondeo; una foto subida cambia la firma enseguida; algo copiado a mano se ve al vencer
    el tope; y la miniatura de la foto nueva queda en la caché local sin releer la red."""
    import time

    s = cfg
    ff.agregar(s, "PACKING", "AB-72", "ALLI", _jpg("red"), prefijo="2026", numero=1)
    lecturas = []
    original = ff._estado_capturas
    monkeypatch.setattr(ff, "_estado_capturas", lambda r: (lecturas.append(r), original(r))[1])

    primera = ff.estado_en_vivo(s, "2026", 1, "ANA")["firma"]
    assert ff.estado_en_vivo(s, "2026", 1, "LUIS")["firma"] == primera
    assert lecturas == []  # 2026-11-07: ni el primer sondeo relee la carpeta que la app acaba de cambiar

    ff.agregar(s, "PACKING", "AB-72", "ALLI", _jpg("green"), prefijo="2026", numero=1)
    assert ff.estado_en_vivo(s, "2026", 1, "ANA")["firma"] != primera

    # Copiado a mano, sin pasar por la app: el sondeo responde sin esperar a la red y lo nuevo
    # aparece cuando termina la relectura en segundo plano.
    (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-73" / "ALLI" / "originales").mkdir(parents=True)
    tras_subir = ff.estado_en_vivo(s, "2026", 1, "ANA")["firma"]
    monkeypatch.setattr(ff, "_RED_TOPE_S", 0)
    time.sleep(0.01)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and ff.estado_en_vivo(s, "2026", 1, "ANA")["firma"] == tras_subir:
        time.sleep(0.02)
    assert ff.estado_en_vivo(s, "2026", 1, "ANA")["firma"] != tras_subir

    # La miniatura ya está en la caché local: se sirve sin abrir la foto de la red.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and len(list((s.DATA_DIR / "cache_miniaturas").rglob("*.jpg"))) < 4:
        time.sleep(0.05)
    monkeypatch.setattr(ff, "_generar_miniatura", lambda *a: pytest.fail("releyó la foto de la red"))
    assert ff.obtener_miniatura(s, "PACKING", "AB-72", "ALLI", 1, prefijo="2026", numero=1)


def test_presencia_caduca_sola():
    from app.services import fotos_fuentes_presencia as presencia

    presencia.marcar("P9-9", "X-1", "ANA", ahora=100.0)
    assert presencia.revisando("P9-9", ahora=100.0 + presencia.TTL_S - 1) == {"X-1": ["ANA"]}
    assert presencia.revisando("P9-9", ahora=100.0 + presencia.TTL_S + 1) == {}


# --- 2026-11-06: archivo abierto en otro equipo (WinError 32/5 en la carpeta compartida) ---

def test_archivo_en_uso_responde_409_claro_y_sin_ruta_del_servidor(client, cfg, monkeypatch):
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    def en_uso(*_a, **_k):
        raise PermissionError(5, "Acceso denegado", r"\srv\BIGDATA\AB-90\observaciones.json.tmp")

    monkeypatch.setattr(ff, "_guardar_observaciones_archivo", en_uso)
    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        r = client.post("/api/fotos-fuentes/packing/AB-90/veredicto?prefijo=P2026&numero=1",
                        json={"veredicto": "OBSERVACION", "chips": ["Caja Rota (CCA)"], "texto": "x"})
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)
    assert r.status_code == 409, r.text
    assert r.json()["errors"][0]["codigo"] == "FOTO_FUENTE_ARCHIVO_EN_USO"
    assert "srv" not in r.text and "BIGDATA" not in r.text


def test_intercambiar_archivo_devuelve_a_a_su_lugar_si_b_esta_en_uso(tmp_path, monkeypatch):
    import os

    a, b = tmp_path / "001.jpg", tmp_path / "002.jpg"
    a.write_bytes(b"A")
    b.write_bytes(b"B")
    real = os.replace

    def replace(origen, destino):
        if str(origen) == str(b):
            raise PermissionError(32, "en uso por otro proceso")
        real(origen, destino)

    monkeypatch.setattr(ff.os, "replace", replace)
    with pytest.raises(PermissionError):
        ff._intercambiar_archivo(a, b)
    assert a.read_bytes() == b"A" and b.read_bytes() == b"B"
    assert not (tmp_path / "001.jpg.swap").exists()


def test_estado_capturas_por_listado_igual_que_por_foto(tmp_path):
    """2026-11-07: `_estado_capturas` lee cada carpeta en un solo listado (`_listar`). Tiene que
    dar EXACTAMENTE lo mismo que el método anterior (una consulta por foto): mismas cuentas,
    mismo orden y mismas versiones -- si no, cambian las URL `immutable` y el celular rebaja todo."""
    import os
    import time

    root = tmp_path / "MODELO"
    for tipo, n in (("MAN", 3), ("ESPEC", 2), ("ALLI", 4), ("OBS", 1)):
        (root / tipo / "originales").mkdir(parents=True)
        for i in range(1, n + 1):
            (root / tipo / "originales" / f"{i:03d}.jpg").write_bytes(_jpg())
    (root / "ALLI" / "corregidas").mkdir()
    time.sleep(0.01)
    (root / "ALLI" / "corregidas" / "002.jpg").write_bytes(_jpg("blue"))  # la que se muestra es la corregida
    (root / "MAN" / ".importado").touch()
    (root / "ESPEC" / "clasificacion.json").write_text(
        json.dumps({"sin_placa": False, "nota": "", "fotos": {"002.jpg": "PLACA"}}), encoding="utf-8")
    (root / "VIDEO").mkdir()
    for nombre in ("001.webm", "002.mp4", "nota.txt", "003.avi"):
        (root / "VIDEO" / nombre).write_bytes(b"x")

    def por_foto(tipo):  # el algoritmo anterior, como oráculo
        carpeta = root / tipo / "originales"
        fotos = sorted(carpeta.glob("*.jpg")) if carpeta.is_dir() else []
        return {
            "fotos": len(fotos),
            "importado": (root / tipo / ".importado").exists(),
            "versiones": [str(((c if (c := root / tipo / "corregidas" / p.name).is_file() else p)).stat().st_mtime_ns)
                          for p in fotos],
        }

    estado = ff._estado_capturas(root)
    for tipo in ff.TIPOS_FOTO:
        assert {k: estado[tipo][k] for k in ("fotos", "importado", "versiones")} == por_foto(tipo), tipo
    assert estado["ALLI"]["versiones"][1] == str(os.stat(root / "ALLI" / "corregidas" / "002.jpg").st_mtime_ns)
    assert estado["ESPEC"]["categorias"] == [None, "PLACA"]
    assert estado["VIDEO"]["videos"] == 2
    assert [p.name for p in ff._videos(root)] == ["001.webm", "002.mp4"]
    assert ff._estado_capturas(tmp_path / "NO_EXISTE")["ALLI"] == {"fotos": 0, "importado": False, "versiones": []}


def test_video_de_evidencia_se_ve_desde_copia_local_y_se_mueve_entre_grupos(client, cfg):
    """2026-11-07: el video llega al disco local y pasa a la red en un hilo (no queda nada en
    `subidas_video`), queda una copia local para verlo sin leer la red, con `v` la URL se guarda en
    el celular (`immutable`) y un `v` viejo da 409; un video pasa de Evidencia a Producto y vuelve."""
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    q = "?prefijo=P2026&numero=1"
    webm = b"\x1a\x45\xdf\xa3" + b"y" * 4000
    base = "/api/fotos-fuentes/packing/AB-91/VIDEO"
    try:
        r = client.post(f"{base}{q}&grupo=OBS", content=webm)
        assert r.status_code == 200, r.text
        estado = r.json()["data"]
        assert estado["VIDEO_OBS"]["videos"] == 1 and estado["VIDEO"]["videos"] == 0
        assert (cfg.BIGDATA_DIR / "PACKING" / "P2026-1" / "AB-91" / "OBS" / "videos" / "001.webm").is_file()
        assert not list((cfg.DATA_DIR / "subidas_video").iterdir())
        assert len(list((cfg.DATA_DIR / "cache_videos").rglob("*.webm"))) == 1

        v = estado["VIDEO_OBS"]["versiones"][0]
        g = client.get(f"{base}/0{q}&grupo=OBS&v={v}")
        assert g.status_code == 200 and g.content == webm and "immutable" in g.headers["cache-control"]
        assert client.get(f"{base}/0{q}&grupo=OBS&v=123").status_code == 409
        assert client.post(f"{base}{q}&grupo=OTRO", content=webm).status_code == 400

        m = client.post(f"{base}/0/mover-a-grupo{q}&grupo=OBS&destino=VIDEO")
        assert m.status_code == 200, m.text
        assert m.json()["data"]["VIDEO"]["videos"] == 1 and m.json()["data"]["VIDEO_OBS"]["videos"] == 0
        assert client.get(f"{base}/0{q}").content == webm
        assert client.post(f"{base}/0/mover-a-grupo{q}&grupo=VIDEO&destino=VIDEO").status_code == 400
        assert client.post(f"{base}/0/mover-a-grupo{q}&destino=OBS").json()["data"]["VIDEO_OBS"]["videos"] == 1
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)

def test_ver_un_modelo_no_crea_su_captura_y_una_vacia_no_es_la_ultima(cfg):
    """2026-11-07 (THT18803 en P2026-98): abrir un modelo en el visor de un packing creaba su
    carpeta de captura sin subir nada, y esa captura vacía, por ser la más nueva, le ganaba a la
    real con fotos -- fichas TOGroup y catálogo veían el modelo sin fotos."""
    s = cfg
    ff.agregar(s, "PACKING", "AB-80", "ALLI", _jpg(), prefijo="2026", numero=100)
    vacia = s.BIGDATA_DIR / "PACKING" / "P2026-98" / "AB-80"

    estado = ff.estado(s, "AB-80", modo="PACKING", prefijo="2026", numero=98)
    assert estado["ALLI"]["fotos"] == 0
    assert not vacia.exists()  # solo mirar no crea nada

    # Las que ya quedaron creadas así (solo el marcador) no cuentan como la última.
    ff._crear_captura_si_no_existe(vacia, "PACKING", "P2026-98")
    assert ff.ultima_captura(s, "AB-80")["packing_id"] == "P2026-100"
    ff.agregar(s, "PACKING", "AB-80", "ALLI", _jpg("blue"), prefijo="2026", numero=98)
    assert ff.ultima_captura(s, "AB-80")["packing_id"] == "P2026-98"  # con una foto, sí


def test_historial_de_llegadas_por_sku_descripcion_o_modelo(client, cfg, tmp_path):
    """2026-11-07: "¿cómo llegó este modelo?" -- cada packing en que se fotografió, lo más
    reciente primero, con la tarjeta del catálogo contando las fotos de ESE packing. Busca por
    SKU/modelo exacto o por palabras de la descripción (sin tildes); una captura vacía no cuenta."""
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    s = _con_zk(cfg, tmp_path, [("SIERRA-1", "1001"), ("TALADRO-2", "1002"), ("SIN-FOTO", "1003")])
    ff.agregar(s, "PACKING", "SIERRA-1", "ALLI", _jpg(), prefijo="2026", numero=98)
    ff.agregar(s, "PACKING", "SIERRA-1", "ALLI", _jpg("blue"), prefijo="2026", numero=100)
    ff.agregar(s, "PACKING", "SIERRA-1", "ALLI", _jpg("green"), prefijo="2026", numero=100)
    ff._crear_captura_si_no_existe(s.BIGDATA_DIR / "PACKING" / "P2026-98" / "TALADRO-2", "PACKING", "P2026-98")

    por_sku = ff.historial_llegadas(s, "1001")
    assert [r["packing_id"] for r in por_sku["resultados"]] == ["P2026-100", "P2026-98"]
    assert [r["tarjeta"]["alli"] for r in por_sku["resultados"]] == [2, 1]  # las de ESE packing
    primero = por_sku["resultados"][0]
    assert primero["tarjeta"]["modelo"] == "SIERRA-1" and primero["tarjeta"]["sku"] == "1001"
    assert (primero["prefijo"], primero["numero"]) == ("2026", 100) and len(primero["tarjeta"]["llegada_vs"]) == 2

    assert [r["packing_id"] for r in ff.historial_llegadas(s, "próducto  sierra")["resultados"]] == ["P2026-100", "P2026-98"]
    assert ff.historial_llegadas(s, "SIN-FOTO")["resultados"] == []
    assert ff.historial_llegadas(s, "TALADRO")["resultados"] == []  # solo el marcador: no llegó nada
    with pytest.raises(ff.FotoFuenteError):
        ff.historial_llegadas(s, " x ")

    fastapi_app.dependency_overrides[get_settings] = lambda: s
    try:
        r = client.get("/api/fotos-fuentes/historial", params={"q": "sierra"})
        assert r.status_code == 200, r.text
        assert len(r.json()["data"]["resultados"]) == 2
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)


def test_exportar_pdf_junta_los_grupos_elegidos_con_las_fotos_por_hoja_pedidas(cfg):
    from pypdf import PdfReader

    s = cfg
    for color in ("red", "green", "blue", "white", "black"):
        ff.agregar(s, "PACKING", "AB-71", "ALLI", _jpg(color), prefijo="2026", numero=1)
    ff.agregar(s, "PACKING", "AB-71", "MAN", _jpg("gray"), prefijo="2026", numero=1)

    def hojas(tipos, por_hoja):
        pdf, nombre = ff.exportar_pdf(s, "PACKING", "AB-71", tipos, por_hoja, prefijo="2026", numero=1)
        assert nombre == "AB-71_fotos.pdf"
        return len(PdfReader(io.BytesIO(pdf)).pages)

    assert hojas(["ALLI"], 1) == 5
    assert hojas(["ALLI", "MAN"], 1) == 6
    assert hojas(["alli", "MAN", "ALLI"], 4) == 2  # 6 fotos, 4 por hoja; sin repetir grupos
    assert hojas(["ALLI", "MAN"], 9) == 1
    with pytest.raises(ff.FotoFuenteNoEncontradaError):
        ff.exportar_pdf(s, "PACKING", "AB-71", ["OBS"], 1, prefijo="2026", numero=1)
    for tipos, por_hoja in ((["ALLI"], 2), (["VIDEO"], 1), ([], 1)):
        with pytest.raises(ff.FotoFuenteError):
            ff.exportar_pdf(s, "PACKING", "AB-71", tipos, por_hoja, prefijo="2026", numero=1)


def test_ruta_exportar_pdf_no_la_toma_la_lista_del_packing(cfg, client):
    """`/packing/{prefijo}/{numero}` también calza con 3 segmentos: la de exportar va antes."""
    from app.api.deps import get_current_device_id
    from app.core.config import get_settings
    from app.main import app as fastapi_app

    ff.agregar(cfg, "PACKING", "AB-72", "ALLI", _jpg("red"), prefijo="2026", numero=1)
    fastapi_app.dependency_overrides[get_settings] = lambda: cfg
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        r = client.get("/api/fotos-fuentes/PACKING/AB-72/exportar-pdf?tipos=ALLI,MAN&por_hoja=4&prefijo=2026&numero=1")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
        assert r.headers["content-disposition"] == 'attachment; filename="AB-72_fotos.pdf"'
        assert client.get("/api/fotos-fuentes/PACKING/AB-72/exportar-pdf?por_hoja=3&prefijo=2026&numero=1").status_code == 400
    finally:
        fastapi_app.dependency_overrides.pop(get_settings, None)
        fastapi_app.dependency_overrides.pop(get_current_device_id, None)
