"""Ficha técnica TOGroup + Copilot (fase 2026-09-02): orquestación del lote.

Fase 1: resuelve modelo/SKU contra ZK_ORDENAMIENTO.xlsx reusando
`zk_consulta_service` (el único lector de ZK -- no se agrega un segundo
lector ni una ruta de configuración nueva: `settings.ZK_PATH` YA es
ZK_ORDENAMIENTO.xlsx), corre `bot_togroup.py` por subprocess con su propio
venv (mismo protocolo `STAGE/STATUS/PROGRESS` que ya usa su propio
orquestador `app.py`, Streamlit) y mezcla medida/peso desde
`TOGROUP_SPECS_LINEAS_XLSX`. Los 6 campos de Copilot quedan vacíos: la etapa
Copilot es una fase siguiente.

Corte 1.1 (recuperación de lotes huérfanos + modo packing + cancelación):
  - Modo "packing" replica extraer_modelos_packing_new.py sin subprocess
    (lógica pura, sin Selenium) -- ver `resolver_modelos_packing`.
  - Cada proceso backend genera un `INSTANCE_TOKEN` propio al importar este
    módulo. Un lote activo cuyo `instance_token` no coincide con el de la
    corrida actual es de una corrida ANTERIOR del backend (murió/se
    reinició) -- se recupera SIEMPRE, sin mirar heartbeat. Un lote de la
    MISMA instancia sin heartbeat reciente está colgado -- se recupera si
    supera `TOGROUP_HEARTBEAT_STALE_SECONDS`. Nunca se decide por PID solo:
    Windows los reutiliza.
  - `recuperar_lotes_huerfanos` corre al arrancar el backend (`main.py`,
    `lifespan`) y de nuevo al principio de cada `crear_lote` -- así un lote
    colgado de la MISMA instancia también se libera sin reiniciar nada.
  - `cancelar_lote` + el hilo vigilante de `_ejecutar_lote` terminan el
    subprocess de forma cooperativa (terminate -> espera -> kill si hace
    falta), para una cancelación deliberada del usuario (CANCELADO),
    distinta de una recuperación de huérfano (INTERRUMPIDO).

Un solo lote puede estar en la etapa de scraping a la vez en toda la app (un
solo Chrome de TOGroup posible en esta PC) -- `batch_en_curso_existe`.

Feature 100% aislada: no importa ni toca ningún servicio de BD_PRODUCTOS/
XLSM (product_service, safe_save_service, etc.). Solo reusa
`zk_consulta_service` (solo lectura) y las utilidades de normalización.
"""
from __future__ import annotations

import functools
import io
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import openpyxl

from app.core.config import Settings
from app.core.exceptions import (
    TogroupBatchEnCursoError,
    TogroupBatchNoActivoError,
    TogroupBatchNotFoundError,
    TogroupFuentesNoDisponiblesError,
    TogroupPackingInvalidoError,
    TogroupPackingSinColumnaNewError,
    TogroupPipelineDirInvalidoError,
    TogroupPipelineNoConfiguradoError,
    TogroupPlantillaInvalidaError,
    TogroupPromptVersionInvalidaError,
    TogroupReprocesoInvalidoError,
    TogroupRepuestosRecolectorOcupadoError,
    TogroupSpecsLineasInvalidoError,
)
from app.services import togroup_attachment_service as attachments
from app.services import togroup_estado_presentacion as estado_presentacion
from app.services import history_db, notification_service, zk_consulta_service
from app.services import repuestos_total_recolector, repuestos_total_service
from app.services import togroup_prompt_builder, togroup_prompt_templates
from app.services.copilot_url_utils import es_url_conversacion_especifica
from app.services.descarga_contenedores_service import columna_new
from app.utils.normalization import normalize_modelo, normalize_sku

#: Identifica esta CORRIDA del proceso backend -- constante mientras el
#: proceso viva, distinta en cada reinicio (a diferencia del PID, que Windows
#: puede reutilizar). Ver docstring del módulo.
INSTANCE_TOKEN = uuid.uuid4().hex

#: Estados de ITEM que representan trabajo todavía en curso -- si el lote se
#: interrumpe o se cancela, estos (y solo estos) pasan a INTERRUMPIDO.
#: ESPERANDO_COPILOT NO está aquí: en esta fase es un estado FINAL con
#: resultados reales (medida/peso), no una espera a medio camino.
_ITEM_ESTADOS_INTERRUMPIBLES = frozenset({"PENDIENTE", "SCRAPEANDO", "ESPERANDO_AUDITORIA"})

#: Heartbeat independiente de stdout (corrección previa obligatoria, fase 2A):
#: mientras el worker de un lote esté vivo, se actualiza `heartbeat_at` cada
#: tantos segundos SIN importar si `bot_togroup.py` imprimió algo -- una
#: espera real de Selenium o una descarga larga no debe leerse como "colgado".
#: Módulo-nivel (no un literal en la llamada) para que las pruebas puedan
#: acortarlo con `monkeypatch` sin tocar el umbral de huérfanos de 600s.
HEARTBEAT_TICK_SECONDS = 30.0

EXTENSIONES_IMAGEN_FUENTES = {".jpg", ".jpeg", ".png", ".webp"}


_log = logging.getLogger(__name__)

#: Se reemplaza en las pruebas para no esperar de verdad al recolector.
_dormir = time.sleep


def _now() -> str:
    return datetime.now().isoformat()


def es_repuesto(modelo: Optional[str]) -> bool:
    """Repuesto TOTAL ("TWLC1256-SP-55"): togroup no tiene sus datos (bot_togroup.py
    solo le baja la foto, desde AMS); su ficha sale de Repuestos TOTAL."""
    return "-SP-" in (modelo or "").upper()


def resolver_descripcion_zk(settings: Settings) -> repuestos_total_service.ResolverDescripcion:
    """Descripción de un Modelo desde TOTAL_ZK (solo lectura, vía
    `zk_consulta_service`). Se consulta solo si alguna fila viene sin
    descripción. Nunca elige entre filas ambiguas ni hace coincidencias
    aproximadas, y un fallo al leer ZK no tumba el lote: esa fila pide pegar
    la descripción (sin mostrar rutas ni texto de la excepción)."""
    cache: list[zk_consulta_service.ZKConsultaCache] = []
    #: Un fallo al leer ZK se recuerda: las filas siguientes responden lo mismo sin
    #: volver a cargar el libro (con 300 filas serían minutos tomando el candado de ZK).
    zk_no_disponible: list[bool] = []
    mensaje_zk = "No se pudo consultar ZK ahora; pegá la descripción en su columna."

    def resolver(modelo: str) -> str:
        if zk_no_disponible:
            raise repuestos_total_service.EntradaInvalida(mensaje_zk)
        try:
            if not cache:
                cache.append(zk_consulta_service.get_consulta_cache(settings))
            candidatos = zk_consulta_service.candidatos_por_codigo(cache[0], normalize_modelo(modelo).normalized)
        except Exception:  # noqa: BLE001 -- ZK dañado/en uso (incluso a medio guardar) no tumba el lote ni filtra detalles
            zk_no_disponible.append(True)
            _log.warning("repuestos-total: no se pudo leer ZK para completar descripciones", exc_info=True)
            raise repuestos_total_service.EntradaInvalida(mensaje_zk) from None
        if not candidatos:
            raise repuestos_total_service.EntradaInvalida(
                "El modelo no está en TOTAL_ZK; pegá la descripción en su columna.")
        if len(candidatos) > 1:
            raise repuestos_total_service.EntradaInvalida(
                f"El modelo es ambiguo en TOTAL_ZK ({len(candidatos)} filas); pegá la descripción en su columna.")
        return candidatos[0]["descripcion"] or ""

    return resolver


def resolver_codigo(
    cache: "zk_consulta_service.ZKConsultaCache", codigo: str
) -> tuple[Optional[str], str, Optional[str]]:
    """Resuelve un código (Modelo o SKU) contra la hoja TOTAL_ZK de
    ZK_ORDENAMIENTO.xlsx. Devuelve (modelo_resuelto, estado, observación).

    Mismo criterio estricto que `add_from_zk_service`: ninguna coincidencia
    aproximada, nunca se elige entre duplicados -- un código ambiguo bloquea
    (NO_ENCONTRADO) en vez de adivinar.
    """
    key_m = normalize_modelo(codigo).normalized
    filas_modelo = cache.filas_por_codigo_total_zk.get(key_m, [])
    if len(filas_modelo) == 1:
        modelo_real = filas_modelo[0].valores.get("CODIGO")
        modelo = str(modelo_real).strip() if modelo_real is not None else codigo.strip()
        return modelo, "PENDIENTE", None
    if len(filas_modelo) > 1:
        return None, "NO_ENCONTRADO", (
            f"El modelo '{codigo}' es ambiguo en ZK_ORDENAMIENTO.xlsx ({len(filas_modelo)} filas)."
        )

    key_s = normalize_sku(codigo).normalized
    filas_sku = cache.filas_por_sku_total_zk.get(key_s, [])
    if len(filas_sku) == 1:
        modelo_real = filas_sku[0].valores.get("CODIGO")
        modelo = str(modelo_real).strip() if modelo_real is not None else filas_sku[0].codigo_normalizado
        return modelo, "PENDIENTE", None
    if len(filas_sku) > 1:
        return None, "NO_ENCONTRADO", (
            f"El SKU '{codigo}' es ambiguo en ZK_ORDENAMIENTO.xlsx ({len(filas_sku)} filas)."
        )

    return None, "NO_ENCONTRADO", f"'{codigo}' no aparece como Modelo ni como SKU en ZK_ORDENAMIENTO.xlsx."


def _pipeline_dir_override(settings: Settings) -> Optional[Path]:
    """Override de TOGROUP_PIPELINE_DIR guardado desde la interfaz -- vive en
    la base auxiliar, no en config.json (ese archivo está DENTRO de la
    carpeta que acá se está reconfigurando)."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_togroup_pipeline_dir_override(conn)
    return Path(fila["ruta"]) if fila is not None else None


def _requerir_pipeline_configurado(settings: Settings) -> tuple[Path, Path]:
    pipeline_dir = _pipeline_dir_override(settings) or settings.TOGROUP_PIPELINE_DIR
    if not pipeline_dir or not settings.TOGROUP_PIPELINE_VENV_PYTHON:
        raise TogroupPipelineNoConfiguradoError(
            "TOGROUP_PIPELINE_DIR/TOGROUP_PIPELINE_VENV_PYTHON no están configurados (ver .env.example)."
        )
    return pipeline_dir, settings.TOGROUP_PIPELINE_VENV_PYTHON


def _ruta_specs_lineas(settings: Settings) -> Optional[Path]:
    """Resuelve TOGROUP_SPECS_LINEAS_XLSX: primero busca un override en
    `config.json` (`specs_lineas.source_excel`, mismo patrón que packings);
    si no hay nada ahí, cae a `settings.TOGROUP_SPECS_LINEAS_XLSX` (para no
    romper instalaciones que ya la tienen solo en `.env`)."""
    try:
        pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    except TogroupPipelineNoConfiguradoError:
        return settings.TOGROUP_SPECS_LINEAS_XLSX
    config_path = pipeline_dir / "config.json"
    if not config_path.is_file():
        return settings.TOGROUP_SPECS_LINEAS_XLSX
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    ruta = (datos.get("specs_lineas") or {}).get("source_excel")
    return Path(ruta) if ruta else settings.TOGROUP_SPECS_LINEAS_XLSX


# --------------------------------------------------------------------------
# Modo packing -- replica extraer_modelos_packing_new.py (sin pandas: el
# backend no lo tiene como dependencia: se lee por encabezado con openpyxl,
# mismo patrón que `zk_consulta_service`).
# --------------------------------------------------------------------------

def _leer_config_packings(pipeline_dir: Path) -> dict[str, Any]:
    config_path = pipeline_dir / "config.json"
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    packings = datos.get("packings") or {}
    source_excel = packings.get("source_excel")
    if not source_excel:
        raise TogroupPackingInvalidoError(f"'{config_path}' no define packings.source_excel.")
    return {
        "source_excel": Path(source_excel),
        "sheet": packings.get("sheet", "GNRL"),
        "header_row": int(packings.get("header_row", 4)),
        "modelo_col": packings.get("modelo_col", "CODIGO"),
    }


def obtener_ruta_packing(settings: Settings) -> dict[str, Any]:
    """Ruta hoy configurada para el Excel de packings (`packings.source_excel`
    de `config.json`, el mismo archivo que ya lee `resolver_modelos_packing`)
    -- solo lectura, nunca dispara el filtro NEW ni abre el archivo más allá
    de comprobar que existe."""
    pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    config_path = pipeline_dir / "config.json"
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    packings = datos.get("packings") or {}
    ruta = packings.get("source_excel")
    existe = bool(ruta) and Path(ruta).is_file()
    return {
        "ruta": ruta,
        "existe": existe,
        # De cuándo es el archivo, se haya subido desde la web o reemplazado a mano en la PC.
        "archivo_de": datetime.fromtimestamp(Path(ruta).stat().st_mtime).date().isoformat() if existe else None,
        "actualizado_at": packings.get("source_excel_actualizado_at"),
        "actualizado_por": packings.get("source_excel_actualizado_por"),
    }


def actualizar_ruta_packing(settings: Settings, *, ruta: str, usuario: str) -> dict[str, Any]:
    """Valida y persiste una ruta nueva para `packings.source_excel` en
    `config.json` -- global para GTG.BIDATA (mismo archivo que ya usa
    `resolver_modelos_packing`), vigente hasta el próximo cambio. Nunca copia,
    mueve ni modifica el archivo apuntado: solo actualiza dónde buscarlo."""
    ruta_limpia = ruta.strip()
    if not ruta_limpia:
        raise TogroupPackingInvalidoError("La ruta no puede estar vacía.")
    if "://" in ruta_limpia:
        raise TogroupPackingInvalidoError("La ruta debe ser una ruta de archivo local o UNC, no una URL.")
    if not ruta_limpia.lower().endswith(".xlsx"):
        raise TogroupPackingInvalidoError("La ruta debe apuntar a un archivo .xlsx.")

    path = Path(ruta_limpia)
    if not path.is_absolute():
        raise TogroupPackingInvalidoError("La ruta debe ser absoluta (o UNC, ej. \\\\servidor\\recurso\\archivo.xlsx).")
    try:
        es_archivo = path.is_file()
    except OSError as exc:
        raise TogroupPackingInvalidoError(
            f"No se pudo acceder a la ruta indicada ({exc.__class__.__name__})."
        ) from exc
    if not es_archivo:
        raise TogroupPackingInvalidoError(f"No existe el archivo indicado: '{path}'.")
    try:
        with path.open("rb"):
            pass
    except OSError as exc:
        raise TogroupPackingInvalidoError(
            f"El backend no puede leer el archivo indicado ({exc.__class__.__name__})."
        ) from exc

    advertencia = None
    if Path(tempfile.gettempdir()) in path.parents:
        advertencia = "La ruta está dentro de una carpeta temporal; puede desaparecer sin aviso."

    pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    config_path = pipeline_dir / "config.json"
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    packings = datos.setdefault("packings", {})
    packings["source_excel"] = str(path)
    ahora = _now()
    packings["source_excel_actualizado_at"] = ahora
    packings["source_excel_actualizado_por"] = usuario
    config_path.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ruta": str(path), "existe": True, "advertencia": advertencia,
        "actualizado_at": ahora, "actualizado_por": usuario,
    }


def obtener_ruta_specs_lineas(settings: Settings) -> dict[str, Any]:
    """Ruta hoy configurada para el Excel de medida/peso (`specs_lineas.source_excel`
    de `config.json`, mismo archivo que ya usa packings) -- solo lectura. Si
    nadie guardó un override, informa el valor que sigue viniendo de `.env`
    (compatibilidad, ver `_ruta_specs_lineas`)."""
    pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    config_path = pipeline_dir / "config.json"
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    specs = datos.get("specs_lineas") or {}
    ruta = specs.get("source_excel")
    if not ruta and settings.TOGROUP_SPECS_LINEAS_XLSX:
        ruta = str(settings.TOGROUP_SPECS_LINEAS_XLSX)
    existe = bool(ruta) and Path(ruta).is_file()
    return {
        "ruta": ruta,
        "existe": existe,
        "actualizado_at": specs.get("source_excel_actualizado_at"),
        "actualizado_por": specs.get("source_excel_actualizado_por"),
    }


def actualizar_ruta_specs_lineas(settings: Settings, *, ruta: str, usuario: str) -> dict[str, Any]:
    """Valida y persiste una ruta nueva para `specs_lineas.source_excel` en
    `config.json` -- misma validación que packing. Nunca copia, mueve ni
    modifica el archivo apuntado: solo actualiza dónde buscarlo."""
    ruta_limpia = ruta.strip()
    if not ruta_limpia:
        raise TogroupSpecsLineasInvalidoError("La ruta no puede estar vacía.")
    if "://" in ruta_limpia:
        raise TogroupSpecsLineasInvalidoError("La ruta debe ser una ruta de archivo local o UNC, no una URL.")
    if not ruta_limpia.lower().endswith(".xlsx"):
        raise TogroupSpecsLineasInvalidoError("La ruta debe apuntar a un archivo .xlsx.")

    path = Path(ruta_limpia)
    if not path.is_absolute():
        raise TogroupSpecsLineasInvalidoError(
            "La ruta debe ser absoluta (o UNC, ej. \\\\servidor\\recurso\\archivo.xlsx)."
        )
    try:
        es_archivo = path.is_file()
    except OSError as exc:
        raise TogroupSpecsLineasInvalidoError(
            f"No se pudo acceder a la ruta indicada ({exc.__class__.__name__})."
        ) from exc
    if not es_archivo:
        raise TogroupSpecsLineasInvalidoError(f"No existe el archivo indicado: '{path}'.")
    try:
        with path.open("rb"):
            pass
    except OSError as exc:
        raise TogroupSpecsLineasInvalidoError(
            f"El backend no puede leer el archivo indicado ({exc.__class__.__name__})."
        ) from exc

    advertencia = None
    if Path(tempfile.gettempdir()) in path.parents:
        advertencia = "La ruta está dentro de una carpeta temporal; puede desaparecer sin aviso."

    pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    config_path = pipeline_dir / "config.json"
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    specs = datos.setdefault("specs_lineas", {})
    specs["source_excel"] = str(path)
    ahora = _now()
    specs["source_excel_actualizado_at"] = ahora
    specs["source_excel_actualizado_por"] = usuario
    config_path.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ruta": str(path), "existe": True, "advertencia": advertencia,
        "actualizado_at": ahora, "actualizado_por": usuario,
    }


def obtener_ruta_pipeline_dir(settings: Settings) -> dict[str, Any]:
    """Ruta hoy efectiva de TOGROUP_PIPELINE_DIR: el override de la base
    auxiliar si existe, si no el valor de `.env` -- solo lectura."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_togroup_pipeline_dir_override(conn)
    if fila is not None:
        ruta = fila["ruta"]
        return {
            "ruta": ruta,
            "existe": Path(ruta).is_dir(),
            "actualizado_at": fila["actualizado_at"],
            "actualizado_por": fila["actualizado_por"],
        }
    ruta = str(settings.TOGROUP_PIPELINE_DIR) if settings.TOGROUP_PIPELINE_DIR else None
    return {
        "ruta": ruta,
        "existe": bool(ruta) and Path(ruta).is_dir(),
        "actualizado_at": None,
        "actualizado_por": None,
    }


