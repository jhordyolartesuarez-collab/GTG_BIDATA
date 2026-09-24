import { Link } from 'react-router-dom'
import { Logo } from '../components/brand/Logo'
import { useDocumentTitle } from '../hooks/useDocumentTitle'

export function NotFoundPage() {
  useDocumentTitle('Página no encontrada')
  return (
    <div className="cartesian-grid-bg flex min-h-[60vh] flex-col items-center justify-center gap-3 rounded-xl text-center">
      <Logo size={40} className="opacity-70" />
      <h1 className="text-2xl font-semibold">Página no encontrada</h1>
      <p className="text-[var(--color-text-muted)]">La ruta solicitada no existe.</p>
      <Link to="/" className="text-[var(--color-info)] underline">
        Volver al dashboard
      </Link>
    </div>
  )
}
