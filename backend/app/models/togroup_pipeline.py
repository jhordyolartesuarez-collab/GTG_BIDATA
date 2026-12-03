"""Ficha técnica TOGroup + Copilot (fase 2026-09-02).

Ninguno de estos modelos transporta rutas del servidor, credenciales ni texto
de excepciones -- mismo criterio que `models/global_migration.py`.
"""
from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from app.services.togroup_copilot_coordinator import MAX_WORKERS as _COPILOT_MAX_WORKERS

#: Estados de un lote. Los de Copilot (`ESPERANDO_COPILOT` en adelante) no se
#: alcanzan todavía en esta fase (sin Selenium de Copilot integrado): un lote
#: que terminó de scrapear queda en `ESPERANDO_COPILOT` sin avanzar más.
#: INTERRUMPIDO (corte 1.1): el backend murió/se reinició mientras este lote
#: corría -- se recuperó automáticamente, sin UPDATE manual. Distinto de
#: CANCELADO (el usuario lo pidió a propósito).
ESTADOS_LOTE = (
    "CREANDO", "RESOLVIENDO", "SCRAPEANDO", "ESPERANDO_COPILOT",
    "COMPLETADO", "ERROR", "CANCELADO", "INTERRUMPIDO",
)

#: Estados de un item (un código ingresado) dentro de un lote. INTERRUMPIDO
#: (corte 1.1): el item seguía activo (PENDIENTE/SCRAPEANDO/ESPERANDO_AUDITORIA)
#: cuando el lote se interrumpió o se canceló -- nunca se inventa un
#: resultado para él.
#: ENVIANDO_COPILOT/PROCESANDO_COPILOT (fase 2B): el bridge Selenium tiene el
#: item activo -- enviando el prompt o esperando/interpretando la respuesta.
#: ERROR_REQUIERE_REVISION (fase 2B): un resultado INCIERTO (ej. timeout justo
#: después de hacer clic en enviar) -- nunca se reintenta solo, nunca se
#: confunde con ERROR (una respuesta inválida real, ya interpretada).
#: LISTA_PARA_REANUDAR (fase 2B.1): la respuesta de una auditoría ya se
#: guardó (ver `copilot_bridge_service.enviar_respuesta_auditoria`) pero
#: Selenium todavía no la envió -- el coordinador de cola la toma con
#: prioridad 1. Nunca es un estado final: pasa a PROCESANDO_COPILOT en
#: cuanto el coordinador la toma.
ESTADOS_ITEM = (
    "NO_ENCONTRADO", "PENDIENTE", "SCRAPEANDO", "ESPERANDO_COPILOT",
    "ENVIANDO_COPILOT", "PROCESANDO_COPILOT", "ESPERANDO_AUDITORIA",
    "LISTA_PARA_REANUDAR", "LISTO", "ERROR", "ERROR_REQUIERE_REVISION", "INTERRUMPIDO",
)

#: Modo de un lote: lista de códigos sueltos (modelo o SKU, resueltos contra
#: ZK_ORDENAMIENTO.xlsx) o packing (filtro NEW replicando
#: extraer_modelos_packing_new.py, ver `togroup_pipeline_service`).
MODOS_LOTE = ("modelos", "packing")


class CrearLoteRequest(BaseModel):
    modo: str = Field(default="modelos")
    #: Solo para modo "modelos". Vacío/omitido en modo "packing".
    codigos: list[str] = Field(default_factory=list, max_length=200)
    #: Solo para modo "packing" -- ej. "P2026" y 55.
    packing_prefix: Optional[str] = Field(default=None, max_length=20)
    packing_numero: Optional[int] = Field(default=None, ge=0)
    #: Fijo en 1: el paralelismo de Copilot que existe hoy (ver
    #: `togroup_copilot_coordinator.iniciar(n_workers=...)`) es un pool
    #: GLOBAL de workers que procesa la cola cross-batch, no una asignación
    #: por lote -- este campo queda como metadato fijo hasta que (si alguna
    #: vez hace falta) se diseñe una asignación de workers por lote, que es
    #: un cambio de arquitectura de la cola, no de este endpoint.
    workers_copilot: int = Field(default=1, ge=1, le=1)
    #: Solo modo "packing": scrapear aunque todos sus modelos ya tengan scraping previo.
    forzar_scraping: bool = False
    #: Repuestos -SP- a Copilot (foto de AMS + ficha de Repuestos TOTAL). Apagado: se
    #: separan del lote y solo se les baja la foto -- ver `pipeline.crear_lote`.
    incluir_repuestos: bool = False


