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


class UnknownPendingFilterError(DomainError):
    """Filtro de pendientes que no existe en el catálogo. Es un 422 explícito
    a propósito: ignorarlo devolvería el catálogo entero con aspecto de
    subconjunto filtrado, y el usuario creería estar viendo los productos de
    un pendiente."""

    codigo = "FILTRO_PENDIENTE_DESCONOCIDO"
    status_code = 422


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


class FueraDeHorarioError(DomainError):
    """Fuera de HORARIO_LABORAL (2026-11-06). 401 para que el frontend cierre
    la sesión local y lleve a /login, donde se ve este mensaje."""
    codigo = "FUERA_DE_HORARIO"
    status_code = 401


class AccountLockedError(DomainError):
    """Límite de intentos fallidos alcanzado -- bloqueo temporal (sección 8)."""
    codigo = "CUENTA_BLOQUEADA"
    status_code = 401


class AuthorizationError(DomainError):
    """Sesión válida pero rol insuficiente -- el frontend debe mostrar acceso denegado, no redirigir a login."""
    codigo = "ACCESO_DENEGADO"
    status_code = 403


class ViendoComoError(DomainError):
    """El administrador está en «Ver como» otro rol (2026-12-19): se mira, no se guarda. 423 y no 403: la pantalla
    muestra este mensaje tal cual, y una foto en cola espera en el celular en vez de perderse."""
    codigo = "VIENDO_COMO"
    status_code = 423


class PasswordChangeRequiredError(DomainError):
    """Sesión válida con contraseña TEMPORAL (Fase 3, 2026-10-06): no alcanza
    ningún endpoint salvo /api/auth/me, /api/auth/change-password y
    /api/auth/logout hasta cambiarla. El frontend lleva a /cuenta/contrasena."""
    codigo = "CAMBIO_DE_CONTRASENA_REQUERIDO"
    status_code = 403


class UsuarioOperationError(DomainError):
    """Cambio de usuario que las reglas no permiten (pantalla «Usuarios»)."""
    codigo = "OPERACION_USUARIO_INVALIDA"
    status_code = 400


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


# --- Procesamiento de fondo de imágenes (fase 2026-08-29) ---------------

class ImageBackgroundDerivativeNotFoundError(DomainError):
    """`GET .../image?variant=derived` cuando no existe ningún derivado
    APROBADO para este SKU -- nunca sirve un candidato pendiente o rechazado
    con la etiqueta oficial de la ficha (sección 7: "no convertir
    automáticamente una variante imperfecta en la imagen oficial")."""
    codigo = "IMAGEN_DERIVADA_NO_DISPONIBLE"
    status_code = 404


# --- Fase Tailscale Funnel: rate limiting (sección 18) ------------------

class TogroupBatchNotFoundError(DomainError):
    codigo = "LOTE_TOGROUP_NO_ENCONTRADO"
    status_code = 404


class DescripcionSolicitudNoEditableError(DomainError):
    codigo = "DESCRIPCION_SOLICITUD_NO_EDITABLE"
    status_code = 409


class TogroupBatchEnCursoError(DomainError):
    """Ya hay un lote en la etapa de scraping TOGroup -- un solo Chrome de
    TOGroup posible a la vez en esta PC (ver plan de la fase 2026-09-02)."""
    codigo = "LOTE_TOGROUP_EN_CURSO"
    status_code = 409


class TogroupPipelineNoConfiguradoError(DomainError):
    """TOGROUP_PIPELINE_DIR/TOGROUP_PIPELINE_VENV_PYTHON no están configurados."""
    codigo = "TOGROUP_PIPELINE_NO_CONFIGURADO"
    status_code = 503


class TogroupBatchNoActivoError(DomainError):
    """Se pidió cancelar un lote que ya llegó a un estado final -- no hay
    nada corriendo que cancelar (corte 1.1)."""
    codigo = "LOTE_TOGROUP_NO_ACTIVO"
    status_code = 409


class TogroupPackingInvalidoError(DomainError):
    """Modo packing sin prefijo/número, o sin coincidencias NEW para ese
    packing en DESCARGA CONTENEDORES.xlsx (corte 1.1)."""
    codigo = "PACKING_TOGROUP_INVALIDO"
    status_code = 400


class TogroupSpecsLineasInvalidoError(DomainError):
    """Ruta inválida para el Excel de medida/peso (`specs_lineas.source_excel`
    de `config.json`) -- mismas reglas de validación que packing."""
    codigo = "TOGROUP_SPECS_LINEAS_INVALIDO"
    status_code = 400


