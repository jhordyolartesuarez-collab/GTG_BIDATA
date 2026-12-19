// Búsqueda automática mientras se escribe (fase 2026-08-13). Cubre lo que
// pide el encargo: filtra sin pulsar Buscar, respeta el debounce, ignora
// respuestas obsoletas, funciona al borrar y al pegar, y respeta el selector
// Modelo/SKU.
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { SearchPage } from './SearchPage'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import * as saveApi from '../../api/save'
import { useAuth } from '../auth/AuthContext'
import { clearSearchWorkspace, saveLocalChanges } from '../search/searchWorkspace'
import type { BulkSearchResponse, PagedProductList, Product, ProductListItem, ZKIdentidadResultado } from '../../types/api'

vi.mock('../../api/products')
vi.mock('../../api/audit')
vi.mock('../../api/save', async (original) => ({ ...(await original<typeof saveApi>()), REAL_SAVE_ENABLED: true, commit: vi.fn() }))
vi.mock('../auth/AuthContext', () => ({ useAuth: vi.fn() }))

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

beforeEach(() => {
  vi.mocked(useAuth).mockReturnValue({
    user: { username: 'prueba', role: 'ADMINISTRADOR' },
    loading: false,
    login: vi.fn(),
    logout: vi.fn(),
  })
})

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

