"""Precheck productivo de solo lectura (fase de endurecimiento previo a
producción SMB, 2026-08-06, sección 6 del encargo). Nunca expone hashes
completos, contraseñas ni rutas UNC completas al exterior -- mismo criterio
ya aplicado en `models/status.py`."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

ReadinessLevel = Literal[
    "LISTO_PARA_SOLO_LECTURA",
    "LISTO_PARA_DRY_RUN",
    "LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO",
    "BLOQUEADO",
]

# Corrección 1 (revisión previa al primer despliegue, 2026-08-06): distingue
# de forma inequívoca a qué entorno pertenece el EXCEL_PATH realmente
# evaluado -- el nivel (`ReadinessLevel`) por sí solo no lo dice, y un
# LISTO_PARA_DRY_RUN calculado sobre el archivo LOCAL puede confundirse con
# uno calculado sobre el archivo productivo.
EnvironmentKind = Literal[
    "LOCAL_DESARROLLO",
    "PRODUCCION_SIN_ARCHIVO_INCORPORADO",
    "PRODUCCION_CON_ARCHIVO_INCORPORADO",
]


class ReadinessCheck(BaseModel):
    nombre: str
    ok: bool
    critico: bool  # si es False, un fallo aquí es solo advertencia -- no baja el nivel a BLOQUEADO
    detalle: str


class ProductionReadinessReport(BaseModel):
    entorno: EnvironmentKind
    nivel: ReadinessLevel
    checks: list[ReadinessCheck]
    resumen: str
    generado_en: str
