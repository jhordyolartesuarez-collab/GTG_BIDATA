"""Validación de las 31 parejas Campo/Valor y de Carac/Valor. Solo en memoria,
no escribe nada, y nunca añade fórmulas al XLSM: toda la regla vive aquí.

Reglas vigentes (actualizadas 2026-08-13 por decisión del usuario):

- Campo1 vacío (con datos en el producto) -> REQUIRED_FIRST_FIELD_MISSING.
- Valor1 vacío (con datos en el producto) -> REQUIRED_FIRST_VALUE_MISSING.
- Campo con contenido + Valor vacío -> FIELD_WITHOUT_VALUE.
- Valor con contenido + Campo vacío -> VALUE_WITHOUT_FIELD.
- Pareja vacía ANTES de otra posterior con datos -> INTERMEDIATE_PAIR_GAP.
- Ninguna pareja completa -> NO_TECHNICAL_SPECIFICATIONS.
- Parejas vacías DESPUÉS de la última usada -> válido (caso normal).

Los cinco primeros son BLOQUEANTES. Este es el cambio respecto de la regla
anterior: el hueco intermedio era `INTERMEDIATE_SPECIFICATION_GAP` con
severidad WARNING y no bloqueaba. Se usa un código nuevo en vez de reutilizar
el anterior para que el cambio de semántica sea explícito y rastreable.

Impacto medido antes de aplicarlo sobre los 7.577 productos productivos:
**0 productos reclasificados** -- los 33 que ya tenían error son exactamente
los mismos bajo la regla nueva. El endurecimiento cierra huecos de definición
sin mover ninguna cifra real.

`avance_service` solo construye mensajes de AVANCE a partir de
FIELD_WITHOUT_VALUE y VALUE_WITHOUT_FIELD, así que los códigos nuevos NO
alteran el texto de la columna CJ que se escribe en el Excel al editar una
fila (verificado sobre los 7.577 productos, 0 diferencias).

Carac/Valor es informativo (severidad INFO, no bloqueante): no se exige texto
literal en Carac1-4, solo se reporta si el valor correspondiente falta.
"""
from __future__ import annotations

from app.models.product import Product
from app.models.validation import ProductValidationResult, ValidationIssue
from app.utils.normalization import is_blank