def actualizar_ruta_pipeline_dir(settings: Settings, *, ruta: str, usuario: str) -> dict[str, Any]:
    """Valida y persiste un override de TOGROUP_PIPELINE_DIR en la base
    auxiliar (nunca en `config.json`: ese archivo vive DENTRO de la carpeta
    que se está reconfigurando). Si `BASURA_UI` no existe todavía dentro de
    la carpeta indicada no bloquea el guardado -- es solo informativo, el
    scraper externo puede crearla después."""
    ruta_limpia = ruta.strip()
    if not ruta_limpia:
        raise TogroupPipelineDirInvalidoError("La ruta no puede estar vacía.")
    if "://" in ruta_limpia:
        raise TogroupPipelineDirInvalidoError("La ruta debe ser una ruta local o UNC, no una URL.")

    path = Path(ruta_limpia)
    if not path.is_absolute():
        raise TogroupPipelineDirInvalidoError(
            "La ruta debe ser absoluta (o UNC, ej. \\\\servidor\\recurso\\carpeta)."
        )
    try:
        es_directorio = path.is_dir()
    except OSError as exc:
        raise TogroupPipelineDirInvalidoError(
            f"No se pudo acceder a la ruta indicada ({exc.__class__.__name__})."
        ) from exc
    if not es_directorio:
        raise TogroupPipelineDirInvalidoError(f"No existe (o no es una carpeta) la ruta indicada: '{path}'.")

    advertencia = None
    if not (path / "BASURA_UI").is_dir():
        advertencia = "La carpeta 'BASURA_UI' todavía no existe dentro de esta ruta."

    ahora = _now()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.set_togroup_pipeline_dir_override(conn, ruta=str(path), usuario=usuario, ahora=ahora)

    return {
        "ruta": str(path), "existe": True, "advertencia": advertencia,
        "actualizado_at": ahora, "actualizado_por": usuario,
    }


@dataclass(frozen=True)
class _FilaPacking:
    """Una fila ya normalizada de la hoja de packings -- ver
    `_leer_filas_packing_cacheado`. `prefijo_real_crudo` se guarda SIN
    normalizar (con el "P"/"p" inicial que tuviera en el Excel, o sin él)
    porque el mensaje de error de `resolver_modelos_packing_con_new` lo
    muestra tal cual venía, nunca reescrito."""
    pck: int
    tiene_desc_pck: bool
    prefijo_real_crudo: str
    new: bool
    modelo: str
    #: EMP y PROVEE de la fila (Control Packing UL); vacíos si la hoja no los trae.
    emp: str = ""
    proveedor: str = ""


@functools.lru_cache(maxsize=1)
def _leer_filas_packing_cacheado(
    source_excel: Path, mtime_ns: int, size: int, sheet: str, header_row: int, modelo_col: str,
) -> tuple[bool, tuple[_FilaPacking, ...]]:
    """Parsea la hoja de packings UNA sola vez por versión del archivo.

    Medido por la orquestadora (Fase 6, 2026-09-23): abrir este Excel con
    openpyxl en CADA llamada a `resolver_modelos_packing` era el 98% del
    tiempo del catálogo de fotos (5.5s en frío, se repetía en cada vuelta a
    `CapturaPanel` y en cada invalidación). `mtime_ns`+`size` en la clave --
    el llamador hace el `stat()` (barato) y si el archivo no cambió desde la
    última vez, esto ni se reejecuta. `maxsize=1`: solo el archivo de
    packings vigente hace falta cacheado, nunca versiones viejas.

    Devuelve TODAS las filas con un `Nª PCK` entero válido y un modelo no
    vacío -- el filtro por prefijo/número/NEW es tarea del LLAMADOR
    (`resolver_modelos_packing_con_new`), en memoria, para poder pedir el
    mismo archivo ya leído con criterios distintos (otro packing, otro
    `solo_new`) sin volver a abrirlo.
    """
    wb = openpyxl.load_workbook(source_excel, read_only=True, data_only=True)
    try:
        if sheet not in wb.sheetnames:
            raise TogroupPackingInvalidoError(f"No existe la hoja '{sheet}' en '{source_excel}'. Hojas: {wb.sheetnames}.")
        ws = wb[sheet]
        rows_iter = ws.iter_rows(values_only=True)
        for _ in range(header_row - 1):
            next(rows_iter, None)
        encabezados = list(next(rows_iter, ()) or ())
        idx = {str(h).strip(): i for i, h in enumerate(encabezados) if h is not None}

        faltantes = [c for c in ("Nª PCK", modelo_col) if c not in idx]
        if faltantes:
            raise TogroupPackingInvalidoError(f"Faltan columnas {faltantes} en la hoja '{sheet}'. Encontradas: {sorted(idx)}.")
        filas_crudas = [f for f in rows_iter if f]
        idx_new = columna_new(encabezados, filas_crudas)
        tiene_columna_new = idx_new is not None
        idx_pck = idx["Nª PCK"]
        idx_desc_pck = idx.get("Nª DESC PCK")  # opcional, igual que en el script original
        idx_modelo = idx[modelo_col]
        idx_emp, idx_prov = idx.get("EMP"), idx.get("PROVEE")

        filas: list[_FilaPacking] = []
        for fila in filas_crudas:
            pck_valor = fila[idx_pck] if idx_pck < len(fila) else None
            try:
                pck = int(pck_valor)
            except (TypeError, ValueError):
                continue
            tiene_desc_pck = idx_desc_pck is not None
            prefijo_real_crudo = ""
            if tiene_desc_pck:
                desc = str(fila[idx_desc_pck] if idx_desc_pck < len(fila) else "" or "").strip()
                marcador = f"-{pck}-"
                prefijo_real_crudo = desc.split(marcador, 1)[0] if marcador in desc else desc
            new = False
            if tiene_columna_new:
                new_valor = str(fila[idx_new] if idx_new < len(fila) else "" or "").strip().upper()
                new = new_valor == "NEW"
            modelo = str(fila[idx_modelo] if idx_modelo < len(fila) else "" or "").strip()
            if not modelo or modelo.lower() == "nan":
                continue
            def texto(i):
                return str(fila[i] or "").strip() if i is not None and i < len(fila) else ""

            filas.append(_FilaPacking(
                pck=pck, tiene_desc_pck=tiene_desc_pck, prefijo_real_crudo=prefijo_real_crudo, new=new, modelo=modelo,
                emp=texto(idx_emp), proveedor=texto(idx_prov),
            ))
        return tiene_columna_new, tuple(filas)
    finally:
        wb.close()


def packings_del_excel(pipeline_dir: Path) -> dict[str, tuple[str, str]]:
    """Cada packing del Excel de packings ("P2026-90") con el EMP y PROVEE de su
    primera fila -- mismo archivo ya leído y cacheado que `resolver_modelos_packing_con_new`."""
    cfg = _leer_config_packings(pipeline_dir)
    source_excel = cfg["source_excel"]
    st = source_excel.stat()
    _new, filas = _leer_filas_packing_cacheado(
        source_excel, st.st_mtime_ns, st.st_size, cfg["sheet"], cfg["header_row"], cfg["modelo_col"],
    )
    packings: dict[str, tuple[str, str]] = {}
    for f in filas:
        prefijo = f.prefijo_real_crudo.strip().lstrip("Pp")
        if prefijo:
            packings.setdefault(f"P{prefijo}-{f.pck}", (f.emp, f.proveedor))
    return packings


def resolver_modelos_packing_con_new(
    pipeline_dir: Path, prefijo: str, numero: int, solo_new: bool = True,
) -> list[tuple[str, bool]]:
    """Modelos de un packing con su flag `es_new`, EXACTO a
    `extraer_modelos_packing_new.py` cuando `solo_new=True` (comportamiento
    por defecto, ver `resolver_modelos_packing` -- wrapper fino de esto,
    mismo filtro de siempre): mismo archivo (`packings.source_excel` del
    `config.json` real del pipeline), misma hoja, columnas por ENCABEZADO
    (nunca por posición), mismo filtro (`Nª PCK` + prefijo de `Nª DESC PCK`
    cuando existe esa columna, solo NEW), deduplicado preservando el orden
    de aparición.

    Con `solo_new=False` (Fase 6, catálogo "Todos"): mismo packing/prefijo,
    sin filtrar por NEW -- la columna NEW se vuelve opcional en ese modo
    (si no existe, todos los modelos salen con `es_new=False`).

    Simplificación deliberada frente al script original: el prefijo/número
    siempre vienen explícitos de la interfaz (los dos campos del selector
    "Packing") -- no se replica su respaldo de leer CONSULTA!N2/N3 cuando
    faltan, porque en este flujo nunca faltan.

    Si el resultado queda vacío, nunca devuelve `[]`: levanta
    `TogroupPackingInvalidoError`/`TogroupPackingSinColumnaNewError` con el
    motivo específico (número inexistente / prefijo que no coincide, con
    los prefijos reales encontrados / packing sin ningún item NEW / sin
    columna NEW cuando se la necesita), reusando los datos ya recorridos.

    La comparación de prefijo tolera una "P"/"p" inicial de más o de menos
    en cualquiera de los dos lados (pedido explícito del usuario tras el
    reporte del packing "2026-74"): "2026", "P2026" y "p2026" resuelven al
    mismo packing contra un valor real "P2026-74-...". Solo se quita esa
    letra para comparar -- el prefijo que tecleó el usuario no se reescribe
    en ningún lado (ni en el resultado, ni en el mensaje de error).
    """
    cfg = _leer_config_packings(pipeline_dir)
    source_excel = cfg["source_excel"]
    if not source_excel.exists():
        raise TogroupPackingInvalidoError(f"No existe el Excel de packings: '{source_excel}'.")

    st = source_excel.stat()
    tiene_columna_new, filas = _leer_filas_packing_cacheado(
        source_excel, st.st_mtime_ns, st.st_size, cfg["sheet"], cfg["header_row"], cfg["modelo_col"],
    )
    if solo_new and not tiene_columna_new:
        # Confirmado corriendo el propio extraer_modelos_packing_new.py
        # ORIGINAL contra el archivo real: falla igual (ValueError). No es
        # un defecto de esta réplica -- el archivo productivo hoy no tiene
        # esa columna. No se inventa otra interpretación, no se seleccionan
        # todos los modelos, no se toca el archivo, no se arranca el
        # scraper: se corta acá con un código propio y reconocible.
        raise TogroupPackingSinColumnaNewError(
            "El archivo de contenedores no contiene la columna NEW requerida para filtrar este packing."
        )

    prefijo_normalizado = prefijo[1:] if prefijo[:1] in ("P", "p") else prefijo
    resultado: list[tuple[str, bool]] = []
    vistos: set[str] = set()
    pck_encontrado = False
    prefijo_coincide = False
    prefijos_reales: set[str] = set()
    for fila in filas:
        if fila.pck != numero:
            continue
        pck_encontrado = True
        if fila.tiene_desc_pck:
            crudo = fila.prefijo_real_crudo
            prefijo_real_normalizado = crudo[1:] if crudo[:1] in ("P", "p") else crudo
            if prefijo_real_normalizado != prefijo_normalizado:
                prefijos_reales.add(crudo)
                continue
        prefijo_coincide = True
        if solo_new and not fila.new:
            continue
        clave = fila.modelo.upper()
        if clave in vistos:
            continue
        vistos.add(clave)
        resultado.append((fila.modelo, fila.new))

    if not resultado:
        # Diagnóstico barato con lo ya recorrido -- no reabre el archivo,
        # no reinterpreta datos, no elige modelos alternativos. Solo dice
        # en cuál de los filtros se quedó sin nada, para no obligar a abrir
        # el Excel a mano cada vez (ver packing_columna_new_header_vacio).
        if not pck_encontrado:
            raise TogroupPackingInvalidoError(
                f"No existe ningún packing número {numero} en la hoja '{cfg['sheet']}'."
            )
        if not prefijo_coincide:
            encontrados = ", ".join(f"{p}-{numero}" for p in sorted(prefijos_reales))
            raise TogroupPackingInvalidoError(
                f"No se encontraron packings con prefijo '{prefijo}' para el número {numero}. "
                f"Prefijos que sí existen para ese número: {encontrados or 'ninguno reconocible'}."
            )
        if solo_new:
            raise TogroupPackingInvalidoError(
                f"El packing {prefijo}-{numero} existe pero no tiene ningún item marcado NEW hoy."
            )
        raise TogroupPackingInvalidoError(f"El packing {prefijo}-{numero} existe pero no tiene ningún modelo.")
    return resultado