class TogroupPipelineDirInvalidoError(DomainError):
    """Ruta inválida para TOGROUP_PIPELINE_DIR (override en la base auxiliar,
    no en config.json -- ese archivo vive DENTRO de esta carpeta)."""
    codigo = "TOGROUP_PIPELINE_DIR_INVALIDO"
    status_code = 400


class TogroupPackingSinColumnaNewError(DomainError):
    """El archivo real de contenedores no tiene columna 'NEW' hoy (corte 1.1,
    confirmado corriendo el propio extraer_modelos_packing_new.py original:
    falla igual). Distinto del genérico PACKING_TOGROUP_INVALIDO para que el
    frontend muestre un mensaje específico y no intente adivinar ni
    seleccionar todos los modelos."""
    codigo = "TOGROUP_PACKING_SIN_COLUMNA_NEW"
    status_code = 422


class TogroupFuentesNoDisponiblesError(DomainError):
    """El item todavía no tiene fuentes/prompt preparados (fase 2A) -- por
    ejemplo, no llegó a ESPERANDO_COPILOT, o la preparación falló."""
    codigo = "TOGROUP_FUENTES_NO_DISPONIBLES"
    status_code = 404


# --- Bridge Selenium de Copilot (fase 2B) --------------------------------

class TogroupCopilotNoConfiguradoError(DomainError):
    """COPILOT_CHROME_PROFILE_DIR no está configurado (ver .env.example)."""
    codigo = "TOGROUP_COPILOT_NO_CONFIGURADO"
    status_code = 503


class TogroupCopilotSesionNoIniciadaError(DomainError):
    """El perfil de Chrome dedicado no tiene una sesión de Copilot iniciada
    todavía -- nunca se intenta iniciar sesión automáticamente (encargo
    explícito): hay que abrir el perfil y loguearse a mano una vez."""
    codigo = "COPILOT_SESION_NO_INICIADA"
    status_code = 503


class TogroupCopilotOcupadoError(DomainError):
    """Ya hay un item en ENVIANDO_COPILOT/PROCESANDO_COPILOT -- un solo
    navegador, un solo item activo a la vez en toda la app."""
    codigo = "TOGROUP_COPILOT_OCUPADO"
    status_code = 409


class TogroupCopilotItemEstadoInvalidoError(DomainError):
    """El item no está en el estado que la operación pedida exige (por
    ejemplo, /start sobre un item que no está en ESPERANDO_COPILOT, o
    /audit-answer sobre uno sin auditoría pendiente)."""
    codigo = "TOGROUP_COPILOT_ITEM_ESTADO_INVALIDO"
    status_code = 409


class TogroupCopilotAuditoriaModeloInvalidoError(DomainError):
    """La respuesta de auditoría llegó para un modelo distinto al que tiene
    la pregunta pendiente -- nunca se aplica a otro item/lote por error."""
    codigo = "TOGROUP_COPILOT_AUDITORIA_MODELO_INVALIDO"
    status_code = 409


class TogroupCopilotNavegadorNoAbiertoError(DomainError):
    """Se pidió cerrar el perfil pero no hay ningún WebDriver abierto."""
    codigo = "TOGROUP_COPILOT_NAVEGADOR_NO_ABIERTO"
    status_code = 409


# --- Fase 2B.1 -------------------------------------------------------------

class TogroupCopilotUrlConversacionNoDisponibleError(DomainError):
    """Tras enviar, la SPA no cambió a una URL específica de conversación
    dentro del timeout -- no se puede garantizar la continuidad de la
    conversación (ver `copilot_url_utils.es_url_conversacion_especifica`)."""
    codigo = "TOGROUP_COPILOT_URL_CONVERSACION_NO_DISPONIBLE"
    status_code = 409


class TogroupCopilotAdjuntoInvalidoError(DomainError):
    """Un adjunto (imagen/manual) no pasó la validación de seguridad:
    traversal, extensión no permitida, archivo ausente, o no corresponde al
    modelo del item -- nunca se sube a Selenium."""
    codigo = "TOGROUP_COPILOT_ADJUNTO_INVALIDO"
    status_code = 422


