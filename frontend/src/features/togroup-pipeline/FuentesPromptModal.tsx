import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { Celda, resumenHash, type ModoPanel } from './togroupPipelineShared'
import { PrepararConPlantillaPersonalizadaBoton } from './PrepararConPlantillaPersonalizadaBoton'

/** Panel de solo lectura: fuentes preparadas o prompt determinístico de un
 * item. Sin botón para enviar a Copilot, sin Selenium, sin respuesta de
 * auditoría, sin edición inline de los seis campos -- nada de eso existe
 * todavía en esta fase. */
export function FuentesPromptModal({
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
        className="card-surface modal-enter max-h-[85vh] w-full max-w-2xl overflow-y-auto break-words"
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
            className={`rounded-md border px-3 py-1 ${modo === 'fuentes' ? 'bg-[var(--color-neutral-bg)]' : ''}`}
            onClick={() => setModo('fuentes')}
          >
            Ver fuentes
          </button>
          <button
            type="button"
            className={`rounded-md border px-3 py-1 ${modo === 'prompt' ? 'bg-[var(--color-neutral-bg)]' : ''}`}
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
