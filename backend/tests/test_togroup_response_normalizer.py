from __future__ import annotations

from app.services.togroup_response_normalizer import (
    normalizar_encabezado_razonamiento,
    normalizar_etiquetas_sin_salto_de_linea,
)


def test_retira_un_paso():
    texto, aplicada = normalizar_encabezado_razonamiento(
        "Razonamiento completado en 1 paso\nESPECIFICACIONES:Tipo;Taladro"
    )
    assert texto == "ESPECIFICACIONES:Tipo;Taladro"
    assert aplicada is True


def test_retira_varios_pasos():
    texto, aplicada = normalizar_encabezado_razonamiento(
        "Razonamiento completado en 7 pasos\nESPECIFICACIONES:X"
    )
    assert texto == "ESPECIFICACIONES:X"
    assert aplicada is True


def test_retira_incluso_sin_texto_despues():
    texto, aplicada = normalizar_encabezado_razonamiento("Razonamiento completado en 1 paso")
    assert texto == ""
    assert aplicada is True


def test_no_retira_si_no_esta_al_inicio():
    original = "ESPECIFICACIONES:X\nRazonamiento completado en 1 paso\nAPLICACION:Y"
    texto, aplicada = normalizar_encabezado_razonamiento(original)
    assert texto == original
    assert aplicada is False


def test_no_retira_frase_parecida_sin_el_patron_exacto():
    for variante in (
        "Razonamiento completado\nESPECIFICACIONES:X",
        "Pasos de razonamiento completados en 1 paso\nESPECIFICACIONES:X",
        "Razonamiento casi completado en 1 paso\nESPECIFICACIONES:X",
        "Razonamiento completado en 1 paso.\nESPECIFICACIONES:X",  # punto final -> no coincide exacto
        "Razonamiento completado en un paso\nESPECIFICACIONES:X",  # "un" no es \d+
    ):
        texto, aplicada = normalizar_encabezado_razonamiento(variante)
        assert texto == variante
        assert aplicada is False


def test_maximo_una_coincidencia():
    original = (
        "Razonamiento completado en 1 paso\n"
        "Razonamiento completado en 1 paso\n"
        "ESPECIFICACIONES:X"
    )
    texto, aplicada = normalizar_encabezado_razonamiento(original)
    assert texto == "Razonamiento completado en 1 paso\nESPECIFICACIONES:X"
    assert aplicada is True


def test_no_toca_el_resto_del_texto():
    resto = "ESPECIFICACIONES:X\nAPLICACION:Y\nRECOMENDACION:Z"
    texto, aplicada = normalizar_encabezado_razonamiento(f"Razonamiento completado en 3 pasos\n{resto}")
    assert texto == resto
    assert aplicada is True


def test_texto_sin_encabezado_no_cambia():
    original = "ESPECIFICACIONES:X\nAPLICACION:Y"
    texto, aplicada = normalizar_encabezado_razonamiento(original)
    assert texto == original
    assert aplicada is False


def test_idempotente():
    una_vez, _ = normalizar_encabezado_razonamiento("Razonamiento completado en 1 paso\nESPECIFICACIONES:X")
    dos_veces, aplicada_segunda = normalizar_encabezado_razonamiento(una_vez)
    assert dos_veces == una_vez
    assert aplicada_segunda is False


# --------------------------------------------------------------------------
# normalizar_etiquetas_sin_salto_de_linea (fase 2B.3): evidencia real
# THFB4301 -- Copilot escribió las seis etiquetas corridas en el mismo
# párrafo, sin salto de línea entre el contenido de una y el nombre de la
# siguiente, y el parser (que exige la etiqueta al inicio de línea) las dio
# todas por "faltantes".
# --------------------------------------------------------------------------

def test_inserta_salto_antes_de_una_etiqueta_pegada():
    texto, aplicada = normalizar_etiquetas_sin_salto_de_linea(
        "ESPECIFICACIONES:Tipo;Cepillo APLICACION:Uso general"
    )
    assert texto == "ESPECIFICACIONES:Tipo;Cepillo \nAPLICACION:Uso general"
    assert aplicada is True


