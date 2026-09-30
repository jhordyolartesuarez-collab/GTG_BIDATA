"""Ficha de repuestos TOTAL: texto determinista, rango de palabras y entrada."""
from __future__ import annotations

import itertools

import pytest

from app.services import repuestos_total_service as svc
from app.services.repuestos_total_service import EntradaInvalida, EntradaRepuesto

MODAL = (
    "Número de parte|Número de repuesto|Código|AA048S00050|TWLC1256-SP-55|TG11512526-SP-33|"
    "TG11515026-SP-33|TWLC1256|TG11512526|TG11515026"
)
FILA = "\t".join([
    "TWLC1256-SP-55", "STATOR P/RANIRADORA TWLC1256", "AA048S00050", "pcs", "0.81", "Yes",
    "TWLC1256;Cortadora De Cerámica", MODAL,
])


def _entrada(**kw) -> EntradaRepuesto:
    base = dict(
        modelo="TWLC1256-SP-55", descripcion="STATOR P/RANIRADORA TWLC1256", numero_parte="AA048S00050",
        unidad="pcs", peso_kg=0.81, facil_danar=True, codigo_equipo="TWLC1256",
        compat_repuestos=("TWLC1256-SP-55", "TG11512526-SP-33", "TG11515026-SP-33"),
        compat_codigos=("TWLC1256", "TG11512526", "TG11515026"),
    )
    base.update(kw)
    return EntradaRepuesto(**base)


def test_separar_descripcion_corrige_tipeos_y_quita_el_codigo_final():
    assert svc.separar_descripcion("STATOR P/RANIRADORA TWLC1256") == ("estator", "ranuradora")
    assert svc.separar_descripcion("SWICTH P/TALADRO INALAMBRICO TDLI2001") == (
        "interruptor", "taladro inalámbrico")
    assert svc.separar_descripcion('ORING P/MARTILLO TH123')[0] == "anillo o-ring"
    assert svc.separar_descripcion('ANILLO ORING P/MARTILLO TH123')[0] == "anillo o-ring"
    assert svc.separar_descripcion('BORING P/MARTILLO TH123')[0] == "boring"
    assert svc.separar_descripcion("TAPA P/CORTADORA CERAMICA twlc1256") == ("tapa", "cortadora cerámica")
    # "P/" solo como palabra
    assert svc.separar_descripcion("CAP/ALGO X1") == ("cap/algo x1", "")
    assert svc.separar_descripcion("P/TALADRO X1") == ("", "taladro")
    # sin "P/": todo es la pieza
    assert svc.separar_descripcion("CARBON") == ("carbón", "")


def test_los_tres_textos_quedan_entre_61_y_79_palabras():
    f = svc.generar_ficha(_entrada())
    assert f.estado == "OK"
    for palabras in f.palabras:
        assert svc.PALABRAS_MIN <= palabras <= svc.PALABRAS_MAX
    assert svc.contar_palabras(f.aplicacion) == f.palabras[0]


@pytest.mark.parametrize("compat_n", [0, 1, 2, 3, 5, 12, 20])
@pytest.mark.parametrize("peso", [None, 0.0, 0.005, 0.81, 2.5])
@pytest.mark.parametrize("facil", [True, False])
@pytest.mark.parametrize("desc,codigo", [
    ("STATOR P/RANIRADORA TWLC1256", "TWLC1256"),
    ("MOTOR P/SOLPLADORA TABLI203235", "TABLI203235"),
    ("BOTON P/MOTOSIERRA TG5451816 GASOLINA", "TG5451816"),
    ("CARBON P/TALADRO INALAMBRICO TDLI2001", "TDLI20012LI1"),
    ("PORTAESCOBILLAS", "X1"),
])
def test_rango_en_todas_las_combinaciones(compat_n, peso, facil, desc, codigo):
    codigos = tuple(f"EQ{i}" for i in range(compat_n))
    f = svc.generar_ficha(_entrada(
        descripcion=desc, codigo_equipo=codigo, peso_kg=peso, facil_danar=facil,
        compat_codigos=codigos, compat_repuestos=tuple(f"R{i}-SP" for i in range(compat_n))))
    assert f.advertencias_criticas == [], f.palabras


def test_frase_de_seguridad_segun_el_equipo():
    bateria = svc.generar_ficha(_entrada(descripcion="STATOR P/TALADRO TDLI2001", codigo_equipo="TDLI2001LI1"))
    assert "batería retirada" in bateria.recomendaciones
    gasolina = svc.generar_ficha(_entrada(descripcion="BOTON P/MOTOSIERRA TG5451816"))
    assert "apagado y frío" in gasolina.recomendaciones
    normal = svc.generar_ficha(_entrada())
    assert "desconectado de cualquier fuente de energía" in normal.recomendaciones


