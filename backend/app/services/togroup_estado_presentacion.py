"""Derivación pura de `estado_scraping`/`estado_copilot` a partir del único
`estado` que guarda `togroup_batch_items` (fase 2B.1, corrección 7).

El modelo de datos usa UN solo campo `estado` para todo el ciclo de vida del
item (resolución -> scraping -> Copilot). Presentarlo tal cual en dos
columnas ("scraping"/"Copilot") es ambiguo en dos puntos concretos, ambos
cubiertos acá explícitamente:

- `ERROR` puede ser un fallo del SCRAPER (`_finalizar_scraping` no encontró
  el modelo en el resultado del scraping, o el subprocess de `bot_togroup.py`
  terminó con código distinto de 0) o un fallo de COPILOT (`_aplicar_respuesta`
  interpretó una `ResultadoInvalido`). Nunca deben verse igual.
- `INTERRUMPIDO` puede venir de PENDIENTE/SCRAPEANDO (recuperación de un lote
  huérfano a medio scrapear) o de ESPERANDO_AUDITORIA (recuperación de un
  item a medio camino de Copilot). Mismo problema.

La señal de desambiguación es: ¿este item llegó alguna vez a la etapa
Copilot? Eso se sabe sin ambigüedad por si tiene `copilot_chat_url`,
`copilot_intentos > 0`, `respuesta_cruda_copilot` o `pregunta_auditoria`
guardados -- ninguno de esos cuatro se llena nunca durante el scraping.

TABLA EXACTA DE DERIVACIÓN (estado -> estado_scraping / estado_copilot):

| estado                | fue_activo_en_copilot | estado_scraping      | estado_copilot        |
|------------------------|:---:|-----------------------|------------------------|
| NO_ENCONTRADO          |  -  | "No encontrado en ZK" | "—"                    |
| PENDIENTE              |  -  | "Pendiente"            | "—"                    |
| SCRAPEANDO             |  -  | "Buscando"             | "—"                    |
| ERROR                  | no  | "Error"                | "—"                    |
| ERROR                  | sí  | "Encontrado"           | "Error"                |
| INTERRUMPIDO           | no  | "Interrumpido"         | "—"                    |
| INTERRUMPIDO           | sí  | "Encontrado"           | "Interrumpido"         |
| ESPERANDO_COPILOT      |  -  | "Encontrado"           | "En cola" / "Sin encolar" (`copilot_queue_enabled`) |
| ENVIANDO_COPILOT       |  -  | "Encontrado"           | "Enviando"             |
| PROCESANDO_COPILOT     |  -  | "Encontrado"           | "Procesando"           |
| ESPERANDO_AUDITORIA    |  -  | "Encontrado"           | "Auditoría pendiente"  |
| LISTA_PARA_REANUDAR    |  -  | "Encontrado"           | "En cola (reanudar)"   |
| LISTO                  |  -  | "Encontrado"           | "Listo"                |
| ERROR_REQUIERE_REVISION|  -  | "Encontrado"           | "Requiere revisión"    |

Nunca duplica datos en SQLite: opera sobre las columnas que ya existen.
"""
from __future__ import annotations

from typing import Any, Optional

_ESTADOS_SOLO_SCRAPING = {"NO_ENCONTRADO", "PENDIENTE", "SCRAPEANDO"}

_ETIQUETA_SCRAPING_POR_ESTADO = {
    "NO_ENCONTRADO": "No encontrado en ZK",
    "PENDIENTE": "Pendiente",
    "SCRAPEANDO": "Buscando",
}

_ETIQUETA_COPILOT_POR_ESTADO = {
    "ENVIANDO_COPILOT": "Enviando",
    "PROCESANDO_COPILOT": "Procesando",
    "ESPERANDO_AUDITORIA": "Auditoría pendiente",
    "LISTA_PARA_REANUDAR": "En cola (reanudar)",
    "LISTO": "Listo",
    "ERROR_REQUIERE_REVISION": "Requiere revisión",
}

_SIN_ETAPA = "—"


def _fue_activo_en_copilot(item: dict[str, Any]) -> bool:
    return bool(
        item.get("copilot_chat_url")
        or (item.get("copilot_intentos") or 0) > 0
        or item.get("respuesta_cruda_copilot")
        or item.get("pregunta_auditoria")
    )


def derivar_estados_presentacion(item: dict[str, Any]) -> tuple[str, str]:
    """`item` es cualquier mapeo con al menos las claves `estado`,
    `copilot_chat_url`, `copilot_intentos`, `respuesta_cruda_copilot`,
    `pregunta_auditoria` (una fila de `togroup_batch_items`, o un dict
    equivalente en pruebas)."""
    estado: Optional[str] = item.get("estado")

    if estado in _ESTADOS_SOLO_SCRAPING:
        return _ETIQUETA_SCRAPING_POR_ESTADO[estado], _SIN_ETAPA

    if estado == "ERROR":
        if _fue_activo_en_copilot(item):
            return "Encontrado", "Error"
        return "Error", _SIN_ETAPA

    if estado == "INTERRUMPIDO":
        if _fue_activo_en_copilot(item):
            return "Encontrado", "Interrumpido"
        return "Interrumpido", _SIN_ETAPA

    if estado == "ESPERANDO_COPILOT":
        # "Esperando" a secas confundía (2026-11-24): sin encolar, el coordinador no lo toma nunca.
        return "Encontrado", "En cola" if item.get("copilot_queue_enabled") else "Sin encolar"

    if estado in _ETIQUETA_COPILOT_POR_ESTADO:
        return "Encontrado", _ETIQUETA_COPILOT_POR_ESTADO[estado]

    # Estado desconocido: nunca se inventa una etiqueta -- se devuelve el
    # crudo para que sea visible que algo no está mapeado, en vez de mentir.
    return estado or _SIN_ETAPA, _SIN_ETAPA
