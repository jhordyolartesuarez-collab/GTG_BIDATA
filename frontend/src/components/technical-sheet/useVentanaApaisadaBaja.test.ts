import { describe, it, expect, afterEach, vi } from 'vitest'
import { renderHook } from '@testing-library/react'
import { useVentanaApaisadaBaja } from './useVentanaApaisadaBaja'

function mockMatchMedia(matches: boolean) {
  const mock = vi.fn().mockImplementation((query: string) => ({
    matches,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  vi.stubGlobal('matchMedia', mock)
  return mock
}

describe('useVentanaApaisadaBaja', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('sin matchMedia (jsdom por defecto), asume que NO es apaisada baja', () => {
    const { result } = renderHook(() => useVentanaApaisadaBaja())
    expect(result.current).toBe(false)
  })

  it('devuelve true cuando la media query coincide', () => {
    mockMatchMedia(true)
    const { result } = renderHook(() => useVentanaApaisadaBaja())
    expect(result.current).toBe(true)
  })

  it('la query pide max-height y orientation:landscape juntos, sin tope de ancho', () => {
    const mock = mockMatchMedia(false)
    renderHook(() => useVentanaApaisadaBaja())
    const query = mock.mock.calls[0][0] as string
    expect(query).toContain('max-height')
    expect(query).toContain('orientation: landscape')
    expect(query).not.toContain('width')
  })
})
