"""Fichas técnicas de otras marcas, ni TOTAL ni JADEVER (2026-12-03,
docs/FICHAS_OTRAS_MARCAS.md): sin scraping de TOGroup. Las fuentes son una nota de
texto libre y las fotos de CCA que escoge el administrador, UNA por producto y por
packing.

- La nota, el peso, la medida y lo escogido viven en la base auxiliar
  (`fichas_otras_marcas`), nunca en la carpeta de captura.
- Las fotos de otro packing se usan prestadas, solo para la ficha: nunca se copian
  (pintarían de verde el modelo y saldrían en los informes del packing nuevo).
- La IA recibe SOLO lo escogido, en PDF dentro de `BIGDATA/FICHAS_OTRAS_MARCAS/<lote>`,
  que no es una captura (ver `foto_fuentes_service.listar_capturas`).

Nunca toca el XLSM ni el ZK: deja un lote listo en la cola de siempre.
"""
from __future__ import annotations

import io
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import (
    avance_service, copilot_bridge_service, excel_reader, history_db, pending_flags, product_service,
    togroup_attachment_service as attachments, togroup_pipeline_service as pipeline, togroup_prompt_templates,
    zk_consulta_service,
)
from app.services import control_packing_service as control
from app.services import foto_fuentes_service as ff
from app.utils.normalization import normalize_modelo

#: Las que sí se scrapean en TOGroup: siguen en la otra pestaña.
MARCAS_TOGROUP = {"TOTAL", "JADEVER"}
#: Producto, Manual y Especificaciones, en el orden de la pantalla.
TIPOS = ("ALLI", "MAN", "ESPEC")
#: `v` de un manual importado como PDF: no tiene fotos que escoger una por una.
PDF = "pdf"
MAX_NOTA = 20_000
_LOCK_ENVIO = threading.Lock()

Leer = Callable[[Path], dict]


class FichaOtrasMarcasError(DomainError):
    codigo = "FICHA_OTRAS_MARCAS_INVALIDA"
    status_code = 422


def _root(settings: Settings, packing_id: str, modelo: str) -> Path:
    return settings.BIGDATA_DIR / "PACKING" / packing_id / modelo


def _con_memoria(leer: Leer) -> Leer:
    """Una lectura por carpeta y por pedido: los tres grupos salen de la misma."""
    visto: dict[Path, dict] = {}

    def _leer(root: Path) -> dict:
        if root not in visto:
            visto[root] = leer(root)
        return visto[root]

    return _leer


def _grupos(settings: Settings, packing_id: str, modelo: str, fila: Any, leer: Leer) -> dict[str, list[dict]]:
    """Las fotos de cada grupo: las de este packing y las prestadas, con su `escogida`.
    Se escogen por versión, no por posición: si CCA reordena, sigue siendo la misma foto;
    si la cambia o la borra, deja de estar escogida."""
    escogidas = json.loads(fila["fotos_json"]) if fila else {}
    prestados = json.loads(fila["prestados_json"]) if fila else {}
    grupos: dict[str, list[dict]] = {}
    for tipo in TIPOS:
        marcadas = {(e["p"], e["v"]) for e in escogidas.get(tipo, [])}
        fotos = []
        for p in (packing_id, *prestados.get(tipo, [])):
            estado = leer(_root(settings, p, modelo))[tipo]
            versiones = [PDF] if estado["importado"] else estado["versiones"]
            fotos += [{"packing_id": p, "indice": i, "v": v, "escogida": (p, v) in marcadas}
                      for i, v in enumerate(versiones) if v]
        grupos[tipo] = fotos
    return grupos


def _faltan(nota: str, grupos: dict[str, list[dict]]) -> list[str]:
    faltan = []
    if not nota.strip() and not any(f["escogida"] for f in grupos["ESPEC"]):
        faltan.append("nota o foto de especificaciones")
    if not any(f["escogida"] for f in grupos["ALLI"]):
        faltan.append("foto de producto")
    return faltan


