"""Endpoints de autenticación (Etapa 6). `/login` y `/status` son públicos;
`/logout` no exige sesión válida (cerrar sesión sobre una sesión ya inválida
es un no-op exitoso, no un error); `/me` y `/change-password` requieren
sesión. Ningún endpoint de este router expone el hash de contraseña ni el
token crudo de otra sesión.
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.deps import comprobar_horario, debe_cambiar_password, get_current_user, require_sesion
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, DeviceNotAuthorizedError
from app.core.rate_limit import rate_limit
from app.core.response import error_response, success_response
from app.models.auth import AuthStatus, ChangePasswordRequest, LoginRequest, LoginResponse, UserPublic
from app.models.device import DeviceRecoveryRequest
from app.services import (
    auth_service, device_service, history_db, mi_celular_service, notification_service, permisos_service, supabase_lectura,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _is_https(http_request: Request, settings: Settings) -> bool:
    """Secure=true si la config lo fuerza O si la petición llegó por HTTPS.
    request.url.scheme ya refleja X-Forwarded-Proto cuando uvicorn corre con
    --proxy-headers --forwarded-allow-ips (ver scripts remotos) -- Tailscale
    Funnel termina TLS y reenvía a 127.0.0.1:8000 marcando ese header."""
    return settings.AUTH_COOKIE_SECURE or http_request.url.scheme == "https"


def _usuario_publico(settings: Settings, username: str, role: str, debe_cambiar: bool) -> UserPublic:
    with history_db.session(settings.META_DB_PATH) as conn:
        permisos = permisos_service.de_usuario(conn, username)
    return UserPublic(username=username, role=role, debe_cambiar_password=debe_cambiar, permisos=permisos)


def _set_session_cookie(response: Response, http_request: Request, settings: Settings, token: str) -> None:
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        max_age=settings.SESSION_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=_is_https(http_request, settings),
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path="/",
    )


def _set_device_cookie(response: Response, http_request: Request, settings: Settings, token: str) -> None:
    """Cookie del dispositivo: larga vida (la autorización la controla el
    servidor por `expira_at`, no la cookie), HttpOnly para que ningún script
    la lea, y `Secure`/`SameSite` con el mismo criterio que la de sesión."""
    response.set_cookie(
        key=settings.DEVICE_COOKIE_NAME,
        value=token,
        max_age=365 * 24 * 3600,
        httponly=True,
        secure=_is_https(http_request, settings),
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path="/",
    )


@router.post("/login", dependencies=[Depends(rate_limit("login", limit=20, window_seconds=60))])
def login(request: LoginRequest, response: Response, http_request: Request, tareas: BackgroundTasks,
          settings: Settings = Depends(get_settings)):
    if not settings.AUTH_ENABLED:
        raise AuthenticationError("La autenticación está deshabilitada por configuración del servidor.")

    # 1. Credenciales. Si son incorrectas, esto lanza y nada más ocurre --
    #    nunca se crea una solicitud de dispositivo para un intento fallido.
    result = auth_service.login(
        settings, username=request.username, password=request.password,
        ip=http_request.client.host if http_request.client else None,
    )

    # 1b. Horario laboral: antes del dispositivo y de Supabase; la sesión recién
    #     creada se descarta para que no quede un token utilizable.
    try:
        comprobar_horario(settings, result.username)
    except Exception:
        auth_service.logout(settings, result.token)
        raise

    # 2. Dispositivo. Credenciales correctas NO bastan: si el dispositivo no
    #    está autorizado se crea una solicitud PENDIENTE y NO se emite sesión.
    with history_db.session(settings.META_DB_PATH) as conn:
        check = device_service.registrar_o_verificar(
            conn,
            token=http_request.cookies.get(settings.DEVICE_COOKIE_NAME),
            username=result.username,
            settings=settings,
            user_agent=http_request.headers.get("user-agent"),
            ip=http_request.client.host if http_request.client else None,
        )

    if not check.autorizado:
        # La sesión recién creada por auth_service se descarta: un dispositivo
        # pendiente no debe conservar un token de sesión utilizable.
        auth_service.logout(settings, result.token)
        # La respuesta de error se construye AQUÍ en vez de lanzar la
        # excepción. Motivo (defecto real encontrado por las pruebas): al
        # lanzar, FastAPI descarta este objeto `Response` y el manejador de
        # DomainError crea uno nuevo, así que la cookie del dispositivo NUNCA
        # llegaba al navegador -- cada intento de inicio de sesión creaba otra
        # solicitud pendiente distinta y aprobar el dispositivo era imposible.
        error = DeviceNotAuthorizedError(check.mensaje, estado=check.estado)
        respuesta = JSONResponse(
            status_code=error.status_code,
            content=error_response(error.codigo, error.mensaje),
        )
        if check.token_nuevo:
            _set_device_cookie(respuesta, http_request, settings, check.token_nuevo)
        return respuesta

    # 3. «Es mi celular» (2026-12-12): solo para quien marcó el suyo. Mismo criterio que arriba: sin
    #    confirmar no queda sesión, y la cookie del dispositivo sí llega (es la que se confirma).
    with history_db.session(settings.META_DB_PATH) as conn:
        falta = mi_celular_service.exigir_confirmacion(
            conn, username=result.username, device_id=check.device_id,
            ip=http_request.client.host if http_request.client else None)
    if falta is not None:
        auth_service.logout(settings, result.token)
        if falta.avisar:
            tareas.add_task(
                notification_service.push_a_usuario, settings, result.username, "¿Eres tú?",
                "Alguien quiere entrar con tu usuario desde otro dispositivo. Ábrelo para decir si eres tú.", "/",
                categoria=None)
        respuesta = JSONResponse(status_code=403, content=error_response("CONFIRMA_EN_TU_CELULAR", falta.mensaje))
        if check.token_nuevo:
            _set_device_cookie(respuesta, http_request, settings, check.token_nuevo)
        return respuesta

    if check.token_nuevo:
        _set_device_cookie(response, http_request, settings, check.token_nuevo)
    _set_session_cookie(response, http_request, settings, result.token)
    if not result.debe_cambiar_password:
        supabase_lectura.conceder_en_segundo_plano(settings, result.username, request.password)
    payload = LoginResponse(
        user=_usuario_publico(settings, result.username, result.role, result.debe_cambiar_password),
        expires_minutes=result.expires_minutes,
    )
    return success_response(payload)


@router.post(
    "/device-recovery",
    dependencies=[Depends(rate_limit("device-recovery", limit=5, window_seconds=300))],
)
def device_recovery(
    request: DeviceRecoveryRequest, response: Response, http_request: Request,
    settings: Settings = Depends(get_settings),
):
    """Alta del PRIMER celular administrador y recuperación posterior.

    Exige CREDENCIALES VÁLIDAS **y** un código de un solo uso generado desde
    el equipo local (`scripts/recuperar_dispositivo_principal.py`). Ninguno de
    los dos basta por separado, y el código caduca en minutos.

    Es también el arranque del sistema: sin un principal, nadie puede aprobar
    dispositivos, así que este es el único camino para crear el primero. No
    existe ninguna ruta pública ni ningún secreto en el código para hacerlo.
    """
    if not settings.AUTH_ENABLED:
        raise AuthenticationError("La autenticación está deshabilitada por configuración del servidor.")

    result = auth_service.login(
        settings, username=request.username, password=request.password,
        ip=http_request.client.host if http_request.client else None,
    )

    with history_db.session(settings.META_DB_PATH) as conn:
        check = device_service.registrar_o_verificar(
            conn, token=http_request.cookies.get(settings.DEVICE_COOKIE_NAME),
            username=result.username, settings=settings,
            user_agent=http_request.headers.get("user-agent"),
            ip=http_request.client.host if http_request.client else None,
        )
        if check.device_id is None:
            raise DeviceNotAuthorizedError("No se pudo identificar el dispositivo.", estado=check.estado)
        device_service.consagrar_principal_con_codigo(
            conn, codigo=request.codigo, device_id=check.device_id,
            settings=settings, nombre=request.nombre,
        )
        # Quien recupera el acceso suele haber perdido el celular con que confirmaba: no puede quedar afuera.
        mi_celular_service.quitar(conn, result.username, actor="recuperacion_local")

    if check.token_nuevo:
        _set_device_cookie(response, http_request, settings, check.token_nuevo)
    _set_session_cookie(response, http_request, settings, result.token)
    return success_response(LoginResponse(
        user=_usuario_publico(settings, result.username, result.role, result.debe_cambiar_password),
        expires_minutes=result.expires_minutes,
    ))


@router.post("/logout")
def logout(response: Response, http_request: Request, settings: Settings = Depends(get_settings)):
    token = http_request.cookies.get(settings.AUTH_COOKIE_NAME)
    if token:
        auth_service.logout(settings, token)
    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME, path="/",
        secure=_is_https(http_request, settings), samesite=settings.AUTH_COOKIE_SAMESITE,
    )
    return success_response({"cerrado": True})


@router.get("/me")
def me(user=Depends(require_sesion), settings: Settings = Depends(get_settings)):
    # `require_sesion` y no `require_authenticated_user`: con contraseña
    # temporal también hay que poder saber quién soy y que debo cambiarla.
    publico = _usuario_publico(settings, user["username"], user["role"], debe_cambiar_password(user))
    if isinstance(user, dict) and user.get("viendo_como"):
        publico.viendo_como, publico.permisos = user["viendo_como"], []  # los permisos son del administrador, no del rol
    return success_response(publico)


@router.get("/status")
def status(user=Depends(get_current_user), settings: Settings = Depends(get_settings)):
    return success_response(AuthStatus(auth_enabled=settings.AUTH_ENABLED, authenticated=user is not None))


@router.get("/confirmacion", dependencies=[Depends(rate_limit("confirmacion", limit=240, window_seconds=60))])
def confirmacion(http_request: Request, settings: Settings = Depends(get_settings)):
    """La pantalla de ingreso pregunta si ya se confirmó en el celular. Público: solo responde por el
    dispositivo de la cookie y nunca dice de quién es ni qué número espera."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = device_service.get_by_token(
            conn, http_request.cookies.get(settings.DEVICE_COOKIE_NAME), pepper=settings.SESSION_SECRET)
        estado = mi_celular_service.estado_ingreso(conn, fila["device_id"] if fila else None)
    return success_response({"estado": estado})


@router.post("/change-password")
def change_password(
    request: ChangePasswordRequest, http_request: Request,
    user=Depends(require_sesion), settings: Settings = Depends(get_settings),
):
    with history_db.session(settings.META_DB_PATH) as conn:
        row = auth_service.get_user(conn, user["username"])
        if row is None or not auth_service.verify_password(
            request.current_password, row["password_hash"], row["password_salt"]
        ):
            raise AuthenticationError("La contraseña actual no es correcta.")
        if request.new_password == request.current_password:
            raise AuthenticationError("La contraseña nueva debe ser distinta de la actual.")
        # También quita la obligación de cambiarla (contraseña temporal, Fase 3).
        auth_service.set_password(conn, user["username"], request.new_password)
        # Y cierra las demás sesiones abiertas con la contraseña anterior.
        auth_service.cerrar_otras_sesiones(
            conn, user["username"], http_request.cookies.get(settings.AUTH_COOKIE_NAME), pepper=settings.SESSION_SECRET,
        )
    supabase_lectura.conceder_en_segundo_plano(settings, user["username"], request.new_password)
    return success_response({"cambiada": True})