def test_modelos_listados_max_3_y_otros():
    f = svc.generar_ficha(_entrada(compat_codigos=("A1", "B2", "C3", "D4", "E5")))
    assert "los modelos TWLC1256, A1, B2 y otros modelos compatibles" in f.aplicacion
    unico = svc.generar_ficha(_entrada(compat_codigos=()))
    assert "el modelo TWLC1256" in unico.aplicacion


def test_campos_valor_orden_y_topes():
    f = svc.generar_ficha(_entrada())
    assert f.campos == [
        ("Modelo compatible", "TWLC1256"), ("Modelo compatible", "TG11512526"),
        ("Modelo compatible", "TG11515026"), ("Número de parte", "AA048S00050"),
        ("Número de parte similar", "TG11512526-SP-33"), ("Número de parte similar", "TG11515026-SP-33"),
        ("Fácil de dañar", "Sí"), ("Unidad", "pzas"), ("Peso", "810 g"),
    ]
    muchos = svc.generar_ficha(_entrada(
        compat_codigos=tuple(f"C{i}" for i in range(30)), compat_repuestos=tuple(f"R{i}" for i in range(30))))
    assert sum(1 for c, _ in muchos.campos if c == "Modelo compatible") == svc.MAX_MODELOS_COMPATIBLES
    assert sum(1 for c, _ in muchos.campos if c == "Número de parte similar") == svc.MAX_PARTES_SIMILARES


def test_peso_y_unidad():
    assert svc.generar_ficha(_entrada(peso_kg=1.5)).campos[-1] == ("Peso", "1.5 kg")
    assert svc.generar_ficha(_entrada(peso_kg=2.0)).campos[-1] == ("Peso", "2 kg")
    cero = svc.generar_ficha(_entrada(peso_kg=0))
    assert cero.campos[-1] == ("Peso", "No especificado")
    assert any("Peso 0" in a for a in cero.advertencias)
    assert svc.generar_ficha(_entrada(unidad="Set")).campos[-2] == ("Unidad", "juego")
    assert svc.generar_ficha(_entrada(facil_danar=False)).campos[-3] == ("Fácil de dañar", "No")


def test_sin_compatibles_en_togroup_avisa_y_no_inventa():
    f = svc.generar_ficha(_entrada(compat_codigos=(), compat_repuestos=()))
    assert any("Sin compatibles en togroup" in a for a in f.advertencias)
    assert [c for c in f.campos if c[0] == "Modelo compatible"] == [("Modelo compatible", "TWLC1256")]
    assert not [c for c in f.campos if c[0] == "Número de parte similar"]


def test_es_determinista():
    assert svc.generar_ficha(_entrada()).a_dict() == svc.generar_ficha(_entrada()).a_dict()


# ---- entrada ------------------------------------------------------------

def test_parsear_tsv_fila_completa_y_encabezado_ignorado():
    encabezado = "Modelo\tDescripción\tParte\tUnidad\tPeso\tFácil\tEquipo\tCompatibles"
    entradas, errores = svc.parsear_tsv(encabezado + "\n" + FILA)
    assert errores == []
    e = entradas[0]
    assert (e.modelo, e.codigo_equipo, e.peso_kg, e.facil_danar) == ("TWLC1256-SP-55", "TWLC1256", 0.81, True)
    assert e.compat_repuestos == ("TWLC1256-SP-55", "TG11512526-SP-33", "TG11515026-SP-33")
    assert e.compat_codigos == ("TWLC1256", "TG11512526", "TG11515026")


def test_parsear_tsv_compatibles_vacio_es_valido():
    fila = "\t".join(["X-SP-1", "SWICTH P/TALADRO TDLI2001", "B1", "set", "0", "No", "TDLI2001;Taladro", ""])
    entradas, errores = svc.parsear_tsv(fila)
    assert errores == [] and entradas[0].compat_codigos == ()
    # 7 columnas (sin la de compatibles) también
    entradas, errores = svc.parsear_tsv("\t".join(["X-SP-1", "SWICTH P/TALADRO TDLI2001", "B1", "set", "0", "No", "TDLI2001;Taladro"]))
    assert errores == [] and len(entradas) == 1


