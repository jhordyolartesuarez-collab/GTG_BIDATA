import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import type { ReactNode } from 'react'
import { resolveTheme, ThemeProvider, useTheme, THEME_STORAGE_KEY } from './useThemePreference'

function wrapper({ children }: { children: ReactNode }) {
  return <ThemeProvider>{children}</ThemeProvider>
}

describe('useThemePreference', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    // @ts-expect-error -- jsdom no define matchMedia por defecto; se limpia
    // la asignación directa del último caso para no afectar otras pruebas.
    delete window.matchMedia
  })

  it('"auto" resuelve segun matchMedia, nunca queda como "auto"', () => {
    window.matchMedia = vi.fn().mockReturnValue({ matches: true } as MediaQueryList)
    expect(resolveTheme('auto')).toBe('luna')

    window.matchMedia = vi.fn().mockReturnValue({ matches: false } as MediaQueryList)
    expect(resolveTheme('auto')).toBe('sol')
  })

  it('la preferencia elegida a mano persiste en localStorage y se aplica al DOM', () => {
    const { result } = renderHook(() => useTheme(), { wrapper })

    act(() => {
      result.current.setPreference('terra')
    })

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('terra')
    expect(result.current.resolved).toBe('terra')
    expect(document.documentElement.dataset.theme).toBe('terra')
  })
})
