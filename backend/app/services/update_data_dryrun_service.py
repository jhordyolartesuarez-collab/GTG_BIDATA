"""Dry-run AISLADO por modo de ACTUALIZAR DATA (fase 2026-08-27, Fase 5).

Tres modos, tres ensayos independientes, nunca sobre produccion
------------------------------------------------------------------
Cada llamada a `ejecutar` copia `settings.EXCEL_PATH` a un archivo NUEVO y
opera solo sobre esa copia: nunca abre lock ni respaldo sobre el productivo,
nunca reutiliza una copia entre modos (cada ensayo crea la suya), y nunca
llega a `os.replace()`. No hay una segunda via de escritura: la copia se
escribe con `xlsm_xml_writer.write_plan_batch`, que aplica el MISMO
`XmlWritePlan` y las MISMAS reglas que `write_plan` (CJ/CK/CL de las filas
tocadas salen de `avance_service`/`vigente_service`/`ft_web_service`, sin
reimplementar nada aqui) pero cargando la hoja una vez en vez de barrer los
~14 MB por celda. El cambio es de estrategia de aplicacion, no de reglas: la
equivalencia entre los dos escritores esta probada entrada por entrada del
paquete en `tests/test_xlsm_xml_writer_batch.py`. Motivo del cambio: con
`write_plan` un ensayo de 491 celdas tardaba 506 s y las ~14.000
normalizaciones eran impracticables (docs/UPDATE_DATA_PERFORMANCE.md).

Que celdas se escriben
-----------------------
Las que `update_data_plan_service.revalidar()` marca APLICABLES contra
PRODUCCION real (lectura, nunca escritura) -- la comparacion de tres vias no
cambia aqui; este modulo solo la usa como entrada de un `XmlWritePlan`. Un
conflicto real (`bloqueante=True`) nunca entra en la copia: se cuenta como
excluido, no se ensaya.

Invariantes propias
--------------------
`temp_verification_service.verify_temp` ya cubre paquete/componentes
protegidos/hojas/tabla/calcChain. Lo que aqui se agrega -- reutilizando los
mismos analizadores de texto de la auditoria CJ/CK/CL
(`resolve_layout`/`iter_raw_rows`/`formula_inventory`) -- es lo especifico de
un dry-run de ACTUALIZAR DATA: Nº ORDEN y AVANCE nunca cambian, Modelo/Sku
nunca cambian, 90 columnas, cero formulas, sin vinculos externos ni
conexiones, y ninguna diferencia fuera de las celdas del plan (permitiendo
solo VIGENTE/FT.WEB en filas que el plan SI toco, que es lo que el escritor
recalcula).
"""
from __future__ import annotations

import json
import os
import shutil
import time
import tracemalloc
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import openpyxl
from openpyxl.utils import get_column_letter

from app.core.config import Settings
from app.models.xml_write_plan import CellChange, XmlWritePlan
from app.services import history_db, integrity_service, temp_verification_service
from app.services import update_data_plan_service as plan_service
from app.services.actualizar_data_service import ActualizarDataError
from app.services.global_calculated_columns_migration_service import (
    formula_inventory,
    iter_raw_rows,
    resolve_layout,
)
from app.services.xlsm_xml_writer import SHEET_NAME, XmlWriterError, write_plan_batch
from app.utils import calc_chain, shared_strings
from app.utils.column_mapping import build_column_map
from app.utils.editable_columns import build_logical_to_header

#: Clasificaciones ORIGINALES (las que guarda `update_data_plan_cells`, no el
#: vocabulario de tres vias de la revalidacion) que son de FORMA, no de dato.
_NORMALIZACION = "VALORES_EQUIVALENTES_NORMALIZADOS"


