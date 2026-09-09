"""Firma HMAC del manifiesto de exportación (fase 2026-08-25).

Qué protege y qué NO
--------------------
La hoja `GTG_METADATA` del archivo exportado es texto que el usuario puede
editar: nada impide desproteger la hoja y cambiar un `source_hash`. La firma
permite DETECTARLO y decirlo, en vez de mostrar esos valores como si fueran
ciertos.

Lo que la firma **no** hace es autorizar nada. La AUTORIDAD de una exportación
es la tabla `exports` de SQLite: el `export_id` se busca ahí y de ahí salen el
hash del origen, las filas y los valores exportados. Un `export_id` inventado
simplemente no existe en la tabla, con o sin firma válida. Por eso una firma
válida **nunca** sustituye a la consulta a la base -- si alguna vez alguien
escribe `if firma_valida: confiar_en_el_archivo`, ese es el error.

Sin firma o con firma inválida, el archivo se clasifica como
`NO_VERIFICADO`: puede seguir importándose como tabla genérica, con más
auditoría, pero no se le trata como una exportación de GTG.BIDATA ni se
confía en sus valores «originales».

Rotación
--------
El secreto (`EXPORT_SIGNING_SECRET`) se puede cambiar en cualquier momento.
Consecuencia, prevista y no una avería: los archivos exportados con el
secreto anterior pasan a `NO_VERIFICADO`. Su rastro en `exports` sigue intacto
y sigue siendo la fuente de verdad, así que la comparación de tres vías
funciona igual. En development/test el secreto es efímero por proceso, así que
esto ocurre en cada reinicio del backend, a propósito.

La firma va VERSIONADA (`v1:<hex>`): añadir un algoritmo nuevo no invalida la
verificación de los archivos ya emitidos.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

#: Versión del formato de firma. Se emite siempre la más nueva; se verifica
#: cualquiera que se sepa verificar.
VERSION_ACTUAL = "v1"

#: Clave del manifiesto donde vive la firma. Nunca entra en lo que se firma.
CAMPO_FIRMA = "firma"


class FirmaInvalida(Exception):
    """La firma no corresponde al manifiesto. Nunca lleva el valor esperado ni
    el secreto en el mensaje."""


def payload_canonico(manifiesto: dict[str, Any]) -> bytes:
    """Serialización DETERMINISTA de lo que se firma.

    Claves ordenadas y sin espacios: dos procesos distintos, con el mismo
    diccionario, tienen que producir exactamente los mismos bytes o la firma
    no verificaría nunca. El campo de la firma se excluye siempre -- firmarse
    a sí misma es imposible.
    """
    sin_firma = {k: v for k, v in manifiesto.items() if k != CAMPO_FIRMA}
    return json.dumps(sin_firma, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def firmar(secreto: str, manifiesto: dict[str, Any]) -> str:
    """Devuelve `"v1:<hex>"`. Nunca se guarda el secreto en el resultado."""
    if not secreto:
        raise ValueError("No hay secreto de firma configurado (EXPORT_SIGNING_SECRET).")
    digest = hmac.new(secreto.encode("utf-8"), payload_canonico(manifiesto), hashlib.sha256).hexdigest()
    return f"{VERSION_ACTUAL}:{digest}"


def verificar(secreto: str, manifiesto: dict[str, Any], firma: str | None) -> bool:
    """True solo si la firma corresponde EXACTAMENTE a este manifiesto.

    Nunca lanza por una firma mal formada, ausente o de una versión
    desconocida: eso es simplemente "no verificado", no un error del servidor.
    La comparación es de tiempo constante (`compare_digest`).
    """
    if not secreto or not firma or ":" not in firma:
        return False
    version, _, digest = firma.partition(":")
    if version != VERSION_ACTUAL:
        return False
    esperado = hmac.new(
        secreto.encode("utf-8"), payload_canonico(manifiesto), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(esperado, digest)


def row_fingerprint(valores: dict[str, str]) -> str:
    """Huella de UNA fila exportada, sobre sus columnas editables no vacías.

    Sirve para detectar de un vistazo si una fila cambió, sin comparar celda a
    celda. No sustituye a los valores guardados: la comparación de tres vías
    necesita el valor exportado ORIGINAL, y una huella no se puede deshacer.
    """
    return hashlib.sha256(payload_canonico(valores)).hexdigest()[:32]


def header_fingerprint(encabezados: list[str]) -> str:
    """Huella de los 90 encabezados EN ORDEN. Si el libro cambia de estructura,
    esto cambia y la reimportación puede decirlo antes de mapear nada.

    El separador importa: unir sin él haría que `["ab", "c"]` y `["a", "bc"]`
    dieran la misma huella. Se usa un salto de línea, que ningún encabezado de
    BD_PRODUCTOS contiene.
    """
    return hashlib.sha256("\n".join(encabezados).encode("utf-8")).hexdigest()[:32]
