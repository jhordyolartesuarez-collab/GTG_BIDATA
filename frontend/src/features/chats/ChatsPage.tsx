// Todos los chats juntos, como en WhatsApp (2026-12-02, docs/CHATS.md): los de los packings y los de las solicitudes
// de repuestos. En el celular ocupa la pantalla; en la computadora, la lista a la izquierda y el chat a la derecha.
import { useDeferredValue, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import * as api from '../../api/misAvisos'
import type { ChatDeLista } from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'
import { AvatarDelChat } from '../../components/chat/AvatarDelChat'
import { IconoChat } from '../../components/chat/IconoChat'
import { colorDe, cuandoTexto, veAlmacen, conversaEnPackings } from '../../components/chat/tema'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { itemsVisibles } from '../../components/layout/navItems'
import { useChats } from '../../hooks/useAjustesChat'
import { useAltoVisible } from '../../hooks/useAltoVisible'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ChatSolicitud } from '../almacen/ChatSolicitud'
import { ESTADO_TEXTO } from '../almacen/comun'
import { useAuth } from '../auth/AuthContext'
import { ConversacionPacking } from '../fotos-fuentes/ConversacionPacking'
import { normalizar } from '../fotos-fuentes/busquedaCatalogo'
import { ListaViva } from '../../components/common/ListaViva'
import '../../components/chat/chat.css'

const VOLVER = { icono: 'atras', texto: 'Volver a los chats' } as const
const FILTROS = {
  todos: { texto: 'Todos', pasa: () => true },
  sinLeer: { texto: 'Sin leer', pasa: (c: ChatDeLista) => c.sin_leer > 0 },
  packing: { texto: 'Packings', pasa: (c: ChatDeLista) => c.tipo === 'packing' },
  solicitud: { texto: 'Repuestos', pasa: (c: ChatDeLista) => c.tipo === 'solicitud' },
} as const
/** Los destacados son mensajes sueltos, no chats. */
type Filtro = keyof typeof FILTROS | 'destacados'
/** Las pestañas de abajo del celular: la pantalla completa tapa el menú. */
const PESTANAS: Record<string, string> = { '/': 'Inicio', '/fotos-fuentes': 'Packings', '/chats': 'Chats', '/almacen': 'Almacén', '/mis-avisos': 'Avisos' }

const estado = (detalle: string | null) => (detalle ? ESTADO_TEXTO[detalle as keyof typeof ESTADO_TEXTO] ?? detalle : undefined)

function Item({ chat: c, yo, actual, onAbrir }: { chat: ChatDeLista; yo: string | undefined; actual: boolean; onAbrir: () => void }) {
  const quien = c.ultimo.usuario === yo ? 'Tú' : c.ultimo.usuario
  return (
    <li>
      <button type="button" className={`chat-item ${c.sin_leer ? 'sin-leer' : ''}`} aria-current={actual || undefined} onClick={onAbrir}>
        <AvatarDelChat tipo={c.tipo} ajustes={c} style={{ background: colorDe(c.tipo, c.color) }} />
        <span className="chat-item-texto">
          <span className="chat-item-linea">
            <b>{c.nombre ?? c.titulo}</b>
            <span className="cuando">{cuandoTexto(c.ultimo.creado_at)}</span>
          </span>
          <span className="chat-item-linea">
            <span className="chat-item-ultimo">{quien}{c.ultimo.tipo === 'EVENTO' ? ' · ' : ': '}{c.ultimo.texto}</span>
            {c.silenciado_hasta && <span role="img" aria-label="silenciado">🔕</span>}
            {c.fijado && <span role="img" aria-label="fijado">📌</span>}
            {c.sin_leer > 0 && <span className="chat-insignia" aria-label={`${c.sin_leer} sin leer`}>{c.sin_leer > 99 ? '99+' : c.sin_leer}</span>}
          </span>
        </span>
      </button>
    </li>
  )
}