def resolver_modelos_packing(pipeline_dir: Path, prefijo: str, numero: int) -> list[str]:
    """Modelos NEW de un packing -- wrapper fino de
    `resolver_modelos_packing_con_new(..., solo_new=True)`, mismo
    comportamiento exacto de siempre (ver ese docstring)."""
    return [modelo for modelo, _es_new in resolver_modelos_packing_con_new(pipeline_dir, prefijo, numero, solo_new=True)]


def modelos_packing_para_lote(settings: Settings, pipeline_dir: Path, prefijo: str, numero: int) -> list[str]:
    """Lo que "Iniciar lote" scrapea de un packing (2026-11-26): los marcados NEW y, además, todo
    modelo que no tenga ficha en la base de productos (BD_PRODUCTOS). El Excel de packings no
    siempre marca NEW, y un modelo sin marcar quedaba sin scrapear y sin foto de referencia. La
    columna NEW pasa a ser opcional: sin ella, entran solo los que no tienen ficha."""
    from app.services import excel_reader  # perezoso: el módulo del pipeline no carga el XLSM al importarse

    pares = resolver_modelos_packing_con_new(pipeline_dir, prefijo, numero, solo_new=False)
    con_ficha = excel_reader.get_bd_productos_cache(settings).index_modelo
    modelos = [m for m, es_new in pares if es_new or normalize_modelo(m).normalized not in con_ficha]
    if not modelos:
        raise TogroupPackingInvalidoError(
            f"El packing {prefijo}-{numero} no tiene modelos NEW ni modelos sin ficha en la base de productos."
        )
    return modelos


# --------------------------------------------------------------------------
# Recuperación de lotes huérfanos (corte 1.1)
# --------------------------------------------------------------------------

def recuperar_lotes_huerfanos(settings: Settings) -> list[str]:
    """Recupera lotes activos (`RESOLVIENDO`/`SCRAPEANDO`) que ya no tienen un
    worker real corriendo detrás -- sin ningún UPDATE manual. Idempotente:
    un lote ya recuperado queda en `INTERRUMPIDO`, que no es un estado
    "activo", así que una segunda llamada no vuelve a tocarlo.

    Se llama al arrancar el backend (`main.py`) y al principio de
    `crear_lote` -- así cubre tanto "el backend se reinició" como "el lote
    de la instancia actual se colgó" sin depender de un arranque para
    liberarse.
    """
    ahora_dt = datetime.now()
    ahora = ahora_dt.isoformat()
    recuperados: list[str] = []
    with history_db.session(settings.META_DB_PATH) as conn:
        for batch in history_db.list_togroup_batches_activos(conn):
            motivo: Optional[str] = None
            if batch["instance_token"] != INSTANCE_TOKEN:
                motivo = "el backend se reinició -- este lote es de una corrida anterior"
            else:
                heartbeat = batch["heartbeat_at"]
                vencido = True
                if heartbeat:
                    try:
                        vencido = (
                            (ahora_dt - datetime.fromisoformat(heartbeat)).total_seconds()
                            > settings.TOGROUP_HEARTBEAT_STALE_SECONDS
                        )
                    except ValueError:
                        vencido = True
                if vencido:
                    motivo = f"sin actividad por más de {settings.TOGROUP_HEARTBEAT_STALE_SECONDS}s"

            if motivo is None:
                continue  # lote real, activo, de esta instancia, con heartbeat reciente -- no se toca

            history_db.update_togroup_batch(
                conn, batch["batch_id"], estado="INTERRUMPIDO",
                paso_actual=f"El backend interrumpió este lote ({motivo}). Los resultados ya obtenidos se conservan.",
                error=f"Lote huérfano recuperado automáticamente: {motivo}.",
                terminado_at=ahora, actualizado_at=ahora,
            )
            for it in history_db.list_togroup_batch_items(conn, batch["batch_id"]):
                if it["estado"] in _ITEM_ESTADOS_INTERRUMPIBLES:
                    history_db.update_togroup_batch_item(
                        conn, batch["batch_id"], it["codigo_ingresado"],
                        estado="INTERRUMPIDO", actualizado_at=ahora,
                    )
            recuperados.append(batch["batch_id"])
    return recuperados


def cancelar_lote(settings: Settings, batch_id: str) -> None:
    """Pide una cancelación cooperativa. No termina el subprocess aquí
    mismo: el hilo vigilante de `_ejecutar_lote` lo hace (terminate -> espera
    -> kill si hace falta) para no bloquear la petición HTTP."""
    with history_db.session(settings.META_DB_PATH) as conn:
        batch = history_db.get_togroup_batch(conn, batch_id)
        if batch is None:
            raise TogroupBatchNotFoundError(f"No existe el lote '{batch_id}'.")
        if batch["estado"] not in ("RESOLVIENDO", "SCRAPEANDO"):
            raise TogroupBatchNoActivoError(
                f"El lote '{batch_id}' ya no está activo (estado actual: {batch['estado']})."
            )
        history_db.update_togroup_batch(conn, batch_id, cancel_requested=1, actualizado_at=_now())


def crear_lote(
    settings: Settings, *, usuario: str, modo: str = "modelos",
    codigos: Optional[list[str]] = None, packing_prefix: Optional[str] = None,
    packing_numero: Optional[int] = None, workers_copilot: int = 1, forzar_scraping: bool = False,
    incluir_repuestos: bool = False,
) -> str:
    """`incluir_repuestos` apagado (lo normal): los repuestos -SP- no entran al lote
    (su ficha sale de Repuestos TOTAL); el bot igual les baja la foto de AMS.
    Encendido: entran y van a Copilot con esa foto + la ficha de Repuestos TOTAL."""
    pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    recuperar_lotes_huerfanos(settings)  # antes de aceptar un lote nuevo -- ver docstring
    codigos = codigos or []

    # Fuera de la transacción de abajo: leer la base de productos puede tardar (caché fría).
    modelos_packing: list[str] = []
    if modo == "packing":
        if not packing_prefix or packing_numero is None:
            raise TogroupPackingInvalidoError("El modo packing requiere prefijo y número.")
        modelos_packing = modelos_packing_para_lote(settings, pipeline_dir, packing_prefix, packing_numero)

    # Un packing cuyos modelos YA se scrapearon nunca se vuelve a scrapear por
    # descuido: se arma con lo guardado (fuentes recalculadas del disco). Solo
    # `forzar_scraping` (botón "Scrapear de nuevo") salta esta regla.
    if modo == "packing" and not forzar_scraping:
        modelos = [m for m in modelos_packing if incluir_repuestos or not es_repuesto(m)]
        with history_db.session(settings.META_DB_PATH) as conn:
            todos_scrapeados = bool(modelos) and all(
                history_db.list_togroup_items_scrapeados_por_modelo(conn, m) for m in modelos
            )
        if todos_scrapeados:
            return armar_lote_desde_packing(
                settings, usuario=usuario, prefijo=packing_prefix, numero=packing_numero,
                incluir_repuestos=incluir_repuestos,
            )["batch_id"]

    with history_db.session(settings.META_DB_PATH) as conn:
        if history_db.batch_en_curso_existe(conn):
            raise TogroupBatchEnCursoError(
                "Ya hay un lote en la etapa de scraping TOGroup. Espera a que termine antes de iniciar otro."
            )

        batch_id = uuid.uuid4().hex
        ahora = _now()
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario=usuario, creado_at=ahora,
            codigos_json=json.dumps(codigos, ensure_ascii=False),
            modo=modo, packing_prefix=packing_prefix, packing_numero=packing_numero,
            workers_copilot=workers_copilot, estado="RESOLVIENDO",
            paso_actual=(
                "Resolviendo códigos contra ZK_ORDENAMIENTO.xlsx" if modo == "modelos"
                else f"Buscando modelos NEW y sin ficha del packing {packing_prefix}-{packing_numero}"
            ),
            error=None, instance_token=INSTANCE_TOKEN, backend_pid=os.getpid(),
            heartbeat_at=ahora, actualizado_at=ahora,
        )

        if modo == "packing":
            items: list[dict[str, Any]] = [
                {
                    "codigo_ingresado": modelo, "modelo_resuelto": modelo, "estado": "PENDIENTE",
                    "observacion_resolucion": None, "actualizado_at": ahora,
                }
                for modelo in modelos_packing
            ]
        else:
            cache = zk_consulta_service.get_consulta_cache(settings)
            items = []
            for codigo in codigos:
                codigo_limpio = codigo.strip()
                if not codigo_limpio:
                    continue
                modelo, estado, observacion = resolver_codigo(cache, codigo_limpio)
                items.append({
                    "codigo_ingresado": codigo_limpio, "modelo_resuelto": modelo,
                    "estado": estado, "observacion_resolucion": observacion, "actualizado_at": ahora,
                })
        solo_fotos: list[str] = []
        if not incluir_repuestos:
            solo_fotos = sorted({
                it["modelo_resuelto"] for it in items if it["estado"] == "PENDIENTE" and es_repuesto(it["modelo_resuelto"])
            })
            items = [it for it in items if not es_repuesto(it["modelo_resuelto"])]
        # Un código repetido en la lista pegada (o en el packing) entra una sola vez: la
        # base no admite dos filas con el mismo código en un lote (error 500 el 2026-11-03).
        items = list({it["codigo_ingresado"].upper(): it for it in items}.values())
        history_db.insert_togroup_batch_items(conn, batch_id, items)

    threading.Thread(target=_ejecutar_lote, args=(settings, batch_id, solo_fotos), daemon=True).start()
    return batch_id


# --------------------------------------------------------------------------
# Reutilización de fuentes ya scrapeadas (fase 2B.3). Encargo explícito:
# muchos modelos ya pasaron por el scraper de TOGroup en un lote anterior --
# forzar un scraping nuevo solo para poder mandarlos a Copilot es trabajo
# repetido e innecesario. `listar_items_con_fuentes` es el catálogo de solo
# lectura; `reutilizar_fuentes` clona esas fuentes en un lote/ítem NUEVO
# (identidad propia, copilot_intentos=0) -- nunca reescribe ni reintenta el
# ítem de origen, eso lo sigue prohibiendo `repreparar_con_version`.
# --------------------------------------------------------------------------

def listar_items_con_fuentes(
    settings: Settings, *, limite: int = 200, mostrar_limite: int = 30
) -> list[dict[str, Any]]:
    """Ítems de cualquier lote con `fuentes_json` ya guardado, deduplicados
    por modelo (se queda con la ocurrencia más reciente de cada uno) -- para
    elegir cuál reutilizar sin volver a scrapear TOGroup. `limite` acota
    cuántas filas crudas se escanean para el dedup (cobertura histórica);
    `mostrar_limite` acota cuántos modelos ya deduplicados se devuelven."""
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = history_db.list_togroup_items_con_fuentes(conn, limite=limite)
    vistos: dict[str, dict[str, Any]] = {}
    for fila in filas:
        modelo = fila["modelo_resuelto"] or fila["codigo_ingresado"]
        if modelo in vistos:
            continue
        sku_ingresado, descripcion = _sku_y_descripcion_de_fuentes(fila)
        vistos[modelo] = {
            "batch_id": fila["batch_id"], "codigo_ingresado": fila["codigo_ingresado"],
            "modelo_resuelto": fila["modelo_resuelto"], "sku_ingresado": sku_ingresado,
            "descripcion": descripcion, "estado": fila["estado"],
            "prompt_version": fila["prompt_version"],
            "copilot_intentos": int(fila["copilot_intentos"] or 0),
            "preparado_en": fila["preparado_en"],
        }
    return list(vistos.values())[:mostrar_limite]


def reutilizar_fuentes_lote(
    settings: Settings, *, usuario: str, origenes: list[tuple[str, str]], estricto: bool = False,
) -> dict[str, Any]:
    """Crea UN SOLO lote nuevo con varios ítems, cada uno copiando
    `fuentes_json`/medida/peso YA guardados de un origen `(batch_id_origen,
    codigo_origen)` (cualquier lote, cualquier estado) -- nunca dispara el
    scraper de TOGroup. Cada ítem nuevo nace con identidad propia
    (`copilot_intentos=0`, sin token de ejecución): no es un reintento del
    ítem de origen, es un caso nuevo con datos conocidos; el origen nunca se
    toca ni se reintenta (solo lectura).

    `estricto=False` (uso por lote, endpoint plural): un origen inválido
    (no existe, sin `fuentes_json`, o `codigo_ingresado` repetido dentro de
    la misma selección) no tumba a los demás -- queda en `omitidos`, mismo
    shape que ya usa `copilot_encolar` para reportar parciales
    (`togroup_pipeline.py`, `resultados`/`encolado`/`motivo`). `estricto=True`
    (uso por `reutilizar_fuentes`, wrapper de un solo origen) propaga el
    primer fallo tal cual, para conservar su contrato de siempre (404/422)."""
    if not origenes:
        raise TogroupReprocesoInvalidoError("No se indicó ningún origen para reutilizar.")
    nuevo_batch_id = uuid.uuid4().hex
    ahora = _now()
    omitidos: list[dict[str, Optional[str]]] = []
    codigos_usados: set[str] = set()
    batch_creado = False
    with history_db.session(settings.META_DB_PATH) as conn:
        for batch_id_origen, codigo_origen in origenes:
            try:
                if codigo_origen in codigos_usados:
                    raise TogroupReprocesoInvalidoError(
                        f"El código '{codigo_origen}' ya se incluyó una vez en este lote nuevo."
                    )
                origen = history_db.get_togroup_batch_item(conn, batch_id_origen, codigo_origen)
                if origen is None:
                    raise TogroupBatchNotFoundError(
                        f"No existe el item '{codigo_origen}' en el lote '{batch_id_origen}'."
                    )
                if not origen["fuentes_json"]:
                    raise TogroupReprocesoInvalidoError(
                        f"El item '{codigo_origen}' no tiene fuentes guardadas para reutilizar."
                    )
            except (TogroupBatchNotFoundError, TogroupReprocesoInvalidoError) as exc:
                if estricto:
                    raise
                omitidos.append({"codigo_ingresado": codigo_origen, "motivo": str(exc)})
                continue

            if not batch_creado:
                history_db.create_togroup_batch(
                    conn, batch_id=nuevo_batch_id, usuario=usuario, creado_at=ahora,
                    codigos_json=json.dumps([o[1] for o in origenes], ensure_ascii=False),
                    modo="modelos", packing_prefix=None, packing_numero=None,
                    workers_copilot=1, estado="ESPERANDO_COPILOT",
                    paso_actual=(
                        f"Fuentes reutilizadas del lote {batch_id_origen[:8]}… (sin scraping nuevo)."
                        if len(origenes) == 1 else
                        f"Fuentes reutilizadas de {len(origenes)} item(s) (sin scraping nuevo)."
                    ),
                    error=None, instance_token=INSTANCE_TOKEN, backend_pid=os.getpid(),
                    heartbeat_at=ahora, actualizado_at=ahora,
                )
                batch_creado = True
            history_db.insert_togroup_batch_items(conn, nuevo_batch_id, [{
                "codigo_ingresado": codigo_origen, "modelo_resuelto": origen["modelo_resuelto"],
                "estado": "ESPERANDO_COPILOT",
                "observacion_resolucion": f"Fuentes reutilizadas del lote {batch_id_origen[:8]}… (sin scraping nuevo).",
                "actualizado_at": ahora,
            }])
            history_db.update_togroup_batch_item(
                conn, nuevo_batch_id, codigo_origen,
                fuentes_json=origen["fuentes_json"], medida=origen["medida"], peso=origen["peso"],
                actualizado_at=ahora,
            )
            codigos_usados.add(codigo_origen)

        if not batch_creado:
            raise TogroupReprocesoInvalidoError(
                "Ninguno de los items seleccionados tiene fuentes guardadas para reutilizar."
            )
    return {"batch_id": nuevo_batch_id, "omitidos": omitidos}


