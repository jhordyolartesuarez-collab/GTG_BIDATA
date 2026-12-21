"""Configuración centralizada. Ninguna ruta absoluta debe escribirse fuera de aquí."""
from __future__ import annotations

import secrets
from datetime import time
from functools import lru_cache
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02, b64urlencode
from pydantic import SecretStr, ValidationError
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
    MAX_BULK_SEARCH_ITEMS: int = 10000

    # --- Fase PWA / origen único (2026-08-05, ver docs/SINGLE_ORIGIN_ARCHITECTURE.md) ---
    # Carpeta del build de producción de Vite (`npm run build` -> frontend/dist).
    # Si no existe, el backend sigue funcionando (modo API-only / desarrollo con
    # Vite dev server aparte) -- servir el frontend es opcional, nunca bloquea
    # el arranque (a diferencia de EXCEL_PATH/ZK_PATH).
    FRONTEND_DIST_DIR: Path = _PROJECT_ROOT_DEFAULT / "frontend" / "dist"
    # Apaga /docs, /redoc, /openapi.json cuando se publique -- en desarrollo y
    # en esta fase de validación local se deja en true (sección 21 del encargo).
    API_DOCS_ENABLED: bool = True
    # Fase 2 de rendimiento (docs/RENDIMIENTO_FASE2.md): una línea por petición
    # en LOG_DIR/tiempos_peticiones.log (rotativo, sin datos de negocio). La
    # cabecera Server-Timing se envía siempre; esto solo apaga el archivo.
    REQUEST_TIMING_LOG: bool = True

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

    # --- Exportación XLSX (fase 2026-08-25, ver docs/PRODUCT_XLSX_EXPORT.md) ---
    # Clave PROPIA para firmar el manifiesto de la exportación. No se reutiliza
    # SESSION_SECRET a propósito: son dos secretos con ciclos de vida
    # distintos -- rotar el de sesión cierra sesiones, rotar este solo hace que
    # los archivos exportados antes queden "no verificados", que es un estado
    # previsto y no una avería.
    #
    # Igual que SESSION_SECRET: en development/test se genera uno efímero por
    # proceso si falta. Consecuencia honesta de eso: tras reiniciar el backend,
    # un archivo exportado antes ya no verifica su firma y se trata como NO
    # VERIFICADO. No es una pérdida de datos -- la AUTORIDAD de una exportación
    # es siempre la tabla `exports` de SQLite, nunca la hoja GTG_METADATA.
    EXPORT_SIGNING_SECRET: str = ""
    #: Días que una exportación se considera vigente para reimportarla. Pasado
    #: el plazo se marca EXPIRED; no se borra, para que su rastro siga auditable.
    EXPORT_EXPIRE_DAYS: int = 30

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
    #: Si un dispositivo nuevo debe esperar a que JOLARTE lo apruebe desde su
    #: principal. Apagado desde 2026-10-29 a pedido del usuario (la solicitud a
    #: veces no le aparecía a JOLARTE y dejaba a la persona sin poder entrar):
    #: con credenciales correctas el dispositivo queda APROBADO solo y sin
    #: vencimiento. `true` en el `.env` devuelve el flujo de aprobación de antes.
    DEVICE_APPROVAL_REQUIRED: bool = False
    #: Duración EXACTA de la autorización, desde el momento de aprobarla. La
    #: actividad posterior NO la extiende (requisito explícito).
    DEVICE_APPROVAL_DAYS: int = 7
    #: Una solicitud pendiente caduca si nadie la resuelve, para que no se
    #: acumulen indefinidamente ni puedan reutilizarse mucho después.
    DEVICE_REQUEST_EXPIRE_HOURS: int = 24
    #: Horario laboral por días, hora de Perú (2026-11-06): "DIAS=HH:MM-HH:MM;...",
    #: días ISO 1=lunes ... 7=domingo; sin "DIAS=" vale para todos. Ej.:
    #: "12345=08:00-18:00;6=08:00-14:00". Un día no listado = sin acceso. Fuera
    #: de él solo entra HORARIO_LIBRE_USUARIOS. Vacío = sin restricción.
    HORARIO_LABORAL: str = ""
    #: Usuarios sin restricción horaria, separados por coma.
    HORARIO_LIBRE_USUARIOS: str = "JOLARTE"
    # Notificaciones push (fase 2026-09-04). Claves VAPID (RFC 8292): un solo
    # par para todo el backend, no por usuario -- hay un único administrador.
    # `VAPID_PUBLIC_KEY` no es secreta (viaja al navegador como
    # applicationServerKey); `VAPID_PRIVATE_KEY` sí. Ambas en base64url del
    # punto/escalar crudo (32 bytes privado, 65 bytes público sin comprimir),
    # el mismo formato que produce `Vapid.from_string`/`from_raw` de
    # py_vapid -- nunca PEM aquí. En development/test, igual que
    # SESSION_SECRET, se genera un par efímero por proceso si falta (ver
    # validate_settings): las suscripciones push no sobreviven un reinicio
    # del backend en ese caso, aceptable para un solo administrador local.
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""

    #: Ventana del código de recuperación generado desde el equipo local.
    DEVICE_RECOVERY_CODE_MINUTES: int = 15
    AUTH_COOKIE_NAME: str = "bd_mejorada_session"
    #: Token de SOLO LECTURA para el Excel de diseño (Power Query), ver
    #: app/api/routes/lectura_diseno.py. Vacío = endpoint desactivado.
    LECTURA_DISENO_TOKEN: str = ""
    #: Fuente de BD_PRODUCTOS: "excel" (hoy) o "supabase" (fase 3 de docs/MIGRACION_SUPABASE_PLAN.md).
    DATA_SOURCE: str = "excel"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    #: Fase 4: copiar a Supabase las filas de cada guardado real (el Excel sigue siendo la fuente).
    SUPABASE_SYNC: bool = False
    #: Etapa 1 del buzon: cuenta espejo de solo lectura en Supabase Auth al iniciar sesion (app/services/supabase_lectura.py).
    SUPABASE_LECTURA_WEB: bool = False
    #: Etapa 2 del buzon: la PC aplica los veredictos enviados con la PC apagada (app/services/supabase_buzon.py).
    SUPABASE_BUZON: bool = False
    #: Operaciones con la PC apagada: copiar sus pantallas a Supabase (app/services/operaciones_sin_pc.py). Necesita la
    #: migracion 0007 y SUPABASE_BUZON, que es quien aplica lo registrado.
    SUPABASE_OPERACIONES: bool = False
    #: Copia .xlsx de solo lectura para diseno tras cada guardado real (vacio = apagada). Ruta fija en la red.
    DESIGN_COPY_PATH: str = ""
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

    # --- Ficha técnica TOGroup + Copilot (fase 2026-09-02) -----------------
    # Feature aislada: nunca toca BD_PRODUCTOS/XLSM/ZK. Ruta del proyecto
    # externo ya existente que scrapea texto/imágenes/medidas/manuales desde
    # web.togroup.com (Selenium, perfil Chrome propio, credenciales propias
    # en su config.json -- el backend nunca las lee ni las duplica). Se
    # invoca por subprocess con su propio venv, nunca se reescribe aquí.
    TOGROUP_PIPELINE_DIR: Optional[Path] = None
    TOGROUP_PIPELINE_VENV_PYTHON: Optional[Path] = None
    # `modelos_salida_lineas.xlsx` que ya genera ese scraper: columna A
    # modelo, columna C medida, columna D peso -- única fuente de medida/peso
    # de esta feature (nunca de Copilot).
    TOGROUP_SPECS_LINEAS_XLSX: Optional[Path] = None
    # Captura de fuentes por el equipo (fase 1, 2026-09-22, ver
    # docs/CAPTURA_FUENTES_EQUIPO.md): fotos/PDF de MAN/ESPEC/ALLI tomadas
    # desde la app, para productos sin portal. Estructura
    # PACKING/<Pxxxx-n>/<MODELO>/{MAN,ESPEC,ALLI} e
    # INDEPENDIENTE/<MODELO>/<timestamp>/{...}. Con default (a diferencia de
    # TOGROUP_PIPELINE_DIR): esta carpeta es propia de la app, no una ruta de
    # red que dependa de un despliegue -- distinto de EXCEL_PATH/ZK_PATH, que
    # siguen sin default a propósito.
    BIGDATA_DIR: Path = Path(r"C:\Users\Intel\Documents\BD_MEJORADA\BIGDATA")
    # Recuperación de lotes huérfanos (corte 1.1): un lote de la MISMA
    # instancia del backend sin heartbeat más reciente que esto se considera
    # colgado. 600s (10 min): el hueco más largo posible entre dos líneas de
    # log de `bot_togroup.py` sin que nada esté realmente colgado es la
    # descarga de un manual (timeout propio de 90s) o de una imagen (timeout
    # propio de 45s) -- 600s da un margen de 6-7x sobre el peor caso real
    # documentado en ese script, sin arriesgar cortar un scraping lento que
    # sigue avivo. No se toca por PID reutilizado ni por instancia anterior:
    # ver `instance_token` en `togroup_batches` (siempre huérfano sin mirar
    # el heartbeat) -- esto SOLO cubre el caso "mismo proceso, colgado".
    TOGROUP_HEARTBEAT_STALE_SECONDS: int = 600
    # GENERADOR_PAQUETES_DIR (fase 2A) retirado en la fase 2B.1: las 3
    # funciones puras que se importaban dinámicamente desde
    # Desktop/GENERADOR_PAQUETES_FICHAS/generar_paquetes.py (`crear_prompt`,
    # `validar_plantilla`, `escapar_entre_comillas`) viven ahora, portadas
    # literalmente, en `app/services/togroup_prompt_builder.py` -- un
    # pipeline permanente no puede depender en tiempo de ejecución de un
    # archivo suelto en el Desktop del usuario. `generar_paquetes.py` se
    # conserva intacto en Desktop; ya no se importa desde el backend.
    #
    # NOTA (auditoría de alcance, corte 1.1): VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY
    # siguen sin reincorporarse -- Web Push sigue sin código que los lea.
    #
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
    # de modelos" -> submenú "GPT"), confirmado por el usuario. Solo se
    # normalizan diferencias tipográficas; otra versión o modo no coincide.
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
    # La SPA puede tardar en publicar la URL específica mientras Copilot
    # empieza a responder; dar el mismo margen que al turno completo.
    COPILOT_CONVERSATION_URL_TIMEOUT_SECONDS: float = 480.0
    COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS: float = 60.0
    # Kill-switch de seguridad: en la base real ya hay items en
    # ESPERANDO_COPILOT (incluido TAC0501) -- un coordinador activo al
    # arrancar el backend les enviaría un prompt real sin autorización.
    # Encenderlo es una decisión explícita posterior del usuario, fuera de
    # este corte (ver también `copilot_queue_enabled` por item, que además
    # exige habilitación explícita item por item incluso con el coordinador
    # encendido).
    COPILOT_COORDINATOR_ENABLED: bool = False
    # Responde SOLA la PRIMERA auditoría de Copilot de un item con fotos
    # físicas del equipo (captura BIGDATA con ESPEC o ALLI): las fotos pesan
    # más que el texto. Apagado por defecto -- lo enciende el usuario. Una
    # segunda auditoría del mismo item siempre va a un humano (sin bucles).
    TOGROUP_AUTO_AUDITORIA_FOTOS: bool = False
    # Cuántos workers arrancan solos al levantar el backend con el
    # coordinador encendido -- 1 por defecto (mismo criterio conservador de
    # COPILOT_COORDINATOR_ENABLED). Subir esto es decisión del usuario: más
    # perfiles de Chrome simultáneos de la MISMA cuenta de Copilot (ver
    # `togroup_copilot_coordinator.MAX_WORKERS`).
    COPILOT_COORDINATOR_WORKERS: int = 1
    # --- Cerebro de IA de las fichas TOGroup ---------------------------------
    # "copilot" (Selenium, el de siempre), "aistudio" (Selenium sobre Google AI
    # Studio) o "gemini" (API REST, sin navegador). Es solo el valor POR DEFECTO:
    # Estado técnico lo cambia en caliente (tabla `ia_cerebro`). Nunca se mezcla
    # dentro de un mismo item: una conversación se reanuda con el cerebro de su
    # URL (`copilot_bridge_service._cerebro_de_url`).
    AI_BRAIN: str = "copilot"
    # Google AI Studio por navegador (2026-11-24): perfil DEDICADO, login manual
    # una sola vez, igual que COPILOT_CHROME_PROFILE_DIR (nunca el mismo perfil).
    # El modelo va en la URL (?model=); pensamiento y búsqueda de Google salen
    # de la configuración que el perfil ya tiene guardada en AI Studio.
    AISTUDIO_CHROME_PROFILE_DIR: Optional[Path] = None
    AISTUDIO_URL: str = "https://aistudio.google.com/prompts/new_chat"
    AISTUDIO_MODEL: str = "gemini-4-hydrogen"
    GEMINI_API_KEY: Optional[SecretStr] = None
    # Por defecto el de horas pico; Estado técnico lo cambia en caliente (tabla ia_gemini_modelo).
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"  # Pro no tiene cuota gratuita (429)
    GEMINI_TIMEOUT_SECONDS: float = 480.0
    # Fichas a la vez con el cerebro Gemini al arrancar (2026-12-12). Va por API, sin Chrome: los que pasan de
    # COPILOT_COORDINATOR_WORKERS solo trabajan con Gemini y con Copilot quedan quietos. Comparten la cuota de la
    # clave (Hydrogen 5 por minuto, Flash Lite 15): más de 2 o 3 solo hace que esperen.
    GEMINI_COORDINATOR_WORKERS: int = 1
    # Cerebro de la mascota (fase 5, docs/MASCOTA.md): OTRA clave, para no gastar la cuota de las fichas.
    # Sin clave, la mascota sigue solo con sus reglas. Corto: cada paso pasa por el proxy de Netlify (~26 s).
    MASCOTA_GEMINI_API_KEY: Optional[SecretStr] = None
    MASCOTA_GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    MASCOTA_GEMINI_TIMEOUT_SECONDS: float = 20.0
    COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS: float = 5.0
    # Fase 2C: candado interproceso real (app.core.copilot_process_lock) sobre
    # la sesión/perfil de Copilot -- corto a propósito, para que un intento
    # ocupado falle rápido (nunca bloquea la petición HTTP de forma notable)
    # en vez de esperar un timeout largo de arranque de Chrome.
    COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS: float = 2.0
    # Incidente 2026-09-14: cerrar la ventana de Chrome de Copilot a mano
    # mientras un item estaba PROCESANDO_COPILOT dejó chromedriver.exe vivo
    # pero sin respuesta -- cada llamada HTTP de Selenium a chromedriver
    # colgó indefinidamente (nunca una excepción, nunca timeout propio de
    # `esperar_respuesta`, que nunca vuelve a evaluar su reloj porque está
    # bloqueada DENTRO de una sola llamada). El item quedó "procesando" para
    # siempre y el candado interproceso, sin liberar, hasta que alguien mató
    # el proceso a mano. Este timeout es el límite por comando HTTP
    # individual (no el de negocio `COPILOT_RESPONSE_TIMEOUT_SECONDS`, que
    # nunca llega a evaluarse si el comando de adentro no vuelve).
    COPILOT_COMMAND_TIMEOUT_SECONDS: float = 30.0
    # Recolector de repuestos TOTAL (2026-09-30): Chrome DEDICADO para AMS y
    # togroup, distinto del de Copilot y del de `bot_togroup.py` (Chrome no
    # deja abrir dos veces el mismo perfil). Login manual, una sola vez, en esa
    # ventana. Con default: carpeta propia de la app, como BIGDATA_DIR.
    REPUESTOS_CHROME_PROFILE_DIR: Path = _PROJECT_ROOT_DEFAULT / "data" / "repuestos_chrome_profile"
    # Inicio de sesión automático del recolector (2026-11-06), como hace
    # `bot_togroup.py`. Vacíos (default) = login manual en esa ventana, igual
    # que antes. Solo en el `.env` del servidor, nunca en el repo.
    REPUESTOS_TOGROUP_USUARIO: str = ""
    REPUESTOS_TOGROUP_PASSWORD: SecretStr = SecretStr("")
    REPUESTOS_AMS_USUARIO: str = ""
    REPUESTOS_AMS_PASSWORD: SecretStr = SecretStr("")
    # Sistema de Garantías (TK/OT) de la LAN (2026-11-25): SOLO LECTURA con un
    # usuario propio, para mostrar en el almacén la OT/TK de cada solicitud.
    # Vacío (default) = apagado: las solicitudes funcionan igual, sin ese detalle.
    # Ej.: http://<servidor>/garantias. Usuario y clave solo en el `.env` del servidor.
    GARANTIAS_URL: str = ""
    GARANTIAS_USUARIO: str = ""
    GARANTIAS_PASSWORD: SecretStr = SecretStr("")
    # OT en Garantías desde Control Packing (2026-12-01, docs/OT_GARANTIAS.md): clave Fernet con que
    # se cifra el usuario de Garantías de cada persona. Vacía (default) = crear OT apagado.
    # Se genera una vez y nunca se cambia (si se pierde, cada persona vuelve a guardar su usuario).
    GARANTIAS_CLAVE_CIFRADO: SecretStr = SecretStr("")
    # Cada cuántos minutos se lee en Garantías el estado de las OT pedidas desde GTG (2026-12-04), con el
    # usuario lector de arriba. 0 = no se lee solo (queda «Leer ahora» en la pantalla).
    OT_ESTADO_CADA_MIN: int = 10

    # --- Procesamiento de fondo de imágenes (fase 2026-08-29) --------------
    # Carpeta PROPIA para los derivados (fondo procesado) -- nunca dentro de
    # PRODUCT_IMAGES_SAFARI_DIR/PRODUCT_IMAGES_AUTOPARTES_DIR (sección 6,
    # reglas 2 y 6 del encargo: jamás sobrescribir ni tocar las carpetas
    # originales). Vive junto a DATA_DIR, igual que META_DB_PATH: una carpeta
    # propia de la aplicación, no del repositorio de imágenes del negocio.
    PRODUCT_IMAGE_DERIVED_DIR: Path = _PROJECT_ROOT_DEFAULT / "data" / "image_derivatives"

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