def validar_campo_valor(product: Product) -> tuple[list[ValidationIssue], int]:
    """FUENTE ÚNICA DE VERDAD de la validación Campo/Valor (N:BW, 31 parejas).

    La consumen dashboard, listado, editar, vistas de detalle y auditoría
    previa -- ninguna de ellas reimplementa la regla.

    Un producto es VÁLIDO cuando sus parejas usadas forman una secuencia
    CONTINUA y COMPLETA que empieza en la pareja 1: Campo1 y Valor1 con
    contenido, cada pareja usada con sus dos celdas, y ningún hueco entre la
    primera y la última usada. Las parejas posteriores a la última usada
    pueden estar vacías: eso es lo normal.

    Vacío = None, cadena vacía, o cadena de solo espacios/tabs/saltos de
    línea (`is_blank`); una fórmula cuyo valor cacheado es "" llega aquí ya
    como cadena vacía porque el libro se lee con `data_only=True`.
    """
    especificaciones = list(product.especificaciones)
    issues: list[ValidationIssue] = []

    estados: list[tuple[bool, bool]] = [
        (not is_blank(item.campo), not is_blank(item.valor)) for item in especificaciones
    ]
    completos = sum(1 for campo, valor in estados if campo and valor)
    usadas = [i for i, (campo, valor) in enumerate(estados) if campo or valor]

    def _issue(codigo, item, mensaje) -> ValidationIssue:
        return ValidationIssue(
            codigo=codigo, severidad="ERROR", bloqueante=True,
            numero_pareja=item.numero, columna_campo=item.campo_header, columna_valor=item.valor_header,
            contenido_campo=item.campo, contenido_valor=item.valor, mensaje=mensaje,
        )

    # 1. Ninguna pareja completa -> el producto no tiene especificaciones.
    #    Se emite primero para que encabece la lista de motivos.
    if completos == 0:
        issues.append(ValidationIssue(
            codigo="NO_TECHNICAL_SPECIFICATIONS", severidad="ERROR", bloqueante=True,
            numero_pareja=None, columna_campo=None, columna_valor=None,
            contenido_campo=None, contenido_valor=None,
            mensaje="El producto no tiene ninguna pareja Campo/Valor completa.",
        ))

    # Sin ninguna celda con contenido no hay nada más que reprochar: el error
    # anterior ya lo describe por completo.
    if not usadas:
        return issues, completos

    ultima_usada = usadas[-1]
    primera = especificaciones[0]
    campo1_lleno, valor1_lleno = estados[0]

    # 2. La pareja 1 es obligatoria en cuanto el producto tiene algún dato.
    #    Solo se reporta aquí cuando está COMPLETAMENTE vacía: si tiene una de
    #    las dos celdas, FIELD_WITHOUT_VALUE / VALUE_WITHOUT_FIELD (paso 3) ya
    #    describen el mismo defecto con más precisión, y emitir además un
    #    REQUIRED_FIRST_* contaría dos incidencias por una sola celda mal.
    if not campo1_lleno and not valor1_lleno:
        issues.append(_issue(
            "REQUIRED_FIRST_FIELD_MISSING", primera,
            f"{primera.campo_header} es obligatorio: las especificaciones deben empezar en la pareja 1.",
        ))
        issues.append(_issue(
            "REQUIRED_FIRST_VALUE_MISSING", primera,
            f"{primera.valor_header} es obligatorio: las especificaciones deben empezar en la pareja 1.",
        ))

    # 3. Recorrido de las parejas: incompletas (en cualquier posición) y
    #    huecos (solo entre la primera y la última usada).
    for indice, item in enumerate(especificaciones):
        campo_lleno, valor_lleno = estados[indice]

        if campo_lleno and not valor_lleno:
            issues.append(_issue(
                "FIELD_WITHOUT_VALUE", item,
                f'{item.campo_header} contiene "{item.campo}", pero {item.valor_header} está vacío.',
            ))
        elif valor_lleno and not campo_lleno:
            issues.append(_issue(
                "VALUE_WITHOUT_FIELD", item,
                f'{item.valor_header} contiene "{item.valor}", pero {item.campo_header} está vacío.',
            ))
        elif not campo_lleno and not valor_lleno and 0 < indice < ultima_usada:
            # Pareja completamente vacía en medio de la secuencia usada. El
            # índice 0 se excluye a propósito: ese caso ya lo describen, con
            # más precisión, los dos códigos REQUIRED_FIRST_* de arriba.
            issues.append(_issue(
                "INTERMEDIATE_PAIR_GAP", item,
                f"{item.campo_header}/{item.valor_header} está vacía, pero hay parejas posteriores con "
                "datos: la secuencia debe ser continua desde la pareja 1.",
            ))

    return issues, completos


def validar_carac_valor(product: Product) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for item in product.caracteristicas:
        if item.valor_header is None:
            continue  # Carac6 no tiene Valor.6 (confirmado en auditoría) -- nada que comparar
        carac_vacio = is_blank(item.carac)
        valor_vacio = is_blank(item.valor)
        if not carac_vacio and valor_vacio:
            issues.append(ValidationIssue(
                codigo="CARAC_WITHOUT_VALUE", severidad="INFO", bloqueante=False,
                numero_pareja=item.numero, columna_campo=item.carac_header, columna_valor=item.valor_header,
                contenido_campo=item.carac, contenido_valor=item.valor,
                mensaje=f"{item.carac_header} tiene contenido pero {item.valor_header} está vacío.",
            ))
        elif carac_vacio and not valor_vacio:
            issues.append(ValidationIssue(
                codigo="VALUE_WITHOUT_CARAC", severidad="INFO", bloqueante=False,
                numero_pareja=item.numero, columna_campo=item.carac_header, columna_valor=item.valor_header,
                contenido_campo=item.carac, contenido_valor=item.valor,
                mensaje=f"{item.valor_header} tiene contenido pero {item.carac_header} está vacío.",
            ))
    return issues


def validar_producto(product: Product) -> ProductValidationResult:
    issues, completos = validar_campo_valor(product)
    carac_issues = validar_carac_valor(product)
    total_errores = sum(1 for i in issues if i.severidad == "ERROR")
    total_advertencias = sum(1 for i in issues if i.severidad == "WARNING")
    return ProductValidationResult(
        modelo=str(product.modelo) if product.modelo is not None else "",
        sku=str(product.sku) if product.sku is not None else "",
        excel_row=product.excel_row,
        especificaciones_completas=completos,
        total_errores=total_errores,
        total_advertencias=total_advertencias,
        valido_para_subir=(total_errores == 0),
        issues=issues,
        carac_issues=carac_issues,
    )