def _motivo_sin_ficha(bd, clave: str) -> Optional[str]:
    """`None` = ya tiene ficha."""
    posicion = bd.index_modelo.get(clave)
    if posicion is None:
        return "NO_ESTA"
    producto = product_service.row_to_product(bd.rows[posicion], bd.column_map)
    banderas = pending_flags.evaluar(producto, avance_service.calcular_avance_propuesto(producto))
    return "SIN_ESPECIFICACIONES" if "sin_especificaciones" in banderas else None


def _estado(item: Any, faltan: list[str]) -> str:
    """FALTA | LISTO_PARA_ENVIAR | EN_IA | DECIDE | LISTA | ERROR."""
    estado = item["estado"] if item is not None else None
    if estado == "ESPERANDO_AUDITORIA":
        return "DECIDE"
    if estado == "LISTO":
        return "LISTA"
    if estado in pipeline._ESTADOS_ITEM_ACTIVOS and (estado != "ESPERANDO_COPILOT" or item["copilot_queue_enabled"]):
        return "EN_IA"
    if estado in ("ERROR", "ERROR_REQUIERE_REVISION"):
        return "ERROR"
    return "FALTA" if faltan else "LISTO_PARA_ENVIAR"


def packings(settings: Settings) -> list[dict]:
    """Los packings que CCA terminó de revisar, del más nuevo al más viejo."""
    return [
        {k: f[k] for k in ("packing_id", "prefijo", "numero", "emp", "proveedor", "fecha_descarga")}
        for f in control.tablero(settings) if f["estado"] == "Revisado CC" and f["en_sistema"]
    ]


def lista(settings: Settings, prefijo: str, numero: int) -> dict[str, Any]:
    """Los modelos sin ficha de otras marcas de un packing, con fotos de CCA."""
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    cache = zk_consulta_service.get_consulta_cache(settings)
    bd = excel_reader.get_bd_productos_cache(settings)
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = {f["modelo"].upper(): f for f in conn.execute(
            "SELECT * FROM fichas_otras_marcas WHERE packing_id = ?", (packing_id,))}
        items = {clave: history_db.get_togroup_batch_item(conn, f["batch_id"], ff._modelo_zk(f["modelo"]))
                 for clave, f in filas.items() if f["batch_id"]}
    leer = _con_memoria(ff._estado_red)
    modelos, sin_fotos, de_togroup, con_ficha = [], [], 0, 0
    for modelo, _es_new in ff.listar_modelos_packing_con_new(settings, prefijo, numero, solo_new=False):
        if ff._es_repuesto_zk(cache, modelo):
            continue
        campos = zk_consulta_service.lookup(cache, ff._modelo_zk(modelo)).campos
        marca = (campos["marca"].valor or "").strip()
        if marca.upper() in MARCAS_TOGROUP:
            de_togroup += 1
            continue
        motivo = _motivo_sin_ficha(bd, normalize_modelo(ff._modelo_zk(modelo)).normalized)
        if motivo is None:
            con_ficha += 1
            continue
        estado_captura = leer(_root(settings, packing_id, modelo))
        if not any(estado_captura[t]["fotos"] or estado_captura[t]["importado"] for t in TIPOS):
            sin_fotos.append(modelo)
            continue
        fila, item = filas.get(modelo.upper()), items.get(modelo.upper())
        faltan = _faltan(fila["nota"] if fila else "", _grupos(settings, packing_id, modelo, fila, leer))
        modelos.append({
            "modelo": modelo, "marca": marca or None, "sku": campos["sku"].valor,
            "descripcion": campos["descripcion"].valor, "motivo": motivo, "faltan": faltan,
            "estado": _estado(item, faltan), "batch_id": fila["batch_id"] if fila else None,
            # EN_IA es «ya enviado»: en la cola todavía espera su turno.
            "en_cola": item is not None and item["estado"] in ("ESPERANDO_COPILOT", "LISTA_PARA_REANUDAR"),
            "error": (item["copilot_error"] or item["observacion_resolucion"]) if item is not None else None,
        })
    return {"packing_id": packing_id, "prefijo": prefijo, "numero": numero, "modelos": modelos,
            "sin_fotos": sin_fotos, "de_togroup": de_togroup, "con_ficha": con_ficha}