def horario_laboral(settings: Settings) -> dict[int, tuple[time, time]] | None:
    """{día ISO: (inicio, fin)} de HORARIO_LABORAL, o None si está vacío."""
    if not settings.HORARIO_LABORAL.strip():
        return None
    horario: dict[int, tuple[time, time]] = {}
    for parte in settings.HORARIO_LABORAL.split(";"):
        dias, _, rango = parte.strip().rpartition("=")
        try:
            inicio, fin = (time.fromisoformat(x.strip()) for x in rango.split("-"))
            ok = inicio < fin and set(dias or "1234567") <= set("1234567")
        except ValueError:
            ok = False
        if not ok:
            raise ValueError(
                "HORARIO_LABORAL debe ser 'DIAS=HH:MM-HH:MM;...' "
                f"(ej. 12345=08:00-18:00;6=08:00-14:00): {settings.HORARIO_LABORAL!r}"
            )
        horario.update({int(d): (inicio, fin) for d in dias or "1234567"})
    return horario


def validate_settings(settings: Settings) -> None:
    """Falla de forma explícita y en español si el entorno no es utilizable. Nunca en silencio."""
    _validate_excel_path(settings.EXCEL_PATH, ".xlsm", "El Excel principal (EXCEL_PATH)")
    _validate_excel_path(settings.ZK_PATH, ".xlsx", "El archivo de ordenamiento (ZK_PATH)")
    horario_laboral(settings)  # falla al arrancar si está mal escrito, no en cada petición
    for directory in (
        settings.BACKUP_DIR, settings.TEMP_DIR, settings.LOG_DIR, settings.REPORT_DIR,
        settings.LOCK_DIR, settings.DATA_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    if not settings.EXPORT_SIGNING_SECRET:
        if settings.APP_ENV in ("development", "test"):
            settings.EXPORT_SIGNING_SECRET = secrets.token_hex(32)
        else:
            raise ConfigurationError(
                "EXPORT_SIGNING_SECRET es obligatorio fuera de development/test. "
                "Genera uno con `python -c \"import secrets; print(secrets.token_hex(32))\"` y "
                "colócalo en tu .env (nunca en .env.example ni en el repositorio). "
                "No reutilices SESSION_SECRET: ver docs/XLSX_EXPORT_SECURITY.md."
            )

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

    if not settings.VAPID_PUBLIC_KEY or not settings.VAPID_PRIVATE_KEY:
        if settings.APP_ENV in ("development", "test"):
            vapid = Vapid02()
            vapid.generate_keys()
            settings.VAPID_PRIVATE_KEY = b64urlencode(
                vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
            )
            settings.VAPID_PUBLIC_KEY = b64urlencode(
                vapid.public_key.public_bytes(
                    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
                )
            )
        else:
            raise ConfigurationError(
                "VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY son obligatorios fuera de development/test. "
                "Genera el par con: python -c \"from py_vapid import Vapid02, b64urlencode; "
                "from cryptography.hazmat.primitives import serialization; v = Vapid02(); v.generate_keys(); "
                "print('VAPID_PRIVATE_KEY=' + b64urlencode(v.private_key.private_numbers().private_value.to_bytes(32, 'big'))); "
                "print('VAPID_PUBLIC_KEY=' + b64urlencode(v.public_key.public_bytes(serialization.Encoding.X962, "
                "serialization.PublicFormat.UncompressedPoint)))\" "
                "y colócalos en tu .env (nunca en .env.example ni en el repositorio)."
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
