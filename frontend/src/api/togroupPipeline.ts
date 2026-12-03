import { apiRequest } from './client'
import type {
  CopilotStatus,
  CopilotStatusWorkers,
  OtrasMarcasCambios,
  OtrasMarcasDetalle,
  OtrasMarcasEnvio,
  OtrasMarcasLista,
  OtrasMarcasPacking,
  OtrasMarcasTraer,
  TogroupBatchEstado,
  TogroupDesdePackingResponse,
  TogroupEncolarResponse,
  TogroupFuentesResponse,
  TogroupItemConFuentes,
  TogroupModoLote,
  TogroupPackingRuta,
  TogroupPlantillaPersonalizada,
  TogroupPromptResponse,
  TogroupReprocesarPreviewResponse,
  TogroupReutilizarFuentesLoteResponse,
  TogroupRepuestosTotalResultado,
  TogroupRepuestosRecoleccion,
} from '../types/api'

const BASE = '/api/admin/togroup-pipeline'

/** `incluirRepuestos`: los -SP- van a Copilot (foto de AMS + ficha de Repuestos
 * TOTAL); apagado, el backend los separa del lote y solo les baja la foto. */
export function crearLoteModelos(codigos: string[], incluirRepuestos = false) {
  return apiRequest<{ batch_id: string }>(`${BASE}/batches`, {
    method: 'POST',
    body: { modo: 'modelos' as TogroupModoLote, codigos, workers_copilot: 1, incluir_repuestos: incluirRepuestos },
  })
}

/** Packing ya scrapeado -> UN lote con todos sus modelos NEW preparados, listos para encolar. */
export function armarLoteDesdePacking(prefijo: string, numero: number, incluirRepuestos = false) {
  return apiRequest<TogroupDesdePackingResponse>(`${BASE}/batches/desde-packing`, {
    method: 'POST',
    body: { packing_prefix: prefijo, packing_numero: numero, incluir_repuestos: incluirRepuestos },
  })
}

/** Lo mismo para una lista pegada de Modelo/SKU (cada código se resuelve contra ZK). */
export function armarLoteDesdeModelos(codigos: string[], incluirRepuestos = false) {
  return apiRequest<TogroupDesdePackingResponse>(`${BASE}/batches/desde-modelos`, {
    method: 'POST',
    body: { codigos, incluir_repuestos: incluirRepuestos },
  })
}

export function crearLotePacking(prefijo: string, numero: number, forzarScraping = false, incluirRepuestos = false) {
  return apiRequest<{ batch_id: string }>(`${BASE}/batches`, {
    method: 'POST',
    body: {
      modo: 'packing' as TogroupModoLote, codigos: [],
      packing_prefix: prefijo, packing_numero: numero, workers_copilot: 1,
      ...(forzarScraping ? { forzar_scraping: true } : {}),
      incluir_repuestos: incluirRepuestos,
    },
  })
}

export function estado(batchId: string, signal?: AbortSignal) {
  return apiRequest<TogroupBatchEstado>(`${BASE}/batches/${encodeURIComponent(batchId)}`, { signal })
}

/** Fase 2026-09-10: el lote más reciente (por `creado_at`), o `null` si
 * nunca se creó ninguno -- para que la pestaña abierta en frío sin
 * `?batch=` adopte sola el último lote (sync celular/PC). */
export function ultimoLote(signal?: AbortSignal) {
  return apiRequest<TogroupBatchEstado | null>(`${BASE}/batches/ultimo`, { signal })
}

export interface TogroupVista {
  batch: string | null
  modo: TogroupModoLote
  codigos: string
  packing_prefijo: string
  packing_numero: string
  incluir_repuestos: boolean
  seleccionados: string[]
}

/** Vista de la página compartida entre los dispositivos del usuario (2026-10-27). */
export function vista(signal?: AbortSignal) {
  return apiRequest<{ version: number; estado: TogroupVista } | null>(`${BASE}/vista`, { signal })
}

