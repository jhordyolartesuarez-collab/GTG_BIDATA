import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as lectura from '../../api/supabaseLectura'
import { FotosSinPc } from './FotosSinPc'

vi.mock('../../api/supabaseLectura', async (original) => ({
  ...(await original<typeof import('../../api/supabaseLectura')>()),
  modelosPackings: vi.fn(),
  subirFotoBuzon: vi.fn(),
}))
// La cámara real necesita getUserMedia: aquí un botón que "dispara" una foto de Manual.
vi.mock('../camera/CameraCapture', () => ({
  CameraCapture: ({ onCaptura }: { onCaptura: (f: { id: string; file: File; grupo: string; esperaCorregida: boolean }) => void }) => (
    <button type="button" onClick={() => onCaptura({ id: 'foto1', file: new File(['x'], 'a.jpg', { type: 'image/jpeg' }), grupo: 'MAN', esperaCorregida: false })}>
      disparar
    </button>
  ),
}))

describe('FotosSinPc (PC apagada)', () => {
  it('elige un modelo del packing copiado y sube la foto al buzón con su packing', async () => {
    vi.mocked(lectura.modelosPackings).mockResolvedValue([
      { prefijo: '2026', numero: 90, modelo: 'TW-90', es_new: true, sku: '111', descripcion: 'Taladro' },
      { prefijo: '2026', numero: 89, modelo: 'TW-89', es_new: false, sku: '222', descripcion: 'Sierra' },
    ])
    vi.mocked(lectura.subirFotoBuzon).mockResolvedValue()
    render(
      <QueryClientProvider client={new QueryClient()}>
        <FotosSinPc token="tok" usuario="MLUIS" />
      </QueryClientProvider>,
    )
    await userEvent.click(await screen.findByRole('button', { name: /TW-90/ }))
    expect(screen.queryByRole('button', { name: /TW-89/ })).not.toBeInTheDocument() // otro packing
    await userEvent.click(screen.getByRole('button', { name: 'disparar' }))
    await waitFor(() => expect(lectura.subirFotoBuzon).toHaveBeenCalledWith('tok', 'MLUIS', expect.objectContaining({
      id: 'foto1', prefijo: '2026', numero: 90, modelo: 'TW-90', tipo: 'MAN',
    })))
    await waitFor(() => expect(screen.queryByText(/por enviar/)).not.toBeInTheDocument())
  })
})
