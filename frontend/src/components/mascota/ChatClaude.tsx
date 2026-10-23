import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useLocation, useNavigate } from 'react-router-dom'
import * as claudeApi from '../../api/mascotaClaude'
import * as productsApi from '../../api/products'
import { ApiClientError } from '../../api/client'
import { describeApiError } from '../feedback/StateViews'
import { getSearchWorkspace, saveLocalChanges } from '../../features/search/searchWorkspace'
import { buildInitialForm } from '../../utils/productForm'
import { buildProductEditUrl } from '../../utils/productRoutes'
import type { AccionClaude, PropuestaClaude } from '../../api/mascotaClaude'
import { capturarPantalla } from './pantalla'

/** Chat del modo Claude (fase 3A, docs/MASCOTA.md). Panel NO modal, para que la
 * mascota siga a la vista trabajando con su laptop. La sesión (30 min, tras pedir
 * la contraseña) vive solo en memoria; la conversación y el borrador en
 * sessionStorage de la pestaña, para que una recarga no los pierda. */

interface Mensaje {
  de: 'tu' | 'claude' | 'aviso'
  texto: string
  propuestas?: PropuestaClaude[]
}

const CLAVE = 'gtg_mascota_claude_chat'

function leerGuardado(): { conversacion: string | null; mensajes: Mensaje[]; borrador: string } {
  try {
    const v = JSON.parse(sessionStorage.getItem(CLAVE) ?? '')
    if (v && Array.isArray(v.mensajes)) return { conversacion: v.conversacion ?? null, mensajes: v.mensajes, borrador: v.borrador ?? '' }
  } catch {
    // vacío o ilegible: conversación nueva
  }
  return { conversacion: null, mensajes: [], borrador: '' }
}

/** La propuesta se carga en el MISMO borrador del editor, encima de lo que ya hubiera
 * sin guardar de ese producto (nunca lo pisa). Guardar sigue siendo el editor. */
async function abrirEnEditor(p: PropuestaClaude): Promise<string> {
  const { producto } = await productsApi.buscarPorModelo(p.modelo)
  if (!producto) throw new Error(`No encontré ${p.modelo} en el catálogo.`)
  const modelo = String(producto.modelo)
  const base = getSearchWorkspace().cambiosLocales[modelo] ?? buildInitialForm(producto)
  const form = { ...base }
  for (const c of p.cambios) form[c.campo] = c.despues
  saveLocalChanges(modelo, form, `Propuesta de Claude ${p.id}`)
  return modelo
}

