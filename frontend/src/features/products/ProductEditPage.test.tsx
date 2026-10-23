// T4 del plan de conexión de pantallas: tras un guardado real (COMPLETED),
// el editor limpia el borrador del workspace, refresca el producto y ofrece
// "Siguiente producto →" o "← Volver" en vez de dejar al usuario sin salida.
// Sin AG Grid -- esta página no la usa, así que sirve Vitest.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, within, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ProductEditPage } from './ProductEditPage'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import * as dashboardApi from '../../api/dashboard'
import * as saveApi from '../../api/save'
import { clearSearchWorkspace, getSearchWorkspace, setSearchResults } from '../search/searchWorkspace'
import type { AuditPreviewResult } from '../../api/audit'
import type { BulkSearchResponse, Product, SingleSearchResult } from '../../types/api'

vi.mock('../../api/products')
vi.mock('../../api/audit')
vi.mock('../../api/dashboard')
vi.mock('../../api/save', async (importOriginal) => {
  const real = await importOriginal<typeof saveApi>()
  return { ...real, commit: vi.fn(), REAL_SAVE_ENABLED: true }
})
vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({ user: { username: 'qa', role: 'ADMINISTRADOR' } }),
}))

function producto(modelo: string, sku: string, descripcion: string): Product {
  return {
    excel_row: 5,
    modelo,
    sku,
    descripcion,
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

function singleResult(p: Product): SingleSearchResult {
  return {
    encontrado: true,
    producto: p,
    excel_row: p.excel_row,
    valor_original: String(p.modelo),
    valor_normalizado: String(p.modelo),
    tipo_coincidencia: 'MODELO',
    advertencias: [],
  }
}

/** Cada Modelo tiene su propia secuencia de respuestas (una por refetch);
 * la última se repite si se pide más veces de las previstas. */
function buscarPorModeloMock(secuencia: Record<string, Product[]>) {
  const indices: Record<string, number> = {}
  return async (modelo: string) => {
    const lista = secuencia[modelo] ?? []
    const i = indices[modelo] ?? 0
    indices[modelo] = i + 1
    return singleResult(lista[Math.min(i, lista.length - 1)])
  }
}

function bulkResponse(productos: Product[]): BulkSearchResponse {
  const resultados = productos.map((p, i) => ({
    posicion: i + 1,
    entrada_original: String(p.modelo),
    entrada_normalizada: String(p.modelo),
    estado: 'ENCONTRADO_POR_MODELO' as const,
    tipo_coincidencia: 'MODELO' as const,
    producto: p,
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

const PREVIEW_RESULT: AuditPreviewResult = {
  expiresAt: '2026-09-11T12:00:00',
  previewId: 'prev-edit-1',
  data: {
    modo: 'EDIT',
    resumen: {
      total_recibidos: 1, nuevos: 0, existentes: 1, modificados: 1, sin_cambios: 0,
      conflictivos: 0, duplicados: 0, invalidos: 0, bloqueantes: 0, advertencias: 0,
      celdas_modificadas: 1, celdas_borradas: 0, celdas_nuevas: 0, puede_guardarse: true,
    },
    detalle: [],
    manifest: {} as never,
  } as never,
}

function resultadoCommit(status: string) {
  return {
    success: status === 'COMPLETED',
    operation_id: 'op-1',
    preview_id: 'prev-edit-1',
    status,
    dry_run: false,
    write_enabled: true,
    original_modified: status === 'COMPLETED',
    backup_created: true,
    temporary_created: true,
    temporary_verified: true,
    replacement_performed: status === 'COMPLETED',
    rollback_performed: false,
    data: {},
    errors: status === 'COMPLETED' ? [] : ['algo no se completó'],
    warnings: [],
    transitions: [{ estado: status, timestamp: '2026-09-11T08:00:00', detalle: null }],
    started_at: '2026-09-11T07:59:00',
    finished_at: '2026-09-11T08:00:00',
  } as never
}

function renderPage(initialPath: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/productos/editar" element={<ProductEditPage />} />
          <Route path="/buscar" element={<div>BUSCAR-DESTINO</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function editarYGuardar(user: ReturnType<typeof userEvent.setup>, nuevaDescripcion: string) {
  const descripcion = await screen.findByLabelText('Descripción')
  await user.clear(descripcion)
  await user.type(descripcion, nuevaDescripcion)

  await user.click(screen.getByRole('button', { name: 'Generar auditoría previa' }))
  await screen.findByRole('heading', { name: /Auditoría previa/ })

  // Hay dos checkboxes en pantalla (el de dry-run y el de Guardar de verdad
  // en CommitPanel) -- se acota por el texto de confirmación del guardado real.
  await user.click(screen.getByRole('checkbox', { name: /He revisado la auditoría previa/ }))
  await user.type(screen.getByLabelText(/Escribe/), 'GUARDAR')
  await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))
}

describe('ProductEditPage — después de guardar (T4)', () => {
  beforeEach(() => {
    clearSearchWorkspace()
    vi.mocked(auditApi.previewEdit).mockResolvedValue(PREVIEW_RESULT)
  })
  afterEach(() => {
    clearSearchWorkspace()
    vi.clearAllMocks()
  })

  it('tras COMPLETED: "Guardado ✓", 0 cambio(s) sin guardar, y el modelo sale de cambiosLocales', async () => {
    const original = producto('241208', '10006', 'DESCRIPCION ORIGINAL')
    const guardado = producto('241208', '10006', 'DESCRIPCION EDITADA')
    vi.mocked(productsApi.buscarPorModelo).mockImplementation(
      buscarPorModeloMock({ '241208': [original, guardado] }),
    )
    vi.mocked(saveApi.commit).mockResolvedValue(resultadoCommit('COMPLETED'))

    const user = userEvent.setup()
    renderPage('/productos/editar?modelo=241208')
    await editarYGuardar(user, 'DESCRIPCION EDITADA')

    const aviso = await screen.findByRole('status')
    expect(within(aviso).getByText('Guardado ✓')).toBeInTheDocument()
    expect(within(aviso).getByRole('button', { name: '← Volver' })).toBeInTheDocument()
    expect(within(aviso).queryByRole('button', { name: /Siguiente producto/ })).not.toBeInTheDocument()

    await waitFor(() => expect(screen.getByText('0 cambio(s) sin guardar')).toBeInTheDocument())
    expect(getSearchWorkspace().cambiosLocales['241208']).toBeUndefined()
  })

  it('con un workspace de 2 resultados: "Siguiente producto →" abre el segundo tras guardar', async () => {
    const original = producto('241208', '10006', 'DESCRIPCION ORIGINAL')
    const guardado = producto('241208', '10006', 'DESCRIPCION EDITADA')
    const segundo = producto('SEGUNDO', '20007', 'OTRO PRODUCTO')
    vi.mocked(productsApi.buscarPorModelo).mockImplementation(
      buscarPorModeloMock({ '241208': [original, guardado], SEGUNDO: [segundo] }),
    )
    vi.mocked(saveApi.commit).mockResolvedValue(resultadoCommit('COMPLETED'))
    setSearchResults('241208\nSEGUNDO', 'modelo', bulkResponse([original, segundo]))

    const user = userEvent.setup()
    renderPage('/productos/editar?modelo=241208')
    await screen.findByText('Producto 1 de 2')
    await editarYGuardar(user, 'DESCRIPCION EDITADA')

    const aviso = await screen.findByRole('status')
    const siguienteBtn = within(aviso).getByRole('button', { name: 'Siguiente producto →' })
    await user.click(siguienteBtn)

    expect(await screen.findByRole('heading', { name: 'SEGUNDO' })).toBeInTheDocument()
    expect(screen.getByText('Producto 2 de 2')).toBeInTheDocument()
    // No re-guardó el borrador del producto recién guardado al navegar.
    expect(getSearchWorkspace().cambiosLocales['241208']).toBeUndefined()
  })

  it('con FILE_IN_USE: no aparece "Guardado ✓" y la edición sigue como "1 cambio(s) sin guardar"', async () => {
    const original = producto('241208', '10006', 'DESCRIPCION ORIGINAL')
    vi.mocked(productsApi.buscarPorModelo).mockImplementation(buscarPorModeloMock({ '241208': [original] }))
    vi.mocked(saveApi.commit).mockResolvedValue(resultadoCommit('FILE_IN_USE'))

    const user = userEvent.setup()
    renderPage('/productos/editar?modelo=241208')
    await editarYGuardar(user, 'DESCRIPCION EDITADA')

    expect(await screen.findByText('FILE_IN_USE')).toBeInTheDocument()
    expect(screen.queryByText('Guardado ✓')).not.toBeInTheDocument()
    expect(screen.getByText('1 cambio(s) sin guardar')).toBeInTheDocument()
  })

  it('"Guardar borrador" no audita ni guarda de verdad: solo queda en cambiosLocales', async () => {
    const original = producto('241208', '10006', 'DESCRIPCION ORIGINAL')
    vi.mocked(productsApi.buscarPorModelo).mockImplementation(buscarPorModeloMock({ '241208': [original] }))

    const user = userEvent.setup()
    renderPage('/productos/editar?modelo=241208')
    const descripcion = await screen.findByLabelText('Descripción')
    await user.clear(descripcion)
    await user.type(descripcion, 'DESCRIPCION EN BORRADOR')

    await user.click(screen.getByRole('button', { name: 'Guardar borrador' }))

    expect(await screen.findByText('Borrador guardado ✓')).toBeInTheDocument()
    expect(auditApi.previewEdit).not.toHaveBeenCalled()
    expect(saveApi.commit).not.toHaveBeenCalled()
    expect(getSearchWorkspace().cambiosLocales['241208']?.descripcion).toBe('DESCRIPCION EN BORRADOR')
    expect(getSearchWorkspace().cambiosLocalesInfo['241208']?.origen).toBe('Ficha individual')
  })
})

describe('ProductEditPage — enlace al historial (T9)', () => {
  beforeEach(() => {
    clearSearchWorkspace()
  })
  afterEach(() => {
    clearSearchWorkspace()
    vi.clearAllMocks()
  })

  it('ofrece "Historial de este producto" con el Modelo como filtro', async () => {
    vi.mocked(productsApi.buscarPorModelo).mockImplementation(
      buscarPorModeloMock({ '241208': [producto('241208', '10006', 'DESCRIPCION')] }),
    )

    renderPage('/productos/editar?modelo=241208')

    const link = await screen.findByRole('link', { name: 'Historial de este producto' })
    expect(link).toHaveAttribute('href', '/historial?modelo=241208')
  })
})

describe('ProductEditPage — "Llévame a corregirlo" de la mascota (fase 2)', () => {
  afterEach(() => vi.clearAllMocks())

  it('con ?pendiente=peso abre la sección, enfoca Valor.3 y lo deja marcado para la mascota', async () => {
    const p = producto('241208', '10006', 'DESCRIPCION')
    p.caracteristicas = [1, 2, 3].map((numero) => ({ numero, carac_header: `Carac${numero}`, valor_header: `Valor.${numero}`, carac: 'x', valor: '' }))
    vi.mocked(productsApi.buscarPorModelo).mockImplementation(buscarPorModeloMock({ '241208': [p] }))
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue([
      { id: 'peso', etiqueta: 'Pendientes de Peso', tooltip: 'Valor.3 (peso) está vacío.', severidad: 'advertencia',
        grupo: 'seccion', alias_de: null, campo_editor: 'valorpunto3' },
    ])

    renderPage('/productos/editar?modelo=241208&pendiente=peso')

    const campo = await screen.findByLabelText('Valor.3')
    await waitFor(() => expect(campo).toHaveFocus())
    expect(campo.closest('details')).toHaveAttribute('open')
    expect(campo.dataset.mascotaAviso).toBe('Aquí: Pendientes de Peso')
    expect(campo.dataset.mascotaDetalle).toBe('Valor.3 (peso) está vacío.')
  })
})
