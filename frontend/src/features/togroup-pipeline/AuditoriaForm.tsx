import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner } from '../../components/feedback/StateViews'
import type { TogroupBatchItem } from '../../types/api'
import { TONOS } from './togroupPipelineShared'

// Mismo marcador que `AUTO_FOTOS_MARCADOR` en copilot_bridge_service.py.
const AUTO_FOTOS = '[AUTO-FOTOS]'

/** Formulario de respuesta a UNA auditoría pendiente -- fila propia, ancho
 * completo (una pregunta/respuesta no entra bien en una celda angosta). */
export function AuditoriaForm({ batchId, item }: { batchId: string; item: TogroupBatchItem }) {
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
                <strong>P:</strong> {a.pregunta} <strong>R:</strong>{' '}
                {a.respuesta?.startsWith(AUTO_FOTOS) && (
                  <span className={`mr-1 rounded-full border px-2 py-0.5 ${TONOS.info}`}>
                    Respondida automáticamente (fotos)
                  </span>
                )}
                {a.respuesta}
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
            className="btn-primary"
            aria-busy={responder.isPending}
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
