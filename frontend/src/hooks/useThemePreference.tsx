import { abrirEnCirculo } from '../utils/movimiento'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

export type ThemeName = 'sol' | 'terra' | 'luna' | 'cristal'
export type ThemePreference = ThemeName | 'auto'

export const THEME_STORAGE_KEY = 'gtg_bidata_theme_preference'
const VALID_PREFERENCES: ThemePreference[] = ['sol', 'terra', 'luna', 'cristal', 'auto']

function readStoredPreference(): ThemePreference {
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY)
    if (raw && (VALID_PREFERENCES as string[]).includes(raw)) return raw as ThemePreference
  } catch {
    // localStorage puede fallar (modo privado, cuota) -- usar el default.
  }
  return 'auto'
}

/** jsdom no implementa matchMedia -- sin él, se asume tema claro (Sol). */
function prefersDarkOS(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches
}

/** "auto" nunca llega al DOM tal cual -- siempre resuelve a sol o luna
 * (terra y cristal nunca salen de acá: solo se llega a mano). */
export function resolveTheme(preference: ThemePreference): ThemeName {
  if (preference === 'auto') return prefersDarkOS() ? 'luna' : 'sol'
  return preference
}

interface ThemeContextValue {
  preference: ThemePreference
  resolved: ThemeName
  setPreference: (next: ThemePreference) => void
}

const ThemeContext = createContext<ThemeContextValue | null>(null)

// Aplicado una sola vez, de forma síncrona al importar este módulo -- se
// ejecuta antes de que React monte nada (providers.tsx lo importa antes del
// render()), así se evita el destello del tema por defecto.
if (typeof document !== 'undefined') {
  document.documentElement.dataset.theme = resolveTheme(readStoredPreference())
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreferenceState] = useState<ThemePreference>(readStoredPreference)
  const [systemPrefersDark, setSystemPrefersDark] = useState(prefersDarkOS)

  // Vive mientras la app vive (no solo mientras el selector de StatusPage
  // está montado) -- así el cambio de tema del SO se refleja en vivo aunque
  // el usuario no esté viendo /estado en ese momento.
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => setSystemPrefersDark(mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  const resolved = preference === 'auto' ? (systemPrefersDark ? 'luna' : 'sol') : preference

  useEffect(() => {
    document.documentElement.dataset.theme = resolved
  }, [resolved])

  const setPreference = useCallback((next: ThemePreference) => {
    // El efecto de arriba vuelve a ponerlo; aquí se pone ya para que el círculo lo muestre.
    const ponerlo = () => { document.documentElement.dataset.theme = resolveTheme(next); setPreferenceState(next) }
    if (resolveTheme(next) === document.documentElement.dataset.theme) ponerlo()
    else abrirEnCirculo(ponerlo)
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next)
    } catch {
      // ver nota en readStoredPreference
    }
  }, [])

  return <ThemeContext.Provider value={{ preference, resolved, setPreference }}>{children}</ThemeContext.Provider>
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) throw new Error('useTheme debe usarse dentro de <ThemeProvider>')
  return ctx
}
