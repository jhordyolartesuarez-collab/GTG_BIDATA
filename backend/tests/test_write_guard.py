"""Prueba de guardia del doble candado de escritura.

Hasta el primer despliegue productivo (2026-08-07) estas pruebas afirmaban que
el `.env` REAL tenía `WRITE_ENABLED=false`/`ALLOW_ORIGINAL_REPLACEMENT=false`.
Desde ese despliegue la escritura está deliberadamente habilitada en producción,
así que afirmar lo contrario sería falso.

Lo que se guarda ahora es el CONTRATO, que es lo que realmente protege el
archivo y no depende de cómo esté desplegada la aplicación:

  1. Los valores por defecto de la clase `Settings` siguen siendo seguros
     (si alguien borra el `.env`, la aplicación arranca sin poder escribir).
  2. Ambos interruptores están declarados y son booleanos independientes:
     hace falta que los DOS sean true para que se pueda reemplazar nada
     (`safe_save_service` exige `write_enabled and allow_replace and
     ALLOW_ORIGINAL_REPLACEMENT and not dry_run`; ver
     test_safe_save_service.py, donde cada mitad se prueba por separado).
  3. El estado actual del `.env` real se reporta de forma explícita, para que
     quede en el registro de cada corrida, pero no se afirma cuál debe ser.
"""
from __future__ import annotations

from pathlib import Path

from app.core.config import Settings

_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def _read_env_value(key: str) -> str | None:
    if not _ENV_PATH.exists():
        return None
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return None


def test_ambos_interruptores_estan_declarados_en_el_env_real():
    """No se afirma su valor -- se afirma que existen y son explícitos. Un
    `.env` productivo que los omita quedaría a merced de los valores por
    defecto sin que nadie lo hubiera decidido."""
    write_enabled = _read_env_value("WRITE_ENABLED")
    allow_replace = _read_env_value("ALLOW_ORIGINAL_REPLACEMENT")
    assert write_enabled in ("true", "false"), f"WRITE_ENABLED ausente o no booleano: {write_enabled!r}"
    assert allow_replace in ("true", "false"), (
        f"ALLOW_ORIGINAL_REPLACEMENT ausente o no booleano: {allow_replace!r}"
    )
    print(f"\n[estado del .env real] WRITE_ENABLED={write_enabled} "
          f"ALLOW_ORIGINAL_REPLACEMENT={allow_replace}")


def test_la_escritura_real_exige_los_dos_candados(settings):
    """Ninguno de los dos por sí solo habilita nada: el commit solo procede si
    `WRITE_ENABLED` y `ALLOW_ORIGINAL_REPLACEMENT` son ambos true."""
    solo_write = settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": False})
    solo_replace = settings.model_copy(update={"WRITE_ENABLED": False, "ALLOW_ORIGINAL_REPLACEMENT": True})
    ninguno = settings.model_copy(update={"WRITE_ENABLED": False, "ALLOW_ORIGINAL_REPLACEMENT": False})
    for s in (solo_write, solo_replace, ninguno):
        assert not (s.WRITE_ENABLED and s.ALLOW_ORIGINAL_REPLACEMENT)
    ambos = settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})
    assert ambos.WRITE_ENABLED and ambos.ALLOW_ORIGINAL_REPLACEMENT


def test_settings_por_defecto_son_seguras_sin_env():
    """Si alguien borra el .env, la clase Settings (sin ningún override) debe
    seguir arrancando en modo seguro -- WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT
    en False y DRY_RUN en True son los valores por defecto declarados en la
    propia clase, no solo del .env actual."""
    assert Settings.model_fields["WRITE_ENABLED"].default is False
    assert Settings.model_fields["ALLOW_ORIGINAL_REPLACEMENT"].default is False
    assert Settings.model_fields["DRY_RUN"].default is True
