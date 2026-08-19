"""Reparación controlada del XLSM productivo: elimina las referencias OPC
colgantes que dejó el escritor el 2026-08-19 y que hacen que Power Query
rechace el libro entero con

    [DataFormat.Error] No se puede reconocer la entrada como documento de
    Excel válido. Detalles: Binary

El paquete productivo perdió `xl/calcChain.xml` pero conservó sus dos
referencias: el `<Override>` de `[Content_Types].xml` y la `<Relationship>`
de `xl/_rels/workbook.xml.rels`. Diagnóstico completo y confirmación manual
end-to-end en docs/XML_WRITER_PROTOTYPE.md sección 14.

La reparación NO reescribe datos: reensambla el paquete con
`xlsx_package.build_package_with_replacements()` SIN replacements y SIN
removals. Esa función (corregida en la Etapa 1) sanea por sí sola cualquier
referencia colgante y deja el resto de las entradas byte a byte. Lo único
que puede cambiar, por construcción, son `[Content_Types].xml` y los
`.rels` -- y solo quitando referencias a partes que no existen.

Operación de UNA SOLA VEZ, deliberada y auditada. Reutiliza el mismo
pipeline que `migrar_xlsm_una_hoja.py`: `production_path_guard` ->
`lock_service` -> `backup_service` -> `integrity_service` ->
`replace_service` -> `history_db`. Nunca ejecuta macros, nunca usa COM,
nunca llama `openpyxl.save()`, nunca toca `ZK_ORDENAMIENTO.xlsx` ni el
archivo LEGACY.

Segunda incidencia del mismo dia: el saneo reserializaba `[Content_Types].xml`
con ElementTree y lo dejaba como `<ns0:Types xmlns:ns0="...">`. XML valido,
aceptado por ElementTree y por System.IO.Packaging, pero Power Query lo
rechaza con "No se encuentra la etiqueta Types requerida, linea 2, posicion
2". El modo `--reponer-forma` corrige EXCLUSIVAMENTE esa forma textual:
toma los bytes originales de Excel de un respaldo con forma aceptable, les
recorta quirurgicamente los nodos que no corresponden al paquete actual, y
exige que declaren exactamente los mismos content types que el destino. No
toca ninguna otra parte.

Uso:
    python scripts/reparar_referencias_opc.py --analizar          (solo lectura)
    python scripts/reparar_referencias_opc.py --ejecutar --usuario NOMBRE
    python scripts/reparar_referencias_opc.py --reponer-forma --usuario NOMBRE
    python scripts/reparar_referencias_opc.py --rollback OPERATION_ID
"""
from __future__ import annotations

import argparse
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.stdout.reconfigure(errors="replace")  # el log de Windows no siempre es UTF-8

from app.core.config import get_settings  # noqa: E402
from app.services import (  # noqa: E402
    backup_service, history_db, integrity_service, lock_service,
    production_path_guard, replace_service,
)
from app.utils import xlsx_package  # noqa: E402

MODO = "REPARACION_REFERENCIAS_OPC"
MODO_FORMA = "REPARACION_FORMA_CONTENT_TYPES"

# Partes que deben salir byte a byte idénticas. `[Content_Types].xml` y los
# `.rels` quedan fuera a propósito: son justamente las que se sanean.
PARTES_INTOCABLES = (
    "xl/vbaProject.bin",
    "xl/worksheets/sheet1.xml",
    "xl/tables/table1.xml",
    "xl/workbook.xml",
    "xl/sharedStrings.xml",
    "xl/styles.xml",
)


def _ahora() -> str:
    return datetime.now().isoformat()


def _log(paso: str, detalle: str = "") -> None:
    print(f"  [{datetime.now():%H:%M:%S}] {paso}{('  ' + detalle) if detalle else ''}")


# --------------------------------------------------------------------------
# Verificación
# --------------------------------------------------------------------------

