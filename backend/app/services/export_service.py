"""Exportación de productos a un `.xlsx` NUEVO (fase 2026-08-25).

Qué NO hace este módulo, y conviene decirlo primero
---------------------------------------------------
No toca el XLSM maestro. Ni lo abre para escribir, ni lo copia, ni lo
reserializa. Construye un libro **desde cero** con `openpyxl` y devuelve sus
bytes. La prohibición de `openpyxl.save()` de CLAUDE.md aplica al XLSM
productivo; crear un paquete nuevo en memoria es otra cosa y no comparte
ningún camino de código con el escritor XML.

El conjunto se reconstruye en el SERVIDOR
-----------------------------------------
El cliente envía *qué* quiere (unos Modelos, o unos filtros), nunca *los
datos*. Aceptar 500 productos completos del navegador como autoridad
permitiría exportar filas que el usuario nunca vio o que ya no existen. Aquí
se resuelve todo contra la caché del libro real y se rechaza cualquier
identificador que no exista.

Fórmulas: el punto de seguridad no obvio
----------------------------------------
`openpyxl` convierte en FÓRMULA cualquier cadena que empiece por `=`
(comprobado: `"=1+1"` sale como `<f>1+1</f>`). Un Modelo o una Descripción que
empiece por `=` produciría un archivo con fórmulas, que es justo lo que este
proyecto no permite. Por eso TODA celda se escribe por `_texto()`, que fuerza
`data_type = "s"`, y el resultado se verifica: cero `<f>` en la salida o no se
entrega el archivo.
"""
from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from app.core.config import Settings
from app.core.exceptions import DomainError, ProductNotFoundError, TooManyItemsError
from app.services import export_signature, integrity_service
from app.services.excel_reader import BDProductosCache, get_bd_productos_cache
from app.utils.column_mapping import ColumnMap
from app.utils.editable_columns import CALCULATED_LOGICAL_NAMES, build_logical_to_header
from app.utils.normalization import is_blank, normalize_modelo

HOJA_PRODUCTOS = "PRODUCTOS"
HOJA_INSTRUCCIONES = "INSTRUCCIONES"
HOJA_METADATA = "GTG_METADATA"

#: Versión del FORMATO del archivo exportado. La lee el importador para saber
#: si entiende lo que le llega.
SCHEMA_VERSION = "1"
#: Versión de las REGLAS de negocio con las que se calcularon CJ/CK/CL.
#: Cambiarla obliga a revisar una reimportación antigua con más cuidado.
RULES_VERSION = "2026-08-25"
CODE_VERSION = "gtg-bidata/export/1"

#: Colores por grupo (sección 23). Discretos: el archivo es para trabajar, no
#: para mirarlo. El morado de las calculadas es el único que grita.
_RELLENOS = {
    "identificacion": PatternFill("solid", fgColor="E8EEF7"),
    "clasificacion": PatternFill("solid", fgColor="EAF3EA"),
    "textos": PatternFill("solid", fgColor="FBF3E4"),
    "especificaciones": PatternFill("solid", fgColor="F2F2F2"),
    "caracteristicas": PatternFill("solid", fgColor="F7EDF7"),
    "calculadas": PatternFill("solid", fgColor="D9C2E9"),
}
_ANCHOS_LARGOS = {"descripcion", "aplicacion", "recomendaciones", "observaciones"}


class ExportError(DomainError):
    codigo = "EXPORTACION_INVALIDA"
    status_code = 400


@dataclass
class ExportResult:
    export_id: str
    file_name: str
    contenido: bytes
    total_rows: int
    manifiesto: dict[str, Any]
    filas_registro: list[dict[str, Any]]


# --------------------------------------------------------------------------
# Escritura de celdas
# --------------------------------------------------------------------------

def _texto(ws: Worksheet, fila: int, columna: int, valor: Any):
    """ÚNICO punto por el que se escribe una celda de datos.

    Fuerza `data_type = "s"` DESPUÉS de asignar: sin esto, `openpyxl` mira la
    cadena y decide por su cuenta que `"=1+1"` es una fórmula. También fija el
    formato `@` (texto), que es lo que impide que Excel convierta `0099` en 99
    o `8100B-S/24` en una fecha al abrirlo.
    """
    celda = ws.cell(row=fila, column=columna)
    celda.value = "" if valor is None else str(valor)
    celda.data_type = "s"
    celda.number_format = "@"
    return celda


