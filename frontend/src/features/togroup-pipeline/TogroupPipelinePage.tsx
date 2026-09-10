import { Fragment, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import * as api from '../../api/togroupPipeline'
import { urlExportar } from '../../api/togroupPipeline'
import * as productsApi from '../../api/products'
import { ApiClientError } from '../../api/client'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { saveLocalChanges, setSearchResults } from '../search/searchWorkspace'
import { mapearTogroupItemAGrilla } from './togroupToGrid'
import type {
  TogroupBatchEstadoLote,
  TogroupBatchItem,
  TogroupItemConFuentes,
  TogroupItemEstado,
  TogroupModoLote,
} from '../../types/api'

// Lotes activos: se sigue consultando cada 3s. Terminales: se deja de pollear.
// INTERRUMPIDO/CANCELADO son terminales -- no se reintenta solo.
const ESTADOS_ACTIVOS: TogroupBatchEstadoLote[] = ['CREANDO', 'RESOLVIENDO', 'SCRAPEANDO']

// Estados de ITEM que implican trabajo real de Copilot en curso -- el lote
// en sí queda en ESPERANDO_COPILOT durante toda esta etapa (fase 2B), así
// que el polling del lote solo no alcanza: hay que seguir consultando
// mientras CUALQUIER item esté en uno de estos.
const ESTADOS_ITEM_COPILOT_ACTIVOS: TogroupItemEstado[] = [
  'ENVIANDO_COPILOT', 'PROCESANDO_COPILOT', 'LISTA_PARA_REANUDAR',
]

const ESTADO_ITEM: Record<TogroupItemEstado, { icono: string; texto: string; tono: string }> = {
  NO_ENCONTRADO: { icono: '⛔', texto: 'No encontrado en ZK', tono: 'danger' },
  PENDIENTE: { icono: '⏳', texto: 'Pendiente', tono: 'info' },
  SCRAPEANDO: { icono: '🔎', texto: 'Scrapeando TOGroup', tono: 'info' },
  ESPERANDO_COPILOT: { icono: '🤖', texto: 'Esperando Copilot', tono: 'warning' },
  ENVIANDO_COPILOT: { icono: '📤', texto: 'Enviando a Copilot…', tono: 'info' },
  PROCESANDO_COPILOT: { icono: '⏱️', texto: 'Copilot respondiendo…', tono: 'info' },
  ESPERANDO_AUDITORIA: { icono: '❓', texto: 'Auditoría pendiente', tono: 'warning' },
  LISTA_PARA_REANUDAR: { icono: '⏳', texto: 'En cola (reanudar)', tono: 'warning' },
  LISTO: { icono: '✅', texto: 'Listo', tono: 'success' },
  ERROR: { icono: '❌', texto: 'Error', tono: 'danger' },
  ERROR_REQUIERE_REVISION: { icono: '⚠️', texto: 'Requiere revisión manual', tono: 'danger' },
  INTERRUMPIDO: { icono: '⏹️', texto: 'Interrumpido', tono: 'warning' },
}

const TONOS: Record<string, string> = {
  success: 'border-[var(--color-success)] bg-[var(--color-success-bg)] text-[var(--color-success)]',
  info: 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]',
  warning: 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]',
  danger: 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
}

//: Código específico del corte 1.1/2A: el archivo real de contenedores no
//: tiene columna NEW hoy. Mensaje EXACTO pedido, sin el prefijo genérico de
//: ErrorBanner -- este caso tiene su propio banner más claro.
const CODIGO_PACKING_SIN_NEW = 'TOGROUP_PACKING_SIN_COLUMNA_NEW'
const MENSAJE_PACKING_SIN_NEW =
  'El archivo de contenedores no contiene la columna NEW requerida para filtrar este packing.'

function Celda({ texto }: { texto: string | null }) {
  const limpio = (texto ?? '').trim()
  if (!limpio) return <em className="text-[var(--color-text-muted)]">—</em>
  return <span className="break-words">{limpio}</span>
}

/** Resumen seguro del hash de una fuente: solo un prefijo, nunca el hash
 * completo por defecto (misma regla que el resto de la aplicación). */
function resumenHash(sha256: string | null | undefined): string {
  return sha256 ? `, sha256 ${sha256.slice(0, 12)}…` : ''
}

function PackingSinNewBanner() {
  return (
    <div
      role="alert"
      className={`rounded-md border p-3 text-sm ${TONOS.warning}`}
    >
      {MENSAJE_PACKING_SIN_NEW}
    </div>
  )
}

const QUERY_KEY_PACKING_SOURCE = ['togroup-packing-source']

/** Fase 2026-09-07: ruta del Excel de packings (`packings.source_excel` de
 * config.json) -- visible y editable solo mientras el modo "Packing" está
 * elegido. Nunca copia/mueve/lee el contenido del archivo; solo cambia dónde
 * el backend lo busca la próxima vez que se filtre un packing. */
function PackingRutaCard() {
  const queryClient = useQueryClient()
  const rutaQuery = useQuery({
    queryKey: QUERY_KEY_PACKING_SOURCE,
    queryFn: ({ signal }) => api.packingSource(signal),
  })
  const [rutaNueva, setRutaNueva] = useState<string | null>(null)
  const editando = rutaNueva !== null

  const guardar = useMutation({
    mutationFn: () => api.guardarPackingSource((rutaNueva ?? '').trim()),
    onSuccess: (data) => {
      queryClient.setQueryData(QUERY_KEY_PACKING_SOURCE, data)
      setRutaNueva(null)
    },
  })

  return (
    <section className="card-surface space-y-2 text-sm">
      <h2 className="font-semibold">Archivo de packings</h2>
      {rutaQuery.isLoading && <LoadingBlock label="Consultando la ruta configurada…" />}
      {rutaQuery.isError && <ErrorBanner error={rutaQuery.error} />}
      {rutaQuery.data && !editando && (
        <>
          <p className="break-all font-mono text-xs text-[var(--color-text-muted)]">
            {rutaQuery.data.ruta ?? '(sin configurar)'}
          </p>
          <p className="text-xs text-[var(--color-text-muted)]">
            {rutaQuery.data.ruta && (rutaQuery.data.existe ? '✅ El archivo existe.' : '⚠️ El archivo no existe en esa ruta.')}
            {rutaQuery.data.actualizado_at && ` · Cambiada el ${rutaQuery.data.actualizado_at} por ${rutaQuery.data.actualizado_por}`}
          </p>
          {rutaQuery.data.advertencia && (
            <p className="text-xs text-[var(--color-warning)]">{rutaQuery.data.advertencia}</p>
          )}
          <button
            type="button"
            className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs"
            onClick={() => setRutaNueva(rutaQuery.data.ruta ?? '')}
          >
            Cambiar ruta
          </button>
        </>
      )}
      {editando && (
        <>
          <label className="block text-xs font-medium" htmlFor="togroup-packing-ruta">
            Ruta nueva (archivo .xlsx, local o UNC)
          </label>
          <input
            id="togroup-packing-ruta"
            type="text"
            className="w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5 font-mono text-xs"
            value={rutaNueva}
            onChange={(e) => setRutaNueva(e.target.value)}
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
              disabled={guardar.isPending || rutaNueva.trim().length === 0}
              onClick={() => guardar.mutate()}
            >
              {guardar.isPending ? 'Guardando…' : 'Guardar ruta'}
            </button>
            <button
              type="button"
              className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
              disabled={guardar.isPending}
              onClick={() => setRutaNueva(null)}
            >
              Cancelar
            </button>
          </div>
          {guardar.isError && <ErrorBanner error={guardar.error} />}
        </>
      )}
    </section>
  )
}

type ModoPanel = 'fuentes' | 'prompt'

const QUERY_KEY_PLANTILLA_PERSONALIZADA = ['togroup-plantilla-personalizada']

/** Fase 2026-09-03: edición de la plantilla de prompt desde la interfaz
 * (version="custom"). GENERAL -- una sola fila en la base auxiliar, no una
 * copia por item: se edita acá UNA vez y "Preparar" (por item, o en bloque
 * para todo un lote) la reusa. Nunca sobrescribe TEMPLATE_V1/V2/V3. */
