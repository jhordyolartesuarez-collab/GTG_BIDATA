// Búsqueda automática mientras se escribe (fase 2026-08-13). Cubre lo que
// pide el encargo: filtra sin pulsar Buscar, respeta el debounce, ignora
// respuestas obsoletas, funciona al borrar y al pegar, y respeta el selector
// Modelo/SKU.
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { SearchPage } from './SearchPage'
import * as productsApi from '../../api/products'
import type { PagedProductList, ProductListItem } from '../../types/api'

vi.mock('../../api/products')
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'prueba', role: 'ADMINISTRADOR' } }) }))

function item(modelo: string, sku: string): ProductListItem {
  return {
    excel_row: 2, modelo, sku, descripcion: `Descripción de ${modelo}`, marca: 'TILER',
    familia: null, subfamilia: null, l_negocio: 'MAQUINARIA', n_orden: '1',
    avance_actual: null, vigente_actual: 'VIGENTE', ft_web_actual: 'SI',
    tiene_errores_campo_valor: false,
  }
}

function pagina(items: ProductListItem[]): PagedProductList {
  return { items, page: 1, page_size: 25, total_items: items.length, total_pages: 1 }
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <SearchPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('SearchPage — búsqueda automática', () => {
  beforeEach(() => {
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([item('241208', '10006')]))
  })
  afterEach(() => {
    vi.clearAllMocks()
  })

  it('filtra sin pulsar ningún botón Buscar', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), '241208')

    await waitFor(() => expect(screen.getByText('241208')).toBeInTheDocument())
    expect(productsApi.listarProductos).toHaveBeenCalled()
    // El botón obligatorio ya no existe en la búsqueda individual.
    expect(screen.queryByRole('button', { name: /^Buscar$/ })).not.toBeInTheDocument()
  })

  it('no consulta con menos del mínimo de caracteres', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), '2')

    await new Promise((r) => setTimeout(r, 450))
    expect(productsApi.listarProductos).not.toHaveBeenCalled()
  })

  it('aplica debounce: escribir varios caracteres no dispara una consulta por tecla', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), '241208')
    await waitFor(() => expect(productsApi.listarProductos).toHaveBeenCalled())

    // 6 pulsaciones -> muy por debajo de 6 consultas (sin debounce serían 5,
    // una por cada término de longitud >= 2).
    expect(vi.mocked(productsApi.listarProductos).mock.calls.length).toBeLessThan(4)
  })

  it('respeta el selector: busca por SKU cuando se elige SKU', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.selectOptions(screen.getByLabelText('Buscar por'), 'sku')
    await user.type(screen.getByLabelText('Valor a buscar'), '10006')

    await waitFor(() => expect(productsApi.listarProductos).toHaveBeenCalled())
    const params = vi.mocked(productsApi.listarProductos).mock.calls.at(-1)![0]
    expect(params.q_campo).toBe('sku')
    expect(params.q).toBe('10006')
  })

  it('busca por Modelo por defecto', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), '241208')

    await waitFor(() => expect(productsApi.listarProductos).toHaveBeenCalled())
    expect(vi.mocked(productsApi.listarProductos).mock.calls.at(-1)![0].q_campo).toBe('modelo')
  })

  it('funciona al borrar: vuelve a consultar con el término más corto', async () => {
    const user = userEvent.setup()
    renderPage()
    const input = screen.getByLabelText('Valor a buscar')

    await user.type(input, '241208')
    await waitFor(() => expect(productsApi.listarProductos).toHaveBeenCalled())
    await user.clear(input)
    await user.type(input, '2412')

    await waitFor(() =>
      expect(vi.mocked(productsApi.listarProductos).mock.calls.at(-1)![0].q).toBe('2412'),
    )
  })

  it('funciona al pegar', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.click(screen.getByLabelText('Valor a buscar'))
    await user.paste('241208')

    await waitFor(() =>
      expect(vi.mocked(productsApi.listarProductos).mock.calls.at(-1)![0].q).toBe('241208'),
    )
  })

  it('una respuesta lenta de un término anterior no sobrescribe la del término actual', async () => {
    const user = userEvent.setup()
    // La primera consulta tarda mucho más que la segunda: sin aislamiento por
    // clave, su resultado llegaría después y pisaría al más reciente.
    vi.mocked(productsApi.listarProductos).mockImplementation(async (params) => {
      if (params.q === '2412') {
        await new Promise((r) => setTimeout(r, 300))
        return pagina([item('VIEJO-2412', '111')])
      }
      return pagina([item('241208', '10006')])
    })

    renderPage()
    const input = screen.getByLabelText('Valor a buscar')
    await user.type(input, '2412')
    await user.type(input, '08')

    await waitFor(() => expect(screen.getByText('241208')).toBeInTheDocument())
    // Se espera a que la respuesta lenta ya haya llegado y se comprueba que
    // no reemplazó a la vigente.
    await new Promise((r) => setTimeout(r, 400))
    expect(screen.queryByText('VIEJO-2412')).not.toBeInTheDocument()
    expect(screen.getByText('241208')).toBeInTheDocument()
  })

  it('maneja el caso de cero resultados', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([]))
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), 'XYZNOEXISTE')

    await waitFor(() => expect(screen.getByText(/No se encontró ningún producto/i)).toBeInTheDocument())
  })

  it('el selector Modelo/SKU es accesible por teclado y tiene nombre', () => {
    renderPage()
    const selector = screen.getByLabelText('Buscar por')
    expect(selector.tagName).toBe('SELECT')
    expect(selector).toBeEnabled()
    // Acotado a ESTE selector: el de búsqueda masiva tiene sus propias
    // opciones Modelo/SKU y una consulta global encontraría ambas.
    const opciones = within(selector).getAllByRole('option').map((o) => o.textContent)
    expect(opciones).toEqual(['Modelo', 'SKU'])
  })
})