function Destacados({ buscado, yo, onAbrir }: { buscado: string; yo: string | undefined; onAbrir: (chat: string, mensaje: number) => void }) {
  const query = useQuery({ queryKey: ['mis-avisos', 'destacados'], queryFn: ({ signal }) => api.listarDestacados(signal), retry: false })
  if (query.isLoading) return <LoadingBlock />
  if (query.error instanceof ApiClientError && query.error.status === 404) return <p className="chat-vacio">Los destacados estarán listos cuando se actualice el servidor.</p>
  if (query.error) return <div className="p-3"><ErrorBanner error={query.error} onRetry={() => void query.refetch()} /></div>
  const todos = query.data?.destacados ?? []
  const visibles = todos.filter((d) => normalizar(`${d.titulo} ${d.usuario} ${d.texto}`).includes(buscado))
  if (visibles.length === 0) {
    return <p className="chat-vacio">{todos.length ? 'Ningún mensaje coincide.' : 'Abre las opciones de un mensaje y toca «Destacar»: lo tendrás aquí a mano.'}</p>
  }
  return (
    <ListaViva>
      {visibles.map((d) => (
        <li key={`${d.chat} ${d.id}`}>
          <button type="button" className="chat-item" onClick={() => onAbrir(d.chat, d.id)}>
            <span className="chat-avatar" aria-hidden="true">⭐</span>
            <span className="chat-item-texto">
              <span className="chat-item-linea"><b>{d.titulo}</b><span className="cuando">{cuandoTexto(d.creado_at)}</span></span>
              <span className="chat-item-linea"><span className="chat-item-ultimo">{d.usuario === yo ? 'Tú' : d.usuario}: {d.texto}</span></span>
            </span>
          </button>
        </li>
      ))}
    </ListaViva>
  )
}

function Conversacion({ chat, datos, irA, onVolver }: { chat: string; datos: ChatDeLista | undefined; irA: number | undefined; onVolver: () => void }) {
  const navigate = useNavigate()
  const comun = { onVolver, volver: VOLVER, irA }
  const packing = /^packing:(.+)-(\d+)$/.exec(chat)
  if (packing) {
    const [, prefijo, numero] = packing
    const ruta = (modelo?: string) => `/fotos-fuentes?${new URLSearchParams({ modo: 'packing', prefijo, numero, ...(modelo && { modelo }) })}`
    return (
      <ConversacionPacking {...comun} prefijo={prefijo} numero={Number(numero)} modeloActual={null}
        onIrAModelo={(m) => void navigate(ruta(m))} enlace={{ to: ruta(), texto: 'Abrir packing' }} />
    )
  }
  const solicitud = /^solicitud:(\d+)$/.exec(chat)
  if (!solicitud) return null
  return (
    <ChatSolicitud {...comun} solicitudId={Number(solicitud[1])} titulo={datos?.titulo ?? `Solicitud #${solicitud[1]}`}
      detalle={estado(datos?.detalle ?? null)} enlace={{ to: `/almacen/solicitudes/${solicitud[1]}`, texto: 'Abrir solicitud' }} />
  )
}