def test_inserta_salto_antes_de_las_seis_etiquetas_pegadas():
    original = (
        "ESPECIFICACIONES:X APLICACION:Y RECOMENDACION:Z OBSERVACION:W "
        "ACCESORIOS:NO APLICA EMPAQUE:Caja"
    )
    texto, aplicada = normalizar_etiquetas_sin_salto_de_linea(original)
    assert texto == (
        "ESPECIFICACIONES:X \nAPLICACION:Y \nRECOMENDACION:Z \nOBSERVACION:W \n"
        "ACCESORIOS:NO APLICA \nEMPAQUE:Caja"
    )
    assert aplicada is True


def test_no_toca_una_etiqueta_ya_al_inicio_de_su_linea():
    original = "ESPECIFICACIONES:X\nAPLICACION:Y\nRECOMENDACION:Z"
    texto, aplicada = normalizar_etiquetas_sin_salto_de_linea(original)
    assert texto == original
    assert aplicada is False


def test_no_inserta_salto_para_la_primera_etiqueta_del_texto():
    """La primera etiqueta puede tener espacios/nada antes -- no hace falta
    ni corresponde separarla de "nada": ya está efectivamente al inicio."""
    texto, aplicada = normalizar_etiquetas_sin_salto_de_linea("  ESPECIFICACIONES:X")
    assert texto == "  ESPECIFICACIONES:X"
    assert aplicada is False


def test_no_matchea_palabras_que_contienen_una_etiqueta_como_subcadena():
    original = "PREESPECIFICACIONES:X APLICACIONES:Y"
    texto, aplicada = normalizar_etiquetas_sin_salto_de_linea(original)
    assert texto == original
    assert aplicada is False


def test_idempotente_etiquetas():
    una_vez, _ = normalizar_etiquetas_sin_salto_de_linea("ESPECIFICACIONES:X APLICACION:Y")
    dos_veces, aplicada_segunda = normalizar_etiquetas_sin_salto_de_linea(una_vez)
    assert dos_veces == una_vez
    assert aplicada_segunda is False


def test_combinacion_con_encabezado_de_razonamiento():
    """Camino real de `_aplicar_respuesta`: primero se retira el
    razonamiento, después se separan las etiquetas pegadas."""
    crudo = "Razonamiento completado en 1 paso\nESPECIFICACIONES:X APLICACION:Y"
    sin_razonamiento, razonamiento_aplicado = normalizar_encabezado_razonamiento(crudo)
    normalizado, etiquetas_aplicado = normalizar_etiquetas_sin_salto_de_linea(sin_razonamiento)
    assert normalizado == "ESPECIFICACIONES:X \nAPLICACION:Y"
    assert razonamiento_aplicado is True
    assert etiquetas_aplicado is True


def test_retira_encabezado_razonado_para_duracion():
    for cab in ("Razonado para 1s", "Razonado para 12s", "Razonado para 1 min 3s"):
        texto, aplicada = normalizar_encabezado_razonamiento(f"{cab}\nESPECIFICACIONES:X")
        assert (texto, aplicada) == ("ESPECIFICACIONES:X", True)
    assert normalizar_encabezado_razonamiento("Razonado para mucho\nESPECIFICACIONES:X")[1] is False


def test_separa_descripcion_pegada_tras_empaque_caso_real_tht18803():
    """Caso real 2026-11-06: todo en un párrafo; DESCRIPCION quedaba dentro de EMPAQUE."""
    from app.services.togroup_prompt_parser import parsear_respuesta_copilot

    crudo = (
        "ESPECIFICACIONES: Tipo;Juego de niveles APLICACION: A RECOMENDACION: R OBSERVACION: O "
        'ACCESORIOS: No incluye accesorios adicionales EMPAQUE: Etiqueta DESCRIPCION: '
        '"SET DE NIVEL BURBUJA 40/60/100CM PRES:0.5MM/M AL:1.5MM"'
    )
    texto, aplicada = normalizar_etiquetas_sin_salto_de_linea(crudo)
    assert aplicada is True
    resultado = parsear_respuesta_copilot(texto)
    assert resultado.empaque == "Etiqueta"
    assert resultado.descripcion == "SET DE NIVEL BURBUJA 40/60/100CM PRES:0.5MM/M AL:1.5MM"
