"""Configuración centralizada. Ninguna ruta absoluta debe escribirse fuera de aquí."""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT_DEFAULT = Path(__file__).resolve().parents[3]
_ENV_FILE = _PROJECT_ROOT_DEFAULT / ".env"


class ConfigurationError(RuntimeError):
    """Error de configuración detectado al iniciar el backend. Mensaje siempre en español."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000

    PROJECT_ROOT: Path = _PROJECT_ROOT_DEFAULT
    EXCEL_PATH: Path
    ZK_PATH: Path
    BACKUP_DIR: Path = _PROJECT_ROOT_DEFAULT / "backups"
    TEMP_DIR: Path = _PROJECT_ROOT_DEFAULT / "temp"
    LOG_DIR: Path = _PROJECT_ROOT_DEFAULT / "logs"
    REPORT_DIR: Path = _PROJECT_ROOT_DEFAULT / "reports"
    LOCK_DIR: Path = _PROJECT_ROOT_DEFAULT / "locks"
    DATA_DIR: Path = _PROJECT_ROOT_DEFAULT / "data"

    # Compatible con rutas locales de Windows y rutas UNC (\\servidor\recurso\...);
    # pathlib.Path no requiere tratamiento especial para ninguna de las dos.
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    EXCEL_CACHE_TTL_SECONDS: int = 300
    MAX_BULK_SEARCH_ITEMS: int = 500

    # --- Fase PWA / origen único (2026-08-05, ver docs/SINGLE_ORIGIN_ARCHITECTURE.md) ---
    # Carpeta del build de producción de Vite (`npm run build` -> frontend/dist).
    # Si no existe, el backend sigue funcionando (modo API-only / desarrollo con
    # Vite dev server aparte) -- servir el frontend es opcional, nunca bloquea
    # el arranque (a diferencia de EXCEL_PATH/ZK_PATH).
    FRONTEND_DIST_DIR: Path = _PROJECT_ROOT_DEFAULT / "frontend" / "dist"
    # Apaga /docs, /redoc, /openapi.json cuando se publique -- en desarrollo y
    # en esta fase de validación local se deja en true (sección 21 del encargo).
    API_DOCS_ENABLED: bool = True

    # --- Etapa 5: guardado seguro (ver docs/SAFE_SAVE_PIPELINE.md) ---------
    # Interruptor maestro. En falso, ningún flujo de guardado puede
    # reemplazar el XLSM original -- solo puede llegar hasta READY_TO_REPLACE
    # o REPLACE_DISABLED. Confirmado por instrucción explícita: debe partir
    # en false y no se habilita en esta etapa.
    WRITE_ENABLED: bool = False
    # Interruptor independiente y adicional: incluso si WRITE_ENABLED fuera
    # true en el futuro, el reemplazo del XLSM ORIGINAL específicamente
    # requiere este segundo interruptor -- doble candado deliberado.
    ALLOW_ORIGINAL_REPLACEMENT: bool = False
    # Modo simulación por defecto: true = nunca reemplaza el destino, aunque
    # WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT estén en true.
    DRY_RUN: bool = True
    # Copia AISLADA (nunca el XLSM original ni una ruta de producción) sobre
    # la que /api/save/dry-run tiene permitido ejercitar el pipeline completo
    # (lock -> backup -> temporal -> escritor -> verificación). Debe
    # configurarse explícitamente; nunca se acepta una ruta del usuario.
    DRY_RUN_TARGET_PATH: Optional[Path] = None
    # Carpeta productiva autorizada en red (documentada desde la fase
    # 2026-08-06, "no usar todavía" -- YA está presente en el `.env` real
    # como referencia informativa, sin que ningún código la exigiera hasta
    # ahora). `production_path_guard` exige que EXCEL_PATH viva
    # DIRECTAMENTE dentro de esta carpeta -- pero SOLO si
    # `ENFORCE_PRODUCTION_PATH_GUARD=true` además de esto (ver esa
    # variable): la mera presencia de `PRODUCTION_ROOT` en `.env` NUNCA
    # basta para activar la barrera, precisamente porque ya estaba puesta
    # ahí como referencia antes de que existiera esta comprobación --
    # activarla solo por su presencia habría bloqueado inmediatamente la
    # aplicación real hoy (EXCEL_PATH sigue siendo local). Confirmado con
    # una prueba real antes de decidir este diseño (ver
    # test_production_path_guard.py).
    PRODUCTION_ROOT: Optional[Path] = None
    # Interruptor EXPLÍCITO, independiente de PRODUCTION_ROOT, que activa la
    # comprobación "EXCEL_PATH debe vivir dentro de PRODUCTION_ROOT" en
    # `production_path_guard`. Por defecto false -- una futura sesión debe
    # encenderlo a propósito (junto con configurar EXCEL_PATH/PRODUCTION_ROOT
    # de verdad) el día que la producción de red esté realmente lista; nunca
    # se activa por accidente ni por la sola presencia de otras variables.
    ENFORCE_PRODUCTION_PATH_GUARD: bool = False
    # Archivo LEGACY explícitamente protegido (el XLSM que ya existía en la
    # carpeta de red antes de este proyecto, en uso activo por el equipo
    # SAFARI) -- `production_path_guard` lo rechaza como origen/destino de
    # cualquier operación de escritura, en cualquier modo, si está
    # configurado. Nunca se asume su valor; sin configurar, esta protección
    # específica simplemente no se activa (no hay nada que comparar).
    LEGACY_EXCEL_PATH: Optional[Path] = None
    # Corrección 3 (revisión previa al primer despliegue, 2026-08-06): el
    # precheck (`production_readiness_service`) es de solo lectura por
    # defecto -- NO crea/borra archivos de diagnóstico en BACKUP_DIR/
    # LOCK_DIR/TEMP_DIR salvo que esto se active explícitamente. En false,
    # esos permisos se reportan como PERMISO_DE_ESCRITURA_NO_VERIFICADO
    # (mejor esfuerzo vía os.access, nunca crítico) en vez de asumirlos.
    PRECHECK_ALLOW_WRITE_PROBE: bool = False

    META_DB_PATH: Path = _PROJECT_ROOT_DEFAULT / "data" / "bd_mejorada_meta.sqlite3"
    PREVIEW_EXPIRE_MINUTES: int = 30
    LOCK_EXPIRE_SECONDS: int = 300
    LOCK_HEARTBEAT_SECONDS: int = 30

    # Política de retención (sección 24) -- solo cálculo/listado en esta
    # etapa, ninguna eliminación automática (ver retention_service.py).
    BACKUP_RETENTION_COUNT: int = 20
    BACKUP_RETENTION_DAYS: int = 90
    TEMP_RETENTION_HOURS: int = 48
    FAILED_ARTIFACT_RETENTION_DAYS: int = 180

    # Política de historial (sección 17): límite razonable para un valor de
    # texto individual antes de preferir hash+referencia en vez de guardarlo
    # completo. Ver docs/EXTERNAL_AUDIT_LOG.md para la política documentada.
    HISTORY_TEXT_MAX_LENGTH: int = 4000

    # --- Etapa 6: autenticación real (ver docs/AUTHENTICATION.md) ----------
    AUTH_ENABLED: bool = True
    # Pepper mezclado en el hash del token de sesión (no firma JWT -- las
    # sesiones son tokens opacos de alta entropía, el servidor solo guarda su
    # hash). Nunca en .env.example; en development/test se genera uno
    # efímero por proceso si falta (ver validate_settings) -- las sesiones no
    # sobreviven un reinicio del backend en ese caso, aceptable para un solo
    # administrador local.
    SESSION_SECRET: str = ""
    SESSION_EXPIRE_MINUTES: int = 480
    # Nombre del administrador (renombrado de `admin` a `JOLARTE` el
    # 2026-08-13). Solo es el valor POR DEFECTO para scripts como
    # create_admin.py; el usuario real vive en la tabla `users` y lo renombra
    # `history_db.migrate_admin_username`, no esta constante.
    ADMIN_USERNAME: str = "JOLARTE"

    # Autorización de dispositivos (fase 2026-08-13).
    DEVICE_COOKIE_NAME: str = "gtg_device"
    #: Duración EXACTA de la autorización, desde el momento de aprobarla. La
    #: actividad posterior NO la extiende (requisito explícito).
    DEVICE_APPROVAL_DAYS: int = 7
    #: Una solicitud pendiente caduca si nadie la resuelve, para que no se
    #: acumulen indefinidamente ni puedan reutilizarse mucho después.
    DEVICE_REQUEST_EXPIRE_HOURS: int = 24
    #: Ventana del código de recuperación generado desde el equipo local.
    DEVICE_RECOVERY_CODE_MINUTES: int = 15
    AUTH_COOKIE_NAME: str = "bd_mejorada_session"
    # Ahora es un PISO, no el único criterio: la cookie es Secure si esto es
    # true O si la petición llegó por HTTPS (request.url.scheme=="https",
    # ver app/api/routes/auth.py). En false, HTTP local (desarrollo) sigue
    # funcionando igual que siempre; HTTPS vía Funnel obtiene Secure=true
    # automáticamente sin tocar esta variable (fase Tailscale Funnel, 2026-08-06).
    AUTH_COOKIE_SECURE: bool = False
    AUTH_COOKIE_SAMESITE: str = "lax"
    MAX_LOGIN_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    FRONTEND_ORIGIN: str = "http://127.0.0.1:5173"

    # --- Fase Tailscale Funnel (2026-08-06, ver docs/TAILSCALE_FUNNEL_SECURITY.md) ---
    # Hosts permitidos en el header Host (TrustedHostMiddleware). Nunca se
    # codifica el hostname del tailnet aquí ni en ningún doc -- los scripts
    # remotos lo agregan en tiempo de ejecución (una sola fuente de verdad:
    # la salida real de `tailscale status`), ver scripts/tailscale_remote_helper.py.
    ALLOWED_HOSTS: str = "127.0.0.1,localhost"
    # Solo confiar en X-Forwarded-Proto/X-Forwarded-For cuando la petición
    # llega desde estas IPs (uvicorn --forwarded-allow-ips). El único proxy
    # esperado es tailscaled en la misma máquina, que reenvía por loopback.
    TRUSTED_PROXY_IPS: str = "127.0.0.1"
    RATE_LIMIT_ENABLED: bool = True


    # --- Bridge Selenium de Copilot (fase 2B, corte 2026-09-02) ------------
    # Perfil de Chrome DEDICADO a esta automatización -- singular a propósito
    # (arquitectura aprobada: un solo Chrome de Copilot a la vez), separado del
    # perfil que ya usa TOGroup (`bot_togroup.py`, fuera de este backend).
    # Nunca se guardan credenciales acá: el login es manual, una sola vez,
    # sobre este perfil (ver `POST /api/admin/copilot/profile/open`).
    COPILOT_CHROME_PROFILE_DIR: Optional[Path] = None
    # Superficie real confirmada por el usuario (2026-09-02): M365 Copilot
    # Chat. NUNCA la URL con parámetros de redirección SSO de un login
    # puntual (fromcode/refOrigin/redirfrom) -- esos son de un solo uso; la
    # base sola basta porque el perfil dedicado ya queda autenticado.
    COPILOT_URL: str = "https://m365.cloud.microsoft/chat"
    # Nombre EXACTO del modelo a seleccionar en cada chat nuevo (menú "Selector
    # de modelos" -> submenú "GPT"), confirmado por el usuario. El selector
    # (`copilot_selectors.py`) tolera un incremento de versión menor (ej. "GPT
    # 5.7 Razonamiento profundo") como alternativa documentada, nunca elige
    # otro modelo en silencio si ninguna variante coincide.
    COPILOT_MODEL_NOMBRE: str = "GPT 5.6 Razonamiento profundo"
    COPILOT_LOAD_TIMEOUT_SECONDS: float = 30.0
    # Fase 3B.1: cuánto debe mantenerse SIN CAMBIOS el host ya permitido antes
    # de darlo por estable -- ver `diagnostico_composer_copilot.esperar_host_estable`.
    # Nunca decide por sí solo (un solo tick no basta): protege contra dar por
    # bueno un host que en realidad sigue en medio de una redirección SSO.
    COPILOT_URL_ESTABILIDAD_SEGUNDOS: float = 1.0
    # "Razonamiento profundo" puede tardar minutos en una ficha con fuentes
    # largas -- más alto que cualquier otro timeout de la app a propósito.
    COPILOT_RESPONSE_TIMEOUT_SECONDS: float = 480.0
    COPILOT_POLL_INTERVAL_SECONDS: float = 1.0
    # Ventana sin cambios en el contenido para considerar una respuesta
    # estable, además de la señal primaria (botón "Copiar respuesta" en las
    # acciones del último turno) -- ver `copilot_bridge_service._esperar_respuesta_estable`.
    COPILOT_STABLE_SECONDS: float = 2.0
    # Chrome visible durante esta fase (encargo explícito). Se deja como
    # variable en vez de una constante para no tener que tocar código cuando
    # una fase futura la autorice a apagarse.
    COPILOT_HEADLESS: bool = False
    # --- Fase 2B.1: URL específica de conversación + adjuntos + coordinador -
    COPILOT_CONVERSATION_URL_TIMEOUT_SECONDS: float = 30.0
    COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS: float = 60.0

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.ALLOWED_HOSTS.split(",") if h.strip()]

    # --- Vista previa de ficha técnica: imagen de producto por SKU ---------
    # Ninguna ruta absoluta de estas carpetas se escribe en el frontend ni en
    # más de un lugar del backend -- todo pasa por image_service.py, que lee
    # estas dos rutas de aquí. Opcionales (a diferencia de EXCEL_PATH/ZK_PATH):
    # si no están configuradas o la carpeta no está disponible (p. ej. OneDrive
    # no montado), la vista previa simplemente muestra "imagen no disponible"
    # -- no se bloquea el arranque del backend por esto, a diferencia del
    # Excel principal que sí es indispensable para todo lo demás.
    PRODUCT_IMAGES_SAFARI_DIR: Optional[Path] = None
    PRODUCT_IMAGES_AUTOPARTES_DIR: Optional[Path] = None
    # Nunca se sirve `_backup_originales` -- image_service la excluye
    # explícitamente sin importar el valor de estas rutas.
    PRODUCT_IMAGE_EXTENSIONS: str = ".png,.jpg"
    PRODUCT_IMAGE_CACHE_SECONDS: int = 300

    @property
    def product_image_extensions_list(self) -> list[str]:
        return [e.strip().lower() for e in self.PRODUCT_IMAGE_EXTENSIONS.split(",") if e.strip()]

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        if self.FRONTEND_ORIGIN and self.FRONTEND_ORIGIN not in origins:
            origins.append(self.FRONTEND_ORIGIN)
        return origins


def _validate_excel_path(path: Path, expected_suffix: str, label: str) -> None:
    if not path.exists():
        raise ConfigurationError(
            f"{label} no existe en la ruta configurada: '{path}'. "
            "Verifica la variable de entorno correspondiente (ver .env.example)."
        )
    if not path.is_file():
        raise ConfigurationError(f"{label} no es un archivo válido: '{path}'.")
    if path.suffix.lower() != expected_suffix:
        raise ConfigurationError(
            f"{label} tiene una extensión inesperada ('{path.suffix}'); se esperaba '{expected_suffix}'. "
            "No se debe convertir XLSM a XLSX ni viceversa."
        )
    try:
        with open(path, "rb") as fh:
            fh.read(4)
    except OSError as exc:
        raise ConfigurationError(
            f"{label} existe pero no se pudo abrir para lectura ('{path}'): {exc}"
        ) from exc


def validate_settings(settings: Settings) -> None:
    """Falla de forma explícita y en español si el entorno no es utilizable. Nunca en silencio."""
    _validate_excel_path(settings.EXCEL_PATH, ".xlsm", "El Excel principal (EXCEL_PATH)")
    _validate_excel_path(settings.ZK_PATH, ".xlsx", "El archivo de ordenamiento (ZK_PATH)")
    for directory in (
        settings.BACKUP_DIR, settings.TEMP_DIR, settings.LOG_DIR, settings.REPORT_DIR,
        settings.LOCK_DIR, settings.DATA_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    if settings.AUTH_ENABLED and not settings.SESSION_SECRET:
        if settings.APP_ENV in ("development", "test"):
            # Efímero por proceso -- suficiente para un solo administrador
            # local; documentado en docs/AUTHENTICATION.md. Nunca se persiste.
            settings.SESSION_SECRET = secrets.token_hex(32)
        else:
            raise ConfigurationError(
                "SESSION_SECRET es obligatorio cuando AUTH_ENABLED=true fuera de development/test. "
                "Genera uno con `python -c \"import secrets; print(secrets.token_hex(32))\"` y "
                "colócalo en tu .env (nunca en .env.example ni en el repositorio)."
            )


@lru_cache
def get_settings() -> Settings:
    try:
        settings = Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        campos = ", ".join(str(err["loc"][0]) for err in exc.errors())
        raise ConfigurationError(
            f"Falta configuración obligatoria: {campos}. Copia .env.example a .env y complétalo."
        ) from exc
    validate_settings(settings)
    return settings
