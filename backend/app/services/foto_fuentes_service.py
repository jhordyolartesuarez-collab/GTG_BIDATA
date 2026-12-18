"""Fuentes TOGroup a partir de fotos tomadas por el equipo (MAN/ESPEC/ALLI),
fase 1 de docs/CAPTURA_FUENTES_EQUIPO.md (especificación completa ahí).

Almacenamiento en `settings.BIGDATA_DIR`, dos modos:
- PACKING: `BIGDATA_DIR/PACKING/<Pxxxx-n>/<MODELO>/{MAN,ESPEC,ALLI}` -- varios
  dispositivos pueden subir a la vez, sin candado.
- INDEPENDIENTE: `BIGDATA_DIR/INDEPENDIENTE/<MODELO>/<AAAAMMDD-HHMMSS>/{...}`
  -- requiere el candado de `history_db.bigdata_captura_locks` (dueño =
  dispositivo, sin TTL).

Cada grupo (MAN/ESPEC/ALLI) es `originales/NNN.jpg` (crudas) + el PDF unido
`<MODELO>_<TIPO>.pdf`, reconstruido entero tras cada cambio (idempotente).
ESPEC además guarda `clasificacion.json` (categoría por foto + "sin placa" +
nota libre). Cada carpeta de captura (packing o independiente) lleva un
`.captura.json` con `creada_at` -- así "última captura" (`ultima_captura`) se
decide por ESE timestamp, nunca por mtime de carpeta (en Windows el mtime de
una carpeta cambia con cada archivo agregado, así que una captura vieja a la
que se le suma una foto "ganaría" si se comparara mtime).
"""
from __future__ import annotations

import asyncio
import difflib
import functools
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional, Union

from PIL import Image, ImageOps

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import history_db, product_service

TIPOS = ("MAN", "ESPEC", "ALLI")
#: 2026-10-02: OBS = evidencia de la observación de calidad, en su propia
#: carpeta (antes iba mezclada en ALLI/Producto). Es un grupo de fotos más
#: (subir, borrar, mover, miniatura) pero NO una fuente TOGroup: nunca arma
#: PDF ni va a Copilot -- por eso `TIPOS` sigue siendo solo las tres fuentes.
TIPOS_FOTO = TIPOS + ("OBS",)
MODOS = ("PACKING", "INDEPENDIENTE")
CATEGORIAS_ESPEC = (
    "PLACA", "STICKER", "CAJA", "TABLA", "GRABADO", "ACCESORIOS", "ADVERTENCIAS", "MEDIDAS",
)
#: Fase 5 (2026-09-22): chips fijos de la mesa de revisión de calidad del
#: packing -- nunca texto libre en los chips (ver `guardar_observaciones`),
#: solo la nota de texto corto acompaña con detalle.
OBSERVACIONES_CHIPS = (
    "Accesorio faltante (CCA)", "Caja Rota (CCA)", "Observación de caja (CCA)", "Cambio de descripción (BIDATA)",
    "Data nueva (BIDATA)", "Diferencia de Diseño (ID)", "Agregar a la web (ID)", "Producto roto (CCA)", "Producto golpeado (CCA)", "Calidad Producto (CCA)",
)
#: 2026-09-29: los `observaciones.json` ya guardados en BIGDATA traen los
#: nombres anteriores. Se traducen al LEER (nunca se reescribe el archivo);
#: "Especificaciones no coinciden" y "Otro" no tienen equivalente: se leen tal
#: cual (historial visible en informe/prompt) y al GUARDAR se descartan en vez
#: de rechazar el pedido, porque el cliente reenvía los chips que leyó.
_CHIPS_RENOMBRADOS = {
    "Accesorio faltante": "Accesorio faltante (CCA)",
    "Cambio de descripción": "Cambio de descripción (BIDATA)",
    "Diferencia de diseño": "Diferencia de Diseño (ID)",
}
_CHIPS_OBSOLETOS = ("Especificaciones no coinciden", "Otro")
#: QC-A (2026-09-25, plan de control de calidad sin WhatsApp/Word): veredicto
#: de calidad por modelo dentro de `observaciones.json`. Conjunto cerrado;
#: ausente = pendiente de revisar. Es independiente del color rojo/ámbar/verde
#: de la tarjeta, que sigue saliendo solo de los conteos de fotos.
VEREDICTOS = ("CONFORME", "OBSERVACION")
#: 2026-10-02: un modelo solo se revisa (cualquier veredicto) con MÁS de dos fotos
#: de fuentes (MAN/ESPEC/ALLI) en su captura -- se pasaron modelos marcados
#: conformes sin una sola foto. La evidencia (OBS) no cuenta.
MIN_FOTOS_VEREDICTO = 3
_MAX_LADO = 2000
_MAX_FOTOS = 40
_MODELO_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\- ∕]{0,60}$")
# Repuestos TOTAL como "TG1302306-SP-15/25": la "/" sería una subcarpeta en disco
# y un corte en la URL, así que aquí el modelo lleva "∕" (U+2215, se ve igual).
# ZK guarda el real: buscar siempre con `_modelo_zk`.
_BARRA = "∕"


def _modelo_zk(modelo: str) -> str:
    return modelo.replace(_BARRA, "/")
_PREFIJO_OK = re.compile(r"^[A-Za-z0-9]{1,20}$")

# ponytail: lock global de proceso; si algún día hay varios workers de
# uvicorn (hoy corre uno solo, ver INICIAR_GTG_BIDATA_REMOTO.cmd), pasar a
# candado de archivo. Sin esto, dos dispositivos subiendo al mismo modelo en
# modo packing (sin candado a propósito) pueden calcular el mismo número de
# archivo (`n = int(fotos[-1].stem) + 1`) y el segundo PISA la foto del
# primero sin error -- mismo riesgo en el leer-modificar-escribir de
# `clasificacion.json` y en `_rearmar_pdf` concurrente.
_LOCK = threading.Lock()


def _con_candado(func):
    """Serializa TODAS las funciones que mutan archivos de una captura --
    nunca dos a la vez, sin importar el modelo (más simple y ya suficiente
    que un candado por modelo; el cuerpo de estas funciones es rápido)."""
    @functools.wraps(func)
    def envoltorio(*args, **kwargs):
        with _LOCK:
            return func(*args, **kwargs)
    return envoltorio


# --- Lo último leído de la carpeta de red (2026-11-07) ----------------------
# Ninguna pantalla espera a la red salvo la primera vez: lo que cambia la app queda guardado
# al instante (`_estado_capturas` lo guarda al terminar cada cambio) y lo que alguien copió a
# mano aparece al releer en segundo plano, cada `_RED_TOPE_S`. Si la red se cuelga, se sigue
# mostrando lo último leído en vez de dejar la pantalla esperando.
_RED_TOPE_S = 20
_RED: dict[str, tuple[float, object]] = {}  # clave -> (cuándo EMPEZÓ esa lectura, valor)
_RED_LOCK = threading.Lock()
_RED_RENOVANDO: set[str] = set()


def _clave_red(prefijo: str, ruta: Path) -> str:
    return f"{prefijo}:{os.path.normcase(str(ruta))}"


def _red_guardar(clave: str, desde: float, valor) -> None:
    """Gana la lectura que EMPEZÓ más tarde: una relectura lenta nunca pisa un cambio posterior."""
    with _RED_LOCK:
        if clave not in _RED or _RED[clave][0] <= desde:
            _RED[clave] = (desde, valor)


def _red_olvidar(prefijo: str) -> None:
    with _RED_LOCK:
        for clave in [c for c in _RED if c.startswith(prefijo)]:
            del _RED[clave]


def _red(clave: str, leer):
    """El último valor leído de la red para `clave`. Si tiene más de `_RED_TOPE_S` se devuelve
    igual y se relee en segundo plano (una relectura a la vez por clave)."""
    hit = _RED.get(clave)
    if hit is None:
        desde = time.monotonic()
        valor = leer()
        _red_guardar(clave, desde, valor)
        return valor
    if time.monotonic() - hit[0] > _RED_TOPE_S:
        with _RED_LOCK:
            lanzar = clave not in _RED_RENOVANDO
            _RED_RENOVANDO.add(clave)
        if lanzar:
            def renovar() -> None:
                try:
                    desde = time.monotonic()
                    _red_guardar(clave, desde, leer())
                except Exception:  # noqa: BLE001 -- red caída: se sigue mostrando lo último leído
                    logging.getLogger(__name__).warning("Fotos de fuentes: no se pudo releer %s", clave, exc_info=True)
                finally:
                    with _RED_LOCK:
                        _RED_RENOVANDO.discard(clave)
            threading.Thread(target=renovar, daemon=True, name="fotos-red-releer").start()
    return hit[1]


class FotoFuenteError(DomainError):
    codigo = "FOTO_FUENTE_INVALIDA"
    status_code = 400


class FotoFuenteCandadoError(DomainError):
    codigo = "FOTO_FUENTE_CANDADO"
    status_code = 409


class FotoFuenteArchivoEnUsoError(DomainError):
    """La carpeta compartida negó escribir/borrar un archivo (WinError 32/5): otro
    equipo o programa lo puede tener abierto. Lo lanza el router, nunca este módulo."""
    codigo = "FOTO_FUENTE_ARCHIVO_EN_USO"
    status_code = 409


class FotoFuenteNoEncontradaError(FotoFuenteError):
    """Endpoint BINARIO (`foto_referencia`/`foto_llegada`) sin foto
    disponible -- 404, no 400: no es una petición inválida, es un recurso
    que no existe (mismo patrón que `ProductImageNotFoundError`)."""
    codigo = "FOTO_FUENTE_NO_ENCONTRADA"
    status_code = 404


class FotoFuenteVersionDesactualizadaError(FotoFuenteError):
    """Fase 6: la URL versionada (`?v=`) ya no coincide con la versión
    ACTUAL de la foto -- el cliente tiene una URL vieja apuntando a
    contenido que cambió. Nunca se sirve el archivo nuevo bajo esa URL
    vieja (perdería la garantía de `immutable`); el cliente tiene que pedir
    la URL nueva (con el `v` que devuelve el catálogo)."""
    codigo = "FOTO_FUENTE_VERSION_DESACTUALIZADA"
    status_code = 409


def _validar_modelo(modelo: str) -> str:
    modelo = modelo.strip().replace("/", _BARRA)
    if not _MODELO_OK.match(modelo) or ".." in modelo:
        raise FotoFuenteError("Modelo con caracteres no permitidos.")
    return modelo


def _modelo_carpeta(modelo: str) -> Optional[str]:
    """El modelo tal como lo usa esta pantalla ("/" -> "∕", ver `_BARRA`), o None
    si igual no puede ser carpeta: se omite en vez de tumbar el packing entero."""
    try:
        return _validar_modelo(modelo)
    except FotoFuenteError:
        return None


def _packing_carpeta_id(prefijo: str, numero: int) -> str:
    prefijo = (prefijo or "").strip()
    if not _PREFIJO_OK.match(prefijo):
        raise FotoFuenteError("Prefijo de packing con caracteres no permitidos.")
    normalizado = prefijo[1:] if prefijo[:1] in ("P", "p") else prefijo
    return f"P{normalizado}-{numero}"


def listar_modelos_packing(settings: Settings, prefijo: str, numero: int) -> list[str]:
    """Modelos NEW de un packing."""
    return [m for m, _ in listar_modelos_packing_con_new(settings, prefijo, numero)]


def listar_modelos_packing_con_new(
    settings: Settings, prefijo: str, numero: int, *, solo_new: bool = True,
) -> list[tuple[str, bool]]:
    """Fase 6: como `listar_modelos_packing`, pero con el flag `es_new` por
    modelo -- `solo_new=False` ("Todos") también incluye los que no son NEW.
    Import local: `togroup_pipeline_service` importa este módulo para `resolver_fuentes_bigdata`.

    NEW (2026-12-12) = lo marca el Excel de contenedores O no existe en BD_PRODUCTOS: el Excel no siempre
    lo marca (misma regla que `modelos_packing_para_lote`). Los repuestos no cuentan: nunca van a la base."""
    from app.services import excel_reader, zk_consulta_service
    from app.services import togroup_pipeline_service as pipeline

    pipeline_dir, _venv = pipeline._requerir_pipeline_configurado(settings)
    pares = [(c, new) for c, new in (
        (_modelo_carpeta(m), new)
        for m, new in pipeline.resolver_modelos_packing_con_new(pipeline_dir, prefijo, numero, solo_new=False)
    ) if c]
    try:
        en_bd = excel_reader.get_bd_productos_cache(settings).index_modelo
        zk = zk_consulta_service.get_consulta_cache(settings)
        pares = [(m, new or (_clave_modelo(m) not in en_bd and not _es_repuesto_zk(zk, m))) for m, new in pares]
    except (DomainError, OSError):  # el Excel se está guardando o la red no responde: vale lo que dice el packing
        logging.getLogger(__name__).warning("Packing %s-%s: NEW solo según el Excel de contenedores", prefijo, numero, exc_info=True)
    if solo_new:
        pares = [p for p in pares if p[1]]
        if not pares:  # nada: que lo explique quien ya sabe el motivo exacto (sin columna NEW / sin ningún NEW)
            pipeline.resolver_modelos_packing_con_new(pipeline_dir, prefijo, numero, solo_new=True)
    return pares


# Repuestos en informes (2026-11-03): False = fuera, True = incluidos, "solo" = solo repuestos.
Repuestos = Union[bool, Literal["solo"]]


def es_repuesto(modelo: str, familia: Optional[str]) -> bool:
    """Repuesto (2026-10-19): calidad no les saca fotos, los revisa importaciones.
    TOTAL los marca con "-SP-" en el modelo; el resto, con la FAMILIA de
    TOTAL_ZK ("SR0101 - REPUESTOS SERVICIO TÉCNICO", "REPUESTOS AUTOPARTES"...).
    Tolera errores de tipeo ("REPUSTOS", "RESPUESTO") sin tildes ni mayúsculas."""
    if "-SP-" in modelo.upper():
        return True
    texto = unicodedata.normalize("NFKD", familia or "").encode("ascii", "ignore").decode().upper()
    return any(difflib.SequenceMatcher(None, palabra, "REPUESTO").ratio() >= 0.8
               for palabra in re.findall(r"[A-Z]+", texto))


def _es_repuesto_zk(cache, modelo: str) -> bool:
    from app.utils.normalization import normalize_modelo

    filas = cache.filas_por_codigo_total_zk.get(normalize_modelo(_modelo_zk(modelo)).normalized, [])
    return es_repuesto(modelo, str(filas[0].valores.get("FAMILIA") or "") if filas else None)


def sin_repuestos(settings: Settings, modelos: list[str]) -> list[str]:
    from app.services import zk_consulta_service

    cache = zk_consulta_service.get_consulta_cache(settings)
    return [m for m in modelos if not _es_repuesto_zk(cache, m)]


def resolver_codigos_independiente(settings: Settings, codigos: list[str]) -> list[dict]:
    """Modelo o SKU -> modelo real de ZK_ORDENAMIENTO.xlsx (TOTAL_ZK), UNA
    sola carga de caché para toda la lista. Mismo criterio estricto que
    `togroup_pipeline_service.crear_lote` en modo "modelos"
    (`resolver_codigo`): nunca una coincidencia aproximada, un código
    ambiguo o inexistente queda con `modelo=None` y el motivo en `error` --
    nunca se inventa ni se elige entre duplicados. Import local: ver
    `listar_modelos_packing`, mismo motivo (ciclo de imports)."""
    from app.services import togroup_pipeline_service as pipeline
    from app.services import zk_consulta_service

    cache = zk_consulta_service.get_consulta_cache(settings)
    resultados = []
    for codigo in codigos:
        modelo, _estado, observacion = pipeline.resolver_codigo(cache, codigo)
        resultados.append({"codigo": codigo, "modelo": modelo and modelo.replace("/", _BARRA), "error": observacion})
    return resultados


def resolver_modelo(settings: Settings, codigo: str) -> str:
    """Un solo código -- ver `resolver_codigos_independiente`. Usada por el
    candado independiente: modo independiente NUNCA crea una captura con el
    código crudo que tipeó el usuario (podría ser un SKU), siempre con el
    modelo real."""
    resultado = resolver_codigos_independiente(settings, [codigo])[0]
    if resultado["modelo"] is None:
        raise FotoFuenteError(resultado["error"] or f"'{codigo}' no se encontró.")
    return resultado["modelo"]


# --- Candado de modo independiente ------------------------------------------

