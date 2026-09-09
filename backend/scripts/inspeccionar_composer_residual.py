"""Fase 4B -- inspección de solo lectura (con limpieza condicional muy
acotada) del composer real de Copilot, ANTES de la tercera ejecución
controlada del diagnóstico. Script TEMPORAL, de un solo uso: responde
"¿el composer está vacío, tiene el residuo diagnóstico ya conocido, o tiene
otra cosa?" sin requerir que el operador lo certifique a mano (autorización
explícita del operador, Fase 4B).

Por qué NO la extensión de Chrome: `copilot_bridge_service.abrir_perfil`
(y el `abrir_sesion` de `copilot_selenium_driver.py:87-94`) abren un Chrome
con su PROPIO `--user-data-dir`, sin ninguna extensión cargada -- es un
proceso de navegador completamente aislado del que tiene la extensión
instalada. La extensión no puede ver ni controlar esa ventana; solo Selenium
puede.

Reutiliza EXCLUSIVAMENTE primitivas ya revisadas y probadas de
`diagnostico_composer_copilot.py` (candado interproceso, localización
instrumentada, lista blanca de JavaScript vía `_DriverInstrumentado`,
`tres_lecturas_vacias`, `limpiar_composer`, `esperar_host_estable`,
`leer_huella_conversacion`) -- ninguna primitiva nueva de bajo nivel. Nunca
importa ni llama `enviar_prompt`, `iniciar_envio`, `procesar_siguiente_de_cola`,
`enviar_respuesta_auditoria` ni ninguna función de cola. Nunca busca ni
referencia `BOTON_ENVIAR`. Nunca importa `Keys` (ENTER/RETURN) ni
`ActionChains`. Nunca adjunta archivos. `_DriverInstrumentado` sigue
bloqueando `.click()`/`.submit()` por diseño (mismo mecanismo del
diagnóstico, sección 3 de su revisión de seguridad Fase 2B) -- no existe
ninguna ruta de código hacia un clic o un submit, ni siquiera por error.

Clasificación (según las TRES lecturas semánticas -- `element.text`,
`textContent`, `innerText` -- y ausencia de adjuntos/cargas):

  - COMPOSER_PREVIO_VACIO: las tres lecturas vacías, sin adjuntos ni cargas
    en progreso -- no se muta nada.
  - TEXTO_RESIDUAL_AUTORIZADO: `element.text` e `innerText` coinciden
    EXACTAMENTE con `TEXTO_DIAGNOSTICO`, `textContent` coincide exacto o
    difiere solo en estructura (mismo criterio que `clasificar_lectura` del
    diagnóstico: `EXACT_MATCH`/`DOM_STRUCTURAL_DIFFERENCE`, nunca
    `CONTENT_MISMATCH`), sin adjuntos ni cargas -- se limpia con
    `limpiar_composer` (el mecanismo ya probado en Fase 4, nunca
    `selectAll`/`delete`) y se confirma con una lectura posterior.
  - COMPOSER_CON_CONTENIDO_NO_AUTORIZADO: cualquier otra cosa -- texto
    distinto, parcialmente coincidente, o con adjuntos/carga presentes
    (incluso si el texto coincidiera). Nunca se enfoca, selecciona, limpia
    ni sobrescribe -- se documenta hash/longitud/HTML y se aborta.

Resultado final (lo que decide si la tercera ejecución controlada puede
continuar): COMPOSER_PREVIO_VACIO, LIMPIEZA_RESIDUAL_OK,
COMPOSER_CON_CONTENIDO_NO_AUTORIZADO, CLEANUP_CRITICAL_FAIL (la limpieza se
intentó pero no dejó las tres lecturas vacías -- nunca se reintenta),
CRITICAL_FAIL_CONVERSACION_CAMBIO (la conversación cambió aunque el composer
haya quedado bien -- nunca se confía solo en el estado del composer), o
ABORTADO_PERFIL_EN_USO.

Uso (requiere el perfil de Chrome de Copilot con sesión ya iniciada):

    python backend/scripts/inspeccionar_composer_residual.py --confirmar-inspeccion

Sin el flag, no se abre ningún navegador.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from selenium import webdriver  # noqa: E402
from selenium.common.exceptions import WebDriverException  # noqa: E402
from selenium.webdriver.chrome.options import Options  # noqa: E402

import diagnostico_composer_copilot as diag  # noqa: E402
from app.core import copilot_process_lock  # noqa: E402
from app.core.config import get_settings  # noqa: E402

CLASIF_VACIO = "COMPOSER_PREVIO_VACIO"
CLASIF_RESIDUAL = "TEXTO_RESIDUAL_AUTORIZADO"
CLASIF_NO_AUTORIZADO = "COMPOSER_CON_CONTENIDO_NO_AUTORIZADO"

RESULTADO_VACIO = "COMPOSER_PREVIO_VACIO"
RESULTADO_LIMPIEZA_OK = "LIMPIEZA_RESIDUAL_OK"
RESULTADO_NO_AUTORIZADO = "COMPOSER_CON_CONTENIDO_NO_AUTORIZADO"
RESULTADO_CLEANUP_FAIL = "CLEANUP_CRITICAL_FAIL"
RESULTADO_CONVERSACION_CAMBIO = "CRITICAL_FAIL_CONVERSACION_CAMBIO"
RESULTADO_PERFIL_EN_USO = "ABORTADO_PERFIL_EN_USO"

#: Resultados finales que autorizan continuar con la tercera ejecución
#: controlada del diagnóstico -- cualquier otro valor la bloquea.
RESULTADOS_QUE_PERMITEN_CONTINUAR = (RESULTADO_VACIO, RESULTADO_LIMPIEZA_OK)


def clasificar_composer(lecturas: dict[str, str], cantidad_adjuntos: int, carga_en_progreso: bool) -> str:
    """Pura, sin navegador -- misma forma que `diag.clasificar_lectura`."""
    vacio = (
        not lecturas["selenium_text"].strip()
        and not lecturas["text_content"].strip()
        and not lecturas["inner_text"].strip()
    )
    if cantidad_adjuntos != 0 or carga_en_progreso:
        # Adjuntos/carga presentes descalifican TANTO "vacío" como "residual
        # autorizado" -- nunca se limpia ni se declara vacío si hay algo más
        # en juego que el texto del composer.
        return CLASIF_NO_AUTORIZADO
    if vacio:
        return CLASIF_VACIO
    if lecturas["selenium_text"] != diag.TEXTO_DIAGNOSTICO or lecturas["inner_text"] != diag.TEXTO_DIAGNOSTICO:
        return CLASIF_NO_AUTORIZADO
    clasificacion_lectura = diag.clasificar_lectura(
        diag.TEXTO_DIAGNOSTICO, lecturas["selenium_text"], lecturas["text_content"], lecturas["inner_text"],
    )
    if clasificacion_lectura not in ("EXACT_MATCH", "DOM_STRUCTURAL_DIFFERENCE"):
        return CLASIF_NO_AUTORIZADO
    return CLASIF_RESIDUAL


def _guardar_estado(driver, elemento, carpeta: Path, etiqueta: str) -> None:
    diag.capturar(driver, carpeta, f"{etiqueta}.png")
    diag.guardar_html_elemento(driver, elemento, carpeta / f"composer_{etiqueta}.html")


def ejecutar_inspeccion(settings, carpeta: Path, logger) -> dict[str, Any]:
    contador = {"clics_bloqueados": 0, "submits_bloqueados": 0, "scripts_bloqueados": []}
    opciones = Options()
    opciones.add_argument(f"--user-data-dir={settings.COPILOT_CHROME_PROFILE_DIR}")
    opciones.add_argument("--start-maximized")
    try:
        driver_real = webdriver.Chrome(options=opciones)
    except WebDriverException as exc:
        # Mismo criterio que el diagnóstico principal: el candado de proceso
        # único de Chrome sobre `--user-data-dir` hace fallar esto si el
        # perfil YA está en uso -- aborto limpio, nunca un traceback crudo.
        logger.error("No se pudo abrir Chrome sobre el perfil -- probablemente ya está en uso: %s", exc)
        return {"resultado_final": RESULTADO_PERFIL_EN_USO, "detalle": str(exc)}

    # Misma instrumentación del diagnóstico: lista blanca de JavaScript +
    # bloqueo real de click()/submit() -- ver docstring del módulo.
    driver = diag._DriverInstrumentado(driver_real, contador)
    resultado: dict[str, Any] = {}
    try:
        driver.get(settings.COPILOT_URL)
        huella_conv_antes = diag.leer_huella_conversacion(driver)

        host_permitido = urlparse(settings.COPILOT_URL).hostname or ""
        codigo_host, detalle_host = diag.esperar_host_estable(
            driver, host_permitido=host_permitido, timeout_seconds=settings.COPILOT_LOAD_TIMEOUT_SECONDS,
            estabilidad_seconds=settings.COPILOT_URL_ESTABILIDAD_SEGUNDOS,
        )
        if codigo_host is not None:
            logger.error("Espera de host estable abortó: %s -- nunca se localizó el composer.", codigo_host)
            return {"resultado_final": codigo_host, "detalle_espera_host": detalle_host}

        elemento, selector_usado = diag.localizar_instrumentado(
            driver, diag.CAJA_MENSAJE, settings.COPILOT_LOAD_TIMEOUT_SECONDS,
        )
        resultado["selector_utilizado"] = selector_usado
        _guardar_estado(driver, elemento, carpeta, "antes")

        _vacio_inicial, lecturas = diag.tres_lecturas_vacias(driver, elemento)
        cantidad_adjuntos_antes = driver.execute_script(diag.JS_CONTAR_ADJUNTOS)
        carga_en_progreso_antes = bool(driver.execute_script(diag.JS_HAY_CARGA_ADJUNTO_EN_PROGRESO))

        clasificacion = clasificar_composer(lecturas, cantidad_adjuntos_antes, carga_en_progreso_antes)
        logger.info("Clasificación del composer: %s", clasificacion)
        resultado.update({
            "clasificacion": clasificacion,
            "cantidad_adjuntos_antes": cantidad_adjuntos_antes,
            "carga_en_progreso_antes": carga_en_progreso_antes,
        })

        if clasificacion == CLASIF_VACIO:
            resultado["lecturas_iniciales"] = lecturas  # ya vacías -- nada sensible que redactar
            resultado["resultado_final"] = RESULTADO_VACIO

        elif clasificacion == CLASIF_NO_AUTORIZADO:
            # Nunca se enfoca, selecciona, limpia ni sobrescribe -- se
            # documenta hash/longitud, NUNCA el texto en claro (mismo
            # criterio que `PRECHECK_COMPOSER_NO_VACIO` del diagnóstico).
            resultado["hash_texto_no_autorizado"] = hashlib.sha256(
                lecturas["selenium_text"].encode("utf-8")
            ).hexdigest()[:16]
            resultado["longitud_texto_no_autorizado"] = len(lecturas["selenium_text"])
            resultado["resultado_final"] = RESULTADO_NO_AUTORIZADO
            logger.error("Composer con contenido no autorizado -- no se toca. Abortando.")

        else:  # CLASIF_RESIDUAL
            resultado["lecturas_iniciales"] = lecturas  # es el texto diagnóstico ya conocido, nada sensible
            driver.execute_script(diag.JS_FOCUS, elemento)
            # Fase 5 de diagnostico_composer_copilot.py descartó este
            # mecanismo (execCommand) como ruta activa -- se conserva acá
            # con su nombre `_legacy_` porque este script es un artefacto
            # histórico de un solo uso (Fase 4B, ya ejecutado).
            ok_seleccion, ok_borrado = diag._legacy_limpiar_composer_execcommand(driver, elemento)
            vacio_final, lecturas_finales = diag.tres_lecturas_vacias(driver, elemento)
            resultado["exec_command_ok"] = [ok_seleccion, ok_borrado]
            resultado["lecturas_finales"] = lecturas_finales
            if vacio_final:
                resultado["resultado_final"] = RESULTADO_LIMPIEZA_OK
            else:
                resultado["resultado_final"] = RESULTADO_CLEANUP_FAIL
                logger.error("La limpieza del residuo NO dejó las tres lecturas vacías -- no se reintenta.")

        _guardar_estado(driver, elemento, carpeta, "despues")

        resultado["cantidad_adjuntos_despues"] = driver.execute_script(diag.JS_CONTAR_ADJUNTOS)
        resultado["carga_en_progreso_despues"] = bool(driver.execute_script(diag.JS_HAY_CARGA_ADJUNTO_EN_PROGRESO))

        huella_conv_despues = diag.leer_huella_conversacion(driver)
        resultado["conversacion_antes"] = huella_conv_antes
        resultado["conversacion_despues"] = huella_conv_despues
        etapa_conv = diag.evaluar_conversacion_sin_cambios(huella_conv_antes, huella_conv_despues)
        resultado["conversacion_sin_cambios"] = etapa_conv.estado
        if etapa_conv.estado != "PASS":
            # Nunca se confía solo en el estado del composer -- si la
            # conversación cambió, gana sobre cualquier resultado anterior.
            logger.error("La conversación cambió durante la inspección -- CRITICAL_FAIL, sin importar el composer.")
            resultado["resultado_final"] = RESULTADO_CONVERSACION_CAMBIO

        resultado["confirmacion_cero_clics"] = contador["clics_bloqueados"] == 0
        resultado["confirmacion_cero_submits"] = contador["submits_bloqueados"] == 0
        resultado["confirmacion_cero_scripts_no_permitidos"] = len(contador["scripts_bloqueados"]) == 0
        resultado["scripts_bloqueados_detectados"] = list(contador["scripts_bloqueados"])
        return resultado
    finally:
        try:
            driver_real.quit()
        except Exception as exc:
            logger.warning("driver.quit() falló al cerrar el Chrome creado por este script: %s", exc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--confirmar-inspeccion", action="store_true",
        help="Autorización manual explícita. Sin esto, no se abre ningún navegador.",
    )
    parser.add_argument(
        "--carpeta-salida", type=Path, default=None,
        help="Carpeta donde guardar los artefactos (por defecto, una carpeta con timestamp fuera del repo).",
    )
    args = parser.parse_args(argv)
    if not args.confirmar_inspeccion:
        print("Sin --confirmar-inspeccion: no se abrió ni se modificó ningún navegador.")
        return 0

    settings = get_settings()
    if settings.COPILOT_CHROME_PROFILE_DIR is None:
        print("COPILOT_CHROME_PROFILE_DIR no está configurado -- abortando sin abrir nada.")
        return 1

    raiz = args.carpeta_salida or (Path(tempfile.gettempdir()) / "gtg_bidata_inspeccion_composer")
    carpeta = raiz / datetime.now().strftime("%Y%m%d_%H%M%S")
    carpeta.mkdir(parents=True, exist_ok=False)
    logger = diag.preparar_log(carpeta / "inspeccion.log")

    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    try:
        with copilot_process_lock.adquirir(
            lock_path, proposito="inspeccion_composer_residual",
            timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
        ):
            resultado = ejecutar_inspeccion(settings, carpeta, logger)
    except copilot_process_lock.CopilotProcessLockOcupadoError as exc:
        logger.error("Candado interproceso ocupado -- abortando sin abrir Chrome: %s", exc)
        print("RESULTADO: CANDADO_OCUPADO")
        return 1

    resultado["timestamp"] = datetime.now().isoformat()
    (carpeta / "resultado.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2, default=str), encoding="utf-8",
    )
    logger.info("Inspección terminada: %s. Artefactos en: %s", resultado.get("resultado_final"), carpeta)
    print(f"RESULTADO: {resultado.get('resultado_final')}")
    print(f"Artefactos: {carpeta}")
    return 0 if resultado.get("resultado_final") in RESULTADOS_QUE_PERMITEN_CONTINUAR else 1


if __name__ == "__main__":
    raise SystemExit(main())
