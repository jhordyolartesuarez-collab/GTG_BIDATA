"""Diagnóstico y cierre administrativo (secciones 6, 9, 10 y 22 del encargo).

Dos niveles, a propósito:

  - El CLASIFICADOR se prueba en aislamiento con evidencia construida a mano.
    Es la pieza cuya lógica puede estar mal, y así cada rama se ejercita sin
    depender de archivos de 4 MB ni de la red.
  - `diagnose`/`resolve` se prueban de extremo a extremo sobre una copia
    AISLADA del XLSM real (nunca el productivo), porque lo que ahí puede
    fallar es la lectura real de celdas y la persistencia, no las reglas.
"""
from __future__ import annotations

import shutil
from datetime import datetime, timedelta

import pytest

from app.models.reconciliation import CellComparison, DiagnosisEvidence
from app.services import auth_service, history_db, integrity_service, reconciliation_service
from app.services.reconciliation_service import ReconciliationError, ReconciliationNotFoundError

PASSWORD = "clave-de-prueba-larga-123"
USUARIO = "pytest-admin"


# --------------------------------------------------------------------------
# Clasificador aislado
# --------------------------------------------------------------------------

def _ev(**kw) -> DiagnosisEvidence:
    base = dict(source_accessible=True, package_valid=True, evidence_complete=True)
    base.update(kw)
    return DiagnosisEvidence(**base)


def _celda(resultado: str) -> CellComparison:
    return CellComparison(
        modelo="M1", sku="1", fila=10, columna="BY", encabezado="Valor.1",
        valor_anterior="antes", valor_esperado="despues",
        valor_encontrado={"APLICADA": "despues", "NO_APLICADA": "antes"}.get(resultado, "otra cosa"),
        resultado=resultado,  # type: ignore[arg-type]
    )


def _clasificar(ev, celdas, rollback="NO", evidencia_before=None, solo_altas=False):
    return reconciliation_service._classify(
        ev, celdas=celdas, rollback_registrado=rollback, evidencia_coincide_con_before=evidencia_before,
        solo_altas=solo_altas,
    )


def test_alta_sin_celdas_igual_al_respaldo_y_rollback_es_rollback_verificado():
    v = _clasificar(_ev(source_matches_backup=True, backup_valid=True), [], rollback="SI", solo_altas=True)
    assert v.clasificacion == "ROLLBACK_VERIFIED" and v.action == "CONFIRMAR_ROLLBACK" and v.confidence == "ALTA"


def test_alta_sin_celdas_igual_al_respaldo_sin_rollback_es_no_aplicada():
    v = _clasificar(_ev(source_matches_backup=True, backup_valid=True), [], rollback="NO", solo_altas=True)
    assert v.clasificacion == "NOT_APPLIED_SOURCE_INTACT" and v.action == "CERRAR_COMO_NO_APLICADA"


def test_alta_sin_celdas_sigue_indeterminada_si_falta_evidencia_o_no_es_alta():
    for kw in (dict(source_matches_backup=False, backup_valid=True), dict(source_matches_backup=True, backup_valid=None),
               dict(source_matches_backup=None, backup_valid=True)):
        assert _clasificar(_ev(**kw), [], solo_altas=True).clasificacion == "INDETERMINATE"
    assert _clasificar(_ev(source_matches_backup=True, backup_valid=True), []).clasificacion == "INDETERMINATE"


def test_original_intacto_es_no_aplicada():
    v = _clasificar(_ev(source_matches_before=True), [_celda("NO_APLICADA")])
    assert v.clasificacion == "NOT_APPLIED_SOURCE_INTACT"
    assert v.action == "CERRAR_COMO_NO_APLICADA"
    assert v.confidence == "ALTA" and not v.blocking


def test_fuente_igual_al_respaldo_tambien_es_no_aplicada():
    v = _clasificar(_ev(source_matches_before=None, source_matches_backup=True), [_celda("NO_APLICADA")])
    assert v.clasificacion == "NOT_APPLIED_SOURCE_INTACT"


