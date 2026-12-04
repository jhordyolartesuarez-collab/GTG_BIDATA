import { useEffect, useState, type CSSProperties } from 'react'
import { EVENTO_MAHORAGA, MARCA_VERSION_NUEVA } from './mahoraga'

function tomarMarcaVersionNueva() {
  try {
    const habia = sessionStorage.getItem(MARCA_VERSION_NUEVA) !== null
    sessionStorage.removeItem(MARCA_VERSION_NUEVA)
    return habia
  } catch {
    return false
  }
}

const RAYOS = Array.from({ length: 8 }, (_, i) => i * 45)

/** Montada una vez en AppProviders. Decorativa: aria-hidden, sin eventos de
 * puntero; gira aun con las animaciones apagadas (pedido del usuario, ver index.css). */
export function MahoragaWheel() {
  const [giro, setGiro] = useState(() => (tomarMarcaVersionNueva() ? 1 : 0))
  const [discreta, setDiscreta] = useState(false)

  useEffect(() => {
    const alGirar = (e: Event) => {
      setDiscreta(Boolean((e as CustomEvent<{ discreta?: boolean }>).detail?.discreta))
      setGiro((n) => n + 1)
    }
    window.addEventListener(EVENTO_MAHORAGA, alGirar)
    return () => window.removeEventListener(EVENTO_MAHORAGA, alGirar)
  }, [])

  if (giro === 0) return null
  return (
    <div
      key={giro}
      data-testid="mahoraga-wheel"
      aria-hidden="true"
      className={discreta ? 'mahoraga-wheel mahoraga-wheel--discreta' : 'mahoraga-wheel'}
      onAnimationEnd={() => setGiro(0)}
    >
      <RuedaMahoraga tamano={96} />
    </div>
  )
}

/** El dibujo de la rueda, solo. También es el easter egg de la ficha de un modelo NEW (FichaPacking.tsx). */
export function RuedaMahoraga({ tamano, className, style }: { tamano: number; className?: string; style?: CSSProperties }) {
  return (
    <svg viewBox="-50 -50 100 100" width={tamano} height={tamano} fill="none" stroke="currentColor" strokeLinecap="round"
      aria-hidden="true" className={className} style={style}>
      {RAYOS.map((a) => (
        <g key={a} transform={`rotate(${a})`}>
          <line x1="0" y1="-9" x2="0" y2="-44" strokeWidth="4" />
          <circle cx="0" cy="-45" r="4" fill="currentColor" />
        </g>
      ))}
      <circle r="30" strokeWidth="5" />
      <circle r="9" strokeWidth="4" />
      <circle r="3" fill="currentColor" />
    </svg>
  )
}
