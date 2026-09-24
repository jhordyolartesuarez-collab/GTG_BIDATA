import { useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { useFocusTrap } from '../../hooks/useFocusTrap'

/** Reprocesamiento manual de una respuesta ya guardada (fase 2B.1). Nunca
 * abre Copilot, nunca envía nada: solo aplica el normalizador/parser
 * corregidos sobre `respuesta_cruda_copilot` que ya existe. Vista previa
 * primero, confirmación explícita antes de aplicar. */
export function ReprocesarModal({
  batchId, codigoIngresado, onClose,
}: {
  batchId: string
  codigoIngresado: string
  onClose: () => void
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  useFocusTrap(containerRef, onClose)
  const queryClient = useQueryClient()
  const confirm = useConfirm()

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
                className="btn-primary"
                aria-busy={confirmar.isPending}
                disabled={confirmar.isPending}
                onClick={async () => {
                  if (
                    await confirm('¿Aplicar este resultado reprocesado? Esto SÍ modifica el item guardado.', {
                      tono: 'danger',
                    })
                  ) {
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
