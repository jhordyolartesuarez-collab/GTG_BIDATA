import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { TarjetaPlegable } from './togroupPipelineShared'
import type { TogroupPackingRuta } from '../../types/api'

interface RutaConfigCardProps {
  titulo: string
  loadingLabel: string
  /** "archivo" o "carpeta" -- para el mensaje "El {tipo} existe/no existe". */
  tipo: 'archivo' | 'carpeta'
  inputId: string
  inputLabel: string
  queryKey: unknown[]
  queryFn: (signal?: AbortSignal) => Promise<TogroupPackingRuta>
  mutationFn: (ruta: string) => Promise<TogroupPackingRuta>
}

/** Card genérica para una ruta configurable desde la interfaz (fase
 * 2026-09-07: Excel de packings; fase 2026-09-16: Excel de medida/peso y
 * TOGROUP_PIPELINE_DIR) -- mismo patrón ver/editar/guardar/cancelar para las
 * tres. Nunca copia, mueve ni lee el contenido de lo apuntado: solo cambia
 * dónde el backend lo busca la próxima vez. */
export function RutaConfigCard({
  titulo, loadingLabel, tipo, inputId, inputLabel, queryKey, queryFn, mutationFn,
}: RutaConfigCardProps) {
  const queryClient = useQueryClient()
  const rutaQuery = useQuery({ queryKey, queryFn: ({ signal }) => queryFn(signal) })
  const [rutaNueva, setRutaNueva] = useState<string | null>(null)
  const editando = rutaNueva !== null

  const guardar = useMutation({
    mutationFn: () => mutationFn((rutaNueva ?? '').trim()),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKey, data)
      setRutaNueva(null)
    },
  })

  return (
    <TarjetaPlegable
      titulo={titulo}
      aviso={rutaQuery.isError ? '⚠️ No se pudo consultar la ruta'
        : rutaQuery.data && (!rutaQuery.data.ruta ? '⚠️ Sin configurar' : !rutaQuery.data.existe ? `⚠️ El ${tipo} no está en esa ruta` : rutaQuery.data.advertencia ? '⚠️ Revisar' : '✅')}
    >
      {rutaQuery.isLoading && <LoadingBlock label={loadingLabel} />}
      {rutaQuery.isError && <ErrorBanner error={rutaQuery.error} />}
      {rutaQuery.data && !editando && (
        <>
          <p className="break-all font-mono text-xs text-[var(--color-text-muted)]">
            {rutaQuery.data.ruta ?? '(sin configurar)'}
          </p>
          <p className="text-xs text-[var(--color-text-muted)]">
            {rutaQuery.data.ruta &&
              (rutaQuery.data.existe ? `✅ El ${tipo} existe.` : `⚠️ El ${tipo} no existe en esa ruta.`)}
            {rutaQuery.data.actualizado_at &&
              ` · Cambiada el ${rutaQuery.data.actualizado_at} por ${rutaQuery.data.actualizado_por}`}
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
          <label className="block text-xs font-medium" htmlFor={inputId}>
            {inputLabel}
          </label>
          <input
            id={inputId}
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
    </TarjetaPlegable>
  )
}