export function ChatsPage() {
  useDocumentTitle('Chats')
  useAltoVisible()
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const abierto = params.get('chat')
  const [filtro, setFiltro] = useState<Filtro>('todos')
  const [buscar, setBuscar] = useState('')
  const buscado = normalizar(useDeferredValue(buscar).trim())
  const query = useChats(true, 5_000)
  const chats = query.data?.chats ?? []
  const menu = itemsVisibles(user?.role)
  const puedePacking = conversaEnPackings(user?.role)
  const puedeRepuestos = veAlmacen(user?.role)
  const visibles = chats.filter((c) => filtro !== 'destacados' && FILTROS[filtro].pasa(c) && (!buscado
    || normalizar([c.nombre, c.titulo, estado(c.detalle), c.ultimo.usuario, c.ultimo.texto].filter(Boolean).join(' ')).includes(buscado)))
  const sinLeer = chats.filter(FILTROS.sinLeer.pasa).length
  const servidorViejo = query.error instanceof ApiClientError && query.error.status === 404

  return (
    <div className="chat chats">
      <div className={`${abierto ? 'hidden lg:block' : ''} h-full w-full shrink-0 lg:w-80 lg:border-r lg:border-[var(--ch-linea)] xl:w-96`}>
        <section className="chat-marco h-full" aria-label="Lista de chats">
          <header className="chat-cab"><div className="chat-cab-titulo pl-2"><h1>Chats</h1></div></header>
          <label className="chat-buscar">
            <IconoChat nombre="buscar" />
            <input type="search" aria-label="Buscar un chat" placeholder="Buscar un chat" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
          </label>
          <div className="chat-chips" role="group" aria-label="Mostrar">
            {(Object.keys(FILTROS) as (keyof typeof FILTROS)[]).filter((f) => (puedePacking && puedeRepuestos) || (f !== 'packing' && f !== 'solicitud')).map((f) => (
              <button key={f} type="button" aria-pressed={filtro === f} onClick={() => setFiltro(f)}>
                {FILTROS[f].texto}{f === 'sinLeer' && sinLeer > 0 && ` ${sinLeer}`}
              </button>
            ))}
            <button type="button" aria-pressed={filtro === 'destacados'} onClick={() => setFiltro('destacados')}>⭐ Destacados</button>
          </div>
          <div className="chat-lista">
            {filtro === 'destacados' && <Destacados buscado={buscado} yo={user?.username} onAbrir={(chat, mensaje) => setParams({ chat, mensaje: String(mensaje) })} />}
            {query.isLoading && <LoadingBlock />}
            {servidorViejo
              ? <p className="chat-vacio">La lista de chats estará lista cuando se actualice el servidor. Los chats siguen funcionando en cada packing y en cada solicitud.</p>
              : query.error && !query.data && <div className="p-3"><ErrorBanner error={query.error} onRetry={() => void query.refetch()} /></div>}
            {query.data && filtro !== 'destacados' && visibles.length === 0 && (
              <p className="chat-vacio">{chats.length === 0 ? 'Todavía no tienes chats.' : 'Ningún chat coincide.'}</p>
            )}
            <ListaViva>
              {visibles.map((c) => (
                <Item key={c.chat} chat={c} yo={user?.username} actual={c.chat === abierto} onAbrir={() => setParams({ chat: c.chat })} />
              ))}
            </ListaViva>
          </div>
          <div className="relative">
            <details className="chat-mas">
              <summary aria-label="Empezar un chat"><IconoChat nombre="mas" /></summary>
              <div>
                {puedeRepuestos && <Link to="/almacen/solicitudes/nueva">🔧 Pedir un repuesto</Link>}
                {puedePacking && <Link to="/fotos-fuentes?modo=packing">📦 Elegir un packing</Link>}
              </div>
            </details>
          </div>
          <nav className="chat-pestanas" aria-label="Ir a">
            {Object.entries(PESTANAS).map(([to, texto]) => {
              const item = menu.find((i) => i.to === to)
              return item && <Link key={to} to={to} aria-current={to === '/chats' ? 'page' : undefined}><span aria-hidden="true">{item.icon}</span>{texto}</Link>
            })}
          </nav>
        </section>
      </div>
      <div className={`${abierto ? '' : 'hidden lg:block'} h-full min-w-0 flex-1`}>
        {abierto
          ? <Conversacion key={abierto} chat={abierto} datos={chats.find((c) => c.chat === abierto)} irA={Number(params.get('mensaje')) || undefined} onVolver={() => setParams({})} />
          : <div className="chat-marco h-full"><div className="chat-pared" data-fondo="dibujos"><p className="chat-vacio"><span className="chat-evento">Elige un chat de la lista</span></p></div></div>}
      </div>
    </div>
  )
}
