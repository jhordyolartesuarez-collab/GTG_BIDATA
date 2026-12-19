"""Control Packing UL (2026-10-19): el dashboard de los packings que reemplaza al
Excel "Control Packing 2026" del área de calidad.

Una fila por packing, de tres fuentes:
- El Excel de packings (DESCARGA CONTENEDORES): EMP y proveedor.
- BIGDATA: si el packing tiene carpeta, su estado sale de los veredictos del visor
  (sin repuestos, ver `foto_fuentes_service.es_repuesto`), el supervisor de quienes
  los dieron y cuándo empezó y terminó la revisión. Origen "GTG BIDATA".
- Operaciones (`operaciones_service.fechas_descarga`): cuándo se descargó.
- BD_PRODUCTOS y los lotes de Fichas TOGroup: a qué modelos les falta la ficha y en qué quedó cada una.
- La tabla `control_packing`: lo importado del Excel una sola vez (origen
  "Revisión importada" cuando el packing no está en el sistema) y el estado que
  un administrador elige a mano, que manda sobre los otros dos.

Solo lectura salvo `elegir_estado` (base auxiliar). Nunca toca el XLSM ni el ZK.
"""
from __future__ import annotations

import functools
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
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


@functools.lru_cache(maxsize=1)
def _hilos() -> ThreadPoolExecutor:
    """Propios: releer todos los packings no puede dejar esperando a los del catálogo (`ff._hilos`)."""
    return ThreadPoolExecutor(8, thread_name_prefix="control-red")


def _leer_revision(base: Path) -> tuple[dict[str, dict], Optional[str]]:
    """Lo que la red dice de un packing: {MODELO: su observación con veredicto} y cuándo se creó la carpeta."""
    try:
        with os.scandir(base) as entradas:
            carpetas = [Path(e.path) for e in entradas if e.is_dir()]
        fecha = datetime.fromtimestamp(base.stat().st_ctime).date().isoformat()
    except OSError:
        return {}, None
    leidas = zip(carpetas, _hilos().map(ff._leer_observaciones, carpetas))
    return {c.name.upper(): obs for c, obs in leidas if obs.get("veredicto")}, fecha


def _modelos(settings: Settings, prefijo: str, numero: int) -> list[str]:
    """Los modelos del packing según el Excel de contenedores, sin repuestos."""
    try:
        return ff.sin_repuestos(
            settings, [m for m, _ in ff.listar_modelos_packing_con_new(settings, prefijo, numero, solo_new=False)])
    except (DomainError, OSError):
        return []


def _dia(iso_utc: str) -> str:
    """`revisado_at` es UTC: el día de acá (la PC servidora está en Lima)."""
    return datetime.fromisoformat(iso_utc).astimezone().date().isoformat()


def _revision_sistema(settings: Settings, prefijo: str, numero: int, modelos: list[str]) -> dict:
    """Veredictos de ESTE packing: cuántos modelos, quiénes revisaron, cuándo empezó y cuándo terminó (el último
    veredicto; corregir uno después lo mueve). Sin terminar, `fin_revision` es None.

    2026-12-12: abrir «Otras marcas» tardaba 15-20 s cada vez, porque se leía de la red el
    `observaciones.json` de cada modelo de cada packing, uno tras otro. Ahora sale de lo último leído
    (`ff._red`), que cada revisión guardada en la app olvida, y la primera lectura va en paralelo."""
    base = settings.BIGDATA_DIR / "PACKING" / ff._packing_carpeta_id(prefijo, numero)
    con_veredicto, fecha = ff._red(ff._clave_red("revision", base), lambda: _leer_revision(base))
    obs = [con_veredicto[m.upper()] for m in modelos if m.upper() in con_veredicto]
    revisores = {str(o["revisado_por"]) for o in obs if o.get("revisado_por")}
    cuando = sorted(str(o["revisado_at"]) for o in obs if o.get("revisado_at"))
    return {"total": len(modelos), "revisados": len(obs), "supervisor": "/".join(sorted(revisores)) or None,
            "fecha_descarga": fecha, "inicio_revision": _dia(cuando[0]) if cuando else None,
            "fin_revision": _dia(cuando[-1]) if cuando and len(obs) == len(modelos) else None}