def test_aplicada_y_verificada_exige_coincidir_con_el_temporal():
    v = _clasificar(_ev(source_matches_temp=True), [_celda("APLICADA")])
    assert v.clasificacion == "APPLIED_AND_VERIFIED"
    assert v.action == "CONCILIAR_COMO_APLICADA" and v.confidence == "ALTA"


def test_rollback_verificado_tiene_prioridad_sobre_no_aplicada():
    """Si el rollback se ejecutó y el archivo coincide con el respaldo, lo que
    hay que confirmar es la restauración, no la ausencia de cambios."""
    v = _clasificar(
        _ev(source_matches_backup=True, source_matches_before=True), [_celda("NO_APLICADA")], rollback="SI",
    )
    assert v.clasificacion == "ROLLBACK_VERIFIED"
    assert v.action == "CONFIRMAR_ROLLBACK"


def test_aplicada_con_error_posterior_cuando_las_celdas_estan_pero_los_bytes_no():
    v = _clasificar(_ev(source_matches_temp=False, backup_valid=True), [_celda("APLICADA")])
    assert v.clasificacion == "APPLIED_WITH_POST_ERROR"
    assert v.action == "CONCILIAR_COMO_APLICADA" and not v.blocking


def test_aplicada_con_error_posterior_se_bloquea_sin_respaldo_valido():
    """Sección 9: conciliar como aplicada exige paquete válido Y respaldo
    válido Y cero diferencias inesperadas."""
    v = _clasificar(_ev(source_matches_temp=False, backup_valid=False), [_celda("APLICADA")])
    assert v.clasificacion == "APPLIED_WITH_POST_ERROR"
    assert v.blocking, "sin respaldo verificable no debe poder resolverse"


def test_celdas_divergentes_son_indeterminadas():
    v = _clasificar(_ev(source_matches_before=False), [_celda("DIVERGENTE")])
    assert v.clasificacion == "INDETERMINATE"
    assert v.action == "MANTENER_BLOQUEADA"


def test_aplicacion_parcial_es_indeterminada():
    v = _clasificar(_ev(), [_celda("APLICADA"), _celda("NO_APLICADA")])
    assert v.clasificacion == "INDETERMINATE"
    assert v.action == "MANTENER_BLOQUEADA"


def test_sin_celdas_esperadas_es_indeterminado():
    v = _clasificar(_ev(source_matches_before=True), [])
    assert v.clasificacion == "INDETERMINATE"


def test_fuente_inaccesible_es_indeterminada():
    v = _clasificar(_ev(source_accessible=False), [_celda("NO_APLICADA")])
    assert v.clasificacion == "INDETERMINATE"
    assert v.action == "MANTENER_BLOQUEADA"


def test_paquete_corrupto_es_indeterminado():
    v = _clasificar(_ev(package_valid=False), [_celda("NO_APLICADA")])
    assert v.clasificacion == "INDETERMINATE"


def test_modificado_por_tercero_sigue_siendo_no_aplicada_pero_avisa():
    """El caso REAL del 2026-08-24: el archivo cambió (Excel lo guardó a las
    11:00) pero ninguna celda de la operación llegó a aplicarse."""
    v = _clasificar(
        _ev(source_matches_before=False, source_matches_backup=False, source_modified_by_third_party=True),
        [_celda("NO_APLICADA")],
    )
    assert v.clasificacion == "NOT_APPLIED_SOURCE_INTACT"
    assert v.action == "CERRAR_COMO_NO_APLICADA"
    assert v.riesgos, "debe advertir que el archivo cambió por otra vía"


def test_la_instantanea_posterior_al_fallo_eleva_la_confianza():
    """Sin la instantánea la prueba se apoya solo en las celdas (MEDIA); con
    ella se demuestra que el reemplazo no tocó el destino (ALTA)."""
    args = dict(
        source_matches_before=False, source_matches_backup=False, source_modified_by_third_party=True,
    )
    sin = _clasificar(_ev(**args), [_celda("NO_APLICADA")], evidencia_before=None)
    con = _clasificar(_ev(**args), [_celda("NO_APLICADA")], evidencia_before=True)
    assert sin.confidence == "MEDIA" and con.confidence == "ALTA"


