"""Logging a archivo (logs/backend.log) + consola. Solo stdlib, sin dependencias nuevas.

No se registran contraseñas, tokens, ni el contenido completo de los ~90 campos
de productos — solo resultados agregados (conteos, tiempos, códigos de error).
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LOGGER_NAME = "bd_mejorada"


def configure_logging(log_dir: Path, app_env: str) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        return logger  # ya configurado (evita handlers duplicados con --reload)

    logger.setLevel(logging.DEBUG if app_env == "development" else logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    file_handler = RotatingFileHandler(
        log_dir / "backend.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    logger.propagate = False
    # Los módulos con getLogger(__name__) ("app.services.x") y el candado de Copilot
    # usan otro nombre: sin esto sus avisos no llegaban a ningún archivo (2026-11-06).
    for nombre in ("app", "copilot_process_lock"):
        otro = logging.getLogger(nombre)
        otro.setLevel(logger.level)
        for handler in logger.handlers:
            otro.addHandler(handler)
        otro.propagate = False
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(_LOGGER_NAME)