class TogroupDesdePackingRequest(BaseModel):
    #: Mismos campos y límites que el modo "packing" de `CrearLoteRequest`.
    packing_prefix: str = Field(min_length=1, max_length=20)
    packing_numero: int = Field(ge=0)
    incluir_repuestos: bool = False


class TogroupDesdeModelosRequest(BaseModel):
    #: Mismo límite que `codigos` de `CrearLoteRequest`.
    codigos: list[str] = Field(min_length=1, max_length=200)
    incluir_repuestos: bool = False


class TogroupBatchItemVista(BaseModel):
    codigo_ingresado: str
    modelo_resuelto: Optional[str] = None
    estado: str
    #: Fase 2B.1 -- derivados de `estado` por `derivar_estados_presentacion`
    #: (tabla exacta documentada ahí), nunca ambiguos: un ERROR/INTERRUMPIDO
    #: de la etapa Copilot nunca se presenta como error/interrupción de
    #: scraping, y viceversa.
    estado_scraping: str
    estado_copilot: str
    #: Expuestos a nivel de item (parseados de `fuentes_json` ya guardado,
    #: sin duplicar almacenamiento) para que la grilla los muestre sin pedir
    #: fuentes por fila.
    sku_ingresado: Optional[str] = None
    descripcion: Optional[str] = None
    especificaciones: Optional[str] = None
    aplicacion: Optional[str] = None
    recomendacion: Optional[str] = None
    observacion: Optional[str] = None
    accesorios: Optional[str] = None
    empaque: Optional[str] = None
    medida: Optional[str] = None
    peso: Optional[str] = None
    pregunta_auditoria: Optional[str] = None
    observacion_resolucion: Optional[str] = None
    #: Fase 2A -- preparación determinística de fuentes/prompt.
    prompt_preparado: bool = False
    prompt_version: Optional[str] = None
    preparado_en: Optional[str] = None
    #: Fase 2B -- bridge Selenium de Copilot.
    respuesta_cruda_copilot: Optional[str] = None
    perfil_copilot: Optional[str] = None
    copilot_chat_url: Optional[str] = None
    copilot_intentos: int = 0
    copilot_enviado_en: Optional[str] = None
    copilot_respondido_en: Optional[str] = None
    copilot_error: Optional[str] = None
    #: Fase 2B.1.
    normalizacion_reasoning_aplicada: bool = False
    #: Fase 2B.3.
    normalizacion_etiquetas_aplicada: bool = False
    copilot_queue_enabled: bool = False
    copilot_queued_at: Optional[str] = None
    #: Fase 2B.2 -- PRESENCIA del token de ejecución, nunca su valor.
    copilot_envio_registrado: bool = False
    auditorias: list["TogroupItemAuditoria"] = Field(default_factory=list)


class TogroupItemAuditoria(BaseModel):
    id: int
    pregunta: str
    respuesta: Optional[str] = None
    preguntado_en: str
    respondido_en: Optional[str] = None
    estado: str


class TogroupFuenteArchivo(BaseModel):
    encontrada: bool
    nombre_archivo: Optional[str] = None
    #: Relativa a BASURA_UI -- nunca una ruta absoluta del servidor.
    ruta_relativa: Optional[str] = None
    observacion: str
    #: Fase 2B.1 -- procedencia visible en la grilla (corrección 3).
    tipo: Optional[str] = None
    tamano_bytes: Optional[int] = None
    #: Solo manual: cantidad de páginas si se pudo determinar sin alterar el
    #: PDF (ver `togroup_pipeline_service._contar_paginas_pdf_best_effort`).
    cantidad_paginas: Optional[int] = None
    #: Regla de selección aplicada, ej. "MODELO_A.*" -- documental, no un
    #: patrón que se re-evalúa.
    regla_seleccion: Optional[str] = None


