"""Pruebas del candado interproceso real de Copilot (Fase 2C,
`app.core.copilot_process_lock`).

Los ítems 1-3 (exclusión real, liberación al soltar, liberación tras un
crash) usan PROCESOS SEPARADOS REALES vía `subprocess` -- un mock de dos
objetos en el mismo proceso no demuestra nada sobre un candado del sistema
operativo, que es justo lo que hay que probar. El resto son pruebas directas
del módulo, dentro de un solo proceso, para lo que no necesita dos procesos
(metadatos, timeout, liberación ante excepción).

Nunca usa Copilot real ni el perfil productivo: todos los `lock_path` son
archivos temporales de `tmp_path`.
"""
from __future__ import annotations

import gc
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import copilot_process_lock as lock_mod  # noqa: E402

_BACKEND_DIR = str(Path(__file__).resolve().parents[1])

_HOLDER_SCRIPT = textwrap.dedent(f"""
    import sys, time
    sys.path.insert(0, {_BACKEND_DIR!r})
    from pathlib import Path
    from app.core.copilot_process_lock import adquirir

    lock_path = Path(sys.argv[1])
    segundos = float(sys.argv[2])
    with adquirir(lock_path, proposito="holder_subproceso", timeout_seconds=2.0) as info:
        print(f"ADQUIRIDO {{info.pid}}", flush=True)
        time.sleep(segundos)
    print("LIBERADO", flush=True)
""")

_TRATADOR_SCRIPT = textwrap.dedent(f"""
    import sys
    sys.path.insert(0, {_BACKEND_DIR!r})
    from pathlib import Path
    from app.core.copilot_process_lock import adquirir, CopilotProcessLockOcupadoError

    lock_path = Path(sys.argv[1])
    timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
    try:
        with adquirir(lock_path, proposito="tratador_subproceso", timeout_seconds=timeout) as info:
            print(f"ADQUIRIDO {{info.pid}}", flush=True)
    except CopilotProcessLockOcupadoError:
        print("OCUPADO", flush=True)
""")


def _escribir_scripts(tmp_path: Path) -> tuple[Path, Path]:
    holder = tmp_path / "_holder.py"
    tratador = tmp_path / "_tratador.py"
    holder.write_text(_HOLDER_SCRIPT, encoding="utf-8")
    tratador.write_text(_TRATADOR_SCRIPT, encoding="utf-8")
    return holder, tratador


def _python() -> str:
    return sys.executable


# ---------------------------------------------------------------------------
# 1. Dos procesos no pueden adquirir el lock simultáneamente.
# ---------------------------------------------------------------------------