def _grupo_de(logical: str) -> str:
    if logical in CALCULATED_LOGICAL_NAMES:
        return "calculadas"
    if logical in {"modelo", "sku", "descripcion"}:
        return "identificacion"
    if logical in {"marca", "codigo_familia", "familia", "codigo_subfamilia", "subfamilia", "lnegocio", "orden"}:
        return "clasificacion"
    if logical in {"aplicacion", "recomendaciones", "observaciones"}:
        return "textos"
    if logical.startswith("carac") or logical.startswith("valorpunto"):
        return "caracteristicas"
    return "especificaciones"


# --------------------------------------------------------------------------
# Resolución del conjunto autorizado
# --------------------------------------------------------------------------

def _resolver_seleccionados(
    settings: Settings, cache: BDProductosCache, modelos: list[str],
) -> tuple[list[tuple[str, Any]], list[str]]:
    """Un Modelo -> ("bd", posición en `cache.rows`) si está en BD_PRODUCTOS.
    Si no, se prueba ZK_ORDENAMIENTO.xlsx (ALTA DESDE ZK): si resuelve a una
    única coincidencia, ("zk", {encabezado: valor}) con los 10 campos que ZK
    conoce -- una fila NUEVA en la MISMA exportación, nunca en una aparte. Un
    Modelo que no aparece en ninguno de los dos se agrega a `faltantes`, en el
    ORDEN pedido y sin repetir: nunca se elige ni se inventa nada, y nunca se
    exporta "lo que sí se encontró" en silencio.
    """
    from app.services import add_from_zk_service  # import local: evita un ciclo

    logical_a_header = build_logical_to_header(cache.column_map)
    origenes: list[tuple[str, Any]] = []
    faltantes: list[str] = []
    vistos: set[str] = set()
    for modelo in modelos:
        clave = normalize_modelo(modelo).normalized
        if clave in vistos:
            continue
        vistos.add(clave)
        pos = cache.index_modelo.get(clave)
        if pos is not None:
            origenes.append(("bd", pos))
            continue
        resultado = add_from_zk_service.resolver_identidad_zk(settings, modelo=modelo, sku=None)
        if resultado.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA":
            origenes.append(("zk", {
                logical_a_header[logical]: valor
                for logical, valor in (resultado.datos or {}).items()
                if logical in logical_a_header
            }))
        else:
            faltantes.append(f"{modelo} ({resultado.clasificacion})")
    return origenes, faltantes


def resolver_conjunto(
    settings: Settings, *, selection_mode: str, identificadores: Optional[list[str]], filtros: dict[str, Any],
) -> tuple[BDProductosCache, list[tuple[str, Any]], int]:
    """Devuelve (caché, orígenes a exportar, total encontrado ANTES del límite).

    Cada origen es ("bd", posición en `cache.rows`) o ("zk", {encabezado:
    valor}) -- ver `_resolver_seleccionados`. El total se calcula antes de
    recortar: superar el límite tiene que ser un rechazo explícito, nunca un
    archivo con las primeras 500 de 900.
    """
    from app.services import listing_service  # import local: evita un ciclo

    cache = get_bd_productos_cache(settings)
    limite = settings.MAX_BULK_SEARCH_ITEMS

    if selection_mode == "SELECCIONADOS":
        modelos = [m for m in (identificadores or []) if str(m).strip()]
        if not modelos:
            raise ExportError("No se recibió ningún producto seleccionado para exportar.")
        total = len(modelos)
        if total > limite:
            raise TooManyItemsError(
                f"Se seleccionaron {total} productos y el límite por exportación es {limite}. "
                "Reduce la selección."
            )
        origenes, faltantes = _resolver_seleccionados(settings, cache, modelos)
        if faltantes:
            raise ProductNotFoundError(
                f"No se encontraron {len(faltantes)} producto(s) para exportar (ni en BD_PRODUCTOS ni "
                "de forma única en ZK_ORDENAMIENTO.xlsx): "
                + ", ".join(faltantes[:10])
                + ("…" if len(faltantes) > 10 else "")
            )
        return cache, origenes, total

    if selection_mode != "TODOS_LOS_ENCONTRADOS":
        raise ExportError(f"Modo de selección desconocido: '{selection_mode}'.")

    pagina = listing_service.listar_productos(
        settings, page=1, page_size=limite, orden="excel_row", **filtros
    )
    if pagina.total_items > limite:
        raise TooManyItemsError(
            f"El filtro actual encuentra {pagina.total_items} productos y el límite por "
            f"exportación es {limite}. Acota los filtros; no se exporta un subconjunto "
            "recortado en silencio."
        )
    if pagina.total_items == 0:
        raise ExportError("El filtro actual no encuentra ningún producto que exportar.")

    por_fila = {row.excel_row: i for i, row in enumerate(cache.rows)}
    return cache, [("bd", por_fila[item.excel_row]) for item in pagina.items], pagina.total_items


