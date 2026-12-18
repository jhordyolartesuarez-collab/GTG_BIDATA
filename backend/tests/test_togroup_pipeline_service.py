"""Ficha técnica TOGroup + Copilot (fase 2026-09-02): resolución modelo/SKU
contra ZK_ORDENAMIENTO.xlsx y mezcla de medida/peso.

Reutiliza el mismo helper sintético `build_zk` que el resto de la suite de
ZK -- ninguna prueba de este archivo toca el ZK real. La corrida real de
Selenium (login, búsqueda, medida/peso reales) se verificó manualmente
contra `bot_togroup.py` real (ver el plan de la fase); aquí solo se
sustituye el subprocess por un doble para probar el manejo del log.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from openpyxl import Workbook

from app.core.exceptions import TogroupPlantillaInvalidaError
from app.services import history_db, togroup_pipeline_service as pipeline
from app.services import togroup_prompt_templates, zk_consulta_service
from tests.test_zk_consulta_service import build_zk


def _insertar_batch_activo(conn, batch_id, *, estado, instance_token, heartbeat_at, backend_pid=1):
    ahora = datetime.now().isoformat()
    history_db.create_togroup_batch(
        conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
        workers_copilot=1, estado=estado, paso_actual="corriendo", error=None,
        instance_token=instance_token, backend_pid=backend_pid, heartbeat_at=heartbeat_at,
        actualizado_at=ahora,
    )


def _cache_sintetico(tmp_path, settings):
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["241208", "10006", "AMOLADORA", "LACELA", "SM01", "01AMOLADORAS", "MAQUINARIA", "04", "VIGENTE"],
            # Mismo CODIGO normalizado dos veces -> ambiguo por modelo.
            ["AMBIG", "601", "A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
            ["ambig", "602", "B", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    settings_zk = settings.model_copy(update={"ZK_PATH": zk})
    zk_consulta_service.invalidate_cache()
    return zk_consulta_service.get_consulta_cache(settings_zk)


def test_resuelve_por_modelo_directo(settings, tmp_path):
    cache = _cache_sintetico(tmp_path, settings)
    modelo, estado, obs = pipeline.resolver_codigo(cache, "241208")
    assert modelo == "241208"
    assert estado == "PENDIENTE"
    assert obs is None


def test_resuelve_por_sku(settings, tmp_path):
    cache = _cache_sintetico(tmp_path, settings)
    modelo, estado, obs = pipeline.resolver_codigo(cache, "10006")
    assert modelo == "241208"
    assert estado == "PENDIENTE"
    assert obs is None


def test_modelo_ambiguo_no_encontrado(settings, tmp_path):
    cache = _cache_sintetico(tmp_path, settings)
    modelo, estado, obs = pipeline.resolver_codigo(cache, "AMBIG")
    assert modelo is None
    assert estado == "NO_ENCONTRADO"
    assert "ambiguo" in obs


def test_codigo_inexistente_no_encontrado(settings, tmp_path):
    cache = _cache_sintetico(tmp_path, settings)
    modelo, estado, obs = pipeline.resolver_codigo(cache, "NOEXISTE")
    assert modelo is None
    assert estado == "NO_ENCONTRADO"
    assert "NOEXISTE" in obs


def test_cargar_medida_peso_convierte_punto_a_coma(tmp_path):
    ruta = tmp_path / "modelos_salida_lineas.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Modelo", "Datos", "Medida", "Peso"])
    ws.append(["241208", "Primera especificación", "45.5x30.2x20 cm", "12.3 kg"])
    ws.append(["241208", "Segunda especificación", "", ""])
    wb.save(ruta)

    resultado = pipeline._cargar_medida_peso(ruta)

    assert resultado["241208"] == ("45,5x30,2x20 cm", "12,3 kg")


def test_ejecutar_lote_guarda_el_log_crudo_completo(settings, tmp_path):
    """Encontrado en la validación real 2026-09-02: solo se guardaban las
    líneas STAGE/STATUS/PROGRESS; el resto (login, diagnóstico propio de
    bot_togroup.py) se perdía -- imposible diagnosticar un fallo silencioso
    (rc=0 sin haber terminado de verdad) sin el log crudo completo."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(
        json.dumps({"paths": {"excel_input": str(tmp_path / "modelos.xlsx")}}), encoding="utf-8",
    )
    log_dir = tmp_path / "logs"
    s = settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
        "LOG_DIR": log_dir,
        "TOGROUP_SPECS_LINEAS_XLSX": None,
    })

    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="batch1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="RESOLVIENDO", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "batch1", [{
            "codigo_ingresado": "241208", "modelo_resuelto": "241208",
            "estado": "PENDIENTE", "observacion_resolucion": None, "actualizado_at": ahora,
        }])

    lineas = [
        "Iniciando Chrome...\n",
        "241208: no se encontro tarjeta exacta.\n",  # línea SIN prefijo reconocido
        "STAGE scraper\n",
        "PROGRESS 1/1\n",
        "",  # fin de stdout
    ]

    class _FakeStdout:
        def __init__(self):
            self._it = iter(lineas)

        def readline(self):
            return next(self._it, "")

    class _FakeProceso:
        stdout = _FakeStdout()
        pid = 4242

        def wait(self):
            return 0

    with patch.object(pipeline, "_start_bot_process", return_value=_FakeProceso()):
        pipeline._ejecutar_lote(s, "batch1")

    log_path = log_dir / "togroup_batch_batch1.log"
    assert log_path.is_file()
    contenido = log_path.read_text(encoding="utf-8")
    assert "Iniciando Chrome..." in contenido
    assert "241208: no se encontro tarjeta exacta." in contenido
    assert "STAGE scraper" in contenido


# --------------------------------------------------------------------------
# Corte 1.1: recuperación de lotes huérfanos
# --------------------------------------------------------------------------

def test_1_lote_activo_con_heartbeat_reciente_no_se_toca(settings, tmp_path):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(conn, "b1", estado="SCRAPEANDO", instance_token=pipeline.INSTANCE_TOKEN, heartbeat_at=ahora)

    recuperados = pipeline.recuperar_lotes_huerfanos(s)

    assert recuperados == []
    with history_db.session(s.META_DB_PATH) as conn:
        assert history_db.get_togroup_batch(conn, "b1")["estado"] == "SCRAPEANDO"


def test_2_lote_activo_con_heartbeat_vencido_se_recupera(settings, tmp_path):
    s = settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3", "TOGROUP_HEARTBEAT_STALE_SECONDS": 60,
    })
    vencido = (datetime.now() - timedelta(seconds=120)).isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(conn, "b2", estado="SCRAPEANDO", instance_token=pipeline.INSTANCE_TOKEN, heartbeat_at=vencido)

    recuperados = pipeline.recuperar_lotes_huerfanos(s)

    assert recuperados == ["b2"]
    with history_db.session(s.META_DB_PATH) as conn:
        batch = history_db.get_togroup_batch(conn, "b2")
    assert batch["estado"] == "INTERRUMPIDO"
    assert batch["terminado_at"] is not None
    assert "60" in batch["error"]  # el motivo real (umbral configurado), no un texto genérico


def test_3_y_9_lote_de_instancia_anterior_se_recupera_sin_mirar_heartbeat(settings, tmp_path):
    """Cubre a la vez el requisito 3 (instancia anterior) y el 9 (reinicio
    simulado del backend): `INSTANCE_TOKEN` es distinto en cada corrida real
    del proceso -- guardar un valor distinto al actual ES la simulación
    correcta de "el backend se reinició", sin poder reiniciar el intérprete
    de verdad dentro de la prueba."""
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()  # heartbeat recién actualizado -- no importa, igual se recupera
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(conn, "b3", estado="SCRAPEANDO", instance_token="instancia-anterior-del-backend", heartbeat_at=ahora)

    recuperados = pipeline.recuperar_lotes_huerfanos(s)

    assert recuperados == ["b3"]


def test_no_se_engana_por_pid_reutilizado(settings, tmp_path):
    """Windows puede reutilizar un PID: el `backend_pid` guardado coincide
    con `os.getpid()` actual, pero el `instance_token` es de una corrida
    anterior -- debe recuperarse igual. La decisión NUNCA se basa en el PID."""
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(
            conn, "b_pid", estado="SCRAPEANDO", instance_token="instancia-anterior",
            heartbeat_at=ahora, backend_pid=os.getpid(),
        )

    recuperados = pipeline.recuperar_lotes_huerfanos(s)

    assert recuperados == ["b_pid"]


def test_4_recuperacion_es_idempotente(settings, tmp_path):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(conn, "b4", estado="SCRAPEANDO", instance_token="vieja", heartbeat_at=ahora)

    primera = pipeline.recuperar_lotes_huerfanos(s)
    segunda = pipeline.recuperar_lotes_huerfanos(s)

    assert primera == ["b4"]
    assert segunda == []
    with history_db.session(s.META_DB_PATH) as conn:
        assert history_db.get_togroup_batch(conn, "b4")["estado"] == "INTERRUMPIDO"


def test_5_conserva_items_terminados_y_solo_interrumpe_los_activos(settings, tmp_path):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(conn, "b5", estado="SCRAPEANDO", instance_token="vieja", heartbeat_at=ahora)
        history_db.insert_togroup_batch_items(conn, "b5", [
            {"codigo_ingresado": "A", "modelo_resuelto": "A", "estado": "ESPERANDO_COPILOT",
             "observacion_resolucion": None, "actualizado_at": ahora},
            {"codigo_ingresado": "B", "modelo_resuelto": "B", "estado": "PENDIENTE",
             "observacion_resolucion": None, "actualizado_at": ahora},
            {"codigo_ingresado": "C", "modelo_resuelto": "C", "estado": "SCRAPEANDO",
             "observacion_resolucion": None, "actualizado_at": ahora},
            {"codigo_ingresado": "D", "modelo_resuelto": None, "estado": "NO_ENCONTRADO",
             "observacion_resolucion": "no está en ZK", "actualizado_at": ahora},
        ])
        history_db.update_togroup_batch_item(conn, "b5", "A", medida="10x10x10 cm", peso="1 kg")

    pipeline.recuperar_lotes_huerfanos(s)

    with history_db.session(s.META_DB_PATH) as conn:
        items = {it["codigo_ingresado"]: it for it in history_db.list_togroup_batch_items(conn, "b5")}
    assert items["A"]["estado"] == "ESPERANDO_COPILOT"
    assert items["A"]["medida"] == "10x10x10 cm"  # conservado tal cual, nunca tocado
    assert items["B"]["estado"] == "INTERRUMPIDO"
    assert items["C"]["estado"] == "INTERRUMPIDO"
    assert items["D"]["estado"] == "NO_ENCONTRADO"  # ya estaba resuelto/bloqueado, se conserva