def test_dos_procesos_reales_no_adquieren_el_lock_simultaneamente(tmp_path):
    holder, tratador = _escribir_scripts(tmp_path)
    lock_path = tmp_path / "candado.lock"

    proceso_holder = subprocess.Popen(
        [_python(), str(holder), str(lock_path), "1.5"],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        # Espera a que el holder confirme que ya adquirió, sin dormir a ciegas.
        primera_linea = proceso_holder.stdout.readline()
        assert primera_linea.startswith("ADQUIRIDO")

        resultado = subprocess.run(
            [_python(), str(tratador), str(lock_path), "0.3"],
            capture_output=True, text=True, timeout=10,
        )
        assert "OCUPADO" in resultado.stdout
    finally:
        proceso_holder.wait(timeout=10)


# ---------------------------------------------------------------------------
# 2. Al liberar el primero, el segundo puede adquirirlo.
# ---------------------------------------------------------------------------

def test_al_liberar_el_primero_el_segundo_puede_adquirir(tmp_path):
    holder, tratador = _escribir_scripts(tmp_path)
    lock_path = tmp_path / "candado.lock"

    proceso_holder = subprocess.Popen(
        [_python(), str(holder), str(lock_path), "0.5"],
        stdout=subprocess.PIPE, text=True,
    )
    proceso_holder.wait(timeout=10)
    salida_holder = proceso_holder.stdout.read()
    assert "LIBERADO" in salida_holder

    resultado = subprocess.run(
        [_python(), str(tratador), str(lock_path), "2.0"],
        capture_output=True, text=True, timeout=10,
    )
    assert "ADQUIRIDO" in resultado.stdout


# ---------------------------------------------------------------------------
# 3. Un crash simulado no deja un bloqueo permanente.
# ---------------------------------------------------------------------------

def test_crash_del_holder_no_deja_bloqueo_permanente(tmp_path):
    holder, tratador = _escribir_scripts(tmp_path)
    lock_path = tmp_path / "candado.lock"

    proceso_holder = subprocess.Popen(
        [_python(), str(holder), str(lock_path), "30"],  # se mataría antes de llegar a dormir esto
        stdout=subprocess.PIPE, text=True,
    )
    try:
        primera_linea = proceso_holder.stdout.readline()
        assert primera_linea.startswith("ADQUIRIDO")

        # Confirmar que efectivamente está ocupado antes de "matarlo".
        ocupado = subprocess.run(
            [_python(), str(tratador), str(lock_path), "0.3"], capture_output=True, text=True, timeout=10,
        )
        assert "OCUPADO" in ocupado.stdout

        proceso_holder.kill()  # SIGKILL real -- nunca pasa por el `finally` de Python
        proceso_holder.wait(timeout=10)

        libre = subprocess.run(
            [_python(), str(tratador), str(lock_path), "2.0"], capture_output=True, text=True, timeout=10,
        )
        assert "ADQUIRIDO" in libre.stdout, (
            "El candado quedó bloqueado tras un crash -- no debería depender de ningún TTL."
        )
    finally:
        if proceso_holder.poll() is None:
            proceso_holder.kill()
            proceso_holder.wait(timeout=10)


# ---------------------------------------------------------------------------
# 4. Los metadatos no son el mecanismo de exclusión.
# ---------------------------------------------------------------------------

def test_metadatos_no_son_el_mecanismo_de_exclusion(tmp_path):
    """Un archivo con metadatos "viejos" (de un proceso ya terminado) no
    impide adquirir: `leer_metadatos` es solo informativo, nunca se consulta
    para decidir si el recurso está libre."""
    lock_path = tmp_path / "candado.lock"
    with lock_mod.adquirir(lock_path, proposito="primero", timeout_seconds=1.0):
        pass  # se libera al salir -- el archivo queda con esos metadatos "viejos"

    metadatos_previos = lock_mod.leer_metadatos(lock_path)
    assert metadatos_previos is not None
    assert metadatos_previos.proposito == "primero"

    # Nada se limpió, pero el candado real SÍ está libre -- una nueva
    # adquisición no debe fallar ni depender de que los metadatos cambien.
    with lock_mod.adquirir(lock_path, proposito="segundo", timeout_seconds=1.0) as info2:
        assert info2.proposito == "segundo"


def test_leer_metadatos_nunca_lanza_con_archivo_corrupto(tmp_path):
    lock_path = tmp_path / "candado.lock"
    lock_path.write_bytes(b"no es json valido")
    assert lock_mod.leer_metadatos(lock_path) is None


def test_leer_metadatos_con_archivo_inexistente(tmp_path):
    assert lock_mod.leer_metadatos(tmp_path / "no_existe.lock") is None


# ---------------------------------------------------------------------------
# Timeout corto, sin polling ilimitado.
# ---------------------------------------------------------------------------

def test_timeout_es_corto_y_no_hace_polling_ilimitado(tmp_path):
    import time

    lock_path = tmp_path / "candado.lock"
    with lock_mod.adquirir(lock_path, proposito="ocupante", timeout_seconds=5.0):
        inicio = time.monotonic()
        with pytest.raises(lock_mod.CopilotProcessLockOcupadoError):
            with lock_mod.adquirir(lock_path, proposito="impaciente", timeout_seconds=0.3, intervalo_seconds=0.05):
                pass
        duracion = time.monotonic() - inicio
    assert duracion < 1.0  # no se quedó esperando más allá de su propio timeout


# ---------------------------------------------------------------------------
# El lock se libera ante excepción dentro del `with`.
# ---------------------------------------------------------------------------

def test_lock_se_libera_ante_excepcion_dentro_del_with(tmp_path):
    lock_path = tmp_path / "candado.lock"
    with pytest.raises(ValueError):
        with lock_mod.adquirir(lock_path, proposito="que_falla", timeout_seconds=1.0):
            raise ValueError("boom")

    # Debe poder adquirirse de nuevo de inmediato.
    with lock_mod.adquirir(lock_path, proposito="siguiente", timeout_seconds=1.0):
        pass


# ---------------------------------------------------------------------------
# `CandadoAbierto.liberar()` es idempotente (necesario para el patrón
# "adquirir en una función, liberar en otra" del bridge productivo).
# ---------------------------------------------------------------------------

def test_candado_abierto_liberar_es_idempotente(tmp_path):
    lock_path = tmp_path / "candado.lock"
    candado = lock_mod.intentar_adquirir_manual(lock_path, proposito="manual", timeout_seconds=1.0)
    assert candado is not None
    candado.liberar()
    candado.liberar()  # no debe lanzar ni comportarse distinto la segunda vez

    with lock_mod.adquirir(lock_path, proposito="siguiente", timeout_seconds=1.0):
        pass


def test_intentar_adquirir_manual_devuelve_none_si_esta_ocupado(tmp_path):
    lock_path = tmp_path / "candado.lock"
    with lock_mod.adquirir(lock_path, proposito="dueno", timeout_seconds=1.0):
        resultado = lock_mod.intentar_adquirir_manual(lock_path, proposito="otro", timeout_seconds=0.3)
    assert resultado is None


# ---------------------------------------------------------------------------
# Fase 2C.1, sección 3: transferencia del candado entre HILOS (reales, del
# mismo proceso), combinada con exclusión real frente a un PROCESO externo.
# Reproduce exactamente el patrón de `iniciar_envio` (adquiere en un hilo,
# libera en otro) sin tocar Copilot ni el bridge.
# ---------------------------------------------------------------------------

def test_hilo_transfiere_candado_a_otro_hilo_y_proceso_externo_sigue_bloqueado(tmp_path):
    """Los seis pasos pedidos en la sección 3, en orden:
    1. Hilo A adquiere. 2. Hilo A entrega el CandadoAbierto a hilo B.
    3. Hilo A termina. 4. Un proceso externo sigue sin poder adquirir.
    5. Hilo B lo libera. 6. El proceso externo puede adquirirlo de inmediato."""
    lock_path = tmp_path / "candado.lock"
    _holder, tratador = _escribir_scripts(tmp_path)
    contenedor: dict = {}
    hilo_a_transfirio = threading.Event()
    hilo_b_puede_liberar = threading.Event()

    def cuerpo_hilo_a():
        candado = lock_mod.intentar_adquirir_manual(lock_path, proposito="hilo_a", timeout_seconds=2.0)
        assert candado is not None
        contenedor["candado"] = candado
        contenedor["thread_id_a"] = threading.get_ident()
        hilo_a_transfirio.set()
        # Hilo A "termina" acá -- deliberadamente NUNCA llama a .liberar().

    def cuerpo_hilo_b():
        assert hilo_a_transfirio.wait(timeout=5)
        contenedor["thread_id_b"] = threading.get_ident()
        assert hilo_b_puede_liberar.wait(timeout=5)
        contenedor["candado"].liberar()

    hilo_a = threading.Thread(target=cuerpo_hilo_a)
    hilo_b = threading.Thread(target=cuerpo_hilo_b)

    hilo_a.start()
    hilo_a.join(timeout=5)
    assert not hilo_a.is_alive()  # paso 3: hilo A ya terminó

    hilo_b.start()
    assert hilo_a_transfirio.is_set()  # paso 2: la transferencia ya ocurrió

    # Paso 4: un PROCESO externo real sigue sin poder adquirir.
    ocupado = subprocess.run(
        [_python(), str(tratador), str(lock_path), "0.3"], capture_output=True, text=True, timeout=10,
    )
    assert "OCUPADO" in ocupado.stdout

    hilo_b_puede_liberar.set()
    hilo_b.join(timeout=5)
    assert not hilo_b.is_alive()  # paso 5
    assert contenedor["candado"].liberado
    assert contenedor["candado"].info.thread_id_adquirente == contenedor["thread_id_a"]
    assert contenedor["candado"].thread_id_liberador == contenedor["thread_id_b"]
    assert contenedor["thread_id_a"] != contenedor["thread_id_b"]  # hilos realmente distintos

    # Paso 6: el proceso externo puede adquirir de inmediato.
    libre = subprocess.run(
        [_python(), str(tratador), str(lock_path), "2.0"], capture_output=True, text=True, timeout=10,
    )
    assert "ADQUIRIDO" in libre.stdout


def test_liberacion_doble_es_idempotente_incluso_concurrente(tmp_path):
    """Ítem 12: comportamiento DEFINIDO (idempotente, ver docstring de
    `CandadoAbierto.liberar`) y probado incluso con dos hilos llamando
    `.liberar()` al mismo tiempo -- protegido por el lock interno."""
    lock_path = tmp_path / "candado.lock"
    candado = lock_mod.intentar_adquirir_manual(lock_path, proposito="doble", timeout_seconds=1.0)
    assert candado is not None

    candado.liberar()
    candado.liberar()  # secuencial: no debe lanzar
    assert candado.liberado

    # Ahora concurrente: dos hilos, un candado NUEVO.
    candado2 = lock_mod.intentar_adquirir_manual(lock_path, proposito="doble2", timeout_seconds=1.0)
    assert candado2 is not None
    hilos = [threading.Thread(target=candado2.liberar) for _ in range(5)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=5)
    assert candado2.liberado
    # El recurso quedó libre una sola vez -- una nueva adquisición funciona.
    with lock_mod.adquirir(lock_path, proposito="siguiente", timeout_seconds=1.0):
        pass


def test_liberacion_desde_un_hilo_diferente_al_que_adquirio(tmp_path):
    """Ítem: liberar desde un hilo distinto del adquirente es el patrón
    NORMAL de este módulo (lo necesita `iniciar_envio`), no un caso raro."""
    lock_path = tmp_path / "candado.lock"
    candado = lock_mod.intentar_adquirir_manual(lock_path, proposito="x", timeout_seconds=1.0)
    assert candado is not None
    thread_id_adquirente = threading.get_ident()

    otro_hilo = threading.Thread(target=candado.liberar)
    otro_hilo.start()
    otro_hilo.join(timeout=5)

    assert candado.liberado
    assert candado.thread_id_liberador != thread_id_adquirente
    with lock_mod.adquirir(lock_path, proposito="siguiente", timeout_seconds=1.0):
        pass


def test_referencia_perdida_al_candado_no_deja_el_recurso_bloqueado_para_siempre(tmp_path):
    """Ítem: si el objeto `CandadoAbierto` se pierde SIN llamar `.liberar()`
    (un bug real dejaría esto así), CPython cierra el descriptor al
    recolectarlo (refcounting) y el sistema operativo libera el candado con
    el cierre del archivo -- no es una fuga permanente, aunque tampoco es el
    patrón correcto (siempre se debe llamar `.liberar()` explícitamente)."""
    lock_path = tmp_path / "candado.lock"

    def _adquirir_y_perder():
        lock_mod.intentar_adquirir_manual(lock_path, proposito="perdido", timeout_seconds=1.0)
        # sin asignar a ninguna variable que sobreviva -- se pierde la única referencia

    _adquirir_y_perder()
    gc.collect()  # fuerza la recolección si algo quedó en un ciclo de referencias

    with lock_mod.adquirir(lock_path, proposito="siguiente", timeout_seconds=2.0):
        pass
