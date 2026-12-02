import { Link } from 'react-router-dom'
import { useChats } from '../../hooks/useAjustesChat'

/** Los chats con algo sin leer, menos los silenciados. Sin respuesta (servidor sin actualizar) no se muestra. */
export function BotonChats({ enabled }: { enabled: boolean }) {
  const { data } = useChats(enabled)
  if (!data) return null
  const n = data.chats.filter((c) => c.sin_leer > 0 && !c.silenciado_hasta).length
  return (
    <Link to="/chats" className="relative rounded-md p-1.5 text-xl sm:p-2" aria-label={n ? `Chats, ${n} sin leer` : 'Chats'}>
      <span aria-hidden="true">💬</span>
      {n > 0 && (
        <span aria-hidden="true" className="absolute right-0 top-0 flex h-5 min-w-5 items-center justify-center rounded-full bg-[var(--color-danger)] px-1 text-xs font-semibold text-white">
          {n > 99 ? '99+' : n}
        </span>
      )}
    </Link>
  )
}