def test_ninguna_clasificacion_indeterminada_ofrece_accion_ejecutable():
    for ev, celdas in [
        (_ev(source_accessible=False), [_celda("NO_APLICADA")]),
        (_ev(package_valid=False), [_celda("NO_APLICADA")]),
        (_ev(), [_celda("DIVERGENTE")]),
        (_ev(source_matches_before=True), []),
    ]:
        v = _clasificar(ev, celdas)
        assert v.clasificacion == "INDETERMINATE"
        assert v.action == "MANTENER_BLOQUEADA"
        assert v.action not in reconciliation_service._ALLOWED_ACTIONS.values()


def test_indeterminate_no_tiene_accion_permitida():
    assert "INDETERMINATE" not in reconciliation_service._ALLOWED_ACTIONS


# --------------------------------------------------------------------------
# Integración: diagnose + resolve sobre una copia AISLADA
# --------------------------------------------------------------------------

@pytest.fixture
def escenario(settings, tmp_path):
    """Operación incierta reproducida sobre copias del XLSM real. El productivo
    NUNCA se toca: `EXCEL_PATH` apunta a `tmp_path`."""
    fuente = tmp_path / "origen.xlsm"
    respaldo = tmp_path / "respaldo.xlsm"
    shutil.copy2(settings.EXCEL_PATH, fuente)
    shutil.copy2(fuente, respaldo)

    aislado = settings.model_copy(update={
        "EXCEL_PATH": fuente, "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False, "SESSION_SECRET": "pepper-de-prueba",
    })
    hash_fuente = integrity_service.compute_sha256(fuente)

    # Una celda REAL del libro, para que el lector encuentre su valor actual.
    lector = reconciliation_service._CellReader.open(fuente)
    assert lector is not None
    ref, actual = None, None
    for fila in range(2, 60):
        candidato = f"C{fila}"
        valor = lector.value(candidato)
        if valor:
            ref, actual = candidato, valor
            break
    assert ref is not None, "no se encontró ninguna celda con texto para la prueba"

    operation_id = "op-de-prueba-0001"
    with history_db.session(aislado.META_DB_PATH) as conn:
        reconciliation_service.ensure_schema(conn)
        auth_service.create_user(conn, username=USUARIO, password=PASSWORD)
        history_db.insert_preview(
            conn, preview_id="prev-0001", modo="EDIT", usuario=USUARIO, payload_json="{}",
            payload_hash="X", source_hash=hash_fuente, zk_hash="Z",
            created_at=datetime.now().isoformat(),
            expires_at=(datetime.now() + timedelta(hours=1)).isoformat(),
        )
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id="prev-0001",
            usuario=USUARIO, modo="EDIT", inicio=datetime.now().isoformat(),
            fin=datetime.now().isoformat(), estado="UNCERTAIN_REQUIRES_RECONCILIATION",
            source_path=str(fuente), source_hash_before=hash_fuente, source_hash_after=None,
            zk_hash=None, backup_path=str(respaldo), temp_path=None, cantidad_recibida=1,
            altas=0, actualizaciones=1, sin_cambios=0, bloqueados=0, celdas_modificadas=1,
            celdas_borradas=0, dry_run=0, write_enabled=1, replacement_performed=0,
            rollback_performed=0, error="fallo simulado",
        )
        history_db.record_event(conn, operation_id, datetime.now().isoformat(),
                                "UNCERTAIN_REQUIRES_RECONCILIATION", None)
        history_db.record_change(
            conn, operation_id=operation_id, modelo="M-PRUEBA", sku="123", n_orden=None,
            fila=int(ref[1:]), columna=ref[0], encabezado="Descripción",
            valor_anterior=actual, valor_nuevo=f"{actual} MODIFICADO",
            tipo_cambio="UPDATE", calculado=0, timestamp=datetime.now().isoformat(),
            max_text_length=4000,
        )
    return aislado, operation_id, fuente


