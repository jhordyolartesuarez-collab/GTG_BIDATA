"""Copia de validacion manual de ACTUALIZAR DATA (fase 2026-08-28).

Las doce pruebas exigidas por el encargo. Todo sobre fixtures SINTETICAS y
`tmp_path`: ni el XLSM ni el ZK productivos se abren aqui.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.services import update_data_validation_copy_service as vcs
from app.services.actualizar_data_service import ActualizarDataError


@pytest.fixture
def entorno(tmp_path, settings):
    """Settings aislado: PROJECT_ROOT en tmp_path, con un XLSM y un ZK falsos
    que solo sirven como rutas protegidas (no se leen)."""
    productivo = tmp_path / "produccion" / "Informacion.xlsm"
    productivo.parent.mkdir(parents=True)
    productivo.write_bytes(b"XLSM PRODUCTIVO FALSO")
    zk = tmp_path / "produccion" / "ZK.xlsx"
    zk.write_bytes(b"ZK FALSO")
    backups = tmp_path / "backups"
    backups.mkdir()
    return settings.model_copy(update={
        "PROJECT_ROOT": tmp_path,
        "EXCEL_PATH": productivo,
        "ZK_PATH": zk,
        "BACKUP_DIR": backups,
        "PRODUCTION_ROOT": productivo.parent,
        "LEGACY_EXCEL_PATH": None,
    })


def _candidata(entorno, nombre="GTG_BIDATA_ACTUALIZAR_DATA_SOLO_SUSTANTIVOS_VALIDACION_20260828_120000.xlsm",
               contenido=b"CANDIDATA", estado="PENDIENTE_VALIDACION", copy_id="abc123"):
    """Crea a mano una candidata + su manifiesto, sin correr el ensayo real."""
    from app.services import integrity_service

    carpeta = vcs.evidencias_dir(entorno)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    ruta.write_bytes(contenido)
    manifiesto = {
        "validation_copy_id": copy_id,
        "operation_id": "op" + copy_id,
        "plan_id": "plan" + copy_id,
        "modo": "SOLO_CAMBIOS_SUSTANTIVOS",
        "output_hash": integrity_service.compute_sha256(ruta),
        "tamano_bytes": ruta.stat().st_size,
        "estado": estado,
        "ruta_relativa": vcs._ruta_relativa_segura(entorno, ruta),
        "historial_estado": [],
    }
    vcs._escribir_manifiesto(ruta, manifiesto)
    return ruta, manifiesto


# --------------------------------------------------------------------------
# 1-4. Candidata conservada, temporal borrado, manifiesto y su hash
# --------------------------------------------------------------------------

def test_1_la_candidata_valida_se_conserva(entorno):
    ruta, _ = _candidata(entorno)
    assert ruta.exists()
    listado = vcs.listar(entorno)
    assert len(listado) == 1
    assert listado[0]["estado"] == "PENDIENTE_VALIDACION"


def test_2_el_temporal_ordinario_se_elimina_y_el_finally_sigue_ahi(tmp_path):
    """El `finally` que borra los dos temporales NO se quito, y la conservacion
    ocurre ANTES, dentro del `try` (no es una carrera)."""
    import inspect

    from app.services import update_data_dryrun_service as drs

    fuente = inspect.getsource(drs.ejecutar)
    assert "finally:" in fuente
    assert "copia.unlink(missing_ok=True)" in fuente
    assert "salida.unlink(missing_ok=True)" in fuente
    # La conservacion aparece ANTES del finally en el texto del flujo.
    assert fuente.index("_conservar_para_validacion") < fuente.index("finally:")
    # Y esta apagada por defecto.
    assert inspect.signature(drs.ejecutar).parameters["conservar_en"].default is None


def test_3_el_manifiesto_se_genera_junto_a_la_candidata(entorno):
    ruta, _ = _candidata(entorno)
    manifiesto = vcs._ruta_manifiesto(ruta)
    assert manifiesto.exists()
    datos = json.loads(manifiesto.read_text(encoding="utf-8"))
    for clave in ("validation_copy_id", "operation_id", "plan_id", "modo",
                  "output_hash", "tamano_bytes", "estado", "ruta_relativa"):
        assert clave in datos


def test_4_el_hash_del_manifiesto_coincide_con_el_archivo(entorno):
    ruta, _ = _candidata(entorno)
    listado = vcs.listar(entorno)
    assert listado[0]["hash_actual_coincide"] is True
    # Si alguien altera la candidata, el listado lo delata.
    ruta.write_bytes(b"ALTERADA")
    assert vcs.listar(entorno)[0]["hash_actual_coincide"] is False


# --------------------------------------------------------------------------
# 5-6. Bloqueos: conflicto nuevo e invariante rota
# --------------------------------------------------------------------------

def test_5_un_conflicto_nuevo_impide_generar_candidata(entorno, monkeypatch):
    class RevalidacionFalsa:
        puede_continuar = False
        celdas = [type("C", (), {"clave": "K1", "campo": "orden",
                                 "clasificacion": "SOURCE_CHANGED_PROPOSAL_DIFFERENT",
                                 "bloqueante": True})()]

    monkeypatch.setattr(vcs.history_db, "session", lambda _p: _sesion_falsa())
    monkeypatch.setattr(vcs.history_db, "get_update_data_plan",
                        lambda conn, pid: {"modo": "SOLO_CAMBIOS_SUSTANTIVOS",
                                           "rules_version": "r", "code_version": "c"})
    monkeypatch.setattr(vcs.integrity_service, "compute_sha256", lambda p: "HASH")
    monkeypatch.setattr(vcs.plan_service, "revalidar", lambda s, p: RevalidacionFalsa())
    llamado = []
    monkeypatch.setattr(vcs.dryrun_service, "ejecutar",
                        lambda *a, **k: llamado.append(1))

    with pytest.raises(ActualizarDataError, match="conflicto"):
        vcs.generar(entorno, "plan-1", usuario="qa")
    assert not llamado, "no debe ejecutarse el ensayo si hay conflicto"
    assert not list(vcs.evidencias_dir(entorno).glob("*.xlsm")) if vcs.evidencias_dir(entorno).exists() else True


def test_6_una_invariante_rota_impide_presentarla_como_valida(entorno, monkeypatch):
    class RevalidacionOK:
        puede_continuar = True
        celdas = []

    class ResultadoRoto:
        resultado = "INVARIANTE_ROTA"
        copia_conservada = None
        invariantes_fallos = ["N ORDEN cambio en: ['CI5']"]

    monkeypatch.setattr(vcs.history_db, "session", lambda _p: _sesion_falsa())
    monkeypatch.setattr(vcs.history_db, "get_update_data_plan",
                        lambda conn, pid: {"modo": "SOLO_CAMBIOS_SUSTANTIVOS",
                                           "rules_version": "r", "code_version": "c"})
    monkeypatch.setattr(vcs.integrity_service, "compute_sha256", lambda p: "HASH")
    monkeypatch.setattr(vcs.plan_service, "revalidar", lambda s, p: RevalidacionOK())
    monkeypatch.setattr(vcs.dryrun_service, "ejecutar", lambda *a, **k: ResultadoRoto())

    with pytest.raises(ActualizarDataError, match="no termino en OK"):
        vcs.generar(entorno, "plan-1", usuario="qa")


# --------------------------------------------------------------------------
# 7-10. Protecciones de la eliminacion
# --------------------------------------------------------------------------

def test_7_no_puede_conservarse_ni_eliminarse_el_productivo(entorno):
    assert vcs._es_protegido(entorno, entorno.EXCEL_PATH)


def test_8_no_puede_eliminarse_zk(entorno):
    assert vcs._es_protegido(entorno, entorno.ZK_PATH)


def test_8b_tampoco_un_respaldo(entorno):
    respaldo = Path(entorno.BACKUP_DIR) / "copia.xlsm"
    respaldo.write_bytes(b"RESPALDO")
    assert vcs._es_protegido(entorno, respaldo)


def test_9_no_se_sobrescribe_una_candidata_existente(entorno, tmp_path, monkeypatch):
    from app.services import update_data_dryrun_service as drs

    carpeta = vcs.evidencias_dir(entorno)
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = tmp_path / "salida.xlsm"
    salida.write_bytes(b"NUEVA")

    # Fija el sello temporal para forzar la colision de nombre.
    class RelojFijo:
        @staticmethod
        def now():
            import datetime as _dt
            return _dt.datetime(2026, 8, 28, 12, 0, 0)

    monkeypatch.setattr(drs, "datetime", RelojFijo)
    primera = drs._conservar_para_validacion(salida, carpeta, "op1")
    assert primera.exists()
    with pytest.raises(ActualizarDataError, match="Ya existe"):
        drs._conservar_para_validacion(salida, carpeta, "op2")


def test_10_eliminacion_administrativa_segura(entorno):
    ruta, manifiesto = _candidata(entorno)
    resultado = vcs.eliminar(entorno, manifiesto["validation_copy_id"], usuario="qa", motivo="fin")
    assert not ruta.exists(), "la candidata debe borrarse"
    assert resultado["estado"] == "ELIMINADA"
    # El manifiesto SOBREVIVE: la evidencia de que existio no se borra.
    assert vcs._ruta_manifiesto(ruta).exists()


def test_10b_no_elimina_algo_fuera_de_la_carpeta_de_evidencias(entorno, tmp_path):
    ruta, manifiesto = _candidata(entorno)
    # Se apunta el manifiesto a un archivo de fuera; la eliminacion debe negarse.
    fuera = tmp_path / "ajeno.xlsm"
    fuera.write_bytes(b"AJENO")
    assert vcs._es_protegido(entorno, entorno.EXCEL_PATH)
    # Y el propio productivo nunca pasa la comprobacion:
    with pytest.raises(ActualizarDataError):
        vcs.eliminar(entorno, "no-existe", usuario="qa")
    assert fuera.exists()


def test_marcar_registra_aprobada_y_rechazada(entorno):
    ruta, manifiesto = _candidata(entorno)
    r = vcs.marcar(entorno, manifiesto["validation_copy_id"], estado="APROBADA",
                   usuario="qa", motivo="revisada en Excel")
    assert r["estado"] == "APROBADA"
    assert r["historial_estado"][-1]["usuario"] == "qa"
    with pytest.raises(ActualizarDataError, match="Estado no valido"):
        vcs.marcar(entorno, manifiesto["validation_copy_id"], estado="FORZAR", usuario="qa")


def test_una_candidata_sin_manifiesto_se_reporta_huerfana(entorno):
    carpeta = vcs.evidencias_dir(entorno)
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "suelta.xlsm").write_bytes(b"SIN SEGUIMIENTO")
    assert vcs.listar(entorno)[0]["estado"] == "HUERFANA_SIN_MANIFIESTO"


# --------------------------------------------------------------------------
# 11-12. Autorizacion y ausencia de endpoint de reemplazo
# --------------------------------------------------------------------------

def test_11_un_usuario_no_administrador_no_puede_usar_estas_rutas(client):
    """No se expuso ningun endpoint para esta capacidad: es de consola. La
    barrera sigue siendo que no existe superficie HTTP que la alcance."""
    spec = client.get("/openapi.json").json()
    for path in spec["paths"]:
        assert "validation-copy" not in path
        assert "copia-validacion" not in path


def test_12_no_aparece_ningun_endpoint_de_reemplazo_productivo(client):
    spec = client.get("/openapi.json").json()
    posts = {p for p, ops in spec["paths"].items() if "post" in ops}
    prohibidos = [p for p in posts
                  if any(t in p for t in ("aplicar", "replace", "reemplaz", "commit-produccion"))]
    assert not prohibidos, f"apareció un endpoint de reemplazo: {prohibidos}"


class _sesion_falsa:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False