class TogroupFuenteTexto(BaseModel):
    encontrado: bool
    #: Solo el NOMBRE del archivo Excel de origen -- nunca la ruta absoluta.
    archivo_origen: Optional[str] = None
    hoja: Optional[str] = None
    modelo_usado: str
    cantidad_lineas: int


class TogroupFuenteDescripcion(BaseModel):
    encontrada: bool
    origen: str
    campo: str
    valor: Optional[str] = None


class TogroupFuenteMedidaPeso(BaseModel):
    archivo_origen: Optional[str] = None
    columna: str
    valor: Optional[str] = None


class TogroupFuentePrompt(BaseModel):
    version: str
    preparado_en: str


class TogroupFuentes(BaseModel):
    modelo: str
    sku_ingresado: Optional[str] = None
    descripcion: Optional[str] = None
    especificaciones: list[str] = Field(default_factory=list)
    medida: Optional[str] = None
    peso: Optional[str] = None
    imagen: TogroupFuenteArchivo
    manual: TogroupFuenteArchivo
    observaciones: list[str] = Field(default_factory=list)
    #: Fase 2B.1 -- procedencia detallada (corrección 3). Opcionales: se
    #: completan al construir la vista para el endpoint de fuentes/prompt,
    #: pero `construir_fuentes` (uso interno) puede devolver el dict sin
    #: ellos si todavía no se preparó el prompt.
    texto_tecnico: Optional[TogroupFuenteTexto] = None
    descripcion_fuente: Optional[TogroupFuenteDescripcion] = None
    medida_fuente: Optional[TogroupFuenteMedidaPeso] = None
    peso_fuente: Optional[TogroupFuenteMedidaPeso] = None
    prompt: Optional[TogroupFuentePrompt] = None


class TogroupFuentesResponse(BaseModel):
    fuentes: TogroupFuentes
    prompt_version: str
    preparado_en: str


class TogroupPromptResponse(BaseModel):
    prompt: str
    prompt_version: str
    preparado_en: str
    fuentes: TogroupFuentes


class TogroupBatchEstado(BaseModel):
    batch_id: str
    usuario: str
    estado: str
    paso_actual: Optional[str] = None
    modo: str = "modelos"
    packing_prefix: Optional[str] = None
    packing_numero: Optional[int] = None
    workers_copilot: int
    creado_at: str
    actualizado_at: str
    error: Optional[str] = None
    items: list[TogroupBatchItemVista] = Field(default_factory=list)


class CrearLoteResponse(BaseModel):
    batch_id: str


# --------------------------------------------------------------------------
# Fase 2B: bridge Selenium de Copilot.
# --------------------------------------------------------------------------

class AuditAnswerRequest(BaseModel):
    modelo: str = Field(min_length=1)
    respuesta: str = Field(min_length=1)


class TogroupCorreccionRequest(BaseModel):
    #: Fase 2026-09-18: mensaje SIEMPRE escrito a mano por el admin -- nunca
    #: un texto fijo generado por el sistema (decisión explícita de Jhordy).
    mensaje: str = Field(min_length=1, max_length=4000)


class CopilotStatusResponse(BaseModel):
    configurado: bool
    navegador_abierto: bool
    sesion_aparentemente_iniciada: Optional[bool] = None
    ejecucion_activa: bool
    batch_id_activo: Optional[str] = None
    modelo_activo: Optional[str] = None
    estado_item_activo: Optional[str] = None
    ultimo_error: Optional[str] = None
    #: Fase 2B.1 -- visibilidad del coordinador, nunca rutas ni tokens.
    coordinador_habilitado: bool = False
    coordinador_corriendo: bool = False
    cola_lista_para_reanudar: int = 0
    cola_esperando_copilot: int = 0
    #: Fase 2B.2 -- única versión de plantilla que la cola acepta hoy.
    cola_prompt_version_autorizada: Optional[str] = None
    #: Fase 2C -- candado interproceso (`app.core.copilot_process_lock`),
    #: leído en memoria del propio proceso (nunca toca el archivo de lock ni
    #: intenta adquirirlo): quién lo tiene tomado ahora mismo, si alguien.
    candado_interproceso_ocupado: bool = False
    candado_interproceso_proposito: Optional[str] = None


