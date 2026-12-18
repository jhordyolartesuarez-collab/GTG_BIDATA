// Tanda B (2026-09-24): la caja de búsqueda vive en CatalogoPackingGrid --
// así aparece igual en FotosFuentesPage (dentro de AppShell) y en la
// plantilla en ventana propia (FotosFuentesPlantillaPage), sin duplicar
// nada. Filtro en el cliente sobre el catálogo ya cargado, sin distinguir
// mayúsculas ni tildes.
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CatalogoPackingGrid } from './CatalogoPackingGrid'
import * as api from '../../api/fotosFuentes'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')

function tarjeta(overrides: Partial<TarjetaCatalogo>): TarjetaCatalogo {
  return {
    modelo: 'MOD-A', sku: 'SKU-A', descripcion: 'Descripción A', excel_row: 1,
    tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'rojo',
    observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0, fotos_packing: 3,
    ...overrides,
  }
}

function renderGrid() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <CatalogoPackingGrid prefijo="P2026" numero="1" todos={false} onAbrir={vi.fn()} onVerTodos={vi.fn()} />
    </QueryClientProvider>,
  )
}

describe('CatalogoPackingGrid -- búsqueda por SKU, modelo o descripción (Tanda B)', () => {
  it('filtra por SKU, modelo y descripción, sin distinguir mayúsculas ni tildes', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        tarjeta({ modelo: 'BOMBÍN-1', sku: '1000', descripcion: 'Repuesto azul' }),
        tarjeta({ modelo: 'FILTRO-2', sku: '2000', descripcion: 'Aceite motor' }),
      ],
    })
    const user = userEvent.setup()
    renderGrid()

    await screen.findByText('BOMBÍN-1')
    screen.getByText('FILTRO-2')

    const buscador = screen.getByLabelText('Buscar en el catálogo')

    // Sin tildes ni mayúsculas, coincide igual por MODELO.
    await user.type(buscador, 'bombin')
    expect(screen.getByText('BOMBÍN-1')).toBeInTheDocument()
    expect(screen.queryByText('FILTRO-2')).not.toBeInTheDocument()

    // Por SKU.
    await user.clear(buscador)
    await user.type(buscador, '2000')
    expect(screen.getByText('FILTRO-2')).toBeInTheDocument()
    expect(screen.queryByText('BOMBÍN-1')).not.toBeInTheDocument()

    // Por descripción.
    await user.clear(buscador)
    await user.type(buscador, 'ACEITE')
    expect(screen.getByText('FILTRO-2')).toBeInTheDocument()
    expect(screen.queryByText('BOMBÍN-1')).not.toBeInTheDocument()
  })

  it('sin coincidencias muestra un mensaje en vez de una grilla vacía silenciosa', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [tarjeta({})] })
    const user = userEvent.setup()
    renderGrid()

    await screen.findByText('MOD-A')
    await user.type(screen.getByLabelText('Buscar en el catálogo'), 'NOEXISTE')

    expect(await screen.findByText('Sin resultados para "NOEXISTE".')).toBeInTheDocument()
    expect(screen.queryByText('MOD-A')).not.toBeInTheDocument()
  })

  it('con el catálogo vacío no muestra la caja de búsqueda', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [] })
    renderGrid()

    await screen.findByText('Sin modelos NEW en este packing.')
    expect(screen.queryByLabelText('Buscar en el catálogo')).not.toBeInTheDocument()
  })
})