function PlantillaPersonalizadaCard({
  batchId, items,
}: {
  batchId: string | null
  items: TogroupBatchItem[]
}) {
  const queryClient = useQueryClient()
  const plantillaQuery = useQuery({
    queryKey: QUERY_KEY_PLANTILLA_PERSONALIZADA,
    queryFn: ({ signal }) => api.plantillaPersonalizada(signal),
  })
  const [texto, setTexto] = useState<string | null>(null)
  const valor = texto ?? plantillaQuery.data?.texto ?? ''
  const hayCambiosSinGuardar = texto !== null && texto !== (plantillaQuery.data?.texto ?? '')

  const guardar = useMutation({
    mutationFn: () => api.guardarPlantillaPersonalizada(valor),
    onSuccess: (data) => {
      queryClient.setQueryData(QUERY_KEY_PLANTILLA_PERSONALIZADA, data)
      setTexto(null)
    },
  })

  //: Mismo criterio que habilita "Enviar a Copilot" por item, sin exigir la
  //: versión autorizada -- acá el objetivo es PREPARAR (recalcular fuentes y
  //: fijar la plantilla), nunca enviar nada.
  const elegibles = items.filter(
    (it) => it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado && !it.copilot_envio_registrado,
  )
  const prepararLote = useMutation({
    mutationFn: async () => {
      await api.guardarPlantillaPersonalizada(valor)
      const resultados = await Promise.allSettled(
        elegibles.map((it) => api.prepararItemConVersion(batchId as string, it.codigo_ingresado, 'custom')),
      )
      return { total: elegibles.length, fallidos: resultados.filter((r) => r.status === 'rejected').length }
    },
    onSuccess: () => {
      setTexto(null)
      queryClient.invalidateQueries({ queryKey: QUERY_KEY_PLANTILLA_PERSONALIZADA })
      if (batchId) queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })

  return (
    <section className="card-surface space-y-2 text-sm">
      <h2 className="font-semibold">Plantilla de prompt personalizada</h2>
      <p className="text-[var(--color-text-muted)]">
        Plantilla general (version=&quot;custom&quot;), aparte de v1/v2/v3 -- editarla acá la cambia para
        TODOS los items, no solo el que estés viendo. Aplicala preparando un item puntual (&quot;Ver
        prompt&quot;) o en bloque con el botón de abajo. Nunca envía nada a Copilot -- eso sigue
        exigiendo la plantilla que autorice la cola.
      </p>
      {plantillaQuery.isLoading && <LoadingBlock label="Cargando plantilla…" />}
      {plantillaQuery.isError && <ErrorBanner error={plantillaQuery.error} />}
      {plantillaQuery.data && (
        <>
          <p className="text-xs text-[var(--color-text-muted)]">
            {plantillaQuery.data.personalizada
              ? `Editada por ${plantillaQuery.data.actualizado_por} · ${plantillaQuery.data.actualizado_at}`
              : 'Todavía sin editar -- arranca de la plantilla v3.'}
            {' '}Debe conservar los marcadores <code>&quot;modelo&quot;</code>, <code>&quot;descripcion&quot;</code>,{' '}
            <code>&quot;especificaciones&quot;</code>, <code>&quot;manual_estado&quot;</code> e{' '}
            <code>&quot;imagen_estado&quot;</code>.
          </p>
          <textarea
            aria-label="Plantilla de prompt personalizada"
            className="h-64 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-xs"
            value={valor}
            onChange={(e) => setTexto(e.target.value)}
          />
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="rounded-md border border-[var(--color-border)] px-3 py-1 disabled:opacity-50"
              disabled={guardar.isPending || !hayCambiosSinGuardar || valor.trim().length === 0}
              onClick={() => guardar.mutate()}
            >
              {guardar.isPending ? 'Guardando…' : 'Guardar plantilla'}
            </button>
            {plantillaQuery.data.personalizada && hayCambiosSinGuardar && (
              <button
                type="button"
                className="rounded-md border border-[var(--color-border)] px-3 py-1 disabled:opacity-50"
                onClick={() => setTexto(null)}
              >
                Restaurar cambios no guardados
              </button>
            )}
            <span className="text-xs text-[var(--color-text-muted)]">
              {guardar.isError
                ? 'Error al guardar'
                : hayCambiosSinGuardar
                  ? 'Cambios sin guardar'
                  : 'Guardado'}
            </span>
            {batchId && (
              <button
                type="button"
                className="rounded-md border border-[var(--color-border)] px-3 py-1 disabled:opacity-50"
                disabled={elegibles.length === 0 || prepararLote.isPending}
                title="Guarda la plantilla y recalcula las fuentes de cada item elegible del lote cargado. No envía nada a Copilot; solo toca items que todavía no salieron a Copilot."
                onClick={() => prepararLote.mutate()}
              >
                {prepararLote.isPending
                  ? 'Preparando…'
                  : `Guardar y preparar los ${elegibles.length} item(s) elegibles de este lote`}
              </button>
            )}
          </div>
          {guardar.isError && <ErrorBanner error={guardar.error} />}
          {prepararLote.isError && <ErrorBanner error={prepararLote.error} />}
          {prepararLote.isSuccess && prepararLote.data && (
            <p className="text-xs text-[var(--color-success)]">
              {prepararLote.data.total - prepararLote.data.fallidos} de {prepararLote.data.total} item(s)
              preparados ✓{prepararLote.data.fallidos > 0 && ` (${prepararLote.data.fallidos} fallaron)`}
            </p>
          )}
        </>
      )}
    </section>
  )
}

/** Fase 2026-09-03: aplica la plantilla personalizada YA GUARDADA a este item
 * puntual -- la edición vive en `PlantillaPersonalizadaCard` (general, arriba
 * en la página), acá solo se dispara "Preparar". */
function PrepararConPlantillaPersonalizadaBoton({ batchId, codigoIngresado }: { batchId: string; codigoIngresado: string }) {
  const queryClient = useQueryClient()
  const preparar = useMutation({
    mutationFn: () => api.prepararItemConVersion(batchId, codigoIngresado, 'custom'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['togroup-prompt', batchId, codigoIngresado] })
      queryClient.invalidateQueries({ queryKey: ['togroup-fuentes', batchId, codigoIngresado] })
      queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })
  return (
    <div className="mt-2">
      <button
        type="button"
        className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm disabled:opacity-50"
        disabled={preparar.isPending}
        title="Recalcula las fuentes de este item con la plantilla personalizada general. No envía nada a Copilot."
        onClick={() => preparar.mutate()}
      >
        {preparar.isPending ? 'Preparando…' : 'Preparar este item con la plantilla personalizada'}
      </button>
      {preparar.isError && <ErrorBanner error={preparar.error} />}
      {preparar.isSuccess && <p className="mt-1 text-xs text-[var(--color-success)]">Item preparado ✓</p>}
    </div>
  )
}

/** Panel de solo lectura: fuentes preparadas o prompt determinístico de un
 * item. Sin botón para enviar a Copilot, sin Selenium, sin respuesta de
 * auditoría, sin edición inline de los seis campos -- nada de eso existe
 * todavía en esta fase. */
