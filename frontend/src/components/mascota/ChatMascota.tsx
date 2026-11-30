import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiClientError } from '../../api/client'
import type { ContenidoGemini } from '../../api/mascota'
import { describeApiError } from '../feedback/StateViews'
import { pensarConIa } from './cerebro'
import { responder, type AccionMascota, type Respuesta } from './comandos'
import { Microfono } from './Microfono'
import { deshacerEscritos, type Escrito } from './pantalla'
import { RespuestaMascota } from './RespuestaMascota'

/** Chat del bot de texto ("Escríbeme", docs/MASCOTA.md). Panel NO modal, para que la mascota
 * siga a la vista mientras guía. Primero Gemini (`cerebro.ts`), si el servidor lo tiene encendido; las reglas
 * (`comandos.ts`) responden solo si está apagado, sin cuota o caído. La conversación y el borrador viven en sessionStorage
 * para que una recarga no los pierda. Fase 7A: cada paso de Gemini se ve en vivo y queda en «Lo que hice»; lo que
 * escribió en campos se puede deshacer mientras sigas en esa pantalla (tras recargar ya no: los campos son otros). */

interface Mensaje {
  de: 'tu' | 'bot'
  texto: string
  botones?: Respuesta['botones']
  pasos?: string[]
  /** Clave de `deshacibles`: lo que escribió en campos en esta respuesta. */
  deshacer?: number
}

function Pasos({ pasos }: { pasos: string[] }) {
  return <ol className="mt-1 list-decimal pl-5 text-xs">{pasos.map((p, i) => <li key={i}>{p}</li>)}</ol>
}

const CLAVE = 'gtg_mascota_chat'

function leerGuardado(): { mensajes: Mensaje[]; borrador: string; conversa: ContenidoGemini[] } {
  try {
    const v = JSON.parse(sessionStorage.getItem(CLAVE) ?? '')
    if (v && Array.isArray(v.mensajes)) {
      return { mensajes: v.mensajes, borrador: v.borrador ?? '', conversa: Array.isArray(v.conversa) ? v.conversa : [] }
    }
  } catch {
    // vacío o ilegible: conversación nueva
  }
  return { mensajes: [], borrador: '', conversa: [] }
}

