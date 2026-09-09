"""Plan INMUTABLE de ACTUALIZAR DATA y su revalidacion de tres vias
(fase 2026-08-27).

El plan ES un preview, no un objeto nuevo
----------------------------------------
`plan_id` es el `preview_id` del preview inmutable que ya crea
`preview_service`. De ahi hereda gratis lo que hace falta: inmutabilidad,
caducidad y consumo de un solo uso. Las dos tablas propias guardan unicamente
lo que un preview generico no sabe -- el MODO con el que se armo, la politica
de vacio que regia cada celda, y que se incluyo o se excluyo a mano.

No hay una segunda via de escritura: el plan se aplica, si algun dia se aplica,
por el mismo `/api/save/dry-run` y `/api/save/commit` de siempre.

Tres modos, y por que el predeterminado es el mas estrecho
----------------------------------------------------------
El 96,5 % de lo que ZK propone son correcciones de FORMATO (recuperar un cero
inicial). Son correctas, pero aplicarlas es reescribir 14.143 celdas en una
sola operacion, un riesgo de otra naturaleza que el de corregir 482 datos. Por
eso el modo por defecto es `SOLO_CAMBIOS_SUSTANTIVOS` y las normalizaciones
exigen que un administrador las pida explicitamente.

La comparacion de tres vias es la MISMA de la importacion XLSX
---------------------------------------------------------------
No se escribe una segunda logica: se llama a
`import_service.clasificar_celda(A, B, C)` y se traduce su vocabulario al de
esta funcion. Lo unico que cambia es de donde sale C -- alli lo escribia una
persona en Excel, aqui lo propone ZK.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app.core.config import Settings
from app.services import history_db, import_service, integrity_service, update_data_fields
from app.services.actualizar_data_service import ActualizarDataError, Analisis, _text
from app.services.excel_reader import get_bd_productos_cache
from app.utils.editable_columns import build_logical_to_header

MODOS = ("SOLO_CAMBIOS_SUSTANTIVOS", "SOLO_NORMALIZACIONES", "CAMBIOS_Y_NORMALIZACIONES")
MODO_POR_DEFECTO = "SOLO_CAMBIOS_SUSTANTIVOS"

#: Cambian el DATO. Son las que el modo por defecto incluye.
CLASIFICACIONES_SUSTANTIVAS = frozenset({
    "ACTUALIZAR_DESDE_ZK",
    "DESTINO_VACIO_FUENTE_CON_VALOR",
    "CAMBIO_SENSIBLE",
})
#: Cambian solo la FORMA. Exigen seleccion administrativa explicita.
CLASIFICACIONES_NORMALIZACION = frozenset({"VALORES_EQUIVALENTES_NORMALIZADOS"})

CODE_VERSION = "gtg-bidata/update-data-plan/1"

#: Traduccion del vocabulario del motor de importacion al de esta funcion.
#: A = valor al auditar · B = valor productivo ahora · C = propuesta de ZK.
_TRES_VIAS = {
    "NO_CHANGE": "NO_CHANGE",
    # Produccion quieta y la propuesta difiere: es seguro aplicarla.
    "USER_CHANGED_SOURCE_UNCHANGED": "SOURCE_UNCHANGED_PROPOSAL_CHANGED",
    # Produccion se movio al MISMO valor que propone ZK: no queda nada que hacer.
    "USER_CHANGED_SOURCE_CHANGED_SAME_VALUE": "SOURCE_CHANGED_PROPOSAL_SAME",
    # Produccion se movio a OTRO valor: conflicto real.
    "USER_CHANGED_SOURCE_CHANGED_DIFFERENT": "SOURCE_CHANGED_PROPOSAL_DIFFERENT",
    # La propuesta sigue siendo la de antes y quien se movio fue produccion.
    "SOURCE_CHANGED_USER_UNCHANGED": "SOURCE_CHANGED_USER_UNAFFECTED",
    "USER_CLEARED_SOURCE_UNCHANGED": "SOURCE_UNCHANGED_PROPOSAL_CHANGED",
    "USER_CLEARED_SOURCE_CHANGED": "CONFLICT",
}
#: Los unicos estados que impiden aplicar la celda.
TRES_VIAS_BLOQUEANTES = frozenset({"SOURCE_CHANGED_PROPOSAL_DIFFERENT", "CONFLICT"})


@dataclass
class CeldaRevalidada:
    clave: str
    modelo: str
    campo: str
    excel_row: int
    valor_al_auditar: Optional[str]      # A
    valor_productivo: Optional[str]      # B
    valor_propuesto: Optional[str]       # C
    clasificacion: str
    bloqueante: bool
    incluida: bool


@dataclass
class Revalidacion:
    plan_id: str
    fuente_cambio: bool
    zk_cambio: bool
    procedencia: list[dict] = field(default_factory=list)
    celdas: list[CeldaRevalidada] = field(default_factory=list)
    productos_desaparecidos: list[str] = field(default_factory=list)

    @property
    def bloqueantes(self) -> int:
        return sum(1 for c in self.celdas if c.bloqueante and c.incluida)

    @property
    def aplicables(self) -> int:
        return sum(
            1 for c in self.celdas
            if c.incluida and not c.bloqueante and c.clasificacion != "NO_CHANGE"
            and c.clasificacion != "SOURCE_CHANGED_PROPOSAL_SAME"
        )

    @property
    def puede_continuar(self) -> bool:
        return self.bloqueantes == 0


# --------------------------------------------------------------------------
# Armado del plan
# --------------------------------------------------------------------------

def clasificaciones_del_modo(modo: str) -> frozenset[str]:
    if modo == "SOLO_CAMBIOS_SUSTANTIVOS":
        return CLASIFICACIONES_SUSTANTIVAS
    if modo == "SOLO_NORMALIZACIONES":
        return CLASIFICACIONES_NORMALIZACION
    if modo == "CAMBIOS_Y_NORMALIZACIONES":
        return CLASIFICACIONES_SUSTANTIVAS | CLASIFICACIONES_NORMALIZACION
    raise ActualizarDataError(
        f"Modo de plan desconocido: '{modo}'. Los modos validos son: {', '.join(MODOS)}."
    )


def celdas_candidatas(analisis: Analisis, modo: str, excluidos: frozenset[str] = frozenset()) -> list[dict]:
    """Celdas que entrarian en el plan con este modo.

    Una celda que el catalogo no marco seleccionable NUNCA entra, sea cual sea
    el modo: ahi estan las que exigen confirmacion propia (SKU) y las que un
    vacio de ZK no puede borrar.
    """
    permitidas = clasificaciones_del_modo(modo)
    candidatas: list[dict] = []
    for producto in analisis.productos:
        if producto.errores:
            continue
        excluido = producto.clave in excluidos
        for celda in producto.campos:
            if not celda.seleccionable or celda.clasificacion not in permitidas:
                continue
            candidatas.append({
                "clave": producto.clave,
                "modelo": producto.modelo or producto.clave,
                "sku": producto.sku,
                "excel_row": producto.excel_row,
                "campo": celda.campo,
                "valor_actual": celda.valor_antes,
                "valor_propuesto": celda.valor_despues,
                "clasificacion": celda.clasificacion,
                "politica_vacio": update_data_fields.campo(celda.campo).politica_vacio,
                "incluida": not excluido,
                "motivo_exclusion": "Excluido por el administrador." if excluido else None,
            })
    return candidatas


def _fingerprint(celdas: list[dict]) -> str:
    """Huella determinista del plan. Ordena para que dos planes con el mismo
    contenido en distinto orden compartan huella."""
    canonico = sorted(
        (c["clave"], c["campo"], c["valor_actual"], c["valor_propuesto"], c["clasificacion"], c["incluida"])
        for c in celdas
    )
    return hashlib.sha256(
        json.dumps(canonico, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def crear_plan(
    settings: Settings, analisis: Analisis, *, usuario: str, modo: str = MODO_POR_DEFECTO,
    excluidos: frozenset[str] = frozenset(), preview_id: Optional[str] = None,
) -> dict:
    """Congela un plan. NO escribe en ningun Excel: solo en la base auxiliar.

    Revalida las dos fuentes antes de congelar nada: un plan armado sobre un
    estado que ya no existe no es un plan, es una foto vieja.
    """
    if analisis.excel_fingerprint != integrity_service.compute_sha256(settings.EXCEL_PATH):
        raise ActualizarDataError(
            "El libro cambio desde que se genero el analisis. Vuelve a ejecutar «Analizar cambios» "
            "antes de crear el plan."
        )
    if analisis.zk_fingerprint != integrity_service.compute_sha256(settings.ZK_PATH):
        raise ActualizarDataError(
            "ZK cambio desde que se genero el analisis. Vuelve a ejecutar «Analizar cambios» "
            "antes de crear el plan."
        )

    celdas = celdas_candidatas(analisis, modo, excluidos)
    incluidas = [c for c in celdas if c["incluida"]]
    if not incluidas:
        raise ActualizarDataError(
            f"El modo '{modo}' no deja ninguna celda que aplicar. Revisa la seleccion o cambia de modo."
        )

    plan_id = preview_id or uuid.uuid4().hex
    estadisticas = settings.EXCEL_PATH.stat()
    plan = {
        "plan_id": plan_id,
        "analisis_id": analisis.analisis_id,
        "usuario": usuario,
        "creado_at": datetime.now(timezone.utc).isoformat(),
        "modo": modo,
        "source_hash": analisis.excel_fingerprint,
        "source_size": estadisticas.st_size,
        "source_mtime": datetime.fromtimestamp(estadisticas.st_mtime, timezone.utc).isoformat(),
        "zk_hash": analisis.zk_fingerprint,
        "rules_version": analisis.version_algoritmo,
        "code_version": CODE_VERSION,
        "productos": len({c["clave"] for c in incluidas}),
        "celdas": len(incluidas),
        "excluidas": len(celdas) - len(incluidas),
        "conflictos": 0,
        "bloqueantes": 0,
        "plan_fingerprint": _fingerprint(celdas),
    }

    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_update_data_plan(conn, celdas, **plan)
    return plan


# --------------------------------------------------------------------------
# Revalidacion de tres vias
# --------------------------------------------------------------------------

def revalidar(settings: Settings, plan_id: str) -> Revalidacion:
    """Compara A (al auditar), B (productivo ahora) y C (propuesta de ZK).

    Un cambio del hash global NO invalida el plan entero: se releen las filas
    afectadas y se compara celda a celda. Se conservan los cambios seguros y se
    bloquean solo los conflictos reales.
    """
    with history_db.session(settings.META_DB_PATH) as conn:
        plan = history_db.get_update_data_plan(conn, plan_id)
        if plan is None:
            raise ActualizarDataError(f"No existe el plan '{plan_id}'.")
        filas = history_db.get_update_data_plan_cells(conn, plan_id)
        hash_actual = integrity_service.compute_sha256(settings.EXCEL_PATH)
        procedencia = history_db.procedencia_del_archivo(
            conn, str(settings.EXCEL_PATH), hash_actual, desde_hash=plan["source_hash"]
        )

    zk_actual = integrity_service.compute_sha256(settings.ZK_PATH)
    cache = get_bd_productos_cache(settings)
    header_by_logical = build_logical_to_header(cache.column_map)

    resultado = Revalidacion(
        plan_id=plan_id,
        fuente_cambio=hash_actual != plan["source_hash"],
        zk_cambio=zk_actual != plan["zk_hash"],
        procedencia=procedencia,
    )

    for fila in filas:
        posicion = cache.index_modelo.get(fila["clave"])
        if posicion is None:
            # El producto desaparecio del libro entre el plan y ahora.
            resultado.productos_desaparecidos.append(fila["modelo"])
            resultado.celdas.append(CeldaRevalidada(
                clave=fila["clave"], modelo=fila["modelo"], campo=fila["campo"],
                excel_row=fila["excel_row"], valor_al_auditar=fila["valor_actual"],
                valor_productivo=None, valor_propuesto=fila["valor_propuesto"],
                clasificacion="CONFLICT", bloqueante=True, incluida=bool(fila["incluida"]),
            ))
            continue

        productivo = _text(cache.rows[posicion].values.get(header_by_logical[fila["campo"]]))
        # EL MISMO motor de la importacion XLSX. Solo se traduce el vocabulario.
        clasificacion_import, *_ = import_service.clasificar_celda(
            fila["valor_actual"], productivo, fila["valor_propuesto"], hay_evidencia=True
        )
        clasificacion = _TRES_VIAS.get(clasificacion_import, "CONFLICT")
        resultado.celdas.append(CeldaRevalidada(
            clave=fila["clave"], modelo=fila["modelo"], campo=fila["campo"],
            excel_row=cache.rows[posicion].excel_row,
            valor_al_auditar=fila["valor_actual"], valor_productivo=productivo,
            valor_propuesto=fila["valor_propuesto"], clasificacion=clasificacion,
            bloqueante=clasificacion in TRES_VIAS_BLOQUEANTES,
            incluida=bool(fila["incluida"]),
        ))

    return resultado