def _medido_por_cca(root: Path, leer: Leer) -> dict[str, Optional[str]]:
    m = leer(root)["medidas"]
    peso = m.get("peso_kg")
    cajas = [c["medidas"] for c in m.get("cajas") or [] if c.get("medidas")]  # viene en varias: todas las medidas
    return {"peso": f"{peso:g}" if peso else None, "medida": m.get("medidas") or " / ".join(cajas) or None}


def detalle(settings: Settings, prefijo: str, numero: int, modelo: str) -> dict[str, Any]:
    """Todo lo de un modelo en un packing. Lee la carpeta al momento (nunca lo último leído)."""
    packing_id, modelo = ff._packing_carpeta_id(prefijo, numero), ff._validar_modelo(modelo)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_ficha_otras_marcas(conn, packing_id, modelo)
    leer = _con_memoria(ff._estado_capturas)
    grupos = _grupos(settings, packing_id, modelo, fila, leer)
    cca = _medido_por_cca(_root(settings, packing_id, modelo), leer)
    nota = fila["nota"] if fila else ""
    return {
        "packing_id": packing_id, "modelo": modelo, "nota": nota,
        **{k: fila[k] if fila and fila[k] is not None else cca[k] or "" for k in ("peso", "medida")},
        "medido_por_cca": cca, "grupos": grupos, "faltan": _faltan(nota, grupos),
        "anteriores": _anteriores(settings, packing_id, modelo),
        "batch_id": fila["batch_id"] if fila else None,
    }


def _anteriores(settings: Settings, packing_id: str, modelo: str) -> list[dict]:
    """Los otros packings donde este modelo tiene fotos o nota, del más nuevo al más viejo."""
    leer = _con_memoria(ff._estado_red)
    with history_db.session(settings.META_DB_PATH) as conn:
        notas = {f["packing_id"]: f["nota"] for f in conn.execute(
            "SELECT packing_id, nota FROM fichas_otras_marcas WHERE modelo = ? AND packing_id <> ?",
            (modelo, packing_id))}
    carpetas = {r.parent.name for r in ff._indice_capturas_packing(settings).get(modelo.upper(), [])}
    salida = []
    for otro in (carpetas | set(notas)) - {packing_id}:
        if control._partes(otro) is None:
            continue
        estado = leer(_root(settings, otro, modelo))
        fotos = {t: 1 if estado[t]["importado"] else estado[t]["fotos"] for t in TIPOS}
        nota = notas.get(otro, "")
        if nota.strip() or any(fotos.values()):
            salida.append({"packing_id": otro, "nota": nota, "fotos": fotos})
    return sorted(salida, key=lambda a: control._partes(a["packing_id"]), reverse=True)


def guardar(
    settings: Settings, prefijo: str, numero: int, modelo: str, *, usuario: str,
    nota: Optional[str] = None, peso: Optional[str] = None, medida: Optional[str] = None,
    fotos: Optional[dict[str, list[dict[str, str]]]] = None,
) -> dict[str, str]:
    """Guarda SOLO lo que llega (la nota y las fotos se guardan por separado)."""
    # ponytail: gana el último guardado; si dos personas editan a la vez el mismo modelo
    # hará falta una versión por fila.
    packing_id, modelo = ff._packing_carpeta_id(prefijo, numero), ff._validar_modelo(modelo)
    campos: dict[str, Any] = {k: v for k, v in (("nota", nota), ("peso", peso), ("medida", medida)) if v is not None}
    with history_db.session(settings.META_DB_PATH) as conn:
        if fotos is not None:
            fila = history_db.get_ficha_otras_marcas(conn, packing_id, modelo)
            actuales = json.loads(fila["fotos_json"]) if fila else {}
            actuales.update({t: [{"p": f["p"], "v": f["v"]} for f in fotos[t]] for t in TIPOS if t in fotos})
            campos["fotos_json"] = json.dumps(actuales)
        ahora = pipeline._now()
        if campos:
            history_db.guardar_ficha_otras_marcas(conn, packing_id, modelo, usuario=usuario, ahora=ahora, **campos)
    return {"guardado_en": ahora}


