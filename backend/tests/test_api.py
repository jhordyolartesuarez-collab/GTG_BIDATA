"""Pruebas de integración de la API completa vía TestClient (in-process,
sin levantar un puerto real). Verifica también la restricción de solo lectura
a nivel de esquema OpenAPI (sección 5 del encargo)."""
from __future__ import annotations

import pytest


def test_health_endpoint(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["data"]["estado"] == "ok"
    assert body["data"]["modo"] == "solo_lectura"


def test_metadata_workbook_endpoint(client, total_productos):
    r = client.get("/api/metadata/workbook")
    body = r.json()
    assert body["data"]["cantidad_productos"] == total_productos
    assert body["data"]["hoja_maestra"] == "BD_PRODUCTOS"


def test_by_model_encontrado(client):
    r = client.get("/api/products/by-model/241208")
    assert r.status_code == 200
    assert r.json()["data"]["encontrado"] is True


def test_by_model_no_encontrado_no_es_error_http(client):
    """Buscar y no encontrar es un resultado válido (200), no un 404 --
    el 404 se reserva para operar sobre un recurso que debe existir."""
    r = client.get("/api/products/by-model/NOEXISTE-XYZ-999")
    assert r.status_code == 200
    assert r.json()["data"]["encontrado"] is False


def test_by_model_path_param_con_barra_no_soportado(client):
    """Limitación documentada: Starlette decodifica '%2F' antes de resolver
    la ruta, por lo que un Modelo con '/' nunca llega al handler vía la ruta
    de path -- produce el 404 genérico de ASGI (sin el envoltorio
    success/data/errors de la app), no el 200 con encontrado=False que da
    una búsqueda normal. Confirma por qué existe `/by-model` por query."""
    r = client.get("/api/products/by-model/8100B-S%2F24")
    assert r.status_code == 404
    assert "success" not in r.json()


def test_by_model_query_encuentra_modelo_con_barra(client):
    """Caso real de la corrección: Modelo '8100B-S/24' (SKU 24928, TILER,
    fila 4743 de BD_PRODUCTOS) -- confirmado en la sesión de la corrección
    con una consulta de solo lectura directa a la caché real."""
    r = client.get("/api/products/by-model", params={"modelo": "8100B-S/24"})
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["encontrado"] is True
    assert str(body["producto"]["modelo"]) == "8100B-S/24"
    assert str(body["producto"]["sku"]) == "24928"
    assert body["producto"]["marca"] == "TILER"


def test_by_model_query_equivalente_a_path_param_sin_caracteres_reservados(client):
    r_query = client.get("/api/products/by-model", params={"modelo": "241208"})
    r_path = client.get("/api/products/by-model/241208")
    assert r_query.json()["data"] == r_path.json()["data"]


def test_by_model_query_falta_parametro(client):
    r = client.get("/api/products/by-model")
    assert r.status_code == 422


def test_by_model_query_vacio(client):
    r = client.get("/api/products/by-model", params={"modelo": ""})
    assert r.status_code == 422


def test_by_model_query_sin_sesion_es_401(real_client):
    r = real_client.get("/api/products/by-model", params={"modelo": "241208"})
    assert r.status_code == 401


def test_by_model_query_no_expone_ruta_local_en_no_encontrado(client):
    r = client.get("/api/products/by-model", params={"modelo": "NOEXISTE-XYZ-999"})
    assert r.status_code == 200
    texto = r.text
    assert "C:\\" not in texto
    assert "BD_MEJORADA" not in texto


@pytest.mark.parametrize(
    "modelo",
    [
        "8100B-S/24",  # barra real (caso de la corrección)
        "MODELO CON ESPACIOS",
        "MODELO+PLUS",
        "MODELO#HASH",
        "MODELO?QUERY",
        "MODELO%PERCENT",
        "MODELO&AMP",
        "MODELO(PAREN)",
        "MODELO-GUION",
        "MODELO_GUION_BAJO",
        "MODELO-ÑÁÉÍÓÚ",
        "241208",  # numérico puro, ya cubierto arriba pero incluido por completitud
        "007",  # ceros iniciales
    ],
)
def test_by_model_query_tolera_caracteres_reservados_sin_error_500(client, modelo):
    """No se afirma que estos Modelos ficticios existan (solo '8100B-S/24' y
    '241208' son reales) -- lo que se prueba es que ningún carácter reservado
    provoca un error 500 ni rompe el parseo de la query string; el resultado
    esperado para los ficticios es 200 con encontrado=False."""
    r = client.get("/api/products/by-model", params={"modelo": modelo})
    assert r.status_code == 200
    assert r.json()["success"] is True


def test_validation_not_found_es_404_en_espanol(client):
    r = client.get("/api/products/NOEXISTE-XYZ-999/validation")
    assert r.status_code == 404
    body = r.json()
    assert body["success"] is False
    assert body["errors"][0]["codigo"] == "PRODUCTO_NO_ENCONTRADO"
    assert "no se encontr" in body["errors"][0]["mensaje"].lower()


def test_search_bulk_sin_datos_es_422(client):
    r = client.post("/api/products/search-bulk", json={})
    assert r.status_code == 422
    assert r.json()["success"] is False


def test_search_bulk_texto_pegado(client):
    r = client.post("/api/products/search-bulk", json={"texto_pegado": "241208\n10006", "tipo": "auto"})
    assert r.status_code == 200
    assert r.json()["data"]["total_recibido"] == 2


def test_dashboard_summary_endpoint(client, total_productos):
    r = client.get("/api/dashboard/summary")
    assert r.json()["data"]["total_productos"] == total_productos


def test_dashboard_by_business_line_endpoint(client):
    r = client.get("/api/dashboard/by-business-line")
    nombres = {g["nombre"] for g in r.json()["data"]}
    assert "AUTOPARTES" in nombres


def test_openapi_docs_disponible(client):
    assert client.get("/docs").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "/api/products/search-bulk" in spec["paths"]


def test_no_existen_endpoints_de_escritura(client):
    """Ningún PUT/PATCH/DELETE, con una sola excepción declarada.

    Actualizado en la fase de dispositivos (2026-08-13, registrado el
    2026-08-25 al correr la suite completa): `PATCH /api/devices/{device_id}`
    renombra un dispositivo. Escribe **solo en la base auxiliar SQLite**, exige
    `require_device_admin` y no toca ningún Excel ni ninguna ruta del
    servidor. Se declara aquí una a una, con su método, en vez de relajar la
    regla: cualquier otro PUT/PATCH/DELETE que aparezca sigue haciendo fallar
    esta prueba.

    Actualizado 2026-11-06 (testeo de bugs): `PATCH
    /api/admin/togroup-pipeline/descripciones/{solicitud_id}` corrige el texto de
    una solicitud de cambio de descripción. Escribe solo en la base auxiliar
    (`descripcion_solicitud_service.editar`), router con `require_admin`; ya
    estaba en producción sin declararse aquí.
    """
    excepciones = {
        ("/api/devices/{device_id}", "patch"),
        ("/api/admin/togroup-pipeline/descripciones/{solicitud_id}", "patch"),
        # Nota de una ficha de otra marca (2026-12-03): solo base auxiliar, `require_admin`.
        ("/api/admin/togroup-pipeline/otras-marcas/{prefijo}/{numero}/modelos/{modelo}", "patch"),
    }
    spec = client.get("/openapi.json").json()
    metodos_prohibidos = {"put", "patch", "delete"}
    for path, operaciones in spec["paths"].items():
        encontrados = {
            m for m in metodos_prohibidos & set(operaciones.keys())
            if (path, m) not in excepciones
        }
        assert not encontrados, f"{path} expone métodos de escritura no permitidos en esta etapa: {encontrados}"


def test_solo_los_post_no_destructivos_conocidos_existen(client):
    """Actualizado en la Etapa 3: los 3 endpoints de auditoría previa
    (preview-edit/add/hybrid) son POST legítimos (búsqueda/validación en
    memoria, sin persistencia) -- ver test_audit_api.py para la verificación
    detallada de que ninguno modifica el Excel.

    Actualizado en la Etapa 5: 3 POST nuevos del guardado seguro --
    /api/save/prepare (se detiene antes de escribir mientras WRITE_ENABLED
    sea false, ver test_save_api.py), /api/save/dry-run (solo trabaja sobre
    una copia aislada de configuración, nunca el original) y
    /api/save/commit (siempre responde 503 WRITE_DISABLED, no ejecuta nada).

    Actualizado en la Etapa 6: 3 POST nuevos de autenticación real --
    /api/auth/login, /api/auth/logout, /api/auth/change-password. Ninguno
    toca el Excel; los tres operan exclusivamente sobre la base auxiliar
    SQLite de usuarios/sesiones (ver test_auth_api.py). También
    /api/audit/parse-tsv -- solo diagnóstico de encabezados en memoria
    (reutiliza tsv_parser_service, Etapa 3), no persiste preview ni modifica
    nada.

    Actualizado en ACTUALIZAR DATA (2026-08-07): 2 POST nuevos.
    /api/actualizar-data/analizar solo LEE BD_PRODUCTOS y ZK y devuelve la
    comparación (es POST, no GET, porque es una operación cara y con efecto de
    caché de servidor, no una consulta idempotente barata); no escribe en
    ningún archivo -- verificado por
    test_actualizar_data_api.py::test_analizar_devuelve_resumen_fingerprints_y_no_escribe.
    /api/actualizar-data/preview crea un preview INMUTABLE reutilizando
    exactamente el mismo camino que /api/audit/preview-edit (solo persiste en
    la base auxiliar SQLite, nunca en el Excel). No existe ningún endpoint de
    escritura propio de ACTUALIZAR DATA: el dry-run y el commit siguen siendo
    los de /api/save, para no crear un segundo pipeline de escritura.

    Actualizado en el primer despliegue productivo (2026-08-07):
    /api/save/commit dejó de responder 503 incondicionalmente y quedó conectado
    al pipeline real, pero SIGUE protegido por el doble candado de
    configuración (WRITE_ENABLED + ALLOW_ORIGINAL_REPLACEMENT), ambos en false
    por defecto -- ver test_save_api.py::test_commit_503_si_los_interruptores_estan_en_false.

    Actualizado en la fase de conciliación administrativa (2026-08-24):
    /api/save/reconciliar fue RETIRADO -- desbloqueaba los guardados con una
    sola llamada, sin diagnóstico, sin reautenticación y firmando el historial
    con el nombre que viniera en el cuerpo. Lo sustituyen los endpoints de
    /api/admin/reconciliation (diagnosticar -> reautenticar -> resolver), más
    /api/save/check-availability, que es de solo lectura y no crea operaciones.
    Ninguno acepta una ruta en la petición y no existe ningún endpoint
    "forzar" ni "ignorar" (sección 30 del encargo)."""
    spec = client.get("/openapi.json").json()
    posts = {path for path, ops in spec["paths"].items() if "post" in ops}
    assert posts == {
        # «Es mi celular» (2026-12-12): solo base auxiliar; el último exige JOLARTE en su dispositivo principal.
        "/api/mi-celular/marcar",
        "/api/mi-celular/quitar",
        "/api/mi-celular/ingresos/{ingreso_id}",
        "/api/devices/{device_id}/quitar-celular",
        # Ya en producción, declaradas el 2026-12-12: usuarios, avisos y chats, fichas de otras marcas. Ninguna
        # toca el Excel ni el ZK.
        "/api/admin/usuarios/{username}/activo",
        "/api/admin/usuarios/{username}/permisos",
        "/api/admin/usuarios/{username}/rol",
        "/api/admin/togroup-pipeline/otras-marcas/plantilla",
        "/api/admin/togroup-pipeline/otras-marcas/{prefijo}/{numero}/enviar",
        "/api/admin/togroup-pipeline/otras-marcas/{prefijo}/{numero}/modelos/{modelo}/traer",
        "/api/mis-avisos",
        "/api/mis-avisos/foto",
        "/api/mis-avisos/foto/quitar",
        "/api/mis-avisos/leido/{chat}/{hasta}",
        "/api/mis-avisos/probar",
        "/api/mis-avisos/silenciar",
        "/api/mis-avisos/chats/{chat}/adjuntos",
        "/api/mis-avisos/chats/{chat}/imagen/{clase}",
        "/api/mis-avisos/chats/{chat}/imagen/{clase}/quitar",
        "/api/mis-avisos/chats/{chat}/mensajes/{mensaje_id}/destacar",
        "/api/mis-avisos/chats/{chat}/mensajes/{mensaje_id}/editar",
        "/api/mis-avisos/chats/{chat}/mensajes/{mensaje_id}/eliminar",
        "/api/mis-avisos/chats/{chat}/mensajes/{mensaje_id}/reaccion",
        "/api/mis-avisos/chats/{chat}/personalizar",
        "/api/mis-avisos/chats/{chat}/reenviar",
        "/api/products/search-bulk",
        "/api/audit/preview-edit",
        "/api/audit/preview-add",
        "/api/audit/preview-hybrid",
        "/api/audit/parse-tsv",
        "/api/actualizar-data/analizar",
        "/api/actualizar-data/preview",
        "/api/save/prepare",
        "/api/save/dry-run",
        "/api/save/commit",
        "/api/save/check-availability",
        "/api/admin/reconciliation/{operation_id}/diagnose",
        "/api/admin/reconciliation/{operation_id}/reauthenticate",
        "/api/admin/reconciliation/{operation_id}/resolve",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/change-password",
        # Autorización de dispositivos (2026-08-13): esta lista nunca se
        # actualizó en aquella fase, así que llevaba desde entonces sin
        # coincidir con el contrato real. Ninguno de estos escribe en el Excel.
        "/api/auth/device-recovery",
        "/api/devices/{device_id}/aprobar",
        "/api/devices/{device_id}/rechazar",
        "/api/devices/{device_id}/revocar",
        # Migración global CJ/CK/CL (2026-08-24; esta lista se actualiza el
        # 2026-08-25, al correr la suite completa). Los dos son POST porque son
        # operaciones caras con efecto de caché, no consultas idempotentes.
        # `/audit` es de SOLO LECTURA sobre el XLSM y ZK. `/candidate` escribe
        # únicamente una copia en la carpeta LOCAL de evidencias y vuelve a
        # comprobar el hash del origen al terminar: nunca reemplaza producción.
        # Que no exista ninguna ruta capaz de reemplazarla lo garantiza
        # test_global_migration_api.py::test_no_existe_ningun_endpoint_que_reemplace_produccion,
        # que enumera el router y exige exactamente seis rutas sin commit,
        # replace, reemplazar, aprobar, forzar ni publicar.
        "/api/admin/global-migration/audit",
        "/api/admin/global-migration/{operation_id}/candidate",
        # Exportación XLSX (2026-08-25). Es POST y no GET porque el cuerpo
        # lleva la selección (hasta 500 identificadores) y porque REGISTRA la
        # exportación: no es idempotente. NO escribe en el Excel: genera un
        # archivo nuevo en memoria y solo toca la base auxiliar
        # (`exports`/`export_rows`). El archivo generado se verifica antes de
        # entregarse -- cero fórmulas, cero macros, cero vínculos.
        "/api/exports/products/xlsx",
        # Reimportación XLSX (2026-08-26). Es el POST más inofensivo de la
        # lista: no escribe NADA -- ni el XLSM, ni ZK, ni SQLite, ni siquiera
        # marca la exportación como reimportada. Analiza el archivo en memoria
        # y devuelve la comparación de tres vías. Aplicar el resultado es
        # trabajo del pipeline de siempre (preview-hybrid -> save), que no se
        # duplica: lo comprueba
        # test_import_xlsx.py::test_las_filas_propuestas_entran_por_el_pipeline_comun.
        "/api/exports/import/xlsx",
        # ACTUALIZAR DATA -- modos y plan inmutable (2026-08-27, Fase 4). Los
        # dos son POST porque escriben una operación con efecto de servidor,
        # no consultas idempotentes. Crear el plan es el MISMO pipeline EDIT
        # que /api/actualizar-data/preview (build_rows_from_selection ->
        # audit_service.preview_edit -> preview_service.create_preview):
        # persiste solo en la base auxiliar SQLite, nunca en el Excel.
        # Revalidar es de SOLO LECTURA -- compara A/B/C otra vez y no escribe
        # nada, ni siquiera en SQLite.
        "/api/actualizar-data/{analisis_id}/plan",
        "/api/actualizar-data/plan/{plan_id}/revalidar",
        # ACTUALIZAR DATA -- dry-run AISLADO por modo (2026-08-27, Fase 5). Es
        # POST porque escribe una operación con efecto de servidor (queda en
        # `update_data_dryruns`), pero NUNCA toca `settings.EXCEL_PATH`: copia
        # el archivo a un temporal descartable, escribe solo ahí con el MISMO
        # `xlsm_xml_writer.write_plan` de todo guardado real, verifica
        # invariantes y borra la copia y la salida antes de responder. No abre
        # lock ni respaldo sobre el productivo (no pasa por
        # `safe_save_service.execute`).
        "/api/actualizar-data/plan/{plan_id}/dry-run",
        # Procesamiento de fondo de imágenes (2026-08-29). `/analyze` clasifica
        # el original vigente y, si hay un algoritmo local confiable, genera un
        # derivado -- nunca escribe sobre el original ni lo aprueba solo. Es
        # POST porque tiene efecto de servidor (registra una fila nueva o
        # reutiliza la existente) y no es una consulta idempotente barata.
        # `/decision` es la única vía para dejar un derivado APROBADA -- la que
        # GET .../image?variant=derived llega a servir.
        "/api/products/{sku}/image/background/analyze",
        "/api/products/{sku}/image/background/decision",
        # Ficha técnica TOGroup + Copilot (fase 2026-09-02, corte 1.1). Feature
        # aislada, nunca toca BD_PRODUCTOS/XLSM/ZK -- solo su propia base
        # auxiliar. Crea un lote (resuelve modelo/SKU contra ZK_ORDENAMIENTO.xlsx
        # o filtra un packing NEW, según el modo) y arranca el scraping en un
        # hilo de fondo; no es una consulta idempotente barata, por eso es POST.
        "/api/admin/togroup-pipeline/batches",
        # Cancelación cooperativa (corte 1.1): solo marca `cancel_requested`: el
        # hilo vigilante de la etapa de scraping es quien de verdad termina el
        # subprocess (terminate -> espera -> kill si hace falta).
        "/api/admin/togroup-pipeline/batches/{batch_id}/cancel",
        # Bridge Selenium de Copilot (fase 2B). Los tres responden rápido: el
        # trabajo real de Selenium corre en un hilo de fondo, nunca sobre la
        # petición HTTP. `/copilot/start` y `/audit-answer` no son idempotentes
        # (arrancan un envío real a Copilot) -- por eso son POST, no GET.
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/copilot/start",
        "/api/admin/togroup-pipeline/batches/{batch_id}/audit-answer",
        # Recuperación manual de un item varado (fase 2026-09-16/18). Ninguna
        # se dispara sola -- exigen un clic explícito. `reintentar-manual`
        # arranca una conversación NUEVA (no se sabe si el mensaje original
        # llegó); `corregir` reabre la MISMA conversación con un mensaje
        # escrito a mano (la respuesta anterior de Copilot sí llegó, solo
        # estaba mal formada). Ninguna es idempotente: cada una dispara un
        # envío real a Copilot en un hilo de fondo.
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/copilot/reintentar-manual",
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/copilot/corregir",
        # Perfil dedicado de Chrome para Copilot: abrir/cerrar el WebDriver es
        # un efecto de servidor real (lanza o mata un proceso Chrome), nunca
        # una consulta idempotente -- por eso son POST y no GET.
        "/api/admin/copilot/profile/open",
        "/api/admin/copilot/profile/close",
        # Paralelización del bridge (N workers/perfiles, fase posterior a 2C):
        # arranca/para los hilos del coordinador -- efecto real de servidor
        # (arranca/mata hilos daemon, cada uno puede terminar abriendo su
        # propio Chrome), nunca una consulta idempotente. Paso siempre
        # explícito del usuario -- nunca se llama solo al levantar el backend.
        "/api/admin/copilot/coordinator/start",
        "/api/admin/copilot/coordinator/stop",
        # Reprocesamiento manual de una respuesta ya guardada (fase 2B.1).
        # Ninguno de los dos abre Copilot ni envía nada. `-preview` es de
        # solo lectura (no persiste); se declara POST porque recalcula sobre
        # la respuesta cruda guardada (operación con costo, no una consulta
        # idempotente barata). `-confirmar` sí persiste (estado LISTO/
        # ESPERANDO_AUDITORIA/ERROR según el resultado reprocesado) y exige
        # `confirmar: true` explícito en el cuerpo -- nunca incrementa
        # `copilot_intentos` ni toca Selenium.
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/reprocesar-preview",
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/reprocesar-confirmar",
        # Selección de plantilla POR ITEM (fase 2B.2). No abre Copilot, no
        # envía nada y no habilita la cola: recalcula `fuentes_json` y fija
        # `prompt_version` de UN item. POST porque persiste. Rechaza
        # cualquier item con rastro de un envío previo -- por eso no puede
        # reescribir lo que se le mandó a un item ya enviado (TAC0501).
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/preparar",
        "/api/admin/togroup-pipeline/batches/{batch_id}/preparar",
        # Catálogo cross-lote de ítems ya scrapeados (fase 2B.3): reutiliza sus
        # fuentes ya guardadas sin repetir el scraping de TOGroup. POST porque
        # crea un lote nuevo (persiste), no una consulta idempotente barata.
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar",
        # Misma reutilización, pero varios orígenes -> UN SOLO lote nuevo
        # (gap encontrado tras la fase de paralelización de workers): reusa
        # la misma lógica de clonado que la ruta singular de arriba, nunca
        # duplicada -- ver `pipeline.reutilizar_fuentes_lote`. POST porque
        # crea un lote nuevo (persiste); un origen inválido no tumba a los
        # demás, queda reportado en `omitidos`.
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar-lote",
        # Encolar varios items ESPERANDO_COPILOT de una (fase 2026-09-09): solo
        # habilita `copilot_queue_enabled` -- nunca cambia `estado`, nunca toca
        # `_driver_lock` ni el candado interproceso. POST porque persiste; es
        # el coordinador (`procesar_siguiente_de_cola`) quien los toma de a
        # uno, no este endpoint.
        "/api/admin/togroup-pipeline/batches/{batch_id}/copilot/encolar",
        # Plantilla de prompt editable desde la interfaz (fase 2026-09-03,
        # version="custom"). Cross-lote, como items-con-fuentes/reutilizar.
        # POST porque persiste la fila única de togroup_prompt_custom_template
        # -- nunca sobrescribe TEMPLATE_V1/V2/V3.
        "/api/admin/togroup-pipeline/plantilla-personalizada",
        # Ruta configurable del Excel de "packings" del pipeline TOGroup
        # (fase 2026-09-07). POST porque persiste `config.json` del pipeline
        # -- nunca toca `settings.EXCEL_PATH`/ZK ni ningún archivo productivo.
        "/api/admin/togroup-pipeline/packing-source",
        # Mismo patrón (fase 2026-09-16) para el Excel de medida/peso -- POST
        # persiste `specs_lineas.source_excel` en el mismo `config.json`.
        "/api/admin/togroup-pipeline/specs-lineas-source",
        # Override de TOGROUP_PIPELINE_DIR (fase 2026-09-16) -- POST persiste
        # en la base auxiliar SQLite (nunca en config.json: ese archivo vive
        # DENTRO de la carpeta que acá se reconfigura), nunca toca `.env`.
        "/api/admin/togroup-pipeline/pipeline-dir-source",
        # Notificaciones in-app + push real (fase 2026-09-04). Los tres son
        # POST porque escriben en la base auxiliar SQLite (nunca XLSM/ZK):
        # `/leer` marca una notificación propia como leída; `/push-subscription`
        # y `/push-unsubscribe` guardan/borran el endpoint+claves de una
        # suscripción push del navegador -- ninguno es idempotente en el
        # sentido de una consulta, y ninguno puede tocar la de otro usuario
        # más allá de adivinar su endpoint (ver docs/NOTIFICATIONS.md).
        "/api/notifications/{id}/leer",
        "/api/notifications/push-subscription",
        "/api/notifications/push-unsubscribe",
        # `/descartar` (2026-09-15) borra la fila propia de `notifications` --
        # mismo criterio POST que los tres de arriba. Nunca toca `operations`
        # ni el estado de conciliación/Copilot que haya originado la
        # notificación, solo la fila de aviso.
        "/api/notifications/{id}/descartar",
        # Múltiples principales por dispositivo (2026-09-24): esta lista nunca
        # se actualizó en esa fase. Solo persiste en la base auxiliar de
        # dispositivos, nunca en el Excel.
        "/api/devices/{device_id}/promover-principal",
        # Borradores de ficha en el servidor (2026-09-19): esta lista nunca se
        # actualizó en esa fase. Persisten solo en `product_drafts` (base
        # auxiliar), por usuario -- nunca escriben el Excel.
        "/api/drafts/{modelo}",
        "/api/drafts/{modelo}/descartar",
        # Captura de fuentes por el equipo, fase 1 (2026-09-22, ver
        # docs/CAPTURA_FUENTES_EQUIPO.md). Nunca toca BD_PRODUCTOS/XLSM/ZK --
        # solo archivos bajo BIGDATA_DIR y, para el candado, la base auxiliar
        # SQLite (`bigdata_captura_locks`). Ninguno es una consulta idempotente
        # barata (suben/borran fotos y PDF, toman/liberan el candado).
        "/api/fotos-fuentes/candado/{modelo}/tomar",
        "/api/fotos-fuentes/candado/{modelo}/liberar",
        # Fase 2.1 (2026-09-22): resuelve Modelo/SKU -> modelo real contra ZK
        # (mismo `resolver_codigo` que ya usa `crear_lote` modo "modelos") en
        # lote, para el modo masivo de captura independiente. Nunca toca el
        # candado ni crea nada -- solo lectura de ZK_ORDENAMIENTO.xlsx.
        "/api/fotos-fuentes/independiente/resolver",
        "/api/fotos-fuentes/{modo}/{modelo}/{tipo}",
        "/api/fotos-fuentes/{modo}/{modelo}/{tipo}/eliminar/{indice}",
        # Fase 3 (2026-09-22): reordena dos fotos adyacentes (intercambia
        # nombres de originales/corregidas + clasificación ESPEC, rearma el
        # PDF) -- nunca borra ni sube nada, solo cambia el orden.
        "/api/fotos-fuentes/{modo}/{modelo}/{tipo}/{indice}/mover",
        # Fase 2 (escáner en vivo, 2026-09-22): versión con corrección de
        # perspectiva/contraste de una foto ya subida. Nunca reemplaza el
        # original en `originales/` -- se guarda aparte y `_rearmar_pdf`/la
        # miniatura la prefieren (`_ruta_mostrar`).
        "/api/fotos-fuentes/{modo}/{modelo}/{tipo}/{indice}/corregida",
        "/api/fotos-fuentes/{modo}/{modelo}/MAN/pdf",
        "/api/fotos-fuentes/{modo}/{modelo}/ESPEC/nota",
        # Fase 4 (2026-09-22): reclasifica una foto ya subida a otro grupo
        # (mueve archivo+corregida, rearma los 2 PDF, nunca inventa
        # categoría al entrar a ESPEC) y pone/cambia/borra la categoría
        # ESPEC de una foto ya subida -- ninguna sube ni borra fotos.
        "/api/fotos-fuentes/{modo}/{modelo}/{tipo}/{indice}/mover-a-grupo",
        "/api/fotos-fuentes/{modo}/{modelo}/ESPEC/{indice}/categoria",
        # Fase 5 (2026-09-22): observaciones de calidad al recibir (mesa de
        # revisión del packing) -- chips fijos + nota corta, nunca sube ni
        # borra fotos.
        "/api/fotos-fuentes/{modo}/{modelo}/observaciones",
        # QC-A (2026-09-25): veredicto de calidad del modelo (CONFORME /
        # OBSERVACION) dentro de observaciones.json, con el revisor tomado de
        # la sesión -- solo escribe bajo BIGDATA_DIR, nunca BD_PRODUCTOS/XLSM/ZK.
        "/api/fotos-fuentes/{modo}/{modelo}/veredicto",
        # 2026-10-01: peso y medidas del modelo (medidas.json en BIGDATA + Excel por
        # packing). Solo escribe en BIGDATA, nunca en el XLSM/ZK/SQLite.
        "/api/fotos-fuentes/{modo}/{modelo}/medidas",
        # 2026-12-01 (docs/OT_GARANTIAS.md): OT en Garantías desde una observación (reemplaza a los casos).
        # Escriben solo en la base auxiliar (garantias_usuarios, ot_packing) y crean la OT en Garantías;
        # nunca BD_PRODUCTOS/XLSM/ZK.
        "/api/ot-packing",
        "/api/ot-packing/mi-usuario",
        "/api/ot-packing/mi-usuario/quitar",
        # Operaciones (2026-12-18): solo la base auxiliar (`descargas_operaciones`), nunca un Excel.
        "/api/operaciones/packing/{packing_id}",
        "/api/operaciones/packing/{packing_id}/reloj",
        # 2026-10-07: vista previa editable de los informes del packing. NO
        # escriben nada: devuelven la maqueta o el PDF con los textos editados
        # (POST solo porque los textos van en el cuerpo).
        "/api/fotos-fuentes/packing/{prefijo}/{numero}/informe-marketing/vista-previa",
        "/api/fotos-fuentes/packing/{prefijo}/{numero}/informe-marketing",
        # 2026-11-06 (testeo de bugs): 31 POST que ya estaban en producción, cada uno
        # mergeado con su PR (2026-09-30 a 2026-11-05), sin declararse aquí -- esta
        # prueba llevaba semanas en rojo y ya no avisaba de nada. Solo base auxiliar
        # o archivos propios de su módulo, salvo /api/admin/zk/importar, que SÍ
        # reemplaza el ZK productivo: require_admin + palabra exacta IMPORTAR +
        # rate limit 5/5 min (app/api/routes/zk_import.py).
        "/api/admin/zk/importar",
        "/api/admin/copilot/cola/vaciar",
        "/api/admin/togroup-pipeline/batches/desde-modelos",
        "/api/admin/togroup-pipeline/batches/desde-packing",
        "/api/admin/togroup-pipeline/batches/{batch_id}/items/{codigo_ingresado}/abrir-ubicacion",
        "/api/admin/togroup-pipeline/descripciones/marcar-enviadas",
        "/api/admin/togroup-pipeline/repuestos-total/generar",
        "/api/admin/togroup-pipeline/repuestos-total/recolectar",
        "/api/admin/togroup-pipeline/repuestos-total/recolectar/parar",
        "/api/admin/togroup-pipeline/vista",
        "/api/almacen/ajustes",
        "/api/almacen/excel",
        "/api/almacen/guia/excel",
        "/api/almacen/guia/garantias",
        "/api/almacen/ingresos",
        "/api/almacen/movimientos/{movimiento_id}/anular",
        "/api/almacen/push/suscripcion",
        "/api/almacen/repuestos",
        "/api/almacen/repuestos/{codigo}",
        "/api/almacen/salidas",
        "/api/almacen/solicitudes",
        "/api/almacen/solicitudes/{solicitud_id}/acciones/{accion}",
        "/api/almacen/solicitudes/{solicitud_id}/mensajes",
        # Mascota con Gemini (fase 5): piensa y lee código; ninguno escribe.
        "/api/mascota/archivos/buscar",
        "/api/mascota/archivos/leer",
        "/api/mascota/pensar",
        # Eligen el modelo de la mascota y el cerebro de las fichas en Estado técnico (2026-11-24/27):
        # escriben una fila de configuración en la base auxiliar, nada más.
        "/api/mascota/modelo",
        "/api/admin/copilot/cerebro",
        "/api/admin/copilot/cerebro/gemini-modelo",
        "/api/fotos-fuentes/control/{packing_id}/estado",
        "/api/fotos-fuentes/importaciones/excel",
        "/api/fotos-fuentes/packing/{prefijo}/{numero}/chat",
        "/api/fotos-fuentes/packing/{prefijo}/{numero}/revisando/{modelo}",
        "/api/fotos-fuentes/push/suscripcion",
        "/api/fotos-fuentes/{modo}/{modelo}/VIDEO",
        "/api/fotos-fuentes/{modo}/{modelo}/VIDEO/eliminar/{indice}",
        # 2026-11-07: pasa un video entre Producto y Evidencia (mismo archivo, otra carpeta de la captura).
        "/api/fotos-fuentes/{modo}/{modelo}/VIDEO/{indice}/mover-a-grupo",
        "/api/lectura/productos",
    }
    assert "/api/save/reconciliar" not in posts, "el cierre sin reautenticación no debe volver"
    assert not any("force" in p or "forzar" in p for p in spec["paths"]), (
        "no debe existir ningún endpoint de forzado (sección 30 del encargo)"
    )