function FuentesPromptModal({
  batchId, codigoIngresado, modoInicial, onClose,
}: {
  batchId: string
  codigoIngresado: string
  modoInicial: ModoPanel
  onClose: () => void
}) {
  const [modo, setModo] = useState<ModoPanel>(modoInicial)
  const [copiado, setCopiado] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  useFocusTrap(containerRef, onClose)

  const fuentesQuery = useQuery({
    queryKey: ['togroup-fuentes', batchId, codigoIngresado],
    queryFn: ({ signal }) => api.fuentesDeItem(batchId, codigoIngresado, signal),
  })
  const promptQuery = useQuery({
    queryKey: ['togroup-prompt', batchId, codigoIngresado],
    queryFn: ({ signal }) => api.promptDeItem(batchId, codigoIngresado, signal),
    enabled: modo === 'prompt',
  })

  const copiarPrompt = async () => {
    if (!promptQuery.data) return
    try {
      await navigator.clipboard.writeText(promptQuery.data.prompt)
      setCopiado(true)
      setTimeout(() => setCopiado(false), 2000)
    } catch {
      setCopiado(false)
    }
  }

  const fuentes = fuentesQuery.data?.fuentes ?? promptQuery.data?.fuentes

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-label={`Fuentes y prompt de ${codigoIngresado}`}
        className="card-surface modal-enter max-h-[85vh] w-full max-w-2xl overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">{codigoIngresado}</h2>
          <button type="button" className="rounded-md px-2 py-1 text-sm" onClick={onClose}>
            Cerrar
          </button>
        </div>

        <div className="mt-3 flex gap-2 text-sm">
          <button
            type="button"
            className={`rounded-md border px-3 py-1 ${modo === 'fuentes' ? 'bg-[var(--color-surface-hover)]' : ''}`}
            onClick={() => setModo('fuentes')}
          >
            Ver fuentes
          </button>
          <button
            type="button"
            className={`rounded-md border px-3 py-1 ${modo === 'prompt' ? 'bg-[var(--color-surface-hover)]' : ''}`}
            onClick={() => setModo('prompt')}
          >
            Ver prompt
          </button>
        </div>

        {(fuentesQuery.isLoading || (modo === 'prompt' && promptQuery.isLoading)) && (
          <LoadingBlock label="Cargando…" />
        )}
        {fuentesQuery.isError && <ErrorBanner error={fuentesQuery.error} />}
        {modo === 'prompt' && promptQuery.isError && <ErrorBanner error={promptQuery.error} />}

        {fuentes && (
          <div className="mt-3 text-sm">
            <p className="text-[var(--color-text-muted)]">
              Plantilla versión <strong>{fuentesQuery.data?.prompt_version ?? promptQuery.data?.prompt_version}</strong>
              {' · '}preparado {fuentesQuery.data?.preparado_en ?? promptQuery.data?.preparado_en}
            </p>

            <ul className="mt-2 space-y-1">
              <li>
                {fuentes.imagen.encontrada ? '✅' : '⚠️'} Imagen: {fuentes.imagen.encontrada
                  ? `${fuentes.imagen.nombre_archivo} (${fuentes.imagen.tipo}, ${fuentes.imagen.tamano_bytes} bytes, regla ${fuentes.imagen.regla_seleccion}${resumenHash(fuentes.imagen.sha256)})`
                  : fuentes.imagen.observacion}
              </li>
              <li>
                {fuentes.manual.encontrada ? '✅' : '⚠️'} Manual: {fuentes.manual.encontrada
                  ? `${fuentes.manual.nombre_archivo}${fuentes.manual.cantidad_paginas != null ? ` (${fuentes.manual.cantidad_paginas} páginas)` : ''}, regla ${fuentes.manual.regla_seleccion}${resumenHash(fuentes.manual.sha256)}`
                  : fuentes.manual.observacion}
              </li>
              {fuentes.observaciones.map((o) => (
                <li key={o} className="text-[var(--color-warning)]">⚠️ {o}</li>
              ))}
            </ul>
          </div>
        )}

        {modo === 'fuentes' && fuentes && (
          <dl className="mt-3 space-y-2 text-sm">
            <div>
              <dt className="font-medium">Descripción</dt>
              <dd><Celda texto={fuentes.descripcion} /></dd>
              {fuentes.descripcion_fuente && (
                <dd className="text-xs text-[var(--color-text-muted)]">
                  Origen: {fuentes.descripcion_fuente.origen} · Campo: {fuentes.descripcion_fuente.campo}
                </dd>
              )}
            </div>
            <div>
              <dt className="font-medium">Especificaciones ({fuentes.especificaciones.length})</dt>
              <dd className="whitespace-pre-wrap">{fuentes.especificaciones.join('\n') || '—'}</dd>
              {fuentes.texto_tecnico && (
                <dd className="text-xs text-[var(--color-text-muted)]">
                  Archivo: {fuentes.texto_tecnico.archivo_origen ?? '—'}
                  {fuentes.texto_tecnico.hoja && ` · Hoja: ${fuentes.texto_tecnico.hoja}`}
                  {' · '}Modelo usado: {fuentes.texto_tecnico.modelo_usado}
                  {' · '}Líneas: {fuentes.texto_tecnico.cantidad_lineas}
                </dd>
              )}
            </div>
            <div>
              <dt className="font-medium">Medida / Peso (del Excel, no de Copilot)</dt>
              <dd>{fuentes.medida ?? '—'} / {fuentes.peso ?? '—'}</dd>
              {fuentes.medida_fuente && fuentes.peso_fuente && (
                <dd className="text-xs text-[var(--color-text-muted)]">
                  Archivo: {fuentes.medida_fuente.archivo_origen ?? '—'} · Columna C (medida) / Columna D (peso)
                </dd>
              )}
            </div>
            {fuentes.sku_ingresado && (
              <div>
                <dt className="font-medium">SKU ingresado</dt>
                <dd>{fuentes.sku_ingresado}</dd>
              </div>
            )}
            {fuentes.prompt && (
              <div>
                <dt className="font-medium">Prompt</dt>
                <dd className="text-xs text-[var(--color-text-muted)]">
                  Versión {fuentes.prompt.version} · preparado {fuentes.prompt.preparado_en}
                </dd>
              </div>
            )}
          </dl>
        )}

        {modo === 'prompt' && promptQuery.data && (
          <div className="mt-3">
            <div className="flex justify-end">
              <button
                type="button"
                className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm"
                onClick={copiarPrompt}
              >
                {copiado ? 'Copiado ✓' : 'Copiar prompt'}
              </button>
            </div>
            <pre className="mt-2 max-h-[40vh] overflow-y-auto whitespace-pre-wrap rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs">
              {promptQuery.data.prompt}
            </pre>
            <p className="mt-2 text-xs text-[var(--color-text-muted)]">
              La plantilla personalizada se edita de forma general, arriba en la página (&quot;Plantilla de
              prompt personalizada&quot;) -- no es propia de este item.
            </p>
            <PrepararConPlantillaPersonalizadaBoton batchId={batchId} codigoIngresado={codigoIngresado} />
          </div>
        )}
      </div>
    </div>
  )
}

/** Paralelización: advertencia progresiva antes de arrancar N workers (más
 * perfiles de Chrome de la MISMA cuenta de Copilot = más RAM/CPU y más
 * riesgo de que Copilot cierre la sesión más antigua por conflicto). */
function advertenciaWorkers(n: number): string | null {
  if (n <= 1) return null
  const base =
    'Cada worker abre su propio Chrome con la MISMA cuenta de Copilot: más RAM/CPU por perfil, ' +
    'y Copilot puede cerrar la sesión más antigua si detecta conflicto en la cuenta.'
  if (n <= 3) return base
  return `${base} No recomendado salvo que ya verificaste que tu equipo soporta ${n} Chromes simultáneos y que la cuenta tolera esa cantidad de sesiones.`
}

