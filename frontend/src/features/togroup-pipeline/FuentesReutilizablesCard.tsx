import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { Celda, ESTADO_ITEM } from './togroupPipelineShared'
import type { TogroupItemConFuentes } from '../../types/api'

/** Fase 2B.3, encargo explícito: modelos que ya pasaron por el scraper de
 * TOGroup en CUALQUIER lote anterior, para no repetir ese scraping cuando
 * ya se tienen las fuentes. "Reutilizar sin scrapear" clona esas fuentes en
 * un ítem NUEVO (identidad propia, sin intentos previos) listo para
 * preparar/enviar; "Volver a scrapear" solo prellena el modelo abajo -- el
 * usuario sigue confirmando con "Iniciar lote" él mismo. */
export function FuentesReutilizablesCard({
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
