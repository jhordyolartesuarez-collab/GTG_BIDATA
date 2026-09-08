"""Excepciones de dominio. Cada una lleva un código estable y un mensaje en español.

Se traducen a respuestas HTTP consistentes en app/main.py — nunca se expone un
traceback de Python al consumidor de la API (los detalles técnicos van a logs).
"""
from __future__ import annotations


class DomainError(Exception):
    codigo: str = "ERROR_DESCONOCIDO"
    status_code: int = 500

    def __init__(self, mensaje: str):
        super().__init__(mensaje)
        self.mensaje = mensaje


class ExcelFileNotFoundError(DomainError):
    codigo = "EXCEL_NO_ENCONTRADO"
    status_code = 503


class SheetNotFoundError(DomainError):
    codigo = "HOJA_NO_ENCONTRADA"
    status_code = 503


class TableNotFoundError(DomainError):
    codigo = "TABLA_NO_ENCONTRADA"
    status_code = 503


class IncompatibleHeadersError(DomainError):
    codigo = "ENCABEZADOS_INCOMPATIBLES"
    status_code = 503


class ProductNotFoundError(DomainError):
    codigo = "PRODUCTO_NO_ENCONTRADO"
    status_code = 404


class BulkInputError(DomainError):
    codigo = "ENTRADA_MASIVA_INVALIDA"
    status_code = 400


class TooManyItemsError(DomainError):
    codigo = "DEMASIADOS_ELEMENTOS"
    status_code = 400


class AmbiguousZKSourceError(DomainError):
    codigo = "FUENTE_ZK_AMBIGUA"
    status_code = 503


class ExcelReadError(DomainError):
    codigo = "ERROR_LECTURA_EXCEL"
    status_code = 503


# --- Etapa 5: guardado seguro -------------------------------------------

class WriteDisabledError(DomainError):
    """El guardado real está deshabilitado por configuración (WRITE_ENABLED=false).
    Devuelto siempre por POST /api/save/commit en esta etapa -- nunca se
    habilita ese endpoint sin un cambio de configuración explícito y futuro."""
    codigo = "WRITE_DISABLED"
    status_code = 503


class DryRunNotAllowedError(DomainError):
    codigo = "DRY_RUN_NO_DISPONIBLE"
    status_code = 403


class SaveTargetRejectedError(DomainError):
    codigo = "DESTINO_DE_GUARDADO_RECHAZADO"
    status_code = 400


class PreviewNotFoundError(DomainError):
    codigo = "PREVIEW_NO_ENCONTRADO"
    status_code = 404


# --- Etapa 6: autenticación ---------------------------------------------

class AuthenticationError(DomainError):
    """Usuario/contraseña incorrectos, o sesión ausente/inválida/expirada."""
    codigo = "CREDENCIALES_INVALIDAS"
    status_code = 401


class NotAuthenticatedError(DomainError):
    """No hay sesión válida -- el frontend debe redirigir a /login y limpiar
    su estado local ante cualquier 401 de este tipo."""
    codigo = "NO_AUTENTICADO"
    status_code = 401


class SessionExpiredError(DomainError):
    codigo = "SESION_EXPIRADA"
    status_code = 401


class AccountLockedError(DomainError):
    """Límite de intentos fallidos alcanzado -- bloqueo temporal (sección 8)."""
    codigo = "CUENTA_BLOQUEADA"
    status_code = 401


class AuthorizationError(DomainError):
    """Sesión válida pero rol insuficiente -- el frontend debe mostrar acceso denegado, no redirigir a login."""
    codigo = "ACCESO_DENEGADO"
    status_code = 403


class DeviceOperationError(DomainError):
    """Operación inválida sobre un dispositivo: no existe, ya estaba resuelta,
    código de recuperación inválido o caducado. Es un error del USUARIO (400),
    no un fallo del servidor -- por eso hereda de DomainError y lo traduce el
    manejador global, en vez de escapar como 500."""
    codigo = "OPERACION_DISPOSITIVO_INVALIDA"
    status_code = 400