describe('CatalogoPackingGrid -- pasarela de fotos y tiempo real (2026-10-12)', () => {
  it('pasa por todas las fotos de Llegó y de Referencia sin abrir la vista detallada', async () => {
    vi.mocked(api.fotoReferenciaUrl).mockImplementation((_m, _g, _v, _o, i = 0) => `ref-${i}`)
    vi.mocked(api.fotoLlegadaUrl).mockImplementation((_p, _n, _m, _g, _v, _o, i = 0) => `lle-${i}`)
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [tarjeta({
        tiene_referencia: true, tiene_llegada: true, referencia_v: '1', llegada_v: '1',
        referencia_vs: ['1', '2'], llegada_vs: ['1', '2', '3'],
      })],
    })
    const user = userEvent.setup()
    const { container } = renderGrid()
    await screen.findByText('MOD-A')

    expect(screen.getByText('1/3')).toBeInTheDocument()
    expect(screen.getByText('1/2')).toBeInTheDocument()
    const fotos = () => Array.from(container.querySelectorAll('img')).map((img) => img.getAttribute('src'))
    expect(fotos()).toEqual(['ref-0', 'lle-0'])

    await user.click(screen.getByRole('button', { name: 'Llegó: foto siguiente' }))
    await user.click(screen.getByRole('button', { name: 'Llegó: foto siguiente' }))
    expect(screen.getByText('3/3')).toBeInTheDocument()
    expect(fotos()).toEqual(['ref-0', 'lle-2'])
    await user.click(screen.getByRole('button', { name: 'Llegó: foto siguiente' }))  // da la vuelta
    expect(screen.getByText('1/3')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Referencia: foto anterior' }))
    expect(fotos()).toEqual(['ref-1', 'lle-0'])
  })

  it('la vista grande trae TODAS las fotos del modelo (Referencia y Llegó) y pasa con las flechas (2026-11-02)', async () => {
    vi.mocked(api.fotoReferenciaUrl).mockImplementation((_m, _g, _v, _o, i = 0) => `ref-${i}`)
    vi.mocked(api.fotoLlegadaUrl).mockImplementation((_p, _n, _m, _g, _v, _o, i = 0) => `lle-${i}`)
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [tarjeta({
        tiene_referencia: true, tiene_llegada: true, referencia_v: '1', llegada_v: '1',
        referencia_vs: ['1', '2'], llegada_vs: ['1', '2', '3'],
      })],
    })
    const user = userEvent.setup()
    renderGrid()
    await screen.findByText('MOD-A')

    await user.click(screen.getByRole('button', { name: /^Llegó\s*1\/3$/ }))
    const visor = screen.getByRole('dialog', { name: 'Vista previa de la foto' })
    expect(visor).toHaveTextContent('3 de 5')  // 2 de Referencia + la primera de Llegó
    await user.keyboard('{ArrowRight}')
    expect(visor).toHaveTextContent('4 de 5')
    await user.keyboard('{ArrowLeft}{ArrowLeft}{ArrowLeft}')
    expect(visor).toHaveTextContent('1 de 5')
  })

  it('con una sola foto no hay flechas, y avisa quién más está revisando el modelo', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [tarjeta({ tiene_llegada: true, llegada_v: '1' })] })
    vi.mocked(api.vivoPacking).mockResolvedValue({ firma: 'a', revisando: { 'MOD-A': ['LUIS'] } })
    renderGrid()
    await screen.findByText('MOD-A')

    expect(screen.queryByRole('button', { name: /foto siguiente/ })).not.toBeInTheDocument()
    expect(await screen.findByText(/Revisando ahora: LUIS/)).toBeInTheDocument()
  })
})

describe('CatalogoPackingGrid -- revisados como en la ventana propia (2026-12-18)', () => {
  it('con 3 fotos sigue pendiente hasta que se guarda la revisión; el resumen cuenta los revisados', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        tarjeta({ modelo: 'MOD-FOTOS', estado: 'verde', alli: 3 }),
        tarjeta({ modelo: 'MOD-VACIO' }),
        tarjeta({ modelo: 'MOD-OK', estado: 'verde', observaciones: { chips: [], texto: '', veredicto: 'CONFORME', revisado_por: 'ANA' } }),
      ],
    })
    renderGrid()
    expect(await screen.findByText('1 de 3 revisados')).toBeInTheDocument()
    expect(screen.getByText('PENDIENTE DE REVISIÓN')).toBeInTheDocument() // antes: «LISTO» por tener 3 fotos
    expect(screen.getByText('PENDIENTE DE REVISIÓN · SIN FUENTES')).toBeInTheDocument()
    expect(screen.getByText('✓ SIN OBSERVACIONES')).toBeInTheDocument()
    expect(screen.getByText('Revisó ANA')).toBeInTheDocument()
    expect(screen.queryByText('LISTO')).not.toBeInTheDocument()
  })
})