# --------------------------------------------------------------------------
# Fase 2B.1: reprocesamiento manual de una respuesta ya guardada (nunca abre
# Copilot, nunca envía nada).
# --------------------------------------------------------------------------

class TogroupReprocesarFicha(BaseModel):
    especificaciones: str
    aplicacion: str
    recomendacion: str
    observacion: str
    accesorios: str
    empaque: str


class TogroupReprocesarPreviewResponse(BaseModel):
    codigo_ingresado: str
    modelo_resuelto: Optional[str] = None
    resultado_tipo: str  # FICHA|AUDITORIA|INVALIDA
    normalizacion_aplicada: bool
    normalizacion_etiquetas_aplicada: bool
    ficha: Optional[TogroupReprocesarFicha] = None
    pregunta_auditoria: Optional[str] = None
    motivo_invalido: Optional[str] = None


class TogroupReprocesarConfirmarRequest(BaseModel):
    confirmar: bool = Field(default=False)


# --------------------------------------------------------------------------
# Fase 2B.2: selección de plantilla POR ITEM (nunca global). Solo re-prepara
# fuentes/prompt -- no envía nada, no habilita la cola.
# --------------------------------------------------------------------------

class TogroupRepararPromptRequest(BaseModel):
    #: "v1"|"v2"|"v3"|"custom". Se valida contra `togroup_prompt_templates` en
    #: el servicio, no acá: la lista de plantillas existentes vive en un solo
    #: lugar.
    version: str = Field(min_length=1, max_length=10)


class TogroupRepararPromptLoteRequest(TogroupRepararPromptRequest):
    #: Un solo request para "preparar todos": N requests por item chocaban
    #: con el rate limit de 20/min y los sobrantes quedaban sin preparar.
    codigos: list[str] = Field(min_length=1, max_length=1000)


# --------------------------------------------------------------------------
# Fase 2026-09-03: plantilla de prompt editable desde la interfaz
# (version="custom"). Nunca sobrescribe TEMPLATE_V1/V2/V3.
# --------------------------------------------------------------------------

class TogroupPlantillaPersonalizadaRequest(BaseModel):
    texto: str = Field(min_length=1, max_length=100000)


# --------------------------------------------------------------------------
# Fase 2026-09-07: ruta configurable del Excel de packings.
# --------------------------------------------------------------------------

class TogroupPackingRutaResponse(BaseModel):
    ruta: Optional[str] = None
    existe: bool = False
    advertencia: Optional[str] = None
    actualizado_at: Optional[str] = None
    actualizado_por: Optional[str] = None


class TogroupPackingRutaRequest(BaseModel):
    ruta: str = Field(min_length=1, max_length=1000)


class TogroupSpecsLineasRutaRequest(BaseModel):
    ruta: str = Field(min_length=1, max_length=1000)


class TogroupVistaRequest(BaseModel):
    """Vista de Fichas TOGroup compartida entre los dispositivos del usuario."""
    batch: Optional[str] = Field(default=None, max_length=64)
    modo: Literal["modelos", "packing"] = "modelos"
    codigos: str = Field(default="", max_length=20000)
    packing_prefijo: str = Field(default="", max_length=20)
    packing_numero: str = Field(default="", max_length=20)
    incluir_repuestos: bool = False
    seleccionados: list[str] = Field(default_factory=list, max_length=2000)


class OtrasMarcasFoto(BaseModel):
    """Una foto escogida: de qué packing y qué versión (nunca una ruta)."""
    p: str = Field(pattern=r"^P[A-Za-z0-9]{1,20}-\d{1,6}$")
    v: str = Field(min_length=1, max_length=30)


