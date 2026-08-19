"""Simulación en memoria de un AVANCE PROPUESTO que revisa las 31 parejas
Campo/Valor completas (la fórmula real de Excel solo revisa la primera, ver
docs/AUDITORIA_EXCEL.md sección 8). No escribe CJ. No introduce la regla de
VIGENTE aquí -- eso es responsabilidad exclusiva de vigente_service.
"""
from __future__ import annotations

from app.models.preview import AvancePreview
from app.models.product import Product
from app.services.validation_service import validar_campo_valor
from app.utils.normalization import is_blank

_NUMERO_ACCESORIOS = 1  # Carac1/Valor.1 (BX/BY)
_NUMERO_MEDIDAS = 2      # Carac2/Valor.2 (BZ/CA)
_NUMERO_PESO = 3          # Carac3/Valor.3 (CB/CC)
_NUMERO_EMPAQUE = 4        # Carac4/Valor.4 (CD/CE)


def calcular_avance_propuesto(product: Product) -> AvancePreview:
    mensajes: list[str] = []

    if is_blank(product.aplicacion):
        mensajes.append("Falta aplicación.")
    if is_blank(product.recomendaciones):
        mensajes.append("Faltan recomendaciones.")
    if is_blank(product.observaciones):
        mensajes.append("Faltan observaciones.")

    issues, completos = validar_campo_valor(product)
    if completos == 0:
        mensajes.append("Faltan especificaciones técnicas.")
    for issue in issues:
        if issue.codigo == "FIELD_WITHOUT_VALUE":
            mensajes.append(
                f'{issue.columna_campo} contiene "{issue.contenido_campo}", pero {issue.columna_valor} está vacío.'
            )
        elif issue.codigo == "VALUE_WITHOUT_FIELD":
            mensajes.append(
                f'{issue.columna_valor} contiene "{issue.contenido_valor}", pero {issue.columna_campo} está vacío.'
            )

    caracteristicas_por_numero = {c.numero: c for c in product.caracteristicas}

    def _valor_carac(numero: int):
        item = caracteristicas_por_numero.get(numero)
        return item.valor if item else None

    if is_blank(_valor_carac(_NUMERO_ACCESORIOS)):
        mensajes.append("Faltan accesorios.")
    if is_blank(_valor_carac(_NUMERO_MEDIDAS)):
        mensajes.append("Faltan medidas.")
    if is_blank(_valor_carac(_NUMERO_PESO)):
        mensajes.append("Falta peso.")
    if is_blank(_valor_carac(_NUMERO_EMPAQUE)):
        mensajes.append("Falta empaque.")

    errores_bloqueantes = [i for i in issues if i.bloqueante]
    advertencias = [i for i in issues if not i.bloqueante]

    avance_propuesto = " ".join(mensajes)
    actual = (product.avance_actual or "").strip()
    coincide = actual == avance_propuesto.strip()

    return AvancePreview(
        avance_actual=product.avance_actual,
        avance_propuesto=avance_propuesto,
        mensajes_propuestos=mensajes,
        errores_bloqueantes=errores_bloqueantes,
        advertencias=advertencias,
        coincide_con_actual=coincide,
    )
