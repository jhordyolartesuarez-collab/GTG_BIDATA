"""Sección 16: publicación selectiva de los dos Excel oficiales.

Todo ocurre sobre `tmp_path`: ninguna prueba toca los archivos reales, ni los
locales ni los de la carpeta productiva de red.
"""
from __future__ import annotations

import pytest

from app.core.config import Settings
from app.services import history_db, source_publication_service as sps

XLSM = sps.EXPECTED_XLSM_FILENAME
ZK = sps.EXPECTED_ZK_FILENAME


@pytest.fixture
def entorno(tmp_path):
    """Un proyecto local y una carpeta productiva, ambos falsos y aislados."""
    local = tmp_path / "local"
    prod = tmp_path / "PRODUCCION"
    local.mkdir()
    prod.mkdir()
    (local / XLSM).write_bytes(b"contenido xlsm v1")
    (local / ZK).write_bytes(b"contenido zk v1")
    (prod / XLSM).write_bytes(b"contenido xlsm v1")
    (prod / ZK).write_bytes(b"contenido zk v1")
    settings = Settings(
        PROJECT_ROOT=local,
        EXCEL_PATH=prod / XLSM,
        ZK_PATH=prod / ZK,
        PRODUCTION_ROOT=prod,
        BACKUP_DIR=tmp_path / "backups",
        TEMP_DIR=tmp_path / "temp",
        LOCK_DIR=tmp_path / "locks",
        META_DB_PATH=tmp_path / "meta.sqlite3",
        LOCK_EXPIRE_SECONDS=60,
    )
    return settings, local, prod


def _estados(plan):
    return {a.nombre: a.estado for a in plan.archivos}


def test_ninguno_cambio_no_copia_nada(entorno):
    settings, _, _ = entorno
    plan = sps.plan(settings)
    assert _estados(plan) == {ZK: "SIN_CAMBIO", XLSM: "SIN_CAMBIO"}
    assert plan.resumen == "DATA ya se encuentra actualizada"

    result = sps.publish(settings, plan, usuario="qa")
    assert result.publicados == []
    assert result.mensaje == "DATA ya se encuentra actualizada"


def test_solo_zk_cambio_publica_solo_zk(entorno):
    settings, local, prod = entorno
    (local / ZK).write_bytes(b"contenido zk v2 -- nueva lista de vigencia")

    plan = sps.plan(settings)
    assert _estados(plan) == {ZK: "PUBLICAR", XLSM: "SIN_CAMBIO"}

    xlsm_antes = (prod / XLSM).read_bytes()
    result = sps.publish(settings, plan, usuario="qa")

    assert result.publicados == [ZK]
    assert (prod / ZK).read_bytes() == b"contenido zk v2 -- nueva lista de vigencia"
    assert (prod / XLSM).read_bytes() == xlsm_antes, "el XLSM no debe tocarse"
    assert ZK in result.backups


def test_solo_xlsm_cambio_publica_solo_xlsm(entorno):
    settings, local, prod = entorno
    (local / XLSM).write_bytes(b"contenido xlsm v2")

    plan = sps.plan(settings)
    assert _estados(plan) == {ZK: "SIN_CAMBIO", XLSM: "PUBLICAR"}

    zk_antes = (prod / ZK).read_bytes()
    result = sps.publish(settings, plan, usuario="qa")

    assert result.publicados == [XLSM]
    assert (prod / XLSM).read_bytes() == b"contenido xlsm v2"
    assert (prod / ZK).read_bytes() == zk_antes, "ZK no debe tocarse"


def test_ambos_cambiaron_publica_zk_antes_que_el_xlsm(entorno):
    """Orden fijo: ZK primero (es la fuente de VIGENTE), para que el XLSM
    nunca quede publicado contra una lista de vigencia vieja."""
    settings, local, prod = entorno
    (local / ZK).write_bytes(b"contenido zk v2")
    (local / XLSM).write_bytes(b"contenido xlsm v2")

    plan = sps.plan(settings)
    assert _estados(plan) == {ZK: "PUBLICAR", XLSM: "PUBLICAR"}

    result = sps.publish(settings, plan, usuario="qa")
    assert result.publicados == [ZK, XLSM]
    assert (prod / ZK).read_bytes() == b"contenido zk v2"
    assert (prod / XLSM).read_bytes() == b"contenido xlsm v2"
    assert set(result.backups) == {ZK, XLSM}