@pytest.mark.parametrize("fila,motivo", [
    ("solo\tdos", "Faltan columnas"),
    ("\t".join(["", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", ""]), "Falta Modelo"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "abc", "Yes", "X1;n", ""]), "Peso no numérico"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "-1", "Yes", "X1;n", ""]), "negativo"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1", "quizá", "X1;n", ""]), "Yes/No"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1", "", "X1;n", ""]), "Falta «Fácil de dañar»"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "nan", "Yes", "X1;n", ""]), "Peso no numérico"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "inf", "Yes", "X1;n", ""]), "Peso no numérico"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1e9", "Yes", "X1;n", ""]), "fuera de rango"),
    ("\t".join(["=CMD()", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", ""]), "fórmula"),
    ("\t".join(["-1", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", ""]), "fórmula"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", "P|-R1|C1"]), "fórmula"),
    ("\t".join(["M", "D P/E X1", "@P", "pcs", "1", "Yes", "X1;n", ""]), "fórmula"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", "", "extra"]), "Sobran columnas"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", "Número de parte|Número de repuesto|Código|OTRA|R1|C1"]), "no empieza por el número de parte"),
    ("\t".join(["M", "D P/E X1", "P", "pcs", "1", "Yes", "X1;n", "P|R1|C1|C2"]), "tantos números de repuesto como códigos"),
])
def test_parsear_tsv_rechaza_filas_malas_sin_completarlas(fila, motivo):
    entradas, errores = svc.parsear_tsv(fila)
    assert entradas == []
    assert motivo in errores[0]["motivo"]


def test_una_fila_mala_no_detiene_a_las_demas_y_repetidos_se_rechazan():
    entradas, errores = svc.parsear_tsv("malo\n" + FILA + "\n" + FILA)
    assert len(entradas) == 1
    assert [e["linea"] for e in errores] == [1, 3]
    assert "repetido" in errores[1]["motivo"]


def test_tope_de_filas():
    with pytest.raises(EntradaInvalida):
        svc.parsear_tsv("\n".join(["x"] * (svc.MAX_FILAS + 2)))


def test_generar_lote_resumen_y_tsv():
    r = svc.generar_lote(FILA + "\nmalo")
    assert r["resumen"] == {"recibidas": 2, "generadas": 1, "rechazadas": 1, "a_revisar": 0}
    fila = r["tsv"].split("\n")
    assert len(fila) == 1
    celdas = fila[0].split("\t")
    assert celdas[0] == "TWLC1256-SP-55"
    assert celdas[4:6] == ["Modelo compatible", "TWLC1256"]
    assert "\n" not in celdas[1] and "\t" not in celdas[1]


def test_celda_entrecomillada_con_saltos_de_linea_como_la_copia_excel():
    modal = MODAL.replace("|", "\n")
    fila = "\t".join(["TWLC1256-SP-55", "STATOR P/RANIRADORA TWLC1256", "AA048S00050", "pcs", "0,81", "Yes",
                     "TWLC1256;Cortadora", f'"{modal}"'])
    entradas, errores = svc.parsear_tsv(fila + "\n" + FILA.replace("TWLC1256-SP-55", "OTRO-SP-1", 1)
                                        .replace("TWLC1256-SP-55|", "OTRO-SP-1|"))
    assert errores == []
    assert entradas[0].peso_kg == 0.81  # coma decimal
    assert entradas[0].compat_codigos == ("TWLC1256", "TG11512526", "TG11515026")
    assert len(entradas) == 2


def test_comillas_sin_cerrar_no_revientan():
    try:
        entradas, errores = svc.parsear_tsv('a\tb\t"sin cerrar')
    except EntradaInvalida:
        return
    assert entradas == [] and errores


def test_motosierra_electrica_no_es_a_gasolina():
    f = svc.generar_ficha(_entrada(descripcion="BOTON P/MOTOSIERRA ELECTRICA TG5451816"))
    assert "desconectado de cualquier fuente de energía" in f.recomendaciones


def test_texto_de_unidad_en_singular_pero_campo_en_pzas():
    f = svc.generar_ficha(_entrada())
    assert "se comercializa por pieza" in f.observaciones
    assert ("Unidad", "pzas") in f.campos


def test_pieza_sin_identificar_es_critica():
    f = svc.generar_ficha(_entrada(descripcion="P/TALADRO X1"))
    assert f.estado == "REVISAR" and any("separar la pieza" in a for a in f.criticas)


