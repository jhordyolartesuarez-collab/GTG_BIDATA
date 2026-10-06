import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { useAvisoSinConexion, useCasosEnVivo } from './useCasosEnVivo'
import { EventSourceFalso } from './eventSourceFalso'
import type { EventoCaso } from '../../api/casos'

const evento = (id: number): EventoCaso => ({
  id, caso_id: 7, tipo: 'COMENTARIO', accion: null, usuario: 'MLUIS', creado_at: '2026-10-06T10:00:00+00:00',
  estado_anterior: null, estado_nuevo: null, comentario: `c${id}`, cambios: null, menciones: [],
})

describe('useCasosEnVivo', () => {
  beforeEach(() => {
    EventSourceFalso.instalar()
    vi.useFakeTimers()
  })
  afterEach(() => vi.useRealTimers())

  it('abre UNA conexión del caso desde el último id y nunca entrega dos veces el mismo evento', () => {
    const onEvento = vi.fn()
    const { result } = renderHook(() => useCasosEnVivo({ casoId: 7, desde: 4, onEvento }))
    const es = EventSourceFalso.ultima()
    expect(EventSourceFalso.abiertas).toHaveLength(1)
    expect(es.url).toContain('/api/casos/stream?caso=7&desde=4')

    act(() => es.abrir())
    expect(result.current).toBe('conectado')
    act(() => {
      es.emitir('caso', evento(3)) // anterior a lo que ya hay en pantalla
      es.emitir('caso', evento(5))
      es.emitir('caso', evento(5)) // repetido (p. ej. tras reconectar)
      es.emitir('caso', evento(6))
    })
    expect(onEvento.mock.calls.map(([e]) => e.id)).toEqual([5, 6])
  })

  it('si el servidor cierra, reabre solo con espera creciente desde el último id recibido', () => {
    const onEvento = vi.fn()
    const { result } = renderHook(() => useCasosEnVivo({ casoId: 7, desde: 1, onEvento }))
    const primera = EventSourceFalso.ultima()
    act(() => { primera.abrir(); primera.emitir('caso', evento(9)) })

    act(() => primera.fallar(true))
    expect(result.current).toBe('reconectando')
    act(() => { vi.advanceTimersByTime(2999) })
    expect(EventSourceFalso.abiertas).toHaveLength(1)
    act(() => { vi.advanceTimersByTime(1) })
    expect(EventSourceFalso.abiertas).toHaveLength(2)
    expect(EventSourceFalso.ultima().url).toContain('desde=9')

    // Segundo corte seguido: espera el doble.
    act(() => EventSourceFalso.ultima().fallar(true))
    act(() => { vi.advanceTimersByTime(3000) })
    expect(EventSourceFalso.abiertas).toHaveLength(2)
    act(() => { vi.advanceTimersByTime(3000) })
    expect(EventSourceFalso.abiertas).toHaveLength(3)
    act(() => EventSourceFalso.ultima().abrir())
    expect(result.current).toBe('conectado')
  })

  it('sin red avisa "sin-red" y al volver la red reconecta en el acto', () => {
    const { result } = renderHook(() => useCasosEnVivo({ onEvento: vi.fn() }))
    act(() => EventSourceFalso.ultima().abrir())
    act(() => { window.dispatchEvent(new Event('offline')) })
    expect(result.current).toBe('sin-red')
    act(() => { window.dispatchEvent(new Event('online')) })
    act(() => { vi.advanceTimersByTime(0) })
    expect(EventSourceFalso.abiertas).toHaveLength(2)
    expect(EventSourceFalso.abiertas[0].readyState).toBe(EventSourceFalso.CLOSED)
  })

  it('un corte de red mientras el navegador reintenta solo NO abre conexiones de más', () => {
    renderHook(() => useCasosEnVivo({ onEvento: vi.fn() }))
    act(() => EventSourceFalso.ultima().abrir())
    act(() => EventSourceFalso.ultima().fallar(false)) // CONNECTING: el navegador reintenta
    act(() => { vi.advanceTimersByTime(60_000) })
    expect(EventSourceFalso.abiertas).toHaveLength(1)
  })

  it('entrega la presencia (quién escribe) y cierra todo al desmontar', () => {
    const onPresencia = vi.fn()
    const { unmount } = renderHook(() => useCasosEnVivo({ casoId: 7, onEvento: vi.fn(), onPresencia }))
    const es = EventSourceFalso.ultima()
    act(() => es.emitir('presencia', { usuarios: ['JSERNA'] }))
    expect(onPresencia).toHaveBeenCalledWith(['JSERNA'])
    unmount()
    expect(es.readyState).toBe(EventSourceFalso.CLOSED)
  })

  it('el aviso no aparece por un parpadeo, sí si sigue cortado', () => {
    const { result, rerender } = renderHook(({ e }) => useAvisoSinConexion(e), {
      initialProps: { e: 'reconectando' as Parameters<typeof useAvisoSinConexion>[0] },
    })
    act(() => { vi.advanceTimersByTime(2000) })
    rerender({ e: 'conectado' })
    act(() => { vi.advanceTimersByTime(5000) })
    expect(result.current).toBe(false)
    rerender({ e: 'reconectando' })
    act(() => { vi.advanceTimersByTime(4000) })
    expect(result.current).toBe(true)
    rerender({ e: 'conectado' })
    act(() => { vi.advanceTimersByTime(0) })
    expect(result.current).toBe(false)
  })
})
