// Preferencias visuales de la grilla, persistidas en localStorage. Por
// diseño solo contienen configuración de INTERFAZ (sección 18 del encargo):
// nunca datos de productos, celdas editadas, contraseñas ni previews.

export interface GridColumnPreference {
  logical: string
  visible: boolean
  width?: number
  pinned?: 'left' | null
}

export interface GridPreferences {
  columns: GridColumnPreference[]
}

const KEY_PREFIX = 'bd_mejorada.grid_prefs.'

export function loadGridPreferences(storageKey: string): GridPreferences | null {
  try {
    const raw = localStorage.getItem(KEY_PREFIX + storageKey)
    if (!raw) return null
    const parsed = JSON.parse(raw) as GridPreferences
    if (!Array.isArray(parsed.columns)) return null
    return parsed
  } catch {
    return null
  }
}

export function saveGridPreferences(storageKey: string, prefs: GridPreferences): void {
  try {
    localStorage.setItem(KEY_PREFIX + storageKey, JSON.stringify(prefs))
  } catch {
    // localStorage puede fallar (modo privado, cuota) -- degradar sin romper la grilla.
  }
}

export function resetGridPreferences(storageKey: string): void {
  try {
    localStorage.removeItem(KEY_PREFIX + storageKey)
  } catch {
    // ver nota arriba
  }
}
