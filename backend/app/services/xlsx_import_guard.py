"""Validacion DEFENSIVA de un `.xlsx` que llega de fuera (fase 2026-08-26).

Esto corre ANTES que `openpyxl`, y ese orden es el punto entero del modulo.
`openpyxl` abre el ZIP, descomprime partes y parsea XML: darle un archivo sin
mirar es cederle el control del consumo de memoria del proceso. Aqui solo se
miran los BYTES y el indice del ZIP -- nada se descomprime sin un tope.

Lo que este modulo NO decide
---------------------------
No mira firmas, ni `export_id`, ni productos. Solo responde a "estos bytes son
un `.xlsx` que se puede abrir sin riesgo". La confianza en su CONTENIDO se
decide despues, en `import_service`, y contra la tabla `exports`.

Una formula real se BLOQUEA; un texto que empieza por `=` no es una formula
--------------------------------------------------------------------------
La diferencia es de formato, no de apariencia: una formula es un elemento
`<f>` dentro de la celda en el XML; `"=1+1"` guardado como texto es un
`<t>=1+1</t>` y nunca se evalua. Por eso la comprobacion es sobre el XML de la
hoja y no sobre el valor: rechazar todo lo que empiece por `=` tiraria Modelos
legitimos, y aceptar `<f>` metiria formulas en un libro que no lleva ninguna.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

from app.core.exceptions import DomainError

# -- Topes. Constantes, no configuracion: un archivo de esta funcion tiene un
# -- tamano conocido (500 productos x 90 columnas) y no hay ningun caso de uso
# -- que pida moverlos. El export propio ronda 1 MB.
MAX_BYTES = 40 * 1024 * 1024            #: archivo comprimido
MAX_DESCOMPRIMIDO = 300 * 1024 * 1024   #: suma de todas las partes
MAX_ENTRADAS = 512                      #: nuestro export trae ~15
MAX_RATIO = 200                         #: descomprimido/comprimido por parte
MAX_SHARED_STRINGS_BYTES = 80 * 1024 * 1024
MAX_TEXTO_CELDA = 32_767                #: el maximo que Excel admite en una celda
MAX_PARTE_XML = 120 * 1024 * 1024

_MAGIC_ZIP = b"PK\x03\x04"
#: Un OOXML cifrado no es un ZIP: es un contenedor OLE (el mismo de los .doc).
_MAGIC_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_RE_FORMULA = re.compile(rb"<f[\s/>]")
_RE_COLUMNA_CALCULADA = re.compile(rb"<calculatedColumnFormula")
#: `<!DOCTYPE`/`<!ENTITY` no aparecen jamas en un OOXML legitimo y son la via
#: de XXE y de la "billion laughs". Se rechaza el archivo antes de parsear:
#: mas barato y mas seguro que confiar en el parser.
_RE_DOCTYPE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_RE_NOMBRE_HOJA = re.compile(rb"<sheet[^>]*?\sname=\"([^\"]*)\"")


class ImportRejected(DomainError):
    """El archivo no se admite.

    El motivo es una categoria ESTABLE (`ZIP_BOMB`, `ARCHIVO_CON_MACROS`, ...)
    y viaja como `codigo` de la respuesta, para que la interfaz pueda decidir
    que explicar sin leer el texto. El mensaje esta en castellano llano y dice
    que hacer; nunca lleva rutas del servidor ni texto de una excepcion de
    Python (docs/SMART_ERROR_HANDLING.md).
    """

    codigo = "IMPORTACION_RECHAZADA"
    status_code = 400

    def __init__(self, motivo: str, mensaje: str):
        super().__init__(mensaje)
        self.motivo = motivo
        self.codigo = motivo


@dataclass
class GuardResult:
    entradas: list[str]
    hojas: list[str]
    bytes_descomprimidos: int
    advertencias: list[str] = field(default_factory=list)


def _rechazar(motivo: str, mensaje: str) -> None:
    raise ImportRejected(motivo, mensaje)


def _nombre_peligroso(nombre: str) -> str | None:
    normalizado = nombre.replace("\\", "/")
    if normalizado.startswith("/"):
        return "RUTA_ABSOLUTA"
    if re.match(r"^[A-Za-z]:", normalizado):
        return "RUTA_ABSOLUTA"
    if any(parte == ".." for parte in normalizado.split("/")):
        return "PATH_TRAVERSAL"
    return None


def validar(contenido: bytes, *, estricto: bool = True) -> GuardResult:
    """Unica entrada. Devuelve el inventario del paquete o lanza `ImportRejected`.

    `estricto=False` (solo el ZK, que nunca se escribe en el XLSM): admite formulas, vinculos externos,
    conexiones y objetos incrustados. Sigue rechazando todo lo que protege al servidor (zip bomb, XXE,
    rutas, cifrado, macros).
    """
    if not contenido:
        _rechazar("ARCHIVO_VACIO", "El archivo esta vacio.")
    if len(contenido) > MAX_BYTES:
        _rechazar(
            "ARCHIVO_DEMASIADO_GRANDE",
            f"El archivo pesa {len(contenido) // (1024 * 1024)} MB y el maximo es "
            f"{MAX_BYTES // (1024 * 1024)} MB.",
        )
    if contenido.startswith(_MAGIC_OLE):
        _rechazar(
            "ARCHIVO_CIFRADO",
            "El archivo esta protegido con contrasena o guardado en un formato antiguo. "
            "Quita la contrasena y vuelve a guardarlo como .xlsx.",
        )
    if not contenido.startswith(_MAGIC_ZIP):
        _rechazar(
            "NO_ES_XLSX",
            "El archivo no es un .xlsx real, solo lo parece por su nombre. "
            "Vuelve a guardarlo desde Excel como 'Libro de Excel (*.xlsx)'.",
        )

    try:
        z = zipfile.ZipFile(io.BytesIO(contenido))
    except zipfile.BadZipFile:
        _rechazar("ZIP_CORRUPTO", "El archivo esta danado y no se puede abrir.")
    with z:
        return _validar_paquete(z, estricto)


def _validar_paquete(z: zipfile.ZipFile, estricto: bool) -> GuardResult:
    entradas = z.infolist()
    if len(entradas) > MAX_ENTRADAS:
        _rechazar(
            "DEMASIADAS_ENTRADAS",
            f"El archivo contiene {len(entradas)} partes internas; el maximo es {MAX_ENTRADAS}.",
        )

    total = 0
    for info in entradas:
        peligro = _nombre_peligroso(info.filename)
        if peligro:
            _rechazar(peligro, "El archivo contiene una ruta interna que no corresponde a un .xlsx valido.")
        if info.flag_bits & 0x1:
            _rechazar("ARCHIVO_CIFRADO", "El archivo esta protegido con contrasena. Quitala y vuelve a guardarlo.")
        total += info.file_size
        if total > MAX_DESCOMPRIMIDO:
            _rechazar("ZIP_BOMB", "El archivo se expande a un tamano desproporcionado al abrirlo.")
        # El ratio solo se mira a partir de 1 MB: un XML pequeno y repetitivo
        # comprime muchisimo por su naturaleza y no es un ataque.
        if info.file_size > 1024 * 1024 and info.compress_size > 0:
            if info.file_size / info.compress_size > MAX_RATIO:
                _rechazar("ZIP_BOMB", "El archivo se expande a un tamano desproporcionado al abrirlo.")

    nombres = [i.filename for i in entradas]
    _rechazar_partes_prohibidas(nombres, estricto)

    hojas: list[str] = []
    for info in entradas:
        nombre = info.filename
        if not (nombre.endswith(".xml") or nombre.endswith(".rels")):
            continue
        if info.file_size > MAX_PARTE_XML:
            _rechazar("PARTE_XML_EXCESIVA", "Una parte interna del archivo es demasiado grande.")
        if nombre == "xl/sharedStrings.xml" and info.file_size > MAX_SHARED_STRINGS_BYTES:
            _rechazar("SHARED_STRINGS_EXCESIVO", "El archivo contiene una cantidad de texto desproporcionada.")
        datos = _leer_con_tope(z, info)
        if _RE_DOCTYPE.search(datos):
            _rechazar("XML_CON_DOCTYPE", "El archivo contiene declaraciones XML que no aparecen en un .xlsx legitimo.")
        _verificar_bien_formado(datos)
        if estricto and nombre.startswith("xl/worksheets/") and _RE_FORMULA.search(datos):
            _rechazar(
                "FORMULAS_EN_EL_ARCHIVO",
                "El archivo contiene formulas. Este sistema solo admite valores: selecciona las celdas, "
                "copia y usa 'Pegado especial > Valores' antes de volver a subirlo.",
            )
        if estricto and nombre.startswith("xl/tables/") and _RE_COLUMNA_CALCULADA.search(datos):
            _rechazar(
                "FORMULAS_EN_EL_ARCHIVO",
                "La tabla del archivo lleva una formula de columna calculada. Convierte la columna a valores "
                "antes de volver a subirlo.",
            )
        if nombre == "xl/workbook.xml":
            hojas = [m.decode("utf-8") for m in _RE_NOMBRE_HOJA.findall(datos)]

    return GuardResult(entradas=nombres, hojas=hojas, bytes_descomprimidos=total)


def _rechazar_partes_prohibidas(nombres: list[str], estricto: bool) -> None:
    bajos = [n.lower() for n in nombres]

    def hay(*fragmentos: str) -> bool:
        return any(f in n for n in bajos for f in fragmentos)

    if hay("vbaproject", "xl/macrosheets"):
        _rechazar(
            "ARCHIVO_CON_MACROS",
            "El archivo contiene macros. Guardalo como .xlsx (sin macros) y vuelve a subirlo.",
        )
    if not estricto:
        return
    if hay("xl/externallinks"):
        _rechazar(
            "ARCHIVO_CON_VINCULOS_EXTERNOS",
            "El archivo contiene vinculos a otros libros. Rompe los vinculos (Datos > Modificar vinculos) "
            "y vuelve a guardarlo.",
        )
    if hay("xl/connections.xml", "querytable"):
        _rechazar(
            "ARCHIVO_CON_CONEXIONES",
            "El archivo contiene conexiones de datos externas. Quitalas y vuelve a guardarlo.",
        )
    if hay("xl/embeddings", "oleobject", "activex"):
        _rechazar(
            "ARCHIVO_CON_OBJETOS_INCRUSTADOS",
            "El archivo contiene objetos incrustados. Quitalos y vuelve a guardarlo.",
        )


def _leer_con_tope(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """Descomprime UNA parte sin fiarse del tamano declarado en el indice.

    `info.file_size` lo escribe quien creo el ZIP y se puede mentir. Se lee un
    byte de mas: si llega, la parte era mayor de lo que decia.
    """
    tope = min(MAX_PARTE_XML, MAX_DESCOMPRIMIDO)
    with z.open(info) as fh:
        datos = fh.read(tope + 1)
    if len(datos) > tope:
        _rechazar("ZIP_BOMB", "El archivo se expande a un tamano desproporcionado al abrirlo.")
    return datos


def _verificar_bien_formado(datos: bytes) -> None:
    from xml.etree import ElementTree

    try:
        ElementTree.fromstring(datos)
    except ElementTree.ParseError:
        _rechazar("XML_MAL_FORMADO", "El archivo esta danado por dentro y Excel no lo generaria asi.")
