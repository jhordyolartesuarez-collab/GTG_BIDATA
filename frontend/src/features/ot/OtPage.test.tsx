import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { ApiClientError } from '../../api/client'
import * as almacen from '../../api/almacen'
import * as api from '../../api/ot'
import { OtPage } from './OtPage'

vi.mock('../../api/ot', async (original) => ({
  ...(await original<typeof import('../../api/ot')>()),
  listarAdjuntos: vi.fn(),
  subirAdjunto: vi.fn(),
}))
vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  consultarGarantias: vi.fn(),
}))

const adjunto = (id: number, tipo: 'FOTO' | 'VIDEO') => ({ id, tipo, bytes: 10, subido_por: 'TECNICO', subido_at: '2026-11-30' })

function pintar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><OtPage /></MemoryRouter></QueryClientProvider>)
  return userEvent.setup()
}

describe('OT: fotos y videos del técnico', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(almacen.consultarGarantias).mockResolvedValue({ disponible: false, motivo: 'apagado', referencia: null })
  })

  it('al escribir la OT muestra su bandeja', async () => {
    vi.mocked(api.listarAdjuntos).mockResolvedValue({ ot: 3107, adjuntos: [adjunto(1, 'FOTO'), adjunto(2, 'VIDEO')] })
    const user = pintar()
    await user.type(screen.getByLabelText('Número de OT'), 'OT3107')
    const bandeja = await screen.findByRole('region', { name: 'Bandeja de la OT 3107' })
    await waitFor(() => expect(bandeja).toHaveTextContent('1 foto · 1 video'))
    expect(screen.getByRole('img', { name: 'Foto 1 de la OT 3107' })).toBeInTheDocument()
    expect(bandeja).toHaveTextContent('▶ Video')
    expect(api.listarAdjuntos).toHaveBeenCalledWith(3107, expect.anything())
  })

  it('lo de la galería sube a esa OT, la foto como foto y el video como video', async () => {
    vi.mocked(api.listarAdjuntos).mockResolvedValue({ ot: 3107, adjuntos: [] })
    vi.mocked(api.subirAdjunto).mockResolvedValue({ id: 1, repetida: false })
    const user = pintar()
    await user.type(screen.getByLabelText('Número de OT'), '3107')
    const foto = new File(['x'], 'a.jpg', { type: 'image/jpeg' })
    const video = new File(['y'], 'b.mp4', { type: 'video/mp4' })
    await user.upload(await screen.findByLabelText('Subir desde la galería'), [foto, video])

    await waitFor(() => expect(api.subirAdjunto).toHaveBeenCalledTimes(2))
    expect(api.subirAdjunto).toHaveBeenCalledWith(3107, foto, false, expect.stringMatching(/^ot-/))
    expect(api.subirAdjunto).toHaveBeenCalledWith(3107, video, true, expect.stringMatching(/^ot-/))
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
  })

  it('un error que reintentar no arregla queda con Reintentar y Descartar', async () => {
    vi.mocked(api.listarAdjuntos).mockResolvedValue({ ot: 3107, adjuntos: [] })
    vi.mocked(api.subirAdjunto).mockRejectedValue(new ApiClientError(400, 'OT_ADJUNTO_INVALIDO', 'No es una imagen'))
    const user = pintar()
    await user.type(screen.getByLabelText('Número de OT'), '3107')
    await user.upload(await screen.findByLabelText('Subir desde la galería'), new File(['x'], 'a.jpg', { type: 'image/jpeg' }))

    await screen.findByRole('button', { name: 'Reintentar' })
    expect(api.subirAdjunto).toHaveBeenCalledTimes(1)
    await user.click(screen.getByRole('button', { name: 'Descartar' }))
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
  })
})