def traer(
    settings: Settings, prefijo: str, numero: int, modelo: str, *, usuario: str, desde: str,
    grupos: list[str], con_nota: bool, reemplazar_nota: bool = False,
) -> dict[str, Any]:
    """«Usar un packing anterior»: copia la nota (debajo de la mía o en su lugar) y toma
    prestadas, ya escogidas, las fotos de los grupos elegidos. No copia ningún archivo."""
    packing_id, modelo = ff._packing_carpeta_id(prefijo, numero), ff._validar_modelo(modelo)
    if control._partes(desde) is None or desde == packing_id:
        raise FichaOtrasMarcasError("Ese packing no se puede usar.")
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_ficha_otras_marcas(conn, packing_id, modelo)
        vieja = history_db.get_ficha_otras_marcas(conn, desde, modelo)
        campos: dict[str, Any] = {}
        if con_nota and vieja is not None and vieja["nota"].strip():
            mia = fila["nota"].rstrip() if fila else ""
            nota = vieja["nota"] if reemplazar_nota or not mia.strip() else f"{mia}\n\n{vieja['nota']}"
            if len(nota) > MAX_NOTA:
                raise FichaOtrasMarcasError("Las dos notas juntas son demasiado largas.")
            campos["nota"] = nota
        fotos = json.loads(fila["fotos_json"]) if fila else {}
        prestados = json.loads(fila["prestados_json"]) if fila else {}
        estado = ff._estado_capturas(_root(settings, desde, modelo))
        for tipo in (t for t in TIPOS if t in grupos):
            versiones = [PDF] if estado[tipo]["importado"] else [v for v in estado[tipo]["versiones"] if v]
            if not versiones:
                continue
            prestados[tipo] = [*(p for p in prestados.get(tipo, []) if p != desde), desde]
            fotos[tipo] = [*(f for f in fotos.get(tipo, []) if f["p"] != desde),
                           *({"p": desde, "v": v} for v in versiones)]
        campos.update(fotos_json=json.dumps(fotos), prestados_json=json.dumps(prestados))
        history_db.guardar_ficha_otras_marcas(
            conn, packing_id, modelo, usuario=usuario, ahora=pipeline._now(), **campos)
    return detalle(settings, prefijo, numero, modelo)


# --- Envío a la IA -----------------------------------------------------------

def _peso_texto(valor: str) -> Optional[str]:
    """"2.1" -> "2,1 kg" (mismo formato que deja el scraping); otro texto queda tal cual."""
    try:
        n = ff._numero_positivo(valor, "peso")
    except ff.FotoFuenteError:
        return valor.strip()
    return None if n is None else f"{n:g} kg".replace(".", ",")


def _medida_texto(valor: str) -> Optional[str]:
    """"28 x 24 x 8" -> "28x24x8 cm"; otro texto queda tal cual."""
    try:
        m = ff._texto_medidas(valor)
    except ff.FotoFuenteError:
        return valor.strip()
    return None if m is None else f"{m} cm".replace(" x ", "x").replace(".", ",")


def _pdf_de_grupo(settings: Settings, modelo: str, tipo: str, fotos: list[dict], carpeta: Path) -> Path:
    """Un PDF con las fotos escogidas, en orden. Página por página: 40 fotos a la vez en
    memoria pesarían cientos de MB."""
    salida = PdfWriter()
    for f in fotos:
        root = _root(settings, f["packing_id"], modelo)
        if f["v"] == PDF:
            salida.append(PdfReader(str(ff._pdf_destino(root, modelo, tipo))))
            continue
        originales = ff._fotos(root, tipo)
        ruta = ff._ruta_mostrar(root, tipo, originales[f["indice"]]) if f["indice"] < len(originales) else None
        if ff._version_foto(ruta) != f["v"]:
            raise FichaOtrasMarcasError("Una foto escogida acaba de cambiar: vuelve a escogerla.")
        img = ff._a_rgb(Image.open(ruta))
        img.thumbnail((ff._LADO_MAX_PDF_EQUIPO, ff._LADO_MAX_PDF_EQUIPO))
        pagina = io.BytesIO()
        img.save(pagina, "PDF", resolution=150)
        salida.append(pagina)
    buf = io.BytesIO()
    salida.write(buf)
    destino = carpeta / f"{modelo}_{tipo}.pdf"
    ff._reemplazar(destino, buf.getvalue())
    return destino