def test_6_y_10_crear_lote_libera_el_candado_sin_update_manual(settings, tmp_path):
    """Cubre el requisito 6 (liberación del bloqueo) y el 10 (sin UPDATE
    manual): el propio `crear_lote()` -- exactamente lo que llama el
    endpoint real -- recupera el huérfano solo y arranca el lote nuevo en la
    misma llamada."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(
        json.dumps({"paths": {"excel_input": str(tmp_path / "modelos.xlsx")}}), encoding="utf-8",
    )
    s = settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
        "LOG_DIR": tmp_path / "logs",
    })
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(conn, "b6", estado="SCRAPEANDO", instance_token="vieja-instancia-muerta", heartbeat_at=ahora)
        assert history_db.batch_en_curso_existe(conn) is True

    # Ningún UPDATE manual entre medias -- solo la llamada pública real.
    nuevo_batch_id = pipeline.crear_lote(s, usuario="qa", codigos=["NOEXISTE_XYZ_JAMAS_EN_ZK"])

    assert nuevo_batch_id != "b6"
    with history_db.session(s.META_DB_PATH) as conn:
        viejo = history_db.get_togroup_batch(conn, "b6")
    assert viejo["estado"] == "INTERRUMPIDO"


def test_obtener_ultimo_lote_devuelve_el_de_creado_at_mas_reciente(settings, tmp_path):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    assert pipeline.obtener_ultimo_lote(s) is None

    with history_db.session(s.META_DB_PATH) as conn:
        _insertar_batch_activo(
            conn, "viejo", estado="LISTO", instance_token="t1",
            heartbeat_at="2026-01-01T00:00:00",
        )
        _insertar_batch_activo(
            conn, "nuevo", estado="LISTO", instance_token="t2",
            heartbeat_at="2026-01-02T00:00:00",
        )
        history_db.update_togroup_batch(conn, "viejo", creado_at="2026-01-01T00:00:00")
        history_db.update_togroup_batch(conn, "nuevo", creado_at="2026-01-02T00:00:00")

    assert pipeline.obtener_ultimo_lote(s)["batch_id"] == "nuevo"


# --------------------------------------------------------------------------
# Corte 1.1: cancelación cooperativa
# --------------------------------------------------------------------------

class _ProcesoCooperativo:
    """Termina apenas recibe terminate() -- nunca hace falta kill()."""

    def __init__(self):
        self.terminated = False
        self.killed = False

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        if self.terminated:
            return 0
        raise subprocess.TimeoutExpired(cmd="fake", timeout=timeout)


class _ProcesoQueNoTermina:
    """Ignora terminate() -- solo "muere" cuando lo matan con kill()."""

    def __init__(self):
        self.terminated = False
        self.killed = False

    def terminate(self):
        self.terminated = True  # se registra, pero el proceso "no le hace caso"

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        if self.killed:
            return -9
        raise subprocess.TimeoutExpired(cmd="fake", timeout=timeout)


def test_7_cancelacion_con_subprocess_cooperativo():
    proc = _ProcesoCooperativo()
    hubo_kill = pipeline._terminar_proceso_cooperativo(proc, espera_s=0.2)
    assert proc.terminated is True
    assert proc.killed is False
    assert hubo_kill is False


def test_8_cancelacion_con_subprocess_que_no_termina():
    proc = _ProcesoQueNoTermina()
    hubo_kill = pipeline._terminar_proceso_cooperativo(proc, espera_s=0.2)
    assert proc.terminated is True
    assert proc.killed is True
    assert hubo_kill is True


def test_cancelar_mata_tambien_al_nieto_que_hereda_stdout():
    """Incidente 2026-11-04: chromedriver (nieto) heredaba el pipe y el readline del
    lote cancelado nunca veía EOF. Tras cancelar, la salida tiene que cerrarse."""
    import sys as _sys
    nieto = "import time; time.sleep(60)"
    hijo = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {nieto!r}]); print('listo', flush=True); time.sleep(60)"
    proc = subprocess.Popen([_sys.executable, "-c", hijo], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert proc.stdout.readline().strip() == "listo"
    pipeline._terminar_proceso_cooperativo(proc, espera_s=5)
    resultado = []
    lector = threading.Thread(target=lambda: resultado.append(proc.stdout.read()), daemon=True)
    lector.start()
    lector.join(timeout=10)
    assert not lector.is_alive(), "la salida sigue abierta: quedó vivo un proceso del árbol"


# --------------------------------------------------------------------------
# Corte 1.1: modo packing -- replica extraer_modelos_packing_new.py
# --------------------------------------------------------------------------

def test_resolver_modelos_packing_replica_el_filtro_original(tmp_path):
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {
            "source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL",
            "header_row": 4, "modelo_col": "CODIGO",
        },
    }), encoding="utf-8")

    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    ws.append(["(fila libre 1)"])
    ws.append(["(fila libre 2)"])
    ws.append(["(fila libre 3)"])
    ws.append(["Item", "CODIGO", "X", "Y", "Nª PCK", "Nª DESC PCK", "Descripcion", "NEW"])
    ws.append([1, "MOD1", None, None, 55, "P2026-55-001", "desc1", "NEW"])
    ws.append([2, "MOD2", None, None, 55, "P2026-55-002", "desc2", "NEW"])
    ws.append([3, "MOD1", None, None, 55, "P2026-55-003", "desc1-dup", "NEW"])  # duplicado -> se ignora
    ws.append([4, "MOD3", None, None, 55, "P2026-55-004", "desc3", "USADO"])  # no NEW -> se ignora
    ws.append([5, "MOD4", None, None, 56, "P2026-56-001", "desc4", "NEW"])  # otro packing -> se ignora
    ws.append([6, "MOD5", None, None, 55, "P2025-55-001", "desc5", "NEW"])  # otro prefijo -> se ignora
    wb.save(tmp_path / "contenedores.xlsx")

    modelos = pipeline.resolver_modelos_packing(pipeline_dir, "P2026", 55)

    assert modelos == ["MOD1", "MOD2"]


def test_resolver_modelos_packing_prefijo_tolera_con_o_sin_p(tmp_path):
    """Pedido del usuario tras el reporte del packing "2026-74": "2026",
    "P2026" y "p2026" deben resolver el mismo packing contra un valor real
    "P2026-74-...". Solo se tolera la "P"/"p" inicial -- no se reescribe el
    prefijo tecleado en ningún lado."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {"source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL", "header_row": 4},
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    for _ in range(3):
        ws.append([])
    ws.append(["Item", "CODIGO", "Nª PCK", "Nª DESC PCK", "NEW"])
    ws.append([1, "MOD1", 74, "P2026-74-001", "NEW"])
    wb.save(tmp_path / "contenedores.xlsx")

    for prefijo_tecleado in ("2026", "P2026", "p2026"):
        assert pipeline.resolver_modelos_packing(pipeline_dir, prefijo_tecleado, 74) == ["MOD1"]


def test_resolver_modelos_packing_numero_inexistente(tmp_path):
    """Ningún Nª PCK coincide con el número pedido -- el mensaje lo dice
    explícito en vez de devolver [] y dejar que el llamador adivine."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {"source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL", "header_row": 4},
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    for _ in range(3):
        ws.append([])
    ws.append(["Item", "CODIGO", "Nª PCK", "NEW"])
    ws.append([1, "MOD1", 55, "USADO"])
    wb.save(tmp_path / "contenedores.xlsx")

    with pytest.raises(pipeline.TogroupPackingInvalidoError, match="No existe ningún packing número 999"):
        pipeline.resolver_modelos_packing(pipeline_dir, "P2026", 999)


def test_resolver_modelos_packing_prefijo_no_coincide(tmp_path):
    """Caso real reportado: el número existe (varios años lo reusan) pero
    ninguna fila arranca con el prefijo pedido -- el mensaje lista los
    prefijos reales encontrados para ese número, sin adivinar cuál quiso
    decir el usuario."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {"source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL", "header_row": 4},
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    for _ in range(3):
        ws.append([])
    ws.append(["Item", "CODIGO", "Nª PCK", "Nª DESC PCK", "NEW"])
    ws.append([1, "MOD1", 74, "P2025-74-001", "NEW"])
    ws.append([2, "MOD2", 74, "P2026-74-001", "NEW"])
    wb.save(tmp_path / "contenedores.xlsx")

    with pytest.raises(
        pipeline.TogroupPackingInvalidoError,
        match=r"Prefijos que sí existen para ese número: P2025-74, P2026-74",
    ):
        pipeline.resolver_modelos_packing(pipeline_dir, "2027", 74)


def test_resolver_modelos_packing_sin_items_new(tmp_path):
    """El packing existe y el prefijo coincide, pero ninguna fila tiene NEW
    literal hoy."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {"source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL", "header_row": 4},
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    for _ in range(3):
        ws.append([])
    ws.append(["Item", "CODIGO", "Nª PCK", "Nª DESC PCK", "NEW"])
    ws.append([1, "MOD1", 74, "P2026-74-001", "USADO"])
    wb.save(tmp_path / "contenedores.xlsx")

    with pytest.raises(
        pipeline.TogroupPackingInvalidoError,
        match="existe pero no tiene ningún item marcado NEW hoy",
    ):
        pipeline.resolver_modelos_packing(pipeline_dir, "P2026", 74)


# --------------------------------------------------------------------------
# Fase 2A: packing sin columna NEW -- el archivo real de hoy no la tiene.
# --------------------------------------------------------------------------

def test_packing_sin_columna_new_devuelve_codigo_especifico(tmp_path):
    """Confirmado contra el archivo REAL: el propio extraer_modelos_packing_new.py
    original falla igual (ValueError) cuando falta NEW -- no es un defecto de
    esta réplica. No se inventa otra interpretación ni se seleccionan todos
    los modelos: se corta con un código propio y reconocible."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {"source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL", "header_row": 4},
    }), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    for _ in range(3):
        ws.append([])
    # Encabezados reales de hoy: SIN columna NEW.
    ws.append(["Item", "CODIGO", "Nª PCK", "Nª DESC PCK"])
    ws.append([1, "MOD1", 55, "P2026-55-001"])
    wb.save(tmp_path / "contenedores.xlsx")

    with pytest.raises(pipeline.TogroupPackingSinColumnaNewError) as exc_info:
        pipeline.resolver_modelos_packing(pipeline_dir, "P2026", 55)
    assert exc_info.value.codigo == "TOGROUP_PACKING_SIN_COLUMNA_NEW"
    # El archivo no se tocó.
    assert (tmp_path / "contenedores.xlsx").stat().st_size > 0


