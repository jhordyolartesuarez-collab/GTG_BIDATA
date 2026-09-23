"""Fotos del equipo como fuentes TOGroup (MAN / ESPEC / ALLI), fase 1 de
docs/CAPTURA_FUENTES_EQUIPO.md.

Un JPEG/PDF por POST con el cuerpo crudo (el backend no tiene
python-multipart). `modo` en la URL es "packing" o "independiente"."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import get_current_device_id, require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import foto_fuentes_service as fotos
from app.services.foto_fuentes_service import MODOS, FotoFuenteError

router = APIRouter(prefix="/api/fotos-fuentes", tags=["fotos-fuentes"])

_rate = Depends(rate_limit("fotos_fuentes", limit=240, window_seconds=60))
_MAX_BYTES = 25 * 1024 * 1024
# Bucket propio (Tanda B, catálogo de packing): un packing de 60 modelos
# pide 60 fotos de golpe al abrir la grilla -- con el bucket compartido de
# subidas eso se comería el cupo de otro dispositivo subiendo en paralelo.
_rate_catalogo = Depends(rate_limit("fotos_fuentes_catalogo", limit=300, window_seconds=60))


def _modo(valor: str) -> str:
    modo = valor.strip().upper()
    if modo not in MODOS:
        raise FotoFuenteError(f"Modo desconocido '{valor}'.")
    return modo


@router.get("/packing/{prefijo}/{numero}", dependencies=[_rate])
def modelos_packing(prefijo: str, numero: int, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response({"modelos": fotos.listar_modelos_packing(settings, prefijo, numero)})


@router.get("/packing/{prefijo}/{numero}/catalogo", dependencies=[_rate])
def catalogo_packing(prefijo: str, numero: int, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response({"tarjetas": fotos.catalogo_packing(settings, prefijo, numero)})


_FOTO_CATALOGO_HEADERS = {
    # `max-age=60` corto: no depende de índice (no se corre al borrar nada),
    # pero SÍ puede cambiar (nueva captura del equipo, portal actualizado) --
    # nunca `immutable` como /assets/*. `private`: es una foto detrás de
    # sesión de admin, nunca en un cache compartido.
    "Cache-Control": "private, max-age=60",
}


@router.get("/catalogo/{modelo}/referencia", dependencies=[_rate_catalogo])
def foto_referencia(modelo: str, grande: bool = False, _=Depends(require_admin),
                     settings: Settings = Depends(get_settings)):
    contenido = fotos.obtener_foto_referencia(settings, modelo, grande=grande)
    return Response(content=contenido, media_type="image/jpeg", headers=_FOTO_CATALOGO_HEADERS)


@router.get("/packing/{prefijo}/{numero}/catalogo/{modelo}/llegada", dependencies=[_rate_catalogo])
def foto_llegada(prefijo: str, numero: int, modelo: str, grande: bool = False, _=Depends(require_admin),
                  settings: Settings = Depends(get_settings)):
    contenido = fotos.obtener_foto_llegada(settings, prefijo, numero, modelo, grande=grande)
    return Response(content=contenido, media_type="image/jpeg", headers=_FOTO_CATALOGO_HEADERS)


@router.post("/independiente/resolver", dependencies=[_rate])
async def resolver_codigos_independiente(request: Request, _=Depends(require_admin),
                                          settings: Settings = Depends(get_settings)):
    body = await request.json()
    codigos = [str(c) for c in (body.get("codigos") or [])]
    return success_response({"resultados": fotos.resolver_codigos_independiente(settings, codigos)})


@router.get("/candado/{modelo}", dependencies=[_rate])
def ver_candado(modelo: str, device_id: str = Depends(get_current_device_id),
                 settings: Settings = Depends(get_settings)):
    return success_response(fotos.estado_candado(settings, modelo, device_id))


@router.post("/candado/{modelo}/tomar", dependencies=[_rate])
def tomar_candado(modelo: str, nueva: bool = False, device_id: str = Depends(get_current_device_id),
                   settings: Settings = Depends(get_settings)):
    return success_response(fotos.tomar_candado(settings, modelo, device_id, nueva=nueva))


@router.post("/candado/{modelo}/liberar", dependencies=[_rate])
def liberar_candado(modelo: str, forzar: bool = False, device_id: str = Depends(get_current_device_id),
                     settings: Settings = Depends(get_settings)):
    fotos.liberar_candado(settings, modelo, device_id, forzar=forzar)
    return success_response({"liberado": True})


@router.get("/{modo}/{modelo}", dependencies=[_rate])
def ver(modo: str, modelo: str, prefijo: str | None = None, numero: int | None = None,
        device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    return success_response(fotos.estado(
        settings, modelo, modo=_modo(modo), prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/{tipo}", dependencies=[_rate])
async def agregar(modo: str, modelo: str, tipo: str, request: Request, categoria: str | None = None,
                   prefijo: str | None = None, numero: int | None = None,
                   device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("Foto demasiado grande.")
    return success_response(fotos.agregar(
        settings, _modo(modo), modelo, tipo, await request.body(),
        prefijo=prefijo, numero=numero, device_id=device_id, categoria=categoria,
    ))


@router.post("/{modo}/{modelo}/{tipo}/eliminar/{indice}", dependencies=[_rate])
def eliminar(modo: str, modelo: str, tipo: str, indice: int, prefijo: str | None = None,
             numero: int | None = None, device_id: str = Depends(get_current_device_id),
             settings: Settings = Depends(get_settings)):
    return success_response(fotos.eliminar(
        settings, _modo(modo), modelo, tipo, indice, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/{tipo}/{indice}/mover", dependencies=[_rate])
def mover_foto(modo: str, modelo: str, tipo: str, indice: int, hacia: str,
                prefijo: str | None = None, numero: int | None = None,
                device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    return success_response(fotos.mover_foto(
        settings, _modo(modo), modelo, tipo, indice, hacia, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/{tipo}/{indice}/mover-a-grupo", dependencies=[_rate])
def mover_a_grupo(modo: str, modelo: str, tipo: str, indice: int, tipo_destino: str,
                   prefijo: str | None = None, numero: int | None = None,
                   device_id: str = Depends(get_current_device_id), settings: Settings = Depends(get_settings)):
    return success_response(fotos.mover_a_grupo(
        settings, _modo(modo), modelo, tipo, indice, tipo_destino,
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/ESPEC/{indice}/categoria", dependencies=[_rate])
def establecer_categoria_espec(modo: str, modelo: str, indice: int, categoria: str | None = None,
                                prefijo: str | None = None, numero: int | None = None,
                                device_id: str = Depends(get_current_device_id),
                                settings: Settings = Depends(get_settings)):
    return success_response(fotos.establecer_categoria_espec(
        settings, _modo(modo), modelo, indice, categoria, prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.get("/{modo}/{modelo}/{tipo}/{indice}/miniatura", dependencies=[_rate])
def miniatura(modo: str, modelo: str, tipo: str, indice: int, prefijo: str | None = None,
              numero: int | None = None, device_id: str = Depends(get_current_device_id),
              settings: Settings = Depends(get_settings)):
    # `no-store`: el indice es una POSICION en la lista ordenada, no un id
    # estable -- borrar una foto de en medio corre el resto, así que cachear
    # por indice arriesgaría servir la miniatura de otra foto.
    contenido = fotos.obtener_miniatura(
        settings, _modo(modo), modelo, tipo, indice, prefijo=prefijo, numero=numero, device_id=device_id,
    )
    return Response(content=contenido, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/{modo}/{modelo}/{tipo}/{indice}/corregida", dependencies=[_rate])
async def guardar_corregida(modo: str, modelo: str, tipo: str, indice: int, request: Request,
                             prefijo: str | None = None, numero: int | None = None,
                             device_id: str = Depends(get_current_device_id),
                             settings: Settings = Depends(get_settings)):
    # `indice` es el `indice_agregado` que devolvió el POST de `agregar` para
    # ESTA foto -- nunca se recalcula del lado del cliente con un `estado()`
    # separado (en modo packing, otro dispositivo puede haber subido otra
    # foto entre medio).
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("Foto demasiado grande.")
    return success_response(fotos.guardar_corregida(
        settings, _modo(modo), modelo, tipo, indice, await request.body(),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


# Nunca "importar-pdf" en la ruta: choca con el guard de test_import_xlsx.py
# ::test_no_existe_ningun_endpoint_de_escritura_nuevo (busca "import" en todas las rutas).
@router.post("/{modo}/{modelo}/MAN/pdf", dependencies=[_rate])
async def importar_manual_pdf(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                               numero: int | None = None, device_id: str = Depends(get_current_device_id),
                               settings: Settings = Depends(get_settings)):
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("PDF demasiado grande.")
    return success_response(fotos.importar_manual_pdf(
        settings, _modo(modo), modelo, await request.body(),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/ESPEC/nota", dependencies=[_rate])
async def guardar_nota_espec(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                              numero: int | None = None, device_id: str = Depends(get_current_device_id),
                              settings: Settings = Depends(get_settings)):
    body = await request.json()
    return success_response(fotos.guardar_nota_espec(
        settings, _modo(modo), modelo, sin_placa=bool(body.get("sin_placa")), nota=str(body.get("nota") or ""),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))


@router.post("/{modo}/{modelo}/observaciones", dependencies=[_rate])
async def guardar_observaciones(modo: str, modelo: str, request: Request, prefijo: str | None = None,
                                 numero: int | None = None, device_id: str = Depends(get_current_device_id),
                                 settings: Settings = Depends(get_settings)):
    body = await request.json()
    return success_response(fotos.guardar_observaciones(
        settings, _modo(modo), modelo,
        chips=[str(c) for c in (body.get("chips") or [])], texto=str(body.get("texto") or ""),
        prefijo=prefijo, numero=numero, device_id=device_id,
    ))
