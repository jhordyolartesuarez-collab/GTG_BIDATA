import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner } from '../../components/feedback/StateViews'
import type { TogroupBatchItem } from '../../types/api'

/** Recuperación manual de un item ERROR por respuesta mal formada
 * (2026-09-18): reabre la MISMA conversación de Copilot (nunca una nueva,
 * ver `copilotReintentarManual` para ese otro caso) con un mensaje escrito a
 * mano -- fila propia, igual que `AuditoriaForm`. */
export function CorreccionForm({ batchId, item }: { batchId: string; item: TogroupBatchItem }) {
  const [mensaje, setMensaje] = useState('')
  const queryClient = useQueryClient()
  const corregir = useMutation({
    mutationFn: () => api.copilotEnviarCorreccion(batchId, item.codigo_ingresado, mensaje),
    onSuccess: (res) => {
      queryClient.setQueryData(['togroup-pipeline-batch', batchId], res)
      setMensaje('')
    },
  })

  return (
    <tr className="border-t border-[var(--color-border)] bg-[var(--color-danger-bg)]">
      <td colSpan={18} className="p-3">
        <p className="font-medium">
          {item.codigo_ingresado}: Copilot ya respondió, pero no con el formato esperado
          {item.copilot_error ? ` (${item.copilot_error})` : ''}.
        </p>
        <p className="mt-1 text-xs text-[var(--color-text-muted)]">
          Este mensaje reabre la MISMA conversación -- nunca se pierde lo ya discutido. Pedile explícitamente
          que regenere la ficha completa con las seis etiquetas.
        </p>
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <textarea
            className="h-16 w-full max-w-xl rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 text-sm"
            value={mensaje}
            onChange={(e) => setMensaje(e.target.value)}
            disabled={corregir.isPending}
            aria-label={`Mensaje de corrección para ${item.codigo_ingresado}`}
          />
          <button
            type="button"
            className={`rounded-md bg-[var(--color-info)] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${corregir.isPending ? 'button-loading' : ''}`}
            disabled={corregir.isPending || mensaje.trim() === ''}
            onClick={() => corregir.mutate()}
          >
            {corregir.isPending ? 'Enviando…' : 'Enviar corrección'}
          </button>
        </div>
        {corregir.isError && <ErrorBanner error={corregir.error} />}
      </td>
    </tr>
  )
}