# --------------------------------------------------------------------------
# Fase 2026-09-07: ruta configurable del Excel de packings.
# --------------------------------------------------------------------------

def _settings_con_pipeline_dir(tmp_path, settings):
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({
        "togroup": {"password": "no-debe-tocarse"},
        "packings": {"source_excel": str(tmp_path / "contenedores.xlsx"), "sheet": "GNRL"},
    }), encoding="utf-8")
    (tmp_path / "contenedores.xlsx").write_bytes(b"contenido")
    return settings.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
        # Aislada (fase 2026-09-16): el override de TOGROUP_PIPELINE_DIR vive
        # en la base auxiliar (nunca en config.json) -- sin esto, las pruebas
        # que lo guardan escribirían en la base auxiliar REAL del proyecto
        # (data/bd_mejorada_meta.sqlite3, el default de `settings` real) en
        # vez de en una descartable.
        "META_DB_PATH": tmp_path / "meta.sqlite3",
    }), pipeline_dir


def test_obtener_ruta_packing_devuelve_la_configurada(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    info = pipeline.obtener_ruta_packing(s)
    assert info["ruta"] == str(tmp_path / "contenedores.xlsx")
    assert info["existe"] is True
    assert info["actualizado_at"] is None


def test_actualizar_ruta_packing_rechaza_vacia(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    with pytest.raises(pipeline.TogroupPackingInvalidoError):
        pipeline.actualizar_ruta_packing(s, ruta="  ", usuario="qa")


def test_actualizar_ruta_packing_rechaza_extension_invalida(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    otro = tmp_path / "otro.csv"
    otro.write_text("x")
    with pytest.raises(pipeline.TogroupPackingInvalidoError):
        pipeline.actualizar_ruta_packing(s, ruta=str(otro), usuario="qa")


def test_actualizar_ruta_packing_rechaza_inexistente(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    with pytest.raises(pipeline.TogroupPackingInvalidoError):
        pipeline.actualizar_ruta_packing(s, ruta=str(tmp_path / "no_existe.xlsx"), usuario="qa")


def test_actualizar_ruta_packing_rechaza_relativa(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    with pytest.raises(pipeline.TogroupPackingInvalidoError):
        pipeline.actualizar_ruta_packing(s, ruta="relativo/contenedores.xlsx", usuario="qa")


def test_actualizar_ruta_packing_guarda_y_preserva_el_resto_del_config(tmp_path, settings):
    s, pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    nuevo = tmp_path / "nuevo_contenedores.xlsx"
    nuevo.write_bytes(b"contenido nuevo")

    resultado = pipeline.actualizar_ruta_packing(s, ruta=str(nuevo), usuario="jolarte")

    assert resultado["ruta"] == str(nuevo)
    assert resultado["existe"] is True
    assert resultado["actualizado_por"] == "jolarte"
    assert resultado["actualizado_at"] is not None

    # Persiste de verdad, y no toca el resto del config.json (ni un secreto
    # no relacionado con packings).
    info = pipeline.obtener_ruta_packing(s)
    assert info["ruta"] == str(nuevo)
    datos = json.loads((pipeline_dir / "config.json").read_text(encoding="utf-8"))
    assert datos["togroup"]["password"] == "no-debe-tocarse"


def test_actualizar_ruta_packing_avisa_si_es_una_carpeta_temporal(tmp_path, settings, monkeypatch):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    temp_dir = tmp_path / "temp_simulado"
    temp_dir.mkdir()
    monkeypatch.setattr(pipeline.tempfile, "gettempdir", lambda: str(temp_dir))
    archivo_temporal = temp_dir / "contenedores.xlsx"
    archivo_temporal.write_bytes(b"contenido")

    resultado = pipeline.actualizar_ruta_packing(s, ruta=str(archivo_temporal), usuario="qa")

    assert resultado["advertencia"] is not None


# --------------------------------------------------------------------------
# Fase 2026-09-16: ruta configurable del Excel de medida/peso (mismo patrón
# que packings) + override de TOGROUP_PIPELINE_DIR (base auxiliar, no
# config.json -- ese archivo vive DENTRO de la carpeta que se reconfigura).
# --------------------------------------------------------------------------

def test_obtener_ruta_specs_lineas_cae_al_valor_de_env_sin_override(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    specs = tmp_path / "specs.xlsx"
    specs.write_bytes(b"contenido")
    s = s.model_copy(update={"TOGROUP_SPECS_LINEAS_XLSX": specs})

    info = pipeline.obtener_ruta_specs_lineas(s)

    assert info["ruta"] == str(specs)
    assert info["existe"] is True
    assert info["actualizado_at"] is None


def test_actualizar_ruta_specs_lineas_guarda_en_config_json_sin_pisar_packings(tmp_path, settings):
    s, pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    nuevo = tmp_path / "specs_nuevo.xlsx"
    nuevo.write_bytes(b"contenido")

    resultado = pipeline.actualizar_ruta_specs_lineas(s, ruta=str(nuevo), usuario="jolarte")

    assert resultado["ruta"] == str(nuevo)
    assert resultado["actualizado_por"] == "jolarte"
    info = pipeline.obtener_ruta_specs_lineas(s)
    assert info["ruta"] == str(nuevo)
    datos = json.loads((pipeline_dir / "config.json").read_text(encoding="utf-8"))
    assert datos["packings"]["source_excel"] == str(tmp_path / "contenedores.xlsx")


def test_ruta_specs_lineas_prioriza_el_override_de_config_sobre_env(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    override = tmp_path / "specs_override.xlsx"
    override.write_bytes(b"contenido")
    pipeline.actualizar_ruta_specs_lineas(s, ruta=str(override), usuario="qa")

    s = s.model_copy(update={"TOGROUP_SPECS_LINEAS_XLSX": tmp_path / "specs_env.xlsx"})

    assert pipeline._ruta_specs_lineas(s) == override


def test_actualizar_ruta_specs_lineas_rechaza_extension_invalida(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    otro = tmp_path / "otro.csv"
    otro.write_text("x")
    with pytest.raises(pipeline.TogroupSpecsLineasInvalidoError):
        pipeline.actualizar_ruta_specs_lineas(s, ruta=str(otro), usuario="qa")


def test_requerir_pipeline_configurado_usa_env_sin_override(tmp_path, settings):
    s, pipeline_dir_env = _settings_con_pipeline_dir(tmp_path, settings)

    resuelto, _venv = pipeline._requerir_pipeline_configurado(s)

    assert resuelto == pipeline_dir_env


def test_requerir_pipeline_configurado_prioriza_el_override_de_la_base_auxiliar(tmp_path, settings):
    s, pipeline_dir_env = _settings_con_pipeline_dir(tmp_path, settings)
    pipeline_dir_nuevo = tmp_path / "pipeline_nuevo"
    pipeline_dir_nuevo.mkdir()
    pipeline.actualizar_ruta_pipeline_dir(s, ruta=str(pipeline_dir_nuevo), usuario="jolarte")

    resuelto, _venv = pipeline._requerir_pipeline_configurado(s)

    assert resuelto == pipeline_dir_nuevo
    assert resuelto != pipeline_dir_env


def test_actualizar_ruta_pipeline_dir_rechaza_un_archivo(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    archivo = tmp_path / "no_es_carpeta.txt"
    archivo.write_text("x")
    with pytest.raises(pipeline.TogroupPipelineDirInvalidoError):
        pipeline.actualizar_ruta_pipeline_dir(s, ruta=str(archivo), usuario="qa")


def test_actualizar_ruta_pipeline_dir_rechaza_relativa(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    with pytest.raises(pipeline.TogroupPipelineDirInvalidoError):
        pipeline.actualizar_ruta_pipeline_dir(s, ruta="relativo", usuario="qa")


def test_actualizar_ruta_pipeline_dir_avisa_si_no_tiene_basura_ui_todavia(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    carpeta_nueva = tmp_path / "carpeta_sin_basura_ui"
    carpeta_nueva.mkdir()

    resultado = pipeline.actualizar_ruta_pipeline_dir(s, ruta=str(carpeta_nueva), usuario="qa")

    assert resultado["advertencia"] is not None


def test_actualizar_ruta_pipeline_dir_sin_advertencia_si_ya_tiene_basura_ui(tmp_path, settings):
    s, _pipeline_dir = _settings_con_pipeline_dir(tmp_path, settings)
    carpeta_nueva = tmp_path / "carpeta_con_basura_ui"
    (carpeta_nueva / "BASURA_UI").mkdir(parents=True)

    resultado = pipeline.actualizar_ruta_pipeline_dir(s, ruta=str(carpeta_nueva), usuario="qa")

    assert resultado["advertencia"] is None


# --------------------------------------------------------------------------
# Fase 2A: preparación de fuentes/prompt -- aislamiento, determinismo,
# archivos faltantes, path traversal.
# --------------------------------------------------------------------------

def _settings_con_fuentes(tmp_path, settings, *, zk_rows):
    pipeline_dir = tmp_path / "pipeline"
    basura_ui = pipeline_dir / "BASURA_UI"
    basura_ui.mkdir(parents=True)
    (pipeline_dir / "config.json").write_text(
        json.dumps({"paths": {"excel_input": str(tmp_path / "modelos.xlsx")}}), encoding="utf-8",
    )

    specs_path = tmp_path / "modelos_salida_lineas.xlsx"
    zk_path = tmp_path / "zk.xlsx"
    build_zk(zk_path, total_zk_rows=zk_rows, sistemas_rows=[])

    return settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
        "TOGROUP_SPECS_LINEAS_XLSX": specs_path,
        "ZK_PATH": zk_path,
        "LOG_DIR": tmp_path / "logs",
    }), basura_ui, specs_path


def _escribir_specs(ruta, filas):
    wb = Workbook()
    ws = wb.active
    ws.append(["Modelo", "Datos", "Medida", "Peso"])
    for fila in filas:
        ws.append(list(fila))
    wb.save(ruta)


def test_construir_fuentes_no_mezcla_modelos(tmp_path, settings):
    zk_rows = [
        ["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["MOD2", "SKU2", "Descripcion dos", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
    ]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [
        ("MOD1", "Especificacion propia de MOD1", "10x10x10 cm", "1.5 kg"),
        ("MOD2", "Especificacion propia de MOD2", "20x20x20 cm", "2.5 kg"),
    ])
    (basura_ui / "MOD1_ALLI").mkdir()
    (basura_ui / "MOD1_ALLI" / "MOD1_A.jpg").write_bytes(b"img1")
    (basura_ui / "MOD2_ALLI").mkdir()
    (basura_ui / "MOD2_ALLI" / "MOD2_A.png").write_bytes(b"img2")

    f1 = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    f2 = pipeline.construir_fuentes(s, modelo="MOD2", codigo_ingresado="MOD2")

    assert f1["descripcion"] == "Descripcion uno"
    assert f2["descripcion"] == "Descripcion dos"
    assert f1["especificaciones"] == ["Especificacion propia de MOD1"]
    assert f2["especificaciones"] == ["Especificacion propia de MOD2"]
    assert f1["medida"] == "10x10x10 cm" and f1["peso"] == "1,5 kg"
    assert f2["medida"] == "20x20x20 cm" and f2["peso"] == "2,5 kg"
    assert f1["imagen"]["nombre_archivo"] == "MOD1_A.jpg"
    assert f2["imagen"]["nombre_archivo"] == "MOD2_A.png"
    # Nada de MOD2 aparece en las fuentes de MOD1, ni al revés.
    assert "MOD2" not in json.dumps(f1)
    assert "MOD1" not in json.dumps(f2)


def test_construir_fuentes_incluye_procedencia_detallada(tmp_path, settings):
    """Corrección 3: cada fuente trae de dónde salió -- nunca una ruta
    absoluta, siempre nombre de archivo / hoja / columna / regla."""
    zk_rows = [["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion propia de MOD1", "10x10x10 cm", "1.5 kg")])
    (basura_ui / "MOD1_ALLI").mkdir()
    (basura_ui / "MOD1_ALLI" / "MOD1_A.jpg").write_bytes(b"contenido de imagen")
    carpeta_manual = basura_ui / "MOD1_MAN"
    carpeta_manual.mkdir()
    from pypdf import PdfWriter
    escritor = PdfWriter()
    escritor.add_blank_page(width=72, height=72)
    escritor.add_blank_page(width=72, height=72)
    with open(carpeta_manual / "MOD1_UNIDO.pdf", "wb") as f:
        escritor.write(f)

    f1 = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")

    assert f1["imagen"]["tipo"] == "jpg"
    assert f1["imagen"]["tamano_bytes"] == len(b"contenido de imagen")
    assert f1["imagen"]["regla_seleccion"] == "MODELO_A.*"
    assert f1["manual"]["tipo"] == "pdf"
    assert f1["manual"]["cantidad_paginas"] == 2
    assert f1["manual"]["regla_seleccion"] == "MODELO_UNIDO.pdf"
    assert f1["texto_tecnico"]["encontrado"] is True
    assert f1["texto_tecnico"]["archivo_origen"] == specs_path.name
    assert f1["texto_tecnico"]["cantidad_lineas"] == 1
    assert f1["texto_tecnico"]["modelo_usado"] == "MOD1"
    assert f1["descripcion_fuente"] == {
        "encontrada": True, "origen": "ZK_ORDENAMIENTO.xlsx", "campo": "TOTAL_ZK.NOMBRE", "valor": "Descripcion uno",
    }
    assert f1["medida_fuente"] == {"archivo_origen": specs_path.name, "columna": "C", "valor": "10x10x10 cm"}
    assert f1["peso_fuente"] == {"archivo_origen": specs_path.name, "columna": "D", "valor": "1,5 kg"}
    # Nunca una ruta absoluta -- solo el nombre del archivo.
    assert str(s.TOGROUP_PIPELINE_DIR) not in json.dumps(f1)


def test_contar_paginas_pdf_corrupto_no_bloquea(tmp_path):
    ruta = tmp_path / "corrupto.pdf"
    ruta.write_bytes(b"esto no es un PDF valido")
    assert pipeline._contar_paginas_pdf_best_effort(ruta) is None


def test_preparar_fuentes_bloquea_por_imagen_conflictiva(tmp_path, settings):
    """Corrección 3/4: una fuente con múltiples coincidencias nunca se elige
    arbitrariamente -- el item queda ERROR_REQUIERE_REVISION, no
    ESPERANDO_COPILOT disponible para enviar."""
    zk_rows = [["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion propia de MOD1", "10x10x10 cm", "1.5 kg")])
    carpeta = basura_ui / "MOD1_ALLI"
    carpeta.mkdir()
    (carpeta / "MOD1_A.jpg").write_bytes(b"img1")
    (carpeta / "MOD1_A.png").write_bytes(b"img2")  # dos imágenes MODELO_A -> conflicto

    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])

    pipeline.preparar_fuentes_y_prompt(s, "b1", "MOD1")

    with history_db.session(s.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, "b1", "MOD1")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert item["prompt_preparado"] == 1  # las fuentes SÍ se pudieron construir, solo quedan bloqueadas
    assert "múltiples coincidencias" in item["observacion_resolucion"]


def test_construir_prompt_determinista_misma_entrada_mismo_resultado(tmp_path, settings):
    zk_rows = [["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion A", "10x10x10 cm", "1.5 kg")])

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    prompt_1 = pipeline.construir_prompt_determinista(s, fuentes)
    prompt_2 = pipeline.construir_prompt_determinista(s, fuentes)

    assert prompt_1 == prompt_2
    assert "MOD1" in prompt_1
    assert "Especificacion A" in prompt_1
    # Medida/peso NUNCA entran al contenido generado del prompt.
    assert "10x10x10" not in prompt_1
    assert "1,5 kg" not in prompt_1


def test_observaciones_de_calidad_solo_se_agregan_al_prompt_desde_v3(tmp_path, settings):
    """Fase 5 (2026-09-22, mesa de revisión de calidad del packing).
    `construir_fuentes` las guarda separadas de "especificaciones" (no sabe
    la versión del prompt) -- `construir_prompt_determinista` las agrega en
    TODAS las versiones MENOS v1/v2 (esas dos plantillas quedan intactas a
    propósito; v3 y "custom", la que manda la cola real, sí las reciben)."""
    import io

    from PIL import Image

    from app.services import foto_fuentes_service

    zk_rows = [["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    s = s.model_copy(update={"BIGDATA_DIR": tmp_path / "BIGDATA"})
    zk_consulta_service.invalidate_cache()

    buf = io.BytesIO()
    Image.new("RGB", (300, 200), "red").save(buf, "JPEG")
    foto_fuentes_service.agregar(s, "PACKING", "MOD1", "ALLI", buf.getvalue(), prefijo="2026", numero=1)
    foto_fuentes_service.guardar_observaciones(
        s, "PACKING", "MOD1", chips=["Cambio de descripción (BIDATA)"], texto="Es de 20V, no 18V",
        usuario="QC", prefijo="2026", numero=1,
    )

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    assert fuentes["observaciones_calidad"] == [
        "Observaciones de calidad al recibir: Cambio de descripción (BIDATA); Es de 20V, no 18V"
    ]
    # Nunca mezcladas en "especificaciones" -- esta función no sabe la versión.
    assert not any("Observaciones de calidad" in e for e in fuentes["especificaciones"])

    assert "Observaciones de calidad al recibir" not in pipeline.construir_prompt_determinista(s, fuentes, version="v1")
    assert "Observaciones de calidad al recibir" not in pipeline.construir_prompt_determinista(s, fuentes, version="v2")
    assert "Observaciones de calidad al recibir" in pipeline.construir_prompt_determinista(s, fuentes, version="v3")
    assert "Observaciones de calidad al recibir" in pipeline.construir_prompt_determinista(s, fuentes, version="custom")


def test_portal_primero_y_bigdata_solo_si_el_portal_no_lo_tiene(tmp_path, settings):
    """2026-10-27: primero BASURA_UI (portal), después BIGDATA. Con imagen y
    manual en el portal, el primer prompt sale con esos aunque haya captura del
    equipo; sin imagen en el portal, la de BIGDATA."""
    import io

    from PIL import Image

    from app.services import foto_fuentes_service

    zk_rows = [["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, _specs = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    s = s.model_copy(update={"BIGDATA_DIR": tmp_path / "BIGDATA"})
    zk_consulta_service.invalidate_cache()
    (basura_ui / "MOD1_ALLI").mkdir()
    (basura_ui / "MOD1_ALLI" / "MOD1_A.jpg").write_bytes(b"img portal")
    (basura_ui / "MOD1_MAN").mkdir()
    (basura_ui / "MOD1_MAN" / "MOD1_UNIDO.pdf").write_bytes(b"%PDF-1.4 manual portal")
    buf = io.BytesIO()
    Image.new("RGB", (300, 200), "red").save(buf, "JPEG")
    foto_fuentes_service.agregar(s, "PACKING", "MOD1", "ALLI", buf.getvalue(), prefijo="2026", numero=88)

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")

    assert (fuentes["imagen"]["origen"], fuentes["imagen"]["nombre_archivo"]) == ("BASURA_UI", "MOD1_A.jpg")
    assert (fuentes["manual"]["origen"], fuentes["manual"]["nombre_archivo"]) == ("BASURA_UI", "MOD1_UNIDO.pdf")
    assert (fuentes["espec"]["origen"], fuentes["espec"]["encontrada"]) == ("BASURA_UI", False)
    assert (basura_ui / fuentes["manual"]["ruta_relativa"]).is_file()

    (basura_ui / "MOD1_ALLI" / "MOD1_A.jpg").unlink()
    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")

    assert (fuentes["imagen"]["origen"], fuentes["imagen"]["nombre_archivo"]) == ("BIGDATA", "MOD1_ALLI.pdf")
    assert (s.BIGDATA_DIR / fuentes["imagen"]["ruta_relativa"]).is_file()


def test_abrir_ubicacion_fuentes_selecciona_el_archivo_en_el_explorador(tmp_path, settings, monkeypatch):
    s, basura_ui, _specs = _settings_con_fuentes(tmp_path, settings, zk_rows=[])
    (basura_ui / "MOD1_MAN").mkdir()
    (basura_ui / "MOD1_MAN" / "MOD1_UNIDO.pdf").write_bytes(b"%PDF-1.4")
    fuentes = {
        "imagen": {"encontrada": True, "origen": "BASURA_UI", "ruta_relativa": "../fuera.jpg"},
        "manual": {"encontrada": True, "origen": "BASURA_UI", "ruta_relativa": "MOD1_MAN/MOD1_UNIDO.pdf"},
    }
    monkeypatch.setattr(pipeline, "obtener_fuentes", lambda *_: {"fuentes": fuentes})
    llamadas = []
    monkeypatch.setattr(pipeline.subprocess, "Popen", llamadas.append)

    assert pipeline.abrir_ubicacion_fuentes(s, "b1", "MOD1") == {"tipo": "manual"}
    assert llamadas == [["explorer", f"/select,{basura_ui / 'MOD1_MAN' / 'MOD1_UNIDO.pdf'}"]]

    fuentes["manual"]["encontrada"] = False
    with pytest.raises(pipeline.TogroupFuentesNoDisponiblesError):
        pipeline.abrir_ubicacion_fuentes(s, "b1", "MOD1")


def test_construir_fuentes_manual_faltante(tmp_path, settings):
    zk_rows = [["MOD1", "SKU1", "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion A", "", "")])
    # Ni siquiera se crea la carpeta MOD1_MAN -- caso real observado (TAC0501).

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")

    assert fuentes["manual"]["encontrada"] is False
    assert fuentes["manual"]["observacion"] == "Carpeta de manual no encontrada"
    assert any("Manual" in o for o in fuentes["observaciones"])


def test_construir_fuentes_imagen_faltante(tmp_path, settings):
    zk_rows = [["MOD1", "SKU1", "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion A", "", "")])
    (basura_ui / "MOD1_ALLI").mkdir()  # carpeta existe pero sin MOD1_A.*

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")

    assert fuentes["imagen"]["encontrada"] is False
    assert fuentes["imagen"]["observacion"] == "Imagen exacta MODELO_A no encontrada"


def test_construir_fuentes_sku_ingresado_distinto_del_modelo(tmp_path, settings):
    zk_rows = [["MOD1", "SKU1", "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion A", "", "")])

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="SKU1")
    assert fuentes["sku_ingresado"] == "SKU1"

    # Ingresado por Modelo (no por SKU): el SKU debe salir igual, resuelto
    # desde TOTAL_ZK -- no debe quedar vacío solo porque el usuario no lo
    # tipeó (causa raíz del SKU ausente en la tabla de Fichas TOGroup).
    fuentes_directo = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    assert fuentes_directo["sku_ingresado"] == "SKU1"


@pytest.mark.parametrize("valor_celda_sku", ["", None], ids=["vacio", "nulo"])
def test_construir_fuentes_sin_sku_en_zk_no_inventa_valor(tmp_path, settings, valor_celda_sku):
    """SKU vacío ("") y SKU nulo (None) en TOTAL_ZK.SKU son indistinguibles
    tras `_cell_to_text` (zk_consulta_service.py) -- ambos colapsan a
    `sku_ingresado=None`. Nunca se inventa un valor en ninguno de los dos
    casos."""
    zk_rows = [["MOD1", valor_celda_sku, "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion A", "", "")])

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    assert fuentes["sku_ingresado"] is None


# --------------------------------------------------------------------------
# Cierre 2026-09-07: SKU de extremo a extremo (ZK -> resolver_codigo ->
# construir_fuentes -> togroup_batch_items.fuentes_json -> get_estado, el
# mismo servicio que alimenta el GET que consume la tabla) + duplicados +
# fuentes reutilizadas + contrato Pydantic. Todo sobre bases/ZK sintéticos en
# tmp_path -- nunca produccion. Ver tambien test_togroup_pipeline_api.py
# (contrato API completo) y TogroupPipelinePage.test.tsx (render).
# --------------------------------------------------------------------------

def _batch_de_un_item(settings, batch_id, codigo, modelo, fuentes, *, prompt_version="custom"):
    """Crea un lote de UN item con `fuentes_json` ya preparado -- mismo shape
    que deja `preparar_fuentes_y_prompt` real, sin pasar por scraping ni
    Copilot."""
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, batch_id, [{
            "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, fuentes_json=json.dumps(fuentes, ensure_ascii=False),
            prompt_version=prompt_version, prompt_preparado=1, actualizado_at=ahora,
        )


def test_flujo_completo_sku_desde_zk_hasta_get_estado(tmp_path, settings):
    """TG10911576 -> SKU 24679 (caso real confirmado contra ZK_ORDENAMIENTO.xlsx
    productivo, solo lectura, 2026-09-07), extremo a extremo. `prompt_version=
    "v1"` a propósito: prueba también que un item HISTÓRICO (plantilla vieja)
    sigue mostrando su SKU sin cambios -- `_sku_y_descripcion_de_fuentes` lee
    únicamente `fuentes_json`, nunca `prompt_version`."""
    zk_rows = [[
        "TG10911576", "24679", "AMOLADORA ANGULAR 4.5\" 115MM M14 960W INDUSTRIAL",
        "M", "F", "S", "MAQUINARIA", "01", "VIGENTE",
    ]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("TG10911576", "Especificacion A", "", "")])

    cache = zk_consulta_service.get_consulta_cache(s)
    modelo, estado_resolucion, obs = pipeline.resolver_codigo(cache, "TG10911576")
    assert (modelo, estado_resolucion, obs) == ("TG10911576", "PENDIENTE", None)

    fuentes = pipeline.construir_fuentes(s, modelo=modelo, codigo_ingresado="TG10911576")
    assert fuentes["sku_ingresado"] == "24679"

    _batch_de_un_item(s, "b-e2e-sku", "TG10911576", "TG10911576", fuentes, prompt_version="v1")

    # Mismo servicio que expone GET /batches/{batch_id} (routes/togroup_pipeline.py:estado).
    estado_lote = pipeline.get_estado(s, "b-e2e-sku")
    item = estado_lote["items"][0]
    assert item["sku_ingresado"] == "24679"
    assert item["modelo_resuelto"] == "TG10911576"
    assert item["prompt_version"] == "v1"  # historico: sigue legible, sin perder el SKU.

    # Contrato: el dict que sirve el GET valida sin drift contra el modelo
    # Pydantic real (mismo nombre de campo, ni "sku" ni "SKU" ni "codigo_sku").
    from app.models.togroup_pipeline import TogroupBatchItemVista
    validado = TogroupBatchItemVista.model_validate(item)
    assert validado.sku_ingresado == "24679"


def test_modelo_duplicado_dos_skus_no_autoselecciona_y_no_se_cruzan(tmp_path, settings):
    """BK-GS800Y-SP-001 con dos filas físicas (SKU 28085 y 28040 -- mismos
    códigos que documenta CLAUDE.md para esta identidad). Buscar por el
    MODELO solo es ambiguo y NO autoselecciona ninguna fila (mismo criterio
    que `add_from_zk_service`). Buscar por cada SKU sí resuelve la fila
    EXACTA, y cada una conserva su propio SKU -- nunca el de la otra."""
    zk_rows = [
        ["BK-GS800Y-SP-001", "28085", "Desc A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["BK-GS800Y-SP-001", "28040", "Desc B", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
    ]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("BK-GS800Y-SP-001", "Especificacion A", "", "")])
    cache = zk_consulta_service.get_consulta_cache(s)

    modelo, estado_resolucion, obs = pipeline.resolver_codigo(cache, "BK-GS800Y-SP-001")
    assert modelo is None
    assert estado_resolucion == "NO_ENCONTRADO"
    assert "ambiguo" in obs

    modelo_1, estado_1, _ = pipeline.resolver_codigo(cache, "28085")
    assert (modelo_1, estado_1) == ("BK-GS800Y-SP-001", "PENDIENTE")
    fuentes_1 = pipeline.construir_fuentes(s, modelo=modelo_1, codigo_ingresado="28085")
    assert fuentes_1["sku_ingresado"] == "28085"

    modelo_2, estado_2, _ = pipeline.resolver_codigo(cache, "28040")
    assert (modelo_2, estado_2) == ("BK-GS800Y-SP-001", "PENDIENTE")
    fuentes_2 = pipeline.construir_fuentes(s, modelo=modelo_2, codigo_ingresado="28040")
    assert fuentes_2["sku_ingresado"] == "28040"

    # Dos filas/items reales con el mismo modelo_resuelto, SKU distinto cada
    # una -- ninguna se pisa ni se "hereda" de la otra en get_estado.
    _batch_de_un_item(s, "b-dup-1", "28085", modelo_1, fuentes_1)
    _batch_de_un_item(s, "b-dup-2", "28040", modelo_2, fuentes_2)
    item_1 = pipeline.get_estado(s, "b-dup-1")["items"][0]
    item_2 = pipeline.get_estado(s, "b-dup-2")["items"][0]
    assert item_1["modelo_resuelto"] == item_2["modelo_resuelto"] == "BK-GS800Y-SP-001"
    assert item_1["sku_ingresado"] == "28085"
    assert item_2["sku_ingresado"] == "28040"


def test_reutilizar_fuentes_conserva_sku(tmp_path, settings):
    """`reutilizar_fuentes` copia `fuentes_json` verbatim (nunca recalcula):
    el SKU del item nuevo debe ser EXACTAMENTE el del item de origen."""
    zk_rows = [["TG10911576", "24679", "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("TG10911576", "Especificacion A", "", "")])
    fuentes = pipeline.construir_fuentes(s, modelo="TG10911576", codigo_ingresado="TG10911576")
    assert fuentes["sku_ingresado"] == "24679"
    _batch_de_un_item(s, "origen-reutilizar", "TG10911576", "TG10911576", fuentes)

    nuevo_batch_id = pipeline.reutilizar_fuentes(
        s, usuario="qa", batch_id_origen="origen-reutilizar", codigo_origen="TG10911576",
    )

    item_nuevo = pipeline.get_estado(s, nuevo_batch_id)["items"][0]
    assert item_nuevo["sku_ingresado"] == "24679"


def test_reutilizar_fuentes_lote_omite_codigo_repetido_en_la_misma_seleccion(tmp_path, settings):
    """Dos orígenes DISTINTOS (lotes distintos) que comparten el mismo
    `codigo_ingresado` -- el segundo no puede coexistir con el primero en el
    lote nuevo (misma clave), así que queda en `omitidos` en vez de romper
    la creación del lote entero."""
    zk_rows = [["TG10911576", "24679", "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("TG10911576", "Especificacion A", "", "")])
    fuentes = pipeline.construir_fuentes(s, modelo="TG10911576", codigo_ingresado="TG10911576")
    _batch_de_un_item(s, "origen-a", "TG10911576", "TG10911576", fuentes)
    _batch_de_un_item(s, "origen-b", "TG10911576", "TG10911576", fuentes)

    resultado = pipeline.reutilizar_fuentes_lote(
        s, usuario="qa",
        origenes=[("origen-a", "TG10911576"), ("origen-b", "TG10911576")],
    )

    assert len(resultado["omitidos"]) == 1
    assert resultado["omitidos"][0]["codigo_ingresado"] == "TG10911576"
    items = pipeline.get_estado(s, resultado["batch_id"])["items"]
    assert len(items) == 1


def test_reutilizar_fuentes_lote_estricto_propaga_el_primer_fallo(tmp_path, settings):
    """`reutilizar_fuentes` (singular) sigue con el mismo contrato de
    siempre -- 404/422 propagado, no un `omitidos` silencioso."""
    from app.core.exceptions import TogroupBatchNotFoundError

    s, _basura_ui, _specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=[])
    with pytest.raises(TogroupBatchNotFoundError):
        pipeline.reutilizar_fuentes(s, usuario="qa", batch_id_origen="no-existe", codigo_origen="TG10911576")


def test_encontrar_imagen_protege_contra_path_traversal(tmp_path):
    base_dir = tmp_path / "BASURA_UI"
    base_dir.mkdir()
    afuera = tmp_path / "secreto.txt"
    afuera.write_text("no debe leerse", encoding="utf-8")

    ruta, obs = pipeline._encontrar_imagen(base_dir, "../secreto")
    assert ruta is None
    assert "no permitidos" in obs

    ruta2, obs2 = pipeline._encontrar_manual(base_dir, "..\\..\\windows")
    assert ruta2 is None
    assert "no permitidos" in obs2


def test_template_v1_trata_sufijo_xy_como_familia_variable():
    assert "xy" in pipeline.togroup_prompt_templates.TEMPLATE_V1
    assert "familia" in pipeline.togroup_prompt_templates.TEMPLATE_V1.lower()


# --------------------------------------------------------------------------
# Fase 2A: heartbeat independiente de stdout.
# --------------------------------------------------------------------------

def test_tick_heartbeat_actualiza_periodicamente(settings, tmp_path):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="hb1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="SCRAPEANDO", paso_actual="x", error=None,
            instance_token=pipeline.INSTANCE_TOKEN, backend_pid=1, heartbeat_at=ahora, actualizado_at=ahora,
        )

    detener = threading.Event()
    hilo = threading.Thread(target=pipeline._tick_heartbeat, args=(s, "hb1", detener, 0.03))
    hilo.start()
    time.sleep(0.15)
    detener.set()
    hilo.join(timeout=2)

    with history_db.session(s.META_DB_PATH) as conn:
        batch = history_db.get_togroup_batch(conn, "hb1")
    assert batch["heartbeat_at"] > ahora


def test_ejecutar_lote_no_se_marca_huerfano_con_subprocess_silencioso(settings, tmp_path, monkeypatch):
    """Requisito explícito: un subprocess real puede quedarse callado más
    tiempo que un intervalo de heartbeat sin estar colgado de verdad (una
    espera de Selenium, una descarga larga). El ticker independiente debe
    mantener `heartbeat_at` fresco IGUAL, así que `recuperar_lotes_huerfanos`
    no debe tocar el lote mientras el worker sigue vivo."""
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(
        json.dumps({"paths": {"excel_input": str(tmp_path / "modelos.xlsx")}}), encoding="utf-8",
    )
    s = settings.model_copy(update={
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "TOGROUP_PIPELINE_DIR": pipeline_dir,
        "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
        "LOG_DIR": tmp_path / "logs",
        "TOGROUP_SPECS_LINEAS_XLSX": None,
        "TOGROUP_HEARTBEAT_STALE_SECONDS": 0.2,
    })
    monkeypatch.setattr(pipeline, "HEARTBEAT_TICK_SECONDS", 0.03)

    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="silencioso", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="RESOLVIENDO", paso_actual=None, error=None,
            instance_token=pipeline.INSTANCE_TOKEN, backend_pid=os.getpid(), heartbeat_at=ahora,
            actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "silencioso", [{
            "codigo_ingresado": "241208", "modelo_resuelto": "241208",
            "estado": "PENDIENTE", "observacion_resolucion": None, "actualizado_at": ahora,
        }])

    class _FakeStdoutSilencioso:
        def __init__(self):
            self._llamadas = 0

        def readline(self):
            self._llamadas += 1
            if self._llamadas == 1:
                # Silencio más largo que varios ticks de heartbeat Y que el
                # umbral de huérfano de esta prueba -- sin el ticker
                # independiente, esto se leería como colgado.
                time.sleep(0.4)
                return "STAGE scraper\n"
            return ""

    class _FakeProceso:
        stdout = _FakeStdoutSilencioso()
        pid = 9999

        def wait(self):
            return 0

    hilo_lote = threading.Thread(target=pipeline._ejecutar_lote, args=(s, "silencioso"))
    with patch.object(pipeline, "_start_bot_process", return_value=_FakeProceso()):
        hilo_lote.start()
        time.sleep(0.2)  # a mitad del silencio: varios ticks ya deberían haber pasado

        recuperados = pipeline.recuperar_lotes_huerfanos(s)
        assert recuperados == [], "no debe recuperarse un lote vivo solo porque el subprocess está callado"
        with history_db.session(s.META_DB_PATH) as conn:
            batch_a_mitad = history_db.get_togroup_batch(conn, "silencioso")
        assert batch_a_mitad["estado"] == "SCRAPEANDO"

        hilo_lote.join(timeout=5)

    with history_db.session(s.META_DB_PATH) as conn:
        batch_final = history_db.get_togroup_batch(conn, "silencioso")
    assert batch_final["estado"] != "INTERRUMPIDO"


# --------------------------------------------------------------------------
# Reprocesamiento manual de una respuesta ya guardada (fase 2B.1). Fixtures
# SINTÉTICAS -- nunca se toca la fila real de TAC0501 en estas pruebas.
# --------------------------------------------------------------------------

def _preparar_item_en_error(settings, batch_id, codigo, modelo, respuesta_cruda):
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, batch_id, [{
            "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, estado="ERROR", copilot_intentos=1,
            respuesta_cruda_copilot=respuesta_cruda,
            copilot_error="Texto extra antes de la primera etiqueta reconocida.",
            copilot_respondido_en=ahora, actualizado_at=ahora,
        )


_RESPUESTA_CONTAMINADA = (
    "Razonamiento completado en 1 paso\n"
    "ESPECIFICACIONES:Tipo;Taladro;Voltaje;220V\n"
    "APLICACION:Uso general.\n"
    "RECOMENDACION:Usar con cuidado.\n"
    "OBSERVACION:Ninguna.\n"
    "ACCESORIOS:No incluye accesorios adicionales\n"
    "EMPAQUE:No especificado"
)


def test_reprocesar_respuesta_guardada_es_solo_vista_previa(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _preparar_item_en_error(s, "b1", "SINT001", "SINT001", _RESPUESTA_CONTAMINADA)

    preview = pipeline.reprocesar_respuesta_guardada(s, "b1", "SINT001")

    assert preview["resultado_tipo"] == "FICHA"
    assert preview["normalizacion_aplicada"] is True
    assert preview["ficha"]["especificaciones"] == "Tipo;Taladro;Voltaje;220V"
    # Nunca persiste -- el item sigue exactamente en ERROR con copilot_intentos=1.
    item = pipeline.get_estado(s, "b1")["items"][0]
    assert item["estado"] == "ERROR"
    assert item["copilot_intentos"] == 1


def test_reprocesar_sin_respuesta_cruda_falla(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "SINT002", "modelo_resuelto": "SINT002", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
    with pytest.raises(pipeline.TogroupReprocesoInvalidoError):
        pipeline.reprocesar_respuesta_guardada(s, "b1", "SINT002")


def test_confirmar_reprocesamiento_persiste_y_registra_auditoria(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _preparar_item_en_error(s, "b1", "SINT003", "SINT003", _RESPUESTA_CONTAMINADA)

    resultado = pipeline.confirmar_reprocesamiento(s, "b1", "SINT003", usuario="qa-admin")

    assert resultado["resultado_tipo"] == "FICHA"
    item = pipeline.get_estado(s, "b1")["items"][0]
    assert item["estado"] == "LISTO"
    assert item["especificaciones"] == "Tipo;Taladro;Voltaje;220V"
    assert item["copilot_intentos"] == 1  # nunca se incrementa por reprocesar
    assert item["normalizacion_reasoning_aplicada"] is True
    with history_db.session(s.META_DB_PATH) as conn:
        log = history_db.list_togroup_reprocess_log(conn, "b1", "SINT003")
    assert len(log) == 1
    assert log[0]["usuario"] == "qa-admin"
    assert log[0]["resultado_tipo"] == "CONFIRMADO"
    # T10 del plan de conexión de pantallas: único item del lote, llegó a
    # LISTO -> ya no queda ningún item activo -> avisa "lote listo".
    with history_db.session(s.META_DB_PATH) as conn:
        notis = conn.execute(
            "SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'"
        ).fetchall()
    assert len(notis) == 1
    assert notis[0]["referencia"] == "b1:lote-listo"
    assert notis[0]["mensaje"] == "Lote TOGroup listo: 1 ficha(s) para revisar"
    assert notis[0]["enlace"] == "/administracion/fichas-togroup?batch=b1"


def test_confirmar_reprocesamiento_de_respuesta_invalida_conserva_error(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _preparar_item_en_error(s, "b1", "SINT004", "SINT004", "texto sin ninguna etiqueta reconocida")

    resultado = pipeline.confirmar_reprocesamiento(s, "b1", "SINT004", usuario="qa-admin")

    assert resultado["resultado_tipo"] == "INVALIDA"
    item = pipeline.get_estado(s, "b1")["items"][0]
    assert item["estado"] == "ERROR"  # nunca se inventa una ficha


# --------------------------------------------------------------------------
# T10 del plan de conexión de pantallas (backend): aviso "lote TOGroup
# listo". `avisar_si_lote_listo` se prueba directo (sin pasar por Selenium
# ni por el coordinador) para poder controlar con precisión qué estados
# quedan "activos" en el lote.
# --------------------------------------------------------------------------

def _crear_lote_con_items(db_path, batch_id, items, *, estado_lote="ESPERANDO_COPILOT"):
    """`items`: lista de (codigo, estado). Crea el lote y sus items
    directamente en la base, sin pasar por scraping ni Copilot real."""
    ahora = datetime.now().isoformat()
    with history_db.session(db_path) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado=estado_lote, paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, batch_id, [
            {"codigo_ingresado": codigo, "modelo_resuelto": codigo, "estado": estado,
             "observacion_resolucion": None, "actualizado_at": ahora}
            for codigo, estado in items
        ])


def _notis_lote_listo(db_path):
    with history_db.session(db_path) as conn:
        return conn.execute("SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'").fetchall()


def test_avisar_si_lote_listo_notifica_cuando_no_queda_ningun_item_activo(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _crear_lote_con_items(s.META_DB_PATH, "b1", [("A", "LISTO"), ("B", "ERROR")])

    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "b1")

    notis = _notis_lote_listo(s.META_DB_PATH)
    assert len(notis) == 1
    assert notis[0]["referencia"] == "b1:lote-listo"
    # Cuenta solo LISTO (1), no el que terminó en ERROR.
    assert notis[0]["mensaje"] == "Lote TOGroup listo: 1 ficha(s) para revisar"
    assert notis[0]["enlace"] == "/administracion/fichas-togroup?batch=b1"


@pytest.mark.parametrize("estado_activo", [
    "ESPERANDO_COPILOT", "ENVIANDO_COPILOT", "PROCESANDO_COPILOT",
    "ESPERANDO_AUDITORIA", "LISTA_PARA_REANUDAR",
])
def test_avisar_si_lote_listo_no_notifica_si_queda_un_item_activo(tmp_path, settings, estado_activo):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _crear_lote_con_items(s.META_DB_PATH, "b1", [("A", "LISTO"), ("B", estado_activo)])

    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "b1")

    assert _notis_lote_listo(s.META_DB_PATH) == []


def test_avisar_si_lote_listo_notifica_aunque_no_haya_ningun_listo(tmp_path, settings):
    """Fase 2026-09-15: un lote que termina 100% en ERROR_REQUIERE_REVISION
    (nunca llega a LISTO) antes no avisaba nada -- ver hallazgo de la
    auditoría de conexión de pantallas. El mensaje no puede decir "0 fichas
    para revisar" (confuso): usa la redacción de "terminado" en su lugar."""
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _crear_lote_con_items(s.META_DB_PATH, "b1", [("A", "ERROR_REQUIERE_REVISION"), ("B", "ERROR_REQUIERE_REVISION")])

    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "b1")

    notis = _notis_lote_listo(s.META_DB_PATH)
    assert len(notis) == 1
    assert notis[0]["mensaje"] == "Lote TOGroup terminado: 2 ficha(s) requieren revisión"
    assert notis[0]["enlace"] == "/administracion/fichas-togroup?batch=b1"


def test_avisar_si_lote_listo_no_notifica_mientras_el_lote_sigue_scrapeando(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    # Caso borde: un item ya en LISTO (p. ej. reenviado a mano) mientras el
    # LOTE en sí sigue en una etapa activa -- no debería poder pasar en la
    # práctica, pero si pasara, el lote-level check tiene que ganar igual.
    _crear_lote_con_items(s.META_DB_PATH, "b1", [("A", "LISTO")], estado_lote="SCRAPEANDO")

    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "b1")

    assert _notis_lote_listo(s.META_DB_PATH) == []


def test_avisar_si_lote_listo_no_duplica_entre_dos_workers(tmp_path, settings):
    """El bridge corre N workers en paralelo (commit 3233d9f): dos pueden
    terminar el último item activo casi al mismo tiempo, cada uno con su
    propia conexión -- como haría cada worker real. La segunda llamada debe
    ver ya la notificación de la primera (misma referencia) y no reenviar."""
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    _crear_lote_con_items(s.META_DB_PATH, "b1", [("A", "LISTO")])

    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "b1")
    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "b1")

    assert len(_notis_lote_listo(s.META_DB_PATH)) == 1


def test_avisar_si_lote_listo_lote_inexistente_no_falla(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    with history_db.session(s.META_DB_PATH) as conn:
        pipeline.avisar_si_lote_listo(s, conn, "no-existe")
    assert _notis_lote_listo(s.META_DB_PATH) == []


# --------------------------------------------------------------------------
# Fase 2026-09-03: plantilla de prompt editable desde la interfaz
# (version="custom"). Nunca sobrescribe TEMPLATE_V1/V2/V3.
# --------------------------------------------------------------------------

def test_plantilla_personalizada_arranca_de_v3_se_guarda_y_se_usa_con_version_custom(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})

    inicial = pipeline.obtener_plantilla_personalizada(s)
    assert inicial["personalizada"] is False
    assert inicial["texto"] == togroup_prompt_templates.TEMPLATE_V3

    editada = inicial["texto"].replace("Te encargas de generar", "Vos generás")
    guardada = pipeline.guardar_plantilla_personalizada(s, texto=editada, usuario="qa-admin")
    assert guardada["personalizada"] is True
    assert guardada["actualizado_por"] == "qa-admin"
    assert guardada["texto"] == editada

    # Se relee igual (no un valor en memoria).
    assert pipeline.obtener_plantilla_personalizada(s)["texto"] == editada

    fuentes = {
        "modelo": "ABC123", "descripcion": "Taladro percutor",
        "especificaciones": ["Voltaje;220V"],
        "manual": {"encontrada": False}, "imagen": {"encontrada": False},
    }
    prompt = pipeline.construir_prompt_determinista(s, fuentes, version="custom")
    assert "Vos generás" in prompt
    assert "ABC123" in prompt

    # TEMPLATE_V3 sigue intacta -- nunca se sobrescribe.
    assert togroup_prompt_templates.TEMPLATE_V3 != editada


def test_un_repuesto_sp_usa_su_propia_plantilla_con_version_custom(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    inicial = pipeline.obtener_plantilla_personalizada(s, repuestos=True)
    assert inicial["personalizada"] is False
    assert inicial["texto"] == togroup_prompt_templates.TEMPLATE_REPUESTOS

    editada = inicial["texto"].replace("UN REPUESTO", "UN REPUESTO EDITADO")
    pipeline.guardar_plantilla_personalizada(s, texto=editada, usuario="qa-admin", repuestos=True)
    # La general no se toca.
    assert pipeline.obtener_plantilla_personalizada(s)["texto"] == togroup_prompt_templates.TEMPLATE_V3

    def fuentes(modelo):
        return {"modelo": modelo, "descripcion": "ESTATOR P/CORTADORA TWLC1256",
                "especificaciones": ["Número de parte: AA048S00050"],
                "manual": {"encontrada": False}, "imagen": {"encontrada": True}}

    prompt_sp = pipeline.construir_prompt_determinista(s, fuentes("TWLC1256-SP-55"), version="custom")
    assert "UN REPUESTO EDITADO" in prompt_sp
    assert "Número de parte: AA048S00050" in prompt_sp
    prompt_normal = pipeline.construir_prompt_determinista(s, fuentes("TWLC1256"), version="custom")
    assert "UN REPUESTO" not in prompt_normal
    assert "Vos generás" not in togroup_prompt_templates.get_template("v3")


def test_guardar_plantilla_personalizada_rechaza_marcadores_faltantes(tmp_path, settings):
    s = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})

    with pytest.raises(TogroupPlantillaInvalidaError):
        pipeline.guardar_plantilla_personalizada(s, texto="plantilla sin ningún marcador", usuario="qa-admin")

    con_los_tres_originales_sin_manual_ni_imagen = (
        'Modelo: "modelo" Descripcion: "descripcion" Specs: "especificaciones"'
    )
    with pytest.raises(TogroupPlantillaInvalidaError):
        pipeline.guardar_plantilla_personalizada(
            s, texto=con_los_tres_originales_sin_manual_ni_imagen, usuario="qa-admin",
        )

    # No quedó nada guardado tras los dos rechazos.
    assert pipeline.obtener_plantilla_personalizada(s)["personalizada"] is False


def test_armar_lote_desde_packing_deja_listos_los_ya_scrapeados(tmp_path, settings, monkeypatch):
    """Packing con dos modelos NEW: MOD1 ya se scrapeó antes (cualquier lote), MOD2 nunca.
    Un solo lote nuevo con MOD1 preparado con la plantilla de la cola y apto para encolar;
    MOD2 queda en `omitidos`. Nunca se scrapea ni se envía nada."""
    from app.services import copilot_bridge_service as bridge
    from app.services import togroup_prompt_templates

    zk_rows = [
        ["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["MOD2", "SKU2", "Descripcion dos", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
    ]
    s, _basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion propia de MOD1", "10x10x10 cm", "1.5 kg")])
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda _s: (tmp_path, tmp_path))
    monkeypatch.setattr(pipeline, "modelos_packing_para_lote", lambda _s, _d, _p, _n: ["MOD1", "MOD2"])

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    _batch_de_un_item(s, "origen-viejo", "MOD1", "MOD1", fuentes, prompt_version="v1")
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "origen-viejo", "MOD1", medida="10x10x10 cm", peso="1,5 kg")

    resultado = pipeline.armar_lote_desde_packing(s, usuario="qa", prefijo="P2026", numero=91)

    assert resultado["total"] == 2 and resultado["listos"] == 1 and resultado["con_problemas"] == []
    assert [o["codigo_ingresado"] for o in resultado["omitidos"]] == ["MOD2"]
    estado = pipeline.get_estado(s, resultado["batch_id"])
    assert estado["modo"] == "packing" and estado["packing_numero"] == 91
    (item,) = estado["items"]
    assert item["codigo_ingresado"] == "MOD1" and item["medida"] == "10x10x10 cm"
    with history_db.session(s.META_DB_PATH) as conn:
        fila = history_db.get_togroup_batch_item(conn, resultado["batch_id"], "MOD1")
    assert fila["prompt_preparado"] == 1
    assert fila["prompt_version"] == togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA
    assert bridge.encolar_items(s, resultado["batch_id"], ["MOD1"])["MOD1"]["encolado"] is True


def test_armar_lote_desde_modelos_resuelve_sku_y_omite_lo_no_scrapeado(tmp_path, settings, monkeypatch):
    """Lista pegada: SKU1 -> MOD1 (scrapeado) queda listo; MOD2 sin scraping y un código
    que ZK no conoce van a `omitidos`. Nunca scrapea ni envía."""
    zk_rows = [
        ["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["MOD2", "SKU2", "Descripcion dos", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
    ]
    s, _basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion propia de MOD1", "10x10x10 cm", "1.5 kg")])
    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    _batch_de_un_item(s, "origen-viejo", "MOD1", "MOD1", fuentes, prompt_version="v1")
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "origen-viejo", "MOD1", medida="10x10x10 cm", peso="1,5 kg")

    resultado = pipeline.armar_lote_desde_modelos(s, usuario="qa", codigos=["SKU1", "MOD2", "NOEXISTE", "SKU1"])

    assert resultado["total"] == 3 and resultado["listos"] == 1
    assert sorted(o["codigo_ingresado"] for o in resultado["omitidos"]) == ["MOD2", "NOEXISTE"]
    estado = pipeline.get_estado(s, resultado["batch_id"])
    assert estado["modo"] == "modelos" and [it["codigo_ingresado"] for it in estado["items"]] == ["MOD1"]


def test_armar_lote_desde_packing_sin_ningun_scraping_previo_falla(tmp_path, settings, monkeypatch):
    s, _basura_ui, _specs = _settings_con_fuentes(tmp_path, settings, zk_rows=[])
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda _s: (tmp_path, tmp_path))
    monkeypatch.setattr(pipeline, "modelos_packing_para_lote", lambda _s, _d, _p, _n: ["MOD9"])
    with pytest.raises(pipeline.TogroupReprocesoInvalidoError):
        pipeline.armar_lote_desde_packing(s, usuario="qa", prefijo="P2026", numero=91)