// Con destinos reales para comprobar a dónde navega Enter (Tanda 5) --
// mismo patrón que CreateFromZkPage.test.tsx.
function renderPageConRutas() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/buscar']}>
        <Routes>
          <Route path="/buscar" element={<SearchPage />} />
          <Route path="/productos/editar" element={<div>EDITOR-DESTINO</div>} />
          <Route path="/ficha" element={<div>FICHA-DESTINO</div>} />
        </Routes>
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

  it('es automático: el mismo cuadro busca por Modelo o por SKU sin que el usuario elija', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), '10006')

    await waitFor(() => expect(productsApi.listarProductos).toHaveBeenCalled())
    const params = vi.mocked(productsApi.listarProductos).mock.calls.at(-1)![0]
    expect(params.q_campo).toBe('auto')
    expect(params.q).toBe('10006')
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

    await waitFor(() => expect(screen.getByText(/No se encontró en BD_PRODUCTOS/i)).toBeInTheDocument())
  })

  it('ya no pide elegir Modelo o SKU en la búsqueda individual', () => {
    renderPage()
    expect(screen.queryByLabelText('Buscar por')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Valor a buscar')).toHaveAttribute('placeholder', 'Modelo o SKU, ej. 241208')
  })

  it('con un solo resultado, Enter abre el editor (Tanda 5: facilidad de uso)', async () => {
    renderPageConRutas()
    const user = userEvent.setup()
    const input = screen.getByLabelText('Valor a buscar')

    await user.type(input, '241208')
    await screen.findByText('241208')
    await user.keyboard('{Enter}')

    expect(await screen.findByText('EDITOR-DESTINO')).toBeInTheDocument()
  })

  it('con un término recién tipeado que todavía no se resolvió (debounce/consulta en curso), Enter NO navega a un resultado de la búsqueda anterior', async () => {
    renderPageConRutas()
    const user = userEvent.setup()
    const input = screen.getByLabelText('Valor a buscar')

    // Deja que la primera búsqueda resuelva y muestre su resultado.
    await user.type(input, '241208')
    await screen.findByText('241208')

    // Cambia el término y aprieta Enter DE INMEDIATO -- ni el debounce
    // (300 ms) ni la consulta nueva alcanzaron a resolver todavía, así que
    // `items` sigue siendo el resultado de "241208" (placeholderData).
    await user.clear(input)
    await user.type(input, '999999')
    await user.keyboard('{Enter}')

    expect(screen.queryByText('EDITOR-DESTINO')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Valor a buscar')).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Selección + exportar + "Editar resultados en grilla" desde la búsqueda
// masiva (secciones 9-13 del encargo). El workspace es un store fuera de
// React (searchWorkspace.ts) -- se limpia antes/después de cada prueba para
// que no sobreviva entre casos.
// ---------------------------------------------------------------------------
function producto(modelo: string, sku: string): Product {
  return {
    excel_row: 5,
    modelo,
    sku,
    descripcion: `Descripción de ${modelo}`,
    marca: 'TILER',
    codigo_familia: null,
    familia: null,
    codigo_subfamilia: null,
    subfamilia: null,
    l_negocio: 'MAQUINARIA',
    orden: '1',
    aplicacion: '',
    recomendaciones: '',
    observaciones: '',
    especificaciones: [],
    caracteristicas: [],
    n_orden: '1',
    avance_actual: null,
    vigente_actual: 'VIGENTE',
    ft_web_actual: 'SI',
    columnas_originales: {},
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

function renderPageConGrilla() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/buscar']}>
        <Routes>
          <Route path="/buscar" element={<SearchPage />} />
          <Route path="/productos-grilla" element={<div>GRILLA-DESTINO</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function buscarMasivamente(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByPlaceholderText(/^241208/), '241208\n10006')
  await user.click(screen.getByRole('button', { name: 'Filtrar' }))
  await screen.findByRole('button', { name: 'Marcar los 2 encontrados' })
}

describe('SearchPage — búsqueda masiva: selección, exportar, editar en grilla', () => {
  beforeEach(() => {
    clearSearchWorkspace()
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

  it('"Marcar los N encontrados" selecciona todos, y el conteo se refleja en las acciones', async () => {
    const user = userEvent.setup()
    renderPageConGrilla()
    await buscarMasivamente(user)

    await user.click(screen.getByRole('button', { name: 'Marcar los 2 encontrados' }))

    expect(screen.getByText('2 marcado(s) · se conservan al abrir un producto y volver')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Exportar seleccionados (2)' })).toBeEnabled()
  })

  it('marcar una fila individual actualiza el conteo, y "Desmarcar todo" lo vacía', async () => {
    const user = userEvent.setup()
    renderPageConGrilla()
    await buscarMasivamente(user)

    await user.click(screen.getByLabelText('Seleccionar 241208'))
    expect(screen.getByText('1 marcado(s) · se conservan al abrir un producto y volver')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Desmarcar todo' }))
    expect(screen.getByText('0 marcado(s) · se conservan al abrir un producto y volver')).toBeInTheDocument()
  })

  it('"Editar resultados en grilla" navega a la grilla con el conteo de encontrados', async () => {
    const user = userEvent.setup()
    renderPageConGrilla()
    await buscarMasivamente(user)

    await user.click(screen.getByRole('button', { name: 'Editar resultados en grilla (2)' }))

    expect(await screen.findByText('GRILLA-DESTINO')).toBeInTheDocument()
  })

  it('"Exportar todos los encontrados" no se ofrece desde la búsqueda masiva (no hay filtro real, solo una lista pegada)', async () => {
    const user = userEvent.setup()
    renderPageConGrilla()
    await buscarMasivamente(user)

    expect(screen.getByRole('button', { name: /Exportar todos los encontrados/ })).toBeDisabled()
  })
})

// ---------------------------------------------------------------------------
// ALTA DESDE ZK (encargo "CREAR PRODUCTO DESDE ZK CUANDO NO EXISTE EN
// BD_PRODUCTOS"): la búsqueda individual y la masiva ofrecen "Crear desde ZK"
// solo cuando BD_PRODUCTOS no tiene nada y ZK sí, con una única coincidencia.
// ---------------------------------------------------------------------------
function zkUnico(datos: Record<string, string | null>): ZKIdentidadResultado {
  return { clasificacion: 'SOLO_EN_ZK_COINCIDENCIA_UNICA', mensaje: 'Se encontró en ZK.', datos, total_coincidencias: null }
}

function zkBloqueado(clasificacion: ZKIdentidadResultado['clasificacion'], mensaje: string): ZKIdentidadResultado {
  return { clasificacion, mensaje, datos: null, total_coincidencias: null }
}

describe('SearchPage — ALTA DESDE ZK, búsqueda individual', () => {
  afterEach(() => {
    vi.clearAllMocks()
  })

  it('ofrece "Crear desde ZK" cuando BD no tiene nada pero ZK sí (coincidencia única)', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([]))
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue(
      zkUnico({ modelo: 'NUEVO241', sku: '999', descripcion: 'AMOLADORA NUEVA' }),
    )
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), 'NUEVO241')

    const link = await screen.findByRole('link', { name: 'Crear desde ZK' })
    expect(link).toHaveAttribute('href', '/productos/nuevo-desde-zk?modelo=NUEVO241')
    expect(screen.getByText('AMOLADORA NUEVA')).toBeInTheDocument()
  })

  it('no ofrece "Crear desde ZK" cuando el Modelo es ambiguo en ZK', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([]))
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue(
      zkBloqueado('MODELO_AMBIGUO_EN_ZK', 'El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.'),
    )
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), 'AMBIGUO')

    await screen.findByText('El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.')
    expect(screen.queryByRole('link', { name: 'Crear desde ZK' })).not.toBeInTheDocument()
  })

  it('Modelo ambiguo CON candidatos: ofrece un selector por SKU en vez de solo el mensaje', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([]))
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue({
      clasificacion: 'MODELO_AMBIGUO_EN_ZK',
      mensaje: 'El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.',
      datos: null,
      total_coincidencias: 2,
      candidatos: [
        { sku: '28040', descripcion: 'CEPILLO DE BARRIDO P/BK-GS800Y-SP-001' },
        { sku: '28085', descripcion: 'CEPILLO DE BARRIDO P/BK-GS800Y' },
      ],
    })
    renderPage()

    await user.type(screen.getByLabelText('Valor a buscar'), 'BK-GS800Y-SP-001')

    await screen.findByText('El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.')
    expect(screen.getByRole('link', { name: /SKU 28040/ })).toHaveAttribute(
      'href', '/productos/nuevo-desde-zk?sku=28040',
    )
    expect(screen.getByRole('link', { name: /SKU 28085/ })).toHaveAttribute(
      'href', '/productos/nuevo-desde-zk?sku=28085',
    )
    expect(screen.queryByRole('link', { name: 'Crear desde ZK' })).not.toBeInTheDocument()
  })
})