export function ChatClaude({ onCerrar, onTrabajando, onAcciones }: {
  onCerrar: () => void
  onTrabajando: (paso: string | null) => void
  /** Lo que Claude decidió hacer en la pantalla: la mascota lo ejecuta en orden. */
  onAcciones: (acciones: AccionClaude[]) => void
}) {
  const navigate = useNavigate()
  const location = useLocation()
  const [guardado] = useState(leerGuardado)
  const [sesion, setSesion] = useState<string | null>(null)
  const [password, setPassword] = useState('')
  const [conversacion, setConversacion] = useState<string | null>(guardado.conversacion)
  const [mensajes, setMensajes] = useState<Mensaje[]>(guardado.mensajes)
  const [borrador, setBorrador] = useState(guardado.borrador)
  const [paso, setPaso] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [abiertas, setAbiertas] = useState<string[]>([])
  const fin = useRef<HTMLDivElement>(null)

  const estado = useQuery({ queryKey: ['mascota', 'claude', 'estado'], queryFn: ({ signal }) => claudeApi.estado(signal) })

  useEffect(() => {
    try {
      sessionStorage.setItem(CLAVE, JSON.stringify({ conversacion, mensajes, borrador }))
    } catch {
      // sin almacenamiento: dura hasta recargar
    }
  }, [conversacion, mensajes, borrador])
  useEffect(() => {
    fin.current?.scrollIntoView({ block: 'end' })
  }, [mensajes, paso])
  // Si el panel se cierra a mitad de un turno, la mascota guarda la laptop.
  useEffect(() => () => onTrabajando(null), [onTrabajando])

  async function entrar(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      const r = await claudeApi.abrirSesion(password)
      setSesion(r.sesion)
    } catch (err) {
      setError(describeApiError(err))
    } finally {
      setPassword('')
    }
  }

  async function enviar(e: FormEvent) {
    e.preventDefault()
    const texto = borrador.trim()
    if (!texto || !sesion || paso) return
    setError(null)
    setMensajes((m) => [...m, { de: 'tu', texto }])
    setBorrador('')
    setPaso('Pensando…')
    onTrabajando('Pensando…')
    let acciones: AccionClaude[] = []
    try {
      const pantalla = capturarPantalla(`${location.pathname}${location.search}`)
      const r = await claudeApi.turno({ sesion, conversacion, mensaje: texto, pantalla }, (p) => {
        setPaso(p)
        onTrabajando(p)
      })
      setConversacion(r.conversacion)
      setMensajes((m) => [...m, { de: 'claude', texto: r.respuesta, propuestas: r.propuestas }])
      acciones = r.acciones ?? []
    } catch (err) {
      if (err instanceof ApiClientError && err.codigo === claudeApi.CODIGO_SESION) setSesion(null)
      setError(describeApiError(err))
      setBorrador((b) => b || texto) // lo escrito nunca se pierde
    } finally {
      setPaso(null)
      onTrabajando(null)
      // Después de guardar la laptop: la mascota navega y señala lo que Claude decidió, en orden.
      if (acciones.length) onAcciones(acciones)
    }
  }

  async function revisar(p: PropuestaClaude) {
    setError(null)
    try {
      const modelo = await abrirEnEditor(p)
      setAbiertas((a) => [...a, p.id])
      navigate(buildProductEditUrl(modelo))
    } catch (err) {
      setError(describeApiError(err))
    }
  }

  function nueva() {
    setConversacion(null)
    setMensajes([])
    setAbiertas([])
    setError(null)
  }

  const motivo = estado.data && !estado.data.disponible ? estado.data.motivo : null

  return (
    <section className="mascota-chat" role="dialog" aria-label="Modo Claude">
      <header className="mascota-chat-cabecera">
        <strong>Modo Claude</strong>
        <span className="text-xs text-[var(--color-text-muted)]">Lee y propone; guardar es tuyo</span>
        <button type="button" className="ml-auto text-xl" aria-label="Cerrar el modo Claude" onClick={onCerrar}>
          ×
        </button>
      </header>

      {estado.isLoading && <p className="p-4 text-sm">Revisando si el modo Claude está disponible…</p>}
      {estado.isError && <p className="p-4 text-sm text-[var(--color-danger)]">{describeApiError(estado.error)}</p>}
      {motivo && <p className="p-4 text-sm">{motivo}</p>}

      {estado.data?.disponible && !sesion && (
        <form className="space-y-3 p-4" onSubmit={entrar}>
          <label htmlFor="mascota-claude-password" className="block text-sm">
            Para abrir el modo Claude, vuelve a escribir tu contraseña. La sesión dura 30 minutos.
          </label>
          <input
            id="mascota-claude-password"
            type="password"
            autoComplete="current-password"
            className="input-field w-full"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoFocus
          />
          <button type="submit" className="btn-primary" disabled={!password}>
            Abrir
          </button>
          {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
        </form>
      )}

      {estado.data?.disponible && sesion && (
        <>
          <div className="mascota-chat-mensajes" aria-live="polite">
            {mensajes.length === 0 && (
              <p className="text-sm text-[var(--color-text-muted)]">
                Pídeme lo que necesites: «¿qué le falta a TWLC1256-SP-55?», «propón el peso de los que no lo tienen en la
                familia X»… Yo busco y te propongo; tú revisas y guardas en el editor.
              </p>
            )}
            {mensajes.map((m, i) => (
              <div key={i} className={`mascota-chat-msj ${m.de}`}>
                <p className="whitespace-pre-wrap">{m.texto}</p>
                {m.propuestas?.map((p) => (
                  <div key={p.id} className="card-surface mt-2 space-y-2 text-sm">
                    <p className="font-semibold">
                      Propuesta {p.id} · {p.modelo}
                    </p>
                    {p.motivo && <p className="text-[var(--color-text-muted)]">{p.motivo}</p>}
                    <ul className="space-y-1">
                      {p.cambios.map((c) => (
                        <li key={c.campo}>
                          <span className="font-medium">{c.etiqueta}:</span>{' '}
                          <span className="line-through opacity-70">{c.antes || '(vacío)'}</span> → <span>{c.despues || '(vacío)'}</span>
                        </li>
                      ))}
                    </ul>
                    <button type="button" className="btn-secondary" onClick={() => void revisar(p)}>
                      {abiertas.includes(p.id) ? 'Volver a abrir en el editor' : 'Revisar en el editor'}
                    </button>
                  </div>
                ))}
              </div>
            ))}
            {paso && <p className="mascota-chat-msj claude italic">{paso}</p>}
            <div ref={fin} />
          </div>
          {error && <p role="alert" className="px-4 text-sm text-[var(--color-danger)]">{error}</p>}
          <form className="mascota-chat-entrada" onSubmit={enviar}>
            <label htmlFor="mascota-claude-mensaje" className="sr-only">
              Mensaje para Claude
            </label>
            <textarea
              id="mascota-claude-mensaje"
              className="input-field min-h-[3rem] flex-1 resize-y"
              value={borrador}
              maxLength={8000}
              onChange={(e) => setBorrador(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  e.currentTarget.form?.requestSubmit()
                }
              }}
              placeholder="Escribe y presiona Enter"
            />
            <div className="flex flex-col gap-1">
              <button type="submit" className="btn-primary" disabled={!borrador.trim() || Boolean(paso)}>
                Enviar
              </button>
              <button type="button" className="btn-secondary" onClick={nueva} disabled={Boolean(paso)}>
                Nueva
              </button>
            </div>
          </form>
        </>
      )}
    </section>
  )
}