def estado_candado(settings: Settings, codigo: str, device_id: str) -> dict:
    modelo = resolver_modelo(settings, codigo)
    modelo = _validar_modelo(modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        candado = history_db.get_bigdata_captura_lock(conn, modelo)
    if candado is None:
        return {"modelo": modelo, "tomado": False}
    return {
        "modelo": modelo, "tomado": True, "mio": candado["device_id"] == device_id,
        "device_id": candado["device_id"], "tomado_at": candado["tomado_at"],
    }


def _nuevo_captura_ts(settings: Settings, modelo: str) -> str:
    """`AAAAMMDD-HHMMSS`, con sufijo `-2`/`-3`/... si dos tomas caen en el
    mismo segundo (dos liberaciones/tomas seguidas): sin esto, la segunda
    reusaría la carpeta de la primera en vez de crear una nueva."""
    base = settings.BIGDATA_DIR / "INDEPENDIENTE" / modelo
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidato, sufijo = ts, 2
    while (base / candidato).exists():
        candidato, sufijo = f"{ts}-{sufijo}", sufijo + 1
    return candidato


def _ultima_captura_ts_independiente(settings: Settings, modelo: str) -> Optional[str]:
    """`captura_ts` de la última captura INDEPENDIENTE ya existente para este
    modelo (reusa `listar_capturas`, sin duplicar el recorrido de carpetas)
    -- `None` si nunca se capturó nada en modo independiente para él."""
    independientes = [c for c in listar_capturas(settings, modelo) if c["modo"] == "INDEPENDIENTE"]
    if not independientes:
        return None
    return max(independientes, key=lambda c: c["creada_at"])["root"].name


def tomar_candado(settings: Settings, modelo: str, device_id: str, *, nueva: bool = False) -> dict:
    """Idempotente para el mismo dispositivo (reusa la captura en curso).

    Fase 3 (2026-09-22), reversión explícita de la Fase 1: sin candado
    existente, por DEFECTO continúa la ÚLTIMA captura independiente que ya
    existe para el modelo (si hay una) -- antes siempre generaba una nueva,
    y eso hacía parecer que "se perdió todo" al retomar. `nueva=True` (botón
    explícito "Empezar captura nueva" en la interfaz) fuerza una carpeta
    nueva aunque ya exista una anterior. `liberar_candado` sigue sin borrar
    ninguna carpeta -- solo la fila del candado.

    El SELECT de abajo es solo para elegir `captura_ts` -- NO decide si el
    candado es tuyo (dos dispositivos pueden pasarlo a la vez: un SELECT no
    bloquea). Quien decide es `tomar_bigdata_captura_lock` (INSERT con
    `ON CONFLICT DO NOTHING`) + releer la fila después.

    Resuelve el código PRIMERO (`resolver_modelo`) -- defensa en profundidad,
    nunca crea una captura con el código crudo aunque algo llame esta
    función sin pasar por `estado_candado` antes."""
    modelo = resolver_modelo(settings, modelo)
    modelo = _validar_modelo(modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        existente = history_db.get_bigdata_captura_lock(conn, modelo)
        if existente is not None and existente["device_id"] != device_id:
            raise FotoFuenteCandadoError(
                f"Este modelo ya está tomado por otro dispositivo desde {existente['tomado_at']}."
            )
        if existente is not None:
            captura_ts = existente["captura_ts"]
        elif nueva:
            captura_ts = _nuevo_captura_ts(settings, modelo)
        else:
            captura_ts = _ultima_captura_ts_independiente(settings, modelo) or _nuevo_captura_ts(settings, modelo)
        fila = history_db.tomar_bigdata_captura_lock(
            conn, modelo=modelo, device_id=device_id, captura_ts=captura_ts, ahora=datetime.now().isoformat(),
        )
        if fila["device_id"] != device_id:
            raise FotoFuenteCandadoError(
                f"Este modelo ya está tomado por otro dispositivo desde {fila['tomado_at']}."
            )
    return {"tomado": True, "mio": True, "modelo": modelo, "device_id": fila["device_id"], "tomado_at": fila["tomado_at"]}


def liberar_candado(settings: Settings, modelo: str, device_id: str, *, forzar: bool = False) -> None:
    """`modelo` es la clave EXACTA del candado -- a propósito, nunca se
    resuelve acá (a diferencia de `estado_candado`/`tomar_candado`): liberar
    nunca crea nada, así que no necesita esa defensa, y resolver rompería
    liberar un candado viejo cuyo código ya no resuelve igual (o cuyo dueño
    lo tomó con el modelo real directamente, no con un SKU)."""
    modelo = _validar_modelo(modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        existente = history_db.get_bigdata_captura_lock(conn, modelo)
        if existente is not None and existente["device_id"] != device_id and not forzar:
            raise FotoFuenteCandadoError("Este modelo está tomado por otro dispositivo.")
        history_db.liberar_bigdata_captura_lock(conn, modelo=modelo)


# --- Resolución de la carpeta de captura ------------------------------------

def _marcador_path(root: Path) -> Path:
    return root / ".captura.json"


def _crear_captura_si_no_existe(root: Path, modo: str, packing_id: Optional[str]) -> dict:
    marcador = _marcador_path(root)
    if marcador.is_file():
        return json.loads(marcador.read_text(encoding="utf-8"))
    root.mkdir(parents=True, exist_ok=True)
    datos = {"modo": modo, "packing_id": packing_id, "creada_at": datetime.now().isoformat()}
    tmp = marcador.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(datos), encoding="utf-8")
    os.replace(tmp, marcador)
    _red_olvidar("carpetas:")
    _red_olvidar("ultima:")
    return datos


def listar_capturas(settings: Settings, modelo: str) -> list[dict]:
    """Todas las capturas (packing e independiente) que existen HOY para un
    modelo, con su `root` real -- no solo las últimas."""
    modelo = _validar_modelo(modelo)
    base = settings.BIGDATA_DIR
    out: list[dict] = []
    packing_dir = base / "PACKING"
    if packing_dir.is_dir():
        for packing_root in packing_dir.iterdir():
            candidato = packing_root / modelo
            marcador = _marcador_path(candidato)
            if marcador.is_file():
                out.append({**json.loads(marcador.read_text(encoding="utf-8")), "root": candidato})
    indep_dir = base / "INDEPENDIENTE" / modelo
    if indep_dir.is_dir():
        for ts_root in indep_dir.iterdir():
            marcador = _marcador_path(ts_root)
            if marcador.is_file():
                out.append({**json.loads(marcador.read_text(encoding="utf-8")), "root": ts_root})
    return out


def ultima_captura(settings: Settings, modelo: str) -> Optional[dict]:
    """La de `creada_at` más reciente -- NUNCA por mtime de carpeta (ver
    docstring del módulo)."""
    # 2026-11-07: una captura VACÍA (solo su marcador) no cuenta. Abrir un modelo en el visor de
    # otro packing la creaba sin subir nada (THT18803 en P2026-98) y le ganaba a la real con
    # 40 fotos: fichas y catálogo veían el modelo sin fotos.
    capturas = [c for c in listar_capturas(settings, modelo) if not _solo_marcador(c["root"])]
    if not capturas:
        return None
    return max(capturas, key=lambda c: c["creada_at"])


def _solo_marcador(root: Path) -> bool:
    try:
        return {p.name for p in root.iterdir()} <= {_marcador_path(root).name}
    except OSError:
        return False


def _resolver_captura(
    settings: Settings, modo: str, modelo: str, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    crear: bool = True,
) -> Path:
    """`crear=False`: solo la ruta, sin crear la captura (una vacía pasaría a ser la `ultima_captura`)."""
    modelo = _validar_modelo(modelo)
    if modo == "PACKING":
        if not prefijo or numero is None:
            raise FotoFuenteError("Falta prefijo/número de packing.")
        packing_id = _packing_carpeta_id(prefijo, numero)
        root = settings.BIGDATA_DIR / "PACKING" / packing_id / modelo
        if crear:
            _crear_captura_si_no_existe(root, modo, packing_id)
        return root
    if modo == "INDEPENDIENTE":
        if not device_id:
            raise FotoFuenteError("Falta identidad del dispositivo.")
        with history_db.session(settings.META_DB_PATH) as conn:
            candado = history_db.get_bigdata_captura_lock(conn, modelo)
        if candado is None or candado["device_id"] != device_id:
            raise FotoFuenteCandadoError("Este modelo no está tomado por este dispositivo en modo independiente.")
        root = settings.BIGDATA_DIR / "INDEPENDIENTE" / modelo / candado["captura_ts"]
        if crear:
            _crear_captura_si_no_existe(root, modo, None)
        return root
    raise FotoFuenteError(f"Modo desconocido '{modo}'.")


# --- Grupo MAN/ESPEC/ALLI (originales/ + PDF unido) -------------------------

def _carpeta_tipo(root: Path, tipo: str) -> Path:
    if tipo not in TIPOS_FOTO:
        raise FotoFuenteError(f"Tipo desconocido '{tipo}'.")
    return root / tipo


def _originales(root: Path, tipo: str) -> Path:
    return _carpeta_tipo(root, tipo) / "originales"


def _pdf_destino(root: Path, modelo: str, tipo: str) -> Path:
    return _carpeta_tipo(root, tipo) / f"{modelo}_{tipo}.pdf"


def _listar(carpeta: Path) -> dict[str, os.DirEntry]:
    """Todo el contenido de una carpeta en UN pedido a la red: en Windows cada entrada ya
    trae fecha y tamaño (`DirEntry.stat()` no vuelve a preguntar). Antes se preguntaba por
    cada foto: un packing de 209 fotos tardaba 2,4 s (23 s en frío) y así tarda 8 ms
    (0,3 s en frío), medido 2026-11-07. Carpeta inexistente o red caída: vacío."""
    try:
        with os.scandir(carpeta) as it:
            return {e.name: e for e in it}
    except OSError:
        return {}


def _jpgs(entradas: dict[str, os.DirEntry]) -> list[os.DirEntry]:
    """Las fotos (`*.jpg`) de un `_listar`, en el mismo orden que daba `sorted(glob)`."""
    return sorted((e for n, e in entradas.items() if n.lower().endswith(".jpg") and e.is_file()),
                  key=lambda e: Path(e.path))


def _fotos(root: Path, tipo: str) -> list[Path]:
    return [Path(e.path) for e in _jpgs(_listar(_originales(root, tipo)))]


def _motivos_obs_path(root: Path) -> Path:
    """{foto de OBS: motivo} -- de qué motivo es cada foto de evidencia."""
    return root / "OBS" / "motivos.json"


_RE_FOTO_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


def _ids_subidos_path(root: Path) -> Path:
    """{"TIPO:foto_id": archivo} -- fotos que el cliente ya subió con ese identificador, para que
    un reintento (la respuesta se perdió) no la duplique."""
    return root / "ids_subidos.json"


def _id_ya_subido(root: Path, clave: str, existe) -> Optional[str]:
    """El archivo con que se guardó `clave`, solo si todavía existe (borrada = se puede volver a subir)."""
    ruta = _ids_subidos_path(root)
    if not ruta.is_file():
        return None
    try:
        nombre = json.loads(ruta.read_text(encoding="utf-8")).get(clave)
    except ValueError:
        return None
    return nombre if nombre and existe(nombre) else None


def _recordar_id(root: Path, clave: str, nombre: str) -> None:
    ruta = _ids_subidos_path(root)
    try:
        ids = json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}
    except ValueError:
        ids = {}
    ids[clave] = nombre
    _reemplazar(ruta, json.dumps(ids).encode("utf-8"))


def _foto_id_valido(foto_id: Optional[str]) -> Optional[str]:
    if foto_id is None:
        return None
    if not _RE_FOTO_ID.match(foto_id):
        raise FotoFuenteError("Identificador de foto inválido.")
    return foto_id


def _leer_motivos_obs(root: Path) -> dict:
    ruta = _motivos_obs_path(root)
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}


def _quitar_motivo_obs(root: Path, nombre: str) -> None:
    motivos = _leer_motivos_obs(root)
    if motivos.pop(nombre, None) is not None:
        _reemplazar(_motivos_obs_path(root), json.dumps(motivos, ensure_ascii=False).encode("utf-8"))


def fotos_evidencia(root: Path, chips: Optional[list[str]] = None) -> list[Path]:
    """Fotos de evidencia de la observación, ya en la versión que se muestra:
    las de OBS; si no hay (revisiones anteriores al 2026-10-02, cuando la
    evidencia iba a Producto), las de ALLI salvo la 1ª, que es la "Llegó".
    `chips`: solo las de esos motivos (más las que no tienen motivo), para el
    informe de un área."""
    obs = _rutas_mostrar(root, "OBS")
    if obs:
        if chips is not None:
            motivos = _leer_motivos_obs(root)
            obs = [p for p in obs if motivos.get(p.name) in (None, *chips)]
        return obs
    return _rutas_mostrar(root, "ALLI")[1:]


