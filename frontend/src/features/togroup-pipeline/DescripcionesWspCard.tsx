import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { TarjetaPlegable } from './togroupPipelineShared'
import { mensajeWhatsapp } from './mensajeWhatsapp'

/** Descripciones que Copilot corrigió tras la auditoría, guardadas en el
 * servidor (se ven igual en el celular y en la PC). "Copiar mensaje" solo
 * copia; "Marcar como enviadas" es un paso aparte. Editar el texto también
 * corrige la ficha TOGroup del item. */
export function DescripcionesWspCard() {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['togroup-descripciones'],
    queryFn: ({ signal }) => api.descripciones(signal),
  })
  const refrescar = () => {
    queryClient.invalidateQueries({ queryKey: ['togroup-descripciones'] })
    queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch'] })
  }
  const editar = useMutation({
    mutationFn: ({ id, texto }: { id: number; texto: string }) => api.editarDescripcion(id, texto),
    onSuccess: refrescar,
  })
  const marcar = useMutation({
    mutationFn: (ids: number[]) => api.marcarDescripcionesEnviadas(ids),
    onSuccess: () => {
      setSeleccionados(new Set())
      refrescar()
    },
  })
  const [seleccionados, setSeleccionados] = useState<Set<number>>(new Set())
  const [copiado, setCopiado] = useState(false)
  // Lo tipeado manda, aunque el guardado del blur todavía no haya vuelto.
  const [textos, setTextos] = useState<Record<number, string>>({})
  const solicitudes = (query.data ?? []).map((s) =>
    s.estado === 'PENDIENTE' && textos[s.id] ? { ...s, descripcion_nueva: textos[s.id].trim() } : s,
  )
  const elegidas = solicitudes.filter((s) => seleccionados.has(s.id))

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(mensajeWhatsapp(elegidas))
      setCopiado(true)
      setTimeout(() => setCopiado(false), 2000)
    } catch {
      setCopiado(false)
    }
  }

  if (!query.isLoading && !query.isError && solicitudes.length === 0) return null

  return (
    <TarjetaPlegable
      titulo="Descripciones para WhatsApp"
      aviso={query.isError ? '⚠️ No se pudieron consultar' : solicitudes.length > 0 ? `${solicitudes.length} por enviar o aplicar` : undefined}
    >
      <p className="text-[var(--color-text-muted)]">
        Correcciones de descripción que dejó Copilot tras la auditoría. Seleccioná, copiá el mensaje y
        pegalo en el grupo de importaciones. Pasan a aplicadas solas cuando ZK ya trae la descripción nueva.
      </p>
      {query.isLoading && <LoadingBlock label="Consultando descripciones…" />}
      {query.isError && <ErrorBanner error={query.error} />}
      {(editar.isError || marcar.isError) && <ErrorBanner error={editar.error ?? marcar.error} />}
      {solicitudes.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={seleccionados.size === solicitudes.length}
                onChange={(e) => setSeleccionados(e.target.checked ? new Set(solicitudes.map((s) => s.id)) : new Set())}
              />
              Todas
            </label>
            <button type="button" className="btn-primary" disabled={elegidas.length === 0} onClick={copiar}>
              {copiado ? 'Copiado' : `Copiar mensaje (${elegidas.length})`}
            </button>
            <button
              type="button"
              className="btn-secondary"
              aria-busy={marcar.isPending}
              disabled={!elegidas.some((s) => s.estado === 'PENDIENTE') || marcar.isPending}
              onClick={() => marcar.mutate(elegidas.map((s) => s.id))}
            >
              Marcar como enviadas
            </button>
          </div>
          <ul className="max-h-96 space-y-2 overflow-y-auto">
            {solicitudes.map((s) => (
              <li key={s.id} className="flex gap-2 border-b border-[var(--color-border)] pb-2">
                <input
                  type="checkbox"
                  aria-label={`Seleccionar ${s.modelo ?? s.codigo_ingresado}`}
                  checked={seleccionados.has(s.id)}
                  onChange={(e) =>
                    setSeleccionados((prev) => {
                      const siguiente = new Set(prev)
                      if (e.target.checked) siguiente.add(s.id)
                      else siguiente.delete(s.id)
                      return siguiente
                    })
                  }
                />
                <div className="min-w-0 flex-1 space-y-1">
                  <p>
                    <span className="font-mono">{s.modelo ?? s.codigo_ingresado}</span>
                    {s.sku && <> · SKU {s.sku}</>}
                    {s.estado === 'ENVIADA' && (
                      <span className="text-[var(--color-text-muted)]"> · Enviada{s.enviada_por ? ` por ${s.enviada_por}` : ''}</span>
                    )}
                  </p>
                  <p className="text-xs text-[var(--color-text-muted)] line-through">{s.descripcion_anterior ?? '(sin descripción)'}</p>
                  {s.estado === 'PENDIENTE' ? (
                    <textarea
                      className="input-field w-full text-sm"
                      rows={2}
                      aria-label={`Descripción nueva de ${s.modelo ?? s.codigo_ingresado}`}
                      value={textos[s.id] ?? s.descripcion_nueva}
                      onChange={(e) => setTextos((prev) => ({ ...prev, [s.id]: e.target.value }))}
                      onBlur={(e) => {
                        const texto = e.target.value.trim()
                        const original = query.data?.find((o) => o.id === s.id)?.descripcion_nueva
                        if (texto && texto !== original) editar.mutate({ id: s.id, texto })
                      }}
                    />
                  ) : (
                    <p>{s.descripcion_nueva}</p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </TarjetaPlegable>
  )
}
