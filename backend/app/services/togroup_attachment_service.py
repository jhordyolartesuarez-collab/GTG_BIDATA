"""Resolución segura y snapshot de adjuntos antes de tocar Selenium (fase
2B.1, corrección 4 + clarificación de seguridad sobre "mismo modelo").

Nunca acepta una ruta del cliente: siempre reconstruida en el servidor a
partir de `fuentes_json` (rutas ya relativas a una base que calculó
`togroup_pipeline_service.construir_fuentes`). Esa base sale de un conjunto
CERRADO (`origen`: `ORIGEN_BASURA_UI` | `ORIGEN_BIGDATA`, ver `_base_dir`) --
nunca una ruta que venga del item o del request. Cada archivo se valida por
TRIPLICADO antes de subirse: (1) al construir el snapshot -- pertenece a esa
base, extensión permitida, existe, coincide con el modelo del item; (2) justo
antes de `adjuntar_archivo` -- tamaño/mtime/hash no cambiaron desde el
snapshot (protección TOCTOU); si algo no pasa cualquiera de las dos, nunca se
sube y nunca se envía.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from app.core.config import Settings
from app.core.exceptions import TogroupCopilotAdjuntoInvalidoError
from app.services import history_db
from app.utils.normalization import normalize_modelo

EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".webp"}
EXTENSIONES_MANUAL = {".pdf"}

#: No tiene sentido calcular sha256 de un archivo absurdamente grande en
#: cada intento de envío -- por encima de esto, `sha256` queda en None (el
#: chequeo de tamaño/mtime igual protege contra TOCTOU).
_LIMITE_HASH_BYTES = 200 * 1024 * 1024

#: Conjunto CERRADO de bases permitidas -- nunca una ruta que venga del item
#: o del request (fase 1 de captura de fuentes por el equipo, ver
#: docs/CAPTURA_FUENTES_EQUIPO.md). Un `fuentes_json` guardado ANTES de este
#: cambio no tiene `origen`: cae en "BASURA_UI" (ver `resolver_adjunto_seguro`),
#: mismo comportamiento que tenía siempre -- no se rompe ningún item ya
#: encolado.
ORIGEN_BASURA_UI = "BASURA_UI"
ORIGEN_BIGDATA = "BIGDATA"


@dataclass(frozen=True)
class AdjuntoSeguro:
    ruta: Path
    nombre: str
    tamano_bytes: int
    mtime: float
    sha256: Optional[str]
    #: Ruta RELATIVA a `origen` (BASURA_UI o BIGDATA) -- nunca la absoluta
    #: del servidor (la interfaz muestra el snapshot; ver la regla de "no
    #: exponer rutas").
    ruta_relativa: str = ""
    #: "BASURA_UI" | "BIGDATA" -- qué base resolvió `ruta_relativa`.
    origen: str = ORIGEN_BASURA_UI
    #: "imagen" | "manual" -- qué papel cumple el archivo en el prompt.
    tipo: str = ""
    #: Regla EXACTA por la que se eligió este archivo y no otro
    #: (`MODELO_A.*` / `MODELO_UNIDO.pdf`) -- ver `togroup_pipeline_service`.
    regla_seleccion: str = ""


def _ruta_segura_dentro_de(base: Path, candidato: Path) -> bool:
    try:
        candidato.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def hash_archivo(ruta: Path) -> Optional[str]:
    try:
        if ruta.stat().st_size > _LIMITE_HASH_BYTES:
            return None
        h = hashlib.sha256()
        with ruta.open("rb") as f:
            for bloque in iter(lambda: f.read(1024 * 1024), b""):
                h.update(bloque)
        return h.hexdigest()
    except OSError:
        return None


def _pipeline_dir(settings: Settings) -> Optional[Path]:
    """Mismo override de TOGROUP_PIPELINE_DIR que resuelve
    `togroup_pipeline_service._pipeline_dir_override` (duplicado a
    propósito: ese módulo ya importa este, así que importarlo de vuelta
    sería un import circular) -- fila única en la base auxiliar, cae a
    `settings.TOGROUP_PIPELINE_DIR` si nadie guardó un override."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_togroup_pipeline_dir_override(conn)
    return Path(fila["ruta"]) if fila is not None else settings.TOGROUP_PIPELINE_DIR


def _base_dir(settings: Settings, origen: str) -> Path:
    if origen == ORIGEN_BIGDATA:
        return settings.BIGDATA_DIR
    if origen != ORIGEN_BASURA_UI:
        # Conjunto CERRADO: un origen que no sea ninguno de los dos se
        # rechaza -- nunca cae en BASURA_UI en silencio. El `None` de un item
        # viejo (sin `origen` en su `fuentes_json`) ya lo resuelve el
        # LLAMADOR con `or ORIGEN_BASURA_UI` antes de llegar acá.
        raise TogroupCopilotAdjuntoInvalidoError(f"Origen de adjunto desconocido: '{origen}'.")
    pipeline_dir = _pipeline_dir(settings)
    if not pipeline_dir:
        raise TogroupCopilotAdjuntoInvalidoError("TOGROUP_PIPELINE_DIR no está configurado.")
    return pipeline_dir / "BASURA_UI"


