import { describe, it, expect, vi } from 'vitest'
import { renderHook } from '@testing-library/react'
import { useInitialMobileFit } from './useInitialMobileFit'

describe('useInitialMobileFit', () => {
  it('no dispara fitToWidth si no es móvil, aunque ya haya ancho medido', () => {
    const fitToWidth = vi.fn()
    renderHook(() => useInitialMobileFit(false, 360, fitToWidth))
    expect(fitToWidth).not.toHaveBeenCalled()
  })

  it('no dispara fitToWidth si es móvil pero el ancho todavía no se midió (0)', () => {
    const fitToWidth = vi.fn()
    renderHook(() => useInitialMobileFit(true, 0, fitToWidth))
    expect(fitToWidth).not.toHaveBeenCalled()
  })

  it('dispara fitToWidth una vez que es móvil Y hay un ancho medido', () => {
    const fitToWidth = vi.fn()
    const { rerender } = renderHook(({ ancho }) => useInitialMobileFit(true, ancho, fitToWidth), {
      initialProps: { ancho: 0 },
    })
    expect(fitToWidth).not.toHaveBeenCalled()
    rerender({ ancho: 360 })
    expect(fitToWidth).toHaveBeenCalledTimes(1)
  })

  it('no vuelve a disparar si el ancho medido cambia después (el usuario ya pudo haber zoomeado)', () => {
    const fitToWidth = vi.fn()
    const { rerender } = renderHook(({ ancho }) => useInitialMobileFit(true, ancho, fitToWidth), {
      initialProps: { ancho: 360 },
    })
    expect(fitToWidth).toHaveBeenCalledTimes(1)
    rerender({ ancho: 400 })
    rerender({ ancho: 700 })
    expect(fitToWidth).toHaveBeenCalledTimes(1)
  })
})