export function guardarVista(estado: TogroupVista) {
  return apiRequest<{ version: number }>(`${BASE}/vista`, { method: 'POST', body: estado })
}

export function cancelarLote(batchId: string) {
  return apiRequest<TogroupBatchEstado>(`${BASE}/batches/${encodeURIComponent(batchId)}/cancel`, {
    method: 'POST',
  })
}

export function urlExportar(batchId: string) {
  return `${BASE}/batches/${encodeURIComponent(batchId)}/export.xlsx`
}

/** URL del stream SSE del lote (sincronización entre dispositivos, fase
 * 2026-09-17) -- para pasarle a `new EventSource(...)`, nunca a `apiRequest`
 * (esto no es JSON de una sola vez, es un stream). */
export function streamUrl(batchId: string) {
  return `${BASE}/batches/${encodeURIComponent(batchId)}/stream`
}

// --- Fase 2B.3: reutilizar fuentes ya scrapeadas, sin repetir el scraping
// de TOGroup. ---

export function itemsConFuentes(signal?: AbortSignal) {
  return apiRequest<TogroupItemConFuentes[]>(`${BASE}/items-con-fuentes`, { signal })
}

export function reutilizarFuentes(batchIdOrigen: string, codigoIngresado: string) {
  return apiRequest<{ batch_id: string }>(`${BASE}/items-con-fuentes/reutilizar`, {
    method: 'POST',
    body: { batch_id: batchIdOrigen, codigo_ingresado: codigoIngresado },
  })
}

/** Varios orígenes ya scrapeados -> UN SOLO lote nuevo, de una. */
export function reutilizarFuentesLote(origenes: { batch_id: string; codigo_ingresado: string }[]) {
  return apiRequest<TogroupReutilizarFuentesLoteResponse>(`${BASE}/items-con-fuentes/reutilizar-lote`, {
    method: 'POST',
    body: { origenes },
  })
}

// --- Fase 2A: fuentes/prompt determinísticos por item (solo lectura, sin
// enviar nada a Copilot todavía) ---

export function fuentesDeItem(batchId: string, codigoIngresado: string, signal?: AbortSignal) {
  return apiRequest<TogroupFuentesResponse>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/fuentes`,
    { signal },
  )
}

/** Abre el Explorador de Windows en la PC del servidor con el archivo fuente
 * del item seleccionado. La ruta nunca viaja al navegador. */
export function abrirUbicacionFuentes(batchId: string, codigoIngresado: string) {
  return apiRequest<{ tipo: string }>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/abrir-ubicacion`,
    { method: 'POST' },
  )
}

export function promptDeItem(batchId: string, codigoIngresado: string, signal?: AbortSignal) {
  return apiRequest<TogroupPromptResponse>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/prompt`,
    { signal },
  )
}

/** Fase 2B.2: fija la plantilla de UN item y recalcula sus fuentes. No abre
 * Copilot, no envía nada y no habilita la cola. El backend rechaza cualquier
 * item que ya haya tenido un envío real. */
export function prepararItemConVersion(batchId: string, codigoIngresado: string, version: string) {
  return apiRequest<TogroupPromptResponse>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/preparar`,
    { method: 'POST', body: { version } },
  )
}

