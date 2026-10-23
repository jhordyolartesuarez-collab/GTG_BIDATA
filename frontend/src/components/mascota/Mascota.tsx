import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../features/auth/AuthContext'
import { onApiError } from '../../api/apiErrorEvents'
import type { ApiClientError } from '../../api/client'
import { describeApiError } from '../feedback/StateViews'
import { recolectarHallazgos } from './hallazgos'
import { crearMotor, type Motor } from './motor'
import { esPersonaje, PERSONAJE_POR_DEFECTO, type PersonajeId } from './personajes'
import { ChatClaude } from './ChatClaude'
import type { AccionClaude } from '../../api/mascotaClaude'
import './Mascota.css'

/** Permiso funcional que la muestra (piloto, docs/MASCOTA.md). Se otorga con
 * `OTORGAR_PERMISO_MASCOTA.cmd`; sin él, este componente no monta nada. */
export const PERMISO_MASCOTA = 'MASCOTA'
/** Modo Claude (fase 3, solo JOLARTE): el menú de la mascota ofrece el chat. */
export const PERMISO_MASCOTA_CLAUDE = 'MASCOTA_CLAUDE'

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
 * (todo lo que no es GET) o el servidor caído. Un GET de fondo con 4xx ya lo
 * muestra cada pantalla a su manera; repetirlo sería ruido. */
const ameritaAviso = (err: ApiClientError, metodo: string) =>
  err.status !== 401 && (metodo !== 'GET' || err.status === 0 || err.status >= 500)

export function Mascota() {
  const { user } = useAuth()
  const [oculta, setOculta] = useState(false)
  if (!user?.permisos?.includes(PERMISO_MASCOTA) || oculta) return null
  return (
    <MascotaActiva
      username={user.username}
      setOculta={setOculta}
      puedeClaude={user.permisos.includes(PERMISO_MASCOTA_CLAUDE)}
    />
  )
}

function MascotaActiva({ username, setOculta, puedeClaude }: {
  username: string
  setOculta: Dispatch<SetStateAction<boolean>>
  puedeClaude: boolean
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
  const [chat, setChat] = useState(false)
  // Estable: el chat lo usa en un efecto de limpieza y no debe dispararse en cada render.
  const alTrabajar = useCallback((paso: string | null) => motor.current?.trabajar(paso), [])
  const alGuiar = useCallback((acciones: AccionClaude[]) => motor.current?.guiar(acciones), [])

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
        puedeClaude,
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
  }, [username, setOculta, puedeClaude])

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
      {chat && puedeClaude && <ChatClaude onCerrar={() => setChat(false)} onTrabajando={alTrabajar} onAcciones={alGuiar} />}
    </div>
  )
}