def test_diagnose_detecta_original_intacto(escenario):
    aislado, operation_id, _ = escenario
    d = reconciliation_service.diagnose(aislado, operation_id)
    assert d.clasificacion == "NOT_APPLIED_SOURCE_INTACT"
    assert d.recommended_action == "CERRAR_COMO_NO_APLICADA"
    assert d.celdas_no_aplicadas == 1 and d.celdas_aplicadas == 0
    assert d.evidencia.source_matches_before is True
    assert not d.blocking_reasons and not d.ya_conciliada


def test_diagnose_es_idempotente_y_no_escribe(escenario):
    aislado, operation_id, fuente = escenario
    antes = integrity_service.compute_sha256(fuente)
    a = reconciliation_service.diagnose(aislado, operation_id)
    b = reconciliation_service.diagnose(aislado, operation_id)
    assert a.clasificacion == b.clasificacion and a.celdas_no_aplicadas == b.celdas_no_aplicadas
    assert integrity_service.compute_sha256(fuente) == antes


def test_diagnose_no_expone_rutas_del_servidor(escenario):
    aislado, operation_id, fuente = escenario
    texto = reconciliation_service.diagnose(aislado, operation_id).model_dump_json()
    assert str(fuente.parent) not in texto
    assert "\\\\" not in texto.replace("\\\\\\\\", "")  # ninguna UNC
    assert "WinError" not in texto and "Traceback" not in texto


def test_diagnose_de_operacion_inexistente(escenario):
    aislado, _, _ = escenario
    with pytest.raises(ReconciliationNotFoundError):
        reconciliation_service.diagnose(aislado, "no-existe")


def _token(aislado, operation_id):
    return reconciliation_service.issue_token(
        aislado, operation_id=operation_id, username=USUARIO, password=PASSWORD,
    )[0]


def test_reautenticacion_correcta_emite_token(escenario):
    aislado, operation_id, _ = escenario
    token, segundos = reconciliation_service.issue_token(
        aislado, operation_id=operation_id, username=USUARIO, password=PASSWORD,
    )
    assert token and segundos == reconciliation_service.RECONCILE_TOKEN_SECONDS


def test_reautenticacion_con_contrasena_incorrecta(escenario):
    aislado, operation_id, _ = escenario
    with pytest.raises(ReconciliationError):
        reconciliation_service.issue_token(
            aislado, operation_id=operation_id, username=USUARIO, password="incorrecta",
        )


def test_la_contrasena_nunca_se_guarda(escenario):
    aislado, operation_id, _ = escenario
    _token(aislado, operation_id)
    with history_db.session(aislado.META_DB_PATH) as conn:
        filas = conn.execute("SELECT * FROM reconciliation_tokens").fetchall()
    assert filas and all(PASSWORD not in str(tuple(f)) for f in filas)


def _resolver(aislado, operation_id, **overrides):
    kwargs = dict(
        token=_token(aislado, operation_id), confirmacion="CONCILIAR",
        motivo="Verificado desde el Centro de conciliación", accion="CERRAR_COMO_NO_APLICADA",
        clasificacion_vista="NOT_APPLIED_SOURCE_INTACT", username=USUARIO,
    )
    kwargs.update(overrides)
    return reconciliation_service.resolve(aislado, operation_id, **kwargs)


def test_resolucion_valida_libera_el_bloqueo_e_invalida_el_preview(escenario):
    aislado, operation_id, fuente = escenario
    hash_antes = integrity_service.compute_sha256(fuente)

    r = _resolver(aislado, operation_id)
    assert r["bloqueo_liberado"] and r["preview_invalidado"] and r["requiere_nueva_auditoria"]
    # Nunca escribe en el Excel, ni siquiera al resolver.
    assert integrity_service.compute_sha256(fuente) == hash_antes

    from app.services import safe_save_service

    assert safe_save_service.check_pending_reconciliation(aislado, fuente) is None
    with history_db.session(aislado.META_DB_PATH) as conn:
        assert history_db.get_preview(conn, "prev-0001")["consumed"] == 1
        fila = conn.execute("SELECT * FROM reconciliations WHERE operation_id = ?", (operation_id,)).fetchone()
    assert fila["final_classification"] == "NOT_APPLIED_SOURCE_INTACT"
    assert fila["administered_by"] == USUARIO and fila["reason"]


