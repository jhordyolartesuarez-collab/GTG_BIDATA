"""Limitador de tasa en memoria (sección 18 del encargo: la URL de Funnel
es pública). Ventana fija por clave `nombre:identidad`, protegido por un
solo lock -- mismo patrón que la caché de excel_reader.py/vigente_service.py,
sin dependencia nueva (no hace falta slowapi/limits para un solo proceso).

No sustituye el bloqueo por intentos de login (auth_service, por usuario,
con lockout progresivo) -- este es volumétrico: protege contra abuso masivo
de un endpoint, por usuario autenticado si lo hay o por IP si no.

ponytail: dict en memoria de un solo proceso -- se reinicia con el backend y
no se comparte entre workers. Suficiente porque este backend corre como un
único proceso uvicorn (sección 38: sin VPS/multi-worker en esta fase). Si
algún día hay más de un worker, mover a un almacén compartido (Redis/SQLite).
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitExceededError

_lock = threading.Lock()
_buckets: dict[str, tuple[float, int]] = {}


def _identity(request: Request, settings: Settings) -> str:
    token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if token:
        from app.services import auth_service  # import diferido: evita ciclo con auth_service -> config

        try:
            user = auth_service.resolve_session(settings, token)
        except Exception:
            user = None
        if user:
            return f"user:{user['username']}"
    ip = request.client.host if request.client else "desconocido"
    return f"ip:{ip}"


def _check(key: str, limit: int, window_seconds: int) -> None:
    now = time.monotonic()
    with _lock:
        window_start, count = _buckets.get(key, (now, 0))
        if now - window_start >= window_seconds:
            window_start, count = now, 0
        count += 1
        _buckets[key] = (window_start, count)
        if count > limit:
            retry_after = max(1, int(window_seconds - (now - window_start)))
            raise RateLimitExceededError(
                f"Demasiadas solicitudes a este recurso. Intenta de nuevo en {retry_after} segundos.",
                retry_after_seconds=retry_after,
            )


def rate_limit(name: str, limit: int, window_seconds: int) -> Callable:
    """Dependencia FastAPI: `Depends(rate_limit("login", 20, 60))` permite
    20 solicitudes por minuto por identidad para el recurso "login"."""

    def _dependency(request: Request, settings: Settings = Depends(get_settings)) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        identity = _identity(request, settings)
        _check(f"{name}:{identity}", limit, window_seconds)

    return _dependency


def reset_all() -> None:
    """Solo para pruebas: limpia todos los contadores entre casos."""
    with _lock:
        _buckets.clear()
