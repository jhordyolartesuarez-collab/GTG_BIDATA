import { describe, it, expect, vi } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import * as api from '../../api/togroupPipeline'
import type { TogroupVista } from '../../api/togroupPipeline'
import { useVistaCompartida } from './useVistaCompartida'

vi.mock('../../api/togroupPipeline')

const VACIA: TogroupVista = {
  batch: null, modo: 'modelos', codigos: '', packing_prefijo: '', packing_numero: '',
  incluir_repuestos: false, seleccionados: [],
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}

describe('useVistaCompartida', () => {
  it('aplica lo del otro dispositivo y guarda lo que cambia acá, sin rebote', async () => {
    const remoto = { ...VACIA, batch: 'b1', modo: 'packing' as const, packing_numero: '95' }
    vi.mocked(api.vista).mockResolvedValue({ version: 3, estado: remoto })
    vi.mocked(api.guardarVista).mockResolvedValue({ version: 4 })
    const aplicar = vi.fn()

    const { rerender } = renderHook(({ local }) => useVistaCompartida(local, aplicar), {
      wrapper, initialProps: { local: VACIA },
    })
    await waitFor(() => expect(aplicar).toHaveBeenCalledWith(remoto))

    // La página aplicó lo remoto: nada que guardar.
    rerender({ local: remoto })
    await new Promise((r) => setTimeout(r, 700))
    expect(api.guardarVista).not.toHaveBeenCalled()

    // Cambio local: se guarda una sola vez.
    rerender({ local: { ...remoto, seleccionados: ['MOD1'] } })
    await waitFor(() => expect(api.guardarVista).toHaveBeenCalledWith({ ...remoto, seleccionados: ['MOD1'] }))
    expect(api.guardarVista).toHaveBeenCalledTimes(1)
  })
})
