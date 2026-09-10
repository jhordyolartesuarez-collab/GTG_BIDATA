import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner } from '../../components/feedback/StateViews'

/** Fase 2026-09-03: aplica la plantilla personalizada YA GUARDADA a este item
 * puntual -- la edición vive en `PlantillaPersonalizadaCard` (general, arriba
 * en la página), acá solo se dispara "Preparar". */
export function PrepararConPlantillaPersonalizadaBoton({ batchId, codigoIngresado }: { batchId: string; codigoIngresado: string }) {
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