class OtrasMarcasGuardarRequest(BaseModel):
    """Fichas de otras marcas: solo se guarda lo que llega."""
    nota: Optional[str] = Field(default=None, max_length=20_000)
    peso: Optional[str] = Field(default=None, max_length=60)
    medida: Optional[str] = Field(default=None, max_length=60)
    fotos: Optional[dict[Literal["ALLI", "MAN", "ESPEC"], Annotated[list[OtrasMarcasFoto], Field(max_length=200)]]] = None


class OtrasMarcasTraerRequest(BaseModel):
    desde: str = Field(pattern=r"^P\d{4}-\d{1,4}$")
    grupos: list[Literal["ALLI", "MAN", "ESPEC"]] = Field(default_factory=list, max_length=3)
    con_nota: bool = False
    reemplazar_nota: bool = False


class OtrasMarcasEnviarRequest(BaseModel):
    modelos: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(min_length=1, max_length=100)


class TogroupPipelineDirRutaRequest(BaseModel):
    ruta: str = Field(min_length=1, max_length=1000)


# --------------------------------------------------------------------------
# Fase 2B.3: catálogo de ítems ya scrapeados (con fuentes guardadas) para
# reutilizarlos sin repetir el scraping de TOGroup.
# --------------------------------------------------------------------------

class TogroupItemConFuentes(BaseModel):
    batch_id: str
    codigo_ingresado: str
    modelo_resuelto: Optional[str] = None
    sku_ingresado: Optional[str] = None
    descripcion: Optional[str] = None
    estado: str
    prompt_version: Optional[str] = None
    copilot_intentos: int = 0
    preparado_en: Optional[str] = None


class TogroupReutilizarFuentesRequest(BaseModel):
    batch_id: str = Field(min_length=1)
    codigo_ingresado: str = Field(min_length=1)


class TogroupReutilizarFuentesLoteRequest(BaseModel):
    #: Cada origen es un item YA scrapeado (cualquier lote/estado) -- ver
    #: `reutilizar_fuentes_lote`. Mismo límite que `TogroupEncolarRequest`.
    origenes: list[TogroupReutilizarFuentesRequest] = Field(min_length=1, max_length=200)


class TogroupReutilizarFuentesLoteOmitido(BaseModel):
    codigo_ingresado: str
    motivo: str


class TogroupReutilizarFuentesLoteResponse(BaseModel):
    batch_id: str
    omitidos: list[TogroupReutilizarFuentesLoteOmitido]


# --------------------------------------------------------------------------
# Fase 2026-09-09: encolar varios items a la vez para el coordinador
# (`copilot_queue_enabled=1`, sin disparar el envío) -- nunca toca
# `_driver_lock` ni el candado interproceso, eso lo sigue haciendo
# `procesar_siguiente_de_cola` de a un item por vez.
# --------------------------------------------------------------------------

class TogroupEncolarRequest(BaseModel):
    codigos_ingresados: list[str] = Field(min_length=1, max_length=200)


class CopilotCoordinadorIniciarRequest(BaseModel):
    #: Techo real: `togroup_copilot_coordinator.MAX_WORKERS` (reusado acá,
    #: nunca duplicado a mano). Arranque siempre explícito -- este endpoint
    #: nunca se llama solo.
    n_workers: int = Field(default=1, ge=1, le=_COPILOT_MAX_WORKERS)


class TogroupEncolarResultadoItem(BaseModel):
    codigo_ingresado: str
    encolado: bool
    motivo: Optional[str] = None


class TogroupEncolarResponse(BaseModel):
    resultados: list[TogroupEncolarResultadoItem]


# --------------------------------------------------------------------------
# Ficha de repuestos TOTAL (2026-09-30): texto pegado desde Excel, una fila
# por repuesto, columnas separadas por tabulación. Ver
# `repuestos_total_service.parsear_tsv`. Sin estado: no crea lote ni toca la
# base auxiliar.
# --------------------------------------------------------------------------

class TogroupRepuestosTotalRequest(BaseModel):
    texto: str = Field(min_length=1, max_length=400_000)