@dataclass
class DryRunResultado:
    operation_id: str
    plan_id: str
    modo: str
    usuario: str
    creado_at: str
    hash_inicial: str
    hash_final: Optional[str]
    procedencia: list[dict]
    productos_incluidos: int
    productos_excluidos: int
    celdas_previstas: int
    celdas_escritas: int
    celdas_omitidas: int
    conflictos: int
    cambios_sustantivos: int
    normalizaciones: int
    invariantes: dict[str, bool]
    invariantes_fallos: list[str]
    resultado: str  # OK | BLOQUEADO | SIN_CAMBIOS_APLICABLES | INVARIANTE_ROTA
    duracion_ms: float
    memoria_pico_kb: float
    celdas_aplicadas: list[dict] = field(default_factory=list)  # [{clave, campo}]
    #: Ruta de la copia CONSERVADA para validacion manual, si se pidio y el
    #: ensayo salio OK. None en toda ejecucion ordinaria.
    copia_conservada: Optional[str] = None

    @property
    def passed(self) -> bool:
        return self.resultado == "OK"


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _guardar(settings: Settings, r: DryRunResultado) -> None:
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_update_data_dryrun(
            conn,
            operation_id=r.operation_id, plan_id=r.plan_id, modo=r.modo, usuario=r.usuario,
            creado_at=r.creado_at, hash_inicial=r.hash_inicial, hash_final=r.hash_final,
            procedencia_json=_json(r.procedencia), productos_incluidos=r.productos_incluidos,
            productos_excluidos=r.productos_excluidos, celdas_previstas=r.celdas_previstas,
            celdas_escritas=r.celdas_escritas, celdas_omitidas=r.celdas_omitidas,
            conflictos=r.conflictos, cambios_sustantivos=r.cambios_sustantivos,
            normalizaciones=r.normalizaciones,
            invariantes_json=_json({"checks": r.invariantes, "fallos": r.invariantes_fallos}),
            resultado=r.resultado, duracion_ms=r.duracion_ms, memoria_pico_kb=r.memoria_pico_kb,
        )


def resultado_desde_fila(fila) -> dict:
    """Reconstruye el resultado guardado (para el detalle de Historial). No
    expone rutas fisicas: `hash_inicial`/`hash_final` son la unica evidencia."""
    invariantes = json.loads(fila["invariantes_json"])
    return {
        "operation_id": fila["operation_id"], "plan_id": fila["plan_id"], "modo": fila["modo"],
        "usuario": fila["usuario"], "creado_at": fila["creado_at"], "hash_inicial": fila["hash_inicial"],
        "hash_final": fila["hash_final"], "procedencia": json.loads(fila["procedencia_json"]),
        "productos_incluidos": fila["productos_incluidos"], "productos_excluidos": fila["productos_excluidos"],
        "celdas_previstas": fila["celdas_previstas"], "celdas_escritas": fila["celdas_escritas"],
        "celdas_omitidas": fila["celdas_omitidas"], "conflictos": fila["conflictos"],
        "cambios_sustantivos": fila["cambios_sustantivos"], "normalizaciones": fila["normalizaciones"],
        "invariantes": invariantes["checks"], "invariantes_fallos": invariantes["fallos"],
        "resultado": fila["resultado"], "duracion_ms": fila["duracion_ms"],
        "memoria_pico_kb": fila["memoria_pico_kb"],
    }


