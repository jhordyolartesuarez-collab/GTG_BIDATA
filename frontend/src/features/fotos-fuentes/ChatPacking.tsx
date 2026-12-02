// Chat del packing (2026-10-02): el equipo de calidad conversa dentro del
// visor, como un grupo de WhatsApp por packing; un mensaje puede ir sobre el
// modelo que se está viendo y tocar su etiqueta lleva a esa hoja.
//
// Cada mensaje avisa por push al celular del resto del equipo (lo manda el
// servidor); tocar el aviso abre el packing con el chat (`?chat=1`).
//
// ponytail: con la ventana abierta se pide la lista entera cada 3 s y al volver
// a la ventana (tope 500 mensajes por packing en el servidor); pasar a `desde`
// incremental o a SSE si un packing llega a tener cientos de mensajes.
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, Skeleton } from '../../components/feedback/StateViews'
import { PUSH_SOPORTADO, suscribirPush, suscripcionActual } from '../../utils/pushSuscripcion'
import { useAjustesChat } from '../../hooks/useAjustesChat'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import { Avatar } from '../../components/common/Avatar'
import { SilenciarChat } from '../../components/common/SilenciarChat'
import { marcarLeido } from '../../api/misAvisos'
import type { RespuestaGuardada } from '../../utils/avisos'

const SONDEO_MS = 3000

function leer(clave: string): string {
  try {
    return localStorage.getItem(clave) ?? ''
  } catch {
    return ''
  }
}

function guardar(clave: string, valor: string) {
  try {
    if (valor) localStorage.setItem(clave, valor)
    else localStorage.removeItem(clave)
  } catch {
    // Sin almacenamiento: solo se pierde el borrador o la marca de leído.
  }
}

