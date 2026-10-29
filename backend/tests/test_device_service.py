"""Autorización de dispositivos (fase 2026-08-13) y renombrado del
administrador. Todo sobre bases SQLite aisladas en `tmp_path` -- nunca la
base operativa ni ningún Excel."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.services import auth_service, device_service, history_db

UA_CELULAR = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
UA_PC = "Mozilla/5.0 (Windows NT 10.0; Win64) AppleWebKit/537.36 Chrome/120 Safari/537.36"


@pytest.fixture
def db(tmp_path):
    ruta = tmp_path / "meta.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username=history_db.ADMIN_USERNAME, password="Clave-De-Prueba-1")
    return ruta


@pytest.fixture
def settings_aislado(settings, tmp_path, db):
    # Este archivo ejercita el flujo de aprobación, que desde 2026-10-29 solo
    # rige con `DEVICE_APPROVAL_REQUIRED=true` (el modo por defecto, sin
    # aprobación, se prueba al final).
    return settings.model_copy(update={
        "META_DB_PATH": db, "SESSION_SECRET": "pepper-de-prueba", "DEVICE_APPROVAL_REQUIRED": True,
    })


def _solicitar(conn, settings, ua=UA_CELULAR, token=None):
    return device_service.registrar_o_verificar(
        conn, token=token, username=history_db.ADMIN_USERNAME, settings=settings,
        user_agent=ua, ip="127.0.0.1",
    )


# --------------------------------------------------------------------------
# Migración del usuario admin -> JOLARTE
#
# La migración es de DATOS y se aplica UNA sola vez, registrada en
# `schema_migrations` (corregido el 2026-08-19: antes se reejecutaba en cada
# `connect()`, lo que la convertía en una regla permanente "nunca puede
# existir un usuario admin" que nadie decidió). Por eso una instalación
# legacy se simula BORRANDO esa constancia, que es exactamente el estado de
# una base creada antes de que la migración existiera.
# --------------------------------------------------------------------------

def _marcar_como_legacy(conn) -> None:
    """Deja la base como una instalación ANTERIOR al renombrado: sin
    constancia de la migración, de modo que la próxima apertura la aplique."""
    conn.execute(
        "DELETE FROM schema_migrations WHERE nombre = ?", (history_db.MIGRACION_ADMIN_JOLARTE,)
    )


def test_instalacion_legacy_migra_admin_a_jolarte_conservando_todo(tmp_path):
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")
        antes = dict(auth_service.get_user(conn, "admin"))
        _marcar_como_legacy(conn)

    with history_db.session(ruta) as conn:   # `connect` aplica la migración pendiente
        migrado = auth_service.get_user(conn, history_db.ADMIN_USERNAME)
        assert migrado is not None, "el usuario debió renombrarse"
        assert auth_service.get_user(conn, "admin") is None, "no debe quedar el nombre anterior"
        # Se conserva TODO lo demás: es un renombrado, no un usuario nuevo.
        assert migrado["role"] == antes["role"]
        assert migrado["password_hash"] == antes["password_hash"]
        assert migrado["password_salt"] == antes["password_salt"]
        assert migrado["active"] == antes["active"]
        assert migrado["created_at"] == antes["created_at"]
        # Y la contraseña original sigue sirviendo.
        assert auth_service.verify_password("Clave-Original-1", migrado["password_hash"], migrado["password_salt"])


def test_la_migracion_se_aplica_una_sola_vez_y_queda_registrada(tmp_path):
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")
        _marcar_como_legacy(conn)

    with history_db.session(ruta) as conn:   # esta apertura la aplica
        assert auth_service.get_user(conn, history_db.ADMIN_USERNAME) is not None
        # Y ya no queda ninguna pendiente para las siguientes.
        assert history_db.aplicar_migraciones_pendientes(conn) == []
        registradas = conn.execute(
            "SELECT COUNT(*) AS n FROM schema_migrations WHERE nombre = ?",
            (history_db.MIGRACION_ADMIN_JOLARTE,),
        ).fetchone()["n"]
        assert registradas == 1, "debe quedar registrada exactamente una vez"


def test_conexiones_consecutivas_no_repiten_la_migracion(tmp_path):
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")
        _marcar_como_legacy(conn)

    for _ in range(3):
        with history_db.session(ruta):
            pass

    with history_db.session(ruta) as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1, \
            "no debe crearse un segundo administrador"
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM schema_migrations WHERE nombre = ?",
            (history_db.MIGRACION_ADMIN_JOLARTE,),
        ).fetchone()["n"] == 1
        assert auth_service.get_user(conn, history_db.ADMIN_USERNAME) is not None


def test_migrate_admin_username_es_idempotente_por_si_misma(tmp_path):
    """La función suelta también es idempotente, independientemente del
    registro: con JOLARTE ya presente y sin `admin`, no hace nada."""
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")
        _marcar_como_legacy(conn)

    with history_db.session(ruta) as conn:   # la apertura ya migró
        for _ in range(3):
            assert history_db.migrate_admin_username(conn) is False, "no debe volver a migrar"
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1


def test_base_nueva_nace_migrada_y_no_renombra_un_admin_posterior(tmp_path):
    """Defecto real corregido el 2026-08-19: una base nueva no tiene ningún
    `admin` histórico que convertir, así que nace ya migrada. Crear después un
    usuario llamado `admin` es legítimo y la migración NO debe tocarlo -- lo
    contrario convertía una migración histórica en una regla permanente."""
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")

    with history_db.session(ruta) as conn:
        assert auth_service.get_user(conn, "admin") is not None, "no debe renombrarse"
        assert auth_service.get_user(conn, history_db.ADMIN_USERNAME) is None
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1


def test_instalacion_ya_migrada_con_jolarte_no_cambia_nada(tmp_path):
    """Si JOLARTE ya existe y `admin` no, reevaluar la migración es inocuo."""
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username=history_db.ADMIN_USERNAME, password="Clave-Original-1")
        antes = dict(auth_service.get_user(conn, history_db.ADMIN_USERNAME))
        _marcar_como_legacy(conn)

    with history_db.session(ruta) as conn:
        assert dict(auth_service.get_user(conn, history_db.ADMIN_USERNAME)) == antes
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1


def test_la_migracion_no_corrompe_el_historial(tmp_path):
    """Las operaciones ya registradas las hizo un usuario llamado `admin` en
    su momento: reescribirlas falsificaría el historial."""
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")
        history_db.create_operation(
            conn, operation_id="op1", usuario="admin", modo="EDIT",
            inicio=datetime.now().isoformat(), estado="COMPLETED", source_path="X",
        )
        _marcar_como_legacy(conn)

    with history_db.session(ruta) as conn:
        fila = history_db.get_operation(conn, "op1")
        assert fila["usuario"] == "admin", "el registro histórico debe conservarse tal cual"
        assert auth_service.get_user(conn, history_db.ADMIN_USERNAME) is not None


def test_la_migracion_borra_las_sesiones_vivas(tmp_path, settings):
    ruta = tmp_path / "m.sqlite3"
    with history_db.session(ruta) as conn:
        auth_service.create_user(conn, username="admin", password="Clave-Original-1")
        auth_service.create_session(conn, username="admin", expire_minutes=60, pepper="p")
        _marcar_como_legacy(conn)

    with history_db.session(ruta) as conn:
        vivas = conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"]
    assert vivas == 0, "las sesiones de la identidad anterior no deben sobrevivir"


# --------------------------------------------------------------------------
# Flujo de autorización
# --------------------------------------------------------------------------

def test_dispositivo_nuevo_no_obtiene_acceso_y_crea_solicitud(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        assert check.autorizado is False
        assert check.estado == device_service.ESTADO_PENDIENTE
        assert check.token_nuevo, "debe entregarse un token de dispositivo nuevo"
        filas = device_service.listar(conn)
    assert len(filas) == 1
    assert filas[0]["estado"] == device_service.ESTADO_PENDIENTE


def test_aprobar_habilita_el_dispositivo(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        de_nuevo = device_service.registrar_o_verificar(
            conn, token=check.token_nuevo, username=history_db.ADMIN_USERNAME,
            settings=settings_aislado, user_agent=UA_CELULAR, ip="127.0.0.1",
        )
    assert de_nuevo.autorizado is True
    assert de_nuevo.estado == device_service.ESTADO_APROBADO


def test_rechazar_no_habilita_el_dispositivo(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.rechazar(conn, check.device_id, actor=history_db.ADMIN_USERNAME)
        de_nuevo = device_service.registrar_o_verificar(
            conn, token=check.token_nuevo, username=history_db.ADMIN_USERNAME,
            settings=settings_aislado, user_agent=UA_CELULAR, ip="127.0.0.1",
        )
    assert de_nuevo.autorizado is False
    assert de_nuevo.estado == device_service.ESTADO_RECHAZADO


def test_la_autorizacion_expira_exactamente_a_los_7_dias(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        antes = datetime.now()
        fila = device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        expira = datetime.fromisoformat(fila["expira_at"])
    # 7 días desde la aprobación, con holgura de un minuto por el tiempo de
    # ejecución de la propia prueba.
    assert abs((expira - (antes + timedelta(days=7))).total_seconds()) < 60


def test_la_actividad_no_renueva_la_autorizacion(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        fila = device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        expira_original = fila["expira_at"]

        for _ in range(3):   # varios accesos
            device_service.verificar_sesion(conn, check.token_nuevo, settings=settings_aislado)

        despues = device_service.get_by_id(conn, check.device_id)
    assert despues["expira_at"] == expira_original, "la actividad NO debe extender la fecha"
    assert despues["ultimo_acceso_at"] is not None, "pero sí debe registrarse el último acceso"


def test_dispositivo_vencido_deja_de_estar_autorizado(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        # Se retrocede la fecha de vencimiento para simular el paso del tiempo.
        conn.execute("UPDATE devices SET expira_at = ? WHERE device_id = ?",
                     ((datetime.now() - timedelta(seconds=1)).isoformat(), check.device_id))

        assert device_service.verificar_sesion(conn, check.token_nuevo, settings=settings_aislado) is False
        assert device_service.get_by_id(conn, check.device_id)["estado"] == device_service.ESTADO_VENCIDO


def test_revocar_invalida_de_inmediato(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        assert device_service.verificar_sesion(conn, check.token_nuevo, settings=settings_aislado) is True

        device_service.revocar(conn, check.device_id, actor=history_db.ADMIN_USERNAME)
        assert device_service.verificar_sesion(conn, check.token_nuevo, settings=settings_aislado) is False


def test_una_solicitud_no_puede_aprobarse_dos_veces(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        with pytest.raises(device_service.DeviceError):
            device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)


def test_una_solicitud_vencida_no_puede_reutilizarse(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        conn.execute("UPDATE devices SET solicitado_at = ? WHERE device_id = ?",
                     ((datetime.now() - timedelta(days=2)).isoformat(), check.device_id))
        device_service.caducar_vencidos(conn)
        with pytest.raises(device_service.DeviceError):
            device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)


def test_un_dispositivo_vencido_pide_autorizacion_con_token_nuevo(settings_aislado):
    """Una autorización vencida no debe poder revivir reusando su token."""
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        conn.execute("UPDATE devices SET expira_at = ? WHERE device_id = ?",
                     ((datetime.now() - timedelta(seconds=1)).isoformat(), check.device_id))

        de_nuevo = device_service.registrar_o_verificar(
            conn, token=check.token_nuevo, username=history_db.ADMIN_USERNAME,
            settings=settings_aislado, user_agent=UA_CELULAR, ip="127.0.0.1",
        )
    assert de_nuevo.autorizado is False
    assert de_nuevo.device_id != check.device_id, "debe emitirse una solicitud nueva, no reciclar la anterior"
    assert de_nuevo.token_nuevo != check.token_nuevo


def test_el_token_nunca_se_guarda_en_claro(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        guardado = conn.execute(
            "SELECT token_hash FROM devices WHERE device_id = ?", (check.device_id,)
        ).fetchone()["token_hash"]
    assert check.token_nuevo not in guardado
    assert guardado != check.token_nuevo
    assert len(guardado) == 64  # sha256 hex


# --------------------------------------------------------------------------
# Dispositivo principal y recuperación
# --------------------------------------------------------------------------

def test_el_celular_principal_no_vence(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        fila = device_service.consagrar_principal_con_codigo(
            conn, codigo=codigo, device_id=check.device_id, settings=settings_aislado)
        assert fila["es_principal"] == 1
        assert fila["expira_at"] is None, "el principal no debe tener fecha de vencimiento"

        device_service.caducar_vencidos(conn)
        assert device_service.get_by_id(conn, check.device_id)["estado"] == device_service.ESTADO_APROBADO


def test_el_principal_no_se_sustituye_sin_procedimiento_seguro(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        primero = _solicitar(conn, settings_aislado)
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        device_service.consagrar_principal_con_codigo(
            conn, codigo=codigo, device_id=primero.device_id, settings=settings_aislado)

        # Un segundo dispositivo aprobado por la vía normal NO es principal...
        segundo = _solicitar(conn, settings_aislado, ua=UA_PC)
        device_service.aprobar(conn, segundo.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        assert device_service.get_by_id(conn, segundo.device_id)["es_principal"] == 0
        # ...y por tanto no puede administrar dispositivos.
        assert device_service.puede_administrar_dispositivos(
            device_service.get_by_id(conn, segundo.device_id), history_db.ADMIN_USERNAME, settings_aislado,
        ) is False

        # Y el principal no puede revocarse desde la interfaz.
        with pytest.raises(device_service.DeviceError):
            device_service.revocar(conn, primero.device_id, actor=history_db.ADMIN_USERNAME)


def test_promover_principal_agrega_sin_revocar_al_existente(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        primero = _solicitar(conn, settings_aislado)
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        device_service.consagrar_principal_con_codigo(
            conn, codigo=codigo, device_id=primero.device_id, settings=settings_aislado)

        segundo = _solicitar(conn, settings_aislado, ua=UA_PC)
        device_service.aprobar(conn, segundo.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        device_service.promover_principal(conn, segundo.device_id, actor=history_db.ADMIN_USERNAME)

        # Ambos siguen siendo principales -- promover no sustituye a nadie.
        assert device_service.get_by_id(conn, primero.device_id)["es_principal"] == 1
        assert device_service.get_by_id(conn, segundo.device_id)["es_principal"] == 1

        # Con dos principales, ahora SÍ se puede revocar uno (queda el otro).
        device_service.revocar(conn, primero.device_id, actor=history_db.ADMIN_USERNAME)
        assert device_service.get_by_id(conn, primero.device_id)["estado"] == device_service.ESTADO_REVOCADO
        assert device_service.get_by_id(conn, primero.device_id)["es_principal"] == 0

        # Pero el último principal sigue protegido.
        with pytest.raises(device_service.DeviceError):
            device_service.revocar(conn, segundo.device_id, actor=history_db.ADMIN_USERNAME)


def test_promover_principal_exige_dispositivo_aprobado(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        pendiente = _solicitar(conn, settings_aislado)
        with pytest.raises(device_service.DeviceError):
            device_service.promover_principal(conn, pendiente.device_id, actor=history_db.ADMIN_USERNAME)


def test_recuperacion_local_invalida_el_principal_anterior(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        viejo = _solicitar(conn, settings_aislado)
        c1 = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        device_service.consagrar_principal_con_codigo(
            conn, codigo=c1, device_id=viejo.device_id, settings=settings_aislado)

        # Celular perdido: se registra uno nuevo y se canjea un código nuevo.
        nuevo = _solicitar(conn, settings_aislado, ua=UA_PC)
        c2 = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        device_service.consagrar_principal_con_codigo(
            conn, codigo=c2, device_id=nuevo.device_id, settings=settings_aislado)

        anterior = device_service.get_by_id(conn, viejo.device_id)
        actual = device_service.get_by_id(conn, nuevo.device_id)

    assert anterior["es_principal"] == 0
    assert anterior["estado"] == device_service.ESTADO_REVOCADO, "el principal anterior debe quedar invalidado"
    assert actual["es_principal"] == 1
    assert actual["estado"] == device_service.ESTADO_APROBADO


def test_el_codigo_de_recuperacion_es_de_un_solo_uso(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        d1 = _solicitar(conn, settings_aislado)
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        device_service.consagrar_principal_con_codigo(
            conn, codigo=codigo, device_id=d1.device_id, settings=settings_aislado)

        d2 = _solicitar(conn, settings_aislado, ua=UA_PC)
        with pytest.raises(device_service.DeviceError):
            device_service.consagrar_principal_con_codigo(
                conn, codigo=codigo, device_id=d2.device_id, settings=settings_aislado)


def test_el_codigo_de_recuperacion_caduca(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        d1 = _solicitar(conn, settings_aislado)
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        conn.execute("UPDATE device_recovery_codes SET expires_at = ?",
                     ((datetime.now() - timedelta(seconds=1)).isoformat(),))
        with pytest.raises(device_service.DeviceError):
            device_service.consagrar_principal_con_codigo(
                conn, codigo=codigo, device_id=d1.device_id, settings=settings_aislado)


def test_generar_un_codigo_nuevo_invalida_el_anterior(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        d1 = _solicitar(conn, settings_aislado)
        viejo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        with pytest.raises(device_service.DeviceError):
            device_service.consagrar_principal_con_codigo(
                conn, codigo=viejo, device_id=d1.device_id, settings=settings_aislado)


def test_el_codigo_de_recuperacion_no_se_guarda_en_claro(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        guardado = conn.execute("SELECT code_hash FROM device_recovery_codes").fetchone()["code_hash"]
    assert codigo not in guardado
    assert len(guardado) == 64


# --------------------------------------------------------------------------
# Auditoría e información mostrada
# --------------------------------------------------------------------------

def test_se_audita_todo_el_ciclo_de_vida(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, check.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        device_service.renombrar(conn, check.device_id, "Celular de prueba", actor=history_db.ADMIN_USERNAME)
        device_service.revocar(conn, check.device_id, actor=history_db.ADMIN_USERNAME)
        eventos = [e["evento"] for e in device_service.eventos(conn, check.device_id)]
    assert eventos == ["SOLICITADO", "APROBADO", "RENOMBRADO", "REVOCADO"]


def test_se_registra_informacion_util_del_dispositivo(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        fila = device_service.get_by_id(conn, check.device_id)
    assert fila["tipo"] == "Celular"
    assert fila["navegador"] == "Chrome"
    assert fila["sistema_operativo"] == "Android"
    assert fila["ip"] == "127.0.0.1"
    assert fila["solicitado_at"]


def test_el_nombre_del_dispositivo_es_editable(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        fila = device_service.renombrar(conn, check.device_id, "Celular de JOLARTE", actor=history_db.ADMIN_USERNAME)
        assert fila["nombre"] == "Celular de JOLARTE"
        with pytest.raises(device_service.DeviceError):
            device_service.renombrar(conn, check.device_id, "   ", actor=history_db.ADMIN_USERNAME)


def test_solo_jolarte_puede_administrar_dispositivos(settings_aislado):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        check = _solicitar(conn, settings_aislado)
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=settings_aislado)
        principal = device_service.consagrar_principal_con_codigo(
            conn, codigo=codigo, device_id=check.device_id, settings=settings_aislado)

    assert device_service.puede_administrar_dispositivos(
        principal, history_db.ADMIN_USERNAME, settings_aislado) is True
    # Mismo dispositivo principal, pero otro usuario: no.
    assert device_service.puede_administrar_dispositivos(
        principal, "OTRO_USUARIO", settings_aislado) is False
    # Sin dispositivo: no.
    assert device_service.puede_administrar_dispositivos(
        None, history_db.ADMIN_USERNAME, settings_aislado) is False


# --------------------------------------------------------------------------
# Sin aprobación obligatoria (DEVICE_APPROVAL_REQUIRED=false, por defecto
# desde 2026-10-29): credenciales correctas bastan.
# --------------------------------------------------------------------------

@pytest.fixture
def sin_aprobacion(settings_aislado):
    return settings_aislado.model_copy(update={"DEVICE_APPROVAL_REQUIRED": False})


def test_por_defecto_no_se_exige_aprobacion():
    from app.core.config import Settings

    assert Settings.model_fields["DEVICE_APPROVAL_REQUIRED"].default is False


def test_sin_aprobacion_un_dispositivo_nuevo_queda_aprobado_sin_vencimiento(sin_aprobacion):
    with history_db.session(sin_aprobacion.META_DB_PATH) as conn:
        check = _solicitar(conn, sin_aprobacion)
        assert check.autorizado and check.estado == device_service.ESTADO_APROBADO
        assert check.token_nuevo
        fila = device_service.get_by_id(conn, check.device_id)
        assert fila["estado"] == device_service.ESTADO_APROBADO and fila["expira_at"] is None
        assert fila["resuelto_por"] == "automatico"
        assert device_service.verificar_sesion(conn, check.token_nuevo, settings=sin_aprobacion)
        eventos = [e["evento"] for e in device_service.eventos(conn, check.device_id)]
    assert eventos == ["SOLICITADO", "APROBADO"]


def test_sin_aprobacion_una_solicitud_pendiente_previa_se_aprueba_conservando_su_identidad(
        settings_aislado, sin_aprobacion):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        pendiente = _solicitar(conn, settings_aislado)   # quedó pendiente antes del cambio
        check = _solicitar(conn, sin_aprobacion, token=pendiente.token_nuevo)
    assert check.autorizado and check.device_id == pendiente.device_id and check.token_nuevo is None


def test_sin_aprobacion_lo_aprobado_antes_deja_de_vencer(settings_aislado, sin_aprobacion):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        pendiente = _solicitar(conn, settings_aislado)
        device_service.aprobar(conn, pendiente.device_id, actor=history_db.ADMIN_USERNAME, dias=7)
        assert device_service.get_by_id(conn, pendiente.device_id)["expira_at"] is not None
        check = _solicitar(conn, sin_aprobacion, token=pendiente.token_nuevo)
        assert check.autorizado
        assert device_service.get_by_id(conn, pendiente.device_id)["expira_at"] is None


def test_sin_aprobacion_un_rechazado_o_revocado_entra_como_dispositivo_nuevo(settings_aislado, sin_aprobacion):
    with history_db.session(settings_aislado.META_DB_PATH) as conn:
        pendiente = _solicitar(conn, settings_aislado)
        device_service.rechazar(conn, pendiente.device_id, actor=history_db.ADMIN_USERNAME)
        check = _solicitar(conn, sin_aprobacion, token=pendiente.token_nuevo)
        assert check.autorizado and check.device_id != pendiente.device_id and check.token_nuevo
        # La fila rechazada no revive: sigue rechazada.
        assert device_service.get_by_id(conn, pendiente.device_id)["estado"] == device_service.ESTADO_RECHAZADO
