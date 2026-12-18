"""App FastAPI de BD_MEJORADA -- Etapa 2, estrictamente de solo lectura.

Ningún router de este backend define POST/PUT/PATCH/DELETE que modifique
BD_PRODUCTOS. El único POST existente (search-bulk) es búsqueda en memoria.
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.deps import (
    require_admin, require_almacen, require_calidad_o_admin, require_operaciones, require_usuario, require_ver_packing,
    require_ver_productos,
)
from app.api.routes import (
    actualizar_data, almacen_repuestos, audit, auth, dashboard, devices, drafts, exports, fotos_fuentes, global_migration, health, lectura_diseno, mascota, mi_celular, mis_avisos, operaciones, ot_packing, usuarios, zk_import,
    history, metadata, notifications, products, reconciliation, save, status, togroup_pipeline,
)
from app.api.routes import validation as validation_routes
from app.core.compresion_json import CompresionJSONMiddleware
from app.core.config import ConfigurationError, get_settings
from app.core.exceptions import DomainError
from app.core.logging import configure_logging, get_logger
from app.core.request_timing import RequestTimingMiddleware
from app.services import (
    copilot_bridge_service, ot_packing_service, supabase_buzon, togroup_copilot_coordinator, togroup_pipeline_service,
)
from app.core.response import error_response
from app.core.respuesta_en_segundo_plano import RespuestaEnSegundoPlanoMiddleware
from app.core.security_headers import install_security_headers
from app.core.static_frontend import mount_frontend


def _warn_if_cors_origins_mix_hosts(settings, logger) -> None:
    """Detecta al iniciar la combinación que rompió el login real el
    2026-08-05: si CORS_ORIGINS/FRONTEND_ORIGIN mezclan un hostname
    ("localhost") con una IP literal ("127.0.0.1"), el navegador los trata
    como "sites" distintos para SameSite -- la cookie de sesión
    (AUTH_COOKIE_SAMESITE=lax) se guarda en el login pero no se reenvía en
    los fetch posteriores si el frontend termina sirviéndose desde el host
    que no coincide con el de VITE_API_BASE_URL, dando 401 pese a un login
    exitoso. No bloquea el arranque (podría ser intencional en otro
    entorno) -- solo advierte con la causa exacta para no repetir el
    diagnóstico manual."""
    if not settings.AUTH_ENABLED or settings.AUTH_COOKIE_SAMESITE.lower() != "lax":
        return
    hosts = {origin.split("://", 1)[-1].split(":")[0] for origin in settings.cors_origins_list}
    ip_literal_hosts = {h for h in hosts if h.replace(".", "").isdigit() or h in ("[::1]", "::1")}
    hostname_hosts = hosts - ip_literal_hosts
    if ip_literal_hosts and hostname_hosts:
        logger.warning(
            "CORS_ORIGINS/FRONTEND_ORIGIN mezcla hostnames (%s) con IPs literales (%s). "
            "El navegador los trata como sitios distintos para SameSite=lax: si el frontend "
            "termina sirviéndose desde uno y VITE_API_BASE_URL apunta al otro, la cookie de "
            "sesión se guarda en el login pero no se reenvía después (401 pese a login exitoso). "
            "Usa un único host consistente (127.0.0.1 recomendado) para frontend y backend.",
            sorted(hostname_hosts), sorted(ip_literal_hosts),
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()  # valida configuración; falla rápido y en español si algo falta
    logger = configure_logging(settings.LOG_DIR, settings.APP_ENV)
    logger.info(
        "Backend BD_MEJORADA iniciado (modo solo lectura). APP_ENV=%s EXCEL_PATH=%s ZK_PATH=%s",
        settings.APP_ENV, settings.EXCEL_PATH, settings.ZK_PATH,
    )
    _warn_if_cors_origins_mix_hosts(settings, logger)
    # Recuperación de lotes huérfanos de Fichas TOGroup (corte 1.1): si el
    # backend murió/se reinició con un lote en RESOLVIENDO/SCRAPEANDO, ese
    # lote nunca va a tener un worker real detrás en esta corrida nueva --
    # se recupera automáticamente aquí, sin UPDATE manual sobre SQLite.
    try:
        recuperados = togroup_pipeline_service.recuperar_lotes_huerfanos(settings)
        if recuperados:
            logger.warning(
                "Fichas TOGroup: %d lote(s) huérfano(s) recuperado(s) al arrancar: %s",
                len(recuperados), ", ".join(recuperados),
            )
    except Exception:  # noqa: BLE001 -- nunca debe impedir que el backend arranque
        logger.exception("Fichas TOGroup: no se pudo ejecutar la recuperación de lotes huérfanos al arrancar.")
    # Recuperación del bridge de Copilot (fase 2B): un item que el reinicio
    # deja en ENVIANDO_COPILOT/PROCESANDO_COPILOT es un resultado INCIERTO
    # (no se sabe si el mensaje llegó a salir) -- nunca se reintenta solo.
    try:
        recuperados_copilot = copilot_bridge_service.recuperar_copilot_interrumpidos(settings)
        if recuperados_copilot:
            logger.warning(
                "Copilot: %d item(s) recuperado(s) a ERROR_REQUIERE_REVISION al arrancar: %s",
                len(recuperados_copilot), ", ".join(recuperados_copilot),
            )
    except Exception:  # noqa: BLE001 -- nunca debe impedir que el backend arranque
        logger.exception("Copilot: no se pudo ejecutar la recuperación de items interrumpidos al arrancar.")
    # Coordinador de cola de Copilot (fase 2B.1): SOLO arranca si el flag
    # está en True. Debe quedar en False en este corte -- ver docstring de
    # `togroup_copilot_coordinator.py` (hay items reales en ESPERANDO_COPILOT
    # que un coordinador activo enviaría sin autorización).
    if settings.COPILOT_COORDINATOR_ENABLED:
        togroup_copilot_coordinator.iniciar(
            settings, n_workers=settings.COPILOT_COORDINATOR_WORKERS, n_gemini=settings.GEMINI_COORDINATOR_WORKERS,
        )
        logger.warning(
            "Copilot: coordinador de cola no bloqueante INICIADO (COPILOT_COORDINATOR_ENABLED=true, "
            "workers=%d, con Gemini=%d).", settings.COPILOT_COORDINATOR_WORKERS,
            togroup_copilot_coordinator.n_workers_corriendo(),
        )
    else:
        # Respuestas ya dadas por el usuario que el reinicio dejó sin enviar.
        copilot_bridge_service.reanudar_respondidas_sin_coordinador(settings)
    if supabase_buzon.iniciar(settings):
        logger.info("Buzon de Supabase: revisando veredictos enviados con la PC apagada cada %d s.", supabase_buzon.INTERVALO)
    if ot_packing_service.iniciar(settings):
        logger.info("OT en Garantías: leyendo su estado cada %d min.", settings.OT_ESTADO_CADA_MIN)
    yield
    ot_packing_service.detener()
    supabase_buzon.detener()
    if togroup_copilot_coordinator.esta_corriendo():
        togroup_copilot_coordinator.detener()
    logger.info("Backend BD_MEJORADA detenido.")


def docs_kwargs(enabled: bool) -> dict[str, Optional[str]]:
    """Decisión pura de qué URLs de documentación registrar (sección 21 del
    encargo) -- extraída como función para poder probarla sin reconstruir el
    `app` global (que se construye una sola vez, al importar este módulo)."""
    return {
        "docs_url": "/docs" if enabled else None,
        "redoc_url": "/redoc" if enabled else None,
        "openapi_url": "/openapi.json" if enabled else None,
    }


try:
    _docs_enabled = get_settings().API_DOCS_ENABLED
except ConfigurationError:
    _docs_enabled = True

app = FastAPI(
    title="BD_MEJORADA API",
    description="Backend de solo lectura sobre BD_PRODUCTOS (Información de datos técnicos.xlsm) "
    "y VIGENTE (ZK_ORDENAMIENTO.xlsx). Etapa 2 -- sin endpoints de escritura.",
    version="0.2.0",
    lifespan=lifespan,
    **docs_kwargs(_docs_enabled),
)

try:
    _cors_origins = get_settings().cors_origins_list
except ConfigurationError:
    _cors_origins = []

# Primero = el más interno: CORS, cabeceras y gzip también cubren su 202 y su consulta.
try:
    _cookie_sesion = get_settings().AUTH_COOKIE_NAME
except ConfigurationError:
    _cookie_sesion = "bd_mejorada_session"
app.add_middleware(RespuestaEnSegundoPlanoMiddleware, cookie_sesion=_cookie_sesion)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    # PATCH se añadió con la administración de dispositivos (renombrar).
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["*"],
)

try:
    _allowed_hosts = get_settings().allowed_hosts_list
except ConfigurationError:
    _allowed_hosts = ["127.0.0.1", "localhost"]

# Rechaza cualquier Host que no esté en la lista (sección 15 del encargo).
# Middleware de Starlette, sin dependencia nueva. La lista real -- que
# incluye el hostname público de Funnel cuando corresponde -- la fija
# ALLOWED_HOSTS en el entorno del proceso (ver scripts remotos), nunca un
# valor fijo aquí.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)

install_security_headers(app)

# Fase 2 de rendimiento (docs/RENDIMIENTO_FASE2.md). gzip solo para JSON de
# /api (ver el módulo: nunca video/imágenes/PDF/SSE ni rutas con tokens), y el
# medidor de tiempos al final para que quede por FUERA de todo lo anterior:
# mide la petición completa y cuenta los bytes que de verdad viajan.
app.add_middleware(CompresionJSONMiddleware)
try:
    _timing_log_dir = get_settings().LOG_DIR if get_settings().REQUEST_TIMING_LOG else None
except ConfigurationError:
    _timing_log_dir = None
app.add_middleware(RequestTimingMiddleware, log_dir=_timing_log_dir)


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    get_logger().warning("Error de dominio en %s: [%s] %s", request.url.path, exc.codigo, exc.mensaje)
    response = JSONResponse(status_code=exc.status_code, content=error_response(exc.codigo, exc.mensaje))
    retry_after = getattr(exc, "retry_after_seconds", None)
    if retry_after is not None:
        response.headers["Retry-After"] = str(retry_after)
    return response


@app.exception_handler(ConfigurationError)
async def configuration_error_handler(request: Request, exc: ConfigurationError):
    get_logger().error("Error de configuración en %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content=error_response("ERROR_CONFIGURACION", str(exc)))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    detalles = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors())
    return JSONResponse(
        status_code=422,
        content=error_response("ENTRADA_INVALIDA", f"Datos de entrada inválidos: {detalles}"),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # La "Referencia para soporte" que ve el usuario queda en la MISMA línea
    # del log que la traza (2026-10-06): antes era un id aleatorio que no se
    # registraba en ningún lado y había que buscar el error por la hora.
    referencia = uuid.uuid4().hex
    get_logger().exception("Error no controlado en %s [referencia %s]", request.url.path, referencia)
    return JSONResponse(
        status_code=500,
        content=error_response(
            "ERROR_INTERNO", "Ocurrió un error interno. Revisa los logs del backend.", request_id=referencia,
        ),
    )


# Etapa 6: autenticación real. Únicos routers/rutas públicos: "/" (ping
# mínimo, arriba), dentro de auth.router -- POST /login, GET /status
# (ambos sin Depends(require_admin); ver app/api/routes/auth.py) -- y, desde
# la fase PWA, health.public_router (/api/health/live, /api/health/ready:
# solo booleanos, para un monitor externo sin sesión). Todo lo demás --
# incluida la salud DETALLADA (hashes/rutas, /api/health) y los metadatos
# del libro -- requiere sesión de administrador (sección 10 del encargo:
# nunca exponer rutas locales completas ni hashes a un usuario no autenticado).
app.include_router(auth.router)
# Lectura para el Excel de diseño: token propio (Bearer), nunca sesión/cookie.
app.include_router(lectura_diseno.router)
app.include_router(zk_import.router, dependencies=[Depends(require_admin)])
# Las rutas de dispositivos traen su propia dependencia
# (`require_device_admin`), más estricta que `require_admin`.
app.include_router(devices.router)
app.include_router(usuarios.router, dependencies=[Depends(require_admin)])
# «Mis avisos»: cada ruta exige `require_usuario` y solo toca lo de esa persona.
app.include_router(mis_avisos.router)
# «Es mi celular»: cualquier rol, cada uno sobre su propio celular.
app.include_router(mi_celular.router)
app.include_router(health.public_router)
app.include_router(health.router, dependencies=[Depends(require_admin)])
app.include_router(metadata.router, dependencies=[Depends(require_admin)])
# require_ver_productos (el más permisivo; fuera de calidad y administración solo GET) a nivel de router:
# falla CERRADO -- una ruta nueva que se agregue a products.py sin su propio
# Depends admin-only queda protegida igual, nunca pública por descuido. Cada
# ruta admin-only (la mayoría) declara `require_admin` explícito para
# ENDURECER esa base, nunca para abrirla -- ver app/api/routes/products.py.
app.include_router(products.router, dependencies=[Depends(require_ver_productos)])
app.include_router(validation_routes.router, dependencies=[Depends(require_admin)])
app.include_router(dashboard.router, dependencies=[Depends(require_admin)])
app.include_router(audit.router, dependencies=[Depends(require_admin)])
app.include_router(actualizar_data.router, dependencies=[Depends(require_admin)])
app.include_router(save.router, dependencies=[Depends(require_admin)])
# Centro de conciliación (fase 2026-08-24). Sus endpoints ya declaran
# `require_admin` donde necesitan el usuario de la sesión; se registra igual
# con la dependencia del router para que los que NO lo declaran (listar,
# diagnosticar) queden protegidos por el mismo criterio que todo lo demás.
app.include_router(reconciliation.router, dependencies=[Depends(require_admin)])
# Migración global CJ/CK/CL (fase 2026-08-24). Mismo criterio que el Centro de
# conciliación: el router entero exige ADMINISTRADOR, aunque cada endpoint que
# necesita el usuario de la sesión ya lo declare por su cuenta.
app.include_router(global_migration.router, dependencies=[Depends(require_admin)])
# Exportacion XLSX (fase 2026-08-25). No escribe en el XLSM ni en ZK: solo
# genera un archivo nuevo y registra el rastro en la base auxiliar.
app.include_router(exports.router, dependencies=[Depends(require_admin)])
# Ficha técnica TOGroup + Copilot (fase 2026-09-02). Feature aislada: no
# referencia ninguna ruta ni servicio de BD_PRODUCTOS/XLSM.
app.include_router(togroup_pipeline.router, dependencies=[Depends(require_admin)])
# Bridge Selenium de Copilot (fase 2B). Prefijo distinto (/api/admin/copilot):
# el perfil/estado del bridge no son propiedad de un lote en particular.
app.include_router(togroup_pipeline.copilot_router, dependencies=[Depends(require_admin)])
app.include_router(history.router, dependencies=[Depends(require_admin)])
app.include_router(status.router, dependencies=[Depends(require_admin)])
# Notificaciones in-app + push real (fase 2026-09-04). Desde la Fase 4
# (2026-10-06) también el equipo de calidad, pero cada uno ve SOLO las suyas
# (menciones y avisos; los casos se quitaron el 2026-12-01); las de administración siguen siendo solo
# de administradores y las rutas de push de administración exigen
# `require_admin` dentro del propio router. Desde 2026-10-22 también el rol
# SOLICITANTE (avisos de sus solicitudes de repuestos).
app.include_router(notifications.router, dependencies=[Depends(require_usuario)])
app.include_router(drafts.router, dependencies=[Depends(require_admin)])
# CONTROL_CALIDAD (equipo de calidad) alimenta este router entero -- es su
# única función además de la ficha en lectura (ver app/api/deps.py). La
# excepción de `forzar` (liberar el candado de otro dispositivo) queda
# restringida a ADMINISTRADOR dentro de la propia ruta. MARKETING (2026-11-24) entra
# solo a mirar: `require_ver_packing` le rechaza toda escritura.
app.include_router(fotos_fuentes.router, dependencies=[Depends(require_ver_packing)])
# OT de Garantías desde una observación (2026-12-01; docs/OT_GARANTIAS.md). Reemplaza a los casos de
# Fotos de fuentes, que se quitaron ese mismo día (sus tablas siguen en la base, con su historial).
app.include_router(ot_packing.router, dependencies=[Depends(require_calidad_o_admin)])
app.include_router(ot_packing.control, dependencies=[Depends(require_ver_packing)])
# Almacén de repuestos (2026-10-22): todos consultan y piden; registrar exige el permiso
# ALMACEN_REPUESTOS, que revalida el servicio en cada acción.
app.include_router(almacen_repuestos.router, dependencies=[Depends(require_almacen)])
# Operaciones (2026-12-18; docs/OPERACIONES.md): descargas de contenedores. Escribe solo en la base auxiliar.
app.include_router(operaciones.router, dependencies=[Depends(require_operaciones)])
# Cerebro Gemini de la mascota (fase 5, docs/MASCOTA.md): cualquier rol con el permiso MASCOTA (lo exige
# cada ruta); solo piensa y lee código con MASCOTA_ARCHIVOS, nunca escribe.
app.include_router(mascota.router, dependencies=[Depends(require_usuario)])


@app.get("/")
def root(settings=Depends(get_settings)):
    # Un solo origen (sección 15 del encargo): si hay un build de producción
    # del frontend, "/" sirve su index.html (el shell de la SPA) -- nunca el
    # ping JSON, que solo tiene sentido en modo API-only (desarrollo con Vite
    # dev server aparte, sin frontend/dist). No usa el catch-all de más abajo
    # porque "/" ya está registrado aquí primero (Starlette lo resolvería
    # contra esta ruta de todas formas); se replica el mismo criterio.
    index_path = settings.FRONTEND_DIST_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(index_path, headers={"Cache-Control": "no-cache"})
    return {"servicio": "BD_MEJORADA API", "modo": "solo_lectura", "documentacion": "/docs"}


# Registrado AL FINAL a propósito: el catch-all de esta función solo debe
# recibir una petición cuando ninguna ruta de arriba (routers /api/*, "/",
# /docs, /redoc, /openapi.json) ya la resolvió. Ver
# docs/SINGLE_ORIGIN_ARCHITECTURE.md. Si la configuración no carga (mismo
# caso ya tolerado arriba para CORS/docs), simplemente no se sirve frontend.
try:
    mount_frontend(app, get_settings())
except ConfigurationError:
    pass
