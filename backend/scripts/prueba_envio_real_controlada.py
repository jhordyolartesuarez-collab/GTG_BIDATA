"""Prueba controlada de UN solo envío real contra Copilot, ejercitando
`SeleniumCopilotDriver.enviar_prompt` de PRODUCCIÓN de punta a punta --
incluido el clic real en Enviar. Propósito: confirmar que la barrera
estructural (composer vacío antes de escribir + comparación por párrafos
antes del clic, commit `dde1074`) deja pasar un envío bueno y que de verdad
llega a Copilot. Script TEMPORAL, de un solo uso.

Por qué un script standalone y no el backend: `enviar_prompt` vive en
`SeleniumCopilotDriver`, instanciable directamente -- exactamente como ya
hace `diagnostico_composer_copilot.py` (que nunca pasa por FastAPI/uvicorn
ni por `copilot_bridge_service`). Instanciar el driver real sin pasar por
el bridge es además MÁS seguro: este script nunca abre una conexión de
escritura a `META_DB_PATH`, así que no puede tocar una fila real de
`togroup_batch_items` ni interactuar con el coordinador/cola.

Reutiliza EXCLUSIVAMENTE primitivas de solo lectura ya revisadas de
`diagnostico_composer_copilot.py` (`leer_huella_conversacion`,
`calcular_huella_bd`, `clasificar_cambio_huella_bd`, `conexion_solo_lectura`,
`hay_item_activo`, `hay_chrome_usando_perfil`, `preparar_log`,
`crear_carpeta_diagnostico`) -- nunca reimplementa nada de eso, y nunca
modifica ese archivo (su hash sigue siendo el autorizado,
8e27db1630c81f123ce26c541065e4143bc6f1acbf704c1131fe0a80e84d5298).

A diferencia del diagnóstico, acá el mecanismo bajo prueba es el driver
PRODUCTIVO real (`app.services.copilot_selenium_driver.SeleniumCopilotDriver`,
commiteado en `dde1074`), no una reimplementación de teclado ad-hoc -- por
eso el script exige que el hash de ese archivo coincida EXACTAMENTE con el
que fue commiteado y validado antes de abrir nada (ver `HASH_DRIVER_AUTORIZADO`).

Cero adjuntos: nunca llama `adjuntar_archivo`. Un solo envío: nunca
reintenta si algo falla -- aborta limpio, libera el candado, reporta.

Uso (requiere el perfil de Chrome de Copilot con sesión ya iniciada):

    python backend/scripts/prueba_envio_real_controlada.py --confirmar-envio-real

Sin el flag, no se abre ningún navegador.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import diagnostico_composer_copilot as diag  # noqa: E402
from app.core import copilot_process_lock  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.exceptions import (  # noqa: E402
    TogroupCopilotComposerEstructuraInvalidaError,
    TogroupCopilotComposerNoVacioError,
)
from app.services.copilot_selenium_driver import SeleniumCopilotDriver  # noqa: E402

#: Hash del driver PRODUCTIVO tal como quedó commiteado en `dde1074` --
#: nunca se ejecuta esta prueba contra un driver distinto del que fue
#: revisado y validado (30 tests con dobles de Selenium, cero envío real).
#: Actualizado 2026-09-08: enviar_prompt ahora espera a que el botón Enviar
#: se habilite (WebDriverWait) en vez de rechazarlo en el primer chequeo --
#: root cause del RuntimeError ABORTADO en la prueba controlada de hoy.
HASH_DRIVER_AUTORIZADO = "764b0656d57c31605df4cbfdf358611be2abdcdfca70293386bc1a846f541178"

#: Texto de prueba: inocuo, multilínea (ejercita Shift+Enter con clic real),
#: y con un nombre inconfundible en la conversación real de Copilot -- nunca
#: el mismo texto que `diag.TEXTO_DIAGNOSTICO`, para que quede claro que
#: esto fue una prueba controlada, no un item de negocio.
def _texto_prueba() -> str:
    fecha_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"GTG.BIDATA_PRUEBA_ENVIO_REAL_CONTROLADA_{fecha_iso}\n"
        "Línea con tildes: información, conexión, validación."
    )

#: Umbral mínimo de RAM libre para continuar -- mismo criterio ya usado a
#: mano en la sesión de auditoría (2 GB o más: GO; menos: NO_GO).
RAM_LIBRE_MINIMA_GB = 2.0

RESULTADOS_OK = ("COMPLETADO",)


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def ram_libre_gb() -> float:
    """Solo Windows -- `ctypes` puro, sin dependencia nueva."""
    m = _MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / (1024 ** 3)


def ejecutar_prueba(settings, carpeta: Path, logger) -> dict[str, Any]:
    resultado: dict[str, Any] = {"timestamp": datetime.now().isoformat()}

    conn = diag.conexion_solo_lectura(settings.META_DB_PATH)
    try:
        if diag.hay_item_activo(conn):
            logger.error("Hay un item ENVIANDO_COPILOT/PROCESANDO_COPILOT -- abortando sin abrir nada.")
            return {**resultado, "resultado_global": "ABORTADO_ITEM_ACTIVO"}
        huella_bd_antes = diag.calcular_huella_bd(conn)
    finally:
        conn.close()
    resultado["huella_bd_antes"] = huella_bd_antes

    try:
        driver_real = SeleniumCopilotDriver(settings)
        driver_real.abrir_sesion()
    except Exception as exc:
        logger.error("No se pudo abrir Chrome sobre el perfil -- probablemente ya está en uso: %s", exc)
        return {**resultado, "resultado_global": "ABORTADO_CHROME_NO_ABRIO", "detalle": str(exc)}

    texto_prueba = _texto_prueba()
    resultado["texto_prueba"] = texto_prueba
    try:
        driver_real.nuevo_chat()
        if not driver_real.sesion_iniciada():
            return {**resultado, "resultado_global": "ABORTADO_SESION_NO_INICIADA"}

        huella_conv_antes = diag.leer_huella_conversacion(driver_real._webdriver)
        resultado["huella_conversacion_antes"] = huella_conv_antes

        try:
            driver_real.enviar_prompt(texto_prueba)
        except TogroupCopilotComposerNoVacioError as exc:
            logger.error("Composer no vacío -- abortado antes de tocar el teclado: %s", exc)
            return {**resultado, "resultado_global": "ABORTADO_COMPOSER_NO_VACIO", "detalle": str(exc)}
        except TogroupCopilotComposerEstructuraInvalidaError as exc:
            logger.error("Barrera estructural bloqueó el clic: %s (motivo=%s)", exc, exc.motivo)
            return {
                **resultado, "resultado_global": "ABORTADO_ESTRUCTURA_INVALIDA",
                "detalle": str(exc), "motivo_estructural": exc.motivo,
            }

        # --- punto de no retorno: a partir de acá ya se hizo clic real ---
        chat_url = driver_real.esperar_url_conversacion_especifica()
        resultado["chat_url"] = chat_url
        crudo = driver_real.esperar_respuesta()
        resultado["respuesta_cruda"] = crudo

        huella_conv_despues = diag.leer_huella_conversacion(driver_real._webdriver)
        resultado["huella_conversacion_despues"] = huella_conv_despues
        resultado["url_final"] = driver_real.url_actual()

        resultado["conversacion_avanzo_como_se_esperaba"] = (
            huella_conv_despues["mensajes_usuario"] == huella_conv_antes["mensajes_usuario"] + 1
            and huella_conv_despues["mensajes_copilot"] == huella_conv_antes["mensajes_copilot"] + 1
        )
        resultado["resultado_global"] = (
            "COMPLETADO" if resultado["conversacion_avanzo_como_se_esperaba"] else "COMPLETADO_CONTEO_INESPERADO"
        )
    finally:
        try:
            driver_real.cerrar()
        except Exception as exc:
            logger.warning("driver.cerrar() falló al cerrar el Chrome creado por este script: %s", exc)

    conn = diag.conexion_solo_lectura(settings.META_DB_PATH)
    try:
        huella_bd_despues = diag.calcular_huella_bd(conn)
    finally:
        conn.close()
    resultado["huella_bd_despues"] = huella_bd_despues
    cambio_bd = diag.clasificar_cambio_huella_bd(huella_bd_antes, huella_bd_despues)
    resultado["cambio_base_datos"] = cambio_bd
    if cambio_bd != "PASS":
        # El driver solo, sin pasar por copilot_bridge_service, no debería
        # tocar SQLite nunca -- si esto no da PASS, algo inesperado escribió
        # en la base durante la corrida (gana sobre COMPLETADO).
        logger.error("La base de datos cambió durante la prueba (%s) -- no se confía en el resultado.", cambio_bd)
        resultado["resultado_global"] = cambio_bd

    return resultado


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--confirmar-envio-real", action="store_true",
        help="Autorización manual explícita. Sin esto, no se abre ningún navegador ni se envía nada.",
    )
    parser.add_argument(
        "--carpeta-salida", type=Path, default=None,
        help="Carpeta donde guardar los artefactos (por defecto, una carpeta con timestamp fuera del repo).",
    )
    args = parser.parse_args(argv)
    if not args.confirmar_envio_real:
        print("Sin --confirmar-envio-real: no se abrió ni se modificó ningún navegador.")
        return 0

    hash_real = hashlib.sha256(
        (Path(__file__).resolve().parents[1] / "app" / "services" / "copilot_selenium_driver.py").read_bytes()
    ).hexdigest()
    if hash_real != HASH_DRIVER_AUTORIZADO:
        print(f"RESULTADO: ABORTADO_HASH_DRIVER_NO_COINCIDE (real={hash_real})")
        return 1

    settings = get_settings()
    if settings.COPILOT_CHROME_PROFILE_DIR is None:
        print("COPILOT_CHROME_PROFILE_DIR no está configurado -- abortando sin abrir nada.")
        return 1

    libre_gb = ram_libre_gb()
    if libre_gb < RAM_LIBRE_MINIMA_GB:
        print(f"RESULTADO: ABORTADO_PRECHECK_RAM (libre={libre_gb:.2f} GB, mínimo={RAM_LIBRE_MINIMA_GB} GB)")
        return 1

    if diag.hay_chrome_usando_perfil(settings.COPILOT_CHROME_PROFILE_DIR) is True:
        print("RESULTADO: ABORTADO_PERFIL_EN_USO -- ya hay un chrome.exe con este --user-data-dir.")
        return 1

    raiz = args.carpeta_salida or (Path(tempfile.gettempdir()) / "gtg_bidata_prueba_envio_real")
    carpeta = raiz / datetime.now().strftime("%Y%m%d_%H%M%S")
    carpeta.mkdir(parents=True, exist_ok=False)
    logger = diag.preparar_log(carpeta / "prueba.log")
    logger.info("RAM libre al iniciar: %.2f GB", libre_gb)

    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    try:
        with copilot_process_lock.adquirir(
            lock_path, proposito="prueba_envio_real_controlada", timeout_seconds=settings.COPILOT_LOAD_TIMEOUT_SECONDS,
        ):
            resultado = ejecutar_prueba(settings, carpeta, logger)
    except copilot_process_lock.CopilotProcessLockOcupadoError as exc:
        logger.error("Candado interproceso ocupado -- abortando sin abrir Chrome: %s", exc)
        print("RESULTADO: CANDADO_OCUPADO")
        return 1

    resultado["carpeta"] = str(carpeta)
    (carpeta / "resultado.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2, default=str), encoding="utf-8",
    )
    logger.info("Prueba terminada: %s. Artefactos en: %s", resultado.get("resultado_global"), carpeta)
    print(f"RESULTADO: {resultado.get('resultado_global')}")
    print(f"Artefactos: {carpeta}")
    if resultado.get("chat_url"):
        print("Conversación de prueba creada -- queda como evidencia, no se borra automáticamente.")
    return 0 if resultado.get("resultado_global") in RESULTADOS_OK else 1


if __name__ == "__main__":
    raise SystemExit(main())