def armar_lote_desde_packing(
    settings: Settings, *, usuario: str, prefijo: str, numero: int, incluir_repuestos: bool = False,
) -> dict[str, Any]:
    """Un packing ya scrapeado -> UN lote nuevo con sus modelos NEW y sin ficha listos
    para encolar a Copilot, sin volver a tocar TOGroup. Modelos: los mismos que
    resuelve el scraping por packing (`modelos_packing_para_lote`). Por modelo, de
    su ocurrencia más reciente en cualquier lote se toma medida/peso (dato del
    scraper) y las fuentes se RECALCULAN del disco con la plantilla autorizada de
    la cola (`preparar_fuentes_y_prompt`): así reflejan las fotos/specs de hoy.
    Nunca encola ni envía: encolar sigue siendo un clic explícito. Un modelo sin
    scraping previo va a `omitidos`; uno cuya preparación falló, a `con_problemas`."""
    pipeline_dir, _venv = _requerir_pipeline_configurado(settings)
    modelos = modelos_packing_para_lote(settings, pipeline_dir, prefijo, numero)
    return _armar_lote_con_scraping_previo(
        settings, usuario=usuario, modelos=modelos, incluir_repuestos=incluir_repuestos,
        origen=f"el packing {prefijo}-{numero}", modo="packing", packing_prefix=prefijo, packing_numero=numero,
    )


def armar_lote_desde_modelos(
    settings: Settings, *, usuario: str, codigos: list[str], incluir_repuestos: bool = False,
) -> dict[str, Any]:
    """Lo mismo que `armar_lote_desde_packing` para una lista pegada de Modelo/SKU:
    cada código se resuelve contra ZK igual que al crear el lote (`resolver_codigo`);
    uno que no resuelve va a `omitidos` con su motivo."""
    cache = zk_consulta_service.get_consulta_cache(settings)
    modelos: list[str] = []
    omitidos: list[dict[str, str]] = []
    for codigo in dict.fromkeys(c.strip() for c in codigos if c.strip()):
        modelo, estado, observacion = resolver_codigo(cache, codigo)
        if estado == "PENDIENTE" and modelo:
            modelos.append(modelo)
        else:
            omitidos.append({"codigo_ingresado": codigo, "motivo": observacion or "No se pudo resolver en ZK."})
    if not modelos:
        raise TogroupReprocesoInvalidoError("Ningún código de la lista se resolvió a un modelo.")
    return _armar_lote_con_scraping_previo(
        settings, usuario=usuario, modelos=list(dict.fromkeys(modelos)), incluir_repuestos=incluir_repuestos,
        origen="la lista de modelos", omitidos=omitidos,
    )


def _armar_lote_con_scraping_previo(
    settings: Settings, *, usuario: str, modelos: list[str], incluir_repuestos: bool, origen: str,
    modo: str = "modelos", packing_prefix: Optional[str] = None, packing_numero: Optional[int] = None,
    omitidos: Optional[list[dict[str, str]]] = None,
) -> dict[str, Any]:
    nuevo_batch_id = uuid.uuid4().hex
    ahora = _now()
    omitidos = list(omitidos or [])
    total = len(modelos) + len(omitidos)
    with history_db.session(settings.META_DB_PATH) as conn:
        origenes = {}
        respaldos: dict[str, list[str]] = {}
        for modelo in modelos:
            if es_repuesto(modelo) and not incluir_repuestos:
                omitidos.append({"codigo_ingresado": modelo, "motivo": (
                    "Repuesto -SP-: su ficha sale de Repuestos TOTAL (envío de repuestos a Copilot apagado).")})
                continue
            filas = history_db.list_togroup_items_scrapeados_por_modelo(conn, modelo)
            if not filas:
                omitidos.append({"codigo_ingresado": modelo, "motivo": "Nunca se scrapeó en TOGroup."})
                continue
            origenes[modelo] = filas[0]
            espec = _respaldo_especificaciones(filas)
            if espec:
                respaldos[modelo] = espec
        if not origenes:
            raise TogroupReprocesoInvalidoError(
                f"Ningún modelo de {origen} tiene scraping previo; hay que scrapearlo."
            )
        history_db.create_togroup_batch(
            conn, batch_id=nuevo_batch_id, usuario=usuario, creado_at=ahora,
            codigos_json=json.dumps(list(origenes), ensure_ascii=False),
            modo=modo, packing_prefix=packing_prefix, packing_numero=packing_numero,
            workers_copilot=1, estado="ESPERANDO_COPILOT",
            paso_actual=f"Armado desde {origen} con scraping previo (sin scraping nuevo).",
            error=None, instance_token=INSTANCE_TOKEN, backend_pid=os.getpid(),
            heartbeat_at=ahora, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, nuevo_batch_id, [
            {
                "codigo_ingresado": modelo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
                "observacion_resolucion": f"Scraping previo del lote {fila['batch_id'][:8]}… (sin scraping nuevo).",
                "actualizado_at": ahora,
            }
            for modelo, fila in origenes.items()
        ])
        for modelo, fila in origenes.items():
            history_db.update_togroup_batch_item(
                conn, nuevo_batch_id, modelo, medida=fila["medida"], peso=fila["peso"], actualizado_at=ahora,
            )

    # Fuera de la sesión: cada preparación abre y cierra la suya (ver `_finalizar_scraping`).
    for modelo in origenes:
        preparar_fuentes_y_prompt(
            settings, nuevo_batch_id, modelo, version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
            especificaciones_respaldo=respaldos.get(modelo),
        )
    with history_db.session(settings.META_DB_PATH) as conn:
        items = history_db.list_togroup_batch_items(conn, nuevo_batch_id)
    con_problemas = []
    for it in items:
        if not it["prompt_preparado"] or it["estado"] != "ESPERANDO_COPILOT":
            motivo = it["observacion_resolucion"] or "No quedó preparado."
        elif not json.loads(it["fuentes_json"]).get("especificaciones"):
            # Misma barrera que el bridge al enviar: sin texto técnico no sale a Copilot.
            motivo = "Sin texto técnico (especificaciones) en ningún scrap: no se enviaría; hay que re-scrapearlo."
        else:
            continue
        con_problemas.append({"codigo_ingresado": it["codigo_ingresado"], "motivo": motivo})
    return {
        "batch_id": nuevo_batch_id, "total": total, "listos": len(items) - len(con_problemas),
        "omitidos": omitidos, "con_problemas": con_problemas,
    }


def reutilizar_fuentes(settings: Settings, *, usuario: str, batch_id_origen: str, codigo_origen: str) -> str:
    """Wrapper de un solo origen sobre `reutilizar_fuentes_lote` (`estricto=True`)
    -- nunca duplica la lógica de clonado, que vive únicamente ahí. Mismo
    contrato de siempre: 404 si el origen no existe, 422 si no tiene fuentes."""
    resultado = reutilizar_fuentes_lote(
        settings, usuario=usuario, origenes=[(batch_id_origen, codigo_origen)], estricto=True,
    )
    return resultado["batch_id"]


def _sku_y_descripcion_de_fuentes(it: Any) -> tuple[Optional[str], Optional[str]]:
    """Corrección 3: expone `sku_ingresado`/`descripcion` a nivel de item
    parseando `fuentes_json` ya guardado -- nunca se duplica en una columna
    nueva, se reusa lo que `construir_fuentes` ya calculó.

    `descripcion_corregida` (fase 2026-09-28) tiene prioridad sobre la
    original si Copilot propuso una tras resolver una auditoría -- nunca
    toca `fuentes_json` ni ninguna fuente real, la antepone acá nomás."""
    fuentes_json = it["fuentes_json"]
    sku_ingresado, descripcion = None, None
    if fuentes_json:
        try:
            datos = json.loads(fuentes_json)
            sku_ingresado, descripcion = datos.get("sku_ingresado"), datos.get("descripcion")
        except (TypeError, ValueError):
            pass
    try:
        descripcion = it["descripcion_corregida"] or descripcion
    except (IndexError, KeyError):
        pass  # fila de un SELECT parcial sin esta columna -- no rompe
    return sku_ingresado, descripcion


def obtener_ultimo_lote(settings: Settings) -> Optional[dict[str, Any]]:
    """El lote más reciente, o `None` si nunca se creó ninguno. Para que la
    pestaña de fichas TOGroup abierta en frío adopte el último lote sola."""
    with history_db.session(settings.META_DB_PATH) as conn:
        batch = history_db.get_ultimo_togroup_batch(conn)
        if batch is None:
            return None
        return get_estado(settings, batch["batch_id"])


def get_estado(settings: Settings, batch_id: str) -> dict[str, Any]:
    with history_db.session(settings.META_DB_PATH) as conn:
        batch = history_db.get_togroup_batch(conn, batch_id)
        if batch is None:
            raise TogroupBatchNotFoundError(f"No existe el lote '{batch_id}'.")
        items = history_db.list_togroup_batch_items(conn, batch_id)

    return {
        "batch_id": batch["batch_id"],
        "usuario": batch["usuario"],
        "estado": batch["estado"],
        "paso_actual": batch["paso_actual"],
        "modo": batch["modo"],
        "packing_prefix": batch["packing_prefix"],
        "packing_numero": batch["packing_numero"],
        "workers_copilot": batch["workers_copilot"],
        "creado_at": batch["creado_at"],
        "actualizado_at": batch["actualizado_at"],
        "error": batch["error"],
        "items": [
            {
                "codigo_ingresado": it["codigo_ingresado"],
                "modelo_resuelto": it["modelo_resuelto"],
                "estado": it["estado"],
                **dict(zip(("estado_scraping", "estado_copilot"), estado_presentacion.derivar_estados_presentacion(dict(it)))),
                **dict(zip(("sku_ingresado", "descripcion"), _sku_y_descripcion_de_fuentes(it))),
                "descripcion_corregida": bool(it["descripcion_corregida"]),
                "especificaciones": it["especificaciones"],
                "aplicacion": it["aplicacion"],
                "recomendacion": it["recomendacion"],
                "observacion": it["observacion"],
                "accesorios": it["accesorios"],
                "empaque": it["empaque"],
                "medida": it["medida"],
                "peso": it["peso"],
                "pregunta_auditoria": it["pregunta_auditoria"],
                "observacion_resolucion": it["observacion_resolucion"],
                "prompt_preparado": bool(it["prompt_preparado"]),
                "prompt_version": it["prompt_version"],
                "preparado_en": it["preparado_en"],
                "respuesta_cruda_copilot": it["respuesta_cruda_copilot"],
                "perfil_copilot": it["perfil_copilot"],
                "copilot_chat_url": it["copilot_chat_url"],
                "copilot_intentos": int(it["copilot_intentos"] or 0),
                "copilot_enviado_en": it["copilot_enviado_en"],
                "copilot_respondido_en": it["copilot_respondido_en"],
                "copilot_error": it["copilot_error"],
                "normalizacion_reasoning_aplicada": bool(it["normalizacion_reasoning_aplicada"] or 0),
                "normalizacion_etiquetas_aplicada": bool(it["normalizacion_etiquetas_aplicada"] or 0),
                "copilot_queue_enabled": bool(it["copilot_queue_enabled"] or 0),
                "copilot_queued_at": it["copilot_queued_at"],
                # Solo la PRESENCIA del token, nunca su valor: es un
                # identificador de ejecución, y la interfaz no muestra tokens.
                "copilot_envio_registrado": bool(it["copilot_execution_token"]),
                "auditorias": [
                    {
                        "id": a["id"],
                        "pregunta": a["pregunta"],
                        "respuesta": a["respuesta"],
                        "preguntado_en": a["preguntado_en"],
                        "respondido_en": a["respondido_en"],
                        "estado": a["estado"],
                    }
                    for a in _auditorias_por_item(settings, batch_id, it["codigo_ingresado"])
                ],
            }
            for it in items
        ],
    }


def _auditorias_por_item(settings: Settings, batch_id: str, codigo_ingresado: str) -> list[Any]:
    with history_db.session(settings.META_DB_PATH) as conn:
        return list(history_db.list_togroup_item_audits(conn, batch_id, codigo_ingresado))


def _referencia_chat_segura(chat_url: Optional[str]) -> Optional[str]:
    """Identificador de la conversación SIN credenciales ni URL completa: el
    UUID final de `/chat/conversation/{uuid}`. Una URL base (sin conversación
    específica) no tiene identificador y se declara como tal en vez de
    exportar algo que parezca uno."""
    if not chat_url:
        return None
    if not es_url_conversacion_especifica(chat_url):
        return "SIN CONVERSACION ESPECIFICA"
    return chat_url.rstrip("/").rsplit("/", 1)[-1]


#: Columnas de la exportación (fase 2B.2, UNDÉCIMA PARTE). Una columna
#: INDEPENDIENTE por dato -- nunca dos campos concatenados en una celda. El
#: texto va COMPLETO y en texto plano (nunca HTML ni truncado: el truncado es
#: solo visual, en la grilla). Medida y Peso salen del Excel de TOGroup, no
#: de Copilot, y se exportan tal cual quedaron guardados.
_EXPORT_COLUMNAS: tuple[tuple[str, Any], ...] = (
    ("Codigo ingresado", lambda it: it["codigo_ingresado"]),
    ("SKU", lambda it: it["sku_ingresado"]),
    ("Modelo", lambda it: it["modelo_resuelto"]),
    ("Descripcion", lambda it: it["descripcion"]),
    ("Estado scraping", lambda it: it["estado_scraping"]),
    ("Estado Copilot", lambda it: it["estado_copilot"]),
    ("Especificaciones", lambda it: it["especificaciones"]),
    ("Aplicacion", lambda it: it["aplicacion"]),
    ("Recomendacion", lambda it: it["recomendacion"]),
    ("Observacion", lambda it: it["observacion"]),
    ("Accesorios", lambda it: it["accesorios"]),
    ("Empaque", lambda it: it["empaque"]),
    ("Medida", lambda it: it["medida"]),
    ("Peso", lambda it: it["peso"]),
    ("Auditoria pendiente", lambda it: it["pregunta_auditoria"]),
    ("Error", lambda it: it["copilot_error"] or it["observacion_resolucion"]),
    ("Prompt version", lambda it: it["prompt_version"]),
    ("Chat ID", lambda it: _referencia_chat_segura(it["copilot_chat_url"])),
)


