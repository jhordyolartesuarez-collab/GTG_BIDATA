import { describe, it, expect, afterEach, vi } from 'vitest'
import { renderHook } from '@testing-library/react'
import { useMediaQuery } from './useMediaQuery'

describe('useMediaQuery', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('sin matchMedia (jsdom), devuelve el fallback -- false por defecto', () => {
    vi.stubGlobal('matchMedia', undefined)
    const { result } = renderHook(() => useMediaQuery('(min-width: 640px)'))
    expect(result.current).toBe(false)
  })

  it('sin matchMedia, respeta un fallback explícito true', () => {
    // Regresión: usePantallaAngosta niega este resultado -- si el fallback
    // por defecto se usara sin poder pedirse `true` acá, la negación de
    // arriba invertía sin querer el "asumir pantalla ancha" de siempre.
    vi.stubGlobal('matchMedia', undefined)
    const { result } = renderHook(() => useMediaQuery('(min-width: 640px)', true))
    expect(result.current).toBe(true)
  })

  it('con matchMedia disponible, usa `matches` real e ignora el fallback', () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation((query: string) => ({
        matches: true,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    )
    const { result } = renderHook(() => useMediaQuery('(min-width: 640px)', false))
    expect(result.current).toBe(true)
  })
})
