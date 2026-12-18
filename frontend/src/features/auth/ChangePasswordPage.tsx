import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { changePassword } from '../../api/auth'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ThemeCard } from '../settings/StatusPage'
import { MiCelularCuenta } from '../mi-celular/MiCelular'
import { useAuth } from './AuthContext'
import { rutaBasePorRol } from './rutas'

const MIN_LARGO = 8 // mismo mínimo que `ChangePasswordRequest.new_password` en el backend

export function ChangePasswordPage() {
  useDocumentTitle('Cambiar contraseña')
  const { user, logout, refrescarUsuario } = useAuth()
  const navigate = useNavigate()
  // Contraseña temporal (Fase 3): esta es la única pantalla alcanzable, sin menú.
  const temporal = Boolean(user?.debe_cambiar_password)
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [errorLocal, setErrorLocal] = useState<string | null>(null)

  const cambiar = useMutation({
    meta: { visto: true },
    mutationFn: () => changePassword(actual, nueva),
    onSuccess: async () => {
      setActual(''); setNueva(''); setRepetida('')
      if (temporal) {
        await refrescarUsuario?.()
        navigate(rutaBasePorRol(user?.role), { replace: true })
      }
    },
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
    // Con contraseña temporal no hay menú (ProtectedRoute): este contenedor pone
    // el margen lateral y el ancho angosto que normalmente da el <main> del menú.
    <section className={temporal ? 'mx-auto w-full max-w-md px-4 py-8' : 'page-shell max-w-md'}>
      <h1 className="page-title">Cambiar contraseña</h1>
      {temporal && (
        <p role="note" className="card-surface mb-3 border-l-4 border-[var(--color-warning)] text-sm">
          Hola <strong>{user?.username}</strong>: entraste con una contraseña <strong>temporal</strong>. Elige una
          contraseña tuya para empezar a usar el sistema. En «Contraseña actual» escribe la temporal que te dieron.
        </p>
      )}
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
        {temporal && (
          <button type="button" className="btn-secondary" onClick={() => void logout()}>
            Cerrar sesión
          </button>
        )}
      </form>
      {!temporal && (
        <div className="mt-4 space-y-4">
          {user && <MiCelularCuenta username={user.username} />}
          <ThemeCard />
        </div>
      )}
    </section>
  )
}