# --------------------------------------------------------------------------
# Construcción del libro
# --------------------------------------------------------------------------

def _hoja_productos(wb: Workbook, column_map: ColumnMap, filas_valores: list[dict[str, Any]]) -> None:
    """Escribe la hoja PRODUCTOS a partir de valores YA RESUELTOS por fila
    (`{encabezado: valor}`). No sabe si esos valores vinieron de
    `BD_PRODUCTOS` o de ZK -- es el llamador quien resuelve el conjunto; esto
    solo da formato (moradas protegidas, tabla, congelado)."""
    ws = wb.create_sheet(HOJA_PRODUCTOS)
    logical_por_columna = _logical_por_columna(column_map)
    encabezados = encabezados_de_tabla(column_map)

    for indice, header in enumerate(encabezados, start=1):
        celda = _texto(ws, 1, indice, header)
        celda.font = Font(bold=True)
        celda.alignment = Alignment(vertical="center", wrap_text=True)
        celda.fill = _RELLENOS[_grupo_de(logical_por_columna.get(indice, ""))]

    for fila_salida, valores in enumerate(filas_valores, start=2):
        for indice, header in enumerate(encabezados, start=1):
            celda = _texto(ws, fila_salida, indice, valores.get(header))
            logical = logical_por_columna.get(indice, "")
            if logical in CALCULATED_LOGICAL_NAMES:
                celda.fill = _RELLENOS["calculadas"]
                # Protección REAL de la celda, no solo color. No es seguridad
                # -- quien quiera puede desproteger la hoja en Excel-- y por eso
                # el backend IGNORA estas columnas al reimportar pase lo que
                # pase. Es una señal, no una barrera.
                celda.protection = Protection(locked=True)
            else:
                celda.protection = Protection(locked=False)
                if logical in _ANCHOS_LARGOS:
                    celda.alignment = Alignment(wrap_text=True, vertical="top")

    ultima = len(filas_valores) + 1
    ws.freeze_panes = "A2"
    ws.add_table(_tabla(ultima, len(encabezados)))
    _anchos(ws, encabezados, logical_por_columna)
    # La hoja se protege SIN contraseña: el objetivo es que nadie edite CI:CL
    # por descuido, no impedírselo a quien se lo proponga. Una contraseña daría
    # una falsa sensación de seguridad sobre un archivo que el usuario tiene
    # en su disco.
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.sort = False


def _tabla(ultima_fila: int, total_columnas: int) -> Table:
    ref = f"A1:{get_column_letter(total_columnas)}{ultima_fila}"
    tabla = Table(displayName="PRODUCTOS_EDICION", ref=ref)
    tabla.tableStyleInfo = TableStyleInfo(
        name="TableStyleLight9", showRowStripes=True, showColumnStripes=False,
    )
    return tabla


def _anchos(ws: Worksheet, encabezados: list[str], logical_por_columna: dict[int, str]) -> None:
    for indice, header in enumerate(encabezados, start=1):
        logical = logical_por_columna.get(indice, "")
        if logical in _ANCHOS_LARGOS:
            ancho = 45
        elif logical in {"modelo", "sku"}:
            ancho = 18
        else:
            ancho = min(max(len(header) + 2, 12), 28)
        ws.column_dimensions[get_column_letter(indice)].width = ancho