def test_partes_similares_sin_duplicados_y_avisos_de_coherencia():
    f = svc.generar_ficha(_entrada(compat_repuestos=("R1", "r1", "R1", "OTRO"), compat_codigos=("ZZ9",)))
    assert [v for c, v in f.campos if c == "Número de parte similar"] == ["R1", "OTRO"]
    assert any("no aparece entre los códigos compatibles" in a for a in f.advertencias)
    assert any("no aparece entre los números de repuesto" in a for a in f.advertencias)


def test_numeracion_por_fila_pegada_y_modelo_corregido_no_es_repetido():
    mala = FILA.replace("0.81", "abc")
    buena = FILA
    entradas, errores = svc.parsear_tsv("\n\n" + mala + "\n\n" + buena)
    assert [e["linea"] for e in errores] == [3]
    assert len(entradas) == 1  # el mismo modelo, ya corregido, no se rechaza como repetido


def test_encabezado_tras_lineas_en_blanco_se_ignora_y_texto_vacio_no_revienta():
    entradas, errores = svc.parsear_tsv("\n\nModelo\tDescripción\n" + FILA)
    assert errores == [] and len(entradas) == 1
    assert svc.parsear_tsv("   \n\n") == ([], [])


def test_exactamente_el_maximo_de_filas_es_valido():
    filas = "\n".join(FILA.replace("TWLC1256-SP-55", f"M{i}-SP-1", 1).replace("TWLC1256-SP-55|", f"M{i}-SP-1|")
                     for i in range(svc.MAX_FILAS))
    entradas, errores = svc.parsear_tsv(filas)
    assert len(entradas) == svc.MAX_FILAS and errores == []
    with pytest.raises(EntradaInvalida):
        svc.parsear_tsv(filas + "\n" + FILA)


def test_un_fallo_inesperado_al_generar_es_error_de_esa_fila(monkeypatch):
    original = svc.generar_ficha
    def falla_una(e):
        if e.modelo == "MALO-SP-1":
            raise RuntimeError("secreto interno")
        return original(e)
    monkeypatch.setattr(svc, "generar_ficha", falla_una)
    malo = FILA.replace("TWLC1256-SP-55", "MALO-SP-1", 1).replace("TWLC1256-SP-55|", "MALO-SP-1|")
    r = svc.generar_lote(FILA + "\n" + malo)
    assert r["resumen"]["generadas"] == 1 and r["resumen"]["rechazadas"] == 1
    assert "secreto" not in str(r["errores"])


# ---- descripción desde ZK ------------------------------------------------

def _fila_sin_desc():
    return FILA.replace("STATOR P/RANIRADORA TWLC1256", "", 1)


def test_descripcion_vacia_sin_resolver_es_error():
    entradas, errores = svc.parsear_tsv(_fila_sin_desc())
    assert entradas == [] and "Falta Descripción" in errores[0]["motivo"]


def test_descripcion_vacia_se_completa_con_el_resolver():
    pedidos = []
    def resolver(modelo):
        pedidos.append(modelo)
        return "  STATOR P/RANIRADORA TWLC1256 "
    entradas, errores = svc.parsear_tsv(_fila_sin_desc(), resolver)
    assert errores == [] and pedidos == ["TWLC1256-SP-55"]
    assert entradas[0].descripcion == "STATOR P/RANIRADORA TWLC1256"


def test_el_resolver_no_se_usa_si_la_descripcion_viene_pegada():
    def resolver(modelo):
        raise AssertionError("no debía consultarse")
    entradas, errores = svc.parsear_tsv(FILA, resolver)
    assert errores == [] and entradas[0].descripcion == "STATOR P/RANIRADORA TWLC1256"


def test_el_motivo_del_resolver_llega_como_error_de_fila():
    def resolver(modelo):
        raise EntradaInvalida("ambiguo en ZK")
    entradas, errores = svc.parsear_tsv(_fila_sin_desc() + "\n" + FILA.replace("TWLC1256-SP-55", "B-SP-1", 1).replace("TWLC1256-SP-55|", "B-SP-1|"), resolver)
    assert errores[0]["motivo"] == "ambiguo en ZK" and len(entradas) == 1


def test_resolver_que_devuelve_vacio_es_error():
    entradas, errores = svc.parsear_tsv(_fila_sin_desc(), lambda m: "  ")
    assert entradas == [] and "vacía" in errores[0]["motivo"]


def test_generar_lote_pasa_el_resolver():
    r = svc.generar_lote(_fila_sin_desc(), lambda m: "STATOR P/RANIRADORA TWLC1256")
    assert r["resumen"]["generadas"] == 1 and r["fichas"][0]["descripcion"] == "STATOR P/RANIRADORA TWLC1256"
