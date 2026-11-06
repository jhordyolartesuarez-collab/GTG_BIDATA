"""Regresión 2026-11-06: los avisos de los módulos con getLogger(__name__) (recolector de
repuestos, pipeline TOGroup, almacén, mascota, chat de packing) y del candado de Copilot
no llegaban a backend.log -- solo el logger "bd_mejorada" tenía handlers."""
from __future__ import annotations

import logging
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.logging import configure_logging


def test_avisos_de_modulos_con_su_propio_logger_llegan_a_backend_log(tmp_path):
    base = configure_logging(tmp_path, "production")
    archivo = next(h.baseFilename for h in base.handlers if isinstance(h, RotatingFileHandler))
    marca = f"marca-{uuid.uuid4().hex}"

    logging.getLogger("app.services.repuestos_total_recolector").warning(marca)
    logging.getLogger("copilot_process_lock").warning(marca + "-candado")
    for handler in base.handlers:
        handler.flush()

    texto = Path(archivo).read_text(encoding="utf-8")
    assert marca in texto
    assert marca + "-candado" in texto