def test_armar_lote_desde_packing_recupera_specs_del_ultimo_scrap_guardado(tmp_path, settings, monkeypatch):
    """El Excel de specs lo reescribe cada scrap: MOD3 (scrap anterior) ya no está ahí, pero sus specs
    sí están guardadas -> se heredan, SIN las notas automáticas viejas. MOD1 sí está en el Excel: manda
    el Excel. MOD4 no tiene specs en ningún lado -> `con_problemas` (el bridge no lo enviaría)."""
    from app.services import copilot_bridge_service as bridge

    zk_rows = [[m, "SKU", f"Descripcion {m}", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]
               for m in ("MOD1", "MOD3", "MOD4")]
    s, _basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Spec actual del Excel", "1x1x1 cm", "1 kg")])
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda _s: (tmp_path, tmp_path))
    monkeypatch.setattr(pipeline, "modelos_packing_para_lote", lambda _s, _d, _p, _n: ["MOD1", "MOD3", "MOD4"])

    for modelo, specs in (
        ("MOD1", ["Spec VIEJA de MOD1"]),
        ("MOD3", ["Spec guardada de MOD3", "Hay un PDF adjunto con fotos de la placa/etiqueta del producto (ESPEC): x"]),
        ("MOD4", []),
    ):
        fuentes = pipeline.construir_fuentes(s, modelo=modelo, codigo_ingresado=modelo)
        fuentes["especificaciones"] = specs
        _batch_de_un_item(s, f"viejo-{modelo}", modelo, modelo, fuentes, prompt_version="custom")
        with history_db.session(s.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(conn, f"viejo-{modelo}", modelo, medida="1x1x1 cm", peso="1 kg")

    resultado = pipeline.armar_lote_desde_packing(s, usuario="qa", prefijo="P2026", numero=91)

    def specs_de(modelo):
        return pipeline.obtener_fuentes(s, resultado["batch_id"], modelo)["fuentes"]["especificaciones"]

    assert specs_de("MOD1") == ["Spec actual del Excel"]
    assert specs_de("MOD3") == ["Spec guardada de MOD3"]
    # "Preparar todos" después de armar no las borra (packing 2026-91, 2026-10-16).
    pipeline.repreparar_con_version(s, resultado["batch_id"], "MOD3", version="custom")
    assert specs_de("MOD3") == ["Spec guardada de MOD3"]
    assert [p["codigo_ingresado"] for p in resultado["con_problemas"]] == ["MOD4"]
    assert resultado["listos"] == 2
    assert bridge.encolar_items(s, resultado["batch_id"], ["MOD3"])["MOD3"]["encolado"] is True


def test_crear_lote_packing_ya_scrapeado_reutiliza_fuentes_sin_scrapear(tmp_path, settings, monkeypatch):
    """Iniciar lote sobre un packing con todos sus modelos ya scrapeados NO lanza el scraper:
    arma el lote desde lo guardado. `forzar_scraping=True` sí scrapea."""
    zk_rows = [["MOD1", "SKU1", "Descripcion uno", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"]]
    s, _basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("MOD1", "Especificacion propia de MOD1", "10x10x10 cm", "1.5 kg")])
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda _s: (tmp_path, tmp_path))
    monkeypatch.setattr(pipeline, "modelos_packing_para_lote", lambda _s, _d, _p, _n: ["MOD1"])
    lanzados = []
    monkeypatch.setattr(pipeline, "_ejecutar_lote", lambda *_a, **_k: lanzados.append(1))

    fuentes = pipeline.construir_fuentes(s, modelo="MOD1", codigo_ingresado="MOD1")
    _batch_de_un_item(s, "origen-viejo", "MOD1", "MOD1", fuentes, prompt_version="v1")
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "origen-viejo", "MOD1", medida="10x10x10 cm", peso="1,5 kg")

    batch_id = pipeline.crear_lote(s, usuario="qa", modo="packing", packing_prefix="P2026", packing_numero=91)
    assert pipeline.get_estado(s, batch_id)["estado"] == "ESPERANDO_COPILOT"

    pipeline.crear_lote(s, usuario="qa", modo="packing", packing_prefix="P2026", packing_numero=91, forzar_scraping=True)
    # (el hilo real no corre: _ejecutar_lote está sustituido, solo se comprueba que se intentó scrapear)
    import time; time.sleep(0.2)
    assert lanzados == [1]