def encabezados_de_tabla(column_map: ColumnMap) -> list[str]:
    """Los encabezados de las 90 columnas de la tabla `data`, en orden A:CL.

    NO se usa `column_map.headers` tal cual: esa lista viene de la fila 1 de la
    HOJA, cuya dimensión declarada llega hasta CO -- trae 93 entradas, las tres
    últimas vacías. La tabla `data` termina en CL. Exportar 93 columnas metería
    tres columnas sin nombre en el archivo y rompería el orden A:CL que la
    reimportación espera.

    El límite se DERIVA del mapeo real (la última columna que `column_mapping`
    reconoce, que es FT. WEB), nunca de la letra `CL` escrita a mano.
    """
    ultima = max(_logical_por_columna(column_map))
    return [str(h).strip() if h is not None else "" for h in column_map.headers[:ultima]]


def _logical_por_columna(column_map: ColumnMap) -> dict[int, str]:
    """Índice de columna (1-based) -> nombre lógico. Se deriva del mapeo real
    por encabezado; nada se codifica por letra fija."""
    resultado: dict[int, str] = {}
    for logical, col in column_map.single.items():
        resultado[col] = logical
    for pair in column_map.campo_valor_pairs:
        resultado[pair.campo_col] = f"campo{pair.numero}"
        resultado[pair.valor_col] = f"valor{pair.numero}"
    for cp in column_map.carac_pairs:
        resultado[cp.carac_col] = f"carac{cp.numero}"
        if cp.valor_col:
            resultado[cp.valor_col] = f"valorpunto{cp.numero}"
    return resultado


_INSTRUCCIONES: list[tuple[str, str]] = [
    ("Qué es este archivo", "Una copia de trabajo de productos de GTG.BIDATA. Editarlo NO cambia nada por sí solo."),
    ("Cómo se aplica", "Se vuelve a subir en Modo Híbrido. Ahí se compara, se audita y solo entonces puede guardarse."),
    ("", ""),
    ("NO cambies los encabezados", "La fila 1 identifica cada columna. Si la cambias, la reimportación no sabrá qué es cada cosa."),
    ("NO borres Modelo ni SKU", "Son la identidad del producto. Una fila sin ellos se rechaza."),
    ("NO agregues fórmulas", "El archivo debe llevar solo valores. Una fórmula se rechaza o se trata como texto."),
    ("NO agregues macros", "Guarda siempre como .xlsx, nunca como .xlsm. Un archivo con macros se rechaza."),
    ("NO agregues hojas", "Solo se leen PRODUCTOS, INSTRUCCIONES y GTG_METADATA."),
    ("", ""),
    ("Una celda vacía BORRA", "Si la celda tenía contenido al exportar y la dejas vacía, se propone BORRAR ese dato."),
    ("Una celda que ya venía vacía", "Si estaba vacía y la dejas vacía, no es un cambio. No pasa nada."),
    ("", ""),
    ("Columnas moradas (Nº ORDEN, AVANCE, VIGENTE, FT. WEB)",
     "Calculado por GTG.BIDATA. Están protegidas y son solo REFERENCIA. Si las desproteges y las cambias, "
     "esos cambios SE IGNORAN y se te avisará de ello. Nº ORDEN se conserva del original; AVANCE y FT. WEB "
     "se recalculan; VIGENTE se consulta a ZK."),
    ("", ""),
    ("Modelo y SKU se convierten en número",
     "No debería pasar: las columnas vienen con formato Texto. Si tu Excel lo hace igual, deshaz el cambio; "
     "un SKU '0099' convertido en 99 es un producto distinto."),
    ("Productos nuevos", "Añádelos como filas al final, con Modelo y SKU. Su Nº ORDEN lo asigna el servidor, no lo pongas tú."),
    ("", ""),
    ("Si tardas en subirlo", "El libro puede haber cambiado mientras tanto. La reimportación lo detecta fila por fila y te "
     "muestra el conflicto; no sobrescribe nada en silencio."),
]


def _hoja_instrucciones(wb: Workbook, manifiesto: dict[str, Any]) -> None:
    ws = wb.create_sheet(HOJA_INSTRUCCIONES)
    titulo = _texto(ws, 1, 1, "GTG.BIDATA — cómo usar este archivo")
    titulo.font = Font(bold=True, size=14)
    _texto(ws, 2, 1, f"Formato versión {manifiesto['schema_version']} · generado el {manifiesto['export_timestamp']}")

    fila = 4
    for concepto, detalle in _INSTRUCCIONES:
        if not concepto and not detalle:
            fila += 1
            continue
        celda = _texto(ws, fila, 1, concepto)
        celda.font = Font(bold=True)
        celda.alignment = Alignment(vertical="top", wrap_text=True)
        _texto(ws, fila, 2, detalle).alignment = Alignment(vertical="top", wrap_text=True)
        fila += 1

    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 105