describe('CatalogoPackingGrid -- repuestos (2026-10-19)', () => {
  it('oculta los repuestos por defecto y "Incluir repuestos" pide mostrarlos', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [tarjeta({ modelo: 'MOD-A' }), tarjeta({ modelo: 'MOD-A-SP-1', es_repuesto: true })],
    })
    const onRepuestos = vi.fn()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <CatalogoPackingGrid prefijo="P2026" numero="1" todos onAbrir={vi.fn()} onVerTodos={vi.fn()} onRepuestos={onRepuestos} onHojas={vi.fn()} />
      </QueryClientProvider>,
    )

    await screen.findByText('MOD-A')
    expect(screen.queryByText('MOD-A-SP-1')).not.toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Incluir repuestos (1)' }))
    expect(onRepuestos).toHaveBeenCalledWith(true)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Solo repuestos (1)' }))
    expect(onRepuestos).toHaveBeenCalledWith('solo')
  })
})

describe('CatalogoPackingGrid -- observaciones a la vista (2026-11-28)', () => {
  const conObservacion = (modelo: string, chips: TarjetaCatalogo['observaciones']['chips'], evidencia?: TarjetaCatalogo['evidencia']) =>
    tarjeta({ modelo, observaciones: { chips, texto: '', veredicto: 'OBSERVACION' }, evidencia })

  it('la tarjeta muestra la evidencia con su área y «Solo observaciones» deja solo esas', async () => {
    vi.mocked(api.miniaturaUrl).mockImplementation((_p, _m, tipo, i) => `mini-${tipo}-${i}`)
    vi.mocked(api.fotoOriginalUrl).mockImplementation((_p, _m, tipo, i) => `orig-${tipo}-${i}`)
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        conObservacion('MOD-ID', ['Diferencia de Diseño (ID)'], { versiones: ['1', '2'], videos: 1 }),
        conObservacion('MOD-CAJA', ['Caja Rota (CCA)'], { versiones: [], videos: 0 }),
        tarjeta({ modelo: 'MOD-OK', observaciones: { chips: [], texto: '', veredicto: 'CONFORME' } }),
      ],
    })
    const user = userEvent.setup()
    const onHojas = vi.fn()
    const props = { prefijo: 'P2026', numero: '1', todos: false, onAbrir: vi.fn(), onVerTodos: vi.fn(), onHojas }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { rerender } = render(<QueryClientProvider client={client}><CatalogoPackingGrid {...props} /></QueryClientProvider>)
    // Los mismos filtros que la ventana propia, con cuántas hay de cada una.
    expect(await screen.findByRole('button', { name: 'Solo pendientes (0)' })).toBeInTheDocument()

    expect(await screen.findByText('⚠ EVIDENCIA 2 📷 · 1 🎥 · ID')).toBeInTheDocument()
    expect(screen.getByText('⚠ EVIDENCIA 0 📷 · CCA')).toBeInTheDocument()
    expect(screen.getByText('Sin fotos de evidencia')).toBeInTheDocument() // la observación sin pruebas salta a la vista

    await user.click(screen.getByRole('button', { name: 'Evidencia 2 de 2' }))
    expect(screen.getByRole('dialog', { name: 'Vista previa de la foto' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cerrar vista previa' }))

    await user.click(screen.getByRole('button', { name: '⚠ Solo observaciones (2)' }))
    expect(onHojas).toHaveBeenCalledWith('observaciones')
    rerender(<QueryClientProvider client={client}><CatalogoPackingGrid {...props} hojas="observaciones" /></QueryClientProvider>)
    expect(screen.getByText('MOD-ID')).toBeInTheDocument()
    expect(screen.getByText('MOD-CAJA')).toBeInTheDocument()
    expect(screen.queryByText('MOD-OK')).not.toBeInTheDocument()
  })

  it('el texto de la observación se lee en el recuadro de evidencia', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [tarjeta({ modelo: 'FD-266 D', evidencia: { versiones: [], videos: 0 }, observaciones: {
        chips: ['Diferencia de Diseño (ID)', 'Caja Rota (CCA)'], texto: 'Revisar con el proveedor', veredicto: 'OBSERVACION',
        detalles: { 'Diferencia de Diseño (ID)': 'Bolitas negras, la referencia es gris' },
      } })],
    })
    renderGrid()
    expect(await screen.findByText('Bolitas negras, la referencia es gris')).toBeInTheDocument()
    expect(screen.getByText('Bolitas negras, la referencia es gris').closest('p')?.textContent)
      .toBe('Diferencia de Diseño (ID): Bolitas negras, la referencia es gris')
    expect(screen.getByText('Revisar con el proveedor')).toBeInTheDocument()
  })
})