export function prepararLoteConVersion(batchId: string, codigos: string[], version: string) {
  return apiRequest<{ total: number; fallidos: number; codigos_fallidos: string[] }>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/preparar`,
    { method: 'POST', body: { version, codigos } },
  )
}

// --- Fase 2026-09-03: plantilla de prompt editable desde la interfaz
// (version="custom"). Nunca sobrescribe TEMPLATE_V1/V2/V3. ---

/** `repuestos`: la plantilla de los repuestos -SP- (aparte de la general). */
export function plantillaPersonalizada(signal?: AbortSignal, repuestos = false) {
  return apiRequest<TogroupPlantillaPersonalizada>(
    `${BASE}/plantilla-personalizada${repuestos ? '?repuestos=true' : ''}`, { signal })
}

export function guardarPlantillaPersonalizada(texto: string, repuestos = false) {
  return apiRequest<TogroupPlantillaPersonalizada>(`${BASE}/plantilla-personalizada${repuestos ? '?repuestos=true' : ''}`, {
    method: 'POST',
    body: { texto },
  })
}

// --- Fichas de otras marcas (docs/FICHAS_OTRAS_MARCAS.md): nota + fotos escogidas, sin scraping ---

const OTRAS = `${BASE}/otras-marcas`
const otrasPacking = (p: { prefijo: string; numero: number }) => `${OTRAS}/${encodeURIComponent(p.prefijo)}/${p.numero}`
const otrasModelo = (p: { prefijo: string; numero: number }, modelo: string) =>
  `${otrasPacking(p)}/modelos/${encodeURIComponent(modelo)}`

export const otrasMarcasPackings = (signal?: AbortSignal) =>
  apiRequest<OtrasMarcasPacking[]>(`${OTRAS}/packings`, { signal })

export const otrasMarcasLista = (p: { prefijo: string; numero: number }, signal?: AbortSignal) =>
  apiRequest<OtrasMarcasLista>(otrasPacking(p), { signal })

export const otrasMarcasDetalle = (p: { prefijo: string; numero: number }, modelo: string, signal?: AbortSignal) =>
  apiRequest<OtrasMarcasDetalle>(otrasModelo(p, modelo), { signal })

/** Guarda solo lo que se manda: la nota y las fotos se guardan por separado. */
export const otrasMarcasGuardar = (p: { prefijo: string; numero: number }, modelo: string, body: OtrasMarcasCambios) =>
  apiRequest<{ guardado_en: string }>(otrasModelo(p, modelo), { method: 'PATCH', body })

export const otrasMarcasTraer = (p: { prefijo: string; numero: number }, modelo: string, body: OtrasMarcasTraer) =>
  apiRequest<OtrasMarcasDetalle>(`${otrasModelo(p, modelo)}/traer`, { method: 'POST', body })

export const otrasMarcasEnviar = (p: { prefijo: string; numero: number }, modelos: string[]) =>
  apiRequest<OtrasMarcasEnvio>(`${otrasPacking(p)}/enviar`, { method: 'POST', body: { modelos } })

export const otrasMarcasPlantilla = (signal?: AbortSignal) =>
  apiRequest<TogroupPlantillaPersonalizada>(`${OTRAS}/plantilla`, { signal })

export const guardarOtrasMarcasPlantilla = (texto: string) =>
  apiRequest<TogroupPlantillaPersonalizada>(`${OTRAS}/plantilla`, { method: 'POST', body: { texto } })

// --- Fase 2026-09-07: ruta configurable del Excel de packings. Nunca copia
// ni abre el archivo -- solo lee/escribe dónde está. ---

export function packingSource(signal?: AbortSignal) {
  return apiRequest<TogroupPackingRuta>(`${BASE}/packing-source`, { signal })
}

export function guardarPackingSource(ruta: string) {
  return apiRequest<TogroupPackingRuta>(`${BASE}/packing-source`, {
    method: 'POST',
    body: { ruta },
  })
}

// --- Fase 2026-09-16: ruta configurable del Excel de medida/peso (mismo
// config.json que packings) y de TOGROUP_PIPELINE_DIR (override en la base
// auxiliar). Mismo formato de respuesta que packing-source. ---

export function specsLineasSource(signal?: AbortSignal) {
  return apiRequest<TogroupPackingRuta>(`${BASE}/specs-lineas-source`, { signal })
}

export function guardarSpecsLineasSource(ruta: string) {
  return apiRequest<TogroupPackingRuta>(`${BASE}/specs-lineas-source`, {
    method: 'POST',
    body: { ruta },
  })
}

export function pipelineDirSource(signal?: AbortSignal) {
  return apiRequest<TogroupPackingRuta>(`${BASE}/pipeline-dir-source`, { signal })
}

export function guardarPipelineDirSource(ruta: string) {
  return apiRequest<TogroupPackingRuta>(`${BASE}/pipeline-dir-source`, {
    method: 'POST',
    body: { ruta },
  })
}

// --- Fase 2B: bridge Selenium de Copilot ---

export function copilotIniciarEnvio(batchId: string, codigoIngresado: string) {
  return apiRequest<TogroupBatchEstado>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/copilot/start`,
    { method: 'POST' },
  )
}

