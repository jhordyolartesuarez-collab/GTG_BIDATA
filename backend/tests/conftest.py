"""Fixtures compartidas. Las que usan `settings` abren los Excel reales en
modo solo lectura (integración) -- nunca los modifican. `make_product` crea
objetos Product 100% en memoria para pruebas unitarias de reglas de negocio.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.models.product import CampoValorItem, CaracItem, Product


# Snapshot tomado al importar este archivo, antes de que corra cualquier
# test -- no una lista fija de nombres. Motivo (2026-09-24): la lista fija
# incluia "ZK_ORDENAMIENTO_LOCAL_INVALIDO_20260819.xlsx", evidencia de un
# incidente que nunca estuvo versionada (esta en .gitignore) y que no existe
# en todos los checkouts. Mismo criterio que `total_productos` mas abajo: leer
# el invariante real en vez de congelar un literal que asume el estado de una
# maquina particular. Lo que la prueba debe garantizar sigue intacto: que
# NINGUN .xlsm/.xlsx nuevo aparezca en la raiz durante la sesion de pruebas.
EXCEL_ESPERADOS_EN_LA_RAIZ = {
    p.name
    for p in list(get_settings().PROJECT_ROOT.glob("*.xlsm"))
    + list(get_settings().PROJECT_ROOT.glob("*.xlsx"))
}


@pytest.fixture(autouse=True)
def _limitador_de_tasa_limpio():
    """El limitador de tasa (`app/core/rate_limit.py`) guarda sus contadores en
    un dict de MÓDULO, compartido por todo el proceso de pytest. Sin limpiarlo,
    las pruebas HTTP se acumulan en el mismo bucket (`login:ip:testclient`,
    20/min) y una prueba tardía del archivo recibe 429 por culpa de las
    anteriores -- no por su propio comportamiento.

    Se hace `autouse` aquí en vez de repetirlo por archivo (dos ya lo hacían a
    mano) porque afecta a cualquier prueba que llame un endpoint con límite.
    No relaja el límite: cada prueba arranca con su cuenta en cero, que es el
    escenario que cada una pretende medir.
    """
    from app.core import rate_limit

    rate_limit.reset_all()
    yield
    rate_limit.reset_all()


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session")
def total_productos(settings):
    """Censo real de BD_PRODUCTOS, LEÍDO de la fuente en vez de congelado
    como literal.

    Motivo (2026-08-13): once aserciones repartidas en seis archivos fijaban
    `== 7571`, la cifra de la auditoría de la Etapa 1. Desde que GTG.BIDATA
    escribe en producción, cada alta real por el modo ADD incrementa ese
    número -- hoy son 7577 --, así que esas pruebas empezaron a fallar por un
    cambio de datos legítimo, no por una regresión de código. Congelar de
    nuevo la cifra solo aplaza el problema hasta la siguiente alta.

    Lo que esas pruebas realmente deben garantizar es la INVARIANTE: que el
    lector de Excel, el dashboard, el listado y las agrupaciones cuenten
    todos exactamente lo mismo. Comparando contra esta fixture siguen
    detectando cualquier discrepancia entre ellos (que es el defecto real que
    buscaban) y dejan de romperse porque alguien dio de alta un producto.
    """
    from app.services.excel_reader import get_bd_productos_cache

    return len(get_bd_productos_cache(settings).rows)


@pytest.fixture(scope="session")
def client():
    """Cliente de integración para las pruebas de REGLAS DE NEGOCIO (Etapas
    2-5): estas pruebas ya existían antes de la autenticación real (Etapa 6)
    y no deben reescribirse una por una solo para adjuntar una sesión. Se
    sobreescribe `get_current_user` (FastAPI cascada la sobreescritura a
    `require_authenticated_user`/`require_admin`, que dependen de él) para
    simular un administrador ya autenticado -- las pruebas DEDICADAS de
    autenticación/autorización (test_auth_api.py, test_authorization.py)
    usan su propio cliente SIN esta sobreescritura, para ejercitar el flujo
    real de login/sesión/401/403."""
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "test-suite", "role": "ADMINISTRADOR"}
    # Desde la autorización de dispositivos (2026-08-13) hay una segunda
    # barrera además de la sesión. Se simula igual que la primera y por el
    # mismo motivo: estas pruebas comprueban REGLAS DE NEGOCIO, no el control
    # de acceso. La barrera real la ejercitan sus pruebas dedicadas
    # (test_devices_api.py, test_authorization.py), que no usan esta fixture.
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    return TestClient(fastapi_app, base_url="http://127.0.0.1")


def login_con_dispositivo_autorizado(tc, settings, username: str, password: str):
    """Login REAL de dos pasos, tal como ocurre de verdad desde la fase de
    autorización de dispositivos (2026-08-13).

    Un dispositivo desconocido queda PENDIENTE aunque las credenciales sean
    correctas, así que un `POST /api/auth/login` a secas ya NO devuelve 200 la
    primera vez -- por diseño. Este ayudante hace el primer intento (que crea
    la solicitud y deja la cookie de dispositivo), aprueba esa solicitud en la
    base, y repite el login. Devuelve la respuesta del login definitivo.

    Se usa en las pruebas que verifican SEMÁNTICA DE SESIÓN (cookie, /me,
    logout, cambio de contraseña), no la barrera de dispositivo -- esa la
    ejercitan test_devices_api.py y test_device_service.py.
    """
    from app.services import device_service, history_db

    tc.post("/api/auth/login", json={"username": username, "password": password})
    with history_db.session(settings.META_DB_PATH) as conn:
        for fila in device_service.listar(conn):
            if fila["estado"] == device_service.ESTADO_PENDIENTE:
                device_service.aprobar(conn, fila["device_id"], actor=username, dias=7)
    return tc.post("/api/auth/login", json={"username": username, "password": password})


@pytest.fixture
def real_client():
    """Cliente SIN ninguna sobreescritura de autenticación -- para probar el
    comportamiento REAL de protección de rutas (401 sin sesión, etc.), sin
    que la sobreescritura de la fixture `client` (arriba) lo enmascare, sin
    importar el orden de ejecución de las pruebas. Restaura cualquier
    sobreescritura previa al terminar."""
    previous = fastapi_app.dependency_overrides.get(get_current_user)
    previous_device = fastapi_app.dependency_overrides.pop(verify_device, None)
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc
    tc.close()
    if previous is not None:
        fastapi_app.dependency_overrides[get_current_user] = previous
    if previous_device is not None:
        fastapi_app.dependency_overrides[verify_device] = previous_device


@pytest.fixture
def isolated_auth_settings(tmp_path):
    """Settings aislados (Excel/ZK sintéticos, base auxiliar en tmp_path) para
    probar el flujo REAL de login/sesión/bloqueo sin tocar los Excel reales
    ni la base auxiliar local del proyecto (data/bd_mejorada_meta.sqlite3)."""
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"contenido xlsm sintetico")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"contenido zk sintetico")
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest-pepper", AUTH_ENABLED=True,
        MAX_LOGIN_ATTEMPTS=3, LOGIN_LOCKOUT_MINUTES=1, SESSION_EXPIRE_MINUTES=60,
    )


@pytest.fixture
def auth_client(isolated_auth_settings):
    """Cliente con `get_settings` sobreescrito hacia una configuración
    AISLADA (sin auth de por medio) -- para ejercitar login/logout/lockout
    reales sin depender del Excel real ni de la base auxiliar del proyecto."""
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    previous_device = fastapi_app.dependency_overrides.pop(verify_device, None)
    fastapi_app.dependency_overrides[get_settings] = lambda: isolated_auth_settings
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, isolated_auth_settings
    tc.close()
    if previous_settings is not None:
        fastapi_app.dependency_overrides[get_settings] = previous_settings
    else:
        fastapi_app.dependency_overrides.pop(get_settings, None)
    if previous_user is not None:
        fastapi_app.dependency_overrides[get_current_user] = previous_user
    if previous_device is not None:
        fastapi_app.dependency_overrides[verify_device] = previous_device


@pytest.fixture
def real_data_auth_client(settings, tmp_path):
    """Como `auth_client` (login/sesión REALES, sin sobreescribir
    `get_current_user`), pero apuntando al Excel/ZK REALES (solo lectura) en
    vez de los sintéticos de `isolated_auth_settings` -- necesario para
    probar endpoints que sí leen BD_PRODUCTOS (p. ej. dashboard) después de
    un login real, no solo los endpoints de auth. Base auxiliar en
    `tmp_path`, nunca `data/bd_mejorada_meta.sqlite3` real."""
    real_data_settings = Settings(
        EXCEL_PATH=settings.EXCEL_PATH, ZK_PATH=settings.ZK_PATH, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest-pepper", AUTH_ENABLED=True,
        MAX_LOGIN_ATTEMPTS=3, LOGIN_LOCKOUT_MINUTES=1, SESSION_EXPIRE_MINUTES=60,
    )
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    previous_device = fastapi_app.dependency_overrides.pop(verify_device, None)
    fastapi_app.dependency_overrides[get_settings] = lambda: real_data_settings
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, real_data_settings
    tc.close()
    if previous_settings is not None:
        fastapi_app.dependency_overrides[get_settings] = previous_settings
    else:
        fastapi_app.dependency_overrides.pop(get_settings, None)
    if previous_user is not None:
        fastapi_app.dependency_overrides[get_current_user] = previous_user
    if previous_device is not None:
        fastapi_app.dependency_overrides[verify_device] = previous_device


@pytest.fixture
def history_client(isolated_auth_settings):
    """Como `client` (usuario administrador simulado), pero con la base
    auxiliar AISLADA en tmp_path -- para probar paginación/filtros del
    historial sin depender de cuántas operaciones haya en
    data/bd_mejorada_meta.sqlite3 real (que otras pruebas/sesiones también
    escriben) ni contaminarla con datos de prueba."""
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    previous_device = fastapi_app.dependency_overrides.get(verify_device)
    fastapi_app.dependency_overrides[get_settings] = lambda: isolated_auth_settings
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "test-suite", "role": "ADMINISTRADOR"}
    # Igual que la fixture `client`: estas pruebas comprueban el HISTORIAL, no
    # el control de acceso por dispositivo -- que tiene sus propias pruebas
    # dedicadas. Sin esta sobreescritura, `verify_device` responde 403 y las
    # siete pruebas del historial fallaban por una barrera que no es su objeto.
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, isolated_auth_settings
    tc.close()
    for dependencia, anterior in (
        (get_settings, previous_settings),
        (get_current_user, previous_user),
        (verify_device, previous_device),
    ):
        if anterior is not None:
            fastapi_app.dependency_overrides[dependencia] = anterior
        else:
            fastapi_app.dependency_overrides.pop(dependencia, None)


def _default_especificaciones() -> list[CampoValorItem]:
    return [CampoValorItem(numero=n, campo_header=f"Campo{n}", valor_header=f"Valor{n}") for n in range(1, 32)]


def _default_caracteristicas() -> list[CaracItem]:
    items = [
        CaracItem(numero=n, carac_header=f"Carac{n}", valor_header=f"Valor.{n}") for n in range(1, 6)
    ]
    items.append(CaracItem(numero=6, carac_header="Carac6", valor_header=None))
    return items


@pytest.fixture
def make_product():
    def _make(**overrides) -> Product:
        base = dict(
            excel_row=2,
            modelo="TEST-1",
            sku="1000",
            descripcion="Producto de prueba",
            marca="MARCA",
            codigo_familia="1",
            familia="FAMILIA",
            codigo_subfamilia="1",
            subfamilia="SUBFAMILIA",
            l_negocio="AUTOPARTES",
            orden=1,
            aplicacion="Aplicación de prueba",
            recomendaciones="Recomendación de prueba",
            observaciones="Observación de prueba",
            especificaciones=_default_especificaciones(),
            caracteristicas=_default_caracteristicas(),
            n_orden=1,
            avance_actual=None,
            vigente_actual="VIGENTE",
            ft_web_actual="SI",
            columnas_originales={},
        )
        base.update(overrides)
        return Product(**base)

    return _make


def set_pair(especificaciones: list[CampoValorItem], numero: int, campo=None, valor=None) -> list[CampoValorItem]:
    for item in especificaciones:
        if item.numero == numero:
            item.campo = campo
            item.valor = valor
    return especificaciones


# Etapa 3: nombre lógico "lnegocio" (column_mapping.py) vs atributo Pydantic
# "l_negocio" (Product) -- ver la misma nota en change_detection_service.py.
FIELD_MAP = {"lnegocio": "l_negocio"}


def product_to_full_row(product) -> dict:
    """Serializa un Product a un dict de columnas lógicas -> valor de texto,
    tal como llegaría una fila completa pegada/editada desde el frontend.
    Reutilizado por las pruebas de change_detection/audit_service (Etapa 3)."""
    from app.utils.editable_columns import SINGLE_EDITABLE_LOGICAL_NAMES

    row: dict = {}
    for name in SINGLE_EDITABLE_LOGICAL_NAMES:
        v = getattr(product, FIELD_MAP.get(name, name))
        row[name] = None if v is None else str(v)
    for item in product.especificaciones:
        row[f"campo{item.numero}"] = item.campo
        row[f"valor{item.numero}"] = item.valor
    for item in product.caracteristicas:
        row[f"carac{item.numero}"] = item.carac
        if item.valor_header:
            row[f"valorpunto{item.numero}"] = item.valor
    return row


@pytest.fixture
def export_client(settings, tmp_path):
    """Cliente de exportación: Excel/ZK REALES (solo lectura) y base auxiliar
    AISLADA en `tmp_path`.

    Aislar la base no es cosmético: `POST /api/exports/products/xlsx` ESCRIBE
    en `exports`/`export_rows`, y usar `data/bd_mejorada_meta.sqlite3` dejaría
    exportaciones de prueba acumuladas en la base real del proyecto.

    El secreto de firma es FIJO (no el efímero de development) para poder
    comprobar de verdad que una firma verifica y que una manipulada no.
    """
    export_settings = Settings(
        EXCEL_PATH=settings.EXCEL_PATH, ZK_PATH=settings.ZK_PATH,
        META_DB_PATH=tmp_path / "meta.sqlite3", DATA_DIR=tmp_path,
        EXPORT_SIGNING_SECRET="pytest-export-secret", APP_ENV="test",
    )
    # Se RESTAURA lo que hubiera, no se borra. `client` es de ámbito de sesión
    # e instala `get_current_user`/`verify_device` una sola vez para toda la
    # corrida: borrarlas aquí dejaba sin autenticación a todas las pruebas
    # posteriores que las usan (62 fallos con 401 en la suite completa, según
    # el orden alfabético de los archivos). Esto es lo que ya hacía
    # `get_settings`; ahora lo hacen las tres.
    anteriores = {
        clave: fastapi_app.dependency_overrides.get(clave)
        for clave in (get_settings, get_current_user, verify_device)
    }
    fastapi_app.dependency_overrides[get_settings] = lambda: export_settings
    fastapi_app.dependency_overrides[get_current_user] = lambda: {
        "username": "test-suite", "role": "ADMINISTRADOR",
    }
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, export_settings
    tc.close()
    for clave, anterior in anteriores.items():
        if anterior is not None:
            fastapi_app.dependency_overrides[clave] = anterior
        else:
            fastapi_app.dependency_overrides.pop(clave, None)