class TogroupCopilotAdjuntoCargaFallidaError(DomainError):
    """Un adjunto cambió entre el snapshot y el intento de subida (TOCTOU) --
    no se hace clic en Enviar. Condición local y transitoria: es seguro
    reintentar, el archivo se vuelve a leer del disco en el próximo intento."""
    codigo = "TOGROUP_COPILOT_ADJUNTO_CARGA_FALLIDA"
    status_code = 409


class TogroupCopilotAdjuntoRechazadoError(DomainError):
    """Copilot mismo reportó un error al cargar el adjunto ya subido -- no es
    una condición local ni transitoria: el mismo archivo produce el mismo
    rechazo en cada intento, así que nunca se reintenta solo (requiere
    revisión manual del archivo)."""
    codigo = "TOGROUP_COPILOT_ADJUNTO_RECHAZADO"
    status_code = 409


class TogroupCopilotLimiteDiarioError(DomainError):
    """Copilot mostró su aviso de límite diario de chats en vez de responder
    (2026-11-23: desde noviembre Microsoft limita Copilot Chat en cuentas sin
    licencia de Microsoft 365 Copilot). Reintentar no sirve hasta que el
    límite se renueve: el puente pausa la cola y la reanuda el usuario."""
    codigo = "TOGROUP_COPILOT_LIMITE_DIARIO"
    status_code = 429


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


class TogroupCopilotFuenteConflictivaError(DomainError):
    """Hay más de una coincidencia para una fuente (ej. varias imágenes
    MODELO_A) -- nunca se elige una arbitrariamente."""
    codigo = "TOGROUP_COPILOT_FUENTE_CONFLICTIVA"
    status_code = 422


class TogroupReprocesoInvalidoError(DomainError):
    """El reprocesamiento manual de una respuesta guardada no se puede
    ejecutar en el estado actual del item (ej. no está en ERROR, o no tiene
    respuesta_cruda_copilot guardada)."""
    codigo = "TOGROUP_REPROCESO_INVALIDO"
    status_code = 409


class TogroupPromptVersionInvalidaError(DomainError):
    """No se puede fijar esa versión de plantilla en este item (fase 2B.2):
    la versión no existe, el item no está en ESPERANDO_COPILOT, o ya tuvo un
    envío real a Copilot -- en ese último caso cambiarle la plantilla
    reescribiría la evidencia de qué se le mandó."""
    codigo = "TOGROUP_PROMPT_VERSION_INVALIDA"
    status_code = 409


class TogroupPlantillaInvalidaError(DomainError):
    """La plantilla personalizada editada desde la interfaz (fase 2026-09-03)
    no conserva los marcadores obligatorios ("modelo", "descripcion",
    "especificaciones", "manual_estado", "imagen_estado") -- nunca se guarda
    una plantilla que rompería `construir_prompt_determinista`."""
    codigo = "TOGROUP_PLANTILLA_INVALIDA"
    status_code = 422


class TogroupCopilotEnvioDuplicadoError(DomainError):
    """El item ya tiene evidencia de un envío previo (intentos > 0, token de
    ejecución, chat_url o respuesta cruda). NUNCA se reenvía automáticamente:
    un segundo mensaje sobre el mismo producto es indistinguible de un
    duplicado real para quien lo lea del otro lado."""
    codigo = "TOGROUP_COPILOT_ENVIO_DUPLICADO"
    status_code = 409


class RateLimitExceededError(DomainError):
    """Límite de solicitudes excedido para este recurso. `retry_after_seconds`
    se traduce al header Retry-After en app/main.py."""
    codigo = "LIMITE_DE_TASA_EXCEDIDO"
    status_code = 429

    def __init__(self, mensaje: str, retry_after_seconds: int):
        super().__init__(mensaje)
        self.retry_after_seconds = retry_after_seconds


class TogroupRepuestosTotalEntradaInvalidaError(DomainError):
    """La lista pegada para la ficha de repuestos TOTAL (2026-09-30) no se
    puede procesar en conjunto (p. ej. supera el máximo de filas). Los errores
    por fila NO llegan aquí: se devuelven junto con las fichas generadas."""
    codigo = "TOGROUP_REPUESTOS_TOTAL_ENTRADA_INVALIDA"
    status_code = 422


class TogroupRepuestosRecolectorOcupadoError(DomainError):
    """Ya hay una recolección de AMS/togroup en curso (un solo Chrome)."""
    codigo = "TOGROUP_REPUESTOS_RECOLECTOR_OCUPADO"
    status_code = 409
