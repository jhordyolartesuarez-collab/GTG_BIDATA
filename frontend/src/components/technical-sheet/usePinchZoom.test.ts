import { describe, it, expect, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { usePinchZoom } from './usePinchZoom'

/** jsdom no implementa `TouchEvent`/`Touch` -- el hook solo lee
 * `touches[i].clientX/clientY` y `touches.length`, así que un objeto con esa
 * forma alcanza para simular el gesto sin depender de una API ausente. */
function touchEvent(type: string, puntos: { clientX: number; clientY: number }[]) {
  const e = new Event(type, { bubbles: true, cancelable: true })
  Object.defineProperty(e, 'touches', { value: puntos, configurable: true })
  return e
}

function setup(zoomInicial = 1) {
  const el = document.createElement('div')
  document.body.appendChild(el)
  const ref = { current: el }
  const setZoomClamped = vi.fn()
  const { result } = renderHook(({ zoom }) => usePinchZoom(ref, zoom, setZoomClamped), {
    initialProps: { zoom: zoomInicial },
  })
  return { el, setZoomClamped, result }
}

describe('usePinchZoom', () => {
  it('separar los dedos al doble de distancia duplica el zoom inicial', () => {
    const { el, setZoomClamped } = setup(1)
    el.dispatchEvent(touchEvent('touchstart', [{ clientX: 0, clientY: 0 }, { clientX: 100, clientY: 0 }]))
    el.dispatchEvent(touchEvent('touchmove', [{ clientX: 0, clientY: 0 }, { clientX: 200, clientY: 0 }]))
    expect(setZoomClamped).toHaveBeenLastCalledWith(2)
  })

  it('juntar los dedos a la mitad de la distancia reduce el zoom a la mitad', () => {
    const { el, setZoomClamped } = setup(1)
    el.dispatchEvent(touchEvent('touchstart', [{ clientX: 0, clientY: 0 }, { clientX: 100, clientY: 0 }]))
    el.dispatchEvent(touchEvent('touchmove', [{ clientX: 0, clientY: 0 }, { clientX: 50, clientY: 0 }]))
    expect(setZoomClamped).toHaveBeenLastCalledWith(0.5)
  })

  it('parte del zoom ACTUAL, no siempre de 1', () => {
    const { el, setZoomClamped } = setup(1.5)
    el.dispatchEvent(touchEvent('touchstart', [{ clientX: 0, clientY: 0 }, { clientX: 100, clientY: 0 }]))
    el.dispatchEvent(touchEvent('touchmove', [{ clientX: 0, clientY: 0 }, { clientX: 150, clientY: 0 }]))
    expect(setZoomClamped).toHaveBeenLastCalledWith(2.25)
  })

  it('un solo dedo no dispara zoom (deja el scroll nativo intacto)', () => {
    const { el, setZoomClamped } = setup(1)
    el.dispatchEvent(touchEvent('touchstart', [{ clientX: 0, clientY: 0 }]))
    el.dispatchEvent(touchEvent('touchmove', [{ clientX: 50, clientY: 0 }]))
    expect(setZoomClamped).not.toHaveBeenCalled()
  })

  it('isPinching se activa con dos dedos y se apaga al soltar', () => {
    const { el, result } = setup(1)
    expect(result.current.isPinching).toBe(false)
    act(() => {
      el.dispatchEvent(touchEvent('touchstart', [{ clientX: 0, clientY: 0 }, { clientX: 100, clientY: 0 }]))
    })
    expect(result.current.isPinching).toBe(true)
    act(() => {
      el.dispatchEvent(touchEvent('touchend', []))
    })
    expect(result.current.isPinching).toBe(false)
  })

  it('touchmove de dos dedos previene el comportamiento nativo del navegador', () => {
    const { el } = setup(1)
    el.dispatchEvent(touchEvent('touchstart', [{ clientX: 0, clientY: 0 }, { clientX: 100, clientY: 0 }]))
    const move = touchEvent('touchmove', [{ clientX: 0, clientY: 0 }, { clientX: 200, clientY: 0 }])
    const prevented = !el.dispatchEvent(move)
    expect(prevented).toBe(true)
  })
})
