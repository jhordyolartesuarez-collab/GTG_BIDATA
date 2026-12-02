import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MisAvisosPage } from './MisAvisosPage'
import * as api from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'

vi.mock('../../api/misAvisos')
let role = 'ADMINISTRADOR'
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'ANA', role } }) }))

const DATOS: api.MisAvisos = {
  preferencias: { packing: 'TODOS', almacen: true, administracion: true, ocultar_texto: false },
  silenciados: [{ chat: 'packing:P2026-88', nombre: 'Packing P2026-88', enlace: '/fotos-fuentes/plantilla?x=1', hasta: 'SIEMPRE' }],
  foto: null,
}

function abrir() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><MisAvisosPage /></MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('MisAvisosPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    role = 'ADMINISTRADOR'
    vi.mocked(api.obtener).mockResolvedValue(DATOS)
    vi.mocked(api.fotos).mockResolvedValue({ fotos: {} })
  })

  it('cada cambio se guarda solo y manda únicamente lo que cambió', async () => {
    const user = userEvent.setup()
    vi.mocked(api.guardar).mockImplementation(async (c) => ({ preferencias: { ...DATOS.preferencias, ...c } }))
    abrir()
    await user.selectOptions(await screen.findByLabelText('Chats de los packings'), 'PARTICIPO')
    expect(vi.mocked(api.guardar).mock.calls[0][0]).toEqual({ packing: 'PARTICIPO' })
    await waitFor(() => expect(screen.getByLabelText('Chats de los packings')).toHaveValue('PARTICIPO'))
    await user.click(screen.getByLabelText(/Esconder el texto/))
    expect(vi.mocked(api.guardar).mock.calls[1][0]).toEqual({ ocultar_texto: true })
    expect(await screen.findByText('Guardado.')).toBeInTheDocument()
  })

  it('si no se pudo guardar lo dice y la casilla queda como estaba', async () => {
    const user = userEvent.setup()
    vi.mocked(api.guardar).mockRejectedValue(new ApiClientError(500, 'X', 'falló'))
    abrir()
    await user.click(await screen.findByLabelText(/Solicitudes de repuestos/))
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
    expect(screen.getByLabelText(/Solicitudes de repuestos/)).toBeChecked()
    expect(screen.queryByText('Guardado.')).not.toBeInTheDocument()
  })

  it('un solicitante no ve lo que nunca le llega', async () => {
    role = 'SOLICITANTE'
    abrir()
    expect(await screen.findByLabelText(/Solicitudes de repuestos/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Chats de los packings')).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Administración/)).not.toBeInTheDocument()
  })

  it('quita un silencio y sube la foto', async () => {
    const user = userEvent.setup()
    vi.mocked(api.silenciar).mockResolvedValue({ silenciado_hasta: null, leido_hasta: 0 })
    vi.mocked(api.subirFoto).mockResolvedValue({ foto: '/api/mis-avisos/foto/ANA?v=1' })
    abrir()
    await user.click(await screen.findByRole('button', { name: 'Volver a recibir avisos de Packing P2026-88' }))
    expect(api.silenciar).toHaveBeenCalledWith('packing:P2026-88', null)
    const foto = new File(['x'], 'yo.jpg', { type: 'image/jpeg' })
    await user.upload(screen.getByLabelText('Poner foto'), foto)
    await waitFor(() => expect(api.subirFoto).toHaveBeenCalledWith(foto))
  })

  it('con el servidor viejo explica que falta reiniciarlo', async () => {
    vi.mocked(api.obtener).mockRejectedValue(new ApiClientError(404, 'HTTP_404', 'no'))
    abrir()
    expect(await screen.findByText('Falta reiniciar el servidor')).toBeInTheDocument()
  })
})
