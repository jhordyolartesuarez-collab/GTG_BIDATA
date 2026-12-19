"""Dependencias FastAPI de autenticación/autorización (Etapa 6).

Un solo rol hoy (ADMINISTRADOR). `require_admin` ya existe como dependencia
separada de `require_authenticated_user` para no tener que reescribir cada
router cuando se agreguen roles con menos privilegios en el futuro.

Si `AUTH_ENABLED=false` (nunca en producción, solo pensado para depuración
local puntual), todas las dependencias de este módulo se comportan como si
hubiera un administrador autenticado -- así el resto del backend no necesita
ramas condicionales por `AUTH_ENABLED`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, Request

from app.core.config import Settings, get_settings, horario_laboral
from app.core.exceptions import (
    AuthorizationError, DeviceNotAuthorizedError, FueraDeHorarioError, NotAuthenticatedError,
    PasswordChangeRequiredError, ViendoComoError,
)
from app.services import almacen_repuestos_service, auth_service, device_service, history_db, permisos_service

_BYPASS_USER: dict[str, Any] = {"username": "sistema", "role": "ADMINISTRADOR"}

#: Perú no tiene horario de verano desde 1994: UTC-5 fijo, sin depender de tzdata.
_HORA_PERU = timezone(timedelta(hours=-5))


def comprobar_horario(settings: Settings, username: str, ahora: datetime | None = None) -> None:
    """Lanza FueraDeHorarioError si `username` no puede entrar ahora (HORARIO_LABORAL)."""
    horario = horario_laboral(settings)
    libres = {u.strip().upper() for u in settings.HORARIO_LIBRE_USUARIOS.split(",")}
    if horario is None or username.upper() in libres:
        return
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(_HORA_PERU)
    rango = horario.get(ahora.isoweekday())
    if rango is None or not rango[0] <= ahora.time() < rango[1]:
        raise FueraDeHorarioError(
            "Fuera del horario laboral (hora de Perú). Vuelve a ingresar dentro del horario."
        )


#: «Ver como» (2026-12-19, manual §11): la pone la pantalla Usuarios en el navegador del administrador.
COOKIE_VER_COMO = "gtg_ver_como"


def _ver_como(request: Request, user):
    """El administrador mira el sistema con los permisos reales de otro rol y sin guardar nada. Solo BAJA
    permisos: a cualquier otro rol la cookie no le hace nada, y un rol desconocido se ignora. Vive aquí, donde
    se resuelve la sesión, para que valga en todas las rutas, incluidas fotos y descargas."""
    rol = request.cookies.get(COOKIE_VER_COMO)
    if user is None or user["role"] != "ADMINISTRADOR" or rol == "ADMINISTRADOR" or rol not in auth_service.ROLES:
        return user
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        raise ViendoComoError(
            f"Estás viendo el sistema como {rol.replace('_', ' ')}: no se guarda nada. Sal de la vista para guardar."
        )
    return {**dict(user), "role": rol, "viendo_como": rol}


def get_current_user(request: Request, settings: Settings = Depends(get_settings)):
    if not settings.AUTH_ENABLED:
        return _BYPASS_USER
    token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    return _ver_como(request, auth_service.resolve_session(settings, token))


def verify_device(
    request: Request, user=Depends(get_current_user), settings: Settings = Depends(get_settings),
) -> None:
    """El dispositivo se comprueba en CADA petición, no solo al iniciar sesión.

    Sin esto, revocar un dispositivo no surtiría efecto hasta que caducara su
    sesión, y una sesión emitida antes de la revocación seguiría sirviendo.
    También es lo que garantiza que una sesión "pendiente" no alcance ningún
    endpoint protegido.

    Es una dependencia propia (y no código dentro de
    `require_authenticated_user`) para que las pruebas puedan sustituirla con
    `dependency_overrides`, igual que ya hacen con `get_current_user` -- si no,
    cada una de las ~70 pruebas de negocio que simulan un administrador
    tendría que simular además una cookie de dispositivo aprobado.
    """
    if not settings.AUTH_ENABLED:
        return
    if user is None:
        # SIN sesión el resultado correcto es 401 NO_AUTENTICADO, que es lo
        # que el frontend usa para redirigir a /login. Se deja pasar para que
        # `require_authenticated_user` lo lance: si esta comprobación fuera
        # primero, una petición anónima recibiría 403 DISPOSITIVO_NO_AUTORIZADO
        # y el usuario se quedaría en una pantalla de acceso denegado en vez
        # de en el formulario de inicio de sesión.
        return
    with history_db.session(settings.META_DB_PATH) as conn:
        autorizado = device_service.verificar_sesion(
            conn, request.cookies.get(settings.DEVICE_COOKIE_NAME), settings=settings,
        )
    if not autorizado:
        raise DeviceNotAuthorizedError(
            "Este dispositivo ya no está autorizado. Vuelve a iniciar sesión para solicitar autorización."
        )


def require_sesion(user=Depends(get_current_user), _device=Depends(verify_device)):
    """Sesión y dispositivo válidos, AUNQUE la contraseña sea temporal. Solo
    para lo que una persona con contraseña temporal sí debe poder hacer: ver
    su cuenta (/me) y cambiarla (/change-password)."""
    if user is None:
        raise NotAuthenticatedError("Se requiere iniciar sesión para acceder a este recurso.")
    return user


def debe_cambiar_password(user) -> bool:
    """Un `dict` sin la clave (usuarios simulados de las pruebas, usuario de
    `AUTH_ENABLED=false`) no tiene obligación. Una fila REAL de sesión sin la
    columna falla cerrado (IndexError -> error), nunca deja pasar en silencio:
    si alguien quita la columna del SELECT de `get_session_user`, se nota."""
    if isinstance(user, dict):
        return bool(user.get("debe_cambiar_password"))
    return bool(user["debe_cambiar_password"])


def require_authenticated_user(user=Depends(require_sesion), settings: Settings = Depends(get_settings)):
    """Base de TODO lo demás (require_admin, require_calidad_o_admin, ...).
    Fase 3 (2026-10-06): con contraseña temporal, 403 hasta cambiarla -- la
    barrera vive aquí, en el servidor, no solo en el frontend. 2026-11-06:
    también el horario laboral, en cada petición (corta sesiones abiertas antes
    de la hora de salida)."""
    if settings.AUTH_ENABLED:
        comprobar_horario(settings, user["username"])
    if debe_cambiar_password(user):
        raise PasswordChangeRequiredError(
            "Tu contraseña es temporal. Cámbiala para continuar usando el sistema."
        )
    return user


def require_admin(user=Depends(require_authenticated_user)):
    if user["role"] != "ADMINISTRADOR":
        raise AuthorizationError("Se requiere rol ADMINISTRADOR para acceder a este recurso.")
    return user


_ROLES_CALIDAD_O_ADMIN = ("ADMINISTRADOR", "CONTROL_CALIDAD")


def require_calidad_o_admin(user=Depends(require_authenticated_user)):
    """CONTROL_CALIDAD (equipo de calidad): solo fotos-fuentes + ficha de
    producto en lectura -- ver docs/CAPTURA_FUENTES_EQUIPO.md. Nunca
    guardado, Copilot/TOGroup, exportar/importar, ACTUALIZAR DATA,
    conciliación, dispositivos ni historial (esos siguen en `require_admin`).
    """
    if user["role"] not in _ROLES_CALIDAD_O_ADMIN:
        raise AuthorizationError(
            "Se requiere rol ADMINISTRADOR o CONTROL_CALIDAD para acceder a este recurso."
        )
    return user


def require_ver_productos(request: Request, user=Depends(require_authenticated_user)):
    """Router de productos: calidad y administración como siempre; IMPORTACIONES (2026-12-03)
    busca y abre la ficha, solo con GET (lo que ya es de administrador sigue siéndolo)."""
    if user["role"] in ("IMPORTACIONES", "OPERACIONES") and request.method in ("GET", "HEAD"):
        return user
    return require_calidad_o_admin(user)


#: MARKETING (2026-11-24): solo VE los packings de fotos-fuentes, nunca escribe.
#: Pasa con GET y con los dos POST del informe de marketing, que arman el PDF
#: con los textos editados sin guardar nada (ver `informe_marketing_service`).
_POST_DE_MARKETING = (
    "/api/fotos-fuentes/packing/{prefijo}/{numero}/informe-marketing",
    "/api/fotos-fuentes/packing/{prefijo}/{numero}/informe-marketing/vista-previa",
)


#: Roles que solo VEN los packings. GARANTIAS (2026-11-27): igual que MARKETING
#: en los packings y, además, pide repuestos en el almacén (ver ROLES_TODOS).
#: IMPORTACIONES (2026-12-03): además conversa en el chat y recibe sus avisos.
#: OPERACIONES (2026-12-18): solo lectura; además activa los avisos en su celular.
_ROLES_SOLO_VER_PACKING = ("MARKETING", "GARANTIAS", "IMPORTACIONES", "OPERACIONES")
_POST_POR_ROL = {
    "IMPORTACIONES": ("/api/fotos-fuentes/packing/{prefijo}/{numero}/chat", "/api/fotos-fuentes/push/suscripcion"),
    "OPERACIONES": ("/api/fotos-fuentes/push/suscripcion",),
}


def require_ver_packing(request: Request, user=Depends(require_authenticated_user)):
    """Router de fotos-fuentes: calidad y administración como siempre; MARKETING
    y GARANTIAS solo lectura; IMPORTACIONES, lectura y el chat. Se compara la PLANTILLA de la ruta que calzó, nunca la URL
    cruda (`/{modo}/{modelo}/{tipo}` calzaría con cualquier texto)."""
    if user["role"] not in _ROLES_SOLO_VER_PACKING:
        return require_calidad_o_admin(user)
    plantilla = getattr(request.scope.get("route"), "path", "")
    escribe = _POST_DE_MARKETING + _POST_POR_ROL.get(user["role"], ())
    if request.method in ("GET", "HEAD") or (request.method == "POST" and plantilla in escribe):
        return user
    raise AuthorizationError("Tu usuario solo puede ver los packings.")


#: SOLICITANTE (2026-10-22): técnicos y personal de otras áreas. Solo alcanza el
#: almacén de repuestos (consultar y pedir) y su campana -- ningún otro router.
#: GARANTIAS: lo mismo que SOLICITANTE, más ver los packings (require_ver_packing).
#: IMPORTACIONES: sin almacén (`require_almacen`), pero con chats y avisos propios.
#: OPERACIONES: sin almacén ni chats; su campana y sus avisos.
ROLES_TODOS = (*almacen_repuestos_service.ROLES_CON_ALMACEN, "IMPORTACIONES", "OPERACIONES")


def require_operaciones(user=Depends(require_authenticated_user)):
    """Router de operaciones (2026-12-18, docs/OPERACIONES.md): OPERACIONES y administración."""
    if user["role"] not in ("ADMINISTRADOR", "OPERACIONES"):
        raise AuthorizationError("Tu usuario no entra a Operaciones.")
    return user


def require_almacen(user=Depends(require_authenticated_user)):
    """Router del almacén de repuestos."""
    if user["role"] not in almacen_repuestos_service.ROLES_CON_ALMACEN:
        raise AuthorizationError("Tu usuario no entra al almacén de repuestos.")
    return user


def require_usuario(user=Depends(require_authenticated_user)):
    """Cualquier rol menos MARKETING: chats, notificaciones propias y mascota."""
    if user["role"] not in ROLES_TODOS:
        raise AuthorizationError("Tu usuario no tiene un rol válido para este recurso.")
    return user


def require_permiso(permiso: str):
    """Permiso funcional (ver permisos_service): autoridad DENTRO de una
    función que el rol ya alcanza. Se usa SUMADO a la dependencia de rol de
    la ruta, nunca en su lugar. Con `AUTH_ENABLED=false` (depuración local)
    no se exige, igual que el resto de este módulo."""
    if permiso not in permisos_service.PERMISOS:
        raise ValueError(f"Permiso desconocido '{permiso}'.")  # error de programación, falla al importar

    def _dependencia(user=Depends(require_authenticated_user), settings: Settings = Depends(get_settings)):
        if not settings.AUTH_ENABLED:
            return user
        with history_db.session(settings.META_DB_PATH) as conn:
            permitido = permisos_service.tiene(conn, user["username"], permiso)
        if not permitido:
            raise AuthorizationError("No tienes la autoridad para esta acción.")
        return user

    return _dependencia


def get_current_device_id(
    request: Request, _user=Depends(require_ver_packing), settings: Settings = Depends(get_settings),
) -> str:
    """Identidad del dispositivo que hace la petición -- dueño del candado
    independiente de captura de fuentes (docs/CAPTURA_FUENTES_EQUIPO.md).
    `"local"` fijo con `AUTH_ENABLED=false` (depuración local puntual, mismo
    bypass que el resto de este módulo): no hay cookie de dispositivo que leer."""
    if not settings.AUTH_ENABLED:
        return "local"
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = device_service.get_by_token(
            conn, request.cookies.get(settings.DEVICE_COOKIE_NAME), pepper=settings.SESSION_SECRET,
        )
    if fila is None:
        raise DeviceNotAuthorizedError("Este dispositivo ya no está autorizado.")
    return fila["device_id"]


def require_device_admin(
    request: Request, user=Depends(require_admin), settings: Settings = Depends(get_settings),
):
    """Administración de dispositivos: solo el administrador y SOLO desde su
    dispositivo principal (ver device_service.puede_administrar_dispositivos)."""
    if not settings.AUTH_ENABLED:
        return user
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = device_service.get_by_token(
            conn, request.cookies.get(settings.DEVICE_COOKIE_NAME), pepper=settings.SESSION_SECRET,
        )
        permitido = device_service.puede_administrar_dispositivos(fila, user["username"], settings)
    if not permitido:
        raise AuthorizationError(
            "La administración de dispositivos solo está disponible para el administrador "
            "desde su dispositivo principal."
        )
    return user