def exportar_xlsx(settings: Settings, batch_id: str) -> bytes:
    estado = get_estado(settings, batch_id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "FICHAS_TOGROUP"
    ws.append([nombre for nombre, _ in _EXPORT_COLUMNAS])
    for it in estado["items"]:
        ws.append([extraer(it) for _, extraer in _EXPORT_COLUMNAS])
    for columna in ws.columns:
        letra = columna[0].column_letter
        ws.column_dimensions[letra].width = 22
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------
# Ejecución de fondo (hilo por lote)
# --------------------------------------------------------------------------

def _actualizar_paso(settings: Settings, batch_id: str, paso_actual: str) -> None:
    ahora = _now()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch(conn, batch_id, paso_actual=paso_actual, actualizado_at=ahora, heartbeat_at=ahora)


def _marcar_batch(settings: Settings, batch_id: str, **campos: Any) -> None:
    ahora = _now()
    campos.setdefault("actualizado_at", ahora)
    campos.setdefault("heartbeat_at", ahora)
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch(conn, batch_id, **campos)


def _marcar_items(settings: Settings, batch_id: str, modelos: list[str], **campos: Any) -> None:
    campos.setdefault("actualizado_at", _now())
    with history_db.session(settings.META_DB_PATH) as conn:
        items = history_db.list_togroup_batch_items(conn, batch_id)
        modelos_set = {m.upper() for m in modelos}
        for it in items:
            if (it["modelo_resuelto"] or "").upper() in modelos_set:
                history_db.update_togroup_batch_item(conn, batch_id, it["codigo_ingresado"], **campos)


def _leer_ruta_modelos_entrada(pipeline_dir: Path) -> Path:
    config_path = pipeline_dir / "config.json"
    datos = json.loads(config_path.read_text(encoding="utf-8"))
    ruta = (datos.get("paths") or {}).get("excel_input")
    if not ruta:
        raise TogroupPipelineNoConfiguradoError(f"'{config_path}' no define paths.excel_input.")
    return Path(ruta)


def _escribir_modelos_xlsx(ruta: Path, modelos: list[str]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Modelo"])
    for modelo in modelos:
        ws.append([modelo])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)


def _start_bot_process(pipeline_dir: Path, venv_python: Path) -> subprocess.Popen:
    cmd = [
        str(venv_python), "-u", str(pipeline_dir / "bot_togroup.py"),
        "--config", str(pipeline_dir / "config.json"), "--proceso", "todo",
    ]
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    return subprocess.Popen(
        cmd, cwd=str(pipeline_dir), env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        universal_newlines=True,
    )


def _terminar_proceso_cooperativo(proc: subprocess.Popen, espera_s: float = 10.0) -> bool:
    """terminate() -> espera limitada -> kill() SOLO si no terminó solo.
    Devuelve True si hubo que matarlo (kill), False si bastó terminate().

    En Windows se mata primero el ÁRBOL entero (`taskkill /T`): `terminate()` solo
    alcanza al lanzador del venv, y chromedriver/Chrome quedaban vivos con el pipe
    de stdout heredado -- el `readline` de `_ejecutar_lote` nunca veía EOF y el lote
    cancelado se quedaba en SCRAPEANDO bloqueando los demás (2026-11-04)."""
    if sys.platform == "win32" and getattr(proc, "pid", None):
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15)
        except Exception:
            pass
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=espera_s)
        return False
    except subprocess.TimeoutExpired:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass
    return True


def _vigilar_cancelacion(
    settings: Settings, batch_id: str, proc: subprocess.Popen, detener: threading.Event,
) -> None:
    """Revisa `cancel_requested` cada segundo mientras el subprocess corre.
    Vive en su propio hilo para no depender de que lleguen líneas de stdout
    (un subprocess colgado sin imprimir nada igual se puede cancelar)."""
    while not detener.wait(1.0):
        with history_db.session(settings.META_DB_PATH) as conn:
            fila = history_db.get_togroup_batch(conn, batch_id)
        if fila and fila["cancel_requested"]:
            _terminar_proceso_cooperativo(proc)
            return


def _tick_heartbeat(
    settings: Settings, batch_id: str, detener: threading.Event, intervalo_s: float = HEARTBEAT_TICK_SECONDS,
) -> None:
    """Actualiza `heartbeat_at` cada `intervalo_s` mientras el lote esté vivo,
    SIN depender de que lleguen líneas de stdout de `bot_togroup.py` --
    corrección previa obligatoria de la fase 2A. Antes de esto, un
    subprocess real callado más de `TOGROUP_HEARTBEAT_STALE_SECONDS` (una
    espera de Selenium, una descarga larga) podía leerse como huérfano y
    perderse sin que nada estuviera realmente colgado.

    `_marcar_batch(settings, batch_id)` sin campos extra hace exactamente un
    "solo heartbeat": ya agrega `heartbeat_at`/`actualizado_at` por defecto y
    no toca `estado`/`paso_actual`. Un fallo transitorio de DB en un tick no
    debe tumbar el hilo: el próximo tick lo intenta de nuevo.
    """
    while not detener.wait(intervalo_s):
        try:
            _marcar_batch(settings, batch_id)
        except Exception:
            pass


def _cargar_medida_peso(ruta: Path) -> dict[str, tuple[str, str]]:
    """Lee `modelos_salida_lineas.xlsx`: columna A modelo, C medida, D peso.
    Solo la PRIMERA fila física de cada modelo trae medida/peso no vacíos
    (así lo escribe `bot_togroup.expandir_modelos_a_filas`); `setdefault`
    conserva justo esa primera aparición."""
    resultado: dict[str, tuple[str, str]] = {}
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            for fila in ws.iter_rows(min_row=1, values_only=True):
                modelo = str(fila[0] or "").strip() if len(fila) > 0 else ""
                if not modelo or modelo.upper() == "MODELO":
                    continue
                medida = str(fila[2] or "").strip() if len(fila) > 2 else ""
                peso = str(fila[3] or "").strip() if len(fila) > 3 else ""
                resultado.setdefault(modelo.upper(), (medida.replace(".", ","), peso.replace(".", ",")))
    finally:
        wb.close()
    return resultado


# --------------------------------------------------------------------------
# Fase 2A: preparación determinística de fuentes + prompt (todavía sin
# Selenium de Copilot -- nada de esto envía nada a ninguna parte).
# --------------------------------------------------------------------------

def _ruta_segura_dentro_de(base: Path, candidato: Path) -> bool:
    """Nunca permite salir de `base` (path traversal) -- la comparación es
    contra la ruta ya RESUELTA, no contra el string crudo."""
    try:
        candidato.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _nombre_scrapeo(modelo: str) -> str:
    """Nombre con que el scraper guarda carpetas y fotos (`normalizar_nombre_archivo` de
    bot_togroup.py): "TGT11336-SP-H.P" -> "TGT11336-SP-H_P", "TB20078-SP-14/15" -> "TB20078-SP-14_15"."""
    texto = "".join(c for c in unicodedata.normalize("NFKD", modelo.strip()) if not unicodedata.combining(c))
    return re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9_-]+", "_", texto)).strip("_").upper()


def _carpeta_si_segura(base_dir: Path, nombre: str) -> Optional[Path]:
    if "/" in nombre or "\\" in nombre or ".." in nombre:
        return None
    carpeta = base_dir / nombre
    return carpeta if _ruta_segura_dentro_de(base_dir, carpeta) else None


def _carpeta_modelo_segura(base_dir: Path, modelo: str, sufijo: str) -> Optional[Path]:
    """`<modelo><sufijo>`; si no existe, la que dejó el scraper con `_nombre_scrapeo` (2026-11-26:
    con "/" o "." en el modelo, P2026-122 tenía 9 carpetas que la web nunca encontraba)."""
    carpeta = _carpeta_si_segura(base_dir, f"{modelo}{sufijo}")
    if carpeta is not None and carpeta.is_dir():
        return carpeta
    limpio = _nombre_scrapeo(modelo)
    if limpio and limpio != modelo.strip().upper():
        otra = _carpeta_si_segura(base_dir, f"{limpio}{sufijo}")
        if otra is not None and otra.is_dir():
            return otra
    return carpeta


def _encontrar_imagen(base_dir: Path, modelo: str) -> tuple[Optional[Path], str]:
    """Misma búsqueda y mismos textos de observación que
    `generar_paquetes.encontrar_imagen` (no se copia el archivo, se
    reimplementa parametrizada por `base_dir` en vez de la ruta fija de
    Desktop) -- MODELO_A exacto, nunca "el primero que aparezca"."""
    carpeta = _carpeta_modelo_segura(base_dir, modelo, "_ALLI")
    if carpeta is None:
        return None, "Modelo con caracteres no permitidos para ruta de archivo."
    if not carpeta.is_dir():
        return None, "Carpeta de imagen no encontrada"
    # Las fotos llevan el mismo nombre que su carpeta (el del modelo o el de `_nombre_scrapeo`).
    objetivo = f"{carpeta.name[:-len('_ALLI')]}_A".strip().upper()
    candidatas = [
        p for p in carpeta.iterdir()
        if p.is_file() and p.stem.strip().upper() == objetivo
        and p.suffix.lower() in EXTENSIONES_IMAGEN_FUENTES and _ruta_segura_dentro_de(base_dir, p)
    ]
    if len(candidatas) == 1:
        return candidatas[0], "OK"
    if not candidatas:
        return None, "Imagen exacta MODELO_A no encontrada"
    return None, f"Conflicto: {len(candidatas)} imagenes MODELO_A"


def _encontrar_manual(base_dir: Path, modelo: str) -> tuple[Optional[Path], str]:
    """Misma búsqueda y mismos textos que `generar_paquetes.encontrar_manual`,
    parametrizada por `base_dir`."""
    carpeta = _carpeta_modelo_segura(base_dir, modelo, "_MAN")
    if carpeta is None:
        return None, "Modelo con caracteres no permitidos para ruta de archivo."
    if not carpeta.is_dir():
        return None, "Carpeta de manual no encontrada"
    objetivo_nombre = f"{modelo}_UNIDO.pdf".strip().upper()
    coincidencias = [
        p for p in carpeta.iterdir()
        if p.is_file() and p.name.strip().upper() == objetivo_nombre and _ruta_segura_dentro_de(base_dir, p)
    ]
    if len(coincidencias) == 1:
        return coincidencias[0], "OK"
    return None, "Manual exacto MODELO_UNIDO.pdf no encontrado"


def _encontrar_espec(base_dir: Path, modelo: str) -> tuple[Optional[Path], str]:
    """PDF de fotos de placa/sticker (`foto_fuentes_service`): MODELO_ESPEC/MODELO_ESPEC_UNIDO.pdf."""
    carpeta = _carpeta_modelo_segura(base_dir, modelo, "_ESPEC")
    if carpeta is None:
        return None, "Modelo con caracteres no permitidos para ruta de archivo."
    ruta = carpeta / f"{modelo}_ESPEC_UNIDO.pdf"
    return (ruta, "OK") if ruta.is_file() else (None, "Fotos de especificaciones no encontradas")


def _cargar_especificaciones(ruta: Path, modelo: str) -> tuple[list[str], Optional[str]]:
    """Replica `generar_paquetes.cargar_especificaciones` para UN modelo:
    columna A modelo, columna B especificación, TODAS las filas no vacías en
    orden. No toca puntuación -- esa conversión es solo para medida/peso
    (columnas C/D, ver `_cargar_medida_peso`); no se duplica acá.

    Devuelve también la HOJA donde apareció la primera coincidencia
    (corrección 3, procedencia visible en la grilla) -- `None` si el modelo
    no aparece en ninguna."""
    objetivo = modelo.strip().upper()
    especificaciones: list[str] = []
    hoja: Optional[str] = None
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            for fila in ws.iter_rows(min_row=1, values_only=True):
                fila_modelo = str(fila[0] or "").strip() if len(fila) > 0 else ""
                if fila_modelo.upper() != objetivo:
                    continue
                especificacion = str(fila[1] or "").strip() if len(fila) > 1 else ""
                if especificacion:
                    especificaciones.append(especificacion)
                    if hoja is None:
                        hoja = ws.title
    finally:
        wb.close()
    return especificaciones, hoja


def _contar_paginas_pdf_best_effort(ruta: Path) -> Optional[int]:
    """Corrección 3: "si es posible obtenerla sin alterar el PDF". Lectura
    ESTRICTAMENTE de solo lectura (`PdfReader`), nunca escribe ni modifica
    el archivo; nunca extrae ni persiste el contenido/texto completo, solo
    `len(reader.pages)`. `None` (nunca bloquea nada) ante cifrado, corrupción
    o cualquier otro fallo de lectura."""
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(ruta)).pages)
    except Exception:
        return None


def _texto_observaciones_calidad(observaciones: dict) -> list[str]:
    """Fase 5: chips + nota de la mesa de revisión de calidad del packing,
    comprimidos en UNA sola línea para el prompt (lista vacía si no hay nada
    marcado -- nunca se inventa una observación).

    2026-10-02: solo lo que describe el PRODUCTO (BIDATA, ID). Los motivos CCA
    (caja, accesorio faltante en una caja) son del ENVÍO: contradirían las
    fuentes (el manual lista el accesorio) y Copilot podría sacarlo de la
    ficha. Quedan en los informes de calidad, nunca acá. La nota libre solo
    acompaña si queda algún motivo del producto; el conteo de cajas, nunca."""
    detalles = observaciones.get("detalles") or {}
    producto = [c for c in observaciones.get("chips", []) if not c.endswith("(CCA)")]
    partes = [f"{c}: {detalles[c]}" if detalles.get(c) else c for c in producto]
    if partes and observaciones.get("texto"):
        partes.append(observaciones["texto"])
    if not partes:
        return []
    return [f"Observaciones de calidad al recibir: {'; '.join(partes)}"]


#: Líneas que `construir_fuentes` AGREGA a `especificaciones` según lo que haya en
#: disco hoy (no son texto del Excel de specs). Al heredar especificaciones de un
#: scrap anterior se descartan: describirían un estado que ya puede ser otro.
_ESPEC_NOTA_SIN_PLACA = "El producto no tiene placa ni etiqueta visible"
_ESPEC_NOTA_EQUIPO = "Nota del equipo sobre ESPEC:"
_ESPEC_NOTA_PDF = "Hay un PDF adjunto con fotos de la placa/etiqueta"


def _especificaciones_de_excel(fuentes: dict[str, Any]) -> list[str]:
    """Solo las que vinieron del Excel de specs, de un `fuentes_json` ya guardado."""
    return [
        e for e in fuentes.get("especificaciones") or []
        if not e.startswith((_ESPEC_NOTA_SIN_PLACA, _ESPEC_NOTA_EQUIPO, _ESPEC_NOTA_PDF))
    ]


def _respaldo_especificaciones(filas: list) -> Optional[list[str]]:
    """Especificaciones del scrap MÁS RECIENTE que las tenga guardadas
    (`filas` = `list_togroup_items_scrapeados_por_modelo`, más reciente primero)."""
    for fila in filas:
        if fila["fuentes_json"]:
            espec = _especificaciones_de_excel(json.loads(fila["fuentes_json"]))
            if espec:
                return espec
    return None