describe('SearchPage — ALTA DESDE ZK, búsqueda masiva', () => {
  beforeEach(() => {
    clearSearchWorkspace()
  })
  afterEach(() => {
    clearSearchWorkspace()
    vi.clearAllMocks()
  })

  it('marca "Solo en ZK" y ofrece "Crear desde ZK" para una entrada no encontrada en BD', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
      total_recibido: 1, total_validas: 1, total_encontrado: 0, total_no_encontrado: 1,
      total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
      resultados: [{
        posicion: 1, entrada_original: 'NUEVO241', entrada_normalizada: 'NUEVO241',
        estado: 'NO_ENCONTRADO', tipo_coincidencia: null, producto: null, mensaje: null,
        zk: zkUnico({ modelo: 'NUEVO241', sku: '999' }),
      }],
    })
    renderPageConGrilla()

    await user.type(screen.getByPlaceholderText(/^241208/), 'NUEVO241')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))

    expect(await screen.findByText('Solo en ZK')).toBeInTheDocument()
    const link = screen.getByRole('link', { name: 'Crear desde ZK' })
    expect(link).toHaveAttribute('href', '/productos/nuevo-desde-zk?modelo=NUEVO241')
  })

  // T7 del plan de conexión de pantallas: además del enlace por fila (arriba),
  // un botón en lote para crear TODOS los "Solo en ZK" de la búsqueda masiva
  // de una vez -- CreateFromZkPage ya acepta N modelos desde T5.
  it('"Crear los N Solo en ZK en un lote" agrupa todos los modelos únicos de ZK', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
      total_recibido: 3, total_validas: 3, total_encontrado: 1, total_no_encontrado: 2,
      total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
      resultados: [
        {
          posicion: 1, entrada_original: '241208', entrada_normalizada: '241208',
          estado: 'ENCONTRADO_POR_MODELO', tipo_coincidencia: 'MODELO', producto: producto('241208', '10006'),
          mensaje: null,
        },
        {
          posicion: 2, entrada_original: 'NUEVO241', entrada_normalizada: 'NUEVO241',
          estado: 'NO_ENCONTRADO', tipo_coincidencia: null, producto: null, mensaje: null,
          zk: zkUnico({ modelo: 'NUEVO241', sku: '999' }),
        },
        {
          posicion: 3, entrada_original: 'NUEVO242', entrada_normalizada: 'NUEVO242',
          estado: 'NO_ENCONTRADO', tipo_coincidencia: null, producto: null, mensaje: null,
          zk: zkUnico({ modelo: 'NUEVO242', sku: '998' }),
        },
      ],
    })
    renderPageConGrilla()

    await user.type(screen.getByPlaceholderText(/^241208/), '241208\nNUEVO241\nNUEVO242')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))

    const link = await screen.findByRole('link', { name: `Crear los 2 "Solo en ZK" en un lote` })
    expect(link).toHaveAttribute('href', '/productos/nuevo-desde-zk?modelo=NUEVO241&modelo=NUEVO242')

    // Marcarlos de un clic deja listo "Exportar seleccionados" (el exportador los busca en ZK).
    await user.click(screen.getByRole('button', { name: 'Marcar los 2 "Solo en ZK"' }))
    expect(screen.getByRole('checkbox', { name: 'Seleccionar NUEVO241' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Seleccionar NUEVO242' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Seleccionar 241208' })).not.toBeChecked()
  })

  it('un candidato "Solo en ZK" se marca igual que uno encontrado, y viaja en la MISMA exportación', async () => {
    const user = userEvent.setup()
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
      total_recibido: 2, total_validas: 2, total_encontrado: 1, total_no_encontrado: 1,
      total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
      resultados: [
        {
          posicion: 1, entrada_original: '241208', entrada_normalizada: '241208',
          estado: 'ENCONTRADO_POR_MODELO', tipo_coincidencia: 'MODELO', producto: producto('241208', '10006'),
          mensaje: null,
        },
        {
          posicion: 2, entrada_original: 'NUEVO241', entrada_normalizada: 'NUEVO241',
          estado: 'NO_ENCONTRADO', tipo_coincidencia: null, producto: null, mensaje: null,
          zk: zkUnico({ modelo: 'NUEVO241', sku: '999' }),
        },
      ],
    })

    renderPageConGrilla()
    await user.type(screen.getByPlaceholderText(/^241208/), '241208\nNUEVO241')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))

    await user.click(await screen.findByLabelText('Seleccionar 241208'))
    await user.click(screen.getByLabelText('Seleccionar NUEVO241'))

    expect(screen.getByText('2 marcado(s) · se conservan al abrir un producto y volver')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Exportar seleccionados (2)' })).toBeEnabled()
  })
})