def _fuente(settings: Settings, pdf: Optional[Path], modelo: str, tipo: str) -> dict[str, Any]:
    """Misma forma que las de `togroup_pipeline_service.construir_fuentes`."""
    return {
        "encontrada": pdf is not None, "nombre_archivo": pdf.name if pdf else None,
        "ruta_relativa": str(pdf.relative_to(settings.BIGDATA_DIR)) if pdf else None,
        "observacion": "OK" if pdf else "No se escogieron fotos.", "tipo": "pdf" if pdf else None,
        "tamano_bytes": pdf.stat().st_size if pdf else None,
        "sha256": attachments.hash_archivo(pdf) if pdf else None,
        "cantidad_paginas": len(PdfReader(str(pdf)).pages) if pdf else None,
        "regla_seleccion": f"MODELO_{tipo}.pdf", "origen": attachments.ORIGEN_BIGDATA,
    }


def _armar_fuentes(settings: Settings, d: dict[str, Any], info: dict[str, Any], batch_id: str) -> dict[str, Any]:
    modelo, modelo_zk = d["modelo"], ff._modelo_zk(d["modelo"])
    carpeta = settings.BIGDATA_DIR / "FICHAS_OTRAS_MARCAS" / batch_id
    pdfs = {}
    for tipo in TIPOS:
        escogidas = [f for f in d["grupos"][tipo] if f["escogida"]]
        pdfs[tipo] = _pdf_de_grupo(settings, modelo, tipo, escogidas, carpeta) if escogidas else None
    peso, medida = _peso_texto(d["peso"]), _medida_texto(d["medida"])
    lineas = [linea.strip() for linea in d["nota"].splitlines() if linea.strip()]
    if peso:
        lineas.append(f"Peso confirmado: {peso}")
    if medida:
        lineas.append(f"Medida confirmada: {medida}")
    if pdfs["ESPEC"]:
        lineas.append(f"{pipeline._ESPEC_NOTA_PDF} del producto (ESPEC): léelo como fuente técnica principal.")
    return {
        "tipo_ficha": pipeline.TIPO_FICHA_OTRAS_MARCAS, "packing_id": d["packing_id"],
        "modelo": modelo_zk, "sku_ingresado": info["sku"], "descripcion": info["descripcion"],
        "especificaciones": lineas, "observaciones_calidad": [], "medida": medida, "peso": peso,
        "imagen": _fuente(settings, pdfs["ALLI"], modelo, "ALLI"),
        "manual": _fuente(settings, pdfs["MAN"], modelo, "MAN"),
        "espec": _fuente(settings, pdfs["ESPEC"], modelo, "ESPEC"),
        "observaciones": [] if info["descripcion"] else ["Sin descripción en ZK_ORDENAMIENTO.xlsx (TOTAL_ZK.NOMBRE)."],
        "texto_tecnico": {"encontrado": bool(lineas), "archivo_origen": f"Nota del packing {d['packing_id']}",
                          "hoja": None, "modelo_usado": modelo_zk, "cantidad_lineas": len(lineas)},
        "descripcion_fuente": {"encontrada": bool(info["descripcion"]), "origen": "ZK_ORDENAMIENTO.xlsx",
                               "campo": "TOTAL_ZK.NOMBRE", "valor": info["descripcion"]},
        "medida_fuente": {"archivo_origen": "Control Packing UL", "columna": None, "valor": medida},
        "peso_fuente": {"archivo_origen": "Control Packing UL", "columna": None, "valor": peso},
    }


