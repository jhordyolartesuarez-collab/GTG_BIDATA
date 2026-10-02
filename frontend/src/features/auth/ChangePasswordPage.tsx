import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { changePassword } from '../../api/auth'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ThemeCard } from '../settings/StatusPage'

const MIN_LARGO = 8 // mismo mínimo que `ChangePasswordRequest.new_password` en el backend

export function ChangePasswordPage() {
  useDocumentTitle('Cambiar contraseña')
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [errorLocal, setErrorLocal] = useState<string | null>(null)

  const cambiar = useMutation({
    mutationFn: () => changePassword(actual, nueva),
    onSuccess: () => { setActual(''); setNueva(''); setRepetida('') },
  })

  const enviar = (e: FormEvent) => {
    e.preventDefault()
    cambiar.reset()
    if (nueva.length < MIN_LARGO) return setErrorLocal(`La contraseña nueva necesita al menos ${MIN_LARGO} caracteres.`)
    if (nueva !== repetida) return setErrorLocal('La contraseña nueva y su repetición no coinciden.')
    if (nueva === actual) return setErrorLocal('La contraseña nueva debe ser distinta de la actual.')
    setErrorLocal(null)
    cambiar.mutate()
  }

  const error = errorLocal ?? (cambiar.error instanceof Error ? cambiar.error.message : null)

  return (
    <section className="page-shell max-w-md">
      <h1 className="page-title">Cambiar contraseña</h1>
      <form onSubmit={enviar} className="card-surface flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-sm">
          Contraseña actual
          <input type="password" autoComplete="current-password" className="input-field" value={actual}
            onChange={(e) => setActual(e.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Contraseña nueva (mínimo {MIN_LARGO} caracteres)
          <input type="password" autoComplete="new-password" className="input-field" value={nueva}
            onChange={(e) => setNueva(e.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Repite la contraseña nueva
          <input type="password" autoComplete="new-password" className="input-field" value={repetida}
            onChange={(e) => setRepetida(e.target.value)} required />
        </label>
        {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
        {cambiar.isSuccess && <p role="status" className="text-sm text-[var(--color-success)]">✓ Contraseña cambiada.</p>}
        <button type="submit" className="btn-primary" disabled={cambiar.isPending}>
          {cambiar.isPending ? 'Guardando…' : 'Cambiar contraseña'}
        </button>
      </form>
      <div className="mt-4">
        <ThemeCard />
      </div>
    </section>
  )
}