class DeviceNotAuthorizedError(DomainError):
    """Credenciales correctas pero el DISPOSITIVO no está autorizado (fase
    2026-08-13). Es deliberadamente distinto de CREDENCIALES_INVALIDAS: el
    frontend debe mostrar "pendiente de autorización" y no invitar a corregir
    la contraseña, que era correcta.

    403 y no 401: la identidad quedó probada; lo que falta es permiso para
    este dispositivo.
    """
    codigo = "DISPOSITIVO_NO_AUTORIZADO"
    status_code = 403

    def __init__(self, mensaje: str, *, estado: str = "PENDIENTE") -> None:
        super().__init__(mensaje)
        self.estado = estado


# --- Vista previa de ficha técnica: imagen de producto (Etapa 9) -------

class InvalidSkuError(DomainError):
    """SKU con formato inválido para resolución de imagen (sección 15 del
    encargo: nunca se toca el sistema de archivos con un SKU que no pase
    esta validación primero)."""
    codigo = "SKU_INVALIDO"
    status_code = 400


class ProductImageNotFoundError(DomainError):
    """Usado únicamente por el endpoint binario (GET .../image), que debe
    responder 404 si no hay imagen -- el endpoint de estado (.../image/status)
    nunca lanza esta excepción, siempre responde 200 con el estado."""
    codigo = "IMAGEN_NO_ENCONTRADA"
    status_code = 404


# --- Fase Tailscale Funnel: rate limiting (sección 18) ------------------

class RateLimitExceededError(DomainError):
    """Límite de solicitudes excedido para este recurso. `retry_after_seconds`
    se traduce al header Retry-After en app/main.py."""
    codigo = "LIMITE_DE_TASA_EXCEDIDO"
    status_code = 429

    def __init__(self, mensaje: str, retry_after_seconds: int):
        super().__init__(mensaje)
        self.retry_after_seconds = retry_after_seconds


class TogroupCopilotAdjuntoRechazadoError(DomainError):
    """Copilot mismo reportó un error al cargar el adjunto ya subido -- no es
    una condición local ni transitoria: el mismo archivo produce el mismo
    rechazo en cada intento, así que nunca se reintenta solo (requiere
    revisión manual del archivo)."""
    codigo = "TOGROUP_COPILOT_ADJUNTO_RECHAZADO"
    status_code = 409


class TogroupCopilotComposerNoVacioError(DomainError):
    """El composer de Copilot tiene contenido ANTES de que `enviar_prompt`
    escriba nada -- nunca se asume que ese contenido pertenece al intento
    actual (podría ser un borrador del usuario o el residuo de un intento
    anterior sin limpiar). Se aborta sin tocar Ctrl+A/Backspace ni escribir
    una letra: la limpieza solo es segura sobre contenido que la propia
    operación escribió."""
    codigo = "TOGROUP_COPILOT_COMPOSER_NO_VACIO"
    status_code = 409


class TogroupCopilotComposerEstructuraInvalidaError(DomainError):
    """Tras escribir, los párrafos reales del composer no coinciden
    exactamente (`copilot_composer_verification.comparar_parrafos_composer`)
    con las líneas del prompt -- nunca se busca el botón Enviar en este
    caso. `motivo` lleva el código de `ComparacionParrafos.motivo`
    (`PARRAFO_FALTANTE`/`PARRAFO_ADICIONAL`/`PARRAFO_CONTENT_MISMATCH`/
    `MARCADOR_NO_RECONOCIDO`/`ESTRUCTURA_NO_LEGIBLE`) para que quede
    trazado sin necesitar una clase por cada clasificación."""
    codigo = "TOGROUP_COPILOT_COMPOSER_ESTRUCTURA_INVALIDA"
    status_code = 409

    def __init__(self, mensaje: str, motivo: str):
        super().__init__(mensaje)
        self.motivo = motivo