def resolver_adjunto_seguro(
    settings: Settings, *, modelo: str, ruta_relativa: str, extensiones_permitidas: set[str],
    tipo: str = "", regla_seleccion: str = "", origen: str = ORIGEN_BASURA_UI,
) -> AdjuntoSeguro:
    base = _base_dir(settings, origen)
    candidato = (base / ruta_relativa)
    if ".." in Path(ruta_relativa).parts or not _ruta_segura_dentro_de(base, candidato):
        raise TogroupCopilotAdjuntoInvalidoError(f"Ruta de adjunto fuera de {origen} (rechazado).")
    if candidato.suffix.lower() not in extensiones_permitidas:
        raise TogroupCopilotAdjuntoInvalidoError(f"Extensión de adjunto no permitida: '{candidato.suffix}'.")
    if not candidato.is_file():
        raise TogroupCopilotAdjuntoInvalidoError(f"El adjunto '{candidato.name}' ya no existe.")

    # Mismo modelo (clarificación de seguridad): el nombre del archivo debe
    # empezar por la clave normalizada del modelo del item -- nunca se
    # mezcla un adjunto de otro modelo aunque la ruta relativa sea válida.
    clave_modelo = normalize_modelo(modelo).normalized
    # Un Modelo con "/" se guarda en disco con "∕" (U+2215, PR #49): se deshace
    # antes de comparar, igual que casos_service (TB20078-SP-14/15, 2026-11-06).
    clave_archivo = normalize_modelo(candidato.stem.replace("∕", "/")).normalized
    if not clave_archivo.startswith(clave_modelo):
        raise TogroupCopilotAdjuntoInvalidoError(
            f"El adjunto '{candidato.name}' no corresponde al modelo '{modelo}' -- no se mezcla."
        )

    st = candidato.stat()
    return AdjuntoSeguro(
        ruta=candidato, nombre=candidato.name, tamano_bytes=st.st_size, mtime=st.st_mtime,
        sha256=hash_archivo(candidato), ruta_relativa=str(ruta_relativa), origen=origen,
        tipo=tipo, regla_seleccion=regla_seleccion,
    )


def construir_snapshot_adjuntos(
    modelo: str, adjuntos: list[AdjuntoSeguro], *,
    codigo_ingresado: str = "", prompt_version: Optional[str] = None,
    preparado_en: Optional[str] = None, manual_disponible: bool = False,
) -> dict[str, Any]:
    """Snapshot auditable de lo que se va a subir (fase 2B.2, TERCERA PARTE).
    Solo rutas RELATIVAS -- nunca la ruta absoluta del servidor. `estado_carga`
    arranca siempre en PENDIENTE: este snapshot se construye ANTES de tocar
    Selenium, y su función es servir de referencia contra la que
    `verificar_adjunto_sin_cambios` compara justo antes de cada subida.

    `manual_disponible=False` queda registrado explícitamente: la ausencia del
    manual es un HECHO del snapshot, no un archivo que falta por descuido --
    nunca se genera un PDF vacío ni se toma el de otro modelo."""
    return {
        "modelo": modelo,
        "codigo_ingresado": codigo_ingresado,
        "prompt_version": prompt_version,
        "preparado_en": preparado_en,
        "manual_disponible": manual_disponible,
        "archivos": [
            {
                "nombre": a.nombre, "ruta_relativa": a.ruta_relativa, "tipo": a.tipo,
                "extension": Path(a.nombre).suffix.lower().lstrip("."),
                "tamano_bytes": a.tamano_bytes, "mtime": a.mtime, "sha256": a.sha256,
                "regla_seleccion": a.regla_seleccion, "estado_carga": "PENDIENTE",
            }
            for a in adjuntos
        ],
    }


def verificar_adjunto_sin_cambios(adjunto: AdjuntoSeguro) -> bool:
    """Protección TOCTOU (clarificación de seguridad): vuelve a leer tamaño/
    mtime/hash JUSTO ANTES de subir y compara contra lo que dice el
    snapshot. Si algo cambió, el llamador debe detenerse
    (`ERROR_REQUIERE_REVISION`), nunca cargar el archivo."""
    try:
        st = adjunto.ruta.stat()
    except OSError:
        return False
    if st.st_size != adjunto.tamano_bytes or st.st_mtime != adjunto.mtime:
        return False
    if adjunto.sha256 is not None and hash_archivo(adjunto.ruta) != adjunto.sha256:
        return False
    return True
