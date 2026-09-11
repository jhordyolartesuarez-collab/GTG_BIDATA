// ALTA DESDE ZK: solo se cubren aquí los estados BLOQUEADOS (no requieren
// montar ProductExcelGrid/AG Grid, que esta base de código prueba con
// Playwright, no Vitest -- ver AddProductsPage/EditGridPage, sin pruebas
// unitarias por el mismo motivo).
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { CreateFromZkPage } from './CreateFromZkPage'
import * as productsApi from '../../api/products'
import type { ZKIdentidadResultado } from '../../types/api'

vi.mock('../../api/products')
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'prueba', role: 'ADMINISTRADOR' } }) }))

function renderConQuery(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/productos/nuevo-desde-zk" element={<CreateFromZkPage />} />
          <Route path="/productos/editar" element={<div>EDITOR-DESTINO</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function resultado(parcial: Partial<ZKIdentidadResultado>): ZKIdentidadResultado {
  return { clasificacion: 'SOLO_EN_ZK_COINCIDENCIA_UNICA', mensaje: '', datos: null, total_coincidencias: null, ...parcial }
}

describe('CreateFromZkPage — estados bloqueados', () => {
  afterEach(() => vi.clearAllMocks())

  it('sin modelo/sku en la URL, muestra un error y no consulta nada', async () => {
    renderConQuery('/productos/nuevo-desde-zk')
    expect(await screen.findByText(/Falta "modelo" o "sku"/)).toBeInTheDocument()
    expect(productsApi.zkIdentidad).not.toHaveBeenCalled()
  })

  it('EXISTE_EN_BD: bloquea y ofrece ir al producto existente', async () => {
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue(
      resultado({ clasificacion: 'EXISTE_EN_BD', mensaje: 'El producto ya existe en BD_PRODUCTOS.' }),
    )
    renderConQuery('/productos/nuevo-desde-zk?modelo=EXISTE')

    expect(await screen.findByText('El producto ya existe en BD_PRODUCTOS.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Ver \/ editar "EXISTE"/ })).toHaveAttribute(
      'href',
      '/productos/editar?modelo=EXISTE',
    )
  })

  it('MODELO_AMBIGUO_EN_ZK: bloquea sin ofrecer crear', async () => {
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue(
      resultado({ clasificacion: 'MODELO_AMBIGUO_EN_ZK', mensaje: 'Aparece 2 veces en ZK.' }),
    )
    renderConQuery('/productos/nuevo-desde-zk?modelo=AMBIGUO')

    expect(await screen.findByText('Aparece 2 veces en ZK.')).toBeInTheDocument()
    expect(screen.queryByText('Nuevo producto desde ZK')).not.toBeInTheDocument()
  })

  it('MODELO_AMBIGUO_EN_ZK con candidatos: ofrece un selector por SKU, sin elegir ninguno', async () => {
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue(
      resultado({
        clasificacion: 'MODELO_AMBIGUO_EN_ZK',
        mensaje: 'El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.',
        total_coincidencias: 2,
        candidatos: [
          { sku: '28040', descripcion: 'CEPILLO DE BARRIDO P/BK-GS800Y-SP-001' },
          { sku: '28085', descripcion: 'CEPILLO DE BARRIDO P/BK-GS800Y' },
        ],
      }),
    )
    renderConQuery('/productos/nuevo-desde-zk?modelo=BK-GS800Y-SP-001')

    await screen.findByText('El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.')
    const link40 = screen.getByRole('link', { name: /SKU 28040/ })
    const link85 = screen.getByRole('link', { name: /SKU 28085/ })
    expect(link40).toHaveAttribute('href', '/productos/nuevo-desde-zk?sku=28040')
    expect(link85).toHaveAttribute('href', '/productos/nuevo-desde-zk?sku=28085')
    expect(screen.queryByText('Nuevo producto desde ZK')).not.toBeInTheDocument()
  })

  it('NO_EXISTE_EN_BD_NI_ZK: bloquea', async () => {
    vi.mocked(productsApi.zkIdentidad).mockResolvedValue(
      resultado({ clasificacion: 'NO_EXISTE_EN_BD_NI_ZK', mensaje: 'No existe en ningún lado.' }),
    )
    renderConQuery('/productos/nuevo-desde-zk?modelo=NOEXISTE')

    expect(await screen.findByText('No existe en ningún lado.')).toBeInTheDocument()
  })
})

describe('CreateFromZkPage — lote N>1 (T5), ninguno creable', () => {
  afterEach(() => vi.clearAllMocks())

  it('?modelo=A&modelo=B con A EXISTE_EN_BD y B ambiguo: lista los dos motivos, sin grilla', async () => {
    vi.mocked(productsApi.zkIdentidad).mockImplementation(async ({ modelo }) => {
      if (modelo === 'A') {
        return resultado({ clasificacion: 'EXISTE_EN_BD', mensaje: 'El producto ya existe en BD_PRODUCTOS.' })
      }
      return resultado({
        clasificacion: 'MODELO_AMBIGUO_EN_ZK',
        mensaje: 'El Modelo aparece 2 veces en ZK_ORDENAMIENTO.xlsx.',
        total_coincidencias: 2,
        candidatos: [{ sku: '999', descripcion: 'CANDIDATO ÚNICO' }],
      })
    })
    renderConQuery('/productos/nuevo-desde-zk?modelo=A&modelo=B')

    expect(await screen.findByText(/El producto ya existe en BD_PRODUCTOS\./)).toBeInTheDocument()
    expect(screen.getByText(/El Modelo aparece 2 veces en ZK_ORDENAMIENTO\.xlsx\./)).toBeInTheDocument()
    // A existe en BD: ofrece Ver/editar. B es ambiguo: NO (no existe en BD).
    expect(screen.getByRole('link', { name: /Ver \/ editar "A"/ })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Ver \/ editar "B"/ })).not.toBeInTheDocument()
    // Candidato de B: enlace de un solo SKU, sin elegir ninguno.
    expect(screen.getByRole('link', { name: /SKU 999/ })).toHaveAttribute(
      'href',
      '/productos/nuevo-desde-zk?sku=999',
    )
    // Sin grilla: ninguno de los dos se puede crear.
    expect(screen.queryByRole('button', { name: 'Generar auditoría previa' })).not.toBeInTheDocument()
    expect(screen.getByText('Ninguno de los 2 modelos se puede crear todavía:')).toBeInTheDocument()
  })
})
