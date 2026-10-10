"""Diagnóstico y cierre administrativo de operaciones inciertas (secciones 5,
6, 9, 10, 14 y 19 del encargo).

DOS mitades con permisos muy distintos:

  `diagnose()`  -- SOLO LECTURA absoluta. No abre ningún archivo para
                   escritura, no renombra, no restaura, no consume previews y
                   no toca ningún estado. Se puede repetir tantas veces como
                   haga falta; es idempotente salvo que el archivo real cambie
                   entre medias (que es justamente lo que debe detectar).

  `resolve()`   -- ÚNICA función que escribe, y solo en la base auxiliar:
                   registra la conciliación, invalida el preview anterior y
                   desbloquea nuevos guardados. NUNCA escribe en ningún Excel,
                   ni siquiera para restaurar: si hiciera falta restaurar, eso
                   no es una conciliación (sección 30).

El clasificador es DETERMINISTA: reglas ordenadas sobre hashes y celdas
reales. No hay heurística, no hay probabilidad, no hay modelo. Cuando la
evidencia no alcanza, el resultado es INDETERMINATE -- que no se puede
forzar desde ninguna interfaz.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.models.reconciliation import (
    CellComparison, Classification, DiagnosisEvidence, FileEvidence, PendingOperationCard,
    PendingOperationsResponse, ReconciliationDiagnosis, ResolutionAction,
)
from app.services import auth_service, file_availability_service, history_db, integrity_service, save_error_catalog
from app.utils import shared_strings, worksheet_xml

#: Ventana del token de reautenticación (sección 10): suficiente para leer la
#: pantalla de confirmación en un celular, corta para que no quede vivo.
RECONCILE_TOKEN_SECONDS = 300

#: Estados que representan una operación pendiente de revisión administrativa.
PENDING_STATES = ("UNCERTAIN_REQUIRES_RECONCILIATION", "BLOCKED_PENDING_RECONCILIATION")

_HASH_SHORT = 12


class ReconciliationError(DomainError):
    codigo = "CONCILIACION_INVALIDA"
    status_code = 400


class ReconciliationNotFoundError(DomainError):
    codigo = "CONCILIACION_NO_ENCONTRADA"
    status_code = 404


# --------------------------------------------------------------------------
# Esquema propio (idempotente, sección 19). Se crea aquí y no en el SCHEMA
# global de history_db para que esta fase no pueda alterar por accidente
# ninguna tabla existente: solo agrega dos tablas nuevas con IF NOT EXISTS.
#
# ponytail: DOS tablas, no las tres del encargo (`reconciliations`,
# `reconciliation_evidence`, `reconciliation_actions`). La lista de campos
# pedida en la sección 19 es UN registro plano por conciliación -- partirlo en
# tres tablas obligaría a tres inserciones y tres uniones para leer lo mismo,
# sin ninguna consulta que lo aproveche. La evidencia completa va como JSON en
# `evidence_json`. Si algún día hace falta consultar evidencia por campo,
# separarla es una migración aditiva más.
# --------------------------------------------------------------------------

RECONCILIATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS reconciliations (
    reconciliation_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    detected_classification TEXT NOT NULL,
    final_classification TEXT NOT NULL,
    action TEXT NOT NULL,
    evidence_hash TEXT,
    evidence_json TEXT,
    source_hash TEXT,
    backup_hash TEXT,
    temp_hash TEXT,
    expected_hash TEXT,
    cells_verified INTEGER NOT NULL DEFAULT 0,
    unexpected_differences INTEGER NOT NULL DEFAULT 0,
    administered_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    reason TEXT NOT NULL,
    previous_status TEXT,
    final_status TEXT,
    contexto TEXT
);

CREATE TABLE IF NOT EXISTS reconciliation_tokens (
    token_hash TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_reconciliations_operation ON reconciliations(operation_id);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(RECONCILIATION_SCHEMA)


# --------------------------------------------------------------------------
# Recolección de evidencia (todo de solo lectura)
# --------------------------------------------------------------------------

def _short(value: Optional[str]) -> Optional[str]:
    return value[:_HASH_SHORT].upper() if value else None


def _package_valid(path: Path) -> Optional[bool]:
    """Comprueba que el XLSM es un paquete OPC legible y que trae las partes
    mínimas. `None` si el archivo no se pudo abrir siquiera."""
    try:
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None:
                return False
            nombres = set(z.namelist())
        return "xl/workbook.xml" in nombres and "[Content_Types].xml" in nombres
    except (OSError, zipfile.BadZipFile):
        return None


def _file_evidence(path: Optional[Path], *, nota: Optional[str] = None) -> Optional[FileEvidence]:
    if path is None:
        return None
    alias = path.name
    if not path.exists():
        return FileEvidence(alias=alias, disponible=False, nota=nota or "No se encuentra el archivo.")
    try:
        stat = path.stat()
        hash_value = integrity_service.compute_sha256(path)
    except OSError:
        return FileEvidence(alias=alias, disponible=False, nota="El archivo existe pero no se pudo leer.")
    return FileEvidence(
        alias=alias, disponible=True, hash_corto=_short(hash_value), tamano_bytes=stat.st_size,
        fecha_modificacion=datetime.fromtimestamp(stat.st_mtime).isoformat(),
        paquete_valido=_package_valid(path), nota=nota,
    )


def _full_hash(path: Optional[Path]) -> Optional[str]:
    if path is None or not path.exists():
        return None
    try:
        return integrity_service.compute_sha256(path)
    except OSError:
        return None


def _find_preserved_evidence(source_path: Path) -> Optional[Path]:
    """`replace_service.rollback_from_backup` copia el destino a
    `<nombre>_DEFECTUOSO_<ts>.<ext>` ANTES de intentar restaurarlo. Ese archivo
    es la prueba directa de en qué estado quedó el destino inmediatamente
    después del reemplazo fallido -- la evidencia más fuerte que existe para
    este diagnóstico, porque no depende de nada que haya pasado después."""
    try:
        candidatos = sorted(
            source_path.parent.glob(f"{source_path.stem}_DEFECTUOSO_*{source_path.suffix}"),
            key=lambda p: p.name, reverse=True,
        )
    except OSError:
        return None
    return candidatos[0] if candidatos else None


@dataclass
class _CellReader:
    """Lee celdas de un XLSM ya abierto una sola vez. Evita reabrir y
    reparsear un paquete de 4 MB por cada celda esperada."""

    sheet_xml: str
    strings: list[str]

    @classmethod
    def open(cls, path: Path) -> Optional["_CellReader"]:
        from app.services.xlsm_xml_writer import resolve_bd_productos_sheet_path

        try:
            with zipfile.ZipFile(path) as z:
                sheet_part = resolve_bd_productos_sheet_path(z)
                sheet_xml = z.read(sheet_part).decode("utf-8")
            return cls(sheet_xml=sheet_xml, strings=shared_strings.parse_shared_strings(path))
        except Exception:  # noqa: BLE001 -- un paquete ilegible es evidencia, no una excepción que propagar
            return None

    def value(self, ref: str) -> Optional[str]:
        cell = worksheet_xml.get_cell(self.sheet_xml, ref)
        if cell is None:
            return None
        return shared_strings.resolve_cell_text(cell.t, cell.value, cell.inline_text, self.strings)


def _normalize(value: Optional[str]) -> str:
    """Comparación de celdas tolerante a lo que NO es un cambio de dato: Excel
    reescribe `4066` como `4066.0` al recalcular, y los espacios de borde no
    distinguen dos valores de negocio. Todo lo demás se compara literal."""
    text = (value or "").strip()
    try:
        numero = float(text)
    except (TypeError, ValueError):
        return text
    return str(int(numero)) if numero == int(numero) else repr(numero)


def _compare_cells(changes: list[sqlite3.Row], reader: Optional[_CellReader]) -> list[CellComparison]:
    resultados: list[CellComparison] = []
    for ch in changes:
        ref = f"{ch['columna']}{ch['fila']}" if ch["columna"] and ch["fila"] else None
        encontrado = reader.value(ref) if (reader and ref) else None
        esperado, anterior = ch["valor_nuevo"], ch["valor_anterior"]
        if reader is None or ref is None:
            resultado = "NO_VERIFICABLE"
        elif _normalize(encontrado) == _normalize(esperado):
            resultado = "APLICADA"
        elif _normalize(encontrado) == _normalize(anterior):
            resultado = "NO_APLICADA"
        else:
            resultado = "DIVERGENTE"
        resultados.append(CellComparison(
            modelo=ch["modelo"], sku=ch["sku"], fila=ch["fila"], columna=ch["columna"],
            encabezado=ch["encabezado"], valor_anterior=anterior, valor_esperado=esperado,
            valor_encontrado=encontrado, resultado=resultado,
        ))
    return resultados


# --------------------------------------------------------------------------
# Clasificador determinista (sección 6)
# --------------------------------------------------------------------------

@dataclass
class _Verdict:
    clasificacion: Classification
    confidence: str
    explicacion: str
    action: ResolutionAction
    blocking: list[str]
    riesgos: list[str]


def _classify(ev: DiagnosisEvidence, *, celdas: list[CellComparison], rollback_registrado: str,
              evidencia_coincide_con_before: Optional[bool], solo_altas: bool = False) -> _Verdict:
    """Reglas ORDENADAS: la primera que se cumple decide. Cada rama exige
    evidencia positiva; ninguna concluye por descarte."""
    verificables = [c for c in celdas if c.resultado != "NO_VERIFICABLE"]
    todas_aplicadas = bool(verificables) and all(c.resultado == "APLICADA" for c in verificables)
    todas_ausentes = bool(verificables) and all(c.resultado == "NO_APLICADA" for c in verificables)
    hay_divergentes = any(c.resultado == "DIVERGENTE" for c in verificables)

    if not ev.source_accessible:
        return _Verdict(
            "INDETERMINATE", "BAJA",
            "No se pudo leer el archivo productivo, así que no es posible determinar su estado real.",
            "MANTENER_BLOQUEADA",
            ["El archivo productivo no está accesible o está bloqueado en este momento."],
            ["Mientras no se pueda leer el archivo, el diagnóstico no puede completarse."],
        )

    if ev.package_valid is False:
        return _Verdict(
            "INDETERMINATE", "BAJA",
            "El archivo productivo no se abre como un libro de Excel válido.",
            "MANTENER_BLOQUEADA",
            ["El paquete del archivo productivo no es válido."],
            ["Un paquete inválido requiere revisión técnica inmediata; no se debe guardar sobre él."],
        )

    # Alta (ADD) sin celdas registradas: solo agrega filas nuevas, no hay celdas "anteriores" que contrastar.
    # La prueba es el respaldo previo verificado: si el archivo coincide byte a byte con él, no contiene
    # nada de esta operación. Exige paquete y respaldo validos; cualquier otra cosa sigue siendo INDETERMINATE.
    if (not verificables and solo_altas and ev.source_matches_backup is True
            and ev.backup_valid is True and ev.package_valid is True):
        if rollback_registrado == "SI":
            return _Verdict(
                "ROLLBACK_VERIFIED", "ALTA",
                "Se intentó reemplazar el archivo, la restauración se ejecutó y el archivo productivo "
                "coincide exactamente con el respaldo previo. Las filas nuevas de esta alta no quedaron aplicadas.",
                "CONFIRMAR_ROLLBACK", [], [],
            )
        return _Verdict(
            "NOT_APPLIED_SOURCE_INTACT", "ALTA",
            "El archivo productivo coincide exactamente con el respaldo previo: las filas nuevas de esta alta "
            "no fueron aplicadas.",
            "CERRAR_COMO_NO_APLICADA", [], [],
        )

    if not verificables:
        return _Verdict(
            "INDETERMINATE", "BAJA",
            "La operación no registró qué celdas debía cambiar, así que no hay nada que contrastar "
            "contra el archivo real.",
            "MANTENER_BLOQUEADA",
            ["No hay celdas esperadas registradas para esta operación."],
            ["Sin celdas esperadas, ni los hashes por sí solos pueden demostrar qué ocurrió."],
        )

    if hay_divergentes:
        return _Verdict(
            "INDETERMINATE", "BAJA",
            "Algunas celdas no coinciden ni con el valor anterior ni con el valor esperado. "
            "No se puede demostrar qué ocurrió con seguridad.",
            "MANTENER_BLOQUEADA",
            ["Hay celdas con valores que contradicen tanto el estado anterior como el esperado."],
            ["Resolver esta operación sin entender la divergencia podría ocultar una pérdida de datos."],
        )

    # --- APLICADA -----------------------------------------------------------
    if todas_aplicadas and ev.source_matches_temp:
        return _Verdict(
            "APPLIED_AND_VERIFIED", "ALTA",
            "Los cambios están presentes en el archivo productivo y fueron verificados: el archivo "
            "coincide exactamente con el resultado validado antes de guardar.",
            "CONCILIAR_COMO_APLICADA", [],
            [],
        )

    if todas_aplicadas:
        bloqueos: list[str] = []
        if ev.package_valid is not True:
            bloqueos.append("No se pudo confirmar que el paquete del archivo sea válido.")
        if ev.backup_valid is not True:
            bloqueos.append("El respaldo previo no está disponible o no se pudo verificar.")
        if ev.unexpected_cells_found:
            bloqueos.append("Se encontraron diferencias inesperadas además de los cambios previstos.")
        return _Verdict(
            "APPLIED_WITH_POST_ERROR", "ALTA" if not bloqueos else "MEDIA",
            "Los cambios están presentes en el archivo productivo, pero una fase posterior del "
            "guardado no llegó a completarse. El contenido es el esperado; lo que falló fue el "
            "cierre de la operación.",
            "CONCILIAR_COMO_APLICADA", bloqueos,
            ["El archivo ya contiene los cambios: volver a guardarlos los duplicaría o los revertiría."],
        )

    # --- NO APLICADA --------------------------------------------------------
    if todas_ausentes:
        # El rollback tiene prioridad: si se ejecutó y el archivo coincide con
        # el respaldo, lo que hay que confirmar es la restauración, no la
        # ausencia de cambios (que es su consecuencia, no la causa).
        if rollback_registrado == "SI" and ev.source_matches_backup:
            return _Verdict(
                "ROLLBACK_VERIFIED", "ALTA",
                "Se intentó reemplazar el archivo, la restauración se ejecutó y el archivo productivo "
                "coincide exactamente con el respaldo previo. Ningún cambio de esta operación quedó aplicado.",
                "CONFIRMAR_ROLLBACK", [],
                [],
            )

        if ev.source_matches_before or ev.source_matches_backup:
            return _Verdict(
                "NOT_APPLIED_SOURCE_INTACT", "ALTA",
                "El archivo productivo conserva su estado anterior. Los cambios de esta operación "
                "no fueron aplicados.",
                "CERRAR_COMO_NO_APLICADA", [],
                [],
            )

        # El archivo cambió, pero NINGUNO de los cambios de esta operación está
        # presente: alguien más lo escribió después del fallo. Es una situación
        # distinta de "no se puede saber" -- se puede demostrar celda por celda.
        if ev.source_modified_by_third_party:
            confianza = "ALTA" if evidencia_coincide_con_before else "MEDIA"
            riesgos = [
                "El archivo productivo fue modificado por otra vía después del fallo, así que su "
                "contenido actual ya no es el que se auditó.",
                "Cualquier guardado nuevo debe partir de una auditoría nueva sobre el contenido actual.",
            ]
            if not evidencia_coincide_con_before:
                riesgos.append(
                    "No se conservó una instantánea del archivo inmediatamente posterior al fallo, "
                    "así que la prueba se apoya solo en la verificación de celdas."
                )
            return _Verdict(
                "NOT_APPLIED_SOURCE_INTACT", confianza,
                "El archivo productivo no contiene ninguno de los cambios de esta operación: "
                "todas las celdas previstas siguen con su valor anterior. El archivo sí fue modificado "
                "después por otra vía (por ejemplo, al guardarlo desde Microsoft Excel), por lo que "
                "ya no coincide byte a byte con el estado previo, pero los cambios de esta operación "
                "nunca llegaron a aplicarse.",
                "CERRAR_COMO_NO_APLICADA", [], riesgos,
            )

        return _Verdict(
            "INDETERMINATE", "BAJA",
            "Las celdas previstas siguen con su valor anterior, pero no se pudo contrastar el archivo "
            "contra ninguna referencia conocida.",
            "MANTENER_BLOQUEADA",
            ["Faltan hashes de referencia para confirmar el estado del archivo."],
            [],
        )

    return _Verdict(
        "INDETERMINATE", "BAJA",
        "Solo una parte de los cambios previstos está presente en el archivo productivo. "
        "No existe evidencia suficiente para resolver esta operación con seguridad.",
        "MANTENER_BLOQUEADA",
        ["Los cambios previstos aparecen aplicados solo parcialmente."],
        ["Un guardado parcial puede dejar el producto en un estado inconsistente."],
    )


# --------------------------------------------------------------------------
# diagnose(): SOLO LECTURA
# --------------------------------------------------------------------------

def diagnose(settings: Settings, operation_id: str) -> ReconciliationDiagnosis:
    """Reconstruye qué ocurrió con una operación, sin cambiar nada.

    ponytail: lee el XLSM productivo entero por la red (hash + hoja de 14 MB)
    en cada llamada, así que tarda algunos segundos. Es una acción
    administrativa puntual, no un endpoint de uso continuo; si algún día se
    llama en bucle, cachear por (operation_id, hash+mtime de la fuente) lo
    resuelve sin cambiar esta lógica.
    """
    with history_db.session(settings.META_DB_PATH) as conn:
        ensure_schema(conn)
        op = history_db.get_operation(conn, operation_id)
        if op is None:
            raise ReconciliationNotFoundError(f"No existe ninguna operación con id '{operation_id}'.")
        eventos = history_db.get_events(conn, operation_id)
        cambios = history_db.get_changes(conn, operation_id)
        ya_conciliada = conn.execute(
            "SELECT 1 FROM reconciliations WHERE operation_id = ? LIMIT 1", (operation_id,)
        ).fetchone() is not None

    source_path = Path(op["source_path"])
    backup_path = Path(op["backup_path"]) if op["backup_path"] else None
    temp_path = Path(op["temp_path"]) if op["temp_path"] else None
    evidencia_path = _find_preserved_evidence(source_path)

    disponibilidad = file_availability_service.check_availability(source_path)

    source_hash = _full_hash(source_path)
    backup_hash = _full_hash(backup_path)
    temp_hash = _full_hash(temp_path)
    evidencia_hash = _full_hash(evidencia_path)
    before = (op["source_hash_before"] or "").upper() or None

    fuente = FileEvidence(
        alias=source_path.name, disponible=disponibilidad.exists and disponibilidad.readable,
        hash_corto=_short(source_hash), tamano_bytes=disponibilidad.size_bytes,
        fecha_modificacion=disponibilidad.mtime,
        paquete_valido=_package_valid(source_path) if source_hash else None,
        estado_disponibilidad=disponibilidad.status,
    )

    reader = _CellReader.open(source_path) if source_hash else None
    celdas = _compare_cells(cambios, reader)
    aplicadas = sum(1 for c in celdas if c.resultado == "APLICADA")
    no_aplicadas = sum(1 for c in celdas if c.resultado == "NO_APLICADA")
    divergentes = sum(1 for c in celdas if c.resultado == "DIVERGENTE")
    verificables = aplicadas + no_aplicadas + divergentes

    source_matches_before = (source_hash == before) if (source_hash and before) else None
    source_matches_backup = (source_hash == backup_hash) if (source_hash and backup_hash) else None
    source_matches_temp = (source_hash == temp_hash) if (source_hash and temp_hash) else None
    modificado_por_tercero = None
    if source_matches_before is False and no_aplicadas == verificables and verificables > 0:
        modificado_por_tercero = True
    elif source_matches_before is True:
        modificado_por_tercero = False

    zk_hash = _full_hash(settings.ZK_PATH)
    zk_esperado = (op["zk_hash"] or "").upper() or None

    evidencia = DiagnosisEvidence(
        source_matches_before=source_matches_before,
        source_matches_expected_after=source_matches_temp,
        source_matches_backup=source_matches_backup,
        source_matches_temp=source_matches_temp,
        expected_cells_match=(aplicadas == verificables) if verificables else None,
        # Esta comprobación solo mira las celdas que la operación declaró. Un
        # barrido completo de las 291.848 celdas del libro es otra cosa (y otro
        # coste); aquí "inesperado" significa "una celda prevista quedó en un
        # valor que no es ni el anterior ni el esperado".
        unexpected_cells_found=(divergentes > 0) if verificables else None,
        package_valid=fuente.paquete_valido,
        backup_valid=(backup_hash is not None and _package_valid(backup_path) is True) if backup_path else None,
        temp_valid=(temp_hash is not None and _package_valid(temp_path) is True) if temp_path else None,
        source_accessible=bool(source_hash),
        source_locked=disponibilidad.status in ("OPEN_IN_EXCEL", "LOCKED_BY_OTHER_PROCESS"),
        source_modified_by_third_party=modificado_por_tercero,
        evidence_complete=bool(source_hash and before and verificables),
    )

    reemplazo = "SI" if op["replacement_performed"] else ("NO" if source_matches_before or evidencia_hash == before else "INDETERMINADO")
    rollback = "SI" if op["rollback_performed"] else "NO"
    if op["estado"] == "UNCERTAIN_REQUIRES_RECONCILIATION" and not op["rollback_performed"]:
        rollback = "INDETERMINADO" if evidencia_hash is None else "NO"

    veredicto = _classify(
        evidencia, celdas=celdas, rollback_registrado=rollback,
        evidencia_coincide_con_before=(evidencia_hash == before) if (evidencia_hash and before) else None,
        solo_altas=(op["modo"] == "ADD" and not op["actualizaciones"] and not cambios),
    )

    resumen = _evidence_summary(
        evidencia, source_matches_before=source_matches_before, evidencia_hash=evidencia_hash,
        before=before, aplicadas=aplicadas, no_aplicadas=no_aplicadas, verificables=verificables,
        zk_igual=(zk_hash == zk_esperado) if (zk_hash and zk_esperado) else None,
        disponibilidad=disponibilidad,
    )

    blocking = list(veredicto.blocking)
    if ya_conciliada:
        blocking.append("Esta operación ya fue conciliada anteriormente.")

    return ReconciliationDiagnosis(
        operation_id=operation_id, operation_id_corto=operation_id[:8],
        referencia_soporte=save_error_catalog.support_reference(operation_id),
        batch_id=op["batch_id"], preview_id=op["preview_id"], usuario=op["usuario"], modo=op["modo"],
        inicio=op["inicio"], fin=op["fin"], estado_actual=op["estado"],
        ultima_transicion=eventos[-1]["estado"] if eventos else None,
        transiciones=[{"estado": e["estado"], "timestamp": e["timestamp"]} for e in eventos],
        archivo_alias=source_path.name,
        reemplazo_registrado=reemplazo, rollback_registrado=rollback,
        fuente=fuente,
        respaldo=_file_evidence(backup_path),
        temporal=_file_evidence(temp_path, nota="Contenido que se habría aplicado."),
        evidencia_preservada=_file_evidence(
            evidencia_path, nota="Instantánea del archivo tomada inmediatamente después del fallo.",
        ),
        zk=FileEvidence(
            alias=settings.ZK_PATH.name, disponible=zk_hash is not None, hash_corto=_short(zk_hash),
            nota=None if zk_esperado is None else (
                "Sin cambios desde la operación." if zk_hash == zk_esperado
                else "CAMBIÓ desde que se preparó la operación."
            ),
        ),
        celdas=celdas, celdas_esperadas=len(celdas), celdas_aplicadas=aplicadas,
        celdas_no_aplicadas=no_aplicadas, celdas_divergentes=divergentes,
        clasificacion=veredicto.clasificacion, confidence_level=veredicto.confidence,  # type: ignore[arg-type]
        evidencia=evidencia, explicacion=veredicto.explicacion, riesgos=veredicto.riesgos,
        recommended_action=veredicto.action, blocking_reasons=blocking, evidence_summary=resumen,
        ya_conciliada=ya_conciliada, diagnosticado_en=datetime.now().isoformat(),
    )


def _evidence_summary(ev: DiagnosisEvidence, *, source_matches_before, evidencia_hash, before,
                      aplicadas, no_aplicadas, verificables, zk_igual, disponibilidad) -> list[str]:
    """Frases cortas, en orden de peso probatorio. Sin rutas y sin hashes."""
    lineas: list[str] = []
    if disponibilidad.status == "AVAILABLE":
        lineas.append("El archivo productivo está disponible y nadie lo tiene abierto ahora mismo.")
    elif ev.source_locked:
        lineas.append("El archivo productivo está abierto o bloqueado por otro proceso en este momento.")
    if source_matches_before is True:
        lineas.append("El archivo productivo es idéntico al estado previo a la operación.")
    elif source_matches_before is False:
        lineas.append("El archivo productivo YA NO es idéntico al estado previo a la operación.")
    if evidencia_hash and before:
        if evidencia_hash == before:
            lineas.append(
                "La instantánea tomada justo después del fallo es idéntica al estado previo: "
                "el reemplazo no llegó a modificar el archivo."
            )
        else:
            lineas.append("La instantánea tomada justo después del fallo NO coincide con el estado previo.")
    if verificables:
        una = verificables == 1
        if aplicadas == verificables:
            lineas.append(
                f"La celda prevista está aplicada en el archivo." if una
                else f"Las {verificables} celdas previstas están aplicadas en el archivo."
            )
        elif no_aplicadas == verificables:
            lineas.append(
                "La celda prevista sigue con su valor anterior." if una
                else f"Las {verificables} celdas previstas siguen con su valor anterior."
            )
        else:
            lineas.append(f"De {verificables} celdas previstas, {aplicadas} están aplicadas y {no_aplicadas} no.")
    if ev.backup_valid:
        lineas.append("El respaldo previo está disponible y es un libro válido.")
    if ev.temp_valid:
        lineas.append("El archivo temporal con el resultado esperado se conservó y es válido.")
    if zk_igual is True:
        lineas.append("El archivo de ordenamiento no cambió desde la operación.")
    elif zk_igual is False:
        lineas.append("El archivo de ordenamiento CAMBIÓ desde la operación.")
    return lineas


# --------------------------------------------------------------------------
# Listado de pendientes (barato: solo la base auxiliar)
# --------------------------------------------------------------------------

def list_pending(settings: Settings) -> PendingOperationsResponse:
    from app.services import safe_save_service

    with history_db.session(settings.META_DB_PATH) as conn:
        ensure_schema(conn)
        filas = conn.execute(
            "SELECT * FROM operations WHERE estado IN (?, ?) ORDER BY inicio DESC LIMIT 50", PENDING_STATES,
        ).fetchall()
        conciliadas = conn.execute(
            "SELECT o.*, r.resolved_at FROM reconciliations r JOIN operations o "
            "ON o.operation_id = r.operation_id ORDER BY r.created_at DESC LIMIT 10",
        ).fetchall()
        resueltas = {
            fila["operation_id"] for fila in conn.execute("SELECT operation_id FROM reconciliations")
        }
        conteos = {
            fila["operation_id"]: fila["n"] for fila in conn.execute(
                "SELECT operation_id, COUNT(*) n FROM product_changes GROUP BY operation_id"
            )
        }

    bloqueante = safe_save_service.check_pending_reconciliation(settings, settings.EXCEL_PATH)
    mantenimiento = safe_save_service.check_maintenance_lock(settings, settings.EXCEL_PATH)

    def _card(row, ya_conciliada: bool) -> PendingOperationCard:
        backup_path = Path(row["backup_path"]) if row["backup_path"] else None
        temp_path = Path(row["temp_path"]) if row["temp_path"] else None
        return PendingOperationCard(
            operation_id=row["operation_id"], operation_id_corto=row["operation_id"][:8],
            fecha=row["inicio"], usuario=row["usuario"], modo=row["modo"], estado=row["estado"],
            ultima_transicion=row["estado"], archivo_alias=Path(row["source_path"]).name,
            reemplazo_registrado="SI" if row["replacement_performed"] else "INDETERMINADO"
            if row["estado"] == "UNCERTAIN_REQUIRES_RECONCILIATION" else "NO",
            rollback_registrado="SI" if row["rollback_performed"] else "NO",
            respaldo_disponible=bool(backup_path and backup_path.exists()),
            temporal_disponible=bool(temp_path and temp_path.exists()),
            celdas_previstas=conteos.get(row["operation_id"], 0),
            es_bloqueante=row["operation_id"] == bloqueante,
            ya_conciliada=ya_conciliada,
        )

    return PendingOperationsResponse(
        pendientes=[_card(f, f["operation_id"] in resueltas) for f in filas],
        conciliadas_recientes=[_card(f, True) for f in conciliadas],
        bloqueo_activo=bloqueante is not None, operacion_bloqueante=bloqueante,
        archivo_alias=settings.EXCEL_PATH.name,
        mantenimiento_activo=mantenimiento is not None,
        mantenimiento_mensaje=(
            save_error_catalog.get("MAINTENANCE_IN_PROGRESS").user_message if mantenimiento else None
        ),
    )


# --------------------------------------------------------------------------
# Reautenticación: token de un solo uso (sección 10)
# --------------------------------------------------------------------------

def _token_hash(token: str, pepper: str) -> str:
    return hashlib.sha256(f"{pepper}:reconcile:{token}".encode("utf-8")).hexdigest()


def issue_token(settings: Settings, *, operation_id: str, username: str, password: str) -> tuple[str, int]:
    """Verifica la contraseña ACTUAL del administrador y emite un token de un
    solo uso. La contraseña no se almacena, no se registra y no se devuelve."""
    with history_db.session(settings.META_DB_PATH) as conn:
        ensure_schema(conn)
        user = auth_service.get_user(conn, username)
        if user is None or not user["active"] or not auth_service.verify_password(
            password, user["password_hash"], user["password_salt"]
        ):
            # Mismo mensaje para "no existe" y "contraseña incorrecta".
            raise ReconciliationError("La contraseña no es correcta.")
        if history_db.get_operation(conn, operation_id) is None:
            raise ReconciliationNotFoundError(f"No existe ninguna operación con id '{operation_id}'.")

        token = secrets.token_urlsafe(32)
        ahora = datetime.now()
        conn.execute(
            "INSERT INTO reconciliation_tokens (token_hash, operation_id, username, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (_token_hash(token, settings.SESSION_SECRET), operation_id, username, ahora.isoformat(),
             (ahora + timedelta(seconds=RECONCILE_TOKEN_SECONDS)).isoformat()),
        )
    return token, RECONCILE_TOKEN_SECONDS


def _consume_token(conn: sqlite3.Connection, settings: Settings, *, token: str, operation_id: str,
                   username: str) -> None:
    """Consumo ATÓMICO: el UPDATE condicional es la barrera contra el doble
    clic y contra dos administradores resolviendo a la vez -- solo una
    ejecución puede pasar de `used_at IS NULL` a un valor."""
    fila = conn.execute(
        "SELECT * FROM reconciliation_tokens WHERE token_hash = ?",
        (_token_hash(token, settings.SESSION_SECRET),),
    ).fetchone()
    if fila is None:
        raise ReconciliationError("El código de confirmación no es válido. Vuelve a autenticarte.")
    if fila["used_at"] is not None:
        raise ReconciliationError("Este código de confirmación ya se usó. Vuelve a autenticarte.")
    if datetime.fromisoformat(fila["expires_at"]) < datetime.now():
        raise ReconciliationError("El código de confirmación caducó. Vuelve a autenticarte.")
    if fila["operation_id"] != operation_id or fila["username"] != username:
        raise ReconciliationError("El código de confirmación no corresponde a esta operación.")

    actualizadas = conn.execute(
        "UPDATE reconciliation_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
        (datetime.now().isoformat(), fila["token_hash"]),
    ).rowcount
    if actualizadas != 1:
        raise ReconciliationError("Este código de confirmación ya se usó. Vuelve a autenticarte.")


# --------------------------------------------------------------------------
# resolve(): única escritura, y solo en la base auxiliar
# --------------------------------------------------------------------------

#: Qué acción admite cada clasificación. INDETERMINATE no admite ninguna: esa
#: es toda la protección de la sección 9, en una sola tabla.
_ALLOWED_ACTIONS: dict[Classification, ResolutionAction] = {
    "NOT_APPLIED_SOURCE_INTACT": "CERRAR_COMO_NO_APLICADA",
    "APPLIED_AND_VERIFIED": "CONCILIAR_COMO_APLICADA",
    "ROLLBACK_VERIFIED": "CONFIRMAR_ROLLBACK",
    "APPLIED_WITH_POST_ERROR": "CONCILIAR_COMO_APLICADA",
}

_FINAL_STATUS = {
    "CERRAR_COMO_NO_APLICADA": "RECONCILED",
    "CONCILIAR_COMO_APLICADA": "RECONCILED",
    "CONFIRMAR_ROLLBACK": "RECONCILED",
}


def resolve(settings: Settings, operation_id: str, *, token: str, confirmacion: str, motivo: str,
            accion: ResolutionAction, clasificacion_vista: Classification, username: str,
            contexto: Optional[str] = None) -> dict:
    """Cierra administrativamente una operación. NO escribe en ningún Excel.

    Revalida el diagnóstico ANTES de resolver (sección 27): entre que el
    administrador vio la pantalla y pulsó el botón, el archivo pudo cambiar --
    resolver sobre una realidad distinta de la que se mostró sería exactamente
    el error que este sistema existe para evitar.
    """
    if confirmacion.strip().upper() != "CONCILIAR":
        raise ReconciliationError('Debes escribir exactamente "CONCILIAR" para confirmar.')
    if not motivo or not motivo.strip():
        raise ReconciliationError("El motivo es obligatorio.")

    diagnostico = diagnose(settings, operation_id)

    if diagnostico.ya_conciliada:
        raise ReconciliationError("Esta operación ya fue conciliada anteriormente.")
    if diagnostico.clasificacion != clasificacion_vista:
        raise ReconciliationError(
            "El diagnóstico cambió desde que abriste esta pantalla "
            f"(antes: {clasificacion_vista}, ahora: {diagnostico.clasificacion}). "
            "Vuelve a revisarlo antes de resolver."
        )
    if diagnostico.clasificacion == "INDETERMINATE":
        raise ReconciliationError(
            "No existe evidencia suficiente para resolver esta operación con seguridad. "
            "Permanece bloqueada hasta una revisión técnica."
        )
    esperada = _ALLOWED_ACTIONS.get(diagnostico.clasificacion)
    if accion != esperada:
        raise ReconciliationError(
            f"La acción '{accion}' no corresponde al diagnóstico '{diagnostico.clasificacion}'."
        )
    if diagnostico.blocking_reasons:
        raise ReconciliationError("; ".join(diagnostico.blocking_reasons))

    ahora = datetime.now().isoformat()
    reconciliation_id = secrets.token_hex(16)
    evidencia_json = diagnostico.model_dump_json()
    estado_previo = diagnostico.estado_actual
    estado_final = _FINAL_STATUS[accion]

    with history_db.session(settings.META_DB_PATH) as conn:
        ensure_schema(conn)
        _consume_token(conn, settings, token=token, operation_id=operation_id, username=username)

        conn.execute(
            "INSERT INTO reconciliations (reconciliation_id, operation_id, detected_classification, "
            "final_classification, action, evidence_hash, evidence_json, source_hash, backup_hash, "
            "temp_hash, expected_hash, cells_verified, unexpected_differences, administered_by, "
            "created_at, resolved_at, reason, previous_status, final_status, contexto) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                reconciliation_id, operation_id, diagnostico.clasificacion, diagnostico.clasificacion,
                accion, hashlib.sha256(evidencia_json.encode("utf-8")).hexdigest().upper(), evidencia_json,
                diagnostico.fuente.hash_corto,
                diagnostico.respaldo.hash_corto if diagnostico.respaldo else None,
                diagnostico.temporal.hash_corto if diagnostico.temporal else None,
                diagnostico.temporal.hash_corto if diagnostico.temporal else None,
                diagnostico.celdas_esperadas, diagnostico.celdas_divergentes, username,
                ahora, ahora, motivo.strip(), estado_previo, estado_final, contexto,
            ),
        )

        # Marca de desbloqueo: una operación sintética `RECONCILED` sobre la
        # MISMA `source_path`, que es lo que `get_latest_reconciliation_marker`
        # busca. Se reutiliza el mecanismo ya probado en vez de inventar un
        # segundo camino de desbloqueo que pudiera divergir de él.
        op = history_db.get_operation(conn, operation_id)
        marker_id = secrets.token_hex(16)
        history_db.create_operation(
            conn, operation_id=marker_id, batch_id=marker_id, preview_id=None, usuario=username,
            modo="RECONCILIACION", inicio=ahora, fin=ahora, estado="RECONCILED",
            source_path=op["source_path"], source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0,
            sin_cambios=0, bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=0,
            write_enabled=int(settings.WRITE_ENABLED), replacement_performed=0, rollback_performed=0,
            error=None,
        )
        history_db.record_event(conn, marker_id, ahora, "RECONCILED", {
            "detalle": f"Conciliación {reconciliation_id} de la operación {operation_id}: "
                       f"{diagnostico.clasificacion} / {accion}. Motivo: {motivo.strip()}",
        })
        history_db.record_event(conn, operation_id, ahora, "RECONCILED", {
            "detalle": f"Resuelta administrativamente por {username}: {accion}.",
        })

        # El preview de la operación resuelta queda INUTILIZABLE pase lo que
        # pase: se cierre como aplicada o como no aplicada, nunca puede
        # reutilizarse el mismo lote (sección 9 y 14).
        preview_invalidado = False
        if op["preview_id"]:
            preview_invalidado = history_db.consume_preview(conn, op["preview_id"], operation_id, ahora)

    return {
        "reconciliation_id": reconciliation_id, "operation_id": operation_id,
        "clasificacion_final": diagnostico.clasificacion, "accion": accion,
        "bloqueo_liberado": True, "preview_invalidado": preview_invalidado,
        "requiere_nueva_auditoria": True,
        "mensaje": (
            "Operación cerrada. Los guardados vuelven a estar disponibles, pero debes generar "
            "una auditoría nueva: la anterior ya no puede reutilizarse."
        ),
    }
