"""Renovación anticipada de las cachés de Excel (Fase 2 de rendimiento,
docs/RENDIMIENTO_FASE2.md).

Problema medido: `excel_reader`, `vigente_service` y `zk_consulta_service`
recargan su archivo COMPLETO cuando vence el TTL (EXCEL_CACHE_TTL_SECONDS,
1800 s), aunque el archivo no haya cambiado. La recarga corre dentro del
pedido que la descubre y con el candado tomado: ese pedido -- y todos los que
llegan mientras tanto -- esperan la carga entera (~10 s el XLSM y ~14-15 s el
ZK reales, desde la carpeta de red). Cada 30 minutos alguien se queda
mirando la pantalla.

Solución: cuando una caché TODAVÍA VÁLIDA ya consumió el 75 % de su TTL, se
sigue devolviendo esa misma caché y se recarga en un hilo aparte. La nueva
reemplaza a la vieja antes de que la vieja venza. La garantía de frescura no
cambia en nada: jamás se devuelve una caché más vieja que el TTL (si nadie
consulta en esa ventana y el TTL vence, el siguiente pedido recarga en línea,
exactamente como antes), y un cambio de fecha o tamaño del archivo sigue
invalidando en el acto. Con TTL 0 (usado para forzar lectura fresca) no se
renueva nada en segundo plano.

Una sola renovación en curso por clave: si ya hay una, no se lanza otra.
Un error en segundo plano solo se registra y la clave descansa
`ESPERA_TRAS_FALLO` segundos antes de volver a intentar (nunca un reintento
por petición); la caché vigente sigue sirviendo y, si el problema persiste al
vencer el TTL, el pedido de ese momento lo verá como siempre.

Archivo productivo abierto el menor tiempo posible: la renovación en segundo
plano NO lee el XLSM/ZK en su lugar durante los ~10-15 s del análisis, sino
una COPIA local (`copia_local`) que tarda lo que tarda copiarlo. Motivo:
mientras un lector tiene abierto el XLSM, el `os.replace` de un guardado real
falla con WinError 5 (ver docs/FILE_LOCK_PRECHECK.md); con la copia, una
renovación expone ese archivo mucho menos que una recarga en línea de las de
siempre. Además el llamador puede pedir que se omita (`omitir_si`), p. ej.
mientras hay un guardado en curso.
"""
from __future__ import annotations

import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Optional

from app.core.logging import get_logger

#: Fracción del TTL a partir de la cual se renueva en segundo plano.
FRACCION_TTL = 0.75
#: Tras un fallo, segundos sin volver a intentar esa misma clave.
ESPERA_TRAS_FALLO = 60.0

_en_curso: set[str] = set()
_ultimo_fallo: dict[str, float] = {}
_lock = threading.Lock()


def conviene_renovar(cargado_en: float, ttl_segundos: int) -> bool:
    return ttl_segundos > 0 and (time.monotonic() - cargado_en) >= ttl_segundos * FRACCION_TTL


def renovar_en_segundo_plano(
    clave: str, recargar: Callable[[], object], *, omitir_si: Optional[Callable[[], bool]] = None,
) -> bool:
    """Lanza `recargar()` en un hilo daemon salvo que ya haya uno para
    `clave`, que esa clave haya fallado hace menos de `ESPERA_TRAS_FALLO`, o
    que `omitir_si()` diga que no es momento. Devuelve True si lanzó uno."""
    with _lock:
        if clave in _en_curso:
            return False
        fallo = _ultimo_fallo.get(clave)
        if fallo is not None and time.monotonic() - fallo < ESPERA_TRAS_FALLO:
            return False
        _en_curso.add(clave)
    try:
        if omitir_si is not None and omitir_si():
            with _lock:
                _en_curso.discard(clave)
            return False
    except Exception:  # noqa: BLE001 -- ante la duda, no renovar ahora
        with _lock:
            _en_curso.discard(clave)
        return False

    def _correr() -> None:
        try:
            recargar()
            with _lock:
                _ultimo_fallo.pop(clave, None)
        except Exception as exc:  # noqa: BLE001 -- ver docstring del módulo
            with _lock:
                _ultimo_fallo[clave] = time.monotonic()
            get_logger().warning("Renovación anticipada de caché %s falló: %s", clave.split(":", 1)[0], type(exc).__name__)
        finally:
            with _lock:
                _en_curso.discard(clave)

    threading.Thread(target=_correr, name=f"renovar-cache-{clave}", daemon=True).start()
    return True


def renovacion_en_curso(clave: str) -> bool:
    with _lock:
        return clave in _en_curso


class FuenteCambioDuranteLaCopia(RuntimeError):
    """El archivo cambió mientras se copiaba: la copia no corresponde a la
    firma (fecha, tamaño) tomada antes. La renovación se descarta; el
    siguiente pedido verá la firma nueva y recargará como siempre."""


@contextmanager
def copia_local(ruta: Path, firma: tuple[float, int], *, activa: bool = True) -> Iterator[Path]:
    """Con `activa`, copia `ruta` a una carpeta temporal LOCAL (nunca a
    TEMP_DIR, que vive en el recurso de red), comprueba que la firma no cambió
    durante la copia y entrega la copia; la borra al terminar. Sin `activa`,
    entrega `ruta` tal cual (la recarga en línea de siempre)."""
    if not activa:
        yield ruta
        return
    carpeta = Path(tempfile.mkdtemp(prefix="gtg_cache_"))
    try:
        copia = carpeta / ruta.name
        shutil.copyfile(ruta, copia)
        st = ruta.stat()
        if (st.st_mtime, st.st_size) != firma:
            raise FuenteCambioDuranteLaCopia("El archivo cambió mientras se copiaba.")
        yield copia
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