def _hoja_metadata(wb: Workbook, manifiesto: dict[str, Any]) -> None:
    ws = wb.create_sheet(HOJA_METADATA)
    _texto(ws, 1, 1, "clave").font = Font(bold=True)
    _texto(ws, 1, 2, "valor").font = Font(bold=True)
    for fila, (clave, valor) in enumerate(sorted(manifiesto.items()), start=2):
        _texto(ws, fila, 1, clave)
        _texto(ws, fila, 2, json.dumps(valor, ensure_ascii=False) if isinstance(valor, (dict, list)) else valor)
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 90
    # Oculta y protegida por comodidad, NUNCA como control de acceso: el
    # backend no confía en que esté oculta ni en lo que diga. La autoridad es
    # la tabla `exports`.
    ws.sheet_state = "hidden"
    ws.protection.sheet = True


def leer_manifiesto(worksheet) -> dict[str, str]:
    """Lee GTG_METADATA y devuelve EXACTAMENTE lo que se firmó.

    Es la contraparte de `_hoja_metadata` y vive a su lado a propósito: si las
    dos mitades del viaje de ida y vuelta se escriben en módulos distintos,
    acaban discrepando y la firma no verifica nunca.

    La normalización que importa: una celda vacía vuelve de `openpyxl` como
    `None`, no como `""`. Firmar `{"workspace_id": ""}` y leer
    `{"workspace_id": None}` produce dos payloads distintos y una firma
    siempre inválida -- exactamente el fallo que tuvo la primera versión. Todo
    valor se normaliza a cadena, que es lo único que la hoja puede guardar.
    """
    manifiesto: dict[str, str] = {}
    for fila in range(2, worksheet.max_row + 1):
        clave = worksheet.cell(fila, 1).value
        if clave is None or str(clave).strip() == "":
            continue
        valor = worksheet.cell(fila, 2).value
        manifiesto[str(clave)] = "" if valor is None else str(valor)
    return manifiesto


def _verificar_paquete(contenido: bytes) -> None:
    """El archivo entregado no puede llevar fórmulas, macros, vínculos ni
    cadena de cálculo. Se comprueba sobre los BYTES resultantes, no sobre la
    intención del código que lo generó."""
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        nombres = z.namelist()
        prohibidos = [
            n for n in nombres
            if "vbaProject" in n or "externalLink" in n or "calcChain" in n or "connections" in n
        ]
        if prohibidos:
            raise ExportError(f"El archivo generado contiene partes prohibidas: {prohibidos}.")
        for nombre in nombres:
            if nombre.startswith("xl/worksheets/") and nombre.endswith(".xml"):
                if re.search(rb"<f[\s/>]", z.read(nombre)):
                    raise ExportError(
                        "El archivo generado contiene fórmulas. Un valor que empieza por '=' debe "
                        "escribirse como texto; revisa `_texto()`."
                    )


def _nombre_archivo(momento: datetime) -> str:
    return f"GTG_BIDATA_EDICION_{momento.strftime('%Y%m%d_%H%M%S')}.xlsx"


# --------------------------------------------------------------------------
# Punto de entrada
# --------------------------------------------------------------------------