/** Fase 2026-09-09: habilita varios items para el coordinador de cola de una
 * sola vez -- nunca dispara el envío acá mismo (eso lo hace el coordinador,
 * `COPILOT_COORDINATOR_ENABLED`, de a un item por vez). */
export function copilotEncolar(batchId: string, codigosIngresados: string[]) {
  return apiRequest<TogroupEncolarResponse>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/copilot/encolar`,
    { method: 'POST', body: { codigos_ingresados: codigosIngresados } },
  )
}

/** Recuperación manual de un item ERROR_REQUIERE_REVISION (2026-09-16):
 * limpia los rastros de envío anterior y lo vuelve a ESPERANDO_COPILOT.
 * Exige este clic explícito -- nunca se dispara sola. Riesgo aceptado
 * explícitamente por Jhordy: si el mensaje original SÍ llegó a Copilot,
 * puede generar un envío duplicado en una conversación nueva. */
export function copilotReintentarManual(batchId: string, codigoIngresado: string) {
  return apiRequest<TogroupBatchEstado>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/copilot/reintentar-manual`,
    { method: 'POST' },
  )
}

/** Recuperación manual de un item ERROR por respuesta mal formada
 * (2026-09-18): reabre la MISMA conversación de Copilot con un mensaje
 * escrito a mano -- a diferencia de reintentar-manual, acá la respuesta
 * anterior sí llegó, solo estaba mal formada, así que no hace falta perder
 * la conversación. */
export function copilotEnviarCorreccion(batchId: string, codigoIngresado: string, mensaje: string) {
  return apiRequest<TogroupBatchEstado>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/copilot/corregir`,
    { method: 'POST', body: { mensaje } },
  )
}

export function copilotResponderAuditoria(batchId: string, modelo: string, respuesta: string) {
  return apiRequest<TogroupBatchEstado>(`${BASE}/batches/${encodeURIComponent(batchId)}/audit-answer`, {
    method: 'POST',
    body: { modelo, respuesta },
  })
}

// --- Fase 2B.1: reprocesamiento manual de una respuesta ya guardada. Nunca
// abre Copilot, nunca envía nada. ---

export function reprocesarPreview(batchId: string, codigoIngresado: string) {
  return apiRequest<TogroupReprocesarPreviewResponse>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/reprocesar-preview`,
    { method: 'POST' },
  )
}

export function reprocesarConfirmar(batchId: string, codigoIngresado: string) {
  return apiRequest<TogroupBatchEstado>(
    `${BASE}/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(codigoIngresado)}/reprocesar-confirmar`,
    { method: 'POST', body: { confirmar: true } },
  )
}

const COPILOT_BASE = '/api/admin/copilot'

export function copilotEstado(signal?: AbortSignal) {
  return apiRequest<CopilotStatus>(`${COPILOT_BASE}/status`, { signal })
}

/** Cerebro de IA de las fichas TOGroup (Estado técnico). */
export type CerebroId = 'copilot' | 'gemini' | 'aistudio'
export interface CerebroIa {
  cerebro: string
  opciones: { id: CerebroId; nombre: string; configurado: boolean }[]
  /** Modelo de Gemini en uso (cerebro "gemini") y los elegibles. */
  modelo_gemini: string
  modelos_gemini: { id: string; nombre: string }[]
}

export function copilotCerebro(signal?: AbortSignal) {
  return apiRequest<CerebroIa>(`${COPILOT_BASE}/cerebro`, { signal })
}

export function copilotCambiarCerebro(cerebro: CerebroId) {
  return apiRequest<CerebroIa>(`${COPILOT_BASE}/cerebro`, { method: 'POST', body: { cerebro } })
}

