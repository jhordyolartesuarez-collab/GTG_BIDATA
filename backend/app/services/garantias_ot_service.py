"""Crear una Orden de Trabajo en Garantías desde Control Packing (2026-12-01, docs/OT_GARANTIAS.md).

Garantías no tiene API: se repite lo que hace su formulario «Orden de Trabajo» (js/ordentrabajo.js,
js/buscar-clienteOD.js, js/IngresarVideoOT.js), con el usuario de Garantías de QUIEN guarda, para
que la OT quede a su nombre (Garantías toma el creador de la sesión, no de un parámetro):
1. POST php/login.php.
2. GET php/mostrar-producto.php -> el código existe (si no, no se crea nada).
3. GET php/buscar-contacto.php -> el contacto que el formulario deja elegido.
4. GET php/nuevo-OrdenTrabajo.php -> responde el número de la OT, "NOGRAVAR" o un error.
5. POST php/recibirImg.php (multipart) -> collage en Imagen Antes 1 y videos.
6. GET php/impri-imgOT.php -> comprueba que el collage quedó.

Reglas: NUNCA se reintenta (un reintento puede duplicar la OT). Igual que las OT de Calidad que el
equipo hace a mano: origen sin elegir, sin Documento (el packing va en el Problema y en el comentario
de la foto), estado Abierto, vendedor Yban Cordova y cliente por el prefijo del packing (SF / IE). Si el paso 4
dio número y lo que sigue falla, la OT YA existe: se devuelve con su número y el aviso, nunca se
vuelve a crear. Solo se mandan valores armados aquí (sus PHP no escapan lo que reciben).
"""
from __future__ import annotations

import io
import json
import logging
import math
import mimetypes
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

# Sin elegir, como las del equipo. Con Calidad (3) la página de la OT no lo muestra y el Documento
# sale «0000000000» (OT3114 de prueba). Decidido por Jhordy el 2026-12-01.
ORIGEN_SIN_ELEGIR = "0"
ESTADO_ABIERTO = "1"
VENDEDOR_YBAN_CORDOVA = "43"
SIN_TECNICO_ELEGIDO = "0"  # lo que manda el formulario si nadie elige técnico
#: EMP del packing en importaciones -> RUC del cliente en Garantías.
RUC_POR_EMPRESA = {"SF": "20505172419", "IE": "20509622451"}  # SAFARI IMPORT / IMPORT EXPORT SAFARI
MAX_PROBLEMA = 1500  # maxlength de su textarea
MAX_COMENTARIO = 500
MAX_VIDEOS = 10  # el formulario trae VideoOT1..VideoOT10


class OTError(Exception):
    """No se creó ninguna OT; el mensaje se muestra tal cual."""


class UsuarioRechazado(OTError):
    """Garantías no aceptó el usuario o la contraseña."""


@dataclass(frozen=True)
class DatosOT:
    packing: str  # "2026-86", como lo muestra GTG
    empresa: str  # "SF" / "IE", columna EMP de importaciones
    codigo: str  # el SKU de Garantías
    cantidad: int
    problema: str
    fecha: date


@dataclass
class ResultadoOT:
    ot: str  # "0000003121"
    producto: dict
    collage_subido: Optional[bool] = None  # None: no había fotos
    videos_enviados: int = 0
    avisos: list[str] = field(default_factory=list)


def ruc_de_empresa(empresa: str) -> str:
    ruc = RUC_POR_EMPRESA.get((empresa or "").strip().upper())
    if not ruc:
        raise OTError(f"La empresa del packing es «{empresa}», no SF ni IE: no se sabe a qué cliente va la OT.")
    return ruc


def texto_problema(datos: DatosOT) -> str:
    texto = f"Packing {datos.packing}: {' '.join(datos.problema.split())}"
    if not datos.problema.strip():
        raise OTError("Falta el problema.")
    if len(texto) > MAX_PROBLEMA:
        raise OTError(f"El problema es muy largo para Garantías (máximo {MAX_PROBLEMA} letras con el packing).")
    return texto


def validar(datos: DatosOT) -> None:
    """Todo lo que se puede revisar sin tocar Garantías."""
    if not re.fullmatch(r"[0-9A-Za-z-]{1,30}", datos.codigo or ""):
        raise OTError("El código no es válido.")
    if not 0 < datos.cantidad < 100000:
        raise OTError("La cantidad debe ser un número mayor que cero.")
    ruc_de_empresa(datos.empresa)
    texto_problema(datos)