def _celdas(path: Path) -> tuple[int, int, list[tuple]]:
    """Censo completo de BD_PRODUCTOS: filas, columnas y todas las celdas."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["BD_PRODUCTOS"]
    filas = [tuple(f) for f in ws.iter_rows(values_only=True)]
    dims = (ws.max_row, ws.max_column)
    wb.close()
    return dims[0], dims[1], filas


def _verificar(referencia: Path, candidato: Path) -> list[str]:
    """`candidato` debe ser `referencia` con las referencias colgantes quitadas
    y NADA más."""
    problemas: list[str] = []
    if candidato.suffix != ".xlsm":
        problemas.append(f"La extension no es .xlsm: {candidato.suffix}")
    try:
        with zipfile.ZipFile(candidato) as z, zipfile.ZipFile(referencia) as zr:
            if z.testzip() is not None:
                problemas.append("El ZIP tiene entradas corruptas.")
            nombres, nombres_ref = set(z.namelist()), set(zr.namelist())
            if nombres != nombres_ref:
                problemas.append(
                    f"Cambio la composicion de partes: +{sorted(nombres - nombres_ref)} "
                    f"-{sorted(nombres_ref - nombres)}"
                )
            if "macroEnabled.main+xml" not in z.read("[Content_Types].xml").decode("utf-8"):
                problemas.append("El libro dejo de ser macroEnabled (.xlsm).")
            for parte in PARTES_INTOCABLES:
                if parte in nombres_ref and zr.read(parte) != z.read(parte):
                    problemas.append(f"La parte protegida {parte} cambio.")
                if parte in nombres_ref and parte not in nombres:
                    problemas.append(f"Desaparecio la parte protegida {parte}.")
    except (zipfile.BadZipFile, OSError) as exc:
        problemas.append(f"No se pudo abrir como ZIP: {exc}")
        return problemas

    colgantes = xlsx_package.referencias_colgantes(candidato)
    if colgantes:
        problemas.append("Siguen habiendo referencias colgantes: " + "; ".join(colgantes))
    forma = xlsx_package.incompatibilidades_de_forma(candidato)
    if forma:
        problemas.append("Forma que Power Query rechaza: " + "; ".join(forma))

    try:
        f_ref, c_ref, celdas_ref = _celdas(referencia)
        f_can, c_can, celdas_can = _celdas(candidato)
    except Exception as exc:  # noqa: BLE001
        problemas.append(f"No se pudo leer BD_PRODUCTOS con openpyxl: {exc}")
        return problemas
    if (f_ref, c_ref) != (f_can, c_can):
        problemas.append(f"Dimensiones distintas: {f_ref}x{c_ref} -> {f_can}x{c_can}")
    if celdas_ref != celdas_can:
        distintas = [i + 1 for i, (a, b) in enumerate(zip(celdas_ref, celdas_can)) if a != b]
        problemas.append(f"Celdas distintas en {len(distintas)} filas (primeras: {distintas[:10]})")
    return problemas


# --------------------------------------------------------------------------
# Modos
# --------------------------------------------------------------------------

def analizar(settings) -> int:
    destino = settings.EXCEL_PATH
    print("=" * 78)
    print("ANALISIS (solo lectura) --", destino)
    print("=" * 78)
    if not destino.exists():
        print("  ERROR: el archivo no existe.")
        return 2

    colgantes = xlsx_package.referencias_colgantes(destino)
    forma = xlsx_package.incompatibilidades_de_forma(destino)
    with zipfile.ZipFile(destino) as z:
        nombres = z.namelist()
        integro = z.testzip()
    print(f"  sha256 actual : {integrity_service.compute_sha256(destino)}")
    print(f"  tamano        : {destino.stat().st_size} bytes")
    print(f"  modificado    : {datetime.fromtimestamp(destino.stat().st_mtime):%Y-%m-%d %H:%M:%S}")
    print(f"  entradas ZIP  : {len(nombres)}   CRC integro: {integro is None}")
    print(f"  vbaProject.bin: {'presente' if 'xl/vbaProject.bin' in nombres else 'AUSENTE'}")
    print()
    if forma:
        print(f"  FORMA INCOMPATIBLE ({len(forma)}) -- Power Query rechaza el libro:")
        for f in forma:
            print("   -", f)
        print()
    if not colgantes:
        print("  REFERENCIAS COLGANTES: ninguna.")
        if not forma:
            print("  No hay nada que reparar.")
            return 0
        print("  Reparar aqui exige reponer la FORMA textual desde bytes de Excel,")
        print("  no solo reensamblar: ver docs/XML_WRITER_PROTOTYPE.md seccion 14.")
        return 1
    print(f"  REFERENCIAS COLGANTES ({len(colgantes)}) -- Power Query rechaza el libro:")
    for c in colgantes:
        print("   -", c)
    print()
    print("  La reparacion quitaria EXACTAMENTE esas referencias y dejaria el")
    print("  resto de las entradas byte a byte. Datos, formulas y VBA intactos.")
    return 1


def elegir_referencia(settings) -> Path:
    """Respaldo más reciente cuyo `[Content_Types].xml` tiene la forma que
    Power Query acepta. De ahí salen los bytes buenos: no se inventan."""
    candidatos = sorted(
        backup_service.list_backups(settings.BACKUP_DIR),
        key=lambda p: p.stat().st_mtime, reverse=True,
    )
    for p in candidatos:
        try:
            if not xlsx_package.incompatibilidades_de_forma(p):
                return p
        except (zipfile.BadZipFile, OSError, KeyError):
            continue
    raise RuntimeError("Ningun respaldo tiene una forma de [Content_Types].xml aceptable.")


def content_types_con_forma_buena(destino: Path, referencia: Path) -> bytes:
    """`[Content_Types].xml` de `referencia` (bytes originales de Excel),
    recortado a las partes que existen en `destino`.

    Se exige que el resultado declare EXACTAMENTE los mismos content types
    que el destino: esta operacion corrige la FORMA, nunca el contenido.
    """
    with zipfile.ZipFile(destino) as z:
        partes_finales = set(z.namelist())
        ct_actual = z.read(xlsx_package.CONTENT_TYPES)
    with zipfile.ZipFile(referencia) as z:
        ct_referencia = z.read(xlsx_package.CONTENT_TYPES)

    ct_bueno = xlsx_package._limpiar_content_types(ct_referencia, partes_finales)

    import xml.etree.ElementTree as ET
    def declaraciones(data: bytes):
        return sorted((e.tag, tuple(sorted(e.attrib.items()))) for e in ET.fromstring(data))
    if declaraciones(ct_bueno) != declaraciones(ct_actual):
        raise RuntimeError(
            "El [Content_Types].xml de la referencia no declara lo mismo que el del destino: "
            "esta operacion solo puede corregir la forma, no el contenido."
        )
    return ct_bueno


def ejecutar(settings, usuario: str, *, reponer_forma: bool = False,
             referencia: Path | None = None) -> int:
    destino = settings.EXCEL_PATH
    operation_id = lock_service.new_operation_id()
    inicio = _ahora()
    modo = MODO_FORMA if reponer_forma else MODO

    print("=" * 78)
    print(f"REPARACION PRODUCTIVA ({modo}) -- operacion {operation_id}")
    print("=" * 78)
    print(f"  destino : {destino}")
    print(f"  usuario : {usuario}")
    print()

    # --- 1. Barreras previas -------------------------------------------------
    _log("1/12 Validando el destino con production_path_guard ...")
    production_path_guard.validate_write_target(destino, settings, operation=modo)
    if settings.LEGACY_EXCEL_PATH and production_path_guard.is_same_path(destino, settings.LEGACY_EXCEL_PATH):
        print("  ABORTADO: el destino es el archivo LEGACY.")
        return 2
    _log("      destino aceptado")

    _log("2/12 Comprobando que no haya una operacion pendiente de reconciliacion ...")
    with history_db.session(settings.META_DB_PATH) as conn:
        marcador = history_db.get_latest_reconciliation_marker(conn, str(destino))
    if marcador is not None and marcador["estado"] == "UNCERTAIN_REQUIRES_RECONCILIATION":
        print(f"  ABORTADO: la operacion {marcador['operation_id']} quedo incierta y sin reconciliar.")
        return 2
    _log("      sin reconciliaciones pendientes")

    _log("3/12 Confirmando que hay algo que reparar ...")
    colgantes = xlsx_package.referencias_colgantes(destino)
    forma = xlsx_package.incompatibilidades_de_forma(destino)
    replacements: dict[str, bytes] = {}
    if reponer_forma:
        if not forma:
            print("  ABORTADO: la forma de [Content_Types].xml ya es aceptable. No se toca nada.")
            return 0
        for f in forma:
            _log("      forma:", f)
        referencia = referencia or elegir_referencia(settings)
        _log("      referencia de forma buena:", str(referencia))
        replacements[xlsx_package.CONTENT_TYPES] = content_types_con_forma_buena(destino, referencia)
        _log("      [Content_Types].xml repuesto: %d bytes"
             % len(replacements[xlsx_package.CONTENT_TYPES]))
    else:
        if not colgantes:
            print("  ABORTADO: no hay referencias colgantes.")
            if forma:
                print("  Hay un problema de FORMA. Usa --reponer-forma.")
            return 0
        for c in colgantes:
            _log("      colgante:", c)

    hash_previo = integrity_service.compute_sha256(destino)
    _log("4/12 Hash previo registrado", hash_previo)

    # --- 2. Lock: bloquea las escrituras del backend sobre este archivo -------
    _log("5/12 Adquiriendo lock ...")
    lock_service.acquire(
        settings.LOCK_DIR, destino, operation_id=operation_id, user=usuario,
        source_hash=hash_previo, ttl_seconds=max(settings.LOCK_EXPIRE_SECONDS, 900),
    )
    _log("      lock adquirido")

    backup = None
    temporal = None
    reemplazado = False
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.create_operation(
                conn, operation_id=operation_id, batch_id=operation_id, preview_id=None,
                usuario=usuario, modo=modo, inicio=inicio, estado="LOCK_ACQUIRED",
                source_path=str(destino), source_hash_before=hash_previo,
                dry_run=0, write_enabled=1, replacement_performed=0, rollback_performed=0,
            )
            history_db.record_event(conn, operation_id, _ahora(), "LOCK_ACQUIRED")

        # --- 3. Respaldo verificado ------------------------------------------
        _log("6/12 Creando respaldo ...")
        backup = backup_service.create_backup(destino, settings.BACKUP_DIR)
        hash_backup = integrity_service.compute_sha256(backup.backup_path)
        if hash_backup != hash_previo:
            raise RuntimeError("El respaldo NO coincide con el origen -- se aborta sin tocar el destino.")
        if zipfile.ZipFile(backup.backup_path).testzip() is not None:
            raise RuntimeError("El respaldo no es un ZIP integro -- se aborta.")
        _log("      respaldo verificado", str(backup.backup_path))
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado="BACKUP_CREATED",
                                        backup_path=str(backup.backup_path))
            history_db.record_event(conn, operation_id, _ahora(), "BACKUP_CREATED",
                                    {"detalle": str(backup.backup_path)})

        # --- 4. Temporal en el MISMO recurso SMB -----------------------------
        settings.TEMP_DIR.mkdir(parents=True, exist_ok=True)
        temporal = settings.TEMP_DIR / f"reparacion_opc_tmp_{datetime.now():%Y%m%d_%H%M%S}.xlsm"
        _log("7/12 Reensamblando sobre un temporal ...", str(temporal))
        t0 = time.time()
        ajustadas = xlsx_package.build_package_with_replacements(destino, temporal, replacements)
        _log(f"      temporal escrito en {time.time() - t0:.1f}s; partes saneadas: {sorted(ajustadas | set(replacements))}")
        tocadas = ajustadas | set(replacements)
        if not tocadas:
            raise RuntimeError("El reensamblado no cambio ninguna parte -- se aborta por incoherencia.")
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado="TEMP_CREATED", temp_path=str(temporal))
            history_db.record_event(conn, operation_id, _ahora(), "TEMP_CREATED", {"detalle": str(temporal)})

        # --- 5. Verificacion del temporal contra el RESPALDO ------------------
        _log("8/12 Verificando el temporal celda a celda contra el respaldo ...")
        problemas = _verificar(backup.backup_path, temporal)
        if problemas:
            raise RuntimeError("Verificacion del temporal FALLIDA:\n   - " + "\n   - ".join(problemas))
        _log("      temporal verificado (celdas, VBA y partes protegidas identicas)")
        hash_temporal = integrity_service.compute_sha256(temporal)
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado="READY_TO_REPLACE")
            history_db.record_event(conn, operation_id, _ahora(), "TEMP_VERIFIED")
            history_db.record_event(conn, operation_id, _ahora(), "READY_TO_REPLACE")

        # --- 6. Reemplazo atomico (revalida el hash del destino) --------------
        _log("9/12 Reemplazo atomico ...")
        rep = replace_service.atomic_replace(
            temp_path=temporal, destination=destino,
            expected_destination_hash=hash_previo, expected_temp_hash=hash_temporal,
        )
        reemplazado = True
        _log("      reemplazado", f"{rep.previous_hash[:16]}... -> {rep.new_hash[:16]}...")

        # --- 7. Verificacion posterior ---------------------------------------
        _log("10/12 Verificacion posterior sobre el archivo productivo ...")
        problemas = _verificar(backup.backup_path, destino)
        if problemas:
            raise RuntimeError("Verificacion POSTERIOR fallida:\n   - " + "\n   - ".join(problemas))
        _log("      verificacion posterior OK; colgantes:",
             str(xlsx_package.referencias_colgantes(destino) or "ninguna"))

        hash_posterior = integrity_service.compute_sha256(destino)
        _log("11/12 Hash posterior", hash_posterior)

        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(
                conn, operation_id, estado="COMPLETED", fin=_ahora(),
                source_hash_after=hash_posterior, replacement_performed=1,
            )
            for estado in ("REPLACED", "POST_VALIDATION_PASSED", "COMPLETED"):
                history_db.record_event(conn, operation_id, _ahora(), estado)
        _log("12/12 Historial registrado", modo)

        print()
        print("=" * 78)
        print("REPARACION COMPLETADA")
        print("=" * 78)
        print(f"  operacion     : {operation_id}")
        print(f"  hash previo   : {hash_previo}")
        print(f"  hash posterior: {hash_posterior}")
        print(f"  respaldo      : {backup.backup_path}")
        print(f"  partes saneadas: {sorted(tocadas)}")
        print()
        print("  Siguiente: reinicia el backend (invalida las cachés en memoria) y")
        print("  vuelve a ejecutar el paso Origen de Power Query.")
        print("  Rollback inmediato disponible:")
        print(f"        python scripts/reparar_referencias_opc.py --rollback {operation_id}")
        return 0

    except replace_service.ReplaceUncertainError as exc:
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado="UNCERTAIN_REQUIRES_RECONCILIATION",
                                        fin=_ahora(), error=str(exc))
            history_db.record_event(conn, operation_id, _ahora(), "UNCERTAIN_REQUIRES_RECONCILIATION")
        print(f"\n  RESULTADO INCIERTO -- NO se reintenta automaticamente: {exc}")
        print(f"  Respaldo conservado: {backup.backup_path if backup else '(no creado)'}")
        return 3

    except Exception as exc:  # noqa: BLE001
        print(f"\n  FALLO: {exc}")
        estado = "FAILED"
        if reemplazado and backup is not None:
            print("  Intentando rollback desde el respaldo ...")
            try:
                replace_service.rollback_from_backup(
                    destination=destino, backup_path=backup.backup_path,
                    expected_backup_hash=integrity_service.compute_sha256(backup.backup_path),
                )
                estado = "ROLLED_BACK"
                print("  Rollback COMPLETADO: el archivo productivo volvio a su estado previo.")
            except Exception as exc2:  # noqa: BLE001
                print(f"  ROLLBACK FALLIDO: {exc2}")
                estado = "UNCERTAIN_REQUIRES_RECONCILIATION"
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado=estado, fin=_ahora(), error=str(exc),
                                        rollback_performed=1 if estado == "ROLLED_BACK" else 0)
            history_db.record_event(conn, operation_id, _ahora(), estado)
        return 2

    finally:
        if temporal is not None and temporal.exists():
            temporal.unlink()
            _log("Temporal eliminado")
        lock_service.release(settings.LOCK_DIR, destino, operation_id)
        _log("Lock liberado")


def rollback(settings, operation_id: str) -> int:
    destino = settings.EXCEL_PATH
    with history_db.session(settings.META_DB_PATH) as conn:
        op = history_db.get_operation(conn, operation_id)
    if op is None:
        print(f"  No existe la operacion {operation_id}.")
        return 2
    backup_path = Path(op["backup_path"]) if op["backup_path"] else None
    if backup_path is None or not backup_path.exists():
        print(f"  La operacion {operation_id} no tiene un respaldo accesible: {backup_path}")
        return 2

    print("=" * 78)
    print(f"ROLLBACK -- operacion {operation_id}")
    print("=" * 78)
    print(f"  destino : {destino}")
    print(f"  respaldo: {backup_path}")
    hash_backup = integrity_service.compute_sha256(backup_path)
    if op["source_hash_before"] and hash_backup != op["source_hash_before"]:
        print("  ABORTADO: el respaldo no coincide con el hash previo registrado.")
        return 2
    if zipfile.ZipFile(backup_path).testzip() is not None:
        print("  ABORTADO: el respaldo no es un ZIP integro.")
        return 2

    resultado = replace_service.rollback_from_backup(
        destination=destino, backup_path=backup_path, expected_backup_hash=hash_backup,
    )
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_operation(conn, operation_id, estado="ROLLED_BACK", fin=_ahora(),
                                    rollback_performed=1)
        history_db.record_event(conn, operation_id, _ahora(), "ROLLED_BACK")
    print(f"  Restaurado. hash actual: {resultado.restored_hash}")
    if resultado.evidence_path is not None:
        print(f"  Evidencia del estado defectuoso: {resultado.evidence_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--analizar", action="store_true", help="solo lectura, no modifica nada")
    grupo.add_argument("--ejecutar", action="store_true", help="repara el XLSM productivo")
    grupo.add_argument("--reponer-forma", action="store_true", dest="reponer_forma",
                       help="corrige SOLO la forma textual de [Content_Types].xml")
    grupo.add_argument("--rollback", metavar="OPERATION_ID", help="restaura desde el respaldo de esa operacion")
    parser.add_argument("--usuario", default=None)
    parser.add_argument("--referencia", default=None, type=Path,
                        help="paquete del que tomar los bytes buenos de [Content_Types].xml "
                             "(por defecto, el respaldo mas reciente con forma aceptable)")
    args = parser.parse_args()

    settings = get_settings()
    if args.analizar:
        return analizar(settings)
    if args.rollback:
        return rollback(settings, args.rollback)
    if not args.usuario:
        print("  --ejecutar/--reponer-forma requieren --usuario NOMBRE (queda en el historial).")
        return 2
    return ejecutar(settings, args.usuario,
                    reponer_forma=args.reponer_forma, referencia=args.referencia)


if __name__ == "__main__":
    raise SystemExit(main())