def _a_rgb(img: Image.Image) -> Image.Image:
    """Fase 7 (2026-09-23): un `.convert("RGB")` directo sobre una imagen
    RGBA/LA/paleta-con-transparencia DESCARTA el canal alfa sin mirarlo --
    si el archivo guarda basura de color bajo los píxeles totalmente
    transparentes (visto real: `TFBLI2123_A.png`, rayas de colores bajo la
    zona "transparente"), esa basura queda a la vista. Acá se compone sobre
    fondo BLANCO usando el canal alfa como máscara antes de aplanar -- único
    helper, usado en los tres sitios que antes hacían `convert("RGB")` a
    secas (`_normalizar`, `_rearmar_pdf`, `_miniatura_desde`)."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        fondo = Image.new("RGB", img.size, (255, 255, 255))
        fondo.paste(img, mask=img.getchannel("A"))
        return fondo
    return img.convert("RGB")


def _normalizar(datos: bytes) -> bytes:
    """Orienta según EXIF, reduce a `_MAX_LADO` y recodifica JPEG (el celular
    manda 4-8 MB por foto). Bytes que no son imagen -> error de dominio."""
    try:
        img = _a_rgb(ImageOps.exif_transpose(Image.open(io.BytesIO(datos))))
    except Exception as exc:
        raise FotoFuenteError("El archivo no es una imagen válida.") from exc
    img.thumbnail((_MAX_LADO, _MAX_LADO))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def _reemplazar(destino: Path, datos: bytes) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    tmp.write_bytes(datos)
    os.replace(tmp, destino)


def _corregida_path(root: Path, tipo: str, nombre_original: str) -> Path:
    return _carpeta_tipo(root, tipo) / "corregidas" / nombre_original


def _ruta_mostrar(root: Path, tipo: str, original: Path) -> Path:
    """Fase 2 (escáner en vivo): si hay una versión con corrección de
    perspectiva/contraste para esta foto, se usa ESA para el PDF y la
    miniatura -- el original en `originales/` nunca se toca ni se
    sobreescribe."""
    corregida = _corregida_path(root, tipo, original.name)
    return corregida if corregida.is_file() else original


def _rutas_mostrar(root: Path, tipo: str) -> list[Path]:
    """`_ruta_mostrar` de cada foto de `_fotos`, con UN listado de `corregidas/`
    en vez de una consulta por foto: en la carpeta de red cada consulta cuesta
    ~1 ms y un informe de packing grande tiene cientos (2026-10-16)."""
    corregidas = _corregida_path(root, tipo, "x").parent
    try:
        hay = {e.name for e in os.scandir(corregidas) if e.is_file()}
    except OSError:
        hay = set()
    return [corregidas / p.name if p.name in hay else p for p in _fotos(root, tipo)]


def _rearmar_pdf(root: Path, modelo: str, tipo: str) -> None:
    destino = _pdf_destino(root, modelo, tipo)
    fotos = _fotos(root, tipo)
    if not fotos:
        destino.unlink(missing_ok=True)
        return
    imgs = [_a_rgb(Image.open(_ruta_mostrar(root, tipo, p))) for p in fotos]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=150)
    _reemplazar(destino, buf.getvalue())


def _marcar_pdf_pendiente(root: Path, modelo: str, tipo: str) -> None:
    """Fase 6 (2026-09-23): medido por la orquestadora -- `_rearmar_pdf`
    inmediato en cada mutación decodifica TODAS las fotos del grupo bajo el
    mismo `_LOCK` global (0.43s la foto 1, 1.64s la 40; un manual de 40
    páginas suma 40s de candado bloqueando a TODOS los dispositivos del
    packing). En vez de rearmar acá, solo se borra el PDF vigente --
    "pendiente" es simplemente que el archivo no existe en disco, mismo
    patrón que ya usaba `_rearmar_pdf` cuando `fotos` quedaba vacío. Se
    rearma recién cuando alguien lo necesita (`_asegurar_pdf`, lado lector);
    sobrevive un reinicio del backend gratis, sin ningún marcador nuevo.

    Un PDF IMPORTADO (`.importado`) nunca se toca acá: no hay fotos de las
    que rearmarlo, así que "marcarlo pendiente" borrando el archivo sería
    perder el único PDF que existe para esa fuente. En la práctica ningún
    llamador actual llega hasta acá con un tipo importado (`agregar`/
    `mover_a_grupo` ya lo rechazan antes), pero el guard vive aquí para que
    sea IMPOSIBLE por construcción, no por accidente de los call-sites."""
    if _importado_marker(root, tipo).exists():
        return
    _pdf_destino(root, modelo, tipo).unlink(missing_ok=True)


@_con_candado
def _asegurar_pdf(root: Path, modelo: str, tipo: str) -> Optional[Path]:
    """Arma el PDF de `tipo` si falta y hay fotos para armarlo -- llamado del
    lado del LECTOR (`resolver_fuentes_bigdata`), nunca en cada mutación (ver
    `_marcar_pdf_pendiente`). Bajo el mismo `_LOCK` que las mutaciones: sin
    esto, un `agregar` concurrente justo mientras esto arma el PDF deja un
    PDF de N-1 páginas que ya nadie vuelve a marcar pendiente (la foto N ya
    se subió antes de este `_asegurar_pdf`, así que ningún mutador posterior
    la va a volver a tocar). Con el mismo `_LOCK`, las dos operaciones nunca
    se entrelazan: o el `agregar` termina antes (este rearma con la foto ya
    puesta) o termina después (su propio `_marcar_pdf_pendiente` vuelve a
    borrar el PDF que este acaba de armar, quedando pendiente para el
    próximo lector). Un PDF importado nunca se rearma ni se pisa -- se
    devuelve tal cual si existe."""
    destino = _pdf_destino(root, modelo, tipo)
    if _importado_marker(root, tipo).exists():
        return destino if destino.is_file() else None
    if not destino.is_file():
        _rearmar_pdf(root, modelo, tipo)
    return destino if destino.is_file() else None


def _importado_marker(root: Path, tipo: str) -> Path:
    return _carpeta_tipo(root, tipo) / ".importado"


# --- Clasificación ESPEC (categoría por foto + "sin placa" + nota) ---------

def _clasificacion_path(root: Path) -> Path:
    return _carpeta_tipo(root, "ESPEC") / "clasificacion.json"


def _leer_clasificacion(root: Path) -> dict:
    ruta = _clasificacion_path(root)
    if not ruta.is_file():
        return {"sin_placa": False, "nota": "", "fotos": {}}
    return json.loads(ruta.read_text(encoding="utf-8"))


def _guardar_clasificacion(root: Path, datos: dict) -> None:
    ruta = _clasificacion_path(root)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


# --- Observaciones de calidad al recibir (Fase 5, mesa de revisión) --------

def _observaciones_path(root: Path) -> Path:
    return root / "observaciones.json"


def _leer_observaciones(root: Path) -> dict:
    ruta = _observaciones_path(root)
    if not ruta.is_file():
        return {"chips": [], "texto": ""}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if "chips" in datos:
        datos["chips"] = [_CHIPS_RENOMBRADOS.get(c, c) for c in datos["chips"]]
    return datos


def _chips_a_guardar(chips: list[str]) -> list[str]:
    """Traduce los nombres viejos, descarta los obsoletos y rechaza el resto."""
    chips = [_CHIPS_RENOMBRADOS.get(c, c) for c in chips if c not in _CHIPS_OBSOLETOS]
    invalidos = [c for c in chips if c not in OBSERVACIONES_CHIPS]
    if invalidos:
        raise FotoFuenteError(f"Chip de observación desconocido: '{invalidos[0]}'.")
    return chips


def _guardar_observaciones_archivo(settings: Settings, root: Path, datos: dict, *, usuario: str) -> None:
    """Único lugar que escribe `observaciones.json`, y por eso el que anota el historial."""
    previo = _leer_observaciones(root)
    ruta = _observaciones_path(root)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)
    _red_olvidar(_clave_red("revision", root.parent))  # el control de packings lo relee (`control_packing_service`)
    _anotar_historial(settings, root, previo, datos, usuario)


#: Lo que una persona decide; quién y cuándo van en columnas aparte.
_CAMPOS_HISTORIAL = ("veredicto", "chips", "texto", "detalles", "cajas_revisadas", "cajas_con_observacion")


def _decidido(obs: dict) -> dict:
    return {k: obs[k] for k in _CAMPOS_HISTORIAL if obs.get(k)}


def _clave_historial(root: Path) -> str:
    """La captura, sin la ruta del servidor: "PACKING/P2026-107/TG123" (o INDEPENDIENTE/modelo/fecha)."""
    return "/".join(root.parts[-3:])


def _anotar_historial(settings: Settings, root: Path, previo: dict, nuevo: dict, usuario: str) -> None:
    """Historial de observaciones (2026-12-12): quién puso, cambió o quitó qué. Nunca se edita ni se borra.
    Guardar lo mismo lo anota solo si es OTRA persona (dos revisaron igual). La primera vez se anota también
    lo que ya había antes del historial. A mejor esfuerzo: el archivo ya está guardado."""
    antes, ahora = _decidido(previo), _decidido(nuevo)
    clave, cuando = _clave_historial(root), datetime.now(timezone.utc).isoformat()
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            ultimo = conn.execute(
                "SELECT usuario FROM observaciones_historial WHERE captura = ? ORDER BY id DESC LIMIT 1", (clave,)).fetchone()
            filas = []
            if ultimo is None and antes:
                filas.append((clave, previo.get("revisado_por") or "", previo.get("revisado_at") or "", antes))
            quien = ultimo["usuario"] if ultimo else previo.get("revisado_por")
            if antes != ahora or (ahora and quien != usuario):
                filas.append((clave, usuario, cuando, ahora))
            conn.executemany(
                "INSERT INTO observaciones_historial (captura, usuario, creado_at, datos) VALUES (?, ?, ?, ?)",
                [(*f[:3], json.dumps(f[3], ensure_ascii=False)) for f in filas])
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Observaciones: no se pudo anotar el historial de %s", clave, exc_info=True)


def historial_observaciones(
    settings: Settings, modo: str, modelo: str, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> list[dict]:
    """Del más nuevo al más viejo. `accion`: PUSO, CAMBIO, CONFIRMO (otra persona, lo mismo) o QUITO."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(
            "SELECT usuario, creado_at, datos FROM observaciones_historial WHERE captura = ? ORDER BY id",
            (_clave_historial(root),)).fetchall()
    out, antes = [], {}
    for f in filas:
        datos = json.loads(f["datos"])
        accion = "QUITO" if not datos else "PUSO" if not antes else "CONFIRMO" if datos == antes else "CAMBIO"
        out.append({"usuario": f["usuario"], "fecha": f["creado_at"], "accion": accion, "datos": datos or antes})
        antes = datos
    return out[::-1]