def construir_fuentes(
    settings: Settings, *, modelo: str, codigo_ingresado: str,
    especificaciones_respaldo: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Paquete determinístico de fuentes para UN modelo -- nunca binarios,
    solo texto/metadatos/rutas RELATIVAS a una base (BIGDATA o BASURA_UI, ver
    `imagen`/`manual`/`espec`.`origen`). Misma entrada -> mismo resultado
    (nada de aleatoriedad, nada de reloj salvo que el disco haya cambiado de
    verdad).

    Fase 1 de captura de fuentes por el equipo
    (docs/CAPTURA_FUENTES_EQUIPO.md): primero se mira la ÚLTIMA captura de
    `BIGDATA_DIR` para este modelo (packing o independiente, la que tenga el
    `creada_at` más reciente -- ver `foto_fuentes_service.ultima_captura`).
    Cada tipo (ALLI/MAN/ESPEC) que tenga esa captura sale de ahí; el que no
    tenga (o todos, sin captura) sigue el comportamiento de siempre contra
    `TOGROUP_PIPELINE_DIR/BASURA_UI` (portal). `origen` va por tipo."""
    # Import perezoso: `foto_fuentes_service` importa este módulo para
    # `resolver_modelos_packing`/`_requerir_pipeline_configurado` -- al
    # revés tiene que ser perezoso para no crear un ciclo de imports.
    from app.services import foto_fuentes_service

    especificaciones: list[str] = []
    # Fase 5: solo se llena cuando hay captura BIGDATA de ESTE packing con
    # observaciones -- BASURA_UI/portal (rama `else` de abajo) nunca las tiene.
    observaciones_calidad: list[str] = []
    hoja_specs: Optional[str] = None
    medida: Optional[str] = None
    peso: Optional[str] = None
    archivo_specs_nombre: Optional[str] = None
    ruta_specs = _ruta_specs_lineas(settings)
    if ruta_specs and ruta_specs.exists():
        archivo_specs_nombre = ruta_specs.name
        especificaciones, hoja_specs = _cargar_especificaciones(ruta_specs, modelo)
        mp = _cargar_medida_peso(ruta_specs).get(modelo.upper())
        if mp is not None:
            medida, peso = mp
    # El Excel de specs lo reescribe cada scrap: un modelo de un scrap anterior ya
    # no está. Solo en ese caso se usa `especificaciones_respaldo` (las de su último
    # scrap guardado); si el Excel las tiene, mandan siempre las del Excel.
    if not especificaciones and especificaciones_respaldo:
        especificaciones = list(especificaciones_respaldo)

    descripcion: Optional[str] = None
    sku_resuelto: Optional[str] = None
    try:
        cache = zk_consulta_service.get_consulta_cache(settings)
        resultado_zk = zk_consulta_service.lookup(cache, modelo)
        campo_desc = resultado_zk.campos.get("descripcion")
        if campo_desc is not None and not campo_desc.clave_ausente:
            descripcion = campo_desc.valor
        campo_sku = resultado_zk.campos.get("sku")
        if campo_sku is not None and not campo_sku.clave_ausente and campo_sku.valor:
            sku_resuelto = campo_sku.valor
    except Exception:
        descripcion = None  # ZK no disponible no debe bloquear la preparación

    captura_bigdata = foto_fuentes_service.resolver_fuentes_bigdata(settings, modelo)
    archivos = captura_bigdata["archivos"] if captura_bigdata is not None else {}
    if captura_bigdata is not None:
        clasificacion = captura_bigdata["clasificacion"]
        if clasificacion.get("sin_placa"):
            especificaciones = [*especificaciones,
                f"{_ESPEC_NOTA_SIN_PLACA} (marcado por el equipo al capturar ESPEC)."]
        if clasificacion.get("nota"):
            especificaciones = [*especificaciones, f"{_ESPEC_NOTA_EQUIPO} {clasificacion['nota']}"]
        # Fase 5 (mesa de revisión de calidad del packing): a diferencia de
        # arriba, estas NO se mezclan en `especificaciones` acá -- esta
        # función no sabe con qué versión de plantilla se va a armar el
        # prompt (eso lo decide `construir_prompt_determinista`, más abajo en
        # este archivo), y las observaciones solo deben llegar en v3/custom,
        # nunca en v1/v2 (plantillas ya auditadas, que se quedan intactas).
        observaciones_calidad = _texto_observaciones_calidad(captura_bigdata.get("observaciones") or {})
    # Por tipo (2026-10-27, pedido de Jhordy): primero el portal (BASURA_UI, lo
    # que dejó el scrapeo); la captura del equipo en BIGDATA solo si el portal
    # no tiene ese tipo. Las fotos del equipo igual llegan a Copilot en la
    # auto-auditoría (`_adjuntar_fotos_del_equipo`). Antes (2026-10-02) ganaba
    # BIGDATA y el primer prompt salía con `<MODELO>_ALLI.pdf` de la red.
    portal = None
    try:
        portal = _requerir_pipeline_configurado(settings)[0] / "BASURA_UI"
    except TogroupPipelineNoConfiguradoError:
        if not all(archivos.get(t) for t in ("ALLI", "MAN", "ESPEC")):
            raise
    elegidas: dict[str, tuple] = {}
    for clave, tipo, encontrar, regla_portal in (
        ("imagen", "ALLI", _encontrar_imagen, "MODELO_A.*"),
        ("manual", "MAN", _encontrar_manual, "MODELO_UNIDO.pdf"),
        ("espec", "ESPEC", _encontrar_espec, "MODELO_ESPEC_UNIDO.pdf"),
    ):
        del_portal = (*encontrar(portal, modelo), regla_portal, attachments.ORIGEN_BASURA_UI, portal) \
            if portal is not None else (None, "", regla_portal, attachments.ORIGEN_BASURA_UI, portal)
        if del_portal[0] is None and archivos.get(tipo):
            elegidas[clave] = (archivos[tipo], "OK", f"{modelo}_{tipo}.pdf",
                               attachments.ORIGEN_BIGDATA, settings.BIGDATA_DIR)
        else:
            elegidas[clave] = del_portal
    imagen_path, imagen_obs, regla_imagen, origen_imagen, base_imagen = elegidas["imagen"]
    manual_path, manual_obs, regla_manual, origen_manual, base_manual = elegidas["manual"]
    espec_path, espec_obs, regla_espec, origen_espec, base_espec = elegidas["espec"]
    if espec_path:
        # Con o sin texto en el xlsx: le dice a Copilot qué es ese PDF y, si
        # no había texto, destraba la barrera "sin texto técnico" del bridge.
        especificaciones = [*especificaciones,
            f"{_ESPEC_NOTA_PDF} del producto (ESPEC): léelo como fuente técnica principal."]

    # SKU real del item: si el usuario ingresó un SKU distinto del modelo
    # resuelto, se preserva tal cual lo tipeó (mismo criterio que ya usaba
    # esta función); si ingresó por Modelo, se usa el SKU que TOTAL_ZK ya
    # tiene asociado a ese CODIGO (misma columna que resuelve `lookup()`
    # para "descripcion" -- antes se descartaba, dejando el SKU vacío en la
    # tabla aunque el dato ya estaba disponible). Nunca se infiere de otra
    # forma: `modelo` ya llegó desambiguado por `resolver_codigo`.
    sku_ingresado = sku_resuelto
    if codigo_ingresado and normalize_modelo(codigo_ingresado).normalized != normalize_modelo(modelo).normalized:
        sku_ingresado = codigo_ingresado

    observaciones: list[str] = []
    if not descripcion:
        observaciones.append("Sin descripción en ZK_ORDENAMIENTO.xlsx (TOTAL_ZK.NOMBRE).")
    if not especificaciones:
        observaciones.append("Sin especificaciones en TOGROUP_SPECS_LINEAS_XLSX.")
    if imagen_obs != "OK":
        observaciones.append(f"Imagen: {imagen_obs}")
    if manual_obs != "OK":
        observaciones.append(f"Manual: {manual_obs}")

    return {
        "modelo": modelo,
        "sku_ingresado": sku_ingresado,
        "descripcion": descripcion,
        "especificaciones": especificaciones,
        # Fase 5: separadas de "especificaciones" a propósito -- ver el
        # comentario en la rama `if captura_bigdata is not None` de arriba.
        # `construir_prompt_determinista` decide si las agrega, según versión.
        "observaciones_calidad": observaciones_calidad,
        "medida": medida,
        "peso": peso,
        "imagen": {
            "encontrada": imagen_path is not None,
            "nombre_archivo": imagen_path.name if imagen_path else None,
            "ruta_relativa": str(imagen_path.relative_to(base_imagen)) if imagen_path else None,
            "observacion": imagen_obs,
            "tipo": imagen_path.suffix.lower().lstrip(".") if imagen_path else None,
            "tamano_bytes": imagen_path.stat().st_size if imagen_path else None,
            # Fase 2B.2: identidad verificable del archivo en el panel de
            # fuentes, antes de cualquier envío. La interfaz solo muestra un
            # prefijo -- nunca el hash completo por defecto.
            "sha256": attachments.hash_archivo(imagen_path) if imagen_path else None,
            "regla_seleccion": regla_imagen,
            "origen": origen_imagen,
        },
        "manual": {
            "encontrada": manual_path is not None,
            "nombre_archivo": manual_path.name if manual_path else None,
            "ruta_relativa": str(manual_path.relative_to(base_manual)) if manual_path else None,
            "observacion": manual_obs,
            "tipo": "pdf" if manual_path else None,
            "tamano_bytes": manual_path.stat().st_size if manual_path else None,
            "sha256": attachments.hash_archivo(manual_path) if manual_path else None,
            "cantidad_paginas": _contar_paginas_pdf_best_effort(manual_path) if manual_path else None,
            "regla_seleccion": regla_manual,
            "origen": origen_manual,
        },
        "espec": {
            "encontrada": espec_path is not None,
            "nombre_archivo": espec_path.name if espec_path else None,
            "ruta_relativa": str(espec_path.relative_to(base_espec)) if espec_path else None,
            "observacion": espec_obs,
            "tipo": "pdf" if espec_path else None,
            "tamano_bytes": espec_path.stat().st_size if espec_path else None,
            "sha256": attachments.hash_archivo(espec_path) if espec_path else None,
            "regla_seleccion": regla_espec,
            "origen": origen_espec,
        },
        "observaciones": observaciones,
        # --- Corrección 3: procedencia detallada para la grilla ---
        "texto_tecnico": {
            "encontrado": bool(especificaciones),
            "archivo_origen": archivo_specs_nombre,
            "hoja": hoja_specs,
            "modelo_usado": modelo,
            "cantidad_lineas": len(especificaciones),
        },
        "descripcion_fuente": {
            "encontrada": descripcion is not None,
            "origen": "ZK_ORDENAMIENTO.xlsx",
            "campo": "TOTAL_ZK.NOMBRE",
            "valor": descripcion,
        },
        "medida_fuente": {"archivo_origen": archivo_specs_nombre, "columna": "C", "valor": medida},
        "peso_fuente": {"archivo_origen": archivo_specs_nombre, "columna": "D", "valor": peso},
    }


#: Marcadores propios de esta plantilla (fuera de los tres que ya exige
#: `togroup_prompt_builder.validar_plantilla`) -- si una plantilla
#: personalizada no los conserva, "Manual"/"Imagen" quedarían con el
#: placeholder literal en vez de su estado real.
_MARCADORES_PLANTILLA_PROPIOS = ('"manual_estado"', '"imagen_estado"')


#: Marca de `fuentes_json` de las fichas de otras marcas (ver `fichas_otras_marcas_service`).
TIPO_FICHA_OTRAS_MARCAS = "otras_marcas"


def es_otras_marcas(item: Any) -> bool:
    """¿El item se armó con nota y fotos escogidas (otras marcas), sin scraping de TOGroup?"""
    if item is None or not item["fuentes_json"]:
        return False
    return json.loads(item["fuentes_json"]).get("tipo_ficha") == TIPO_FICHA_OTRAS_MARCAS


def obtener_plantilla_personalizada(
    settings: Settings, *, repuestos: bool = False, otras_marcas: bool = False,
) -> dict[str, Any]:
    """Fase 2026-09-03: plantilla editable desde la interfaz
    (`version="custom"`). Si nadie la guardó todavía, arranca de TEMPLATE_V3
    (la plantilla autorizada hoy para la cola) -- así el editor nunca abre
    vacío. `repuestos`: la de los -SP-, que arranca de TEMPLATE_REPUESTOS;
    `otras_marcas`: la de las fichas sin TOGroup, de TEMPLATE_OTRAS_MARCAS."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_togroup_prompt_custom_template(conn, repuestos=repuestos, otras_marcas=otras_marcas)
    if fila is None:
        return {
            "texto": (togroup_prompt_templates.TEMPLATE_OTRAS_MARCAS if otras_marcas
                      else togroup_prompt_templates.TEMPLATE_REPUESTOS if repuestos
                      else togroup_prompt_templates.TEMPLATE_V3),
            "actualizado_at": None, "actualizado_por": None, "personalizada": False,
        }
    return {
        "texto": fila["texto"], "actualizado_at": fila["actualizado_at"],
        "actualizado_por": fila["actualizado_por"], "personalizada": True,
    }


def guardar_plantilla_personalizada(
    settings: Settings, *, texto: str, usuario: str, repuestos: bool = False, otras_marcas: bool = False,
) -> dict[str, Any]:
    """Valida y persiste la plantilla editable. Nunca toca TEMPLATE_V1/V2/V3
    (siguen inmutables para que un prompt ya preparado con esa versión siga
    siendo reproducible) -- esto solo escribe la fila única de
    `togroup_prompt_custom_template`, seleccionable con `version="custom"`."""
    try:
        togroup_prompt_builder.validar_plantilla(texto)
    except ValueError as exc:
        raise TogroupPlantillaInvalidaError(str(exc)) from exc
    faltantes = [m for m in _MARCADORES_PLANTILLA_PROPIOS if m not in texto]
    if faltantes:
        raise TogroupPlantillaInvalidaError(
            "La plantilla no contiene los marcadores requeridos: " + ", ".join(faltantes)
        )
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.set_togroup_prompt_custom_template(
            conn, texto=texto, usuario=usuario, ahora=_now(), repuestos=repuestos, otras_marcas=otras_marcas)
    return obtener_plantilla_personalizada(settings, repuestos=repuestos, otras_marcas=otras_marcas)


def construir_prompt_determinista(
    settings: Settings, fuentes: dict[str, Any],
    *, version: str = togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_ACTUAL,
) -> str:
    """Misma entrada (fuentes + versión) -> mismo prompt, siempre. Reusa
    `crear_prompt`/`validar_plantilla` de `togroup_prompt_builder` (portadas
    literalmente desde `generar_paquetes.py`, ver docstring de ese módulo:
    ya no se importa el archivo de Desktop en el camino de ejecución normal)
    -- incluida su validación cruzada de que modelo/descripción/
    especificaciones quedaron escritos; los dos marcadores de manual/imagen
    son propios de esta plantilla, no existen en el script original.

    Medida y peso NUNCA entran acá -- ni como argumento de esta función.
    Un repuesto -SP- con `version="custom"` usa la plantilla de repuestos; una ficha
    de otras marcas usa SIEMPRE la suya (las demás no piden Medida ni Peso).
    """
    if fuentes.get("tipo_ficha") == TIPO_FICHA_OTRAS_MARCAS:
        plantilla = obtener_plantilla_personalizada(settings, otras_marcas=True)["texto"]
    elif version == togroup_prompt_templates.CUSTOM_TEMPLATE_VERSION:
        plantilla = obtener_plantilla_personalizada(
            settings, repuestos=es_repuesto(fuentes.get("modelo")))["texto"]
    else:
        plantilla = togroup_prompt_templates.get_template(version)
    togroup_prompt_builder.validar_plantilla(plantilla)

    especificaciones = list(fuentes.get("especificaciones") or [])
    # Fase 5: observaciones de calidad al recibir (mesa de revisión del
    # packing) -- en TODAS las versiones MENOS v1/v2 (plantillas ya
    # auditadas, que se quedan intactas a propósito). v3 y "custom" (la que
    # de verdad manda la cola, ver PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA)
    # SÍ las reciben -- ese es el objetivo: que lleguen a un envío real.
    if version not in ("v1", "v2"):
        especificaciones = [*especificaciones, *(fuentes.get("observaciones_calidad") or [])]

    resultado = togroup_prompt_builder.crear_prompt(
        plantilla, fuentes["modelo"], fuentes.get("descripcion") or "", especificaciones,
    )
    # v1 conserva su texto original ("No se adjunta" para ambos casos, ya
    # auditado); v2 exige la frase explícita MANUAL NO DISPONIBLE (corrección
    # 6) -- el marcador de imagen no cambia entre versiones.
    manual_faltante_texto = "MANUAL NO DISPONIBLE" if version != "v1" else "No se adjunta"
    resultado = resultado.replace(
        '"manual_estado"', "Se adjunta" if fuentes["manual"]["encontrada"] else manual_faltante_texto,
    )
    resultado = resultado.replace(
        '"imagen_estado"', "Se adjunta" if fuentes["imagen"]["encontrada"] else "No se adjunta",
    )
    return resultado


def preparar_fuentes_y_prompt(
    settings: Settings, batch_id: str, codigo_ingresado: str, *, version: Optional[str] = None,
    especificaciones_respaldo: Optional[list[str]] = None,
) -> None:
    """Se llama automáticamente por cada item recién scrapeado (ver
    `_finalizar_scraping`); también puede llamarse a mano sobre un item YA
    en ESPERANDO_COPILOT (idempotente: recalcula y sobreescribe, nunca
    duplica una fila). No envía nada a ningún lado -- solo guarda
    `fuentes_json` (metadatos/rutas relativas/texto, nunca binarios) y deja
    constancia de que el prompt SE PUEDE construir con esas fuentes; el
    texto del prompt en sí no se guarda -- se recalcula bajo demanda
    (`obtener_prompt`) para no arrastrar un texto desactualizado si cambia
    la plantilla.

    `version` (fase 2B.2): plantilla a fijar para ESTE item. `None` usa
    `PROMPT_TEMPLATE_VERSION_ACTUAL`, que es lo que hace el scraping normal;
    pasarla explícitamente es la activación POR ITEM de una plantilla nueva,
    sin tocar la versión global ni ningún otro item. El prompt de la versión
    anterior no se pierde ni hace falta guardarlo: `fuentes_json` + la
    plantilla vieja (que nunca se borra, ver `togroup_prompt_templates`) lo
    reconstruyen byte a byte con `construir_prompt_determinista(..., version=)`.
    """
    version_objetivo = version or togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_ACTUAL
    if version_objetivo not in togroup_prompt_templates.PROMPT_TEMPLATE_VERSIONES:
        raise TogroupPromptVersionInvalidaError(
            f"No existe la plantilla de prompt versión '{version_objetivo}'."
        )
    with history_db.session(settings.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    if item is None or not item["modelo_resuelto"]:
        return

    modelo = item["modelo_resuelto"]
    ahora = _now()
    try:
        # Solo se pasa cuando existe: el camino normal (scraping) llama igual que siempre.
        extra = {"especificaciones_respaldo": especificaciones_respaldo} if especificaciones_respaldo else {}
        # Otras marcas: las fuentes son las que escogió la persona, nunca se recalculan del disco.
        fuentes = (json.loads(item["fuentes_json"]) if es_otras_marcas(item) else
                   construir_fuentes(settings, modelo=modelo, codigo_ingresado=codigo_ingresado, **extra))
        # Valida que se pueda construir con la versión objetivo; el texto se
        # descarta acá (se recalcula bajo demanda en `obtener_prompt`).
        construir_prompt_determinista(settings, fuentes, version=version_objetivo)
    except Exception as exc:
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, prompt_preparado=0, fuentes_json=None,
                prompt_version=None, preparado_en=None,
                observacion_resolucion=f"No se pudo preparar el prompt: {exc}", actualizado_at=ahora,
            )
        return

    campos: dict[str, Any] = {
        "prompt_preparado": 1,
        "fuentes_json": json.dumps(fuentes, ensure_ascii=False),
        "prompt_version": version_objetivo,
        "preparado_en": ahora, "actualizado_at": ahora,
    }
    # Corrección 3/4: una fuente con múltiples coincidencias (ej. varias
    # imágenes MODELO_A) nunca se elige arbitrariamente -- bloquea el item
    # ACÁ, antes de que llegue a estar disponible para "Enviar a Copilot"
    # (ver también el chequeo redundante en `copilot_bridge_service`, red de
    # seguridad si algo lo hubiera dejado pasar).
    if any("Conflicto" in o for o in fuentes.get("observaciones") or []):
        campos["estado"] = "ERROR_REQUIERE_REVISION"
        campos["observacion_resolucion"] = "Fuente con múltiples coincidencias -- requiere resolución manual."
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, batch_id, codigo_ingresado, **campos)