def test_confirmacion_incorrecta_se_rechaza(escenario):
    aislado, operation_id, _ = escenario
    with pytest.raises(ReconciliationError, match="CONCILIAR"):
        _resolver(aislado, operation_id, confirmacion="conciliar ahora")


def test_motivo_vacio_se_rechaza(escenario):
    aislado, operation_id, _ = escenario
    with pytest.raises(ReconciliationError):
        _resolver(aislado, operation_id, motivo="   ")


def test_accion_incompatible_con_la_clasificacion_se_rechaza(escenario):
    aislado, operation_id, _ = escenario
    with pytest.raises(ReconciliationError, match="no corresponde"):
        _resolver(aislado, operation_id, accion="CONCILIAR_COMO_APLICADA")


def test_clasificacion_distinta_a_la_vista_se_rechaza(escenario):
    """Sección 27: si el archivo cambió entre la pantalla y el botón, no se
    resuelve sobre una realidad distinta de la que se mostró."""
    aislado, operation_id, _ = escenario
    with pytest.raises(ReconciliationError, match="cambió"):
        _resolver(aislado, operation_id, clasificacion_vista="APPLIED_AND_VERIFIED")


def test_token_no_se_puede_usar_dos_veces(escenario):
    aislado, operation_id, _ = escenario
    token = _token(aislado, operation_id)
    _resolver(aislado, operation_id, token=token)
    with pytest.raises(ReconciliationError):
        _resolver(aislado, operation_id, token=token)


def test_token_invalido_se_rechaza(escenario):
    aislado, operation_id, _ = escenario
    with pytest.raises(ReconciliationError):
        _resolver(aislado, operation_id, token="inventado")


def test_token_vencido_se_rechaza(escenario):
    aislado, operation_id, _ = escenario
    token = _token(aislado, operation_id)
    with history_db.session(aislado.META_DB_PATH) as conn:
        conn.execute("UPDATE reconciliation_tokens SET expires_at = ?",
                     ((datetime.now() - timedelta(minutes=1)).isoformat(),))
    with pytest.raises(ReconciliationError, match="caduc"):
        _resolver(aislado, operation_id, token=token)


def test_token_de_otro_usuario_se_rechaza(escenario):
    aislado, operation_id, _ = escenario
    token = _token(aislado, operation_id)
    with pytest.raises(ReconciliationError):
        _resolver(aislado, operation_id, token=token, username="otro-admin")


def test_operacion_ya_conciliada_no_se_resuelve_dos_veces(escenario):
    aislado, operation_id, _ = escenario
    _resolver(aislado, operation_id)
    with pytest.raises(ReconciliationError, match="ya fue conciliada"):
        _resolver(aislado, operation_id)


def test_indeterminada_no_se_puede_resolver(escenario, monkeypatch):
    aislado, operation_id, _ = escenario
    original = reconciliation_service.diagnose

    def indeterminado(settings, oid):
        d = original(settings, oid)
        return d.model_copy(update={
            "clasificacion": "INDETERMINATE", "recommended_action": "MANTENER_BLOQUEADA",
        })

    monkeypatch.setattr(reconciliation_service, "diagnose", indeterminado)
    with pytest.raises(ReconciliationError, match="evidencia suficiente"):
        _resolver(aislado, operation_id, clasificacion_vista="INDETERMINATE",
                  accion="CERRAR_COMO_NO_APLICADA")


def test_listado_de_pendientes_marca_la_bloqueante(escenario):
    aislado, operation_id, _ = escenario
    r = reconciliation_service.list_pending(aislado)
    assert r.bloqueo_activo and r.operacion_bloqueante == operation_id
    assert any(c.operation_id == operation_id and c.es_bloqueante for c in r.pendientes)
    assert r.archivo_alias == aislado.EXCEL_PATH.name

    _resolver(aislado, operation_id)
    despues = reconciliation_service.list_pending(aislado)
    assert not despues.bloqueo_activo
    assert any(c.operation_id == operation_id for c in despues.conciliadas_recientes)