def _fichas_faltantes(settings: Settings, por_packing: dict[str, list[str]]) -> Optional[dict[str, list[dict]]]:
    """{packing: modelos sin ficha en BD_PRODUCTOS (no están o no tienen especificaciones) y en qué quedó cada uno en
    Fichas TOGroup}. Misma regla y mismos estados que «Otras marcas». `None`: la base no se pudo leer (nunca «0»)."""
    from app.services import excel_reader, zk_consulta_service  # perezoso: otras marcas importa este módulo
    from app.services import fichas_otras_marcas_service as otras
    from app.utils.normalization import normalize_modelo

    try:
        bd, zk = excel_reader.get_bd_productos_cache(settings), zk_consulta_service.get_consulta_cache(settings)
    except (DomainError, OSError):
        return None
    motivo = functools.lru_cache(maxsize=None)(
        lambda m: otras._motivo_sin_ficha(bd, normalize_modelo(ff._modelo_zk(m)).normalized))
    faltan = {p: [m for m in modelos if motivo(m)] for p, modelos in por_packing.items()}
    with history_db.session(settings.META_DB_PATH) as conn:  # el último intento de cada modelo, en cualquier lote
        items = {str(f["modelo"]).upper(): f for f in conn.execute(
            "SELECT coalesce(modelo_resuelto, codigo_ingresado) AS modelo, batch_id, estado, copilot_queue_enabled "
            "FROM togroup_batch_items ORDER BY actualizado_at")}

    def ficha(m: str) -> dict:
        modelo = ff._modelo_zk(m)
        item = items.get(modelo.upper())
        marca = (zk_consulta_service.lookup(zk, modelo).campos["marca"].valor or "").strip()
        # Solo con las fuentes ya bajadas está lista para la IA; un lote interrumpido es empezar de nuevo.
        estado = otras._estado(item, [] if item is not None and item["estado"] == "ESPERANDO_COPILOT" else ["fuentes"])
        return {"modelo": modelo, "marca": marca or None, "otra_marca": marca.upper() not in otras.MARCAS_TOGROUP,
                "motivo": motivo(m), "estado": estado, "batch_id": item["batch_id"] if estado != "FALTA" else None}

    return {p: [ficha(m) for m in modelos] for p, modelos in faltan.items()}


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
    try:
        from app.services import operaciones_service

        descargas = operaciones_service.fechas_descarga(settings)
    except (DomainError, OSError, KeyError, ValueError):
        descargas = {}
    desde = min(filter(None, map(_partes, guardados)), default=(f"P{datetime.now().year}", 0))
    ids = set(guardados) | {c for c in carpetas if _partes(c)} | {i for i in del_excel if (_partes(i) or ("", 0)) >= desde}

    filas = []
    modelos = {i: _modelos(settings, *partes) for i in ids if (partes := _partes(i))}
    fichas = _fichas_faltantes(settings, modelos)
    for packing_id, del_packing in modelos.items():
        partes = _partes(packing_id)
        g = guardados.get(packing_id, {})
        emp, proveedor = del_excel.get(packing_id, (None, None))
        fila = {
            "packing_id": packing_id, "prefijo": partes[0], "numero": partes[1],
            "emp": emp or g.get("emp"), "proveedor": proveedor or g.get("proveedor"),
            "en_sistema": packing_id in carpetas, "origen": None, "estado": SIN_REVISAR,
            "fecha_descarga": g.get("fecha_descarga"), "supervisor": g.get("supervisor"),
            "revisados": None, "total": None, "inicio_revision": None, "fin_revision": None,
            # Sin modelos que revisar (solo repuestos, o no está en el Excel de contenedores): None.
            "fichas": {"total": len(del_packing), "faltan": fichas[packing_id]} if fichas is not None and del_packing else None,
            "estado_manual": g.get("estado_manual"), "actualizado_por": g.get("actualizado_por"),
            **fechas_imp.get(packing_id, {"llegada_callao": None, "descarga_importaciones": None}),
        }
        if fila["en_sistema"]:
            r = _revision_sistema(settings, *partes, del_packing)
            fila.update(origen=ORIGEN_SISTEMA, revisados=r["revisados"], total=r["total"],
                        estado="Revisado CC" if r["total"] and r["revisados"] == r["total"] else EN_REVISION,
                        supervisor=r["supervisor"] or fila["supervisor"], fecha_descarga=r["fecha_descarga"],
                        inicio_revision=r["inicio_revision"], fin_revision=r["fin_revision"])
        elif g.get("estado_importado"):
            fila.update(origen=ORIGEN_IMPORTADO, estado=g["estado_importado"])
        # La carpeta se crea con solo abrir el packing (el P2026-97, 26 días antes de llegar): manda la descarga de
        # operaciones. Sin ella ni revisión, solo se sabe que ya pasó la fecha prevista.
        d = descargas.get(packing_id)
        if d:
            fila["fecha_descarga"] = d["fecha"]
        fila.update(descarga_prevista=d["prevista"] if d else None,
                    descarga_confirmada=not d or d["confirmada"] or bool(
                        fila["revisados"] or g.get("fecha_descarga") or fila["estado_manual"]))
        if fila["estado_manual"]:
            fila["estado"] = fila["estado_manual"]
        if fila["estado"] == "No llega":
            fila["fecha_descarga"] = None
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
