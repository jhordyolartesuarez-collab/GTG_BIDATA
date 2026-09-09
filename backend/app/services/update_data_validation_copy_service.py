"""Copia de validacion manual de ACTUALIZAR DATA (fase 2026-08-28).

Genera una copia CONSERVADA del resultado de un ensayo aislado para que un
administrador la abra a mano en Excel y la valide antes de plantear cualquier
aplicacion productiva.

Lo que NO es
------------
No es una via de escritura. No reemplaza produccion, no ejecuta commit, no
abre lock ni respaldo sobre el XLSM productivo y no llega nunca a
`os.replace()` sobre el. La candidata vive en una carpeta de evidencias LOCAL
y descartable; nunca junto a los dos archivos oficiales ni dentro de
`PRODUCTION_ROOT`.

Lo que reutiliza (no reimplementa nada)
---------------------------------------
- el plan INMUTABLE ya congelado (`update_data_plans`);
- `update_data_plan_service.revalidar()` -- la comparacion de tres vias contra
  produccion real, celda a celda, con su procedencia;
- `update_data_dryrun_service.ejecutar()` -- el mismo ensayo aislado de
  siempre, que escribe con `xlsm_xml_writer.write_plan_batch` y verifica con
  `temp_verification_service` mas sus 25 invariantes;
- `history_db` -- el ensayo queda registrado como cualquier otro.

La unica diferencia con un ensayo ordinario es el parametro `conservar_en`,
apagado por defecto: la salida ya verificada se copia a la carpeta de
evidencias ANTES de que el `finally` del servicio borre los temporales. Eso es
un paso ordenado del mismo flujo, no una carrera contra el borrado, y el
`finally` sigue intacto y sigue borrando los dos temporales ordinarios.

Retencion
---------
La candidata NO se borra sola. Queda con su manifiesto en estado
`PENDIENTE_VALIDACION` hasta que alguien ejecute una accion explicita:
`APROBADA`, `RECHAZADA` o `ELIMINADA`. El manifiesto es el seguimiento: no
existe copia permanente sin el.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from app.core.config import Settings
from app.services import history_db, integrity_service
from app.services import update_data_dryrun_service as dryrun_service
from app.services import update_data_plan_service as plan_service
from app.services.actualizar_data_service import ActualizarDataError

#: Subcarpeta de evidencias, SIEMPRE bajo TEMP local del proyecto y nunca en la
#: carpeta productiva de red.
EVIDENCIAS_SUBDIR = Path("evidencias") / "update_data_manual_validation"

#: Politica de retencion por defecto. No borra nada sola: solo informa desde
#: cuando la candidata se considera caducada para una revision manual.
RETENCION_DIAS = 30

ESTADOS = ("PENDIENTE_VALIDACION", "APROBADA", "RECHAZADA", "ELIMINADA")

CODE_VERSION = "gtg-bidata/update-data-validation-copy/1"


def evidencias_dir(settings: Settings) -> Path:
    return (settings.PROJECT_ROOT / "temp" / EVIDENCIAS_SUBDIR).resolve()


def _ruta_relativa_segura(settings: Settings, ruta: Path) -> str:
    """Ruta para mostrar: relativa al proyecto, nunca UNC ni absoluta."""
    try:
        return str(Path(ruta).resolve().relative_to(Path(settings.PROJECT_ROOT).resolve()))
    except ValueError:
        return Path(ruta).name


def _protegidos(settings: Settings) -> set[str]:
    """Archivos que esta capacidad no puede tocar JAMAS, en forma normalizada."""
    rutas = [settings.EXCEL_PATH, settings.ZK_PATH]
    for extra in (getattr(settings, "LEGACY_EXCEL_PATH", None),
                  getattr(settings, "PRODUCTION_ZK_PATH", None)):
        if extra:
            rutas.append(extra)
    return {os.path.normcase(str(Path(r))) for r in rutas if r}


def _es_protegido(settings: Settings, ruta: Path) -> bool:
    objetivo = os.path.normcase(str(Path(ruta)))
    if objetivo in _protegidos(settings):
        return True
    # Tampoco nada dentro de la carpeta productiva ni de los respaldos.
    for raiz in (getattr(settings, "PRODUCTION_ROOT", None), settings.BACKUP_DIR):
        if not raiz:
            continue
        try:
            Path(ruta).resolve().relative_to(Path(raiz).resolve())
            return True
        except (ValueError, OSError):
            continue
    return False


# --------------------------------------------------------------------------
# Generacion
# --------------------------------------------------------------------------

def generar(settings: Settings, plan_id: str, *, usuario: str) -> dict:
    """Genera la candidata conservada del plan indicado.

    Bloquea sin generar nada si las fuentes se movieron de forma que la
    revalidacion encuentre conflictos nuevos.
    """
    with history_db.session(settings.META_DB_PATH) as conn:
        plan = history_db.get_update_data_plan(conn, plan_id)
    if plan is None:
        raise ActualizarDataError(f"No existe el plan '{plan_id}'.")
    if plan["modo"] != "SOLO_CAMBIOS_SUSTANTIVOS":
        raise ActualizarDataError(
            f"Esta capacidad solo genera candidatas del modo SOLO_CAMBIOS_SUSTANTIVOS "
            f"(el plan '{plan_id}' es de modo {plan['modo']})."
        )

    # 1 y 2. Hash vivo de las dos fuentes.
    source_hash = integrity_service.compute_sha256(settings.EXCEL_PATH)
    zk_hash = integrity_service.compute_sha256(settings.ZK_PATH)

    # 3 y 4. Procedencia + revalidacion de tres vias, celda a celda.
    revalidacion = plan_service.revalidar(settings, plan_id)

    # 5. Conflicto nuevo -> bloquear, sin candidata, mostrando las celdas.
    if not revalidacion.puede_continuar:
        bloqueantes = [
            {"clave": c.clave, "campo": c.campo, "clasificacion": c.clasificacion}
            for c in revalidacion.celdas if c.bloqueante
        ]
        raise ActualizarDataError(
            "La revalidacion encontro "
            f"{len(bloqueantes)} celda(s) en conflicto: no se genera candidata. "
            f"Celdas afectadas: {bloqueantes[:20]}"
        )

    destino = evidencias_dir(settings)

    # 6 a 8. operation_id NUEVO (lo crea `ejecutar`), ensayo sobre copia
    # temporal propia y verificacion completa de las invariantes.
    resultado = dryrun_service.ejecutar(settings, plan_id, usuario=usuario, conservar_en=destino)

    # 9 y 10. Solo se conserva si el ensayo salio OK; `ejecutar` ya lo garantiza,
    # pero se comprueba aqui tambien porque es la regla que importa.
    if resultado.resultado != "OK" or not resultado.copia_conservada:
        raise ActualizarDataError(
            f"El ensayo no termino en OK (resultado={resultado.resultado}); "
            f"no se conserva ninguna candidata. Invariantes con fallo: {resultado.invariantes_fallos[:10]}"
        )

    candidata = Path(resultado.copia_conservada)
    output_hash = integrity_service.compute_sha256(candidata)
    if output_hash != resultado.hash_final:
        candidata.unlink(missing_ok=True)
        raise ActualizarDataError(
            "La copia conservada no coincide con la salida verificada del ensayo; se descarto."
        )

    stat = candidata.stat()
    ahora = datetime.now(timezone.utc)
    manifiesto = {
        "validation_copy_id": uuid.uuid4().hex,
        "operation_id": resultado.operation_id,
        "plan_id": plan_id,
        "modo": resultado.modo,
        "usuario": usuario,
        "source_hash": source_hash,
        "zk_hash": zk_hash,
        "output_hash": output_hash,
        "tamano_bytes": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        "rules_version": plan["rules_version"],
        "code_version": f"{plan['code_version']} + {CODE_VERSION}",
        "fecha": ahora.isoformat(),
        "productos": resultado.productos_incluidos,
        "celdas_previstas": resultado.celdas_previstas,
        "celdas_escritas": resultado.celdas_escritas,
        "celdas_omitidas": resultado.celdas_omitidas,
        "conflictos": resultado.conflictos,
        "invariantes": resultado.invariantes,
        "invariantes_fallos": resultado.invariantes_fallos,
        "resultado": resultado.resultado,
        "ruta_relativa": _ruta_relativa_segura(settings, candidata),
        "estado": "PENDIENTE_VALIDACION",
        "retencion_dias": RETENCION_DIAS,
        "expira_el": (ahora + timedelta(days=RETENCION_DIAS)).isoformat(),
        "historial_estado": [{"estado": "PENDIENTE_VALIDACION", "usuario": usuario,
                              "fecha": ahora.isoformat(), "motivo": None}],
    }
    _escribir_manifiesto(candidata, manifiesto)
    return manifiesto


def _ruta_manifiesto(candidata: Path) -> Path:
    return candidata.with_suffix(".manifiesto.json")


def _escribir_manifiesto(candidata: Path, manifiesto: dict) -> Path:
    destino = _ruta_manifiesto(candidata)
    parcial = destino.with_suffix(".json.parcial")
    parcial.write_text(json.dumps(manifiesto, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(parcial, destino)
    return destino


# --------------------------------------------------------------------------
# Seguimiento y retencion
# --------------------------------------------------------------------------

def listar(settings: Settings) -> list[dict]:
    """Candidatas conservadas, leidas de su manifiesto. Una candidata sin
    manifiesto se reporta como HUERFANA: no existe copia sin seguimiento."""
    carpeta = evidencias_dir(settings)
    if not carpeta.exists():
        return []
    salida: list[dict] = []
    for xlsm in sorted(carpeta.glob("*.xlsm")):
        manifiesto = _ruta_manifiesto(xlsm)
        if not manifiesto.exists():
            salida.append({"ruta_relativa": _ruta_relativa_segura(settings, xlsm),
                           "estado": "HUERFANA_SIN_MANIFIESTO"})
            continue
        datos = json.loads(manifiesto.read_text(encoding="utf-8"))
        datos["hash_actual_coincide"] = (
            integrity_service.compute_sha256(xlsm) == datos.get("output_hash")
        )
        salida.append(datos)
    return salida


def _buscar(settings: Settings, validation_copy_id: str) -> tuple[Path, dict]:
    carpeta = evidencias_dir(settings)
    for xlsm in carpeta.glob("*.xlsm"):
        manifiesto = _ruta_manifiesto(xlsm)
        if not manifiesto.exists():
            continue
        datos = json.loads(manifiesto.read_text(encoding="utf-8"))
        if datos.get("validation_copy_id") == validation_copy_id:
            return xlsm, datos
    raise ActualizarDataError(f"No existe una copia de validacion con id '{validation_copy_id}'.")


def marcar(settings: Settings, validation_copy_id: str, *, estado: str,
           usuario: str, motivo: Optional[str] = None) -> dict:
    """Registra el resultado de la validacion manual. No borra el archivo."""
    if estado not in ("APROBADA", "RECHAZADA"):
        raise ActualizarDataError(f"Estado no valido: '{estado}'. Usa APROBADA o RECHAZADA.")
    candidata, manifiesto = _buscar(settings, validation_copy_id)
    manifiesto["estado"] = estado
    manifiesto.setdefault("historial_estado", []).append({
        "estado": estado, "usuario": usuario,
        "fecha": datetime.now(timezone.utc).isoformat(), "motivo": motivo,
    })
    _escribir_manifiesto(candidata, manifiesto)
    return manifiesto


def eliminar(settings: Settings, validation_copy_id: str, *, usuario: str,
             motivo: Optional[str] = None) -> dict:
    """Elimina la candidata conservada, tras comprobar que NO es el XLSM
    productivo, ni un respaldo, ni ZK, ni nada dentro de la carpeta productiva."""
    candidata, manifiesto = _buscar(settings, validation_copy_id)

    if _es_protegido(settings, candidata):
        raise ActualizarDataError(
            "La ruta apuntada es un archivo protegido (productivo, respaldo o ZK): no se elimina."
        )
    carpeta = evidencias_dir(settings)
    try:
        candidata.resolve().relative_to(carpeta)
    except ValueError as exc:
        raise ActualizarDataError(
            "La candidata no vive dentro de la carpeta de evidencias: no se elimina."
        ) from exc

    candidata.unlink(missing_ok=True)
    manifiesto["estado"] = "ELIMINADA"
    manifiesto["eliminada_el"] = datetime.now(timezone.utc).isoformat()
    manifiesto.setdefault("historial_estado", []).append({
        "estado": "ELIMINADA", "usuario": usuario,
        "fecha": manifiesto["eliminada_el"], "motivo": motivo,
    })
    # El manifiesto SOBREVIVE al archivo: la evidencia de que existio no se borra.
    _escribir_manifiesto(candidata, manifiesto)
    return manifiesto
