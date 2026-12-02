import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/misAvisos'
import type { Cuanto } from '../../api/misAvisos'
import { useAjustesChat } from '../../hooks/useAjustesChat'
import { describeApiError } from '../feedback/StateViews'
import { hastaCuando } from '../../utils/silencio'

/** Silenciar un chat (2026-12-02): solo calla los avisos del celular; los mensajes y la campana siguen igual. */
export function SilenciarChat({ chat }: { chat: string }) {
  const qc = useQueryClient()
  const { data } = useAjustesChat(chat)
  const cambiar = useMutation({
    mutationFn: (cuanto: Cuanto | null) => api.silenciar(chat, cuanto),
    onSuccess: (r) => {
      qc.setQueryData(['mis-avisos', 'chat', chat], r)
      void qc.invalidateQueries({ queryKey: ['mis-avisos', 'todo'] })
    },
  })
  if (!data) return null // el servidor todavía no tiene esta parte, o no hay conexión
  const hasta = data.silenciado_hasta
  return (
    <span className="flex flex-col items-end">
      <select
        aria-label="Avisos de este chat" className="input-field w-auto max-w-56 text-sm" disabled={cambiar.isPending}
        value={hasta ? 'ACTUAL' : ''}
        onChange={(e) => cambiar.mutate((e.target.value || null) as Cuanto | null)}
      >
        <option value="">🔔 Avisarme</option>
        {hasta && <option value="ACTUAL">🔕 {hastaCuando(hasta)}</option>}
        <option value="8H">Silenciar 8 horas</option>
        <option value="1SEM">Silenciar 1 semana</option>
        <option value="SIEMPRE">Silenciar siempre</option>
      </select>
      {cambiar.error && <span role="alert" className="text-xs text-[var(--color-danger)]">{describeApiError(cambiar.error)}</span>}
    </span>
  )
}
