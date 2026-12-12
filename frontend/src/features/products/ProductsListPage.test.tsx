// "Revisar uno por uno" (T3 del plan de conexión de pantallas): mismo
// conjunto que "Editar en grilla", pero abre el primer producto en el editor
// en vez de la grilla. Sin AG Grid -- esta página no la usa, así que sirve
// Vitest (convención del repo: las páginas CON grilla van por Playwright).
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ProductsListPage } from './ProductsListPage'
import * as productsApi from '../../api/products'
import * as dashboardApi from '../../api/dashboard'
import { clearSearchWorkspace } from '../search/searchWorkspace'
import type { BulkSearchResponse, PagedProductList, Product, ProductListItem } from '../../types/api'

vi.mock('../../api/products')
vi.mock('../../api/dashboard')

function item(modelo: string, sku: string): ProductListItem {
  return {
    excel_row: 2, modelo, sku, descripcion: `Descripción de ${modelo}`, marca: 'TILER',
    familia: null, subfamilia: null, l_negocio: 'MAQUINARIA', n_orden: '1',
    avance_actual: null, vigente_actual: 'VIGENTE', ft_web_actual: 'SI',
    tiene_errores_campo_valor: false, banderas: [],
  }
}

function pagina(items: ProductListItem[]): PagedProductList {
  return { items, page: 1, page_size: 25, total_items: items.length, total_pages: 1 }
}

function producto(modelo: string, sku: string): Product {
  return {
    excel_row: 5, modelo, sku, descripcion: `Descripción de ${modelo}`, marca: 'TILER',
    codigo_familia: null, familia: null, codigo_subfamilia: null, subfamilia: null,
    l_negocio: 'MAQUINARIA', orden: '1', aplicacion: '', recomendaciones: '', observaciones: '',
    especificaciones: [], caracteristicas: [], n_orden: '1', avance_actual: null,
    vigente_actual: 'VIGENTE', ft_web_actual: 'SI', columnas_originales: {},
  }
}

function bulkResponse(modelos: [string, string][]): BulkSearchResponse {
  const resultados = modelos.map(([modelo, sku], i) => ({
    posicion: i + 1,
    entrada_original: modelo,
    entrada_normalizada: modelo,
    estado: 'ENCONTRADO_POR_MODELO' as const,
    tipo_coincidencia: 'MODELO' as const,
    producto: producto(modelo, sku),
    mensaje: null,
  }))
  return {
    total_recibido: resultados.length,
    total_validas: resultados.length,
    total_encontrado: resultados.length,
    total_no_encontrado: 0,
    total_duplicado: 0,
    total_ambiguo: 0,
    total_invalida: 0,
    resultados,
    tiempo_procesamiento_ms: 5,
  }
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/productos']}>
        <Routes>
          <Route path="/productos" element={<ProductsListPage />} />
          <Route path="/productos/editar" element={<div>EDITOR-DESTINO</div>} />
          <Route path="/productos-grilla" element={<div>GRILLA-DESTINO</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ProductsListPage — Revisar uno por uno / Editar en grilla', () => {
  beforeEach(() => {
    clearSearchWorkspace()
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue([])
    vi.mocked(productsApi.opcionesFiltro).mockResolvedValue({
      marcas: [], familias: [], subfamilias: [], lineas_negocio: [],
    })
    vi.mocked(productsApi.listarProductos).mockResolvedValue(
      pagina([item('241208', '10006'), item('SEGUNDO', '20007')]),
    )
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue(
      bulkResponse([
        ['241208', '10006'],
        ['SEGUNDO', '20007'],
      ]),
    )
  })
  afterEach(() => {
    clearSearchWorkspace()
    vi.clearAllMocks()
  })

  it('"Revisar uno por uno" navega al editor con el primer Modelo encontrado', async () => {
    const user = userEvent.setup()
    renderPage()

    const boton = await screen.findByRole('button', { name: 'Revisar uno por uno (2)' })
    await user.click(boton)

    expect(await screen.findByText('EDITOR-DESTINO')).toBeInTheDocument()
    expect(productsApi.busquedaMasiva).toHaveBeenCalledWith({ textoPegado: '241208\nSEGUNDO', tipo: 'modelo' })
  })

  it('"Editar resultados en grilla" sigue navegando a la grilla (mismo destino de siempre)', async () => {
    const user = userEvent.setup()
    renderPage()

    const boton = await screen.findByRole('button', { name: 'Editar resultados en grilla (2)' })
    await user.click(boton)

    expect(await screen.findByText('GRILLA-DESTINO')).toBeInTheDocument()
  })

  it('busca al escribir, sin botón: una consulta al parar, y quitar el filtro limpia el campo', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByRole('button', { name: 'Revisar uno por uno (2)' })
    vi.mocked(productsApi.listarProductos).mockClear()

    const campo = screen.getByRole('searchbox', { name: 'Buscar dentro de resultados' })
    expect(screen.queryByRole('button', { name: 'Buscar' })).not.toBeInTheDocument()
    await user.type(campo, 'taladro')
    await waitFor(() => expect(productsApi.listarProductos).toHaveBeenCalledTimes(1))
    expect(vi.mocked(productsApi.listarProductos).mock.calls[0][0]).toMatchObject({ q: 'taladro', page: 1 })

    await user.click(await screen.findByRole('button', { name: /Texto: taladro/ }))
    await waitFor(() => expect(campo).toHaveValue(''))
  })

  it('la fila con un error que se corrige a mano le dice a la mascota adónde llevar (fase 2)', async () => {
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue([
      { id: 'con_errores', etiqueta: 'Con errores', tooltip: 'x', severidad: 'error', grupo: 'estado', alias_de: null, campo_editor: null },
      { id: 'campo_sin_valor', etiqueta: 'Campo sin Valor', tooltip: 'Alguna columna Campo tiene contenido y su Valor está vacío.',
        severidad: 'error', grupo: 'campo_valor', alias_de: null, campo_editor: 'campo1' },
    ])
    vi.mocked(productsApi.listarProductos).mockResolvedValue(
      pagina([{ ...item('A/1', '1'), banderas: ['con_errores', 'campo_sin_valor'] }, item('SANO', '2')]),
    )
    const { container } = renderPage()
    await screen.findAllByText('A/1')
    const marcadas = await vi.waitFor(() => {
      const filas = container.querySelectorAll<HTMLElement>('tr[data-mascota-aviso]')
      expect(filas).toHaveLength(1)
      return filas
    })
    expect(marcadas[0].dataset.mascotaAviso).toBe('A/1: Campo sin Valor')
    expect(marcadas[0].dataset.mascotaIr).toBe('/productos/editar?modelo=A%2F1&pendiente=campo_sin_valor')
  })
})
