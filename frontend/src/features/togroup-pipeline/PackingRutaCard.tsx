import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'

const QUERY_KEY_PACKING_SOURCE = ['togroup-packing-source']

/** Fase 2026-09-07: ruta del Excel de packings (`packings.source_excel` de
 * config.json) -- visible y editable solo mientras el modo "Packing" está
 * elegido. Nunca copia/mueve/lee el contenido del archivo; solo cambia dónde
 * el backend lo busca la próxima vez que se filtre un packing. */
export function PackingRutaCard() {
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