def _read_column_map(path: Path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[SHEET_NAME]
        headers = list(next(ws.iter_rows(values_only=True), ()) or ())
    finally:
        wb.close()
    return build_column_map(headers)


def ejecutar(settings: Settings, plan_id: str, *, usuario: str,
             conservar_en: Optional[Path] = None) -> DryRunResultado:
    """Ensayo aislado del plan completo (todas sus celdas incluidas y no
    bloqueantes), sobre una copia nueva que se descarta al terminar.

    `conservar_en` es OPCIONAL y viene apagado: en `None` (toda ejecucion
    ordinaria) no se conserva nada y el `finally` borra los dos temporales,
    exactamente como antes. Cuando se pasa un directorio y el ensayo termina
    en OK, la salida verificada se copia ahi ANTES de que el `finally` borre
    los temporales -- no es una carrera contra el borrado, es un paso
    ordenado dentro del `try`. Se usa solo desde
    `update_data_validation_copy_service`, para validacion manual en Excel."""
    t0 = time.perf_counter()
    tracemalloc.start()
    operation_id = uuid.uuid4().hex
    creado_at = datetime.now(timezone.utc).isoformat()

    with history_db.session(settings.META_DB_PATH) as conn:
        plan = history_db.get_update_data_plan(conn, plan_id)
        filas_plan = history_db.get_update_data_plan_cells(conn, plan_id)
    if plan is None:
        tracemalloc.stop()
        raise ActualizarDataError(f"No existe el plan '{plan_id}'.")
    modo = plan["modo"]

    settings.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    copia = settings.TEMP_DIR / f"dryrun_{modo}_{operation_id}.xlsm"
    salida = settings.TEMP_DIR / f"dryrun_{modo}_{operation_id}_salida.xlsm"
    shutil.copyfile(settings.EXCEL_PATH, copia)
    hash_inicial = integrity_service.compute_sha256(copia)

    def _finalizar(**campos) -> DryRunResultado:
        duracion_ms = (time.perf_counter() - t0) * 1000
        memoria_pico_kb = tracemalloc.get_traced_memory()[1] / 1024
        tracemalloc.stop()
        r = DryRunResultado(
            operation_id=operation_id, plan_id=plan_id, modo=modo, usuario=usuario,
            creado_at=creado_at, hash_inicial=hash_inicial, duracion_ms=duracion_ms,
            memoria_pico_kb=memoria_pico_kb, **campos,
        )
        _guardar(settings, r)
        return r

    try:
        # Revalidacion de tres vias contra PRODUCCION real (solo lectura) --
        # la copia recien tomada es byte a byte lo mismo, asi que los valores
        # que revalidar() lee son los que la copia tiene.
        revalidacion = plan_service.revalidar(settings, plan_id)

        incluidas = [f for f in filas_plan if f["incluida"]]
        excluidas = [f for f in filas_plan if not f["incluida"]]
        clasificacion_original = {(f["clave"], f["campo"]): f["clasificacion"] for f in filas_plan}

        aplicables = [
            c for c in revalidacion.celdas
            if c.incluida and not c.bloqueante
            and c.clasificacion not in ("NO_CHANGE", "SOURCE_CHANGED_PROPOSAL_SAME")
        ]

        productos_incluidos = len({f["clave"] for f in incluidas})
        productos_excluidos = len({f["clave"] for f in excluidas})
        celdas_previstas = len(incluidas)
        conflictos = revalidacion.bloqueantes

        if not aplicables:
            resultado = "BLOQUEADO" if conflictos else "SIN_CAMBIOS_APLICABLES"
            return _finalizar(
                hash_final=None, procedencia=revalidacion.procedencia,
                productos_incluidos=productos_incluidos, productos_excluidos=productos_excluidos,
                celdas_previstas=celdas_previstas, celdas_escritas=0, celdas_omitidas=celdas_previstas,
                conflictos=conflictos, cambios_sustantivos=0, normalizaciones=0,
                invariantes={}, invariantes_fallos=[], resultado=resultado,
            )

        column_map = _read_column_map(copia)
        header_by_logical = build_logical_to_header(column_map)
        changes = [
            CellChange(
                row_number=c.excel_row, column_header=header_by_logical[c.campo],
                column_letter=get_column_letter(column_map.single[c.campo]),
                expected_old_value=c.valor_productivo, new_value=c.valor_propuesto,
                change_type="UPDATE", editable=True, calculated=False, source="USER",
            )
            for c in aplicables
        ]
        celdas_tocadas = {(c.excel_row, get_column_letter(column_map.single[c.campo])) for c in aplicables}
        filas_tocadas = {c.excel_row for c in aplicables}

        xml_plan = XmlWritePlan(
            operation_id=operation_id, source_path=copia, source_hash_expected=hash_inicial,
            output_path=salida, mode="UPDATE_CELLS", changes=changes, user=usuario,
            reason=f"dry-run aislado Fase 5, plan {plan_id}, modo {modo}",
        )
        try:
            write_result = write_plan_batch(
                xml_plan, allowed_output_dir=settings.TEMP_DIR, zk_path=settings.ZK_PATH,
                excel_cache_ttl=settings.EXCEL_CACHE_TTL_SECONDS, test_id=operation_id,
            )
        except XmlWriterError as exc:
            return _finalizar(
                hash_final=None, procedencia=revalidacion.procedencia,
                productos_incluidos=productos_incluidos, productos_excluidos=productos_excluidos,
                celdas_previstas=celdas_previstas, celdas_escritas=0, celdas_omitidas=celdas_previstas,
                conflictos=conflictos, cambios_sustantivos=0, normalizaciones=0,
                invariantes={}, invariantes_fallos=[str(exc)], resultado="INVARIANTE_ROTA",
            )

        verificacion = temp_verification_service.verify_temp(original_path=copia, temp_path=salida)
        invariantes, fallos = _verificar_invariantes(copia, salida, celdas_tocadas, filas_tocadas)
        invariantes.update({f"temp_{k}": v for k, v in verificacion.checks.items()})
        fallos = list(verificacion.critical_differences) + fallos

        hash_final = integrity_service.compute_sha256(salida)
        celdas_escritas = write_result.manifest.cells_updated
        celdas_aplicadas = [{"clave": c.clave, "campo": c.campo} for c in aplicables]
        cambios_sustantivos = sum(
            1 for c in aplicables
            if clasificacion_original.get((c.clave, c.campo)) != _NORMALIZACION
        )
        normalizaciones = len(aplicables) - cambios_sustantivos

        resultado_final = "OK" if not fallos else "INVARIANTE_ROTA"

        # Conservacion para validacion manual. Va AQUI, dentro del `try` y antes
        # del `return`, por dos motivos: (a) el `finally` de abajo se conserva
        # intacto y sigue borrando los temporales ordinarios; (b) copiar desde
        # otro hilo o proceso "antes de que finally borre" seria una carrera --
        # esto es un paso ordenado del mismo flujo.
        #
        # Solo si el ensayo salio OK: una salida con una invariante rota no se
        # conserva jamas presentada como candidata valida.
        copia_conservada = None
        if conservar_en is not None and resultado_final == "OK":
            copia_conservada = str(_conservar_para_validacion(salida, conservar_en, operation_id))

        return _finalizar(
            hash_final=hash_final, procedencia=revalidacion.procedencia,
            productos_incluidos=productos_incluidos, productos_excluidos=productos_excluidos,
            celdas_previstas=celdas_previstas, celdas_escritas=celdas_escritas,
            celdas_omitidas=celdas_previstas - celdas_escritas, conflictos=conflictos,
            cambios_sustantivos=cambios_sustantivos, normalizaciones=normalizaciones,
            invariantes=invariantes, invariantes_fallos=fallos,
            resultado=resultado_final,
            celdas_aplicadas=celdas_aplicadas,
            copia_conservada=copia_conservada,
        )
    finally:
        copia.unlink(missing_ok=True)
        salida.unlink(missing_ok=True)


def _conservar_para_validacion(salida: Path, destino_dir: Path, operation_id: str) -> Path:
    """Copia ATOMICA de la salida verificada a la carpeta de evidencias.

    Escribe primero un `.parcial` y solo entonces hace `os.replace` al nombre
    definitivo: si el proceso muere a mitad, nunca queda un `.xlsm` truncado
    que parezca una candidata valida. Verifica byte a byte antes de publicar y
    nunca sobrescribe una candidata existente.
    """
    destino_dir.mkdir(parents=True, exist_ok=True)
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    final = destino_dir / f"GTG_BIDATA_ACTUALIZAR_DATA_SOLO_SUSTANTIVOS_VALIDACION_{sello}.xlsm"
    if final.exists():
        raise ActualizarDataError(f"Ya existe una candidata de validacion con ese nombre: '{final.name}'.")

    parcial = final.with_suffix(".xlsm.parcial")
    parcial.unlink(missing_ok=True)
    shutil.copyfile(salida, parcial)

    if integrity_service.compute_sha256(parcial) != integrity_service.compute_sha256(salida):
        parcial.unlink(missing_ok=True)
        raise ActualizarDataError("La copia conservada no coincide byte a byte con la salida verificada.")

    os.replace(parcial, final)
    return final


# --------------------------------------------------------------------------
# Invariantes propias del dry-run (mas alla de temp_verification_service)
# --------------------------------------------------------------------------

def _verificar_invariantes(
    copia: Path, salida: Path, celdas_tocadas: set[tuple[int, str]], filas_tocadas: set[int],
) -> tuple[dict[str, bool], list[str]]:
    """Compara copia vs salida celda a celda. Fuera de `celdas_tocadas`, la
    unica diferencia tolerada es VIGENTE/FT.WEB en una fila de `filas_tocadas`
    (lo que el escritor recalcula); cualquier otra es una invariante rota.

    Reutiliza los analizadores de texto ya probados por la auditoria CJ/CK/CL
    (`resolve_layout`, `iter_raw_rows`, `formula_inventory`) -- no se escribe
    un segundo parser de XML de hoja.
    """
    checks: dict[str, bool] = {}
    fallos: list[str] = []

    def _c(nombre: str, ok: bool, mensaje: Optional[str] = None) -> None:
        checks[nombre] = ok
        if not ok and mensaje:
            fallos.append(mensaje)

    layout_o = resolve_layout(copia)
    layout_s = resolve_layout(salida)

    _c("columnas_90", len(layout_s.column_map.headers) == 90,
       f"La salida tiene {len(layout_s.column_map.headers)} columnas, se esperaban 90.")
    _c("productos_intactos", layout_o.total_products == layout_s.total_products,
       f"Cantidad de productos cambio: {layout_o.total_products} -> {layout_s.total_products}.")
    _c("tabla_ref_intacta", layout_o.table_ref == layout_s.table_ref,
       f"El rango de la tabla cambio: {layout_o.table_ref} -> {layout_s.table_ref}.")

    with zipfile.ZipFile(copia) as zf:
        nombres_o = set(zf.namelist())
    with zipfile.ZipFile(salida) as zf:
        nombres = set(zf.namelist())
        sheet_xml = zf.read(layout_s.sheet_path).decode("utf-8")

    _c("calcchain_ausente", calc_chain.CALCCHAIN_PART not in nombres,
       "La salida contiene xl/calcChain.xml.")
    _c("externallinks_ausentes", not any(n.startswith("xl/externalLinks/") for n in nombres),
       "La salida conserva vinculos externos.")
    _c("connections_ausentes", "xl/connections.xml" not in nombres,
       "La salida contiene xl/connections.xml.")
    # Paridad, no presencia fija: el libro productivo SIEMPRE trae VBA, pero un
    # libro sintetico de prueba no -- lo que nunca puede pasar es que la
    # salida PIERDA lo que la copia SI tenia.
    _c("vba_presente", ("xl/vbaProject.bin" in nombres) == ("xl/vbaProject.bin" in nombres_o),
       "La salida no conserva xl/vbaProject.bin igual que el origen.")

    inventario = formula_inventory(sheet_xml)
    _c("cero_formulas", not inventario["formulas_por_columna"],
       f"Quedaron formulas en: {inventario['formulas_por_columna']}")

    with zipfile.ZipFile(copia) as zf:
        sheet_xml_o = zf.read(layout_o.sheet_path).decode("utf-8")
    shared_o = shared_strings.parse_shared_strings(copia)
    shared_s = shared_strings.parse_shared_strings(salida)
    filas_o = {r.number: r for r in iter_raw_rows(sheet_xml_o)}
    filas_s = {r.number: r for r in iter_raw_rows(sheet_xml)}

    def _texto(raw_row, letra: str, shared) -> Optional[str]:
        cell = raw_row.cells.get(letra)
        if cell is None:
            return None
        return shared_strings.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared)

    ci_letra = layout_s.letters["norden"]
    avance_letra = layout_s.letters["avance"]
    vigente_letra = layout_s.letters["vigente"]
    ftweb_letra = layout_s.letters["ftweb"]
    modelo_letra = layout_s.letters["modelo"]
    sku_letra = layout_s.letters["sku"]

    ci_distinta: list[str] = []
    avance_distinta: list[str] = []
    identidad_distinta: list[str] = []
    fuera_de_catalogo: list[str] = []
    for fila in sorted(set(filas_o) | set(filas_s)):
        ro, rs = filas_o.get(fila), filas_s.get(fila)
        if ro is None or rs is None:
            fuera_de_catalogo.append(f"fila {fila} aparece/desaparece entre copia y salida")
            continue
        for letra in set(ro.cells) | set(rs.cells):
            antes = _texto(ro, letra, shared_o)
            despues = _texto(rs, letra, shared_s)
            if antes == despues:
                continue
            if letra == ci_letra:
                ci_distinta.append(f"{letra}{fila}")
            elif letra == avance_letra:
                avance_distinta.append(f"{letra}{fila}")
            elif letra in (modelo_letra, sku_letra):
                identidad_distinta.append(f"{letra}{fila}")
            elif (fila, letra) in celdas_tocadas:
                continue
            elif letra in (vigente_letra, ftweb_letra) and fila in filas_tocadas:
                continue
            else:
                fuera_de_catalogo.append(f"{letra}{fila}")

    _c("n_orden_intacta", not ci_distinta, f"Nº ORDEN cambio en: {ci_distinta[:10]}")
    _c("avance_no_reescrito", not avance_distinta, f"AVANCE cambio sin deberlo en: {avance_distinta[:10]}")
    _c("modelo_sku_intactos", not identidad_distinta, f"Modelo/Sku cambiaron en: {identidad_distinta[:10]}")
    _c("sin_diferencias_fuera_del_catalogo", not fuera_de_catalogo,
       f"Diferencias fuera del catalogo autorizado: {fuera_de_catalogo[:10]}")

    return checks, fallos