def enviar(settings: Settings, prefijo: str, numero: int, modelos: list[str], *, usuario: str) -> dict[str, Any]:
    """Arma UN lote con los modelos que estén completos y lo pone en la cola de la IA.
    Uno incompleto, o que ya está en la IA, se omite con su motivo."""
    with _LOCK_ENVIO:  # un doble clic nunca arma dos lotes del mismo modelo
        return _enviar(settings, prefijo, numero, modelos, usuario)


def _enviar(settings: Settings, prefijo: str, numero: int, modelos: list[str], usuario: str) -> dict[str, Any]:
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    if packing_id not in {p["packing_id"] for p in packings(settings)}:
        raise FichaOtrasMarcasError(f"CCA todavía no termina de revisar el packing {packing_id}.")
    disponibles = {m["modelo"].upper(): m for m in lista(settings, prefijo, numero)["modelos"]}
    batch_id, ahora = uuid.uuid4().hex, pipeline._now()
    version = togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA
    listos: dict[str, dict[str, Any]] = {}
    omitidos: list[dict[str, str]] = []
    for pedido in dict.fromkeys(modelos):
        info = disponibles.get(pedido.upper())
        motivo = None
        if info is None:
            motivo = "Ya no está entre los modelos sin ficha de este packing."
        elif info["estado"] == "EN_IA":
            motivo = "Ya está en la IA."
        elif info["estado"] == "DECIDE":
            # La IA no toma nada más hasta que se responda (`reservado_para`): reenviarlo
            # lo dejaría esperando en la cola.
            motivo = "Primero responde lo que preguntó la IA."
        else:
            d = detalle(settings, prefijo, numero, info["modelo"])
            if d["faltan"]:
                motivo = "Falta " + " y ".join(d["faltan"]) + "."
        if motivo is None:
            try:
                fuentes = _armar_fuentes(settings, d, info, batch_id)
                pipeline.construir_prompt_determinista(settings, fuentes, version=version)
                listos[info["modelo"]] = fuentes
            except FichaOtrasMarcasError as exc:
                motivo = str(exc)
            except Exception:  # noqa: BLE001 -- foto o PDF ilegible, red caída: este modelo no se envía
                motivo = "No se pudieron preparar sus fotos. Vuelve a intentarlo."
        if motivo is not None:
            omitidos.append({"modelo": pedido, "motivo": motivo})
    if not listos:
        raise FichaOtrasMarcasError("; ".join(f"{o['modelo']}: {o['motivo']}" for o in omitidos) or "Nada que enviar.")
    codigos = [f["modelo"] for f in listos.values()]
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario=usuario, creado_at=ahora,
            codigos_json=json.dumps(codigos, ensure_ascii=False), modo="otras_marcas",
            packing_prefix=prefijo, packing_numero=numero, workers_copilot=1, estado="ESPERANDO_COPILOT",
            paso_actual=f"Otras marcas: nota y fotos escogidas del packing {packing_id} (sin scraping).",
            error=None, instance_token=pipeline.INSTANCE_TOKEN, backend_pid=os.getpid(),
            heartbeat_at=ahora, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, batch_id, [
            {"codigo_ingresado": c, "modelo_resuelto": c, "estado": "ESPERANDO_COPILOT",
             "observacion_resolucion": None, "actualizado_at": ahora} for c in codigos
        ])
        for modelo, fuentes in listos.items():
            history_db.update_togroup_batch_item(
                conn, batch_id, fuentes["modelo"], medida=fuentes["medida"], peso=fuentes["peso"],
                prompt_preparado=1, fuentes_json=json.dumps(fuentes, ensure_ascii=False),
                prompt_version=version, preparado_en=ahora, actualizado_at=ahora,
            )
            history_db.guardar_ficha_otras_marcas(
                conn, packing_id, modelo, usuario=usuario, ahora=ahora, batch_id=batch_id)
    encolados = copilot_bridge_service.encolar_items(settings, batch_id, codigos)
    omitidos += [{"modelo": c, "motivo": r["motivo"]} for c, r in encolados.items() if not r["encolado"]]
    return {"batch_id": batch_id, "enviados": sum(r["encolado"] for r in encolados.values()), "omitidos": omitidos}