def test_divergencia_administrada_bloquea_y_no_copia_nada(entorno):
    """El caso real tras el primer commit productivo: el XLSM de la red lo
    escribió GTG.BIDATA, así que copiar el local encima descartaría ese
    trabajo. Debe bloquearse, no resolverse por cuenta propia."""
    settings, local, prod = entorno
    (prod / XLSM).write_bytes(b"contenido xlsm ESCRITO POR GTG.BIDATA")
    (local / XLSM).write_bytes(b"contenido xlsm v2 del equipo SAFARI")

    from app.services import integrity_service
    hash_prod = integrity_service.compute_sha256(prod / XLSM)
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id="op-administrada", batch_id="b", preview_id=None,
            usuario="qa", modo="EDIT", inicio="2026-08-07T08:00:00", estado="COMPLETED",
            source_path=str(prod / XLSM), source_hash_after=hash_prod,
            replacement_performed=1,
        )

    plan = sps.plan(settings)
    assert _estados(plan)[XLSM] == "BLOQUEADO_DIVERGENCIA_ADMINISTRADA"
    assert plan.archivos[1].operacion_administrada == "op-administrada"
    assert plan.resumen.startswith("BLOQUEADO")

    antes_x = (prod / XLSM).read_bytes()
    antes_z = (prod / ZK).read_bytes()
    with pytest.raises(sps.PublicationError):
        sps.publish(settings, plan, usuario="qa")
    assert (prod / XLSM).read_bytes() == antes_x, "nada debe copiarse si algo está bloqueado"
    assert (prod / ZK).read_bytes() == antes_z


def test_zk_nunca_se_bloquea_por_divergencia_porque_gtg_no_lo_escribe(entorno):
    """ZK solo se lee: aunque el productivo difiera, el local siempre manda."""
    settings, local, prod = entorno
    (prod / ZK).write_bytes(b"zk productivo distinto")
    (local / ZK).write_bytes(b"zk local nuevo")

    plan = sps.plan(settings)
    assert _estados(plan)[ZK] == "PUBLICAR"
    sps.publish(settings, plan, usuario="qa")
    assert (prod / ZK).read_bytes() == b"zk local nuevo"


def test_destino_ausente_bloquea_en_vez_de_crear_el_archivo(entorno):
    """Una actualización no es una incorporación inicial: si el archivo
    productivo no existe todavía, se bloquea en vez de crearlo aquí."""
    settings, _, prod = entorno
    (prod / XLSM).unlink()

    plan = sps.plan(settings)
    assert _estados(plan)[XLSM] == "BLOQUEADO_DESTINO_AUSENTE"
    with pytest.raises(sps.PublicationError):
        sps.publish(settings, plan, usuario="qa")
    assert not (prod / XLSM).exists()


def test_origen_local_ausente_bloquea(entorno):
    settings, local, _ = entorno
    (local / ZK).unlink()
    plan = sps.plan(settings)
    assert _estados(plan)[ZK] == "BLOQUEADO_ORIGEN_AUSENTE"


def test_plan_no_escribe_nada(entorno):
    """`plan()` es una comprobación pura: ni respaldos, ni temporales, ni locks."""
    settings, _, prod = entorno
    (settings.PROJECT_ROOT / ZK).write_bytes(b"zk local nuevo")
    sps.plan(settings)
    assert not settings.BACKUP_DIR.exists()
    assert not settings.TEMP_DIR.exists()
    assert not settings.LOCK_DIR.exists()


def test_no_publica_ningun_archivo_distinto_de_los_dos_oficiales(entorno):
    """Regla explícita: no se sincroniza nada más hacia la red."""
    settings, local, prod = entorno
    (local / "otro_archivo.txt").write_text("no debe viajar a la red")
    (local / ZK).write_bytes(b"zk v2")

    plan = sps.plan(settings)
    assert {a.nombre for a in plan.archivos} == {XLSM, ZK}
    sps.publish(settings, plan, usuario="qa")
    assert sorted(p.name for p in prod.iterdir()) == sorted([XLSM, ZK])
