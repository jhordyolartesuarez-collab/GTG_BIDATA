import { renderHook, act, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../../api/fotosFuentes'
import { ApiClientError } from '../../api/client'
import { useSubidaEvidencia } from './useSubidaEvidencia'

vi.mock('../../api/fotosFuentes')

const params = { modo: 'packing' as const, prefijo: '2026', numero: 93 }
const envoltorio = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>
)
const exito = { indice_agregado: 0 } as Awaited<ReturnType<typeof api.agregarFoto>>
const foto = () => new File(['x'], 'a.jpg', { type: 'image/jpeg' })

describe('useSubidaEvidencia: subida segura', () => {
  beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }) })
  afterEach(() => { vi.useRealTimers(); vi.resetAllMocks() })

  it('un corte de red se reintenta solo, con el mismo foto_id, y la foto sale de la cola al llegar', async () => {
    vi.mocked(api.agregarFoto)
      .mockRejectedValueOnce(new ApiClientError(0, 'SIN_CONEXION', 'sin red'))
      .mockResolvedValue(exito)
    const { result } = renderHook(() => useSubidaEvidencia(params), { wrapper: envoltorio })

    act(() => result.current.encolar('MOD-1', 'foto-abc', foto()))
    await waitFor(() => expect(result.current.cola[0]?.intentos).toBe(1)) // falló y quedó esperando, NO en 'error'
    expect(result.current.cola[0].estado).not.toBe('error')

    await act(async () => { await vi.advanceTimersByTimeAsync(2100) })
    await waitFor(() => expect(result.current.cola).toHaveLength(0))
    expect(api.agregarFoto).toHaveBeenCalledTimes(2)
    // El servidor puede reconocer el reintento: las dos veces viaja el mismo identificador.
    const ids = vi.mocked(api.agregarFoto).mock.calls.map((c) => c[6])
    expect(ids).toEqual(['foto-abc', 'foto-abc'])
  })

  it('un error que reintentar no arregla frena la cola y pide acción', async () => {
    vi.mocked(api.agregarFoto).mockRejectedValue(new ApiClientError(400, 'FOTO_FUENTE_INVALIDA', 'Máximo de fotos'))
    const { result } = renderHook(() => useSubidaEvidencia(params), { wrapper: envoltorio })

    act(() => result.current.encolar('MOD-1', 'foto-xyz', foto()))
    await waitFor(() => expect(result.current.cola[0]?.estado).toBe('error'))
    expect(api.agregarFoto).toHaveBeenCalledTimes(1)
  })

  it('borrar desde la cámara quita la foto en su lugar y la siguiente baja uno', async () => {
    vi.mocked(api.agregarFoto)
      .mockResolvedValueOnce({ indice_agregado: 4 } as typeof exito)
      .mockResolvedValueOnce({ indice_agregado: 5 } as typeof exito)
    const { result } = renderHook(() => useSubidaEvidencia(params), { wrapper: envoltorio })
    act(() => result.current.encolar('MOD-1', 'a', foto()))
    await waitFor(() => expect(result.current.cola).toHaveLength(0))
    act(() => result.current.encolar('MOD-1', 'b', foto()))
    await waitFor(() => expect(result.current.cola).toHaveLength(0))

    await act(() => result.current.borrar('a'))
    await act(() => result.current.borrar('b'))
    expect(vi.mocked(api.eliminarFoto).mock.calls.map((c) => c[3])).toEqual([4, 4])
  })
})
