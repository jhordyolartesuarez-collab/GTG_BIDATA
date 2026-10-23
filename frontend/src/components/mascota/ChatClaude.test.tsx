import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ChatClaude } from './ChatClaude'
import * as claudeApi from '../../api/mascotaClaude'
import * as productsApi from '../../api/products'
import { clearSearchWorkspace, getSearchWorkspace, saveLocalChanges } from '../../features/search/searchWorkspace'
import type { Product } from '../../types/api'

vi.mock('../../api/mascotaClaude', async (original) => ({
  ...(await original<typeof claudeApi>()),
  estado: vi.fn(), abrirSesion: vi.fn(), turno: vi.fn(),
}))
vi.mock('../../api/products')
vi.mock('../../api/drafts')

const producto = {
  excel_row: 5, modelo: 'TEST-1', sku: '1', descripcion: 'Licuadora', marca: 'M', codigo_familia: null, familia: null,
  codigo_subfamilia: null, subfamilia: null, l_negocio: null, orden: '1', aplicacion: '', recomendaciones: '',
  observaciones: '', especificaciones: [], n_orden: '1', avance_actual: null, vigente_actual: 'VIGENTE',
  ft_web_actual: 'SI', columnas_originales: {},
  caracteristicas: [{ numero: 3, carac_header: 'Carac3', valor_header: 'Valor.3', carac: 'Peso', valor: '' }],
} as Product

function pintar(onTrabajando = vi.fn(), onAcciones = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<ChatClaude onCerrar={vi.fn()} onTrabajando={onTrabajando} onAcciones={onAcciones} />} />
          <Route path="/productos/editar" element={<div>EDITOR</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return onTrabajando
}

describe('ChatClaude (modo Claude, fase 3A)', () => {
  beforeEach(() => {
    sessionStorage.clear()
    clearSearchWorkspace()
    vi.mocked(claudeApi.estado).mockResolvedValue({ disponible: true, motivo: null })
    vi.mocked(claudeApi.abrirSesion).mockResolvedValue({ sesion: 'tok', expira_en_segundos: 1800 })
    vi.mocked(productsApi.buscarPorModelo).mockResolvedValue({
      encontrado: true, producto, excel_row: 5, valor_original: 'TEST-1', valor_normalizado: 'TEST-1',
      tipo_coincidencia: 'MODELO', advertencias: [],
    })
  })
  afterEach(() => vi.clearAllMocks())

  it('si el servidor lo tiene apagado, lo dice y no pide contraseña', async () => {
    vi.mocked(claudeApi.estado).mockResolvedValue({ disponible: false, motivo: 'El modo Claude está apagado en el servidor.' })
    pintar()
    expect(await screen.findByText('El modo Claude está apagado en el servidor.')).toBeInTheDocument()
    expect(screen.queryByLabelText(/contraseña/)).toBeNull()
  })

  it('pide la contraseña, conversa con avance y la propuesta va al borrador del editor sin pisar lo que había', async () => {
    const user = userEvent.setup()
    // Un borrador previo de ese producto, sin guardar: debe sobrevivir.
    saveLocalChanges('TEST-1', { descripcion: 'Licuadora 1.5 L', valorpunto3: '' })
    vi.mocked(claudeApi.turno).mockImplementation(async (_datos, alAvanzar) => {
      alAvanzar('Buscando TEST-1…')
      return {
        conversacion: 'c1', respuesta: 'Te propongo el peso.', acciones: [],
        propuestas: [{ id: 'P1', modelo: 'TEST-1', motivo: 'Falta el peso.',
          cambios: [{ campo: 'valorpunto3', etiqueta: 'Valor.3', antes: '', despues: '2.5 kg' }] }],
      }
    })
    const onTrabajando = pintar()

    await user.type(await screen.findByLabelText(/contraseña/), 'Clave-Larga-1')
    await user.click(screen.getByRole('button', { name: 'Abrir' }))
    await user.type(await screen.findByLabelText('Mensaje para Claude'), '¿Qué le falta a TEST-1?{Enter}')

    expect(await screen.findByText('Te propongo el peso.')).toBeInTheDocument()
    expect(onTrabajando).toHaveBeenCalledWith('Buscando TEST-1…')
    expect(onTrabajando).toHaveBeenLastCalledWith(null)

    await user.click(screen.getByRole('button', { name: 'Revisar en el editor' }))
    expect(await screen.findByText('EDITOR')).toBeInTheDocument()
    expect(getSearchWorkspace().cambiosLocales['TEST-1']).toEqual({ descripcion: 'Licuadora 1.5 L', valorpunto3: '2.5 kg' })
  })

  it('si la sesión venció vuelve a pedir la contraseña y no pierde lo escrito', async () => {
    const user = userEvent.setup()
    const { ApiClientError } = await import('../../api/client')
    vi.mocked(claudeApi.turno).mockRejectedValue(
      new ApiClientError(400, claudeApi.CODIGO_SESION, 'La sesión del modo Claude venció. Vuelve a escribir tu contraseña.'),
    )
    pintar()
    await user.type(await screen.findByLabelText(/contraseña/), 'Clave-Larga-1')
    await user.click(screen.getByRole('button', { name: 'Abrir' }))
    await user.type(await screen.findByLabelText('Mensaje para Claude'), 'hola{Enter}')

    expect(await screen.findByLabelText(/contraseña/)).toBeInTheDocument()
    expect(JSON.parse(sessionStorage.getItem('gtg_mascota_claude_chat') ?? '{}').borrador).toBe('hola')
  })
})

describe('ChatClaude interactúa con el sistema', () => {
  beforeEach(() => {
    sessionStorage.clear()
    vi.mocked(claudeApi.estado).mockResolvedValue({ disponible: true, motivo: null })
    vi.mocked(claudeApi.abrirSesion).mockResolvedValue({ sesion: 'tok', expira_en_segundos: 1800 })
  })
  afterEach(() => vi.clearAllMocks())

  it('manda lo que se ve en pantalla y, al terminar, pasa las acciones a la mascota', async () => {
    const user = userEvent.setup()
    const ruta = '/fotos-fuentes?modo=packing&prefijo=P2026&numero=88'
    vi.mocked(claudeApi.turno).mockResolvedValue({
      conversacion: 'c1', respuesta: 'Te llevo al packing P2026-88.', propuestas: [],
      acciones: [{ tipo: 'navegar', ruta }],
    })
    const onTrabajando = vi.fn()
    const onAcciones = vi.fn()
    pintar(onTrabajando, onAcciones)
    await user.type(await screen.findByLabelText(/contraseña/), 'Clave-Larga-1')
    await user.click(screen.getByRole('button', { name: 'Abrir' }))
    await user.type(await screen.findByLabelText('Mensaje para Claude'), 'llévame al control packing del 88{Enter}')

    expect(await screen.findByText('Te llevo al packing P2026-88.')).toBeInTheDocument()
    const datos = vi.mocked(claudeApi.turno).mock.calls[0][0]
    expect(datos.pantalla.ruta).toBe('/')
    expect(onAcciones).toHaveBeenCalledWith([{ tipo: 'navegar', ruta }])
    // primero guarda la laptop, después guía
    expect(onTrabajando.mock.invocationCallOrder.at(-1)!).toBeLessThan(onAcciones.mock.invocationCallOrder[0])
  })
})