// "Borradores acumulados de ficha" (2026-09-18): la bandeja de pendientes ya
// no depende de tener una búsqueda activa -- antes desaparecía sin resultados
// en pantalla, aunque hubiera cambios locales sin auditar de otra búsqueda.
describe('SearchPage — pendientes de auditar, sin búsqueda activa', () => {
  afterEach(() => {
    clearSearchWorkspace()
    vi.clearAllMocks()
  })

  it('el panel de pendientes aparece aunque no haya ninguna búsqueda activa en pantalla', async () => {
    saveLocalChanges('241208', { modelo: '241208', descripcion: 'nueva' }, 'Fichas TOGroup')
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Pendientes de auditar (1)' })).toBeInTheDocument()
    expect(screen.getByText('241208')).toBeInTheDocument()
    expect(screen.getByText(/Fichas TOGroup/)).toBeInTheDocument()
  })

  it('sin cambios locales, el panel no se muestra', () => {
    renderPage()
    expect(screen.queryByText(/Pendientes de auditar/)).not.toBeInTheDocument()
  })

  it('no es todo o nada: destildar uno lo saca de la auditoría sin descartarlo; "Descartar" sí lo saca de la lista', async () => {
    saveLocalChanges('241208', { modelo: '241208' })
    saveLocalChanges('SEGUNDO', { modelo: 'SEGUNDO' })
    const user = userEvent.setup()
    renderPage()

    await screen.findByRole('heading', { name: 'Pendientes de auditar (2)' })
    expect(screen.getByRole('button', { name: 'Auditar los 2 cambio(s) seleccionados' })).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: /241208/ }))
    expect(screen.getByRole('button', { name: 'Auditar los 1 cambio(s) seleccionados' })).toBeInTheDocument()
    expect(screen.getByText('1 de 2 seleccionados')).toBeInTheDocument()

    const fila241208 = screen.getByText('241208').closest('li')!
    await user.click(within(fila241208).getByRole('button', { name: 'Descartar' }))

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Pendientes de auditar (1)' })).toBeInTheDocument())
    expect(screen.queryByText('241208')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Auditar los 1 cambio(s) seleccionados' })).toBeInTheDocument()
  })

  it('tras guardar solo descarta lo auditado: un borrador que llegó después sigue pendiente', async () => {
    const detalle = (i: number, modelo: string) => ({
      indice_original: i, modelo, sku: modelo, clasificacion: 'EXISTENTE', excel_row: i, n_orden_actual: null,
      n_orden_propuesto: null, cambios: [], errores: [], advertencias: [], avance_actual: null, avance_propuesto: null,
      vigente_actual: null, vigente_propuesto: null, ft_web_actual: null, ft_web_propuesto: null, puede_guardarse: true,
    })
    vi.mocked(auditApi.previewEdit).mockResolvedValue({
      previewId: 'p1', expiresAt: '',
      data: { modo: 'EDIT', detalle: [detalle(1, 'AUDITADO')], manifest: {}, resumen: { total_recibidos: 1, celdas_modificadas: 1, puede_guardarse: true } },
    } as never)
    vi.mocked(saveApi.commit).mockResolvedValue({ status: 'COMPLETED', errors: [], warnings: [], transitions: [] } as never)
    saveLocalChanges('AUDITADO', { modelo: 'AUDITADO' })
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Auditar los 1 cambio(s) seleccionados' }))
    await screen.findByRole('heading', { name: 'Guardado real' })
    act(() => saveLocalChanges('LLEGO_DESPUES', { modelo: 'LLEGO_DESPUES' }))

    await user.click(screen.getByRole('checkbox', { name: /He revisado la auditoría previa/ }))
    await user.type(screen.getByLabelText(/para habilitar el botón/), 'GUARDAR')
    await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Pendientes de auditar (1)' })).toBeInTheDocument())
    expect(screen.getByText('LLEGO_DESPUES')).toBeInTheDocument()
    expect(screen.queryByText('AUDITADO')).not.toBeInTheDocument()
  })
})