export function ChatMascota({ rol, onCerrar, onAcciones }: {
  rol: string | undefined
  onCerrar: () => void
  /** Lo que el bot entendió que hay que hacer en la pantalla: la mascota lo ejecuta en orden. */
  onAcciones: (acciones: AccionMascota[]) => void
}) {
  const [guardado] = useState(leerGuardado)
  const [mensajes, setMensajes] = useState<Mensaje[]>(guardado.mensajes)
  const [borrador, setBorrador] = useState(guardado.borrador)
  const [conversa, setConversa] = useState<ContenidoGemini[]>(guardado.conversa)
  const [ocupado, setOcupado] = useState(false)
  const [pasos, setPasos] = useState<string[]>([])
  const [deshacibles, setDeshacibles] = useState<Map<number, Escrito[]>>(() => new Map())
  const [error, setError] = useState<string | null>(null)
  const fin = useRef<HTMLDivElement>(null)
  const iaApagada = useRef(false)

  useEffect(() => {
    try {
      sessionStorage.setItem(CLAVE, JSON.stringify({ mensajes, borrador, conversa }))
    } catch {
      // sin almacenamiento: dura hasta recargar
    }
  }, [mensajes, borrador, conversa])
  useEffect(() => {
    fin.current?.scrollIntoView({ block: 'end' })
  }, [mensajes, ocupado, pasos])

  function deshacer(id: number) {
    const escritos = deshacibles.get(id)
    if (!escritos) return
    setDeshacibles((d) => { const n = new Map(d); n.delete(id); return n })
    setMensajes((m) => [...m, { de: 'bot', texto: deshacerEscritos(escritos) }])
  }

  // Fase 7E: lo dictado se suma a lo que ya estaba escrito (nunca lo reemplaza) y al terminar la frase se envía.
  const antesDeDictar = useRef<string | null>(null)
  const conLoDictado = (dicho: string) => [antesDeDictar.current ?? borrador, dicho].map((t) => t.trim()).filter(Boolean).join(' ')

  async function enviar(e: FormEvent) {
    e.preventDefault()
    await enviarTexto(borrador)
  }

  async function enviarTexto(entrada: string) {
    const texto = entrada.trim()
    if (!texto || ocupado) return
    setError(null)
    setMensajes((m) => [...m, { de: 'tu', texto }])
    setBorrador('')
    setOcupado(true)
    const hechos: string[] = []
    setPasos([])
    try {
      let r: Respuesta | null = null
      let aviso = ''
      let deshacerId: number | undefined
      if (!iaApagada.current) {
        try {
          const ia = await pensarConIa(conversa, texto, rol, onAcciones, (p) => { hechos.push(p); setPasos([...hechos]) })
          setConversa(ia.conversa)
          r = ia.respuesta
          if (ia.escritos.length) {
            const id = Date.now()
            deshacerId = id
            setDeshacibles((d) => new Map(d).set(id, ia.escritos))
          }
        } catch (err) {
          // Sin IA configurada: reglas, y no se vuelve a preguntar. Sin cuota o caída: se dice y responden las reglas.
          if (err instanceof ApiClientError && err.codigo === 'MASCOTA_IA_APAGADA') iaApagada.current = true
          else aviso = `${describeApiError(err)}\n`
        }
      }
      if (!r) {
        r = await responder(texto, rol)
        r = { ...r, texto: aviso + r.texto }
      }
      setMensajes((m) => [...m, { de: 'bot', texto: r.texto, botones: r.botones, pasos: hechos.length ? hechos : undefined, deshacer: deshacerId }])
      if (r.acciones?.length) onAcciones(r.acciones)
    } catch (err) {
      setError(describeApiError(err))
      setBorrador((b) => b || texto) // lo escrito nunca se pierde
    } finally {
      setOcupado(false)
    }
  }

  return (
    <section className="mascota-chat" role="dialog" aria-label="Escríbeme">
      <header className="mascota-chat-cabecera">
        <strong>Escríbeme</strong>
        <span className="text-xs text-[var(--color-text-muted)]">Consulto, te llevo y dejo todo listo; guardar es tuyo</span>
        <button type="button" className="ml-auto text-xl" aria-label="Cerrar el chat" onClick={onCerrar}>
          ×
        </button>
      </header>
      <div className="mascota-chat-mensajes" aria-live="polite">
        {mensajes.length === 0 && (
          <p className="text-sm text-[var(--color-text-muted)]">
            Pídeme lo que necesites: «llévame a control packing», «qué le falta a TWLC1256-SP-55», «caso 45»… Escribe
            «ayuda» para ver todo lo que sé hacer.
          </p>
        )}
        {mensajes.map((m, i) => (
          <div key={i} className={`mascota-chat-msj ${m.de}`}>
            {m.de === 'bot' ? <RespuestaMascota texto={m.texto} /> : <p className="whitespace-pre-wrap">{m.texto}</p>}
            {m.pasos && (
              <details className="mt-1 text-xs text-[var(--color-text-muted)]">
                <summary className="cursor-pointer">Lo que hice ({m.pasos.length} {m.pasos.length === 1 ? 'paso' : 'pasos'})</summary>
                <Pasos pasos={m.pasos} />
              </details>
            )}
            {((m.botones?.length ?? 0) > 0 || (m.deshacer !== undefined && deshacibles.has(m.deshacer))) && (
              <div className="mt-2 flex flex-wrap gap-2">
                {m.botones?.map((b) => (
                  <button key={b.ruta} type="button" className="btn-secondary" onClick={() => onAcciones([{ tipo: 'navegar', ruta: b.ruta }])}>
                    {b.etiqueta}
                  </button>
                ))}
                {m.deshacer !== undefined && deshacibles.has(m.deshacer) && (
                  <button type="button" className="btn-secondary" disabled={ocupado} onClick={() => deshacer(m.deshacer!)}>
                    Deshacer lo que escribí
                  </button>
                )}
              </div>
            )}
          </div>
        ))}
        {ocupado && (
          <div className="mascota-chat-msj bot text-[var(--color-text-muted)]">
            <p>Pensando…</p>
            {pasos.length > 0 && <Pasos pasos={pasos} />}
          </div>
        )}
        <div ref={fin} />
      </div>
      {error && <p role="alert" className="px-4 text-sm text-[var(--color-danger)]">{error}</p>}
      <form className="mascota-chat-entrada" onSubmit={enviar}>
        <label htmlFor="mascota-mensaje" className="sr-only">
          Mensaje para la mascota
        </label>
        <textarea
          id="mascota-mensaje"
          className="input-field min-h-[3rem] flex-1 resize-y"
          value={borrador}
          maxLength={500}
          autoFocus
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
          <button type="submit" className="btn-primary" disabled={!borrador.trim() || ocupado}>
            Enviar
          </button>
          <Microfono
            disabled={ocupado}
            onParcial={(t) => { antesDeDictar.current ??= borrador; setBorrador(conLoDictado(t)) }}
            onFinal={(t) => { const texto = conLoDictado(t); antesDeDictar.current = null; setBorrador(texto); void enviarTexto(texto) }}
            onError={(m) => { antesDeDictar.current = null; setError(m) }}
          />
          <button type="button" className="btn-secondary" onClick={() => { setMensajes([]); setConversa([]); setError(null) }} disabled={ocupado}>
            Nueva
          </button>
        </div>
      </form>
    </section>
  )
}
