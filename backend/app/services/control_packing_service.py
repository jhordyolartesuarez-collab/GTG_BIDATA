"""Control Packing UL (2026-10-19): el dashboard de los packings que reemplaza al
Excel "Control Packing 2026" del área de calidad.

Una fila por packing, de tres fuentes:
- El Excel de packings (DESCARGA CONTENEDORES): EMP y proveedor.
- BIGDATA: si el packing tiene carpeta, su estado sale de los veredictos del visor
  (sin repuestos, ver `foto_fuentes_service.es_repuesto`), el supervisor de quienes
  los dieron y la fecha de cuándo se creó la carpeta. Origen "GTG BIDATA".
- La tabla `control_packing`: lo importado del Excel una sola vez (origen
  "Revisión importada" cuando el packing no está en el sistema) y el estado que
  un administrador elige a mano, que manda sobre los otros dos.

Solo lectura salvo `elegir_estado` (base auxiliar). Nunca toca el XLSM ni el ZK.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import foto_fuentes_service as ff
from app.services import history_db

ESTADOS = ("Revisado CC", "Packing no revisado CC", "No llega", "Packing de cliente", "Descargado Cangallo")
EN_REVISION = "En revisión"
SIN_REVISAR = "Sin revisar"
ORIGEN_SISTEMA = "GTG BIDATA"
ORIGEN_IMPORTADO = "Revisión importada"

_RE_ID = re.compile(r"^P(\d{4})-(\d{1,4})$")


def _partes(packing_id: str) -> Optional[tuple[str, int]]:
    m = _RE_ID.match(packing_id)
    return (f"P{m.group(1)}", int(m.group(2))) if m else None


def _revision_sistema(settings: Settings, prefijo: str, numero: int) -> dict:
    """Veredictos de ESTE packing: cuántos modelos (sin repuestos) y quiénes revisaron."""
    try:
        modelos = ff.sin_repuestos(
            settings, [m for m, _ in ff.listar_modelos_packing_con_new(settings, prefijo, numero, solo_new=False)])
    except DomainError:
        modelos = []
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    revisados, revisores = 0, set()
    for m in modelos:
        obs = ff._leer_observaciones(base / m)
        if obs.get("veredicto"):
            revisados += 1
            if obs.get("revisado_por"):
                revisores.add(str(obs["revisado_por"]))
    try:
        fecha = datetime.fromtimestamp(base.stat().st_ctime).date().isoformat()
    except OSError:
        fecha = None
    return {"total": len(modelos), "revisados": revisados, "supervisor": "/".join(sorted(revisores)) or None,
            "fecha_descarga": fecha}


def tablero(settings: Settings) -> list[dict]:
    """Todas las filas, del packing más nuevo al más viejo. Del Excel de packings
    entran los del primer packing importado en adelante (o del año actual sin
    nada importado): ese Excel trae los packings desde 2022."""
    with history_db.session(settings.META_DB_PATH) as conn:
        guardados = {f["packing_id"]: dict(f) for f in conn.execute("SELECT * FROM control_packing")}
    try:
        carpetas = {p.name for p in (settings.BIGDATA_DIR / "PACKING").iterdir() if p.is_dir()}
    except OSError:
        carpetas = set()
    try:
        from app.services import togroup_pipeline_service as pipeline

        pipeline_dir, _venv = pipeline._requerir_pipeline_configurado(settings)
        del_excel = pipeline.packings_del_excel(pipeline_dir)
    except (DomainError, OSError):
        del_excel = {}
    try:  # fechas de importaciones (referenciales); sin Excel, el tablero sale igual
        from app.services import descarga_contenedores_service

        fechas_imp = descarga_contenedores_service.fechas_por_packing(settings)
    except (DomainError, OSError, KeyError, ValueError):
        fechas_imp = {}
    desde = min(filter(None, map(_partes, guardados)), default=(f"P{datetime.now().year}", 0))
    ids = set(guardados) | {c for c in carpetas if _partes(c)} | {i for i in del_excel if (_partes(i) or ("", 0)) >= desde}

    filas = []
    for packing_id in ids:
        partes = _partes(packing_id)
        if not partes:
            continue
        g = guardados.get(packing_id, {})
        emp, proveedor = del_excel.get(packing_id, (None, None))
        fila = {
            "packing_id": packing_id, "prefijo": partes[0], "numero": partes[1],
            "emp": emp or g.get("emp"), "proveedor": proveedor or g.get("proveedor"),
            "en_sistema": packing_id in carpetas, "origen": None, "estado": SIN_REVISAR,
            "fecha_descarga": g.get("fecha_descarga"), "supervisor": g.get("supervisor"),
            "revisados": None, "total": None,
            "estado_manual": g.get("estado_manual"), "actualizado_por": g.get("actualizado_por"),
            **fechas_imp.get(packing_id, {"llegada_callao": None, "descarga_importaciones": None}),
        }
        if fila["en_sistema"]:
            r = _revision_sistema(settings, *partes)
            fila.update(origen=ORIGEN_SISTEMA, revisados=r["revisados"], total=r["total"],
                        estado="Revisado CC" if r["total"] and r["revisados"] == r["total"] else EN_REVISION,
                        supervisor=r["supervisor"] or fila["supervisor"], fecha_descarga=r["fecha_descarga"])
        elif g.get("estado_importado"):
            fila.update(origen=ORIGEN_IMPORTADO, estado=g["estado_importado"])
        if fila["estado_manual"]:
            fila["estado"] = fila["estado_manual"]
        filas.append(fila)
    filas.sort(key=lambda f: (f["prefijo"], f["numero"]), reverse=True)
    return filas


def elegir_estado(settings: Settings, packing_id: str, estado: Optional[str], usuario: str) -> None:
    """Estado a mano (o `None`: vuelve al que calcula el sistema / el importado)."""
    if not _partes(packing_id):
        raise ff.FotoFuenteError("Packing no válido.")
    if estado is not None and estado not in ESTADOS:
        raise ff.FotoFuenteError(f"Estado desconocido '{estado}'.")
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute(
            "INSERT INTO control_packing (packing_id, estado_manual, actualizado_por, actualizado_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(packing_id) DO UPDATE SET estado_manual = excluded.estado_manual, "
            "actualizado_por = excluded.actualizado_por, actualizado_at = excluded.actualizado_at",
            (packing_id, estado, usuario, datetime.now(timezone.utc).isoformat()),
        )


def importar_excel(settings: Settings, ruta) -> int:
    """Hoja DATOS del Excel "Control Packing 2026" (encabezados en la fila 2: EMP,
    PROVEEDOR, ESTADO CC, FECHA DESCARGA, SUP, AÑO, PACKING). Reimportar pisa lo
    importado antes; nunca el estado elegido a mano. Devuelve cuántas filas entraron."""
    import openpyxl

    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        filas = wb["DATOS"].iter_rows(min_row=2, values_only=True)
        encabezados = [str(h or "").strip().upper() for h in next(filas)]
        col = {nombre: encabezados.index(nombre) for nombre in ("EMP", "PROVEEDOR", "ESTADO CC", "FECHA DESCARGA", "SUP", "AÑO", "PACKING")}
        datos = []
        for f in filas:
            try:
                packing_id = f"P{int(f[col['AÑO']])}-{int(f[col['PACKING']])}"
            except (TypeError, ValueError):
                continue
            fecha = f[col["FECHA DESCARGA"]]

            def texto(nombre):
                return str(f[col[nombre]]).strip() if f[col[nombre]] is not None else None

            datos.append((packing_id, texto("EMP"), texto("PROVEEDOR"), texto("ESTADO CC"),
                          fecha.date().isoformat() if isinstance(fecha, datetime) else None, texto("SUP")))
    finally:
        wb.close()
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.executemany(
            "INSERT INTO control_packing (packing_id, emp, proveedor, estado_importado, fecha_descarga, supervisor) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(packing_id) DO UPDATE SET emp = excluded.emp, "
            "proveedor = excluded.proveedor, estado_importado = excluded.estado_importado, "
            "fecha_descarga = excluded.fecha_descarga, supervisor = excluded.supervisor",
            datos,
        )
    return len({d[0] for d in datos})