def exportar(
    settings: Settings, *, usuario: str, selection_mode: str,
    identificadores: Optional[list[str]] = None, filtros: Optional[dict[str, Any]] = None,
    workspace_id: Optional[str] = None,
) -> ExportResult:
    filtros = filtros or {}
    cache, origenes, total_encontrado = resolver_conjunto(
        settings, selection_mode=selection_mode, identificadores=identificadores, filtros=filtros,
    )

    ahora = datetime.now(timezone.utc)
    export_id = uuid.uuid4().hex
    encabezados = encabezados_de_tabla(cache.column_map)
    logical_a_header = build_logical_to_header(cache.column_map)
    editables = {
        logical: header for logical, header in logical_a_header.items()
        if logical not in CALCULATED_LOGICAL_NAMES
    }

    filas_valores: list[dict[str, Any]] = []
    filas_registro: list[dict[str, Any]] = []
    for posicion, (origen, payload) in enumerate(origenes, start=2):
        if origen == "zk":
            # Fila NUEVA (ALTA DESDE ZK): no existe en BD_PRODUCTOS, así que no
            # hay evidencia real que registrar. Si se registrara, la
            # reimportación la trataría como SOURCE_PRODUCT_MISSING ("existía
            # y ya no está"), que es justo lo contrario -- nunca existió.
            filas_valores.append(payload)
            continue

        row = cache.rows[payload]
        filas_valores.append(row.values)
        # Solo columnas EDITABLES y solo celdas NO vacías: las 4 calculadas
        # nunca se comparan, y guardar miles de cadenas vacías no aporta nada.
        #
        # El `.strip()` no es cosmética: este diccionario es el valor **A** de
        # la comparación de tres vías, y B y C llegan siempre recortados (los
        # recortan `_texto()` al leer la hoja y el parser común). Guardar aquí
        # `"Medida "` con el espacio de más hacía que un viaje de ida y vuelta
        # SIN tocar nada apareciera como un cambio del usuario.
        valores = {
            logical: str(row.values.get(header)).strip()
            for logical, header in editables.items()
            if not is_blank(row.values.get(header))
        }
        filas_registro.append({
            "posicion": posicion,
            "modelo": str(row.values.get(logical_a_header["modelo"]) or ""),
            "sku": str(row.values.get(logical_a_header["sku"]) or ""),
            "excel_row": row.excel_row,
            "n_orden": (lambda v: None if v is None else str(v))(row.values.get(logical_a_header["norden"])),
            "row_fingerprint": export_signature.row_fingerprint(valores),
            "valores_json": json.dumps(valores, ensure_ascii=False, sort_keys=True),
        })

    # Todos los valores del manifiesto son CADENAS, sin excepcion. Es lo que
    # hace que la firma se pueda volver a verificar: la hoja GTG_METADATA solo
    # guarda texto, asi que un `source_size` numerico se leeria despues como
    # "2444717" y el manifiesto reconstruido ya no seria el firmado. Con todo
    # en texto, lo que se firma y lo que se lee son identicos byte a byte.
    manifiesto: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "export_id": export_id,
        "export_timestamp": ahora.isoformat(),
        "exported_by": usuario,
        "source_hash": integrity_service.compute_sha256(settings.EXCEL_PATH),
        "source_size": str(settings.EXCEL_PATH.stat().st_size),
        "source_mtime": datetime.fromtimestamp(cache.mtime, timezone.utc).isoformat(),
        "zk_hash": integrity_service.compute_sha256(settings.ZK_PATH),
        "rules_version": RULES_VERSION,
        "code_version": CODE_VERSION,
        "total_rows": str(len(origenes)),
        "selected_mode": selection_mode,
        "filters_summary": _resumen_filtros(filtros, selection_mode, len(origenes), total_encontrado),
        "header_fingerprint": export_signature.header_fingerprint(encabezados),
        "workspace_id": workspace_id or "",
    }
    manifiesto[export_signature.CAMPO_FIRMA] = export_signature.firmar(
        settings.EXPORT_SIGNING_SECRET, manifiesto
    )

    wb = Workbook()
    wb.remove(wb.active)
    _hoja_productos(wb, cache.column_map, filas_valores)
    _hoja_instrucciones(wb, manifiesto)
    _hoja_metadata(wb, manifiesto)
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    contenido = buffer.getvalue()
    _verificar_paquete(contenido)

    return ExportResult(
        export_id=export_id,
        file_name=_nombre_archivo(ahora),
        contenido=contenido,
        total_rows=len(origenes),
        manifiesto=manifiesto,
        filas_registro=filas_registro,
    )


def _resumen_filtros(filtros: dict[str, Any], modo: str, exportados: int, encontrados: int) -> str:
    """Texto CORTO y legible. Nunca rutas, ni hashes completos, ni nada del
    servidor: esta cadena viaja dentro del archivo que el usuario se lleva."""
    partes = [f"modo={modo}", f"exportados={exportados}", f"encontrados={encontrados}"]
    partes += [f"{k}={v}" for k, v in sorted(filtros.items()) if v not in (None, "", [], False)]
    return " · ".join(partes)


def fecha_caducidad(settings: Settings, desde: datetime) -> str:
    return (desde + timedelta(days=settings.EXPORT_EXPIRE_DAYS)).isoformat()