export function copilotCambiarModeloGemini(modelo: string) {
  return apiRequest<CerebroIa>(`${COPILOT_BASE}/cerebro/gemini-modelo`, { method: 'POST', body: { modelo } })
}

export function copilotAbrirPerfil(workerId = 0) {
  return apiRequest<CopilotStatus>(`${COPILOT_BASE}/profile/open?worker_id=${workerId}`, { method: 'POST' })
}

export function copilotCerrarPerfil(workerId = 0) {
  return apiRequest<CopilotStatus>(`${COPILOT_BASE}/profile/close?worker_id=${workerId}`, { method: 'POST' })
}

// --- Paralelización: N workers (perfiles de Chrome distintos, misma cuenta
// de Copilot). Arranque siempre explícito -- ver advertencias progresivas en
// `CopilotCard`. ---

export function copilotEstadoWorkers(signal?: AbortSignal) {
  return apiRequest<CopilotStatusWorkers>(`${COPILOT_BASE}/status/workers`, { signal })
}

export function copilotCoordinadorIniciar(nWorkers: number) {
  return apiRequest<CopilotStatus>(`${COPILOT_BASE}/coordinator/start`, {
    method: 'POST', body: { n_workers: nWorkers },
  })
}

export function copilotCoordinadorDetener() {
  return apiRequest<CopilotStatus>(`${COPILOT_BASE}/coordinator/stop`, { method: 'POST' })
}

/** Saca de la cola los modelos que esperan Copilot (siguen preparados). */
export function copilotVaciarCola() {
  return apiRequest<CopilotStatus & { desencolados: number }>(`${COPILOT_BASE}/cola/vaciar`, { method: 'POST' })
}

/** Solicitud de cambio de descripción para el grupo de WhatsApp (2026-09-29). */
export interface DescripcionSolicitud {
  id: number
  batch_id: string
  codigo_ingresado: string
  modelo: string | null
  sku: string | null
  descripcion_anterior: string | null
  descripcion_nueva: string
  estado: 'PENDIENTE' | 'ENVIADA'
  enviada_por: string | null
  enviada_at: string | null
}

export function descripciones(signal?: AbortSignal) {
  return apiRequest<DescripcionSolicitud[]>(`${BASE}/descripciones`, { signal })
}

export function editarDescripcion(id: number, descripcionNueva: string) {
  return apiRequest<{ ok: boolean }>(`${BASE}/descripciones/${id}`, {
    method: 'PATCH',
    body: { descripcion_nueva: descripcionNueva },
  })
}

export function marcarDescripcionesEnviadas(ids: number[]) {
  return apiRequest<{ marcadas: number }>(`${BASE}/descripciones/marcar-enviadas`, {
    method: 'POST',
    body: { ids },
  })
}

/** Ficha de repuestos TOTAL: `texto` son las filas pegadas desde Excel
 * (columnas separadas por tabulación). Sin lote ni estado en el servidor. */
export function generarRepuestosTotal(texto: string) {
  return apiRequest<TogroupRepuestosTotalResultado>(`${BASE}/repuestos-total/generar`, {
    method: 'POST',
    body: { texto },
  })
}

/** Recolector AMS/togroup (Chrome propio en la PC servidor): `texto` = un modelo
 * por línea. Corre en segundo plano; el avance se consulta con `estadoRecoleccionRepuestos`. */
export function recolectarRepuestosTotal(texto: string) {
  return apiRequest<TogroupRepuestosRecoleccion>(`${BASE}/repuestos-total/recolectar`, {
    method: 'POST',
    body: { texto },
  })
}

export function estadoRecoleccionRepuestos() {
  return apiRequest<TogroupRepuestosRecoleccion>(`${BASE}/repuestos-total/recolectar`)
}

export function pararRecoleccionRepuestos() {
  return apiRequest<TogroupRepuestosRecoleccion>(`${BASE}/repuestos-total/recolectar/parar`, { method: 'POST' })
}
