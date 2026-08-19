"""Categorías C y D (Etapa 3): alta simulada e híbrido. Integración de solo
lectura sobre BD_PRODUCTOS/ZK reales. Ninguna prueba escribe en el Excel; el
producto "nuevo" usado aquí es ficticio y se marca claramente como tal, nunca
se guarda ni se agrega al libro."""
from __future__ import annotations

from tests.conftest import product_to_full_row

from app.models.audit import AuditPreviewRequest
from app.services import audit_service
from app.services.product_service import get_by_modelo

FICTICIO = {
    "modelo": "ZZZ-PRUEBA-FICTICIA-9999",
    "sku": "999999999",
    "descripcion": "PRODUCTO FICTICIO SOLO PARA PRUEBA -- NO ES REAL",
    "marca": "PRUEBA",
    "lnegocio": "AUTOPARTES",
    "aplicacion": "Aplicacion de prueba",
    "recomendaciones": "Recomendacion de prueba",
    "observaciones": "Obs de prueba",
    "campo1": "Voltaje",
    "valor1": "220V",
}


# --- C. Alta simulada -----------------------------------------------------

def test_producto_nuevo_valido_pero_bloqueado_por_vigente(settings):
    """Un Modelo ficticio nunca está en ZK -> VIGENTE no determinable -> bloqueante,
    tal como exige la regla confirmada (nunca inventar VIGENTE)."""
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[FICTICIO]))
    d = resp.detalle[0]
    assert d.clasificacion == "NUEVO"
    assert d.puede_guardarse is False
    assert any("VIGENTE" in e for e in d.errores)


def test_modelo_existente_es_rechazado_en_add(settings):
    product, _ = get_by_modelo(settings, "241208")
    fila = product_to_full_row(product)
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    d = resp.detalle[0]
    assert d.clasificacion == "EXISTENTE"
    assert d.puede_guardarse is False
    assert any("no admite productos existentes" in e for e in d.errores)


def test_sku_existente_modelo_nuevo_es_conflictivo(settings):
    fila = dict(FICTICIO)
    fila["sku"] = "10006"  # SKU real de un producto existente distinto
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    assert resp.detalle[0].clasificacion == "CONFLICTIVO"


def test_modelo_vacio_es_invalido(settings):
    fila = dict(FICTICIO)
    fila["modelo"] = None
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    assert resp.detalle[0].clasificacion == "INVALIDO"


def test_sku_vacio_es_invalido(settings):
    fila = dict(FICTICIO)
    fila["sku"] = None
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    assert resp.detalle[0].clasificacion == "INVALIDO"


def test_campo_sin_valor_bloquea_alta(settings):
    fila = dict(FICTICIO)
    fila["campo2"] = "Potencia"
    fila["valor2"] = None
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    d = resp.detalle[0]
    assert d.puede_guardarse is False
    assert any("Campo2" in e for e in d.errores)


def test_valor_sin_campo_bloquea_alta(settings):
    fila = dict(FICTICIO)
    fila["campo2"] = None
    fila["valor2"] = "1300 W"
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    d = resp.detalle[0]
    assert d.puede_guardarse is False
    assert any("Valor2" in e for e in d.errores)


def test_sin_especificaciones_bloquea_alta(settings):
    fila = {k: v for k, v in FICTICIO.items() if k not in ("campo1", "valor1")}
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[fila]))
    d = resp.detalle[0]
    assert d.puede_guardarse is False


def test_n_orden_consecutivo_en_lote_de_altas(settings):
    f1 = dict(FICTICIO, modelo="ZZZ-PRUEBA-A", sku="900000001")
    f2 = dict(FICTICIO, modelo="ZZZ-PRUEBA-B", sku="900000002")
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[f1, f2]))
    n1 = resp.detalle[0].n_orden_propuesto
    n2 = resp.detalle[1].n_orden_propuesto
    assert n1 is not None and n2 is not None
    num1 = int(n1.split(" ")[0])
    num2 = int(n2.split(" ")[0])
    assert num2 == num1 + 1


def test_avance_y_ft_web_se_calculan_para_producto_nuevo(settings):
    resp = audit_service.preview_add(settings, AuditPreviewRequest(filas=[FICTICIO]))
    d = resp.detalle[0]
    assert d.avance_propuesto is not None
    assert d.ft_web_propuesto in ("SI", "NO", "")


# --- D. Híbrido -------------------------------------------------------------

def test_hibrido_lote_mixto_completo(settings):
    """Un solo lote con TODAS las categorías de la sección 20 del encargo."""
    p1, _ = get_by_modelo(settings, "241208")   # EXISTENTE sin cambios
    p2, _ = get_by_modelo(settings, "AEGC-8802")  # EXISTENTE con 1 cambio real, bloqueado por su error historico
    fila_existente_sin_cambios = product_to_full_row(p1)
    fila_existente_con_error = product_to_full_row(p2)
    fila_existente_con_error["marca"] = f"{p2.marca} (editada en la prueba)"
    fila_nueva = dict(FICTICIO)
    fila_conflicto = {"modelo": "241208", "sku": "11169"}  # Modelo real + SKU de otro producto real
    fila_duplicada = dict(fila_nueva)  # mismo Modelo/SKU que fila_nueva -> DUPLICADO_EN_CARGA
    fila_invalida = {"modelo": None, "sku": "123"}

    resp = audit_service.preview_hybrid(settings, AuditPreviewRequest(
        filas=[fila_existente_sin_cambios, fila_existente_con_error, fila_nueva,
               fila_conflicto, fila_duplicada, fila_invalida],
        usuario="prueba-etapa3",
    ))

    clasificaciones = [d.clasificacion for d in resp.detalle]
    assert clasificaciones[0] == "SIN_CAMBIOS"
    assert clasificaciones[1] == "EXISTENTE"
    assert clasificaciones[2] == "NUEVO"
    assert clasificaciones[3] == "CONFLICTIVO"
    assert clasificaciones[4] == "DUPLICADO_EN_CARGA"
    assert clasificaciones[5] == "INVALIDO"
    assert resp.resumen.puede_guardarse is False
    assert resp.manifest.status == "PREVIEW"
    assert resp.manifest.mode == "HYBRID"


def test_hibrido_no_escribe_nada(settings):
    """El manifest de un preview nunca lleva hash 'despues' -- no hubo escritura."""
    resp = audit_service.preview_hybrid(settings, AuditPreviewRequest(filas=[FICTICIO]))
    assert resp.manifest.source_hash_after is None
    assert resp.manifest.backup_path is None
    assert resp.manifest.temporary_path is None
