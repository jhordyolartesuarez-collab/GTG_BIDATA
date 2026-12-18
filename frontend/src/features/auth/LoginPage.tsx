import { useEffect, useState } from 'react'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from './AuthContext'
import { ApiClientError } from '../../api/client'
import * as devicesApi from '../../api/devices'
import { estadoConfirmacion } from '../../api/miCelular'
import { Logo } from '../../components/brand/Logo'

// Validación de cliente: solo retroalimentación temprana (campos vacíos). La
// autoridad real (usuario/contraseña correctos, bloqueo) sigue siendo el
// backend -- nunca se duplica esa regla aquí (sección 20 del encargo).
const schema = z.object({
  username: z.string().min(1, 'Ingresa tu usuario.'),
  password: z.string().min(1, 'Ingresa tu contraseña.'),
})
type FormValues = z.infer<typeof schema>

export function LoginPage() {
  useDocumentTitle('Iniciar sesión')
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation() as { state?: { from?: string } }
  const [showPassword, setShowPassword] = useState(false)
  const [serverError, setServerError] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) })

  // Estado del flujo de dispositivo: credenciales correctas pero dispositivo
  // sin autorizar. Las credenciales se conservan SOLO en memoria de este
  // componente, para poder canjear el código sin volver a escribirlas; nunca
  // se guardan en sessionStorage, localStorage ni en la URL.
  const [dispositivoPendiente, setDispositivoPendiente] = useState<string | null>(null)
  const [credenciales, setCredenciales] = useState<{ username: string; password: string } | null>(null)
  // «Es mi celular»: la contraseña ya es correcta; falta decir que sí en el celular de esa persona.
  const [numeroCelular, setNumeroCelular] = useState<string | null>(null)
  const [mostrarRecuperacion, setMostrarRecuperacion] = useState(false)
  const [codigo, setCodigo] = useState('')
  const [nombreDispositivo, setNombreDispositivo] = useState('')
  const [recuperacionError, setRecuperacionError] = useState<string | null>(null)

  // Apenas se confirma en el celular, entra solo.
  useEffect(() => {
    if (!numeroCelular || !credenciales) return
    const reloj = setInterval(() => {
      void estadoConfirmacion().then(async ({ estado }) => {
        if (estado === 'PENDIENTE' || estado === null) return
        clearInterval(reloj)
        setNumeroCelular(null)
        if (estado === 'RECHAZADA') setServerError('Desde tu celular se respondió «No fui yo»: no se dejó entrar a este dispositivo.')
        else await login(credenciales.username, credenciales.password)
      }).catch(() => undefined) // sin conexión un momento: se vuelve a preguntar; siempre queda «Ingresar»
    }, 3000)
    return () => clearInterval(reloj)
  }, [numeroCelular, credenciales, login])

  if (user) {
    return <Navigate to={location.state?.from ?? '/'} replace />
  }

  const onSubmit = async (values: FormValues) => {
    setServerError(null)
    setNumeroCelular(null)
    try {
      await login(values.username, values.password)
      navigate(location.state?.from ?? '/', { replace: true })
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.codigo === 'DISPOSITIVO_NO_AUTORIZADO') {
          // La contraseña era correcta: no se invita a corregirla. El aviso se
          // muestra aparte del error de credenciales, con el camino a seguir.
          setDispositivoPendiente(err.message)
          setCredenciales({ username: values.username, password: values.password })
        } else if (err.codigo === 'CONFIRMA_EN_TU_CELULAR' && /número (\d\d)/.test(err.message)) {
          setCredenciales({ username: values.username, password: values.password })
          setNumeroCelular(/número (\d\d)/.exec(err.message)![1])
        } else if (err.codigo === 'CUENTA_BLOQUEADA') {
          setServerError(err.message)
        } else if (err.codigo === 'CREDENCIALES_INVALIDAS') {
          setServerError('Usuario o contraseña incorrectos.')
        } else {
          setServerError(err.message)
        }
      } else {
        setServerError('No se pudo conectar con el backend. Verifica que esté en ejecución.')
      }
    }
  }

  const registrarPrincipal = async () => {
    if (!credenciales) return
    setRecuperacionError(null)
    try {
      await devicesApi.registrarPrincipal({
        username: credenciales.username,
        password: credenciales.password,
        codigo,
        nombre: nombreDispositivo || undefined,
      })
      // El backend ya dejó la sesión abierta: se recarga para que el contexto
      // de autenticación la recoja.
      window.location.assign('/')
    } catch (err) {
      setRecuperacionError(
        err instanceof ApiClientError ? err.message : 'No se pudo registrar el dispositivo.',
      )
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="glass-surface page-enter w-full max-w-sm rounded-xl p-6 sm:p-8">
        <Logo size={40} className="mx-auto" />
        <h1 className="mt-3 text-center text-2xl font-semibold tracking-tight text-[var(--color-text)]">
          GTG.BIDATA
        </h1>
        <p className="font-editorial mt-2 text-center text-sm font-medium italic text-[var(--color-info)]">
          Cogito, ergo sum
        </p>
        <p className="mt-1 text-center text-sm text-[var(--color-text-muted)]">
          Datos que se comprenden antes de transformarse.
        </p>
        <p className="mt-1 text-center text-xs text-[var(--color-text-muted)]">GTG — Glory To God</p>
        <p className="mt-3 text-sm text-[var(--color-text-muted)]">Inicia sesión como administrador.</p>

        <form className="mt-6 space-y-4" onSubmit={handleSubmit(onSubmit)} noValidate>
          <div>
            <label htmlFor="username" className="block text-sm font-medium">
              Usuario
            </label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              className="input-field mt-1 w-full text-base"
              aria-invalid={!!errors.username}
              aria-describedby={errors.username ? 'username-error' : undefined}
              {...register('username')}
            />
            {errors.username && (
              <p id="username-error" role="alert" className="mt-1 text-sm text-[var(--color-danger)]">
                {errors.username.message}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-medium">
              Contraseña
            </label>
            <div className="relative mt-1">
              <input
                id="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2.5 pr-20 text-base"
                aria-invalid={!!errors.password}
                aria-describedby={errors.password ? 'password-error' : undefined}
                {...register('password')}
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-[var(--color-text-muted)]"
                aria-pressed={showPassword}
              >
                {showPassword ? 'Ocultar' : 'Mostrar'}
              </button>
            </div>
            {errors.password && (
              <p id="password-error" role="alert" className="mt-1 text-sm text-[var(--color-danger)]">
                {errors.password.message}
              </p>
            )}
          </div>

          {serverError && (
            <p
              role="alert"
              className="rounded-md bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]"
            >
              {serverError}
            </p>
          )}

          {numeroCelular && (
            <div role="status" className="rounded-md bg-[var(--color-info-bg)] p-3 text-center text-sm text-[var(--color-info)]">
              <p className="font-semibold">📱 Confirma en tu celular que eres tú</p>
              <p className="my-2 text-4xl font-bold tracking-widest">{numeroCelular}</p>
              <p>Abre GTG.BIDATA en tu celular y escribe este número. Aquí entrarás solo.</p>
              <p className="mt-2 text-xs">¿Ya no tienes ese celular? Pide a JOLARTE que lo quite en Dispositivos.</p>
            </div>
          )}

          {dispositivoPendiente && (
            <div className="rounded-md bg-[var(--color-warning-bg)] p-3 text-sm text-[var(--color-warning)]">
              <p role="alert" className="font-semibold">
                Dispositivo pendiente de autorización
              </p>
              <p className="mt-1">
                {dispositivoPendiente} Tu usuario y contraseña son correctos: pide a JOLARTE que apruebe
                este dispositivo desde su celular principal y vuelve a iniciar sesión.
              </p>
              <button
                type="button"
                onClick={() => setMostrarRecuperacion((v) => !v)}
                className="mt-2 min-h-11 underline"
              >
                Registrar este dispositivo como principal
              </button>

              {mostrarRecuperacion && (
                <div className="mt-2 space-y-2 border-t border-[var(--color-warning)] pt-2">
                  <p className="text-xs">
                    Requiere un código generado en el equipo local con{' '}
                    <code>scripts/recuperar_dispositivo_principal.py</code>. Sustituye al celular
                    principal anterior.
                  </p>
                  <label className="block">
                    <span className="text-xs font-medium">Código de recuperación</span>
                    <input
                      value={codigo}
                      onChange={(e) => setCodigo(e.target.value)}
                      autoComplete="off"
                      placeholder="XXXXXX-XXXXXX-XXXXXX"
                      className="input-field mt-1 w-full text-base"
                    />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium">Nombre para este dispositivo (opcional)</span>
                    <input
                      value={nombreDispositivo}
                      onChange={(e) => setNombreDispositivo(e.target.value)}
                      placeholder="Celular de JOLARTE"
                      className="input-field mt-1 w-full text-base"
                    />
                  </label>
                  {recuperacionError && (
                    <p role="alert" className="text-sm text-[var(--color-danger)]">
                      {recuperacionError}
                    </p>
                  )}
                  <button
                    type="button"
                    disabled={!codigo.trim()}
                    onClick={() => void registrarPrincipal()}
                    className="btn-primary w-full"
                  >
                    Registrar como dispositivo principal
                  </button>
                </div>
              )}
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            aria-busy={isSubmitting}
            className="btn-primary w-full"
          >
            {isSubmitting ? 'Ingresando…' : 'Ingresar'}
          </button>
        </form>
      </div>
    </div>
  )
}