def obtener_fuentes(settings: Settings, batch_id: str, codigo_ingresado: str) -> dict[str, Any]:
    with history_db.session(settings.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    if item is None or not item["prompt_preparado"] or not item["fuentes_json"]:
        raise TogroupFuentesNoDisponiblesError(
            f"No hay fuentes preparadas para '{codigo_ingresado}' en el lote '{batch_id}'."
        )
    fuentes = json.loads(item["fuentes_json"])
    # Corrección 3: versión/momento de preparación del prompt, dentro del
    # mismo paquete de fuentes que ya muestra la grilla -- `construir_fuentes`
    # no los conoce (los decide el llamador, ver `preparar_fuentes_y_prompt`).
    fuentes["prompt"] = {"version": item["prompt_version"], "preparado_en": item["preparado_en"]}
    return {
        "fuentes": fuentes,
        "prompt_version": item["prompt_version"],
        "preparado_en": item["preparado_en"],
    }


def abrir_ubicacion_fuentes(settings: Settings, batch_id: str, codigo_ingresado: str) -> dict[str, str]:
    """Abre el Explorador de Windows EN LA PC DEL SERVIDOR con el primer archivo
    fuente del item seleccionado (imagen, si no manual, si no espec). La ruta sale
    del `fuentes_json` guardado, nunca del cliente, y nunca vuelve en la respuesta."""
    fuentes = obtener_fuentes(settings, batch_id, codigo_ingresado)["fuentes"]
    for clave in ("imagen", "manual", "espec"):
        fuente = fuentes.get(clave) or {}
        if not fuente.get("encontrada") or not fuente.get("ruta_relativa"):
            continue
        base = attachments._base_dir(settings, fuente.get("origen") or attachments.ORIGEN_BASURA_UI)
        ruta = base / fuente["ruta_relativa"]
        if attachments._ruta_segura_dentro_de(base, ruta) and ruta.is_file():
            subprocess.Popen(["explorer", f"/select,{ruta}"])
            return {"tipo": clave}
    raise TogroupFuentesNoDisponiblesError(f"'{codigo_ingresado}' no tiene archivos fuente en disco.")


def obtener_prompt(settings: Settings, batch_id: str, codigo_ingresado: str) -> dict[str, Any]:
    datos = obtener_fuentes(settings, batch_id, codigo_ingresado)
    prompt = construir_prompt_determinista(settings, datos["fuentes"], version=datos["prompt_version"])
    return {
        "prompt": prompt, "prompt_version": datos["prompt_version"],
        "preparado_en": datos["preparado_en"], "fuentes": datos["fuentes"],
    }


def repreparar_con_version(
    settings: Settings, batch_id: str, codigo_ingresado: str, *, version: str,
) -> dict[str, Any]:
    """Fase 2B.2, SEGUNDA PARTE: re-prepara las fuentes y fija la plantilla de
    UN item, sin tocar la versión global ni ningún otro item.

    Solo sobre un item que todavía NO salió a Copilot: `copilot_intentos = 0`,
    sin `copilot_execution_token`, sin `copilot_chat_url` y sin respuesta
    cruda. Cambiarle la plantilla a un item ya enviado reescribiría la
    evidencia de qué se le mandó realmente -- y es exactamente lo que el
    encargo prohíbe hacerle a TAC0501."""
    with history_db.session(settings.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    if item is None:
        raise TogroupBatchNotFoundError(f"No existe el item '{codigo_ingresado}' en el lote '{batch_id}'.")
    if item["estado"] != "ESPERANDO_COPILOT":
        raise TogroupPromptVersionInvalidaError(
            f"Solo se re-prepara un item en ESPERANDO_COPILOT (estado actual: {item['estado']})."
        )
    if (
        int(item["copilot_intentos"] or 0) > 0
        or item["copilot_execution_token"]
        or item["copilot_chat_url"]
        or item["respuesta_cruda_copilot"]
    ):
        raise TogroupPromptVersionInvalidaError(
            f"El item '{codigo_ingresado}' ya tuvo un envío a Copilot -- no se le cambia la plantilla."
        )

    # Mismo respaldo que `armar_lote_desde_packing`: el Excel de specs lo reescribe
    # cada scrap, y sin esto "Preparar todos" dejaba sin especificaciones a un lote
    # armado desde scrapeados (packing 2026-91, 2026-10-16).
    with history_db.session(settings.META_DB_PATH) as conn:
        respaldo = _respaldo_especificaciones(
            history_db.list_togroup_items_scrapeados_por_modelo(conn, item["modelo_resuelto"] or "")
        )
    preparar_fuentes_y_prompt(settings, batch_id, codigo_ingresado, version=version,
                              especificaciones_respaldo=respaldo)
    return obtener_prompt(settings, batch_id, codigo_ingresado)


def _finalizar_scraping(settings: Settings, batch_id: str, modelos: list[str]) -> None:
    medida_peso: dict[str, tuple[str, str]] = {}
    ruta_specs = _ruta_specs_lineas(settings)
    if ruta_specs and ruta_specs.exists():
        medida_peso = _cargar_medida_peso(ruta_specs)

    ahora = _now()
    listos_para_preparar: list[str] = []
    with history_db.session(settings.META_DB_PATH) as conn:
        items = history_db.list_togroup_batch_items(conn, batch_id)
        for it in items:
            modelo = it["modelo_resuelto"]
            if not modelo or modelo.upper() not in {m.upper() for m in modelos}:
                continue
            mp = medida_peso.get(modelo.upper())
            if mp is None:
                history_db.update_togroup_batch_item(
                    conn, batch_id, it["codigo_ingresado"], estado="ERROR",
                    observacion_resolucion="No se encontró en el resultado del scraping TOGroup.",
                    actualizado_at=ahora,
                )
            else:
                history_db.update_togroup_batch_item(
                    conn, batch_id, it["codigo_ingresado"], estado="ESPERANDO_COPILOT",
                    medida=mp[0], peso=mp[1], actualizado_at=ahora,
                )
                listos_para_preparar.append(it["codigo_ingresado"])

    # Fuera de la sesión de arriba (que ya cerró/commiteó): preparar fuentes y
    # prompt es E/S de archivos (Excel de specs, carpetas BASURA_UI), no debe
    # compartir la misma transacción SQLite que el UPDATE de estado. Un fallo
    # de preparación para un modelo nunca debe afectar a los demás -- cada uno
    # abre y cierra su propia transacción dentro de `preparar_fuentes_y_prompt`.
    for codigo_ingresado in listos_para_preparar:
        preparar_fuentes_y_prompt(settings, batch_id, codigo_ingresado)


def _preparar_repuestos(settings: Settings, batch_id: str, modelos: list[str]) -> None:
    """Repuestos -SP- con envío a Copilot encendido: togroup no da su texto, así que sus
    especificaciones son los DATOS que junta el recolector de Repuestos TOTAL (AMS +
    compatibles de togroup, Chrome del recolector), nunca los textos de su plantilla
    fija: Copilot redacta la ficha con la plantilla de repuestos. Un repuesto sin
    datos queda sin especificaciones (la barrera del envío lo frena) y con su motivo."""
    fichas: dict[str, list[str]] = {}
    motivos: dict[str, str] = {}
    try:
        repuestos_total_recolector.iniciar(settings, "\n".join(modelos))
        while repuestos_total_recolector.estado()["corriendo"]:
            with history_db.session(settings.META_DB_PATH) as conn:
                lote = history_db.get_togroup_batch(conn, batch_id)
            if lote is not None and lote["cancel_requested"]:
                repuestos_total_recolector.parar()
            _dormir(2)  # ponytail: sondeo; el recolector no avisa al terminar
        recoleccion = repuestos_total_recolector.estado()
        motivos.update({f["modelo"].upper(): f["motivo"] for f in recoleccion["fallos"]})
        if recoleccion["filas"]:
            entradas, errores = repuestos_total_service.parsear_tsv(
                "\n".join(recoleccion["filas"]), resolver_descripcion_zk(settings))
            motivos.update({e["modelo"].upper(): e["motivo"] for e in errores})
            fichas = {e.modelo.upper(): repuestos_total_service.datos_para_copilot(e) for e in entradas}
    except (TogroupRepuestosRecolectorOcupadoError, repuestos_total_service.EntradaInvalida) as exc:
        motivos = {m.upper(): str(exc) for m in modelos}
    except Exception:  # noqa: BLE001 -- el motivo técnico va al log, nunca a la interfaz
        _log.warning("togroup: no se pudo armar la ficha de repuestos del lote %s", batch_id, exc_info=True)
        motivos = {m.upper(): "No se pudo armar la ficha de Repuestos TOTAL." for m in modelos}

    pendientes = {m.upper() for m in modelos}
    with history_db.session(settings.META_DB_PATH) as conn:
        items = [it for it in history_db.list_togroup_batch_items(conn, batch_id)
                 if (it["modelo_resuelto"] or "").upper() in pendientes and it["estado"] == "ESPERANDO_COPILOT"]
        for it in items:
            if it["modelo_resuelto"].upper() not in fichas:
                motivo = motivos.get(it["modelo_resuelto"].upper(), "Repuestos TOTAL no generó su ficha.")
                history_db.update_togroup_batch_item(
                    conn, batch_id, it["codigo_ingresado"], actualizado_at=_now(),
                    observacion_resolucion=f"Sin ficha de Repuestos TOTAL: {motivo}",
                )
    for it in items:
        lineas = fichas.get(it["modelo_resuelto"].upper())
        if lineas:
            preparar_fuentes_y_prompt(settings, batch_id, it["codigo_ingresado"], especificaciones_respaldo=lineas)


def _ejecutar_lote(settings: Settings, batch_id: str, solo_fotos: Optional[list[str]] = None) -> None:
    """`solo_fotos`: repuestos -SP- separados del lote; el bot solo les baja la foto de AMS."""
    solo_fotos = solo_fotos or []
    # Heartbeat independiente de stdout: cubre TODO el ciclo de vida del
    # worker (preparación, subprocess, procesamiento del Excel) -- se detiene
    # limpio en el `finally`, sin importar por dónde salga la función.
    detener_heartbeat = threading.Event()
    ticker_heartbeat = threading.Thread(
        target=_tick_heartbeat, args=(settings, batch_id, detener_heartbeat, HEARTBEAT_TICK_SECONDS), daemon=True,
    )
    ticker_heartbeat.start()
    try:
        pipeline_dir, venv_python = _requerir_pipeline_configurado(settings)

        with history_db.session(settings.META_DB_PATH) as conn:
            items = list(history_db.list_togroup_batch_items(conn, batch_id))
        modelos = sorted({
            it["modelo_resuelto"] for it in items
            if it["estado"] == "PENDIENTE" and it["modelo_resuelto"]
        })

        if not modelos and not solo_fotos:
            _marcar_batch(settings, batch_id, estado="COMPLETADO", terminado_at=_now(),
                          paso_actual="Ningún modelo válido para scrapear en este lote.")
            return

        _marcar_batch(settings, batch_id, estado="SCRAPEANDO", paso_actual="Preparando scraper TOGroup...")
        _marcar_items(settings, batch_id, modelos, estado="SCRAPEANDO")

        ruta_entrada = _leer_ruta_modelos_entrada(pipeline_dir)
        _escribir_modelos_xlsx(ruta_entrada, sorted(set(modelos) | set(solo_fotos)))

        proc = _start_bot_process(pipeline_dir, venv_python)
        _marcar_batch(settings, batch_id, subprocess_pid=proc.pid)

        detener_vigilancia = threading.Event()
        vigilante = threading.Thread(
            target=_vigilar_cancelacion, args=(settings, batch_id, proc, detener_vigilancia), daemon=True,
        )
        vigilante.start()

        log_path = settings.LOG_DIR / f"togroup_batch_{batch_id}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            assert proc.stdout is not None
            # Se guarda la salida CRUDA completa (no solo STAGE/STATUS/PROGRESS):
            # bot_togroup.py imprime diagnóstico valioso (login, "no se encontró
            # tarjeta exacta", capturas de pantalla guardadas, etc.) en líneas sin
            # prefijo reconocido, y sin este log esas líneas se perdían por
            # completo -- imposible diagnosticar un fallo silencioso (rc=0 con
            # `main()` retornando antes de guardar) sin ellas.
            with open(log_path, "w", encoding="utf-8", errors="replace") as log_file:
                for raw in iter(proc.stdout.readline, ""):
                    line = (raw or "").rstrip("\n")
                    log_file.write(line + "\n")
                    log_file.flush()
                    if not line:
                        continue
                    if line.startswith("STAGE "):
                        _actualizar_paso(settings, batch_id, line[len("STAGE "):].strip())
                    elif line.startswith("STATUS "):
                        _actualizar_paso(settings, batch_id, line[len("STATUS "):].strip())
                    elif line.startswith("PROGRESS "):
                        _actualizar_paso(settings, batch_id, f"Progreso: {line[len('PROGRESS '):].strip()}")
            rc = proc.wait()
        finally:
            detener_vigilancia.set()
            vigilante.join(timeout=2)
        _marcar_batch(settings, batch_id, subprocess_pid=None)

        with history_db.session(settings.META_DB_PATH) as conn:
            fila_actual = history_db.get_togroup_batch(conn, batch_id)
        if fila_actual and fila_actual["cancel_requested"]:
            _marcar_batch(settings, batch_id, estado="CANCELADO", terminado_at=_now(),
                          paso_actual="Cancelado por el usuario.")
            _marcar_items(settings, batch_id, modelos, estado="INTERRUMPIDO")
            return

        if rc != 0:
            _marcar_batch(
                settings, batch_id, estado="ERROR", error=f"El scraper TOGroup terminó con código {rc}.",
                paso_actual="El scraper TOGroup terminó con error.", terminado_at=_now(),
            )
            _marcar_items(settings, batch_id, modelos, estado="ERROR",
                          observacion_resolucion="El scraper TOGroup terminó con error.")
            return

        _finalizar_scraping(settings, batch_id, modelos)
        repuestos = [m for m in modelos if es_repuesto(m)]
        if repuestos:
            _marcar_batch(settings, batch_id, paso_actual=(
                f"Armando la ficha de {len(repuestos)} repuesto(s) -SP- con Repuestos TOTAL (AMS + togroup)..."))
            _preparar_repuestos(settings, batch_id, repuestos)
        separados = (f" {len(solo_fotos)} repuesto(s) -SP- separados del lote: solo se bajó su foto de AMS."
                     if solo_fotos else "")
        _marcar_batch(
            settings, batch_id, estado="ESPERANDO_COPILOT", terminado_at=_now(),
            paso_actual="Scraping completo. La etapa Copilot todavía no está integrada en esta fase." + separados,
        )
    except Exception as exc:  # noqa: BLE001 -- se registra el error, nunca se pierde en el hilo de fondo
        _marcar_batch(settings, batch_id, estado="ERROR", error=str(exc), terminado_at=_now(),
                      paso_actual="Error inesperado.")
    finally:
        # Se detiene limpio sin importar por dónde salió la función (return
        # temprano, excepción, o fin normal) -- nunca queda un ticker huérfano
        # actualizando el heartbeat de un lote que ya terminó.
        detener_heartbeat.set()
        ticker_heartbeat.join(timeout=2)


# --------------------------------------------------------------------------
# Reprocesamiento manual de una respuesta ya guardada (fase 2B.1). Nunca
# abre Copilot, nunca envía nada, nunca incrementa copilot_intentos --
# aplica el normalizador/parser CORREGIDOS sobre `respuesta_cruda_copilot`
# que ya existe. `reprocesar_respuesta_guardada` es de solo lectura (vista
# previa); `confirmar_reprocesamiento` persiste solo tras confirmación
# explícita del llamador y deja un registro en `togroup_reprocess_log`.
# --------------------------------------------------------------------------

def _reprocesar_respuesta_pura(crudo: str, *, otras_marcas: bool = False) -> dict[str, Any]:
    from app.services import togroup_prompt_parser
    from app.services.togroup_response_normalizer import (
        normalizar_encabezado_razonamiento,
        normalizar_etiquetas_sin_salto_de_linea,
    )

    sin_razonamiento, normalizacion_aplicada = normalizar_encabezado_razonamiento(crudo)
    normalizado, etiquetas_aplicada = normalizar_etiquetas_sin_salto_de_linea(
        sin_razonamiento, otras_marcas=otras_marcas)
    resultado = togroup_prompt_parser.parsear_respuesta_copilot(normalizado, otras_marcas=otras_marcas)
    if isinstance(resultado, togroup_prompt_parser.ResultadoAuditoria):
        return {
            "resultado_tipo": "AUDITORIA", "normalizacion_aplicada": normalizacion_aplicada,
            "normalizacion_etiquetas_aplicada": etiquetas_aplicada,
            "pregunta_auditoria": resultado.pregunta, "ficha": None, "motivo_invalido": None,
        }
    if isinstance(resultado, togroup_prompt_parser.ResultadoFicha):
        return {
            "resultado_tipo": "FICHA", "normalizacion_aplicada": normalizacion_aplicada,
            "normalizacion_etiquetas_aplicada": etiquetas_aplicada,
            "pregunta_auditoria": None, "motivo_invalido": None,
            "ficha": {
                "especificaciones": resultado.especificaciones, "aplicacion": resultado.aplicacion,
                "recomendacion": resultado.recomendacion, "observacion": resultado.observacion,
                "accesorios": resultado.accesorios, "empaque": resultado.empaque,
                **({"medida": resultado.medida, "peso": resultado.peso} if otras_marcas else {}),
            },
        }
    return {
        "resultado_tipo": "INVALIDA", "normalizacion_aplicada": normalizacion_aplicada,
        "normalizacion_etiquetas_aplicada": etiquetas_aplicada,
        "pregunta_auditoria": None, "ficha": None, "motivo_invalido": resultado.motivo,
    }


def peso_y_medida_de_la_ia(item: Any, medida: Optional[str], peso: Optional[str]) -> dict[str, str]:
    """Lo que separó la IA (solo otras marcas) para lo que está vacío: lo que ya puso la
    persona o midió CCA siempre gana."""
    return {k: v for k, v in (("medida", medida), ("peso", peso)) if v and not item[k]}


#: Mismo criterio de "activo" que el polling del frontend (`ESTADOS_ACTIVOS`
#: + `ESTADOS_ITEM_COPILOT_ACTIVOS` + `ESPERANDO_AUDITORIA`, en
#: `features/togroup-pipeline/togroupPipelineShared.tsx`), MÁS
#: `ESPERANDO_COPILOT`: ese estado no está en `ESTADOS_ITEM_COPILOT_ACTIVOS`
#: del frontend (que solo controla la frecuencia del polling), pero acá sí
#: importa -- un item en `ESPERANDO_COPILOT` todavía no lo tomó ningún
#: worker (el coordinador lo reclama recién en su propio tick,
#: `togroup_copilot_coordinator._bucle`), así que excluirlo dejaría "listo"
#: un lote con trabajo real todavía sin arrancar.
_ESTADOS_ITEM_ACTIVOS = frozenset({
    "ESPERANDO_COPILOT", "ENVIANDO_COPILOT", "PROCESANDO_COPILOT",
    "ESPERANDO_AUDITORIA", "LISTA_PARA_REANUDAR",
})


def avisar_si_lote_listo(settings: Settings, conn: sqlite3.Connection, batch_id: str) -> None:
    """Tras una transición de item a LISTO que puede dejar el lote entero sin
    trabajo pendiente, revisa si ya no queda ningún item activo y, de ser
    así, avisa una sola vez.

    DEBE llamarse con el MISMO `conn` -- y dentro de la MISMA transacción --
    que ya hizo el UPDATE del item que motivó la revisión, nunca con una
    conexión nueva. El bridge corre N workers en paralelo (commit 3233d9f):
    dos pueden terminar el último item activo casi al mismo tiempo. Como ese
    UPDATE anterior ya le exige a SQLite el lock de escritura sobre esta
    conexión, un segundo worker que llegue acá con SU propio UPDATE (de OTRO
    item) queda bloqueado (`PRAGMA busy_timeout`, `history_db.connect`)
    hasta que esta transacción haga commit -- así el chequeo de
    `notification_service.existe_referencia` que sigue ve siempre el estado
    ya confirmado del primero en llegar, nunca uno a medio escribir."""
    lote = history_db.get_togroup_batch(conn, batch_id)
    if lote is None or lote["estado"] in ("CREANDO", "RESOLVIENDO", "SCRAPEANDO"):
        return
    items = history_db.list_togroup_batch_items(conn, batch_id)
    if any(it["estado"] in _ESTADOS_ITEM_ACTIVOS for it in items):
        return
    referencia = f"{batch_id}:lote-listo"
    if notification_service.existe_referencia(conn, referencia):
        return
    n_listo = sum(1 for it in items if it["estado"] == "LISTO")
    #: Fase 2026-09-15: un lote puede terminar sin ningún item LISTO (todos en
    #: ERROR_REQUIERE_REVISION/ERROR/otro terminal) -- antes nadie avisaba en
    #: ese caso (ver docstring de la función: ahora se llama también desde
    #: las transiciones a ERROR_REQUIERE_REVISION). El mensaje con al menos
    #: un LISTO queda EXACTO como antes (ya cubierto por tests existentes,
    #: incluso mezclado con items en ERROR); solo se agrega un mensaje nuevo
    #: para el caso que antes ni siquiera llegaba a revisarse.
    if n_listo > 0:
        mensaje = f"Lote TOGroup listo: {n_listo} ficha(s) para revisar"
    else:
        n_revision = sum(1 for it in items if it["estado"] in ("ERROR_REQUIERE_REVISION", "ERROR"))
        mensaje = (
            f"Lote TOGroup terminado: {n_revision} ficha(s) requieren revisión"
            if n_revision > 0 else "Lote TOGroup terminado sin ninguna ficha lista"
        )
    notification_service.enviar(
        settings, conn, "TOGROUP_LOTE_LISTO", mensaje,
        f"/administracion/fichas-togroup?batch={batch_id}",
        referencia=referencia,
    )


def reprocesar_respuesta_guardada(settings: Settings, batch_id: str, codigo_ingresado: str) -> dict[str, Any]:
    """Vista previa de solo lectura -- NUNCA persiste, nunca abre Copilot,
    nunca toca `copilot_intentos`. Exige que el item tenga una
    `respuesta_cruda_copilot` real ya guardada (nunca se inventa una)."""
    with history_db.session(settings.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    if item is None:
        raise TogroupBatchNotFoundError(f"No existe el item '{codigo_ingresado}' en el lote '{batch_id}'.")
    if not item["respuesta_cruda_copilot"]:
        raise TogroupReprocesoInvalidoError(
            f"El item '{codigo_ingresado}' no tiene una respuesta cruda de Copilot guardada para reprocesar."
        )
    resultado = _reprocesar_respuesta_pura(
        item["respuesta_cruda_copilot"], otras_marcas=es_otras_marcas(item))
    return {
        "codigo_ingresado": codigo_ingresado, "modelo_resuelto": item["modelo_resuelto"],
        **resultado,
    }


def confirmar_reprocesamiento(
    settings: Settings, batch_id: str, codigo_ingresado: str, *, usuario: str,
) -> dict[str, Any]:
    """Persiste el resultado de `reprocesar_respuesta_guardada` -- recalcula
    de nuevo sobre la MISMA `respuesta_cruda_copilot` (nunca confía en un
    resultado calculado hace rato en otra request) y recién ahí escribe.
    Nunca abre Copilot, nunca incrementa `copilot_intentos`. Registra la
    acción en `togroup_reprocess_log` para dejar auditoría del
    reprocesamiento en sí."""
    preview = reprocesar_respuesta_guardada(settings, batch_id, codigo_ingresado)
    ahora = _now()
    with history_db.session(settings.META_DB_PATH) as conn:
        if preview["resultado_tipo"] == "FICHA":
            f = preview["ficha"]
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="LISTO",
                especificaciones=f["especificaciones"], aplicacion=f["aplicacion"],
                recomendacion=f["recomendacion"], observacion=f["observacion"],
                accesorios=f["accesorios"], empaque=f["empaque"], pregunta_auditoria=None,
                **peso_y_medida_de_la_ia(
                    history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado), f.get("medida"), f.get("peso")),
                copilot_error=None, normalizacion_reasoning_aplicada=int(preview["normalizacion_aplicada"]),
                normalizacion_etiquetas_aplicada=int(preview["normalizacion_etiquetas_aplicada"]),
                actualizado_at=ahora,
            )
            avisar_si_lote_listo(settings, conn, batch_id)
        elif preview["resultado_tipo"] == "AUDITORIA":
            history_db.insert_togroup_item_audit(
                conn, batch_id=batch_id, codigo_ingresado=codigo_ingresado,
                modelo=preview["modelo_resuelto"] or "", pregunta=preview["pregunta_auditoria"], preguntado_en=ahora,
            )
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="ESPERANDO_AUDITORIA",
                pregunta_auditoria=preview["pregunta_auditoria"], copilot_error=None,
                normalizacion_reasoning_aplicada=int(preview["normalizacion_aplicada"]),
                normalizacion_etiquetas_aplicada=int(preview["normalizacion_etiquetas_aplicada"]),
                actualizado_at=ahora,
            )
            notification_service.enviar(
                settings, conn, "COPILOT_ESPERANDO_AUDITORIA",
                f"Copilot necesita auditoría: {codigo_ingresado}",
                f"/administracion/fichas-togroup?batch={batch_id}&item={codigo_ingresado}",
                referencia=f"{batch_id}:{codigo_ingresado}",
            )
        else:  # INVALIDA -- se conserva en ERROR, nunca se inventa una ficha
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="ERROR",
                copilot_error=preview["motivo_invalido"],
                normalizacion_reasoning_aplicada=int(preview["normalizacion_aplicada"]),
                normalizacion_etiquetas_aplicada=int(preview["normalizacion_etiquetas_aplicada"]),
                actualizado_at=ahora,
            )
        history_db.insert_togroup_reprocess_log(
            conn, batch_id=batch_id, codigo_ingresado=codigo_ingresado, usuario=usuario, ejecutado_en=ahora,
            resultado_tipo="CONFIRMADO", resultado_resumen=preview["resultado_tipo"],
        )
    return preview