function CopilotCard() {
  const queryClient = useQueryClient()
  const estadoQuery = useQuery({
    queryKey: ['copilot-status'],
    queryFn: ({ signal }) => api.copilotEstado(signal),
    refetchInterval: 5000,
    refetchIntervalInBackground: true,
  })
  const invalidar = () => {
    queryClient.invalidateQueries({ queryKey: ['copilot-status'] })
    queryClient.invalidateQueries({ queryKey: ['copilot-status-workers'] })
  }
  const abrir = useMutation({ mutationFn: () => api.copilotAbrirPerfil(), onSuccess: invalidar })
  const cerrar = useMutation({ mutationFn: () => api.copilotCerrarPerfil(), onSuccess: invalidar })
  const estado = estadoQuery.data

  const [nWorkers, setNWorkers] = useState(1)
  const workersQuery = useQuery({
    queryKey: ['copilot-status-workers'],
    queryFn: ({ signal }) => api.copilotEstadoWorkers(signal),
    refetchInterval: 5000,
    refetchIntervalInBackground: true,
    enabled: Boolean(estado?.coordinador_corriendo),
  })
  const iniciarCoordinador = useMutation({
    mutationFn: () => api.copilotCoordinadorIniciar(nWorkers), onSuccess: invalidar,
  })
  const detenerCoordinador = useMutation({
    mutationFn: () => api.copilotCoordinadorDetener(), onSuccess: invalidar,
  })
  const abrirWorker = useMutation({
    mutationFn: (workerId: number) => api.copilotAbrirPerfil(workerId), onSuccess: invalidar,
  })
  const advertencia = advertenciaWorkers(nWorkers)

  return (
    <section className="card-surface space-y-2 text-sm">
      <h2 className="font-semibold">Copilot</h2>
      {estadoQuery.isLoading && <LoadingBlock label="Consultando estado de Copilot…" />}
      {estadoQuery.isError && <ErrorBanner error={estadoQuery.error} />}
      {estado && (
        <ul className="space-y-1 text-[var(--color-text-muted)]">
          <li>{estado.configurado ? '✅' : '⚠️'} Perfil {estado.configurado ? 'configurado' : 'sin configurar (COPILOT_CHROME_PROFILE_DIR)'}</li>
          <li>{estado.navegador_abierto ? '✅' : '⬜'} Navegador {estado.navegador_abierto ? 'abierto' : 'cerrado'}</li>
          {estado.navegador_abierto && (
            <li>
              {estado.sesion_aparentemente_iniciada ? '✅' : '⚠️'} Sesión{' '}
              {estado.sesion_aparentemente_iniciada === null
                ? 'desconocida (hay una ejecución en curso)'
                : estado.sesion_aparentemente_iniciada ? 'iniciada' : 'no iniciada'}
            </li>
          )}
          <li>
            {estado.ejecucion_activa ? '🔄' : '⬜'}{' '}
            {estado.ejecucion_activa
              ? `Procesando ${estado.modelo_activo ?? ''} (${estado.estado_item_activo})`
              : 'Sin ejecución activa'}
          </li>
          {estado.ultimo_error && (
            <li className="text-[var(--color-danger)]">Último error: {estado.ultimo_error}</li>
          )}
          <li>
            {estado.coordinador_habilitado ? '🔄' : '⏸️'}{' '}
            Coordinador de cola {estado.coordinador_habilitado ? 'habilitado' : 'apagado (fase 2B.1)'}
            {estado.coordinador_habilitado && ` · ${estado.coordinador_corriendo ? 'corriendo' : 'detenido'}`}
          </li>
          <li>
            En cola: {estado.cola_lista_para_reanudar} auditoría(s) respondida(s) · {estado.cola_esperando_copilot} esperando Copilot
            {estado.cola_prompt_version_autorizada &&
              ` · solo plantilla ${estado.cola_prompt_version_autorizada}`}
          </li>
          <li>
            {estado.candado_interproceso_ocupado ? '🔒' : '🔓'}{' '}
            Candado interproceso {estado.candado_interproceso_ocupado
              ? `ocupado (${estado.candado_interproceso_proposito ?? 'motivo desconocido'})`
              : 'libre'}
          </li>
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
          disabled={!estado?.configurado || estado?.navegador_abierto || abrir.isPending}
          onClick={() => abrir.mutate()}
        >
          {abrir.isPending ? 'Abriendo…' : 'Abrir perfil para iniciar sesión'}
        </button>
        {estado?.navegador_abierto && (
          <button
            type="button"
            className="rounded-md border border-[var(--color-danger)] px-3 py-1.5 text-xs text-[var(--color-danger)] disabled:opacity-50"
            disabled={estado.ejecucion_activa || cerrar.isPending}
            onClick={() => cerrar.mutate()}
          >
            {cerrar.isPending ? 'Cerrando…' : 'Cerrar navegador'}
          </button>
        )}
        <button
          type="button"
          className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
          disabled={estadoQuery.isFetching}
          onClick={() => estadoQuery.refetch()}
        >
          {estadoQuery.isFetching ? 'Actualizando…' : 'Actualizar estado'}
        </button>
        {estadoQuery.dataUpdatedAt > 0 && (
          <span className="text-xs text-[var(--color-text-muted)]">
            Última actualización: {new Date(estadoQuery.dataUpdatedAt).toLocaleTimeString('es')}
          </span>
        )}
      </div>
      {abrir.isError && <ErrorBanner error={abrir.error} />}
      {cerrar.isError && <ErrorBanner error={cerrar.error} />}

      <div className="border-t border-[var(--color-border)] pt-2 space-y-2">
        <h3 className="font-medium text-xs uppercase tracking-wide text-[var(--color-text-muted)]">
          Workers (paralelización)
        </h3>
        <p className="text-xs text-[var(--color-text-muted)]">
          Cada worker es un perfil de Chrome DISTINTO logueado con la MISMA cuenta de Copilot -- nunca arranca
          solo, exige este paso explícito.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs" htmlFor="copilot-n-workers">Cantidad de workers</label>
          <select
            id="copilot-n-workers"
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1 text-xs"
            value={nWorkers}
            disabled={estado?.coordinador_corriendo}
            onChange={(e) => setNWorkers(Number(e.target.value))}
          >
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
          {!estado?.coordinador_corriendo ? (
            <button
              type="button"
              className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
              disabled={iniciarCoordinador.isPending}
              onClick={() => {
                const mensaje = `¿Iniciar el coordinador con ${nWorkers} worker(s)?` +
                  (advertencia ? `\n\n${advertencia}` : '')
                if (window.confirm(mensaje)) iniciarCoordinador.mutate()
              }}
            >
              {iniciarCoordinador.isPending ? 'Iniciando…' : `Iniciar ${nWorkers} worker(s)`}
            </button>
          ) : (
            <button
              type="button"
              className="rounded-md border border-[var(--color-danger)] px-3 py-1.5 text-xs text-[var(--color-danger)] disabled:opacity-50"
              disabled={detenerCoordinador.isPending}
              onClick={() => detenerCoordinador.mutate()}
            >
              {detenerCoordinador.isPending ? 'Deteniendo…' : `Detener (${estado.coordinador_n_workers} activo(s))`}
            </button>
          )}
        </div>
        {advertencia && !estado?.coordinador_corriendo && (
          <p className="text-xs text-[var(--color-warning)]">{advertencia}</p>
        )}
        {iniciarCoordinador.isError && <ErrorBanner error={iniciarCoordinador.error} />}
        {detenerCoordinador.isError && <ErrorBanner error={detenerCoordinador.error} />}
        {estado?.coordinador_corriendo && workersQuery.data && (
          <ul className="grid gap-1 sm:grid-cols-2">
            {workersQuery.data.workers.map((w) => (
              <li key={w.worker_id} className="rounded-md border border-[var(--color-border)] p-1.5 text-xs">
                <span className="font-medium">Worker {w.worker_id}</span>
                {' -- '}
                {w.navegador_abierto ? '✅ perfil abierto' : '⬜ perfil cerrado'}
                {' · '}
                {w.ejecucion_activa ? `🔄 ${w.estado_item_activo ?? 'activo'}` : 'inactivo'}
                {!w.navegador_abierto && (
                  <button
                    type="button"
                    className="ml-2 underline disabled:opacity-50"
                    disabled={abrirWorker.isPending}
                    onClick={() => abrirWorker.mutate(w.worker_id)}
                  >
                    abrir perfil
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

/** Formulario de respuesta a UNA auditoría pendiente -- fila propia, ancho
 * completo (una pregunta/respuesta no entra bien en una celda angosta). */
function AuditoriaForm({ batchId, item }: { batchId: string; item: TogroupBatchItem }) {
  const [respuesta, setRespuesta] = useState('')
  const queryClient = useQueryClient()
  const responder = useMutation({
    mutationFn: () => api.copilotResponderAuditoria(batchId, item.modelo_resuelto ?? '', respuesta),
    onSuccess: (res) => {
      queryClient.setQueryData(['togroup-pipeline-batch', batchId], res)
      setRespuesta('')
    },
  })
  const historial = item.auditorias.filter((a) => a.estado === 'RESPONDIDA')

  return (
    <tr className="border-t border-[var(--color-border)] bg-[var(--color-warning-bg)]">
      <td colSpan={18} className="p-3">
        {historial.length > 0 && (
          <ol className="mb-2 space-y-1 text-xs text-[var(--color-text-muted)]">
            {historial.map((a) => (
              <li key={a.id}>
                <strong>P:</strong> {a.pregunta} <strong>R:</strong> {a.respuesta}
              </li>
            ))}
          </ol>
        )}
        <p className="font-medium">
          Auditoría #{item.auditorias.length} de {item.codigo_ingresado}: {item.pregunta_auditoria}
        </p>
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <textarea
            className="h-16 w-full max-w-xl rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 text-sm"
            value={respuesta}
            onChange={(e) => setRespuesta(e.target.value)}
            disabled={responder.isPending}
            aria-label={`Respuesta a la auditoría de ${item.codigo_ingresado}`}
          />
          <button
            type="button"
            className={`rounded-md bg-[var(--color-info)] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${responder.isPending ? 'button-loading' : ''}`}
            disabled={responder.isPending || respuesta.trim() === ''}
            onClick={() => responder.mutate()}
          >
            {responder.isPending ? 'Enviando…' : 'Enviar respuesta'}
          </button>
        </div>
        {responder.isError && <ErrorBanner error={responder.error} />}
      </td>
    </tr>
  )
}

/** Reprocesamiento manual de una respuesta ya guardada (fase 2B.1). Nunca
 * abre Copilot, nunca envía nada: solo aplica el normalizador/parser
 * corregidos sobre `respuesta_cruda_copilot` que ya existe. Vista previa
 * primero, confirmación explícita antes de aplicar. */
function ReprocesarModal({
  batchId, codigoIngresado, onClose,
}: {
  batchId: string
  codigoIngresado: string
  onClose: () => void
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  useFocusTrap(containerRef, onClose)
  const queryClient = useQueryClient()

  const preview = useQuery({
    queryKey: ['togroup-reprocesar-preview', batchId, codigoIngresado],
    queryFn: () => api.reprocesarPreview(batchId, codigoIngresado),
  })
  const confirmar = useMutation({
    mutationFn: () => api.reprocesarConfirmar(batchId, codigoIngresado),
    onSuccess: (res) => {
      queryClient.setQueryData(['togroup-pipeline-batch', batchId], res)
      onClose()
    },
  })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-label={`Reprocesar respuesta guardada de ${codigoIngresado}`}
        className="card-surface modal-enter max-h-[85vh] w-full max-w-2xl overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Reprocesar respuesta guardada -- {codigoIngresado}</h2>
          <button type="button" className="rounded-md px-2 py-1 text-sm" onClick={onClose}>
            Cerrar
          </button>
        </div>
        <p className="mt-1 text-xs text-[var(--color-text-muted)]">
          Usa la respuesta cruda de Copilot ya guardada. No abre Copilot ni envía nada.
        </p>

        {preview.isLoading && <LoadingBlock label="Calculando vista previa…" />}
        {preview.isError && <ErrorBanner error={preview.error} />}

        {preview.data && (
          <div className="mt-3 space-y-2 text-sm">
            <p>
              Resultado: <strong>{preview.data.resultado_tipo}</strong>
              {preview.data.normalizacion_aplicada && (
                <span className="ml-2 text-[var(--color-warning)]">
                  (se retiró un encabezado de razonamiento)
                </span>
              )}
              {preview.data.normalizacion_etiquetas_aplicada && (
                <span className="ml-2 text-[var(--color-warning)]">
                  (se insertaron saltos de línea entre etiquetas pegadas)
                </span>
              )}
            </p>
            {preview.data.ficha && (
              <dl className="space-y-2">
                {Object.entries(preview.data.ficha).map(([campo, valor]) => (
                  <div key={campo}>
                    <dt className="font-medium capitalize">{campo}</dt>
                    <dd className="whitespace-pre-wrap text-[var(--color-text-muted)]">{valor}</dd>
                  </div>
                ))}
              </dl>
            )}
            {preview.data.pregunta_auditoria && (
              <p className="text-[var(--color-warning)]">Auditoría: {preview.data.pregunta_auditoria}</p>
            )}
            {preview.data.motivo_invalido && (
              <p className="text-[var(--color-danger)]">Sigue inválida: {preview.data.motivo_invalido}</p>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                className={`rounded-md bg-[var(--color-info)] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${confirmar.isPending ? 'button-loading' : ''}`}
                disabled={confirmar.isPending}
                onClick={() => {
                  if (window.confirm('¿Aplicar este resultado reprocesado? Esto SÍ modifica el item guardado.')) {
                    confirmar.mutate()
                  }
                }}
              >
                {confirmar.isPending ? 'Aplicando…' : 'Confirmar y aplicar'}
              </button>
            </div>
            {confirmar.isError && <ErrorBanner error={confirmar.error} />}
          </div>
        )}
      </div>
    </div>
  )
}

/** Fase 2B.3, encargo explícito: modelos que ya pasaron por el scraper de
 * TOGroup en CUALQUIER lote anterior, para no repetir ese scraping cuando
 * ya se tienen las fuentes. "Reutilizar sin scrapear" clona esas fuentes en
 * un ítem NUEVO (identidad propia, sin intentos previos) listo para
 * preparar/enviar; "Volver a scrapear" solo prellena el modelo abajo -- el
 * usuario sigue confirmando con "Iniciar lote" él mismo. */
function FuentesReutilizablesCard({
  onScrapearDeNuevo, onReutilizado,
}: {
  onScrapearDeNuevo: (modelo: string) => void
  onReutilizado: (batchId: string) => void
}) {
  const query = useQuery({
    queryKey: ['togroup-items-con-fuentes'],
    queryFn: ({ signal }) => api.itemsConFuentes(signal),
  })
  const reutilizar = useMutation({
    mutationFn: (item: TogroupItemConFuentes) => api.reutilizarFuentes(item.batch_id, item.codigo_ingresado),
    onSuccess: (res) => onReutilizado(res.batch_id),
  })
  const items = query.data ?? []
  const reutilizandoClave = reutilizar.isPending
    ? `${reutilizar.variables.batch_id}:${reutilizar.variables.codigo_ingresado}`
    : null

  // Selección múltiple -> un solo lote nuevo (mismo patrón que "Encolar a
  // Copilot" más abajo en esta página: Set de claves + checkbox "todos").
  const [seleccionados, setSeleccionados] = useState<Set<string>>(new Set())
  const clavesDisponibles = items.map((it) => `${it.batch_id}:${it.codigo_ingresado}`)
  const reutilizarLote = useMutation({
    mutationFn: (origenes: { batch_id: string; codigo_ingresado: string }[]) => api.reutilizarFuentesLote(origenes),
    onSuccess: (res) => {
      onReutilizado(res.batch_id)
      setSeleccionados(new Set())
    },
  })

  return (
    <section className="card-surface space-y-2 text-sm">
      <h2 className="font-semibold">Modelos con fuentes guardadas</h2>
      <p className="text-[var(--color-text-muted)]">
        Ya scrapeados antes, en cualquier lote. "Reutilizar sin scrapear" arma un ítem nuevo con esas
        mismas fuentes, sin volver a tocar TOGroup. "Volver a scrapear" solo prellena el modelo abajo.
      </p>
      {query.isLoading && <LoadingBlock label="Consultando modelos con fuentes guardadas…" />}
      {query.isError && <ErrorBanner error={query.error} />}
      {!query.isLoading && items.length === 0 && (
        <p className="text-[var(--color-text-muted)]">Todavía no hay ningún modelo scrapeado.</p>
      )}
      {items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className={`rounded-md bg-[var(--color-info)] px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50 ${reutilizarLote.isPending ? 'button-loading' : ''}`}
              disabled={seleccionados.size === 0 || reutilizarLote.isPending}
              title="Junta las fuentes de todos los items seleccionados en UN SOLO lote nuevo, sin volver a scrapear."
              onClick={() => {
                const origenes = items
                  .filter((it) => seleccionados.has(`${it.batch_id}:${it.codigo_ingresado}`))
                  .map((it) => ({ batch_id: it.batch_id, codigo_ingresado: it.codigo_ingresado }))
                reutilizarLote.mutate(origenes)
              }}
            >
              {reutilizarLote.isPending
                ? 'Reutilizando…'
                : `Reutilizar ${seleccionados.size} seleccionado(s) en un lote nuevo`}
            </button>
          </div>
          <div className="max-h-96 overflow-y-auto overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--color-border)]">
                  <th className="p-2">
                    <input
                      type="checkbox"
                      aria-label="Seleccionar todos los modelos con fuentes guardadas"
                      checked={clavesDisponibles.length > 0 && seleccionados.size === clavesDisponibles.length}
                      onChange={(e) => setSeleccionados(e.target.checked ? new Set(clavesDisponibles) : new Set())}
                    />
                  </th>
                  <th className="p-2">Modelo</th>
                  <th className="p-2">Descripción</th>
                  <th className="p-2">Último estado</th>
                  <th className="p-2">Plantilla</th>
                  <th className="p-2">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it) => {
                  const clave = `${it.batch_id}:${it.codigo_ingresado}`
                  const reutilizandoEsteItem = reutilizandoClave === clave
                  return (
                    <tr key={clave} className="border-b border-[var(--color-border)]">
                      <td className="p-2">
                        <input
                          type="checkbox"
                          aria-label={`Seleccionar ${it.modelo_resuelto ?? it.codigo_ingresado}`}
                          checked={seleccionados.has(clave)}
                          onChange={(e) => {
                            setSeleccionados((prev) => {
                              const siguiente = new Set(prev)
                              if (e.target.checked) siguiente.add(clave)
                              else siguiente.delete(clave)
                              return siguiente
                            })
                          }}
                        />
                      </td>
                      <td className="p-2 font-mono">{it.modelo_resuelto ?? it.codigo_ingresado}</td>
                      <td className="p-2"><Celda texto={it.descripcion} /></td>
                      <td className="p-2">{ESTADO_ITEM[it.estado]?.texto ?? it.estado}</td>
                      <td className="p-2">{it.prompt_version ?? '—'}</td>
                      <td className="p-2">
                        <div className="flex flex-wrap gap-1">
                          <button
                            type="button"
                            className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                            onClick={() => onScrapearDeNuevo(it.modelo_resuelto ?? it.codigo_ingresado)}
                          >
                            Volver a scrapear
                          </button>
                          <button
                            type="button"
                            className={`rounded-md bg-[var(--color-info)] px-2 py-1 text-xs font-semibold text-white disabled:opacity-50 ${reutilizandoEsteItem ? 'button-loading' : ''}`}
                            disabled={reutilizar.isPending}
                            onClick={() => reutilizar.mutate(it)}
                          >
                            {reutilizandoEsteItem ? 'Reutilizando…' : 'Reutilizar sin scrapear'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
      {reutilizar.isError && <ErrorBanner error={reutilizar.error} />}
      {reutilizarLote.isError && <ErrorBanner error={reutilizarLote.error} />}
      {reutilizarLote.isSuccess && reutilizarLote.data.omitidos.length > 0 && (
        <p className="text-xs text-[var(--color-danger)]">
          {reutilizarLote.data.omitidos.length} item(s) omitido(s): {reutilizarLote.data.omitidos
            .map((o) => `${o.codigo_ingresado}: ${o.motivo}`).join(' · ')}
        </p>
      )}
    </section>
  )
}

export function TogroupPipelinePage() {
  const [modo, setModo] = useState<TogroupModoLote>('modelos')
  const [codigosTexto, setCodigosTexto] = useState('')
  const [packingPrefijo, setPackingPrefijo] = useState('')
  const [packingNumero, setPackingNumero] = useState('')
  const [batchId, setBatchId] = useState<string | null>(null)
  const [panelAbierto, setPanelAbierto] = useState<{ codigo: string; modo: ModoPanel } | null>(null)
  const [panelReprocesar, setPanelReprocesar] = useState<string | null>(null)
  const [seleccionados, setSeleccionados] = useState<Set<string>>(new Set())
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const crear = useMutation({
    mutationFn: () => {
      if (modo === 'packing') {
        const numero = Number(packingNumero)
        return api.crearLotePacking(packingPrefijo.trim(), numero)
      }
      const codigos = codigosTexto
        .split(/\r?\n/)
        .map((c) => c.trim())
        .filter(Boolean)
      return api.crearLoteModelos(codigos)
    },
    onSuccess: (res) => setBatchId(res.batch_id),
  })

  const consulta = useQuery({
    queryKey: ['togroup-pipeline-batch', batchId],
    queryFn: ({ signal }) => api.estado(batchId as string, signal),
    enabled: batchId !== null,
    refetchInterval: (query) => {
      const data = query.state.data
      if (!data) return 3000
      const loteActivo = ESTADOS_ACTIVOS.includes(data.estado)
      const copilotActivo = data.items.some(
        (it) => ESTADOS_ITEM_COPILOT_ACTIVOS.includes(it.estado) || it.estado === 'ESPERANDO_AUDITORIA',
      )
      return loteActivo || copilotActivo ? 3000 : false
    },
    // El lote puede tardar minutos (scraping real). El usuario tiene que poder
    // cambiar de pestaña y seguir trabajando en otra cosa (requisito explícito)
    // sin que el polling se pause -- el default de react-query lo pausa apenas
    // la pestaña pierde el foco (hallazgo real de la validación 2026-09-02: un
    // lote que ya había terminado seguía mostrando "Pendiente" en pantalla).
    refetchIntervalInBackground: true,
  })

  const cancelar = useMutation({
    mutationFn: () => api.cancelarLote(batchId as string),
    onSuccess: (res) => queryClient.setQueryData(['togroup-pipeline-batch', batchId], res),
  })

  // Misma queryKey que CopilotCard -- TanStack Query deduplica la petición,
  // esto no dispara un segundo polling real. Se usa acá solo para
  // deshabilitar "Enviar a Copilot" mientras cualquier item esté activo.
  const copilotEstadoQuery = useQuery({
    queryKey: ['copilot-status'],
    queryFn: ({ signal }) => api.copilotEstado(signal),
    refetchInterval: 5000,
    refetchIntervalInBackground: true,
  })
  const copilotOcupado = copilotEstadoQuery.data?.ejecucion_activa ?? false
  //: Fase 2B.2: única plantilla que el backend acepta para enviar. Se lee del
  //: estado del bridge, nunca se codifica acá -- la fuente es
  //: `togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA`.
  const versionAutorizada = copilotEstadoQuery.data?.cola_prompt_version_autorizada ?? null

  const enviarACopilot = useMutation({
    mutationFn: (codigoIngresado: string) => api.copilotIniciarEnvio(batchId as string, codigoIngresado),
    onSuccess: (res) => queryClient.setQueryData(['togroup-pipeline-batch', batchId], res),
  })

  const prepararConVersion = useMutation({
    mutationFn: (codigoIngresado: string) =>
      api.prepararItemConVersion(batchId as string, codigoIngresado, versionAutorizada as string),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] }),
  })

  const encolarLote = useMutation({
    mutationFn: (codigos: string[]) => api.copilotEncolar(batchId as string, codigos),
    onSuccess: () => {
      setSeleccionados(new Set())
      if (batchId) queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })

  // Fase 2026-09-09: "Enviar a grilla" -- precarga en /productos-grilla los
  // campos que Copilot ya completó, vía el MISMO mecanismo real que "Editar
  // resultados en grilla" de ProductsListPage (busquedaMasiva + workspace).
  // Nunca guarda nada: solo precarga `cambiosLocales`, el guardado real lo
  // sigue haciendo el usuario desde la grilla (safe_save_service).
  const enviarAGrilla = useMutation({
    mutationFn: async (items: TogroupBatchItem[]) => {
      const modelos = items.map((it) => it.modelo_resuelto ?? it.codigo_ingresado)
      const resultado = await productsApi.busquedaMasiva({ textoPegado: modelos.join('\n'), tipo: 'modelo' })
      const porModelo = new Map(items.map((it) => [it.modelo_resuelto ?? it.codigo_ingresado, it]))
      const sinCargar: string[] = []
      for (const r of resultado.resultados) {
        const item = porModelo.get(r.entrada_original)
        const encontrado = r.estado === 'ENCONTRADO_POR_MODELO' || r.estado === 'ENCONTRADO_POR_SKU'
        if (encontrado && r.producto && item) {
          saveLocalChanges(String(r.producto.modelo), mapearTogroupItemAGrilla(item))
        } else {
          sinCargar.push(r.entrada_original)
        }
      }
      setSearchResults(resultado.resultados.map((r) => r.entrada_original).join('\n'), 'modelo', resultado)
      return { total: items.length, sinCargar }
    },
    onSuccess: (res) => {
      if (res.sinCargar.length > 0) {
        window.alert(
          `${res.sinCargar.length} de ${res.total} modelo(s) no se pudieron precargar (todavía no existen en ` +
            `BD_PRODUCTOS -- probablemente necesitan pasar primero por "Alta desde ZK"): ${res.sinCargar.join(', ')}`,
        )
      }
      navigate('/productos-grilla?origen=workspace')
    },
  })

  const estadoLote = consulta.data
  //: Mismo criterio que habilita "Enviar a Copilot" por item (`puedeEnviar`
  //: más abajo, en el render de la fila) -- acá se recalcula aparte solo
  //: para poder ofrecer "seleccionar todos los elegibles" antes de mapear
  //: la tabla.
  const elegiblesParaEncolar = (estadoLote?.items ?? [])
    .filter(
      (it) =>
        it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado &&
        versionAutorizada != null && it.prompt_version === versionAutorizada,
    )
    .map((it) => it.codigo_ingresado)
  const itemsListo = (estadoLote?.items ?? []).filter((it) => it.estado === 'LISTO')
  const loteActivo = estadoLote ? ESTADOS_ACTIVOS.includes(estadoLote.estado) : false
  const puedeIniciar =
    modo === 'packing' ? packingPrefijo.trim() !== '' && packingNumero.trim() !== '' : codigosTexto.trim() !== ''

  const crearEsPackingSinNew =
    crear.isError && crear.error instanceof ApiClientError && crear.error.codigo === CODIGO_PACKING_SIN_NEW

  return (
    <div className="page-enter mx-auto max-w-6xl space-y-6 p-4">
      <header>
        <h1 className="text-xl font-semibold">Fichas técnicas TOGroup</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Lista de modelos: pegá un Modelo o SKU por línea (un SKU se resuelve automáticamente
          contra ZK_ORDENAMIENTO.xlsx). Packing: filtra los modelos NEW de un packing directamente
          desde DESCARGA CONTENEDORES.xlsx, igual que el extractor original. El scraping de TOGroup
          corre en esta PC; un solo item puede estar en Copilot a la vez en toda la app.
        </p>
      </header>

      <CopilotCard />

      <PlantillaPersonalizadaCard batchId={batchId} items={estadoLote?.items ?? []} />

      <FuentesReutilizablesCard
        onScrapearDeNuevo={(modelo) => {
          setModo('modelos')
          setCodigosTexto(modelo)
        }}
        onReutilizado={(nuevoBatchId) => setBatchId(nuevoBatchId)}
      />

      <section className="card-surface space-y-3">
        <div className="flex gap-4 text-sm" role="radiogroup" aria-label="Modo de ingreso">
          <label className="flex items-center gap-1.5">
            <input
              type="radio"
              name="modo-lote"
              checked={modo === 'modelos'}
              onChange={() => setModo('modelos')}
              disabled={crear.isPending || loteActivo}
            />
            Lista de modelos
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="radio"
              name="modo-lote"
              checked={modo === 'packing'}
              onChange={() => setModo('packing')}
              disabled={crear.isPending || loteActivo}
            />
            Packing
          </label>
        </div>

        {modo === 'modelos' ? (
          <>
            <label className="block text-sm font-medium" htmlFor="togroup-codigos">
              Modelos o SKU (uno por línea)
            </label>
            <textarea
              id="togroup-codigos"
              className="h-40 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-sm"
              value={codigosTexto}
              onChange={(e) => setCodigosTexto(e.target.value)}
              disabled={crear.isPending || loteActivo}
            />
          </>
        ) : (
          <div className="flex flex-wrap gap-4">
            <label className="text-sm">
              Prefijo (ej. P2026)
              <input
                type="text"
                className="mt-1 block w-32 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5"
                value={packingPrefijo}
                onChange={(e) => setPackingPrefijo(e.target.value)}
                disabled={crear.isPending || loteActivo}
              />
            </label>
            <label className="text-sm">
              Número (ej. 55)
              <input
                type="number"
                className="mt-1 block w-24 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5"
                value={packingNumero}
                onChange={(e) => setPackingNumero(e.target.value)}
                disabled={crear.isPending || loteActivo}
              />
            </label>
          </div>
        )}
        {modo === 'packing' && <PackingRutaCard />}

        <div className="flex flex-wrap items-end gap-4">
          <button
            type="button"
            className={`rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${crear.isPending ? 'button-loading' : ''}`}
            disabled={crear.isPending || !puedeIniciar || loteActivo}
            onClick={() => crear.mutate()}
          >
            {crear.isPending ? 'Iniciando…' : 'Iniciar lote'}
          </button>
          {loteActivo && (
            <button
              type="button"
              className={`rounded-md border border-[var(--color-danger)] px-4 py-2 text-sm font-semibold text-[var(--color-danger)] disabled:opacity-50 ${cancelar.isPending ? 'button-loading' : ''}`}
              disabled={cancelar.isPending}
              onClick={() => cancelar.mutate()}
            >
              {cancelar.isPending ? 'Cancelando…' : 'Cancelar lote'}
            </button>
          )}
        </div>
        {crearEsPackingSinNew && <PackingSinNewBanner />}
        {crear.isError && !crearEsPackingSinNew && <ErrorBanner error={crear.error} />}
        {cancelar.isError && <ErrorBanner error={cancelar.error} />}
      </section>

      {batchId && consulta.isLoading && <LoadingBlock label="Cargando estado del lote…" />}
      {batchId && consulta.isError && <ErrorBanner error={consulta.error} onRetry={() => consulta.refetch()} />}

      {estadoLote && (
        <section className="space-y-4">
          <div className="card-surface">
            <p className="font-semibold">
              Estado del lote: {estadoLote.estado}
              {estadoLote.modo === 'packing' && estadoLote.packing_prefix && (
                <span className="ml-2 text-sm font-normal text-[var(--color-text-muted)]">
                  (packing {estadoLote.packing_prefix}-{estadoLote.packing_numero})
                </span>
              )}
            </p>
            {estadoLote.paso_actual && (
              <p className="mt-1 text-sm text-[var(--color-text-muted)]">{estadoLote.paso_actual}</p>
            )}
            {estadoLote.error && (
              <p className="mt-1 text-sm text-[var(--color-danger)]">{estadoLote.error}</p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <button
                type="button"
                className={`rounded-md bg-[var(--color-info)] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${encolarLote.isPending ? 'button-loading' : ''}`}
                disabled={seleccionados.size === 0 || encolarLote.isPending}
                title="Habilita los items seleccionados para el coordinador de cola. No los envía acá mismo -- el coordinador (si está activado) los toma de a uno."
                onClick={() => {
                  const codigos = [...seleccionados]
                  if (
                    window.confirm(
                      `¿Encolar ${codigos.length} item(s) para Copilot? Quedan habilitados para que el ` +
                        'coordinador de cola los envíe de a uno; no se envían en este momento.',
                    )
                  ) {
                    encolarLote.mutate(codigos)
                  }
                }}
              >
                {encolarLote.isPending
                  ? 'Encolando…'
                  : `Encolar ${seleccionados.size} seleccionado(s) a Copilot`}
              </button>
              {itemsListo.length > 0 && (
                <button
                  type="button"
                  className={`rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm disabled:opacity-50 ${enviarAGrilla.isPending ? 'button-loading' : ''}`}
                  disabled={enviarAGrilla.isPending}
                  title="Precarga en /productos-grilla los campos que Copilot ya completó para cada item Listo. No guarda nada: el guardado real lo hacés desde la grilla."
                  onClick={() => enviarAGrilla.mutate(itemsListo)}
                >
                  {enviarAGrilla.isPending
                    ? 'Enviando…'
                    : `Enviar los ${itemsListo.length} Listo a grilla`}
                </button>
              )}
            </div>
            <a
              className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm"
              href={urlExportar(estadoLote.batch_id)}
            >
              Exportar a Excel
            </a>
          </div>
          {encolarLote.isError && <ErrorBanner error={encolarLote.error} />}
          {encolarLote.isSuccess && encolarLote.data && (
            <p className="text-xs text-[var(--color-success)]">
              {encolarLote.data.resultados.filter((r) => r.encolado).length} de{' '}
              {encolarLote.data.resultados.length} item(s) encolados ✓
              {encolarLote.data.resultados.some((r) => !r.encolado) && (
                <span className="ml-1 text-[var(--color-danger)]">
                  ({encolarLote.data.resultados.filter((r) => !r.encolado)
                    .map((r) => `${r.codigo_ingresado}: ${r.motivo}`).join(' · ')})
                </span>
              )}
            </p>
          )}
          {enviarAGrilla.isError && <ErrorBanner error={enviarAGrilla.error} />}

          <div className="overflow-x-auto">
            <table className="w-full min-w-[1000px] text-sm">
              <thead>
                <tr className="text-left text-[var(--color-text-muted)]">
                  <th className="p-2">
                    <input
                      type="checkbox"
                      aria-label="Seleccionar todos los elegibles"
                      checked={elegiblesParaEncolar.length > 0 && seleccionados.size === elegiblesParaEncolar.length}
                      disabled={elegiblesParaEncolar.length === 0}
                      onChange={(e) => setSeleccionados(e.target.checked ? new Set(elegiblesParaEncolar) : new Set())}
                    />
                  </th>
                  <th className="p-2">Código ingresado</th>
                  <th className="p-2">SKU</th>
                  <th className="p-2">Modelo</th>
                  <th className="p-2">Descripción</th>
                  <th className="p-2">Estado scraping</th>
                  <th className="p-2">Estado Copilot</th>
                  <th className="p-2">Fuentes</th>
                  <th className="p-2">Especificaciones</th>
                  <th className="p-2">Aplicación</th>
                  <th className="p-2">Recomendación</th>
                  <th className="p-2">Observación</th>
                  <th className="p-2">Accesorios</th>
                  <th className="p-2">Empaque</th>
                  <th className="p-2">Medida</th>
                  <th className="p-2">Peso</th>
                  <th className="p-2">Auditoría pendiente</th>
                  <th className="p-2">Error</th>
                  <th className="p-2">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {estadoLote.items.map((it: TogroupBatchItem) => {
                  const info = ESTADO_ITEM[it.estado]
                  const puedeVerFuentes = it.estado === 'ESPERANDO_COPILOT'
                  //: El envío exige la plantilla autorizada (fase 2B.2): el
                  //: backend rechaza cualquier otra, así que la interfaz no
                  //: ofrece un botón que va a fallar.
                  const versionOk = versionAutorizada != null && it.prompt_version === versionAutorizada
                  const puedeEnviar =
                    it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado && versionOk
                  const puedePreparar =
                    it.estado === 'ESPERANDO_COPILOT' &&
                    versionAutorizada != null &&
                    !versionOk &&
                    it.copilot_intentos === 0 &&
                    !it.copilot_envio_registrado
                  const preparandoEsteItem =
                    prepararConVersion.isPending && prepararConVersion.variables === it.codigo_ingresado
                  const enviandoEsteItem = enviarACopilot.isPending && enviarACopilot.variables === it.codigo_ingresado
                  const tieneError = it.estado === 'ERROR' || it.estado === 'ERROR_REQUIERE_REVISION'
                  const puedeReprocesar = it.estado === 'ERROR' && Boolean(it.respuesta_cruda_copilot)
                  const puedeEnviarAGrilla = it.estado === 'LISTO'
                  const enviandoEsteAGrilla =
                    enviarAGrilla.isPending && enviarAGrilla.variables?.length === 1 &&
                    enviarAGrilla.variables[0].codigo_ingresado === it.codigo_ingresado
                  return (
                    <Fragment key={it.codigo_ingresado}>
                      <tr className="border-t border-[var(--color-border)]">
                        <td className="p-2">
                          {puedeEnviar && (
                            <input
                              type="checkbox"
                              aria-label={`Seleccionar ${it.codigo_ingresado} para encolar`}
                              checked={seleccionados.has(it.codigo_ingresado)}
                              onChange={(e) =>
                                setSeleccionados((prev) => {
                                  const next = new Set(prev)
                                  if (e.target.checked) next.add(it.codigo_ingresado)
                                  else next.delete(it.codigo_ingresado)
                                  return next
                                })
                              }
                            />
                          )}
                        </td>
                        <td className="p-2 font-mono">{it.codigo_ingresado}</td>
                        <td className="p-2 font-mono"><Celda texto={it.sku_ingresado} /></td>
                        <td className="p-2 font-mono">{it.modelo_resuelto ?? '—'}</td>
                        <td className="p-2"><Celda texto={it.descripcion} /></td>
                        <td className="p-2">
                          <span className="text-xs" title={it.observacion_resolucion ?? undefined}>
                            {it.estado_scraping}
                          </span>
                        </td>
                        <td className="p-2">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${TONOS[info.tono]}`}
                            title={it.observacion_resolucion ?? undefined}
                          >
                            {info.icono} {it.estado_copilot}
                          </span>
                        </td>
                        <td className="p-2">
                          {puedeVerFuentes ? (
                            <div className="flex gap-1">
                              <button
                                type="button"
                                className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                                onClick={() => setPanelAbierto({ codigo: it.codigo_ingresado, modo: 'fuentes' })}
                              >
                                Ver fuentes
                              </button>
                              <button
                                type="button"
                                className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                                onClick={() => setPanelAbierto({ codigo: it.codigo_ingresado, modo: 'prompt' })}
                              >
                                Ver prompt
                              </button>
                            </div>
                          ) : (
                            <em className="text-xs text-[var(--color-text-muted)]">—</em>
                          )}
                        </td>
                        <td className="p-2"><Celda texto={it.especificaciones} /></td>
                        <td className="p-2"><Celda texto={it.aplicacion} /></td>
                        <td className="p-2"><Celda texto={it.recomendacion} /></td>
                        <td className="p-2"><Celda texto={it.observacion} /></td>
                        <td className="p-2"><Celda texto={it.accesorios} /></td>
                        <td className="p-2"><Celda texto={it.empaque} /></td>
                        <td className="p-2"><Celda texto={it.medida} /></td>
                        <td className="p-2"><Celda texto={it.peso} /></td>
                        <td className="p-2">
                          {it.estado === 'ESPERANDO_AUDITORIA' || it.pregunta_auditoria ? (
                            <span className="text-xs" title={it.pregunta_auditoria ?? undefined}>Sí</span>
                          ) : (
                            <em className="text-xs text-[var(--color-text-muted)]">No</em>
                          )}
                        </td>
                        <td className="p-2">
                          {tieneError && it.respuesta_cruda_copilot && (
                            <details className="text-xs">
                              <summary className="cursor-pointer text-[var(--color-danger)]">
                                {it.copilot_error ?? 'Ver error'}
                              </summary>
                              <pre className="mt-1 max-h-32 max-w-xs overflow-auto whitespace-pre-wrap rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2">
                                {it.respuesta_cruda_copilot}
                              </pre>
                            </details>
                          )}
                          {tieneError && !it.respuesta_cruda_copilot && it.copilot_error && (
                            <span className="text-xs text-[var(--color-danger)]">{it.copilot_error}</span>
                          )}
                          {!tieneError && <em className="text-xs text-[var(--color-text-muted)]">—</em>}
                        </td>
                        <td className="p-2">
                          {puedeEnviar && (
                            <button
                              type="button"
                              className={`rounded-md bg-[var(--color-info)] px-2 py-1 text-xs font-semibold text-white disabled:opacity-50 ${enviandoEsteItem ? 'button-loading' : ''}`}
                              disabled={copilotOcupado || enviarACopilot.isPending}
                              title={`Prompt versión ${it.prompt_version ?? '?'}`}
                              onClick={() => {
                                if (
                                  window.confirm(
                                    `¿Enviar el prompt preparado de "${it.codigo_ingresado}" (${it.modelo_resuelto}) a Copilot? ` +
                                      'Esto abre un chat nuevo y envía el mensaje de verdad.',
                                  )
                                ) {
                                  enviarACopilot.mutate(it.codigo_ingresado)
                                }
                              }}
                            >
                              {enviandoEsteItem ? 'Enviando…' : 'Enviar a Copilot'}
                            </button>
                          )}
                          {puedePreparar && (
                            <button
                              type="button"
                              className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs ${preparandoEsteItem ? 'button-loading' : ''}`}
                              disabled={prepararConVersion.isPending}
                              title={`Recalcula las fuentes y fija la plantilla ${versionAutorizada}. No envía nada a Copilot.`}
                              onClick={() => prepararConVersion.mutate(it.codigo_ingresado)}
                            >
                              {preparandoEsteItem
                                ? 'Preparando…'
                                : `Preparar con plantilla ${versionAutorizada}`}
                            </button>
                          )}
                          {puedeReprocesar && (
                            <button
                              type="button"
                              className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                              onClick={() => setPanelReprocesar(it.codigo_ingresado)}
                            >
                              Reprocesar respuesta guardada
                            </button>
                          )}
                          {puedeEnviarAGrilla && (
                            <button
                              type="button"
                              className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs disabled:opacity-50 ${enviandoEsteAGrilla ? 'button-loading' : ''}`}
                              disabled={enviarAGrilla.isPending}
                              title="Precarga en /productos-grilla los campos que Copilot completó. No guarda nada."
                              onClick={() => enviarAGrilla.mutate([it])}
                            >
                              {enviandoEsteAGrilla ? 'Enviando…' : 'Enviar a grilla'}
                            </button>
                          )}
                          {it.copilot_envio_registrado && it.estado !== 'LISTO' && (
                            <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                              Ya tuvo un envío: no se reenvía automáticamente.
                            </p>
                          )}
                          {!puedeEnviar && !puedePreparar && !puedeReprocesar && !puedeEnviarAGrilla && (
                            <em className="text-xs text-[var(--color-text-muted)]">—</em>
                          )}
                        </td>
                      </tr>
                      {it.estado === 'ESPERANDO_AUDITORIA' && (
                        <AuditoriaForm batchId={estadoLote.batch_id} item={it} />
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
          {enviarACopilot.isError && <ErrorBanner error={enviarACopilot.error} />}
        </section>
      )}

      {panelAbierto && estadoLote && (
        <FuentesPromptModal
          batchId={estadoLote.batch_id}
          codigoIngresado={panelAbierto.codigo}
          modoInicial={panelAbierto.modo}
          onClose={() => setPanelAbierto(null)}
        />
      )}

      {panelReprocesar && estadoLote && (
        <ReprocesarModal
          batchId={estadoLote.batch_id}
          codigoIngresado={panelReprocesar}
          onClose={() => setPanelReprocesar(null)}
        />
      )}
    </div>
  )
}
