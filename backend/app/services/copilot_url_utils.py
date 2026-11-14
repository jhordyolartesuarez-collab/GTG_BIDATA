"""Validación de la URL específica de conversación de Copilot (fase 2B.1,
corrección 2). Patrón real confirmado por inspección DOM de solo lectura:
`https://m365.cloud.microsoft/chat/conversation/{uuid-v4}`, sin query params
salvo `?es=SSR` -- agregado por Microsoft del lado de la SPA (confirmado por
envío real controlado, 2026-09-08), no un parámetro nuestro ni de tracking.
Cualquier otro query string sigue rechazado -- no se abre la validación a
query params en general.
Base sin conversación: `https://m365.cloud.microsoft/chat`.

2026-11-13: Microsoft redirige `m365.cloud.microsoft/chat` a
`https://copilot.cloud.microsoft/chat/conversation/{uuid}?redirfrom=mcmToCcm`
(visto en el navegador real y en el error de 480 s de los items en
"Requiere revisión": Copilot respondía, pero la URL se rechazaba). Se acepta
ese host y ese par exacto clave=valor; nada más.

Valida sobre `driver.current_url` como texto plano -- nunca sobre HTML,
etiquetas `<a>`, ni texto copiado del chat. Usa `urllib.parse` (nunca un
regex sobre la URL completa) para no aceptar por accidente una variante con
puntuación pegada, un fragmento, o un query param de tracking.
"""
from __future__ import annotations

import re
import uuid
from urllib.parse import parse_qsl, urlparse

_HOSTS_ESPERADOS = frozenset({"m365.cloud.microsoft", "copilot.cloud.microsoft"})
_PREFIJO_PATH = "/chat/conversation/"
#: Forma canónica con guiones (8-4-4-4-12) -- `uuid.UUID` solo, por sí sola,
#: también aceptaría un UUID sin guiones o con mayúsculas mezcladas; se
#: exige además esta forma exacta para no aflojar el patrón real confirmado.
_RE_UUID_CANONICO = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
#: Pares clave=valor reales confirmados (ver módulo), cada uno a lo sumo una
#: vez. Cualquier otro valor, incluso con una de estas claves, sigue rechazado.
_QUERY_PERMITIDA = frozenset({("es", "SSR"), ("redirfrom", "mcmToCcm")})


def es_url_conversacion_especifica(url: str) -> bool:
    if not url:
        return False
    # `urlparse`/`urlsplit` de la stdlib retira \r\n\t del string ANTES de
    # parsear (endurecimiento de seguridad de Python, bpo-43882) -- eso
    # dejaría pasar en silencio una URL contaminada con un salto de línea. Se
    # rechaza explícitamente cualquier espacio o control ANTES de llamar a
    # `urlparse`: `driver.current_url` real nunca trae ninguno.
    if any(c.isspace() for c in url):
        return False
    try:
        partes = urlparse(url)
    except ValueError:
        return False

    if partes.scheme != "https":
        return False
    if partes.netloc not in _HOSTS_ESPERADOS:
        return False
    if partes.fragment:
        return False
    if partes.query:
        try:
            pares = parse_qsl(partes.query, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            return False
        if len({clave for clave, _ in pares}) != len(pares) or not set(pares) <= _QUERY_PERMITIDA:
            return False

    path = partes.path
    if path.endswith("/"):
        path = path[:-1]
    if not path.startswith(_PREFIJO_PATH):
        return False

    identificador = path[len(_PREFIJO_PATH):]
    if not identificador or not _RE_UUID_CANONICO.match(identificador):
        return False
    try:
        uuid.UUID(identificador)
    except ValueError:
        return False
    return True


def id_conversacion(url: str) -> "str | None":
    """El uuid de conversación de una URL específica ya validada por
    `es_url_conversacion_especifica`, o `None` si no lo es -- nunca se
    extrae un id de una URL que no pasó esa validación (fase 2026-09-15,
    borrado de chats: identifica la fila exacta en la lista, nunca por
    posición ni por título)."""
    if not es_url_conversacion_especifica(url):
        return None
    path = urlparse(url).path
    if path.endswith("/"):
        path = path[:-1]
    return path[len(_PREFIJO_PATH):]