def test_crear_lote_separa_los_repuestos_sp_salvo_que_se_incluyan(tmp_path, settings, monkeypatch):
    """Apagado (lo normal): el -SP- no entra al lote, pero el bot igual lo recibe para
    bajarle la foto de AMS. Encendido: entra como cualquier modelo."""
    s, _basura_ui, _specs = _settings_con_fuentes(tmp_path, settings, zk_rows=[])
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda _s: (tmp_path, tmp_path))
    monkeypatch.setattr(pipeline, "modelos_packing_para_lote", lambda _s, _d, _p, _n: ["MOD1", "TWLC1256-SP-55"])
    lanzados = []
    monkeypatch.setattr(pipeline, "_ejecutar_lote", lambda _s, batch_id, solo_fotos: lanzados.append(solo_fotos))

    def modelos_del_lote(batch_id):
        return sorted(it["modelo_resuelto"] for it in pipeline.get_estado(s, batch_id)["items"])

    kwargs = dict(usuario="qa", modo="packing", packing_prefix="P2026", packing_numero=94, forzar_scraping=True)
    separado = pipeline.crear_lote(s, **kwargs)
    pipeline._marcar_batch(s, separado, estado="COMPLETADO")
    incluido = pipeline.crear_lote(s, **kwargs, incluir_repuestos=True)
    for _ in range(50):
        if len(lanzados) == 2:
            break
        time.sleep(0.05)

    assert modelos_del_lote(separado) == ["MOD1"]
    assert modelos_del_lote(incluido) == ["MOD1", "TWLC1256-SP-55"]
    assert lanzados == [["TWLC1256-SP-55"], []]


