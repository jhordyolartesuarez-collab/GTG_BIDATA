import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../features/auth/AuthContext'
import { onApiError } from '../../api/apiErrorEvents'
import type { ApiClientError } from '../../api/client'
import { describeApiError } from '../feedback/StateViews'
import { recolectarHallazgos } from './hallazgos'
import { crearMotor, type Motor } from './motor'
import { esPersonaje, PERSONAJE_POR_DEFECTO, type PersonajeId } from './personajes'
import { ChatMascota } from './ChatMascota'
import type { AccionMascota } from './comandos'
import './Mascota.css'

/** Permiso funcional que la muestra (piloto, docs/MASCOTA.md). Se otorga con
 * `OTORGAR_PERMISO_MASCOTA.cmd`; sin él, este componente no monta nada. */
export const PERMISO_MASCOTA = 'MASCOTA'

const clavePersonaje = (username: string) => `gtg_mascota_personaje_${username}`

function leerPersonaje(username: string): PersonajeId {
  try {
    const v = localStorage.getItem(clavePersonaje(username))
    if (esPersonaje(v)) return v
  } catch {
    // localStorage puede fallar (modo privado): personaje por defecto
  }
  return PERSONAJE_POR_DEFECTO
}

/** Lo que amerita que la mascota explique: algo que el usuario intentó hacer
 * (todo lo que no es GET) o el servidor caído. Su propia IA apagada o sin cuota
 * ya lo dice el chat. Un GET de fondo con 4xx ya lo
 * muestra cada pantalla a su manera; repetirlo sería ruido. */
const ameritaAviso = (err: ApiClientError, metodo: string) =>
  err.status !== 401 && !err.codigo.startsWith('MASCOTA_IA') && (metodo !== 'GET' || err.status === 0 || err.status >= 500)

/** La tecla «|» llama a la mascota (si estaba escondida) y abre o cierra el chat; mientras se escribe en
 * un campo, «|» es solo un carácter. Sin excluir Ctrl/Alt: en teclados latinos «|» puede salir con AltGr. */
export const TECLA_MASCOTA = '|'
const escribiendo = (el: EventTarget | null) =>
  el instanceof Element && Boolean(el.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]'))

export function Mascota() {
  const { user } = useAuth()
  const [oculta, setOculta] = useState(false)
  const [chat, setChat] = useState(false)
  const permitida = Boolean(user?.permisos?.includes(PERMISO_MASCOTA))
  useEffect(() => {
    if (!permitida) return
    const alTeclear = (e: KeyboardEvent) => {
      if (e.key !== TECLA_MASCOTA || escribiendo(e.target)) return
      e.preventDefault()
      setOculta(false)
      setChat((abierto) => !abierto)
    }
    window.addEventListener('keydown', alTeclear)
    return () => window.removeEventListener('keydown', alTeclear)
  }, [permitida])
  if (!user || !permitida || oculta) return null
  return (
    <MascotaActiva username={user.username} rol={user.role} setOculta={setOculta} chat={chat} setChat={setChat} />
  )
}

function MascotaActiva({ username, rol, setOculta, chat, setChat }: {
  username: string
  rol: string | undefined
  setOculta: Dispatch<SetStateAction<boolean>>
  chat: boolean
  setChat: Dispatch<SetStateAction<boolean>>
}) {
  const { pathname, search } = useLocation()
  // useNavigate puede cambiar de identidad entre renders: el motor (creado una vez) lo lee de un ref.
  const navigate = useNavigate()
  const navegar = useRef(navigate)
  useEffect(() => {
    navegar.current = navigate
  }, [navigate])
  const mascota = useRef<HTMLDivElement>(null)
  const raiz = useRef<SVGGElement>(null)
  const sombra = useRef<SVGEllipseElement>(null)
  const globo = useRef<HTMLDivElement>(null)
  const insignia = useRef<HTMLDivElement>(null)
  const motor = useRef<Motor | null>(null)
  const alGuiar = useCallback((acciones: AccionMascota[]) => motor.current?.guiar(acciones), [])

  useEffect(() => {
    if (!mascota.current || !raiz.current || !sombra.current || !globo.current || !insignia.current) return
    if (typeof requestAnimationFrame !== 'function') return
    const m = crearMotor(
      { mascota: mascota.current, raiz: raiz.current, sombra: sombra.current, globo: globo.current, insignia: insignia.current },
      {
        personaje: leerPersonaje(username),
        reducirMovimiento: typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches,
        recolectar: () => recolectarHallazgos(),
        alElegirPersonaje: (id) => {
          try {
            localStorage.setItem(clavePersonaje(username), id)
          } catch {
            // sin almacenamiento: dura hasta recargar
          }
        },
        alOcultar: () => setOculta(true),
        navegar: (ruta) => navegar.current(ruta),
        abrirChat: () => setChat(true),
      },
    )
    motor.current = m
    // El mismo error repetido (p. ej. un reintento) se explica una sola vez por minuto.
    let ultimo = { clave: '', t: 0 }
    const dejarDeOir = onApiError((err, metodo) => {
      if (!ameritaAviso(err, metodo)) return
      const clave = `${err.status}|${err.codigo}`
      if (clave === ultimo.clave && Date.now() - ultimo.t < 60_000) return
      ultimo = { clave, t: Date.now() }
      m.avisarError(err.status === 0 ? 'Sin conexión con el servidor' : 'Esto no se pudo hacer', describeApiError(err))
    })
    return () => {
      dejarDeOir()
      m.destruir()
      motor.current = null
    }
  }, [username, setOculta, setChat])

  // Cada pantalla que se abre, se revisa sola (también otro producto en el mismo editor).
  useEffect(() => {
    motor.current?.revisar(true)
  }, [pathname, search])

  return (
    <div className="mascota-capa">
      <div ref={mascota} className="mascota" role="img" aria-label="Mascota: tócala para ver qué puede hacer">
        <svg viewBox="-40 -80 80 84" aria-hidden="true">
          <ellipse ref={sombra} className="mascota-sombra" cx="0" cy="0" rx="18" ry="3.5" />
          <g ref={raiz} />
        </svg>
      </div>
      <div ref={insignia} className="mascota-insignia" hidden aria-hidden="true" />
      <div ref={globo} className="mascota-globo" hidden aria-live="polite" />
      {chat && <ChatMascota rol={rol} onCerrar={() => setChat(false)} onAcciones={alGuiar} />}
    </div>
  )
}
