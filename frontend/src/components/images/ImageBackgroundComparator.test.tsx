import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ImageBackgroundComparator } from './ImageBackgroundComparator'
import * as imagesApi from '../../api/images'
import type { ImageBackgroundState } from '../../api/images'

vi.mock('../../api/images', async () => {
  const actual = await vi.importActual<typeof import('../../api/images')>('../../api/images')
  return { ...actual, obtenerEstadoFondo: vi.fn(), analizarFondo: vi.fn(), decidirFondo: vi.fn() }
})

function estado(overrides: Partial<ImageBackgroundState> = {}): ImageBackgroundState {
  return {
    sku: '24928',
    carpeta: 'safari',
    clasificacion: 'UNIFORM_BACKGROUND',
    metodo: 'FLOOD_FILL_UNIFORME',
    tiene_derivado: true,
    hash_original_corto: 'ABC123',
    hash_derivado_corto: 'DEF456',
    estado_revision: 'PENDIENTE_REVISION',
    creado_at: '2026-08-29T10:00:00Z',
    usuario: 'JOLARTE',
    revisado_por: null,
    revisado_at: null,
    ...overrides,
  }
}

function renderComparator(sku = '24928') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ImageBackgroundComparator sku={sku} />
    </QueryClientProvider>,
  )
}

describe('ImageBackgroundComparator', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('sin análisis previo, invita a analizar y no muestra el comparador', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(
      estado({ creado_at: null, tiene_derivado: false, estado_revision: null }),
    )
    renderComparator()
    expect(await screen.findByText(/Todavía no se analizó el fondo/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analizar fondo' })).toBeInTheDocument()
  })

  it('con derivado pendiente, muestra Original/Procesada y las 4 acciones', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(estado())
    renderComparator()

    expect(await screen.findByText('Fondo de color uniforme')).toBeInTheDocument()
    expect(screen.getByText('Pendiente de revisión')).toBeInTheDocument()
    expect(screen.getByText('Original')).toBeInTheDocument()
    expect(screen.getByText('Procesada (candidata)')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Aprobar' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Rechazar' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Regenerar' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Usar original' })).toBeInTheDocument()
  })

  it('sin variante candidata (fondo complejo), no ofrece Aprobar/Rechazar -- solo Usar original/Regenerar', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(
      estado({ clasificacion: 'COMPLEX_BACKGROUND', metodo: 'NINGUNO', tiene_derivado: false, hash_derivado_corto: null }),
    )
    renderComparator()

    expect(await screen.findByText(/Sin variante candidata/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Aprobar' })).not.toBeInTheDocument()
    expect(screen.queryByText('Original')).not.toBeInTheDocument()
  })

  it('"Analizar fondo" invoca analizarFondo con force=false la primera vez', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(
      estado({ creado_at: null, tiene_derivado: false, estado_revision: null }),
    )
    vi.mocked(imagesApi.analizarFondo).mockResolvedValue(estado())
    const user = userEvent.setup()
    renderComparator()

    await user.click(await screen.findByRole('button', { name: 'Analizar fondo' }))
    expect(imagesApi.analizarFondo).toHaveBeenCalledWith('24928', { lNegocio: undefined, force: false })
  })

  it('"Aprobar" llama a decidirFondo con APROBADA', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(estado())
    vi.mocked(imagesApi.decidirFondo).mockResolvedValue(estado({ estado_revision: 'APROBADA' }))
    const user = userEvent.setup()
    renderComparator()

    await user.click(await screen.findByRole('button', { name: 'Aprobar' }))
    expect(imagesApi.decidirFondo).toHaveBeenCalledWith('24928', 'APROBADA')
  })

  it('"Rechazar" llama a decidirFondo con RECHAZADA', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(estado())
    vi.mocked(imagesApi.decidirFondo).mockResolvedValue(estado({ estado_revision: 'RECHAZADA' }))
    const user = userEvent.setup()
    renderComparator()

    await user.click(await screen.findByRole('button', { name: 'Rechazar' }))
    expect(imagesApi.decidirFondo).toHaveBeenCalledWith('24928', 'RECHAZADA')
  })

  it('"Regenerar" reanaliza con force=true', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(estado())
    vi.mocked(imagesApi.analizarFondo).mockResolvedValue(estado())
    const user = userEvent.setup()
    renderComparator()

    await user.click(await screen.findByRole('button', { name: 'Regenerar' }))
    expect(imagesApi.analizarFondo).toHaveBeenCalledWith('24928', { lNegocio: undefined, force: true })
  })

  it('ya aprobada, el botón Aprobar se deshabilita (no se puede aprobar dos veces sin efecto)', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(estado({ estado_revision: 'APROBADA' }))
    renderComparator()
    expect(await screen.findByRole('button', { name: 'Aprobar' })).toBeDisabled()
  })

  it('el toggle de fondo claro/oscuro cambia la clase del marco de comparación', async () => {
    vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue(estado())
    const user = userEvent.setup()
    renderComparator()
    await screen.findByText('Original')

    const marcos = document.querySelectorAll('.img-comparator-frame')
    expect(marcos[0]).toHaveClass('img-comparator-frame--oscuro') // por defecto

    await user.click(screen.getByRole('radio', { name: 'Fondo claro' }))
    await waitFor(() => {
      expect(document.querySelectorAll('.img-comparator-frame')[0]).toHaveClass('img-comparator-frame--claro')
    })
  })
})