def test_crear_lote_con_codigos_repetidos_los_carga_una_sola_vez(tmp_path, settings, monkeypatch):
    """Regresión 2026-11-03: un código repetido daba error 500 (UNIQUE de togroup_batch_items)."""
    s, _basura_ui, _specs = _settings_con_fuentes(tmp_path, settings, zk_rows=[])
    monkeypatch.setattr(pipeline, "_requerir_pipeline_configurado", lambda _s: (tmp_path, tmp_path))
    monkeypatch.setattr(pipeline, "modelos_packing_para_lote", lambda _s, _d, _p, _n: ["MOD1", "MOD2", "MOD1", "mod2"])
    monkeypatch.setattr(pipeline, "_ejecutar_lote", lambda *_a, **_k: None)

    batch_id = pipeline.crear_lote(s, usuario="qa", modo="packing", packing_prefix="P2026", packing_numero=95,
                                   forzar_scraping=True)

    modelos = sorted(it["codigo_ingresado"].upper() for it in pipeline.get_estado(s, batch_id)["items"])
    assert modelos == ["MOD1", "MOD2"]


def test_lote_de_packing_toma_los_new_y_los_que_no_tienen_ficha(settings, monkeypatch):
    """2026-11-26: entra todo NEW (tenga ficha o no) y todo modelo sin ficha en BD_PRODUCTOS aunque
    el Excel no lo marque NEW. Uno con ficha y sin NEW no se scrapea."""
    from types import SimpleNamespace

    from app.services import excel_reader
    from app.utils.normalization import normalize_modelo

    pares = [("NUEVO_CON_FICHA", True), ("CON_FICHA", False), ("sin_ficha", False), ("NUEVO", True)]
    monkeypatch.setattr(pipeline, "resolver_modelos_packing_con_new", lambda _d, _p, _n, solo_new: pares)
    con_ficha = {normalize_modelo(m).normalized: i for i, m in enumerate(["NUEVO_CON_FICHA", "CON_FICHA"])}
    monkeypatch.setattr(excel_reader, "get_bd_productos_cache", lambda _s: SimpleNamespace(index_modelo=con_ficha))

    assert pipeline.modelos_packing_para_lote(settings, Path("."), "P2026", 122) == ["NUEVO_CON_FICHA", "sin_ficha", "NUEVO"]

    monkeypatch.setattr(pipeline, "resolver_modelos_packing_con_new", lambda _d, _p, _n, solo_new: [("CON_FICHA", False)])
    with pytest.raises(pipeline.TogroupPackingInvalidoError, match="sin ficha"):
        pipeline.modelos_packing_para_lote(settings, Path("."), "P2026", 122)