@_con_candado
def guardar_observaciones(
    settings: Settings, modo: str, modelo: str, *, chips: list[str], texto: str, usuario: str,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """El equipo de calidad marca qué no coincidió al comparar la foto
    Referencia (portal) contra la Llegó (BIGDATA de este packing) -- chips
    FIJOS (`OBSERVACIONES_CHIPS`, nunca se inventa uno nuevo) + una nota
    corta. Mismo mecanismo en packing e independiente, sin ramas por modo.
    Van al prompt de Copilot (ver `togroup_pipeline_service.construir_fuentes`
    / `resolver_fuentes_bigdata`) -- nunca cambian el color de la tarjeta,
    que sale solo de las fuentes (ver `_estado_color` en `catalogo_packing`)."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    chips = _chips_a_guardar(chips)
    previo = _leer_observaciones(root)
    if previo.get("veredicto") == "OBSERVACION" and not chips:
        raise FotoFuenteError(
            "Este modelo está marcado con observación: dejá al menos un motivo, o marcalo como conforme."
        )
    nuevo = {"chips": list(chips), "texto": (texto or "").strip()[:500]}
    # Este guardado (el formulario de CapturaPanel) edita chips y nota, nunca
    # el veredicto: lo conserva junto con quién y cuándo lo dio, las cajas y el
    # detalle de cada motivo que sigue marcado (2026-12-04: antes se perdían).
    for campo in ("veredicto", "revisado_por", "revisado_at", "cajas_revisadas", "cajas_con_observacion"):
        if campo in previo:
            nuevo[campo] = previo[campo]
    detalles = {c: v for c, v in (previo.get("detalles") or {}).items() if c in chips}
    if detalles:
        nuevo["detalles"] = detalles
    _guardar_observaciones_archivo(settings, root, nuevo, usuario=usuario)
    return _estado_capturas(root)


def _cajas(valor, campo: str) -> Optional[int]:
    if valor in (None, ""):
        return None
    try:
        n = int(str(valor).strip())
    except ValueError:
        raise FotoFuenteError(f"{campo} tiene que ser un número entero.") from None
    if not 0 < n <= 999:
        raise FotoFuenteError(f"{campo} tiene que estar entre 1 y 999.")
    return n


def texto_cajas(obs: dict) -> str:
    """"1 de 3 cajas revisadas" (o "3 cajas revisadas" sin el otro dato); vacío sin datos."""
    revisadas, con_obs = obs.get("cajas_revisadas"), obs.get("cajas_con_observacion")
    if revisadas and con_obs:
        return f"{con_obs} de {revisadas} cajas revisadas"
    if revisadas:
        return f"{revisadas} cajas revisadas"
    return ""


@_con_candado
def guardar_veredicto(
    settings: Settings, modo: str, modelo: str, *, veredicto: str, chips: list[str], texto: str, usuario: str,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    cajas_revisadas=None, cajas_con_observacion=None, detalles: Optional[dict] = None,
    revisado_at: Optional[str] = None,
) -> dict:
    """Veredicto de calidad de UN modelo (QC-A): CONFORME (un toque, sin
    chips ni nota) u OBSERVACION (al menos un chip de `OBSERVACIONES_CHIPS`,
    nota opcional de 500 caracteres). `usuario` es SIEMPRE el de la sesión
    (lo pone la ruta, nunca el cliente) y `revisado_at` es UTC. Se valida
    todo ANTES de resolver la captura, así un pedido inválido nunca crea la
    carpeta del modelo. Un archivo viejo sin estos campos sigue siendo
    válido: veredicto ausente = pendiente.

    `cajas_revisadas`/`cajas_con_observacion` (opcionales, solo OBSERVACION):
    se revisaron varias cajas del modelo y el problema estaba en algunas. Es
    dato del ENVÍO, solo para los informes -- nunca llega a Copilot.

    `detalles` (2026-10-02): una línea corta POR MOTIVO ({motivo: texto}),
    así cada área lee solo lo suyo y a Copilot solo llega lo del producto.
    Solo se guardan los de motivos marcados y no vacíos.

    `PENDIENTE` (2026-10-02): quita la revisión hecha por error (motivos,
    nota, quién y cuándo) y el modelo vuelve a contar como pendiente.

    `revisado_at` (buzón, 2026-10-16): cuándo se revisó de verdad si se envió con la PC apagada; si no, ahora."""
    if veredicto == "PENDIENTE":
        root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
        _guardar_observaciones_archivo(settings, root, {"chips": [], "texto": ""}, usuario=usuario)
        (_carpeta_tipo(root, "OBS") / "observacion.txt").unlink(missing_ok=True)
        return _estado_capturas(root)
    if veredicto not in VEREDICTOS:
        raise FotoFuenteError(f"Veredicto desconocido: '{veredicto}'.")
    revisadas = _cajas(cajas_revisadas, "Cajas revisadas")
    con_obs = _cajas(cajas_con_observacion, "Cajas con observación")
    if revisadas and con_obs and con_obs > revisadas:
        raise FotoFuenteError("Las cajas con observación no pueden ser más que las revisadas.")
    if veredicto == "CONFORME":
        chips, texto, revisadas, con_obs = [], "", None, None
    else:
        chips = _chips_a_guardar(chips)
        if not chips:
            raise FotoFuenteError("Una observación necesita al menos un motivo.")
        texto = (texto or "").strip()[:500]
    limpios: dict[str, str] = {}
    if veredicto == "OBSERVACION":
        for chip, valor in (detalles or {}).items():
            chip = _CHIPS_RENOMBRADOS.get(str(chip), str(chip))
            valor = str(valor or "").strip()[:200]
            if chip in chips and valor:
                limpios[chip] = valor
    sin_crear = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    fotos = sum(len(_fotos(sin_crear, tipo)) for tipo in TIPOS)
    if fotos < MIN_FOTOS_VEREDICTO:
        raise FotoFuenteError(
            f"Faltan fotos: tiene {fotos} de Producto, Manual o Especificaciones en este packing "
            f"y para revisarlo hacen falta al menos {MIN_FOTOS_VEREDICTO}."
        )
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    ahora = revisado_at or datetime.now(timezone.utc).isoformat()
    datos = {"chips": list(chips), "texto": texto, "veredicto": veredicto, "revisado_por": usuario, "revisado_at": ahora}
    if limpios:
        datos["detalles"] = limpios
    if revisadas:
        datos["cajas_revisadas"] = revisadas
    if con_obs:
        datos["cajas_con_observacion"] = con_obs
    _guardar_observaciones_archivo(settings, root, datos, usuario=usuario)
    # El detalle legible junto a las fotos de evidencia, para quien abre la carpeta OBS.
    detalle = _carpeta_tipo(root, "OBS") / "observacion.txt"
    if veredicto == "OBSERVACION":
        _reemplazar(detalle, (
            f"Modelo: {modelo}\n"
            + "".join(f"- {chip}: {limpios.get(chip, '-')}\n" for chip in chips)
            + (f"Detalle general: {texto}\n" if texto else "")
            + f"Cajas: {texto_cajas(datos) or '-'}\n"
            f"Revisó: {usuario} ({ahora[:16].replace('T', ' ')} UTC)\n"
        ).encode("utf-8"))
    else:
        detalle.unlink(missing_ok=True)
    return _estado_capturas(root)


# --- Pesos y medidas por modelo + Excel por packing -------------------------

def _medidas_path(root: Path) -> Path:
    return root / "medidas.json"


def _leer_medidas(root: Path) -> dict:
    ruta = _medidas_path(root)
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}


def _numero_positivo(valor, campo: str) -> Optional[float]:
    """Vacío = no medido (None). Acepta coma decimal; rechaza negativos/cero."""
    if valor is None or str(valor).strip() == "":
        return None
    try:
        n = float(str(valor).strip().replace(",", "."))
    except ValueError:
        raise FotoFuenteError(f"'{campo}' no es un número.") from None
    if not 0 < n < 100000:
        raise FotoFuenteError(f"'{campo}' fuera de rango.")
    return round(n, 3)


def _texto_medidas(valor) -> Optional[str]:
    """Un solo campo `largo x ancho x alto` (cm). Acepta x, X, × o * como
    separador; se guarda normalizado ("40 x 30 x 20"). Vacío = no medido."""
    if valor is None or str(valor).strip() == "":
        return None
    partes = re.split(r"\s*[xX×*]\s*", str(valor).strip())
    numeros = [_numero_positivo(p, "medidas") for p in partes]
    if len(numeros) != 3 or None in numeros:
        raise FotoFuenteError("Las medidas van como largo x ancho x alto (ej. 40 x 30 x 20).")
    return " x ".join(f"{n:g}" for n in numeros)


#: Un producto que viene en varias cajas (2026-12-12): tope por modelo y forma del id que elige el cliente.
_MAX_CAJAS = 30
_CAJA_ID_OK = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


def _escribir_medidas(root: Path, datos: dict) -> None:
    ruta = _medidas_path(root)
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


def _limpiar_cajas(cajas) -> list[dict]:
    if not isinstance(cajas, list) or not all(isinstance(c, dict) for c in cajas):
        raise FotoFuenteError("Las cajas no tienen la forma esperada.")
    if len(cajas) > _MAX_CAJAS:
        raise FotoFuenteError(f"Máximo {_MAX_CAJAS} cajas por producto.")
    out = [{
        "id": str(c.get("id") or ""), "nombre": " ".join(str(c.get("nombre") or "").split())[:60],
        "peso_kg": _numero_positivo(c.get("peso_kg"), "peso"), "medidas": _texto_medidas(c.get("medidas")),
    } for c in cajas]
    ids = [c["id"] for c in out]
    if len(set(ids)) != len(ids) or not all(map(_CAJA_ID_OK.match, ids)):
        raise FotoFuenteError("Cada caja necesita su propio identificador.")
    return out


def _peso_total(cajas: list[dict]) -> Optional[float]:
    """Peso del producto completo; None mientras falte pesar alguna caja (una suma a medias engaña)."""
    pesos = [c.get("peso_kg") for c in cajas]
    return round(sum(pesos), 3) if pesos and None not in pesos else None


def _vincular_foto_a_caja(root: Path, caja: str, version: str) -> None:
    """La foto va al grupo Producto como cualquier otra; la caja solo recuerda su versión (la fecha del
    archivo), que no cambia al reordenar. Si se borra la foto, esa versión deja de existir y no se muestra."""
    datos = _leer_medidas(root)
    cajas = datos.setdefault("cajas", [])
    destino = next((c for c in cajas if c["id"] == caja), None)
    if destino is None:  # la foto llegó antes que el guardado de la caja nueva
        if len(cajas) >= _MAX_CAJAS:
            return
        destino = {"id": caja, "nombre": "", "peso_kg": None, "medidas": None}
        cajas.append(destino)
        datos.update(peso_kg=_peso_total(cajas), medidas=None)
    destino.setdefault("fotos", []).append(version)
    _escribir_medidas(root, datos)


def _clave_modelo(modelo: str) -> str:
    from app.utils.normalization import normalize_modelo

    return normalize_modelo(_modelo_zk(modelo)).normalized


def _registrar_medida_modelo(settings: Settings, modelo: str, valores: dict, origen: str, usuario: str,
                             registrado_at: Optional[str] = None) -> None:
    """La última medida de cada modelo (tabla `medidas_modelo`). Vaciarla en una captura
    solo borra el índice si venía de esa misma captura."""
    # ponytail: borrar no vuelve a la medida anterior de otro packing ni limpia el Excel de
    # importaciones (queda lo último escrito); si hace falta, re-indexar desde los medidas.json.
    clave = _clave_modelo(modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        if valores.get("peso_kg") is None and valores.get("medidas") is None:
            conn.execute("DELETE FROM medidas_modelo WHERE clave = ? AND origen = ?", (clave, origen))
            return
        conn.execute(
            "INSERT INTO medidas_modelo (clave, modelo, peso_kg, medidas, origen, registrado_por, registrado_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(clave) DO UPDATE SET modelo = excluded.modelo, "
            "peso_kg = excluded.peso_kg, medidas = excluded.medidas, origen = excluded.origen, "
            "registrado_por = excluded.registrado_por, registrado_at = excluded.registrado_at "
            "WHERE excluded.registrado_at >= COALESCE(medidas_modelo.registrado_at, '')",
            (clave, _modelo_zk(modelo), valores.get("peso_kg"), valores.get("medidas"), origen, usuario,
             registrado_at or datetime.now(timezone.utc).isoformat()),
        )


_indexado: set[str] = set()


def medidas_por_modelo(settings: Settings) -> dict[str, dict]:
    """Modelo normalizado -> su última medida (peso_kg, medidas, origen, registrado_por).
    La primera vez por proceso indexa en segundo plano las medidas anteriores a la tabla."""
    if str(settings.META_DB_PATH) not in _indexado:
        _indexado.add(str(settings.META_DB_PATH))
        threading.Thread(target=indexar_medidas_existentes, args=(settings,), daemon=True,
                         name="indexar-medidas").start()
    with history_db.session(settings.META_DB_PATH) as conn:
        return {f["clave"]: dict(f) for f in conn.execute("SELECT * FROM medidas_modelo")}


def indexar_medidas_existentes(settings: Settings) -> int:
    """Llena `medidas_modelo` con los `medidas.json` ya guardados (los anteriores a la
    tabla). Recorre la carpeta de red: solo en segundo plano."""
    n = 0
    for patron, origen in (("PACKING/*/*/medidas.json", None), ("INDEPENDIENTE/*/*/medidas.json", "INDEPENDIENTE")):
        for ruta in settings.BIGDATA_DIR.glob(patron):
            try:
                m = json.loads(ruta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            modelo = ruta.parent.parent.name if origen else ruta.parent.name
            _registrar_medida_modelo(settings, modelo, m, origen or ruta.parent.parent.name,
                                     m.get("registrado_por") or "", m.get("registrado_at") or "")
            n += 1
    return n


def excel_pesos_medidas_path(settings: Settings, prefijo: str, numero: int) -> Path:
    packing_id = _packing_carpeta_id(prefijo, numero)
    return settings.BIGDATA_DIR / "PACKING" / packing_id / f"PESOS_MEDIDAS_{packing_id}.xlsx"


def _generar_excel_pesos_medidas(settings: Settings, prefijo: str, numero: int) -> Path:
    """Reescribe entero el Excel del packing desde los `medidas.json` de cada
    modelo (idempotente; el JSON es la fuente, el Excel es solo la vista).
    Nuevo archivo en BIGDATA, nunca toca el XLSM productivo."""
    import openpyxl
    from app.services import zk_consulta_service
    from app.utils.normalization import normalize_modelo

    destino = excel_pesos_medidas_path(settings, prefijo, numero)
    cache = zk_consulta_service.get_consulta_cache(settings)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PESOS_MEDIDAS"
    ws.append(["SKU", "MODELO", "PESO (kg)", "MEDIDAS (cm)", "CAJA"])
    filas_out = []
    for carpeta in (p for p in destino.parent.iterdir() if p.is_dir()):
        m = _leer_medidas(carpeta)
        if not m:
            continue
        filas = cache.filas_por_codigo_total_zk.get(normalize_modelo(_modelo_zk(carpeta.name)).normalized, [])
        fila = filas[0] if filas else None
        sku = fila.valores.get("SKU") if fila else None
        # Mismo orden que el catálogo del packing: el de ZK_ORDENAMIENTO; sin fila de ZK, al final.
        orden, modelo = (fila is None, fila.excel_row if fila else 0, carpeta.name), _modelo_zk(carpeta.name)
        cajas = m.get("cajas") or []
        if not cajas:
            filas_out.append((orden, [sku, modelo, m.get("peso_kg"), m.get("medidas"), None]))
        for i, c in enumerate(cajas, 1):  # una fila por caja; `sorted` conserva su orden
            nombre = f"{i} de {len(cajas)}" + (f": {c['nombre']}" if c.get("nombre") else "")
            filas_out.append((orden, [sku, modelo, c.get("peso_kg"), c.get("medidas"), nombre]))
    for _, fila_excel in sorted(filas_out, key=lambda x: x[0]):
        ws.append(fila_excel)
    ws.freeze_panes = "A2"
    tmp = destino.with_suffix(".tmp")
    wb.save(tmp)
    wb.close()
    os.replace(tmp, destino)
    return destino


@_con_candado
def guardar_medidas(
    settings: Settings, modo: str, modelo: str, *, peso_kg, medidas, usuario: str,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    cajas: Optional[list] = None,
) -> dict:
    """Peso y medidas de UN modelo (todo opcional, vacío = no medido). Se
    valida ANTES de resolver la captura. En modo packing regenera el Excel del
    packing; en independiente solo queda el JSON (el Excel es por packing).

    `cajas` (2026-12-12): el producto viene en varias, cada una con lo suyo; el peso del modelo es la suma y
    las medidas quedan vacías (no existe una sola). `[]` = volvió a ser una sola. `None` = un cliente que no
    sabe de cajas: si el modelo las tiene no se le deja pisarlas."""
    if cajas:
        limpias = _limpiar_cajas(cajas)
        valores = {"peso_kg": _peso_total(limpias), "medidas": None, "cajas": limpias}
    else:
        valores = {"peso_kg": _numero_positivo(peso_kg, "peso"), "medidas": _texto_medidas(medidas)}
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    guardadas = {c["id"]: c for c in _leer_medidas(root).get("cajas") or []}
    if cajas is None and guardadas:
        raise FotoFuenteError("Este producto está marcado en varias cajas. Actualiza la página para medir cada una.")
    for c in valores.get("cajas", []):
        c["fotos"] = guardadas.get(c["id"], {}).get("fotos", [])  # las pone la subida de fotos, nunca el cliente
    _escribir_medidas(root, {**valores, "registrado_por": usuario, "registrado_at": datetime.now(timezone.utc).isoformat()})
    origen = _packing_carpeta_id(prefijo, numero) if modo == "PACKING" else "INDEPENDIENTE"
    _registrar_medida_modelo(settings, modelo, valores, origen, usuario)
    if modo == "PACKING":
        _generar_excel_pesos_medidas(settings, prefijo, numero)
    return _estado_capturas(root)


def obtener_excel_pesos_medidas(settings: Settings, prefijo: str, numero: int) -> tuple[bytes, str]:
    """Descarga de solo lectura; lo regenera al pedirlo (siempre al día)."""
    if not (settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero)).is_dir():
        raise FotoFuenteNoEncontradaError("Este packing todavía no tiene capturas.")
    ruta = _generar_excel_pesos_medidas(settings, prefijo, numero)
    return ruta.read_bytes(), ruta.name


@_con_candado
def guardar_nota_espec(
    settings: Settings, modo: str, modelo: str, *, sin_placa: bool, nota: str,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    clasif = _leer_clasificacion(root)
    clasif["sin_placa"] = bool(sin_placa)
    clasif["nota"] = (nota or "").strip()[:280]
    _guardar_clasificacion(root, clasif)
    return _estado_capturas(root)


# --- Subida / borrado / import PDF / estado ---------------------------------

def agregar(
    settings: Settings, modo: str, modelo: str, tipo: str, datos: bytes, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    categoria: Optional[str] = None, motivo: Optional[str] = None, foto_id: Optional[str] = None,
    caja: Optional[str] = None,
) -> dict:
    """`caja` (solo Producto): la caja del producto a la que pertenece la foto (`_vincular_foto_a_caja`).
    `motivo` (solo OBS): el motivo de observación del que es evidencia esta foto.
    `foto_id`: el identificador que eligió el cliente -- si ya se guardó una foto con él, no se
    guarda otra: se devuelve la misma posición (reintento tras una respuesta perdida).

    2026-10-19 (fotos lentas): decodificar y recomprimir la foto y leer el estado de la
    captura en la carpeta de red quedan FUERA del candado global -- antes cada subida tenía
    a todas las demás esperando por eso. Bajo el candado solo queda elegir el número y escribir.

    2026-11-07: tampoco se escribe bajo el candado: la foto viaja a la carpeta de red antes (a un
    temporal junto a las demás) y bajo el candado solo se le pone su número (`os.replace`, instantáneo).
    Con la red lenta, antes cada subida tenía a todas las demás esperando lo que tardaba en escribirse."""
    jpg = _normalizar(datos)
    # Solo la ruta: la captura se crea bajo el candado (`_agregar_normalizada`), nunca acá -- dos
    # celulares con la primera foto de un modelo nuevo chocaban al crearla a la vez.
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    tmp = _originales(root, tipo) / f".subiendo-{os.urandom(8).hex()}.tmp"  # no es *.jpg: `_fotos` no lo ve
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        tmp.write_bytes(jpg)
        root, indice, nueva = _agregar_normalizada(
            settings, modo, modelo, tipo, tmp, prefijo=prefijo, numero=numero, device_id=device_id,
            categoria=categoria, motivo=motivo, foto_id=foto_id, caja=caja,
        )
    finally:
        tmp.unlink(missing_ok=True)  # reintento ya guardado o error: no queda basura
    if nueva:
        _precalentar_en_segundo_plano(settings, *nueva, jpg)
    return {**_estado_capturas(root), "indice_agregado": indice}


@_con_candado
def _agregar_normalizada(
    settings: Settings, modo: str, modelo: str, tipo: str, tmp: Path, *,
    prefijo: Optional[str], numero: Optional[int], device_id: Optional[str],
    categoria: Optional[str], motivo: Optional[str], foto_id: Optional[str], caja: Optional[str],
) -> tuple[Path, int, Optional[tuple[Path, os.stat_result]]]:
    """(captura, posición de la foto, (archivo nuevo, su stat) -- None si era un reintento ya guardado).
    `tmp`: la foto ya escrita en la carpeta de destino (ver `agregar`); acá solo se numera."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    modelo = _validar_modelo(modelo)
    foto_id = _foto_id_valido(foto_id)
    if foto_id:
        # ponytail: si la foto ya se reordenó, la posición puede haber cambiado de dueña; el reintento
        # ocurre segundos después de subir, antes de que nadie la vea ni la mueva.
        ya = _id_ya_subido(root, f"{tipo}:{foto_id}", lambda n: (_originales(root, tipo) / n).is_file())
        if ya:
            return root, [p.name for p in _fotos(root, tipo)].index(ya), None
    if _importado_marker(root, tipo).exists():
        raise FotoFuenteError("Ya se importó un PDF para esta fuente; elimínalo antes de tomar fotos.")
    if categoria is not None and categoria not in CATEGORIAS_ESPEC:
        raise FotoFuenteError(f"Categoría ESPEC desconocida '{categoria}'.")
    if motivo is not None:
        motivo = _CHIPS_RENOMBRADOS.get(motivo, motivo)
        if tipo != "OBS" or motivo not in OBSERVACIONES_CHIPS:
            raise FotoFuenteError("Motivo de evidencia desconocido.")
    if caja is not None and (tipo != "ALLI" or not _CAJA_ID_OK.match(caja)):
        raise FotoFuenteError("Solo las fotos de Producto van a una caja.")
    fotos = _fotos(root, tipo)
    if len(fotos) >= _MAX_FOTOS:
        raise FotoFuenteError(f"Máximo {_MAX_FOTOS} fotos por fuente.")
    n = int(fotos[-1].stem) + 1 if fotos else 1
    nombre = f"{n:03d}.jpg"
    destino = _originales(root, tipo) / nombre
    os.replace(tmp, destino)  # misma carpeta: instantáneo
    st = destino.stat()  # bajo el candado: es ESTE archivo, nadie lo movió todavía
    _marcar_pdf_pendiente(root, modelo, tipo)
    if tipo == "ESPEC" and categoria:
        clasif = _leer_clasificacion(root)
        clasif["fotos"][nombre] = categoria
        _guardar_clasificacion(root, clasif)
    if motivo:
        motivos = {**_leer_motivos_obs(root), nombre: motivo}
        _reemplazar(_motivos_obs_path(root), json.dumps(motivos, ensure_ascii=False).encode("utf-8"))
    if caja:
        _vincular_foto_a_caja(root, caja, str(st.st_mtime_ns))
    # Posición de ESTA foto, recontada después de escribirla -- en modo
    # packing varios dispositivos suben al mismo modelo sin candado, así que
    # `estado(...)[tipo].fotos - 1` calculado más tarde por el cliente podría
    # apuntar a una foto que subió OTRO dispositivo mientras tanto. Este
    # índice es el que corresponde a `nombre`, no un conteo aparte.
    if foto_id:
        _recordar_id(root, f"{tipo}:{foto_id}", nombre)
    return root, [p.name for p in _fotos(root, tipo)].index(nombre), (destino, st)


@_con_candado
def eliminar(
    settings: Settings, modo: str, modelo: str, tipo: str, indice: int, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """`indice` base 0 en el orden en que se tomaron."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    modelo = _validar_modelo(modelo)
    fotos = _fotos(root, tipo)
    if not 0 <= indice < len(fotos):
        raise FotoFuenteError("Foto inexistente.")
    nombre = fotos[indice].name
    fotos[indice].unlink()
    _corregida_path(root, tipo, nombre).unlink(missing_ok=True)
    _marcar_pdf_pendiente(root, modelo, tipo)
    if tipo == "ESPEC":
        clasif = _leer_clasificacion(root)
        clasif["fotos"].pop(nombre, None)
        _guardar_clasificacion(root, clasif)
    if tipo == "OBS":
        _quitar_motivo_obs(root, nombre)
    return _estado_capturas(root)


def _intercambiar_archivo(a: Path, b: Path) -> None:
    """A→tmp, B→A, tmp→B -- nunca A→B directo (si b ya existiera, se
    perdería). Tolera que CUALQUIERA de los dos no exista (una foto puede no
    tener `corregida` mientras la otra sí): solo mueve lo que hay, nunca
    crea un archivo de la nada ni falla porque falte uno."""
    if not a.is_file() and not b.is_file():
        return
    tmp = a.with_name(a.name + ".swap")
    a_existia = a.is_file()
    if a_existia:
        os.replace(a, tmp)
    try:
        if b.is_file():
            os.replace(b, a)
    except OSError:
        # B abierto en otro equipo (WinError 32): A vuelve a su lugar, si no quedaba
        # escondida como ".swap" y la foto desaparecía de la grilla.
        if a_existia:
            os.replace(tmp, a)
        raise
    if a_existia:
        os.replace(tmp, b)


@_con_candado
def mover_foto(
    settings: Settings, modo: str, modelo: str, tipo: str, indice: int, hacia: str, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """Fase 3: reordena dos fotos ADYACENTES intercambiando sus nombres de
    archivo (el orden lo define el nombre, ver `_fotos`) -- en
    `originales/`, en `corregidas/` (si alguna de las dos tiene) y en las
    claves de `clasificacion.json`, todo bajo el mismo `_LOCK` que el resto
    de las mutaciones. `hacia`: "arriba" (con la anterior) o "abajo" (con la
    siguiente). La primera foto de ALLI es la que otras partes de la app
    tratan como "producto completo" -- moverla es justamente cómo se
    corrige eso desde la interfaz."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    modelo = _validar_modelo(modelo)
    if hacia not in ("arriba", "abajo"):
        raise FotoFuenteError(f"Dirección desconocida '{hacia}'.")
    fotos = _fotos(root, tipo)
    otro = indice - 1 if hacia == "arriba" else indice + 1
    if not (0 <= indice < len(fotos)) or not (0 <= otro < len(fotos)):
        raise FotoFuenteError("No se puede mover esa foto en esa dirección.")

    a, b = fotos[indice], fotos[otro]
    _intercambiar_archivo(a, b)
    _intercambiar_archivo(_corregida_path(root, tipo, a.name), _corregida_path(root, tipo, b.name))
    if tipo == "ESPEC":
        clasif = _leer_clasificacion(root)
        valor_a, valor_b = clasif["fotos"].pop(a.name, None), clasif["fotos"].pop(b.name, None)
        if valor_b is not None:
            clasif["fotos"][a.name] = valor_b
        if valor_a is not None:
            clasif["fotos"][b.name] = valor_a
        _guardar_clasificacion(root, clasif)
    if tipo == "OBS":
        motivos = _leer_motivos_obs(root)
        valor_a, valor_b = motivos.pop(a.name, None), motivos.pop(b.name, None)
        motivos.update({k: v for k, v in ((a.name, valor_b), (b.name, valor_a)) if v is not None})
        _reemplazar(_motivos_obs_path(root), json.dumps(motivos, ensure_ascii=False).encode("utf-8"))
    _marcar_pdf_pendiente(root, modelo, tipo)
    return _estado_capturas(root)


@_con_candado
def establecer_categoria_espec(
    settings: Settings, modo: str, modelo: str, indice: int, categoria: Optional[str], *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """Fase 4: la categoría ESPEC se pone/cambia DESPUÉS de subir la foto
    (antes solo se podía elegir en el momento de `agregar`) -- `categoria`
    vacío/None borra la categoría de esa foto, nunca inventa una."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    fotos = _fotos(root, "ESPEC")
    if not 0 <= indice < len(fotos):
        raise FotoFuenteError("Foto inexistente.")
    if categoria and categoria not in CATEGORIAS_ESPEC:
        raise FotoFuenteError(f"Categoría ESPEC desconocida '{categoria}'.")
    clasif = _leer_clasificacion(root)
    if categoria:
        clasif["fotos"][fotos[indice].name] = categoria
    else:
        clasif["fotos"].pop(fotos[indice].name, None)
    _guardar_clasificacion(root, clasif)
    return _estado_capturas(root)


@_con_candado
def mover_a_grupo(
    settings: Settings, modo: str, modelo: str, tipo_origen: str, indice: int, tipo_destino: str, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """Fase 4: reclasifica una foto YA SUBIDA de un grupo a otro -- la mueve
    de archivo (y su `corregida`, si tiene) y rearma los 2 PDF (origen y
    destino). Si sale de ESPEC, borra su entrada de `clasificacion.json`; si
    entra a ESPEC, queda SIN categoría (nunca se inventa una -- se pone
    después con `establecer_categoria_espec`). Rechaza el destino si ya tiene
    un PDF importado (no hay fotos individuales ahí para mezclar)."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    modelo = _validar_modelo(modelo)
    if tipo_origen == tipo_destino:
        raise FotoFuenteError("El destino tiene que ser un grupo distinto del origen.")
    if _importado_marker(root, tipo_destino).exists():
        raise FotoFuenteError("El destino tiene un PDF importado; no se puede mover una foto ahí.")
    fotos_origen = _fotos(root, tipo_origen)
    if not 0 <= indice < len(fotos_origen):
        raise FotoFuenteError("Foto inexistente.")
    fotos_destino = _fotos(root, tipo_destino)
    if len(fotos_destino) >= _MAX_FOTOS:
        raise FotoFuenteError(f"Máximo {_MAX_FOTOS} fotos por fuente.")

    origen = fotos_origen[indice]
    n = int(fotos_destino[-1].stem) + 1 if fotos_destino else 1
    nombre_destino = f"{n:03d}.jpg"
    destino = _originales(root, tipo_destino) / nombre_destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    os.replace(origen, destino)

    corregida_origen = _corregida_path(root, tipo_origen, origen.name)
    if corregida_origen.is_file():
        corregida_destino = _corregida_path(root, tipo_destino, nombre_destino)
        corregida_destino.parent.mkdir(parents=True, exist_ok=True)
        os.replace(corregida_origen, corregida_destino)

    if tipo_origen == "ESPEC":
        clasif = _leer_clasificacion(root)
        clasif["fotos"].pop(origen.name, None)
        _guardar_clasificacion(root, clasif)
    if tipo_origen == "OBS":
        _quitar_motivo_obs(root, origen.name)

    _marcar_pdf_pendiente(root, modelo, tipo_origen)
    _marcar_pdf_pendiente(root, modelo, tipo_destino)
    return _estado_capturas(root)


def guardar_corregida(
    settings: Settings, modo: str, modelo: str, tipo: str, indice: int, datos: bytes, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """Ver `_guardar_corregida_normalizada`; recomprimir y leer el estado, fuera del candado (ver `agregar`)."""
    jpg = _normalizar(datos)
    root, ruta, st = _guardar_corregida_normalizada(
        settings, modo, modelo, tipo, indice, jpg, prefijo=prefijo, numero=numero, device_id=device_id,
    )
    _precalentar_en_segundo_plano(settings, ruta, st, jpg)
    return _estado_capturas(root)


@_con_candado
def _guardar_corregida_normalizada(
    settings: Settings, modo: str, modelo: str, tipo: str, indice: int, jpg: bytes, *,
    prefijo: Optional[str], numero: Optional[int], device_id: Optional[str],
) -> tuple[Path, Path, os.stat_result]:
    """Fase 2 (escáner en vivo): versión con corrección de perspectiva/
    contraste de una foto YA subida con `agregar` (mismo `indice` que
    devolvió esa llamada, `indice_agregado`). Nunca reemplaza el original en
    `originales/` -- se guarda aparte (`_corregida_path`) y `_rearmar_pdf`/
    `obtener_miniatura` la prefieren via `_ruta_mostrar`."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    modelo = _validar_modelo(modelo)
    fotos = _fotos(root, tipo)
    if not 0 <= indice < len(fotos):
        raise FotoFuenteError("Foto inexistente.")
    destino = _corregida_path(root, tipo, fotos[indice].name)
    _reemplazar(destino, jpg)
    _marcar_pdf_pendiente(root, modelo, tipo)
    return root, destino, destino.stat()


@_con_candado
def importar_manual_pdf(
    settings: Settings, modo: str, modelo: str, datos: bytes, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """Alternativa a fotografiar página por página: un PDF ya armado va
    directo como `<MODELO>_MAN.pdf`. No se mezcla con fotos -- si ya hay
    fotos cargadas, hay que borrarlas primero (y viceversa, ver `agregar`)."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    modelo = _validar_modelo(modelo)
    if not datos[:5] == b"%PDF-":
        raise FotoFuenteError("El archivo no es un PDF válido.")
    if _fotos(root, "MAN"):
        raise FotoFuenteError("Ya hay fotos de manual cargadas; elimínalas antes de importar un PDF.")
    _reemplazar(_pdf_destino(root, modelo, "MAN"), datos)
    _importado_marker(root, "MAN").touch()
    return _estado_capturas(root)


# --- Videos: Producto (VIDEO/NNN.ext) y Evidencia (OBS/videos/NNN.ext) ------

MAX_VIDEO_BYTES = 2 * 1024 * 1024 * 1024  # video sin tope de tiempo: ~1 h a 2,5 Mbps cabe
_MAX_VIDEOS = 10
_VIDEO_TIPOS = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
_RE_VIDEO = re.compile(r"^[0-9]{3}\.")  # NNN.ext, como el glob "[0-9][0-9][0-9].*" de antes
#: Grupo de video -> carpeta de la captura. "OBS" (2026-11-07): video de evidencia de la observación.
GRUPOS_VIDEO = {"VIDEO": ("VIDEO",), "OBS": ("OBS", "videos")}


def _carpeta_videos(root: Path, grupo: str = "VIDEO") -> Path:
    if grupo not in GRUPOS_VIDEO:
        raise FotoFuenteError(f"Grupo de video desconocido '{grupo}'.")
    return root.joinpath(*GRUPOS_VIDEO[grupo])


def _videos_entradas(root: Path, grupo: str = "VIDEO") -> list[os.DirEntry]:
    return sorted(
        (e for n, e in _listar(_carpeta_videos(root, grupo)).items()
         if _RE_VIDEO.match(n) and Path(n).suffix in _VIDEO_TIPOS and e.is_file()),
        key=lambda e: Path(e.path),
    )


def _videos(root: Path, grupo: str = "VIDEO") -> list[Path]:
    return [Path(e.path) for e in _videos_entradas(root, grupo)]


def _estado_videos(root: Path, grupo: str) -> dict:
    """Cuántos hay y la versión de cada uno (para la URL `immutable`, igual que las fotos)."""
    entradas = _videos_entradas(root, grupo)
    return {"videos": len(entradas), "versiones": [_version_entrada(e) for e in entradas]}


def _extension_video(cabecera: bytes) -> Optional[str]:
    """Por los primeros bytes, nunca por el Content-Type que manda el cliente."""
    if cabecera[:4] == b"\x1a\x45\xdf\xa3":
        return ".webm"
    if cabecera[4:8] == b"ftyp":
        return ".mov" if cabecera[8:12] == b"qt  " else ".mp4"
    return None


def _clave_id_video(grupo: str, foto_id: str) -> str:
    return f"VIDEO:{foto_id}" if grupo == "VIDEO" else f"VIDEO_{grupo}:{foto_id}"


async def agregar_video(
    settings: Settings, modo: str, modelo: str, trozos, *, grupo: str = "VIDEO",
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    foto_id: Optional[str] = None,
) -> dict:
    """Guarda el video tal cual llega (sin recodificar), por trozos -- nunca entero en memoria.
    `foto_id`: ver `agregar`. `grupo`: "VIDEO" (Producto) u "OBS" (evidencia).

    2026-11-07: llega primero al disco LOCAL (antes cada trozo se escribía en la carpeta de red
    mientras el celular subía, dentro del proceso que atiende a todos) y recién completo pasa a
    la red en un hilo; el candado solo cubre el último paso (ponerle número), que es instantáneo.
    La copia local queda para reproducirlo sin volver a leer la red (`_video_local`)."""
    _carpeta_videos(Path("."), grupo)  # grupo inválido: error antes de recibir nada
    foto_id = _foto_id_valido(foto_id)
    clave_id = _clave_id_video(grupo, foto_id) if foto_id else None

    def preparar() -> tuple[Path, Path, bool]:
        root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
        carpeta = _carpeta_videos(root, grupo)
        ya = bool(clave_id and _id_ya_subido(root, clave_id, lambda n: (carpeta / n).is_file()))
        return root, carpeta, ya

    root, carpeta, ya = await asyncio.to_thread(preparar)
    if ya:
        return await asyncio.to_thread(_estado_capturas, root)  # ya llegó: se descarta lo que sube el reintento
    subidas = settings.DATA_DIR / "subidas_video"
    subidas.mkdir(parents=True, exist_ok=True)
    tmp_local = subidas / f"{os.urandom(8).hex()}.tmp"
    try:
        total = 0
        with tmp_local.open("wb") as f:  # disco local: microsegundos por trozo
            async for trozo in trozos:
                total += len(trozo)
                if total > MAX_VIDEO_BYTES:
                    raise FotoFuenteError(f"Video demasiado grande (máximo {MAX_VIDEO_BYTES // 2**20} MB).")
                f.write(trozo)
        with tmp_local.open("rb") as f:
            ext = _extension_video(f.read(12))
        if ext is None:
            raise FotoFuenteError("El archivo no es un video MP4, MOV o WebM.")

        def lleno() -> None:
            if len(_videos(root, grupo)) >= _MAX_VIDEOS:
                raise FotoFuenteError(f"Máximo {_MAX_VIDEOS} videos por modelo.")

        @_con_candado
        def numerar(tmp_red: Path) -> Path:
            lleno()  # otra vez, ya con el candado: alguien pudo subir otro mientras se copiaba
            videos = _videos(root, grupo)
            destino = carpeta / f"{(int(videos[-1].stem) + 1 if videos else 1):03d}{ext}"
            os.replace(tmp_red, destino)  # misma carpeta de red: instantáneo
            if clave_id:
                _recordar_id(root, clave_id, destino.name)
            return destino

        def a_la_red() -> dict:
            lleno()
            carpeta.mkdir(parents=True, exist_ok=True)
            tmp_red = carpeta / f".subiendo-{os.urandom(8).hex()}.tmp"
            try:
                shutil.copyfile(tmp_local, tmp_red)  # lo lento, fuera del candado
                destino = numerar(tmp_red)
            finally:
                tmp_red.unlink(missing_ok=True)
            try:  # el archivo local queda como copia para reproducirlo; nunca impide guardar
                archivo = _archivo_video_local(settings, destino, destino.stat())
                archivo.parent.mkdir(parents=True, exist_ok=True)
                os.replace(tmp_local, archivo)
            except OSError:
                pass
            return _estado_capturas(root)

        return await asyncio.to_thread(a_la_red)
    finally:
        tmp_local.unlink(missing_ok=True)


@_con_candado
def eliminar_video(
    settings: Settings, modo: str, modelo: str, indice: int, *, grupo: str = "VIDEO",
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    videos = _videos(root, grupo)
    if not 0 <= indice < len(videos):
        raise FotoFuenteError("Video inexistente.")
    videos[indice].unlink()
    return _estado_capturas(root)


@_con_candado
def mover_video(
    settings: Settings, modo: str, modelo: str, indice: int, grupo: str, destino: str, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """Pasa un video ya subido entre Producto y Evidencia (2026-11-07): mismo archivo, solo
    cambia de carpeta y toma el siguiente número del destino."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id)
    if grupo == destino:
        raise FotoFuenteError("El destino tiene que ser un grupo distinto del origen.")
    origen = _videos(root, grupo)
    if not 0 <= indice < len(origen):
        raise FotoFuenteError("Video inexistente.")
    hacia = _videos(root, destino)
    if len(hacia) >= _MAX_VIDEOS:
        raise FotoFuenteError(f"Máximo {_MAX_VIDEOS} videos por modelo.")
    carpeta = _carpeta_videos(root, destino)
    carpeta.mkdir(parents=True, exist_ok=True)
    os.replace(origen[indice], carpeta / f"{(int(hacia[-1].stem) + 1 if hacia else 1):03d}{origen[indice].suffix}")
    return _estado_capturas(root)


def ruta_video(
    settings: Settings, modo: str, modelo: str, indice: int, *, grupo: str = "VIDEO", v: Optional[str] = None,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> tuple[Path, str]:
    """Ruta y tipo MIME del video `indice` -- la ruta solo la usa la respuesta de archivo, nunca
    se muestra. Del disco local si ya está copiado (`_video_local`). `v`: mismo contrato que las
    fotos -- si no es la versión actual, 409 y nunca el archivo nuevo bajo la URL vieja."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    entradas = _videos_entradas(root, grupo)
    if not 0 <= indice < len(entradas):
        raise FotoFuenteNoEncontradaError("Video inexistente.")
    e = entradas[indice]
    if v is not None and v != _version_entrada(e):
        raise FotoFuenteVersionDesactualizadaError("El video cambió; vuelve a cargar la lista.")
    ruta = Path(e.path)
    return _video_local(settings, ruta, e.stat()), _VIDEO_TIPOS[ruta.suffix]


def _archivo_video_local(settings: Settings, ruta: Path, st: os.stat_result) -> Path:
    # ponytail: sin limpieza (videos de ~5 MB de mediana, medido 2026-11-07); borrar la carpeta si algún día pesa.
    clave = f"{ruta}|{st.st_mtime_ns}|{st.st_size}"
    return _archivo_en_cache(settings.DATA_DIR / "cache_videos", clave).with_suffix(ruta.suffix)


_COPIANDO_VIDEO: set[str] = set()


def _video_local(settings: Settings, ruta: Path, st: os.stat_result) -> Path:
    """La copia en disco local si ya existe (la red hasta los archivos da ~10 MB/s); si no, esta
    vez se sirve de la red y se copia en segundo plano para la próxima."""
    archivo = _archivo_video_local(settings, ruta, st)
    if archivo.is_file():
        return archivo
    with _RED_LOCK:
        if archivo.name in _COPIANDO_VIDEO:
            return ruta
        _COPIANDO_VIDEO.add(archivo.name)

    def copiar() -> None:
        tmp = archivo.with_name(f"{archivo.name}.{threading.get_ident()}.tmp")
        try:
            archivo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ruta, tmp)
            os.replace(tmp, archivo)
        except OSError:
            tmp.unlink(missing_ok=True)
        finally:
            with _RED_LOCK:
                _COPIANDO_VIDEO.discard(archivo.name)

    threading.Thread(target=copiar, daemon=True, name="video-local").start()
    return ruta


def _version_entrada(e: os.DirEntry) -> Optional[str]:
    """`_version_foto` desde un `_listar` (misma fecha que `Path.stat`, sin otra consulta a la red)."""
    try:
        return str(e.stat().st_mtime_ns)
    except OSError:
        return None


def _estado_red(root: Path) -> dict:
    """`_estado_capturas` sin esperar a la red (ver `_red`)."""
    return _red(_clave_red("estado", root), lambda: _estado_capturas(root))


def _estado_capturas(root: Path) -> dict:
    desde = time.monotonic()
    out: dict = {"VIDEO": _estado_videos(root, "VIDEO"), "VIDEO_OBS": _estado_videos(root, "OBS")}
    espec: list[os.DirEntry] = []
    for tipo in TIPOS_FOTO:
        # Una consulta por carpeta, nunca una por foto (ver `_listar`).
        carpeta = _listar(_carpeta_tipo(root, tipo))
        originales = _listar(_originales(root, tipo)) if "originales" in carpeta else {}
        corregidas = _listar(_corregida_path(root, tipo, "x").parent) if "corregidas" in carpeta else {}
        fotos_tipo = _jpgs(originales)
        if tipo == "ESPEC":
            espec = fotos_tipo
        out[tipo] = {
            "fotos": len(fotos_tipo),
            "importado": _importado_marker(root, tipo).name in carpeta,
            # Fase 6: versión (mtime_ns) de la foto que se MUESTRA en cada
            # índice -- la corregida si existe, si no la original (mismo
            # criterio que `_ruta_mostrar`, que ya usan el PDF y la
            # miniatura). Alineada por índice con `_fotos`, igual que
            # `categorias` de ESPEC más abajo -- cuando llega una corregida
            # o se reordena, la versión de ESE índice cambia sola, aunque el
            # nombre del archivo no.
            "versiones": [
                _version_entrada(c if (c := corregidas.get(e.name)) is not None and c.is_file() else e)
                for e in fotos_tipo
            ],
        }
    clasif = _leer_clasificacion(root)
    out["ESPEC"]["clasificacion"] = clasif
    # Fase 4: categoría por foto YA SUBIDA, alineada por índice (mismo orden
    # que `_fotos`) -- la categoría se pone/cambia DESPUÉS de subir, nunca al
    # momento de la toma, así que el cliente necesita saber cuál tiene cada
    # miniatura para mostrar el selector con el valor actual.
    out["ESPEC"]["categorias"] = [clasif["fotos"].get(e.name) for e in espec]
    # Fase 5: observaciones de calidad al recibir -- de toda la captura, no
    # solo de ESPEC (a diferencia de `clasificacion`, que sí es específica de
    # esas fotos).
    out["observaciones"] = _leer_observaciones(root)
    out["medidas"] = _leer_medidas(root)
    _red_guardar(_clave_red("estado", root), desde, dict(out))  # copia: quien llama le agrega claves
    return out


def estado(
    settings: Settings, modelo: str, *, modo: str,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> dict:
    """A diferencia de `agregar`/`eliminar`/etc (que devuelven
    `_estado_capturas` sin tocar BD_PRODUCTOS), esta es la única que agrega
    `existe_en_bd` -- el aviso "ya existe en BD" es cosa de la pantalla de
    ver, no de cada subida (evita releer el Excel en cada foto)."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    modelo = _validar_modelo(modelo)
    out = _estado_capturas(root)
    out["existe_en_bd"] = product_service.get_by_modelo(settings, _modelo_zk(modelo)) is not None
    return out


_MINIATURA_LADO = 240
#: Tarjeta de catálogo (Fase 3, Tanda B): más grande que la miniatura de la
#: bandeja/lo-ya-subido, pero SIEMPRE una reducción -- nunca el original de
#: 2000px ni el jpg de portal completo.
_MINIATURA_CATALOGO_LADO = 400
#: Vista grande (Fase 5, ImagePreview de la tarjeta de comparación): sigue
#: siendo una reducción, nunca el original crudo -- solo más grande que la
#: miniatura de la grilla.
_MINIATURA_GRANDE_LADO = 1600


def _miniatura_desde(ruta: Path, lado: int, cache_dir: Optional[Path] = None) -> bytes:
    """Fase 2 de rendimiento (docs/RENDIMIENTO_FASE2.md): las miniaturas
    chicas (grilla y catálogo, hasta 400 px) se guardan en memoria por
    (archivo, fecha de modificación, tamaño, lado) -- abrir un packing pide
    decenas de golpe y cada dispositivo del equipo vuelve a pedir las mismas.
    Un archivo que cambia (corregida, reemplazo) cambia su firma, así que
    nunca se sirve una miniatura vieja.

    `cache_dir` (2026-10-16, informes lentos): además se guardan en ese disco
    LOCAL -- las fotos viven en la carpeta de red (~70 ms cada una, medido) y la
    memoria se pierde en cada reinicio; un packing tiene cientos."""
    if lado > _MINIATURA_CATALOGO_LADO:
        return _generar_miniatura(ruta, lado)
    st = ruta.stat()
    return _miniatura_en_memoria(str(ruta), st.st_mtime_ns, st.st_size, lado, cache_dir)


@functools.lru_cache(maxsize=2048)  # ~2048 x 15-40 KB: decenas de MB como mucho (un packing grande entero)
def _miniatura_en_memoria(ruta: str, _mtime_ns: int, _tamano: int, lado: int, cache_dir: Optional[Path] = None) -> bytes:
    if cache_dir is None:
        return _generar_miniatura(Path(ruta), lado)
    archivo = _archivo_en_cache(cache_dir, f"{ruta}|{_mtime_ns}|{_tamano}|{lado}")
    try:
        return archivo.read_bytes()
    except OSError:
        pass
    datos = _generar_miniatura(Path(ruta), lado)
    # ponytail: sin limpieza, ~16 KB por foto (unos 10 MB por packing); borrar la carpeta si algún día pesa.
    try:
        _escribir_en_cache(archivo, datos)
    except OSError:
        pass  # la caché nunca impide servir la miniatura
    return datos


def _archivo_en_cache(carpeta: Path, clave: str) -> Path:
    import hashlib

    h = hashlib.sha1(clave.encode("utf-8")).hexdigest()
    return carpeta / h[:2] / f"{h}.jpg"


def _escribir_en_cache(archivo: Path, datos: bytes) -> None:
    archivo.parent.mkdir(parents=True, exist_ok=True)
    tmp = archivo.with_name(f"{archivo.stem}.{threading.get_ident()}.tmp")
    tmp.write_bytes(datos)
    os.replace(tmp, archivo)


def _cache_miniaturas(settings: Settings) -> Path:
    return settings.DATA_DIR / "cache_miniaturas"


def copia_local(settings: Settings, ruta: Path) -> Path:
    """La foto de la carpeta de red, copiada tal cual al disco LOCAL por (ruta,
    fecha, tamaño): la red hasta las fotos da ~10 MB/s (medido 2026-10-16) y el
    PDF de un packing grande lleva 200 MB de fotos. `precalentar_miniaturas` la
    deja lista al abrir el packing; si no está, se copia ahora. Ante cualquier
    error devuelve la original: la copia nunca impide armar el informe."""
    try:
        archivo = _archivo_copia_local(settings, ruta, ruta.stat())
        if not archivo.is_file():
            # ponytail: sin limpieza, ~200 MB por packing grande; borrar la carpeta si algún día pesa.
            _escribir_en_cache(archivo, ruta.read_bytes())
        return archivo
    except OSError:
        return ruta


def _archivo_copia_local(settings: Settings, ruta: Path, st: os.stat_result) -> Path:
    return _archivo_en_cache(settings.DATA_DIR / "cache_fotos", f"{ruta}|{st.st_mtime_ns}|{st.st_size}")


_PRECALENTADO: dict[str, float] = {}
_PRECALENTAR_CADA_S = 60
_PRECALENTAR_LOCK = threading.Lock()


def precalentar_miniaturas(settings: Settings, prefijo: str, numero: int) -> None:
    """Al abrir un packing, prepara en segundo plano las miniaturas de todas sus
    fotos (las de la vista previa del informe), así ese informe abre al instante.
    Una sola pasada a la vez por packing y como mucho una por minuto: solo lee."""
    import time

    packing = _packing_carpeta_id(prefijo, numero)
    with _PRECALENTAR_LOCK:
        if time.monotonic() - _PRECALENTADO.get(packing, -_PRECALENTAR_CADA_S) < _PRECALENTAR_CADA_S:
            return
        _PRECALENTADO[packing] = time.monotonic()
    base, cache = settings.BIGDATA_DIR / "PACKING" / packing, _cache_miniaturas(settings)

    def trabajo() -> None:
        from app.services import informe_marketing_service as marketing

        try:
            modelos = sorted(p for p in base.iterdir() if p.is_dir())
        except OSError:
            return
        for root in modelos:
            for tipo in TIPOS_FOTO:
                for ruta in _rutas_mostrar(root, tipo):
                    try:
                        # También lo que el informe lee de cada foto (2026-10-16): su tamaño
                        # y una copia local, así el PDF no espera a la carpeta de red.
                        copia_local(settings, ruta)
                        marketing._tamano(ruta)
                        _miniatura_desde(ruta, _MINIATURA_CATALOGO_LADO, cache)
                    except Exception:  # noqa: BLE001 -- una foto rota no corta la pasada
                        pass

    threading.Thread(target=trabajo, name=f"miniaturas-{packing}", daemon=True).start()


def _precalentar_en_segundo_plano(settings: Settings, ruta: Path, st: os.stat_result, jpg: bytes) -> None:
    """Una foto recién guardada (2026-10-19): sus miniaturas y su copia local quedan
    listas apenas llega, así quien la abra después -- en otro celular o en la PC, en el
    visor o el informe -- no espera a la carpeta de red. Sale de los bytes que ya están en
    memoria con la identidad (`st`) tomada al escribirla: nunca vuelve a abrir el archivo
    de la red, así no choca con un borrar/mover que llegue justo después (WinError 32)."""
    def trabajo() -> None:
        cache = _cache_miniaturas(settings)
        try:
            for lado in (_MINIATURA_LADO, _MINIATURA_CATALOGO_LADO):
                clave = f"{ruta}|{st.st_mtime_ns}|{st.st_size}|{lado}"
                _escribir_en_cache(_archivo_en_cache(cache, clave), _generar_miniatura(jpg, lado))
            _escribir_en_cache(_archivo_copia_local(settings, ruta, st), jpg)
        except Exception:  # noqa: BLE001 -- es solo un adelanto: si falla, se arma al pedirla
            pass

    threading.Thread(target=trabajo, name="miniatura-nueva", daemon=True).start()


def _generar_miniatura(fuente: "Path | bytes", lado: int) -> bytes:
    """`fuente`: el archivo, o sus bytes ya en memoria (foto recién subida)."""
    # `with`: el archivo se suelta al terminar. Abierto hasta que lo juntara el recolector,
    # un borrar/mover en Windows fallaba con WinError 32.
    with Image.open(io.BytesIO(fuente) if isinstance(fuente, bytes) else fuente) as original:
        return _reducir(original, lado)


def _reducir(img: Image.Image, lado: int) -> bytes:
    if img.format == "JPEG":
        # `thumbnail()` sobre la foto TODAVÍA SIN CARGAR deja que el
        # decodificador JPEG la lea ya reducida (draft 1/2, 1/4, 1/8) en vez de
        # descomprimirla entera para tirar casi todo; Pillow conserva la misma
        # geometría y tamaño final. Antes `_a_rgb` la cargaba completa primero y
        # anulaba ese atajo. JPEG no tiene transparencia: `_a_rgb` después da
        # el mismo resultado. reducing_gap=1.5: medido, diferencia media de
        # 0,1/255 contra la receta anterior y ~35 % más rápido que el 2.0 por
        # defecto (1.0 ya se nota: 7,7/255).
        img.thumbnail((lado, lado), reducing_gap=1.5)
        img = _a_rgb(img)
    else:
        # PNG/paleta: primero componer sobre blanco (ver `_a_rgb`), luego reducir.
        img = _a_rgb(img)
        img.thumbnail((lado, lado))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=80)
    return out.getvalue()


def obtener_miniatura(
    settings: Settings, modo: str, modelo: str, tipo: str, indice: int, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    v: Optional[str] = None, grande: bool = False,
) -> bytes:
    """`indice` en el mismo orden que `agregar`/`eliminar` (sorted por
    nombre). Nunca expone la ruta del servidor: solo pasa por
    `_resolver_captura` (mismo `_validar_modelo`/candado que todo lo demás)
    + el mismo chequeo de rango que `eliminar`.

    Fase 6: `v` (opcional) es el mismo contrato de `obtener_foto_referencia`/
    `obtener_foto_llegada` -- si no coincide con la versión ACTUAL de la
    foto que se muestra en `indice`, 409. Cubre el caso que motivó
    `no-store` en primer lugar: `indice` es una POSICIÓN, no un id estable
    (borrar/mover una foto corre el resto) -- con `v`, una URL vieja
    apuntando a un índice que ahora es OTRA foto nunca se sirve como si
    fuera la misma."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    fotos = _fotos(root, tipo)
    if not 0 <= indice < len(fotos):
        raise FotoFuenteError("Foto inexistente.")
    ruta = _ruta_mostrar(root, tipo, fotos[indice])
    if v is not None and _version_foto(ruta) != v:
        raise FotoFuenteVersionDesactualizadaError(
            "Esta foto cambió (se reordenó, se corrigió o se borró otra antes) -- pedí la versión nueva."
        )
    return _miniatura_desde(ruta, _MINIATURA_CATALOGO_LADO if grande else _MINIATURA_LADO, _cache_miniaturas(settings))


_TIPOS_IMAGEN = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _ruta_original(ruta: Optional[Path], v: Optional[str]) -> tuple[Path, str]:
    """(archivo, tipo MIME) de una foto SIN reducir, para verla a tamaño
    original desde la web (2026-10-05). La ruta la resuelve siempre el
    servicio, nunca el cliente, y solo sale por la respuesta de archivo --
    jamás se muestra. Mismo contrato `v` que las miniaturas: si la foto cambió
    desde que se armó el enlace, 409 en vez de servir otra bajo una URL vieja."""
    if ruta is None or not ruta.is_file():
        raise FotoFuenteNoEncontradaError("Sin foto disponible.")
    tipo = _TIPOS_IMAGEN.get(ruta.suffix.lower())
    if tipo is None:
        raise FotoFuenteNoEncontradaError("Sin foto disponible.")
    if v is not None and _version_foto(ruta) != v:
        raise FotoFuenteVersionDesactualizadaError(
            "La foto cambió desde que se generó este enlace -- pedí la versión nueva."
        )
    return ruta, tipo


def ruta_foto_original(
    settings: Settings, modo: str, modelo: str, tipo: str, indice: int, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
    v: Optional[str] = None,
) -> tuple[Path, str]:
    """La foto `indice` de `tipo` tal como está guardada (la corregida si el
    escáner la generó, igual que la miniatura y el PDF): hasta `_MAX_LADO` px por
    lado, nunca una reducción."""
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    fotos = _fotos(root, tipo)
    if not 0 <= indice < len(fotos):
        raise FotoFuenteNoEncontradaError("Foto inexistente.")
    return _ruta_original(_ruta_mostrar(root, tipo, fotos[indice]), v)


#: Grupo -> nombre de su pestaña (etiqueta de cada foto en el PDF exportado).
_NOMBRE_GRUPO = {"ALLI": "Producto", "MAN": "Manual", "ESPEC": "Especificaciones", "OBS": "Evidencia"}
#: Fotos por hoja -> columnas (y filas) de la grilla.
_GRILLA_PDF = {1: 1, 4: 2, 9: 3}


def exportar_pdf(
    settings: Settings, modo: str, modelo: str, tipos: list[str], por_hoja: int, *,
    prefijo: Optional[str] = None, numero: Optional[int] = None, device_id: Optional[str] = None,
) -> tuple[bytes, str]:
    """PDF (A4) con las fotos guardadas de `tipos`, en el orden de la pantalla,
    `por_hoja` por hoja y cada una con su etiqueta («Producto 3»). Solo lee: no
    cambia fotos ni el PDF de cada grupo."""
    # Perezoso: informe_calidad_service importa este módulo.
    from PIL import ImageDraw

    from app.services.informe_calidad_service import ALTO, ANCHO, _cargar, _fuente

    tipos = list(dict.fromkeys(t.strip().upper() for t in tipos if t.strip()))
    if por_hoja not in _GRILLA_PDF or not tipos or any(t not in _NOMBRE_GRUPO for t in tipos):
        raise FotoFuenteError("Opciones de PDF no válidas.")
    root = _resolver_captura(settings, modo, modelo, prefijo=prefijo, numero=numero, device_id=device_id, crear=False)
    fotos = [(f"{_NOMBRE_GRUPO[t]} {i}", _ruta_mostrar(root, t, f))
             for t in tipos for i, f in enumerate(_fotos(root, t), 1)]
    if not fotos:
        raise FotoFuenteNoEncontradaError("No hay fotos para exportar en lo elegido.")
    # ponytail: todas las hojas en memoria (~6,5 MB cada una), como los informes; si un
    # PDF de cientos de fotos pesara, armarlo por partes y unirlo con pypdf.
    cols, margen, cabecera, etiqueta, sep = _GRILLA_PDF[por_hoja], 60, 70, 40, 20
    ancho = (ANCHO - 2 * margen - (cols - 1) * sep) // cols
    alto = (ALTO - 2 * margen - cabecera - cols * etiqueta - (cols - 1) * sep) // cols
    hojas_total = -(-len(fotos) // por_hoja)
    hojas = []
    for n in range(hojas_total):
        hoja = Image.new("RGB", (ANCHO, ALTO), "white")
        d = ImageDraw.Draw(hoja)
        d.text((margen, margen), f"{modelo} · hoja {n + 1} de {hojas_total}", font=_fuente(32, True), fill=(33, 37, 41))
        for i, (nombre, ruta) in enumerate(fotos[n * por_hoja:(n + 1) * por_hoja]):
            fila, col = divmod(i, cols)
            x, y = margen + col * (ancho + sep), margen + cabecera + fila * (alto + etiqueta + sep)
            img = _cargar(ruta, (ancho, alto))
            if img is not None:
                hoja.paste(img, (x + (ancho - img.width) // 2, y + (alto - img.height) // 2))
            d.text((x, y + alto + 6), nombre if img is not None else f"{nombre} (no se pudo leer)",
                   font=_fuente(26), fill=(107, 114, 128))
        hojas.append(hoja)
    buf = io.BytesIO()
    hojas[0].save(buf, "PDF", save_all=True, append_images=hojas[1:], resolution=150, quality=88)
    return buf.getvalue(), re.sub(r"[^A-Za-z0-9._-]+", "_", f"{modelo}_fotos") + ".pdf"


def ruta_llegada_original(
    settings: Settings, prefijo: str, numero: int, modelo: str, *, v: Optional[str] = None, i: int = 0,
) -> tuple[Path, str]:
    return _ruta_original(_foto_en(fotos_llegada(settings, prefijo, numero, modelo), i), v)


def _foto_en(rutas: list[Path], i: int) -> Optional[Path]:
    return rutas[i] if 0 <= i < len(rutas) else None


def ruta_referencia_original(
    settings: Settings, modelo: str, *, v: Optional[str] = None, i: int = 0,
) -> tuple[Path, str]:
    return _ruta_original(_foto_en(fotos_referencia(settings, modelo), i), v)


def foto_referencia(settings: Settings, modelo: str) -> Optional[Path]:
    """Imagen "Referencia" (antigua) de la tarjeta de comparación de calidad.

    Fase 7 (2026-09-23), reemplaza la Fase 5: ANTES era la imagen de portal
    de `construir_fuentes`/Copilot (`BASURA_UI`); ahora es la foto real del
    repositorio SAFARI/AUTOPARTES por SKU -- mismo resolver que ya usa la
    ficha técnica (`image_service.resolve_image`, prioridad
    safari/autopartes según línea de negocio). `construir_fuentes`/Copilot
    NO cambian: siguen usando `BASURA_UI` tal cual, esto es solo la imagen
    que ve el equipo de calidad en esta pantalla.

    SKU y línea de negocio salen de la MISMA fila de ZK_ORDENAMIENTO.xlsx
    (TOTAL_ZK) que ya usa `catalogo_packing` -- primera fila si hay varias,
    nunca una coincidencia ambigua. Sin fila, sin SKU o sin imagen en
    SAFARI/AUTOPARTES: `None` (nunca vuelve a BASURA_UI, nunca bloquea el
    catálogo entero -- el llamador muestra "sin foto" para esa tarjeta).

    Prioridad (2026-11-26, invierte la de 2026-10-01): primero SAFARI/AUTOPARTES
    (lo que muestra nuestra página, para que el equipo vea las diferencias con lo
    que llegó); si no hay, la `<MODELO>_ALLI/<MODELO>_A.*` que dejó el scrapeo
    (TOTAL/JADEVER) en `BASURA_UI`, misma búsqueda exacta que usa Copilot
    (`togroup_pipeline_service._encontrar_imagen`: siempre la "A")."""
    modelo = _validar_modelo(modelo)
    return _foto_referencia_safari(settings, modelo) or _foto_referencia_scrapeo(settings, modelo)


def fotos_referencia(settings: Settings, modelo: str) -> list[Path]:
    """TODAS las fotos de "Referencia" de un modelo (pasarela de la tarjeta, 2026-10-12).

    La primera es siempre la de `foto_referencia` (SAFARI/AUTOPARTES, o la
    `MODELO_A` del scrapeo si no hay), así el índice 0 es lo que muestra la
    tarjeta; detrás van las imágenes de `BASURA_UI/<MODELO>_ALLI/`, por nombre."""
    modelo = _validar_modelo(modelo)
    principal = foto_referencia(settings, modelo)
    rutas = [principal] if principal is not None else []
    for extra in _fotos_carpeta_scrapeo(settings, modelo):
        if principal is None or extra != principal:
            rutas.append(extra)
    return rutas


def _fotos_carpeta_scrapeo(settings: Settings, modelo: str) -> list[Path]:
    from app.services import togroup_pipeline_service as pipeline

    pipeline_dir = pipeline._pipeline_dir_override(settings) or settings.TOGROUP_PIPELINE_DIR
    if not pipeline_dir:
        return []
    base = Path(pipeline_dir) / "BASURA_UI"
    try:
        carpeta = pipeline._carpeta_modelo_segura(base, modelo, "_ALLI")
        if carpeta is None or not carpeta.is_dir():
            return []
        return sorted(
            p for p in carpeta.iterdir()
            if p.is_file() and p.suffix.lower() in pipeline.EXTENSIONES_IMAGEN_FUENTES
            and pipeline._ruta_segura_dentro_de(base, p)
        )
    except OSError:
        return []  # share caído: "sin foto", nunca rompe el catálogo


def _foto_referencia_safari(settings: Settings, modelo: str) -> Optional[Path]:
    from app.services import image_service, zk_consulta_service
    from app.utils.normalization import normalize_modelo

    cache = zk_consulta_service.get_consulta_cache(settings)
    filas = cache.filas_por_codigo_total_zk.get(normalize_modelo(_modelo_zk(modelo)).normalized, [])
    if not filas:
        return None
    sku_val = filas[0].valores.get("SKU")
    if sku_val is None:
        return None
    if isinstance(sku_val, float) and sku_val.is_integer():
        sku_val = int(sku_val)
    l_negocio = filas[0].valores.get("MAQUINARIA")
    try:
        resultado = image_service.resolve_image(settings, str(sku_val).strip(), l_negocio)
    except Exception:
        return None
    return resultado.path


def _foto_referencia_scrapeo(settings: Settings, modelo: str) -> Optional[Path]:
    from app.services import togroup_pipeline_service as pipeline

    pipeline_dir = pipeline._pipeline_dir_override(settings) or settings.TOGROUP_PIPELINE_DIR
    if not pipeline_dir:
        return None
    try:
        return pipeline._encontrar_imagen(Path(pipeline_dir) / "BASURA_UI", modelo)[0]
    except OSError:
        return None  # share caído: "sin foto", nunca rompe el catálogo


def foto_llegada(settings: Settings, prefijo: str, numero: int, modelo: str) -> Optional[Path]:
    """Imagen "Llegó" (nueva) de la tarjeta de comparación de calidad (Fase
    5): la PRIMERA foto de Producto (ALLI, `originales/` -- nunca el PDF
    unido) de la captura de ESTE packing puntual
    (`PACKING/<prefijo-numero>/<modelo>`) -- nunca `ultima_captura` (que
    podría ser una captura independiente posterior, de otro contexto: lo que
    "llegó" en este packing es siempre ESTA carpeta, no la más reciente en
    cualquier lado)."""
    modelo = _validar_modelo(modelo)
    root = settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero) / modelo
    fotos_alli = _fotos(root, "ALLI")
    if not fotos_alli:
        return None
    return _ruta_mostrar(root, "ALLI", fotos_alli[0])


def fotos_llegada(settings: Settings, prefijo: str, numero: int, modelo: str) -> list[Path]:
    """TODAS las fotos de Producto (ALLI) de la captura de ESTE packing, en el
    mismo orden que la captura (la primera es la de `foto_llegada`)."""
    modelo = _validar_modelo(modelo)
    root = settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero) / modelo
    return [_ruta_mostrar(root, "ALLI", p) for p in _fotos(root, "ALLI")]


def _version_foto(ruta: Optional[Path]) -> Optional[str]:
    """Fase 6: versión para la URL immutable de una foto de catálogo --
    `mtime_ns` del archivo FUENTE que se resolvió (`foto_referencia`/
    `foto_llegada`), no un contador propio: cambia solo cuando el archivo
    realmente cambia (nueva captura, portal actualizado), nunca con solo
    leerlo. `None` si no hay archivo."""
    if ruta is None:
        return None
    try:
        return str(ruta.stat().st_mtime_ns)
    except OSError:
        return None


def _obtener_foto(ruta: Optional[Path], *, grande: bool, v: Optional[str] = None) -> bytes:
    if ruta is None:
        raise FotoFuenteNoEncontradaError("Sin foto disponible.")
    if v is not None and _version_foto(ruta) != v:
        # El cliente tiene una URL vieja (`?v=` desactualizado) -- nunca se
        # sirve el contenido NUEVO bajo esa URL vieja marcada `immutable`.
        raise FotoFuenteVersionDesactualizadaError(
            "La foto cambió desde que se generó este enlace -- pedí la versión nueva."
        )
    return _miniatura_desde(ruta, _MINIATURA_GRANDE_LADO if grande else _MINIATURA_CATALOGO_LADO)


def obtener_foto_referencia(
    settings: Settings, modelo: str, *, grande: bool = False, v: Optional[str] = None, i: int = 0,
) -> bytes:
    return _obtener_foto(_foto_en(fotos_referencia(settings, modelo), i), grande=grande, v=v)


def obtener_foto_llegada(
    settings: Settings, prefijo: str, numero: int, modelo: str, *, grande: bool = False, v: Optional[str] = None,
    i: int = 0,
) -> bytes:
    return _obtener_foto(_foto_en(fotos_llegada(settings, prefijo, numero, modelo), i), grande=grande, v=v)


def obtener_pdf_fuente(settings: Settings, prefijo: str, numero: int, modelo: str, tipo: str) -> tuple[bytes, str]:
    """Descarga del PDF de UN grupo (MAN/ESPEC/ALLI) de la captura de ESTE
    packing (`PACKING/<prefijo-numero>/<modelo>`, igual que `foto_llegada` --
    nunca `ultima_captura`) para el botón "Descargar" del visor en ventana
    propia. Devuelve `(contenido, nombre_de_descarga)`; el nombre sale de
    modelo+tipo ya validados, nunca de una ruta del servidor.

    No crea nada desde un GET: sin marcador `.captura.json` es 404 (a
    diferencia de `_resolver_captura`, que sí crea la carpeta). Si el PDF
    está "pendiente" (`_marcar_pdf_pendiente` lo borra en cada mutación) se
    arma acá con `_asegurar_pdf`, el mismo camino perezoso del lector de
    TOGroup: es un archivo derivado de las fotos ya guardadas, ninguna foto
    ni clasificación cambia."""
    modelo = _validar_modelo(modelo)
    tipo = tipo.strip().upper()
    if tipo not in TIPOS:
        raise FotoFuenteError("Tipo desconocido.")
    root = settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero) / modelo
    if not _marcador_path(root).is_file():
        raise FotoFuenteNoEncontradaError("Este modelo no tiene fotos capturadas en este packing.")
    ruta = _asegurar_pdf(root, modelo, tipo)
    if ruta is None:
        raise FotoFuenteNoEncontradaError(f"Este modelo no tiene fotos de {tipo} para armar el PDF.")
    # Defensa en profundidad además de `_validar_modelo`/`_packing_carpeta_id`
    # (regex + sin ".."): un enlace simbólico/junction dentro de BIGDATA_DIR
    # nunca puede sacar la lectura de esa carpeta.
    if settings.BIGDATA_DIR.resolve() not in ruta.resolve().parents:
        raise FotoFuenteNoEncontradaError("PDF no disponible.")
    try:
        contenido = ruta.read_bytes()
    except OSError:
        # Otra mutación lo borró entre `_asegurar_pdf` y la lectura -- el
        # cliente reintenta y se rearma; nunca se filtra la ruta.
        raise FotoFuenteNoEncontradaError("El PDF cambió mientras se descargaba -- reintentá.") from None
    return contenido, re.sub(r"[^A-Za-z0-9._-]+", "_", f"{modelo}_{tipo}") + ".pdf"


def _estado_color(conteos: dict) -> str:
    """Color de la tarjeta de comparación de calidad, calculado SIEMPRE sobre
    la captura de ESTE packing (nunca `ultima_captura`, mismo motivo que
    `foto_llegada`). ROJO: nada capturado. VERDE: hay foto de Producto (ALLI)
    -- desde 2026-10-01 alcanza sola (pedido de calidad: en una actualización
    solo con foto de producto no se exige placa/etiqueta). Todo lo demás
    (solo MAN/ESPEC, sin producto): ÁMBAR (parcial)."""
    man, espec, alli = conteos["MAN"], conteos["ESPEC"], conteos["ALLI"]
    if man["fotos"] == 0 and espec["fotos"] == 0 and alli["fotos"] == 0 and not man["importado"]:
        return "rojo"
    if alli["fotos"] >= 1:
        return "verde"
    return "ambar"


def catalogo_packing(settings: Settings, prefijo: str, numero: int, *, solo_new: bool = True) -> list[dict]:
    """Tarjetas para la vista de catálogo de un packing: modelo, SKU,
    descripción y el número de fila en ZK_ORDENAMIENTO.xlsx (TOTAL_ZK) -- el
    orden de la grilla es ESE, no el orden del packing (pedido explícito del
    usuario). Un modelo sin fila en ZK queda al final, marcado
    (`excel_row=None`). `tiene_referencia`/`tiene_llegada` evitan que el
    cliente pida una imagen que no existe.

    Fase 6: `solo_new=False` ("Todos") también incluye modelos que no están
    marcados NEW hoy -- cada tarjeta lleva su propio `es_new` (la columna
    NEW se vuelve opcional en ese modo, ver
    `resolver_modelos_packing_con_new`)."""
    modelos_con_new = listar_modelos_packing_con_new(settings, prefijo, numero, solo_new=solo_new)
    ctx = _contexto_packing(settings, prefijo, numero)
    # Todos los modelos a la vez (2026-10-19): cada uno son decenas de consultas a la carpeta
    # de red, uno detrás del otro el catálogo tardaba ~2,7 s (mediana medida).
    tarjetas = list(_hilos().map(lambda m: _tarjeta_catalogo(settings, prefijo, numero, m[0], m[1], ctx), modelos_con_new))
    tarjetas.sort(key=lambda t: (t["excel_row"] is None, t["excel_row"] or 0))
    return tarjetas


def _contexto_packing(settings: Settings, prefijo: str, numero: int) -> dict:
    """Lo que las tarjetas de un packing comparten: ZK, medidas ya tomadas e importaciones."""
    from app.services import zk_consulta_service

    packing_id = _packing_carpeta_id(prefijo, numero)
    try:  # Excel de importaciones: si no se puede leer, el catálogo sale igual
        from app.services import descarga_contenedores_service

        importacion = descarga_contenedores_service.por_modelo(settings, packing_id)
    except (DomainError, OSError, KeyError, ValueError):
        importacion = {}
    return {
        "cache": zk_consulta_service.get_consulta_cache(settings), "packing_id": packing_id,
        "previas": medidas_por_modelo(settings), "importacion": importacion,
    }


def _tarjeta_catalogo(
    settings: Settings, prefijo: str, numero: int, modelo: str, es_new: bool, ctx: dict, *,
    conteos_de_este_packing: bool = False,
) -> dict:
    """La tarjeta de un modelo en un packing (catálogo y visor). `conteos_de_este_packing`
    (historial, 2026-11-07): MAN/ESPEC/ALLI/VID de ESTE packing, no de la última captura."""
    from app.utils.normalization import normalize_modelo

    cache, packing_id = ctx["cache"], ctx["packing_id"]
    previas, importacion = ctx["previas"], ctx["importacion"]
    filas = cache.filas_por_codigo_total_zk.get(normalize_modelo(_modelo_zk(modelo)).normalized, [])
    fila = filas[0] if filas else None
    sku = fila.valores.get("SKU") if fila else None
    descripcion = fila.valores.get("NOMBRE") if fila else None
    # Fase 4: contadores MAN/ESPEC/ALLI por tarjeta -- reusa
    # `_estado_capturas` (fuente única del conteo, la misma que ve
    # `CapturaPanel`) sobre la ÚLTIMA captura (packing o independiente,
    # comportamiento sin cambios desde Fase 4). Sin ninguna captura, los
    # 3 quedan en 0.
    captura = None if conteos_de_este_packing else _red(
        f"ultima:{settings.BIGDATA_DIR}|{modelo}", lambda: ultima_captura(settings, modelo))
    # Fase 5: color + observaciones de la mesa de revisión de calidad --
    # a propósito sobre la captura de ESTE packing puntual, no la última
    # captura de arriba (ver docstring de `foto_llegada`/`_estado_color`).
    # `_estado_capturas` tolera una carpeta que todavía no existe (conteo
    # en 0, sin observaciones) -- no hace falta chequear existencia antes.
    root_packing = settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero) / modelo
    conteos_packing = _estado_red(root_packing)
    # Casi siempre la última captura ES la de este packing: no se lee dos veces.
    conteos = (conteos_packing if captura["root"] == root_packing else _estado_red(captura["root"])) if captura else None
    if conteos_de_este_packing:
        conteos = conteos_packing
    # Fase 6: una sola resolución de cada ruta -- `tiene_*` Y la versión
    # de la URL immutable (`referencia_v`/`llegada_v`) salen de la MISMA
    # ruta ya resuelta, nunca de dos llamadas separadas a
    # `foto_referencia`/`foto_llegada` (cada una recorre BASURA_UI/disco).
    rutas_referencia = _red(
        f"referencia:{settings.TOGROUP_PIPELINE_DIR}|{settings.PRODUCT_IMAGES_SAFARI_DIR}|{modelo}",
        lambda: fotos_referencia(settings, modelo),
    )
    ruta_referencia = rutas_referencia[0] if rutas_referencia else None
    # "Llegó" = las fotos de Producto de ESTE packing (`fotos_llegada`), que ya están
    # en `conteos_packing` con la misma versión: no se vuelve a preguntar a la red.
    llegada_vs = conteos_packing["ALLI"]["versiones"]
    return {
        "modelo": modelo,
        "sku": str(sku).strip() if sku is not None else None,
        "descripcion": str(descripcion).strip() if descripcion is not None else None,
        "excel_row": fila.excel_row if fila else None,
        "tiene_referencia": ruta_referencia is not None,
        "tiene_llegada": bool(llegada_vs),
        "referencia_v": _version_foto(ruta_referencia),
        "llegada_v": llegada_vs[0] if llegada_vs else None,
        # Pasarela (2026-10-12): la versión de CADA foto, en orden (el índice 0 repite `*_v`).
        "referencia_vs": [_version_foto(r) for r in rutas_referencia],
        "llegada_vs": list(llegada_vs),
        "estado": _estado_color(conteos_packing),
        # Fotos de fuentes de ESTE packing: el visor no deja revisar con menos de MIN_FOTOS_VEREDICTO.
        "fotos_packing": sum(conteos_packing[tipo]["fotos"] for tipo in TIPOS),
        "observaciones": conteos_packing["observaciones"],
        # 2026-11-28: la evidencia de la observación a la vista en la tarjeta (ya está leída, sin ir a la red).
        "evidencia": {"versiones": list(conteos_packing["OBS"]["versiones"]),
                      "videos": conteos_packing["VIDEO_OBS"]["videos"]},
        "medidas": conteos_packing["medidas"],
        # 2026-11-03: lo que dice importaciones (GNRL) y la medida ya tomada en otro packing.
        "importacion": importacion.get(_clave_modelo(modelo)),
        "medidas_previas": None if conteos_packing["medidas"].get("registrado_por")
        or (p := previas.get(_clave_modelo(modelo))) is None or p["origen"] == packing_id else
        {k: p[k] for k in ("peso_kg", "medidas", "origen", "registrado_por")},
        "es_new": es_new,
        # El visor los oculta salvo "Incluir repuestos" (ver `es_repuesto`).
        "es_repuesto": _es_repuesto_zk(cache, modelo),
        "man": conteos["MAN"]["fotos"] if conteos else 0,
        "espec": conteos["ESPEC"]["fotos"] if conteos else 0,
        "alli": conteos["ALLI"]["fotos"] if conteos else 0,
        "video": conteos["VIDEO"]["videos"] if conteos else 0,
    }


# --- Historial de llegadas (2026-11-07) -------------------------------------
# "¿Cómo llegó este modelo?": por modelo, SKU o descripción, cada packing en que se fotografió
# con la misma tarjeta del visor (Referencia / Llegó / veredicto) y su detalle. Solo lee.

_MAX_MODELOS_HISTORIAL = 30
_RE_PACKING_ID = re.compile(r"^P(.+)-(\d+)$")


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").upper()


def _indice_capturas_packing(settings: Settings) -> dict[str, list[Path]]:
    """Modelo (en mayúsculas) -> sus carpetas en cada packing. Un listado por packing, de lo
    último leído (`_red`)."""
    base = settings.BIGDATA_DIR / "PACKING"
    indice: dict[str, list[Path]] = {}
    for pk in _red(_clave_red("carpetas", base), lambda: _carpetas_packing(base)):
        for carpeta in _red(_clave_red("carpetas", pk), lambda pk=pk: _carpetas_packing(pk)):
            indice.setdefault(carpeta.name.upper(), []).append(carpeta)
    return indice


def _modelos_que_coinciden(settings: Settings, q: str, con_capturas: set[str]) -> list[str]:
    """Código exacto (modelo o SKU, mismo criterio que Independiente) o, si no, todas las palabras
    en el modelo, el SKU o la descripción de TOTAL_ZK. Solo modelos con fotos en algún packing."""
    from app.services import zk_consulta_service

    exacto = resolver_codigos_independiente(settings, [q])[0]["modelo"]
    if exacto and exacto.upper() in con_capturas:
        return [exacto]
    palabras = _sin_tildes(q).split()
    encontrados: dict[str, None] = {}
    for filas in zk_consulta_service.get_consulta_cache(settings).filas_por_codigo_total_zk.values():
        for fila in filas:
            codigo = str(fila.valores.get("CODIGO") or "").strip().replace("/", _BARRA)
            texto = _sin_tildes(" ".join(str(fila.valores.get(k) or "") for k in ("CODIGO", "SKU", "NOMBRE")))
            if codigo and codigo.upper() in con_capturas and all(p in texto for p in palabras):
                encontrados[codigo] = None
    # Modelos fotografiados que no están en ZK: por su nombre de carpeta.
    for nombre in con_capturas:
        if all(p in _sin_tildes(nombre) for p in palabras) and nombre not in {m.upper() for m in encontrados}:
            encontrados[nombre] = None
    return list(encontrados)


def historial_llegadas(settings: Settings, q: str) -> dict:
    q = (q or "").strip()
    if len(q) < 2:
        raise FotoFuenteError("Escribe al menos 2 letras o números.")
    indice = _indice_capturas_packing(settings)
    modelos = _modelos_que_coinciden(settings, q, set(indice))
    recortado = len(modelos) > _MAX_MODELOS_HISTORIAL
    capturas = []
    for modelo in modelos[:_MAX_MODELOS_HISTORIAL]:
        for root in indice.get(modelo.upper(), []):
            m = _RE_PACKING_ID.match(root.parent.name)
            marcador = _marcador_path(root)
            if m is None or _solo_marcador(root):
                continue
            try:
                creada_at = json.loads(marcador.read_text(encoding="utf-8")).get("creada_at")
            except (OSError, ValueError):
                creada_at = None
            capturas.append((root.name, m[1], int(m[2]), creada_at))

    def resultado(c: tuple[str, str, int, Optional[str]]) -> dict:
        modelo, prefijo, numero, creada_at = c
        t = _tarjeta_catalogo(settings, prefijo, numero, modelo, False, contextos[(prefijo, numero)],
                              conteos_de_este_packing=True)
        estado = _estado_red(settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero) / modelo)
        return {
            "packing_id": _packing_carpeta_id(prefijo, numero), "prefijo": prefijo, "numero": numero,
            "creada_at": creada_at, "tarjeta": t,
            "evidencia": {"fotos": (estado.get("OBS") or {}).get("fotos", 0),
                          "videos": (estado.get("VIDEO_OBS") or {}).get("videos", 0)},
        }

    contextos = {(c[1], c[2]): _contexto_packing(settings, c[1], c[2]) for c in capturas}  # uno por packing
    resultados = list(_hilos().map(resultado, capturas))
    # Lo más reciente primero, agrupado por modelo en el orden en que se encontró.
    orden = {m.upper(): i for i, m in enumerate(modelos)}
    resultados.sort(key=lambda r: r["creada_at"] or "", reverse=True)
    resultados.sort(key=lambda r: orden.get(r["tarjeta"]["modelo"].upper(), len(orden)))
    return {"q": q, "resultados": resultados, "modelos": len(modelos), "recortado": recortado}


def modelos_para_informe(
    settings: Settings, prefijo: str, numero: int, *, solo_new: bool, repuestos: Repuestos = False,
) -> list[dict]:
    """Lo que los informes usan de `catalogo_packing` (modelo, SKU, descripción,
    NEW y observaciones), en el mismo orden -- sin repuestos salvo `repuestos`
    (`"solo"`: solo los repuestos)
    (ver `es_repuesto`) --, sin lo que el catálogo resuelve foto
    por foto en la carpeta de red (versiones, referencia, llegada, conteos): en un
    packing grande eran miles de consultas a la red por informe (2026-10-16)."""
    from app.services import zk_consulta_service
    from app.utils.normalization import normalize_modelo

    cache = zk_consulta_service.get_consulta_cache(settings)
    base = settings.BIGDATA_DIR / "PACKING" / _packing_carpeta_id(prefijo, numero)
    modelos = []
    for modelo, es_new in listar_modelos_packing_con_new(settings, prefijo, numero, solo_new=solo_new):
        es_rep = _es_repuesto_zk(cache, modelo)
        if (not repuestos and es_rep) or (repuestos == "solo" and not es_rep):
            continue
        filas = cache.filas_por_codigo_total_zk.get(normalize_modelo(_modelo_zk(modelo)).normalized, [])
        fila = filas[0] if filas else None
        sku = fila.valores.get("SKU") if fila else None
        descripcion = fila.valores.get("NOMBRE") if fila else None
        modelos.append({
            "modelo": modelo,
            "sku": str(sku).strip() if sku is not None else None,
            "descripcion": str(descripcion).strip() if descripcion is not None else None,
            "excel_row": fila.excel_row if fila else None,
            "es_new": es_new,
            "observaciones": _leer_observaciones(base / modelo),
        })
    modelos.sort(key=lambda t: (t["excel_row"] is None, t["excel_row"] or 0))
    return modelos


def estado_en_vivo(settings: Settings, prefijo: str, numero: int, usuario: str) -> dict:
    """Lo mínimo que cambia mientras el equipo trabaja, barato de leer cada pocos
    segundos: por modelo con captura en ESTE packing, cuántas fotos hay, el
    veredicto y quién lo dio, y quién más lo tiene abierto ahora. `firma` cambia
    cuando cambia cualquiera de esas cosas: el cliente solo vuelve a pedir el
    catálogo completo (fotos, SKU, ZK) cuando la firma cambió.

    Solo lee carpetas locales de ESTE packing (nada de ZK, BASURA_UI ni red)."""
    import hashlib

    from app.services import fotos_fuentes_presencia as presencia

    packing = _packing_carpeta_id(prefijo, numero)
    otros = {
        m: [u for u in usuarios if u != usuario] for m, usuarios in presencia.revisando(packing).items()
    }
    # 2026-11-07: todo sale de lo último leído de la red (`_red`): cada sondeo responde sin
    # esperarla; un cambio hecho por la app se ve al instante y uno copiado a mano al releer.
    base = settings.BIGDATA_DIR / "PACKING" / packing
    carpetas = _red(_clave_red("carpetas", base), lambda: _carpetas_packing(base))
    modelos = dict(_hilos().map(_vivo_modelo, carpetas))
    firma = hashlib.sha1(json.dumps(modelos, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    return {
        "firma": firma,
        "revisando": {m: u for m, u in otros.items() if u},
    }


@functools.lru_cache(maxsize=1)
def _hilos() -> ThreadPoolExecutor:
    """Hilos para leer muchas carpetas de la red a la vez: cada consulta espera a la red,
    no a la CPU, así que 8 a la vez tardan casi lo mismo que una."""
    return ThreadPoolExecutor(8, thread_name_prefix="fotos-red")


def _carpetas_packing(base: Path) -> list[Path]:
    try:
        return sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
    except OSError:
        return []


def _vivo_modelo(carpeta: Path) -> tuple[str, dict]:
    conteos = _estado_red(carpeta)
    obs = conteos["observaciones"]
    return carpeta.name, {
        "fotos": {t: conteos[t]["fotos"] for t in TIPOS},
        "versiones_alli": conteos["ALLI"]["versiones"],
        "veredicto": obs.get("veredicto"),
        "revisado_por": obs.get("revisado_por"),
        "revisado_at": obs.get("revisado_at"),
    }


# --- Consumido por togroup_pipeline_service.construir_fuentes ---------------

def resolver_fuentes_bigdata(settings: Settings, modelo: str) -> Optional[dict]:
    """La última captura BIGDATA (packing o independiente) de un modelo, con
    sus 3 PDF (los que existan). `None` si no hay ninguna captura -- el
    llamador sigue con BASURA_UI/portal, comportamiento actual sin cambios.

    Fase 6: único lector real de estos PDF (confirmado por `grep` en todo
    `backend/app` -- no hay ruta de descarga aparte) -- por eso es el único
    lugar que llama `_asegurar_pdf` (rearma el que esté pendiente, ver
    `_marcar_pdf_pendiente`)."""
    captura = ultima_captura(settings, modelo)
    if captura is None:
        return None
    modelo = _validar_modelo(modelo)
    root = captura["root"]
    archivos = {tipo: _asegurar_pdf(root, modelo, tipo) for tipo in TIPOS}
    if not any(archivos.values()):
        return None
    return {
        "archivos": archivos, "clasificacion": _leer_clasificacion(root), "captura": captura,
        # Fase 5: observaciones de calidad al recibir -- `construir_fuentes`
        # las guarda aparte de `especificaciones` (no conoce la versión del
        # prompt); las agrega o no `construir_prompt_determinista` según versión.
        "observaciones": _leer_observaciones(root),
    }


# --- Consumido por copilot_bridge_service (auto-respuesta de auditoría) ------

def _fotos_del_equipo(settings: Settings, modelo: str) -> tuple[Optional[Path], list[Path]]:
    captura = ultima_captura(settings, modelo)
    if captura is None:
        return None, []
    root = captura["root"]
    # OBS (evidencia de daños) no entra: no describe el producto.
    return root, [p for tipo in TIPOS for p in _rutas_mostrar(root, tipo)]


def hay_fotos_del_equipo(settings: Settings, modelo: str) -> bool:
    """¿La última captura del modelo (Control Packing UL o independiente) tiene alguna foto?"""
    return bool(_fotos_del_equipo(settings, modelo)[1])


#: Lado mayor de cada página -- placas y etiquetas siguen legibles y un modelo
#: con 40 fotos no decodifica 40 originales de 12 MP en memoria a la vez.
_LADO_MAX_PDF_EQUIPO = 2000


@_con_candado
def pdf_fotos_del_equipo(settings: Settings, modelo: str) -> Optional[Path]:
    """TODAS las fotos de la última captura (MAN, ESPEC, ALLI, en ese orden) en
    UN PDF `<MODELO>_FOTOS_EQUIPO.pdf` dentro de la captura. Se rearma en cada
    llamada (las fotos pudieron cambiar desde la anterior). `None` sin fotos."""
    modelo = _validar_modelo(modelo)
    root, fotos = _fotos_del_equipo(settings, modelo)
    if root is None or not fotos:
        return None
    imgs = []
    for p in fotos:
        img = _a_rgb(Image.open(p))
        img.thumbnail((_LADO_MAX_PDF_EQUIPO, _LADO_MAX_PDF_EQUIPO))
        imgs.append(img)
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=150)
    destino = root / f"{modelo}_FOTOS_EQUIPO.pdf"
    _reemplazar(destino, buf.getvalue())
    return destino
