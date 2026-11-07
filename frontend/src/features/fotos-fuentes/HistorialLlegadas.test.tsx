// Historial de llegadas (2026-11-07): por modelo, SKU o descripción, cada packing en que llegó.
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { HistorialLlegadas } from './HistorialLlegadas'
import * as api from '../../api/fotosFuentes'
import type { LlegadaHistorial, TarjetaCatalogo } from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')

function llegada(packing: string, numero: number, t: Partial<TarjetaCatalogo>, evidencia = { fotos: 0, videos: 0 }): LlegadaHistorial {
  return {
    packing_id: packing, prefijo: '2026', numero, creada_at: '2026-11-06T10:00:00', evidencia,
    tarjeta: {
      modelo: 'TSLI18513', sku: '26100', descripcion: 'SIERRA CIRCULAR', excel_row: 1,
      tiene_referencia: false, tiene_llegada: true, referencia_v: null, llegada_v: '1', estado: 'verde',
      observaciones: { chips: [], texto: '' }, es_new: false, man: 0, espec: 0, alli: 12, fotos_packing: 12,
      ...t,
    },
  }
}

function renderHistorial(q: string, onBuscar = vi.fn(), onAbrir = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <HistorialLlegadas q={q} onBuscar={onBuscar} onAbrir={onAbrir} />
      </QueryClientProvider>
    </MemoryRouter>,
  )
  return { onBuscar, onAbrir }
}

describe('HistorialLlegadas', () => {
  it('muestra cada packing en que llegó el modelo, con su revisión, y abre la captura de ese packing', async () => {
    const user = userEvent.setup()
    vi.mocked(api.historialLlegadas).mockResolvedValue({
      q: '26100', modelos: 1, recortado: false,
      resultados: [
        llegada('P2026-101', 101, { observaciones: { chips: [], texto: '', veredicto: 'CONFORME', revisado_por: 'MLUIS' } }),
        llegada('P2026-88', 88, {
          observaciones: { chips: ['Golpe'] as never, texto: '', veredicto: 'OBSERVACION', revisado_por: 'JOLARTE', detalles: { Golpe: 'esquina rota' } as never },
          caso: { id: 7, estado: 'REPORTADO', estado_texto: 'Reportado' },
        }, { fotos: 4, videos: 1 }),
      ],
    })
    const { onAbrir } = renderHistorial('26100')

    expect(await screen.findByRole('heading', { name: /TSLI18513/ })).toHaveTextContent('2 llegadas · SKU 26100')
    expect(screen.getByText('Packing P2026-101')).toBeInTheDocument()
    expect(screen.getByText('Packing P2026-88')).toBeInTheDocument()
    expect(screen.getByText('esquina rota')).toBeInTheDocument()
    expect(screen.getByText('4 foto(s) · 1 video(s)')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '#7 · Reportado' })).toHaveAttribute('href', '/fotos-fuentes/casos/7')

    await user.click(screen.getAllByRole('button', { name: /TSLI18513/ })[1])
    expect(onAbrir).toHaveBeenCalledWith('2026', 88, 'TSLI18513')
  })

  it('busca lo que se escribe y avisa cuando ningún packing lo tiene', async () => {
    const user = userEvent.setup()
    vi.mocked(api.historialLlegadas).mockResolvedValue({ q: 'nada', modelos: 0, recortado: false, resultados: [] })
    const { onBuscar } = renderHistorial('nada')
    expect(await screen.findByText('Sin llegadas para "nada"')).toBeInTheDocument()

    await user.clear(screen.getByRole('textbox'))
    await user.type(screen.getByRole('textbox'), 'sierra circular{Enter}')
    expect(onBuscar).toHaveBeenCalledWith('sierra circular')
  })
})