const hora = (iso: string) => {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('es', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function ChatPacking({ prefijo, numero, modeloActual, onIrAModelo }: {
  prefijo: string; numero: number
  /** Modelo de la hoja que se está viendo: el mensaje nuevo va sobre él (se puede quitar). */
  modeloActual: string | null
  onIrAModelo: (modelo: string) => void
}) {
  const { user } = useAuth()
  const qc = useQueryClient()
  const queryKey = ['fotos-fuentes-chat', prefijo, numero]
  const chatId = `packing:${prefijo}-${numero}`
  const claveVisto = `fotos-fuentes:chat-visto:${prefijo}-${numero}`
  const claveBorrador = `fotos-fuentes:chat-borrador:${prefijo}-${numero}`
  // Desde un aviso push (`?chat=1`) la ventana abre con el chat a la vista.
  const [abierto, setAbierto] = useState(() => new URLSearchParams(window.location.search).has('chat'))
  const [avisosActivos, setAvisosActivos] = useState<boolean | null>(null)
  // Lo tipeado sobrevive a cerrar el panel y a recargar la ventana.
  const [texto, setTexto] = useState(() => leer(claveBorrador))
  const [sobreModelo, setSobreModelo] = useState(true)
  const [visto, setVisto] = useState(() => Number(leer(claveVisto)) || 0)
  // Respuesta escrita en el aviso que no salió: vuelve a la caja y, si se envía tal cual, con su mismo número
  // (el servidor no la duplica si en realidad sí le había llegado).
  const [recuperada, setRecuperada] = useState<RespuestaGuardada | null>(null)
  const finRef = useRef<HTMLDivElement>(null)

  const chat = useQuery({
    queryKey, queryFn: () => api.listarChat(prefijo, numero),
    refetchInterval: SONDEO_MS, refetchIntervalInBackground: false,
  })
  const mensajes = chat.data?.mensajes ?? []
  const ultimoId = mensajes.at(-1)?.id ?? 0
  // Lo leído en otro dispositivo también cuenta (lo guarda el servidor; sin él, vale lo de este navegador).
  const leidoServidor = useAjustesChat(chatId).data?.leido_hasta
  // Con el panel abierto todo está leído; al cerrarlo se fija hasta dónde.
  const vistoHasta = abierto ? ultimoId : Math.max(visto, leidoServidor ?? 0)
  const sinLeer = mensajes.filter((m) => m.id > vistoHasta && m.usuario !== user?.username).length

  useEffect(() => { guardar(claveBorrador, texto) }, [claveBorrador, texto])
  useAvisosDelChat(chatId, {
    visible: abierto, ultimoId,
    alRecuperar: (r) => {
      setRecuperada(r)
      setTexto((t) => (t.trim() ? `${t}\n${r.texto}` : r.texto))
    },
    alLeer: (id) => {
      setVisto((v) => Math.max(v, id))
      if (id > (Number(leer(claveVisto)) || 0)) guardar(claveVisto, String(id))
    },
  })
  // Si este navegador ya tiene avisos, se vuelven a registrar a nombre de la
  // sesión: así nunca le llega el aviso de su propio mensaje.
  useEffect(() => {
    suscripcionActual()
      .then(async (sub) => {
        if (sub) await api.registrarPushChat(sub.toJSON())
        setAvisosActivos(Boolean(sub))
      })
      .catch(() => setAvisosActivos(false))
  }, [])
  const activarAvisos = useMutation({
    mutationFn: async () => {
      const { public_key } = await api.obtenerClavePush()
      await api.registrarPushChat(await suscribirPush(public_key))
    },
    onSuccess: () => setAvisosActivos(true),
  })
  useEffect(() => {
    if (abierto && ultimoId > 0) guardar(claveVisto, String(ultimoId))
  }, [abierto, ultimoId, claveVisto])
  useEffect(() => {
    // Mejor esfuerzo: si no sale, se vuelve a intentar con el próximo mensaje o al abrir el chat otra vez.
    if (abierto && leidoServidor !== undefined && ultimoId > leidoServidor) {
      marcarLeido(chatId, ultimoId).then((r) => qc.setQueryData(['mis-avisos', 'chat', chatId], r)).catch(() => undefined)
    }
  }, [abierto, ultimoId, leidoServidor, chatId, qc])
  const alternar = (abrir: boolean) => {
    if (!abrir) setVisto(ultimoId)
    setAbierto(abrir)
  }
  useEffect(() => {
    if (abierto) finRef.current?.scrollIntoView?.({ block: 'end' })
  }, [abierto, ultimoId])

  const enviar = useMutation({
    mutationFn: () => api.enviarChat(prefijo, numero, texto, sobreModelo ? modeloActual ?? undefined : undefined,
      texto === recuperada?.texto ? recuperada.clienteId : undefined),
    onSuccess: () => {
      setTexto('')
      setRecuperada(null)
      void qc.invalidateQueries({ queryKey })
    },
  })
  const puedeEnviar = texto.trim().length > 0 && !enviar.isPending

  return (
    <>
      <button
        type="button" className="btn-secondary relative" aria-label={sinLeer ? `Chat del packing, ${sinLeer} sin leer` : 'Chat del packing'}
        aria-expanded={abierto} onClick={() => alternar(!abierto)}
      >
        💬
        {sinLeer > 0 && (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-[var(--color-danger)] px-1 text-xs text-white" aria-hidden="true">
            {sinLeer}
          </span>
        )}
      </button>
      {abierto && (
        <aside
          role="dialog" aria-label="Chat del packing"
          className="visor-oscuro visor-no-imprimir fixed inset-y-0 right-0 z-40 flex w-full flex-col border-l border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text)] shadow-xl sm:w-96"
        >
          <header className="flex items-center justify-between gap-2 border-b border-[var(--color-border)] p-3">
            <p className="text-sm font-semibold">Chat · Packing {prefijo}-{numero}</p>
            <div className="flex items-center gap-2">
              <SilenciarChat chat={chatId} />
              <button type="button" className="btn-secondary" aria-label="Cerrar chat" onClick={() => alternar(false)}>✕</button>
            </div>
          </header>
          {PUSH_SOPORTADO && avisosActivos === false && (
            <div className="flex flex-col gap-1 border-b border-[var(--color-border)] p-3">
              <button type="button" className="btn-primary" disabled={activarAvisos.isPending} onClick={() => activarAvisos.mutate()}>
                🔔 Activar avisos en este celular
              </button>
              <p className="text-xs text-[var(--color-text-muted)]">Te llega cada mensaje del equipo aunque tengas la app cerrada.</p>
              {activarAvisos.error && <ErrorBanner error={activarAvisos.error} />}
            </div>
          )}
          <div className="flex flex-1 flex-col gap-2 overflow-y-auto p-3" role="log" aria-live="polite">
            {chat.error && <ErrorBanner error={chat.error} />}
            {chat.isLoading && (
              <div role="status" className="flex flex-col gap-2">
                <span className="sr-only">Cargando mensajes…</span>
                <Skeleton className="h-10 w-2/3" />
                <Skeleton className="h-10 w-1/2 self-end" />
              </div>
            )}
            {mensajes.length === 0 && !chat.isLoading && (
              <p className="text-sm text-[var(--color-text-muted)]">Todavía no hay mensajes en este packing.</p>
            )}
            {mensajes.map((m) => {
              const mio = m.usuario === user?.username
              return (
                <div
                  key={m.id}
                  className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${mio ? 'self-end bg-[var(--color-info-bg)]' : 'self-start border border-[var(--color-border)]'}`}
                >
                  <p className="flex items-center gap-2 text-xs text-[var(--color-text-muted)]">
                    {!mio && <Avatar usuario={m.usuario} className="h-6 w-6 text-[10px]" />}
                    <span>{mio ? 'Tú' : m.usuario} · {hora(m.creado_at)}</span>
                  </p>
                  {m.modelo && (
                    <button
                      type="button" className="text-xs font-semibold underline"
                      onClick={() => { onIrAModelo(m.modelo!); if (window.innerWidth < 640) alternar(false) }}
                    >
                      {m.modelo}
                    </button>
                  )}
                  <p className="whitespace-pre-wrap break-words">{m.texto}</p>
                </div>
              )
            })}
            <div ref={finRef} />
          </div>
          <form
            className="flex flex-col gap-2 border-t border-[var(--color-border)] p-3"
            onSubmit={(e) => { e.preventDefault(); if (puedeEnviar) enviar.mutate() }}
          >
            {modeloActual && (
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={sobreModelo} onChange={(e) => setSobreModelo(e.target.checked)} />
                Sobre {modeloActual}
              </label>
            )}
            <div className="flex gap-2">
              <textarea
                aria-label="Mensaje" value={texto} maxLength={1000} rows={2} placeholder="Escribe al equipo…"
                onChange={(e) => setTexto(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (puedeEnviar) enviar.mutate() } }}
                className="input-field min-w-0 flex-1 text-base"
              />
              <button type="submit" className="btn-primary" disabled={!puedeEnviar}>Enviar</button>
            </div>
            {enviar.error && <ErrorBanner error={enviar.error} />}
          </form>
        </aside>
      )}
    </>
  )
}
