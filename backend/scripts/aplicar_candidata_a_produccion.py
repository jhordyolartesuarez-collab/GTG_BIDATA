"""FASE 2: aplica la copia candidata sobre el XLSM PRODUCTIVO.

Esta es la única ruta del proyecto capaz de reemplazar el archivo productivo, y
existe porque el usuario la autorizó explícitamente el 2026-08-25, después de
validar la candidata 2 en Microsoft Excel.

Exige `--confirmar CONFIRMAR` y se niega a hacer nada sin esa palabra exacta.

Secuencia, con parada en el primer fallo:

  1. hash del origen == el auditado          (si cambió: ABORTA, hay que reauditar)
  2. hash de la candidata == el validado     (si cambió: ABORTA)
  3. disponibilidad del origen               (1/3: al inicio)
  4. RESPALDO verificado por hash            (nada se toca antes de esto)
  5. disponibilidad del origen               (2/3: antes de copiar el temporal)
  6. copia de la candidata al TEMP_DIR del MISMO recurso SMB, verificada
  7. disponibilidad del origen               (3/3: antes del reemplazo)
  8. os.replace(temporal, produccion)        -- rename intra-volumen, atómico
  9. verificación posterior: hash, paquete, 7.622 productos, tabla, VBA, CI
 10. registro en el historial

Si el paso 9 falla, se RESTAURA desde el respaldo y se registra el rollback. Si
ni siquiera eso se puede confirmar, la operación queda en
UNCERTAIN_REQUIRES_RECONCILIATION -- nunca se adivina el estado del archivo.

WinError 5 en `os.replace` NO significa falta de permisos: significa destino
abierto sin compartir borrado (alguien tiene el libro abierto en Excel).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import excel_reader, external_links_service as els  # noqa: E402
from app.services import file_availability_service as fa  # noqa: E402
from app.services import history_db, integrity_service, lock_service  # noqa: E402
from app.services import global_calculated_columns_migration_service as gm  # noqa: E402
from app.utils import xlsx_package  # noqa: E402

# ============================================================================
# YA EJECUTADO -- 2026-08-25 12:58, operación 49f509c37cb24791a35def13788c7798.
#
# Este script es de UN SOLO USO y hoy es inerte: exige que el origen sea
# HASH_ORIGEN_AUDITADO (17720BEC...2A7299) y producción ya no lo es
# (B9C843FF...D722C29F desde las 14:06 del mismo día). Volver a lanzarlo aborta
# en la comprobación de la línea ~109, que es justo lo que debe hacer.
#
# Las dos constantes de abajo describen LO QUE AQUELLA OPERACIÓN HIZO. No son
# el estado actual y no deben actualizarse: el hash productivo vigente vive en
# el historial (operations.source_hash_after) y en la sección «BASE PRODUCTIVA
# VIGENTE» de ESTADO_PROYECTO.md, nunca codificado en un script.
# ============================================================================
OPERATION_ID_ORIGEN = "8ae16752a9394df2aec88aa5e1c75007"
HASH_ORIGEN_AUDITADO = "17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299"
HASH_CANDIDATA = "E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8"
CANDIDATA = "GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_2_SIN_VINCULOS_20260825_085048.xlsm"


def _exigir_disponible(path: Path, momento: str) -> None:
    r = fa.check_availability(path)
    if r.status != "AVAILABLE":
        raise SystemExit(
            f"ABORTA ({momento}): el archivo productivo no está disponible "
            f"[{r.status}]. Ciérralo en Excel y vuelve a intentarlo."
        )
    print(f"   disponibilidad {momento}: {r.status}")


def _verificar_paquete(path: Path, esperado_hash: str) -> None:
    real = integrity_service.compute_sha256(path)
    if real != esperado_hash:
        raise RuntimeError(f"hash inesperado tras el reemplazo: {real}")
    if not xlsx_package.verify_is_zip(path):
        raise RuntimeError("el archivo resultante no es un ZIP válido")
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise RuntimeError("el ZIP resultante tiene una entrada corrupta")
        nombres = set(z.namelist())
        if "xl/vbaProject.bin" not in nombres:
            raise RuntimeError("falta el proyecto VBA")
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8", "replace")
        if "<f" in hoja:
            raise RuntimeError("quedaron fórmulas en la hoja")
        tabla = z.read("xl/tables/table1.xml").decode("utf-8", "replace")
        if 'ref="A1:CL7623"' not in tabla:
            raise RuntimeError("el rango de la tabla data no es A1:CL7623")
    if xlsx_package.referencias_colgantes(path):
        raise RuntimeError("el paquete quedó con referencias colgantes")
    auditoria = els.audit(path)
    if auditoria.total or auditoria.huerfanos:
        raise RuntimeError(f"quedaron vínculos externos: {auditoria.describe()}")
    print("   paquete verificado: ZIP, VBA, tabla, cero fórmulas, cero vínculos")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmar", default="", help="Debe ser exactamente CONFIRMAR.")
    parser.add_argument("--usuario", default="JOLARTE")
    args = parser.parse_args()
    if args.confirmar != "CONFIRMAR":
        print("Falta --confirmar CONFIRMAR. No se hizo nada.")
        return 2

    st = get_settings()
    produccion = st.EXCEL_PATH
    candidata = st.PROJECT_ROOT / "temp" / "migracion_cjckcl" / CANDIDATA
    operation_id = lock_service.new_operation_id()
    inicio = datetime.now().isoformat()
    print(f"operation_id: {operation_id}")

    # 1 y 2 -- las dos puntas del contrato.
    hash_origen = integrity_service.compute_sha256(produccion)
    print(f"1. hash del origen:     {hash_origen}")
    if hash_origen != HASH_ORIGEN_AUDITADO:
        raise SystemExit("ABORTA: el XLSM productivo cambió desde la auditoría. Hay que reauditar.")
    if not candidata.exists():
        raise SystemExit(f"ABORTA: no existe la candidata {candidata}")
    hash_candidata = integrity_service.compute_sha256(candidata)
    print(f"2. hash de la candidata: {hash_candidata}")
    if hash_candidata != HASH_CANDIDATA:
        raise SystemExit("ABORTA: la candidata no es la validada manualmente.")

    if gm.check_blockers(st):
        raise SystemExit(f"ABORTA: bloqueos del proyecto: {gm.check_blockers(st)}")

    _exigir_disponible(produccion, "3. al inicio (1/3)")

    with history_db.session(st.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=None,
            usuario=args.usuario, modo="GLOBAL_CALCULATED_COLUMNS_MIGRATION",
            inicio=inicio, fin=None, estado="MANUAL_VALIDATION_APPROVED",
            source_path=str(produccion), source_hash_before=hash_origen,
            source_hash_after=None, zk_hash=integrity_service.compute_sha256(st.ZK_PATH),
            backup_path=None, temp_path=str(candidata), cantidad_recibida=7622,
            altas=0, actualizaciones=7559, sin_cambios=63, bloqueados=0,
            celdas_modificadas=22861, celdas_borradas=0, dry_run=0,
            write_enabled=int(st.WRITE_ENABLED), replacement_performed=0,
            rollback_performed=0, error=None,
        )
        history_db.record_event(conn, operation_id, inicio, "MANUAL_VALIDATION_APPROVED",
                                {"origen": OPERATION_ID_ORIGEN, "candidata": CANDIDATA})

    # 4. RESPALDO -- primer momento en que se escribe algo, y es una copia nueva.
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    respaldo = Path(st.BACKUP_DIR) / f"migracion_cjckcl_{marca}" / produccion.name
    respaldo.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(produccion, respaldo)
    if integrity_service.compute_sha256(respaldo) != hash_origen:
        raise SystemExit("ABORTA: el respaldo no coincide con el origen.")
    print(f"4. respaldo verificado: {respaldo}")
    with history_db.session(st.META_DB_PATH) as conn:
        history_db.record_event(conn, operation_id, datetime.now().isoformat(),
                                "BACKUP_CREATED", {"archivo": respaldo.name})

    _exigir_disponible(produccion, "5. antes del temporal (2/3)")

    # 6. Temporal en el MISMO recurso SMB: os.replace debe ser un rename
    #    intra-volumen, no una copia entre volúmenes.
    temporal = Path(st.TEMP_DIR) / f"cjckcl_aplicar_{marca}.xlsm"
    temporal.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(candidata, temporal)
    if integrity_service.compute_sha256(temporal) != hash_candidata:
        temporal.unlink(missing_ok=True)
        raise SystemExit("ABORTA: la copia temporal no coincide con la candidata.")
    print(f"6. temporal verificado en el recurso productivo: {temporal.name}")

    _exigir_disponible(produccion, "7. antes del reemplazo (3/3)")

    # 8. EL REEMPLAZO.
    try:
        os.replace(temporal, produccion)
        print("8. REEMPLAZO REALIZADO")
    except OSError as exc:
        temporal.unlink(missing_ok=True)
        with history_db.session(st.META_DB_PATH) as conn:
            history_db.record_event(conn, operation_id, datetime.now().isoformat(),
                                    "REPLACE_FAILED", {"error": str(exc)})
        raise SystemExit(
            f"ABORTA en el reemplazo: {exc}\n"
            "WinError 5 aquí significa destino ABIERTO en Excel, no falta de permisos. "
            "El archivo productivo NO fue modificado; el respaldo sigue en su sitio."
        )

    # 9. Verificación posterior.
    try:
        _verificar_paquete(produccion, hash_candidata)
        excel_reader.invalidate_cache(produccion)
        cache = excel_reader.get_bd_productos_cache(st, force_reload=True)
        if len(cache.rows) != 7622:
            raise RuntimeError(f"el backend lee {len(cache.rows)} productos, no 7622")
        print(f"9. backend lee {len(cache.rows)} productos, índices "
              f"{len(cache.index_modelo)}/{len(cache.index_sku)}")
    except Exception as exc:  # noqa: BLE001 -- cualquier fallo dispara el rollback
        print(f"   FALLO POSTERIOR: {exc}\n   restaurando desde el respaldo...")
        try:
            temporal_rb = Path(st.TEMP_DIR) / f"cjckcl_rollback_{marca}.xlsm"
            shutil.copy2(respaldo, temporal_rb)
            os.replace(temporal_rb, produccion)
            ok = integrity_service.compute_sha256(produccion) == hash_origen
            estado = "ROLLED_BACK" if ok else "UNCERTAIN_REQUIRES_RECONCILIATION"
        except Exception as exc_rb:  # noqa: BLE001
            estado = "UNCERTAIN_REQUIRES_RECONCILIATION"
            print(f"   el rollback tampoco pudo confirmarse: {exc_rb}")
        with history_db.session(st.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado=estado,
                                        fin=datetime.now().isoformat(), error=str(exc),
                                        replacement_performed=1, rollback_performed=1)
        raise SystemExit(f"La operación terminó en {estado}. Revisa el historial.")

    fin = datetime.now().isoformat()
    with history_db.session(st.META_DB_PATH) as conn:
        for estado in ("REPLACED", "POST_VALIDATION_PASSED", "COMPLETED"):
            history_db.record_event(conn, operation_id, fin, estado, {})
        history_db.update_operation(conn, operation_id, estado="COMPLETED", fin=fin,
                                    source_hash_after=hash_candidata,
                                    backup_path=str(respaldo), replacement_performed=1)
    print(f"\nCOMPLETED. hash productivo nuevo: {hash_candidata}")
    print(f"Respaldo del estado anterior: {respaldo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