def parametros_ot(datos: DatosOT, contacto: str, n_videos: int) -> dict[str, str]:
    """Lo que manda `guardarOrdeTrabajo()` a nuevo-OrdenTrabajo.php, con los fijos de las OT de Calidad."""
    return {
        "CantVidOT": str(max(1, n_videos)), "IdTecnico": SIN_TECNICO_ELEGIDO, "Solucion": "",
        "Problema": texto_problema(datos), "fecha": datos.fecha.isoformat(), "estado": ESTADO_ABIERTO,
        "fechafin": "", "origen": ORIGEN_SIN_ELEGIR, "DocOrigen": "", "vendedor": VENDEDOR_YBAN_CORDOVA,
        "IDCliente": "RUC" + ruc_de_empresa(datos.empresa), "PerContac": contacto, "sku": datos.codigo,
        "Cantidad": str(datos.cantidad), "CantR": "0", "CantM": "0", "CantS": "0",
    }


def collage(fotos: list[bytes], ancho: int = 1800) -> bytes:
    """Todas las fotos en una sola imagen (cuadrícula, sin recortar ninguna), en JPEG."""
    try:
        imagenes = [ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert("RGB") for b in fotos]
    except (UnidentifiedImageError, OSError) as exc:
        raise OTError("Una de las fotos no es una imagen válida.") from exc
    columnas = math.ceil(math.sqrt(len(imagenes)))
    filas = math.ceil(len(imagenes) / columnas)
    razon = sorted(img.height / img.width for img in imagenes)[len(imagenes) // 2]  # la forma más común
    celda_x = ancho // columnas
    celda_y = int(celda_x * min(max(razon, 0.5), 2.0))
    lienzo = Image.new("RGB", (columnas * celda_x, filas * celda_y), "white")
    for i, img in enumerate(imagenes):
        img = ImageOps.pad(img, (celda_x - 8, celda_y - 8), color="white")
        lienzo.paste(img, ((i % columnas) * celda_x + 4, (i // columnas) * celda_y + 4))
    salida = io.BytesIO()
    lienzo.save(salida, "JPEG", quality=85)
    return salida.getvalue()


def _sin_comillas(texto: str) -> str:
    """Sus PHP responden `"3121"` (json_encode de una cadena)."""
    texto = texto.strip()
    return texto[1:-1] if len(texto) >= 2 and texto[0] == texto[-1] == '"' else texto


def contacto_elegido(html_opciones: str) -> Optional[str]:
    """El `value` de la opción marcada `selected`, o la primera: lo que deja el formulario."""
    opciones = re.findall(r"<option\s+value\s*=\s*([^\s>]+)([^>]*)>", _sin_comillas(html_opciones), re.I)
    elegida = next((v for v, resto in opciones if "selected" in resto.lower()), None)
    valor = elegida or (opciones[0][0] if opciones else None)
    return valor if valor and re.fullmatch(r"\d{1,12}", valor) else None


def _entrar(cliente: httpx.Client, base: str, usuario: str, clave: str) -> None:
    r = cliente.post(f"{base}/php/login.php", data={"usuario": usuario, "password": clave, "submit": "Ingresar"})
    if "inicio.php" not in r.headers.get("location", ""):
        raise UsuarioRechazado("Garantías no aceptó tu usuario o tu contraseña.")


def probar_usuario(base_url: str, usuario: str, clave: str) -> None:
    """Entra una vez a Garantías con esos datos. Lanza UsuarioRechazado u OTError (caído)."""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise OTError("La conexión con Garantías no está configurada.")
    with httpx.Client(timeout=15.0, follow_redirects=False) as cliente:
        try:
            _entrar(cliente, base, usuario, clave)
        except httpx.HTTPError as exc:
            raise OTError("Garantías no responde ahora.") from exc


def _multipart(ot: str, comentario: str, foto: Optional[bytes], videos: list[tuple[str, bytes]]) -> tuple[bytes, str]:
    """El cuerpo que arma `new FormData(#formulario)` en el navegador, en su orden. Se arma a mano
    porque un input file sin archivo va con `filename=""` (PHP lo ve como "sin archivo") y httpx
    omite ese filename (PHP lo vería como campo de texto)."""
    # ponytail: solo IDOTFI y las partes de imágenes y videos; los campos de cliente y cotizar del
    # formulario ya se guardaron en el paso 4. Si recibirImg.php resultara leerlos, sumarlos aquí.
    vacio = ("", b"", "application/octet-stream")
    partes: list[tuple[str, object]] = [
        ("IDOTFI", ot), ("imageAn1", ("collage.jpg", foto, "image/jpeg") if foto else vacio), ("ComentaAnt1", comentario),
        ("imageDes1", vacio), ("ComentaDes1", ""), ("imageAn2", vacio), ("ComentaAnt2", ""),
        ("imageDes2", vacio), ("ComentaDes2", ""), ("CantVidOT", str(max(1, len(videos)))), ("CantVidOT0", "1 "),
    ]
    for i in range(MAX_VIDEOS):
        if i < len(videos):
            nombre = re.sub(r"[^\w.-]", "_", videos[i][0])[-80:] or f"video{i + 1}.mp4"
            partes.append((f"VideoOT{i + 1}", (nombre, videos[i][1], mimetypes.guess_type(nombre)[0] or "video/mp4")))
        else:
            partes.append((f"VideoOT{i + 1}", vacio))
    limite = uuid.uuid4().hex
    cuerpo = io.BytesIO()
    for nombre, valor in partes:
        cuerpo.write(f'--{limite}\r\nContent-Disposition: form-data; name="{nombre}"'.encode())
        if isinstance(valor, tuple):
            archivo, contenido, tipo = valor
            cuerpo.write(f'; filename="{archivo}"\r\nContent-Type: {tipo}\r\n\r\n'.encode() + contenido)
        else:
            cuerpo.write(b"\r\n\r\n" + str(valor).encode("utf-8"))  # la página es utf-8
        cuerpo.write(b"\r\n")
    cuerpo.write(f"--{limite}--\r\n".encode())
    return cuerpo.getvalue(), f"multipart/form-data; boundary={limite}"


def crear_ot(
    base_url: str, usuario: str, clave: str, datos: DatosOT, *, fotos: list[bytes] = (),
    videos: list[tuple[str, bytes]] = (), cliente: Optional[httpx.Client] = None,
) -> ResultadoOT:
    """Crea la OT con el usuario dado. Lanza OTError si NO se creó; si se creó, siempre devuelve
    el número (los fallos posteriores van en `avisos`)."""
    validar(datos)
    if len(videos) > MAX_VIDEOS:
        raise OTError(f"Garantías acepta hasta {MAX_VIDEOS} videos por OT.")
    foto = collage(list(fotos)) if fotos else None
    comentario = f"Packing {datos.packing}: evidencia de la observación ({len(fotos)} fotos)."[:MAX_COMENTARIO]
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise OTError("La conexión con Garantías no está configurada.")
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=15.0, follow_redirects=False)
    try:
        try:
            _entrar(cliente, base, usuario, clave)
            producto = cliente.get(f"{base}/php/mostrar-producto.php", params={"sku": datos.codigo}).json()
            if not isinstance(producto, dict) or not producto.get("descripcion"):
                raise OTError(f"El código {datos.codigo} no existe en Garantías.")
            contacto = contacto_elegido(cliente.get(
                f"{base}/php/buscar-contacto.php", params={"CodCli": "RUC" + ruc_de_empresa(datos.empresa)}).text)
            if not contacto:
                raise OTError("El cliente no tiene persona de contacto en Garantías.")
            respuesta = cliente.get(f"{base}/php/nuevo-OrdenTrabajo.php",
                                    params=parametros_ot(datos, contacto, len(videos)))
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            logger.warning("Garantías no respondió al crear la OT (%s)", type(exc).__name__)
            raise OTError("Garantías no responde ahora; no se creó la OT.") from exc
        numero = _sin_comillas(respuesta.text)
        if numero == "NOGRAVAR":
            raise OTError("Garantías no la guardó: dice que ese documento ya tiene una OT.")
        if not numero.isdigit() or int(numero) <= 0:
            logger.warning("Respuesta inesperada de nuevo-OrdenTrabajo.php: %r", respuesta.text[:200])
            raise OTError("Garantías no guardó la OT (respondió algo inesperado).")

        # Desde aquí la OT existe: nada lanza, todo se informa con su número.
        resultado = ResultadoOT(ot=numero.zfill(10), producto={
            "descripcion": producto.get("descripcion"), "marca": producto.get("Marca"), "modelo": producto.get("modelo")})
        if not (foto or videos):
            return resultado
        cuerpo, tipo = _multipart(resultado.ot, comentario, foto, list(videos))
        try:
            cliente.post(f"{base}/php/recibirImg.php", content=cuerpo, headers={"Content-Type": tipo}, timeout=180.0)
            resultado.videos_enviados = len(videos)
            if foto:
                imagenes = cliente.get(f"{base}/php/impri-imgOT.php", params={"ITK": resultado.ot}).json()
                resultado.collage_subido = bool(imagenes.get("ImgNomAnt1"))
                if not resultado.collage_subido:
                    resultado.avisos.append("Garantías no muestra el collage en Imagen Antes 1: súbelo a mano.")
        except (httpx.HTTPError, json.JSONDecodeError, AttributeError) as exc:
            logger.warning("OT %s creada; falló la subida de fotos/videos (%s)", resultado.ot, type(exc).__name__)
            resultado.collage_subido = False if foto else None
            resultado.avisos.append("La OT se creó, pero no se pudieron subir las fotos y videos: súbelos a mano.")
        return resultado
    finally:
        if propio:
            cliente.close()