describe('SearchPage — CONTROL_CALIDAD (Tanda A: solo lectura)', () => {
  beforeEach(() => {
    vi.mocked(useAuth).mockReturnValue({
      user: { username: 'calidad', role: 'CONTROL_CALIDAD' },
      loading: false,
      login: vi.fn(),
      logout: vi.fn(),
    })
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([item('241208', '10006')]))
  })

  afterEach(() => {
    clearSearchWorkspace()
    vi.clearAllMocks()
  })

  it('enlaza a la ficha de solo lectura ("Ver ficha"), nunca al editor, y no ofrece búsqueda masiva ni pendientes de auditar', async () => {
    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Valor a buscar'), '241208')

    const enlace = await screen.findByRole('link', { name: 'Ver ficha' })
    expect(enlace).toHaveAttribute('href', expect.stringContaining('/ficha?modelo=241208'))
    expect(screen.queryByRole('link', { name: 'Ver / editar detalle' })).not.toBeInTheDocument()
    expect(screen.queryByText('Búsqueda masiva por Modelo/SKU')).not.toBeInTheDocument()
  })

  it('nunca consulta ZK (alta desde ZK es una vía de escritura fuera de su alcance)', async () => {
    vi.mocked(productsApi.listarProductos).mockResolvedValue(pagina([]))
    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Valor a buscar'), 'NOEXISTE')

    await screen.findByText('No se encontró en BD_PRODUCTOS')
    expect(productsApi.zkIdentidad).not.toHaveBeenCalled()
  })

  it('con un solo resultado, Enter abre la ficha de solo lectura, no el editor (Tanda 5)', async () => {
    renderPageConRutas()
    const user = userEvent.setup()
    const input = screen.getByLabelText('Valor a buscar')

    await user.type(input, '241208')
    await screen.findByText('241208')
    await user.keyboard('{Enter}')

    expect(await screen.findByText('FICHA-DESTINO')).toBeInTheDocument()
  })
})