def test_repuesto_incluido_lleva_la_ficha_de_repuestos_total_como_especificaciones(tmp_path, settings, monkeypatch):
    zk_rows = [["TWLC1256-SP-55", "SKU55", "ESTATOR P/CORTADORA DE CERAMICA TWLC1256", "M", "F", "S",
                "REPUESTOS", "01", "VIGENTE"]]
    s, _basura_ui, specs_path = _settings_con_fuentes(tmp_path, settings, zk_rows=zk_rows)
    zk_consulta_service.invalidate_cache()
    _escribir_specs(specs_path, [("TWLC1256-SP-55", "", "", "")])
    fuentes = pipeline.construir_fuentes(s, modelo="TWLC1256-SP-55", codigo_ingresado="TWLC1256-SP-55")
    _batch_de_un_item(s, "lote-sp", "TWLC1256-SP-55", "TWLC1256-SP-55", fuentes)
    # Lo que deja el recolector real (AMS + togroup): Descripción vacía, la completa ZK.
    fila = "TWLC1256-SP-55\t\tAA048S00050\tpcs\t0.5\tYes\tTWLC1256;Cortadora De Cerámica\t"
    monkeypatch.setattr(pipeline.repuestos_total_recolector, "iniciar", lambda _s, _t: None)
    monkeypatch.setattr(pipeline.repuestos_total_recolector, "estado",
                        lambda: {"corriendo": False, "filas": [fila], "fallos": []})

    pipeline._preparar_repuestos(s, "lote-sp", ["TWLC1256-SP-55"])

    specs = pipeline.obtener_fuentes(s, "lote-sp", "TWLC1256-SP-55")["fuentes"]["especificaciones"]
    # Datos crudos, nunca los textos de la plantilla fija: la ficha la redacta Copilot.
    assert not any(l.startswith(("Aplicación:", "Recomendaciones:", "Observaciones:")) for l in specs)
    assert specs == [
        "Pieza: estator", "Equipo: cortadora de cerámica TWLC1256",
        "Compatibles en togroup: sin datos (compatible solo con el equipo propio)",
        "Modelo compatible: TWLC1256", "Número de parte: AA048S00050", "Fácil de dañar: Sí",
        "Unidad: pzas", "Peso: 500 g",
    ]
