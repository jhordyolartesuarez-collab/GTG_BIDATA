import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { DashboardPage } from './DashboardPage'
import * as dashboardApi from '../../api/dashboard'
import type { DashboardComplete } from '../../types/api'

vi.mock('../../api/dashboard')

function makeComplete(overrides: Partial<DashboardComplete> = {}): DashboardComplete {
  return {
    summary: {
      total_productos: 7571,
      productos_completos: 7560,
      productos_pendientes: 11,
      ft_web_actual_si: 100,
      ft_web_actual_no: 50,
      ft_web_propuesto_si: 100,
      ft_web_propuesto_no: 50,
      vigente: 7368,
      descontinuado: 203,
      vigente_no_determinado: 0,
      productos_con_errores_campo_valor: 11,
      total_incidencias_campo_valor: 26,
      pendientes_aplicacion: 0,
      pendientes_recomendaciones: 0,
      pendientes_observaciones: 0,
      pendientes_accesorios: 0,
      pendientes_medidas: 0,
      pendientes_peso: 0,
      pendientes_empaque: 0,
    },
    por_marca: [],
    por_familia: [],
    por_subfamilia: [],
    por_linea_negocio: [],
    metadata: {
      generated_at: '2026-08-06T12:00:00Z',
      calc_ms: 3900,
      cached: false,
      xlsm_fingerprint: 'abc123abc123',
      zk_fingerprint: 'def456def456',
    },
    ...overrides,
  }
}

function renderDashboard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.mocked(dashboardApi.completo).mockReset()
  })

  it('hace una sola llamada consolidada al montar', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
    renderDashboard()
    await screen.findByText('Dashboard')
    expect(dashboardApi.completo).toHaveBeenCalledTimes(1)
  })

  it('muestra el total de productos y la hora de última actualización', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
    renderDashboard()
    expect(await screen.findByText((7571).toLocaleString('es'))).toBeInTheDocument()
    expect(screen.getByText(/Última actualización:/)).toBeInTheDocument()
  })

  it('el botón Reintentar vuelve a pedir los datos', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
    renderDashboard()
    await screen.findByText('Dashboard')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(dashboardApi.completo).toHaveBeenCalledTimes(2)
  })

  it('muestra un banner de error con opción de reintentar si falla', async () => {
    vi.mocked(dashboardApi.completo).mockRejectedValue(new Error('fallo de red'))
    renderDashboard()
    expect(await screen.findByRole('button', { name: /reintentar/i })).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Indicadores unificados (fase 2026-08-13). "Errores Campo/Valor" es UNO solo
// y cuenta productos únicos; los indicadores ambiguos desaparecieron.
// ---------------------------------------------------------------------------
describe('DashboardPage — indicadores unificados', () => {
  beforeEach(() => {
    vi.mocked(dashboardApi.completo).mockReset()
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
  })

  it('ya no muestra los indicadores retirados', async () => {
    renderDashboard()
    await screen.findByText('Dashboard')

    expect(screen.queryByText(/AVANCE propuesto/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/completitud/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Sin especificaciones/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/huecos intermedios/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Total errores Campo\/Valor/i)).not.toBeInTheDocument()
  })

  it('muestra un único indicador de errores, contando productos', async () => {
    renderDashboard()
    expect(await screen.findByText(/Errores Campo\/Valor \(productos\)/i)).toBeInTheDocument()
  })

  it('muestra completos y pendientes con la definición nueva', async () => {
    renderDashboard()
    await screen.findByText('Dashboard')
    expect(screen.getByText('Completos:')).toBeInTheDocument()
    expect(screen.getByText('Pendientes:')).toBeInTheDocument()
  })

  it('las agrupaciones muestran cantidad Y porcentaje, completos y pendientes', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(
      makeComplete({
        por_marca: [
          { nombre: 'MARCA X', total: 100, completos: 75, pendientes: 25, porcentaje_completo: 75, porcentaje_pendiente: 25 },
        ],
      }),
    )
    renderDashboard()
    await screen.findByText('MARCA X')
    expect(screen.getByText('75 (75%)')).toBeInTheDocument()
    expect(screen.getByText('25 (25%)')).toBeInTheDocument()
  })

  it('el desglose muestra incidencias sin sumarlas como productos', async () => {
    vi.mocked(dashboardApi.detalleCampoValor).mockResolvedValue({
      total_productos_afectados: 2,
      total_incidencias: 5,
      por_tipo: { FIELD_WITHOUT_VALUE: 3, INTERMEDIATE_PAIR_GAP: 2 },
      tipo_filtrado: null,
      productos: [
        {
          modelo: 'M1', sku: '1', excel_row: 2, descripcion: null, marca: null, familia: null,
          l_negocio: null, cantidad_incidencias: 4, tipos: ['FIELD_WITHOUT_VALUE'],
          incidencias: [
            { tipo: 'FIELD_WITHOUT_VALUE', numero_pareja: 3, columna_campo: 'Campo3', columna_valor: 'Valor3', mensaje: 'x' },
          ],
        },
      ],
    })
    const user = userEvent.setup()
    renderDashboard()
    await screen.findByText('Dashboard')

    await user.click(screen.getByRole('button', { name: /Ver desglose/i }))

    expect(await screen.findByText(/2\s*$/, { selector: 'strong' })).toBeInTheDocument()
    expect(screen.getByText(/incidencia\(s\) en total/i)).toBeInTheDocument()
    // La pareja y las columnas exactas son visibles en el detalle.
    expect(screen.getByText(/pareja 3 \(Campo3\/Valor3\)/i)).toBeInTheDocument()
  })

  it('el desglose permite filtrar por tipo de error', async () => {
    vi.mocked(dashboardApi.detalleCampoValor).mockResolvedValue({
      total_productos_afectados: 2, total_incidencias: 5,
      por_tipo: { FIELD_WITHOUT_VALUE: 3, INTERMEDIATE_PAIR_GAP: 2 },
      tipo_filtrado: null, productos: [],
    })
    const user = userEvent.setup()
    renderDashboard()
    await screen.findByText('Dashboard')
    await user.click(screen.getByRole('button', { name: /Ver desglose/i }))

    const filtro = await screen.findByLabelText(/Filtrar por tipo/i)
    await user.selectOptions(filtro, 'INTERMEDIATE_PAIR_GAP')

    expect(dashboardApi.detalleCampoValor).toHaveBeenCalledWith('INTERMEDIATE_PAIR_GAP', expect.anything())
  })
})


// ---------------------------------------------------------------------------
// stale-while-revalidate (fase 2026-08-13): nunca una pantalla vacía si hay
// datos válidos anteriores, y nunca se oculta que están desactualizados.
// ---------------------------------------------------------------------------
describe('DashboardPage — datos anteriores mientras se recalcula', () => {
  beforeEach(() => {
    vi.mocked(dashboardApi.completo).mockReset()
  })

  it('muestra "Actualizando datos…" y los datos anteriores cuando el servidor recalcula', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(
      makeComplete({
        metadata: {
          generated_at: '2026-08-13T12:00:00Z', calc_ms: 4100, cached: true,
          xlsm_fingerprint: 'abc123abc123', zk_fingerprint: 'def456def456',
          stale: true, actualizando: true, persistido: true,
        },
      }),
    )
    renderDashboard()
    // Se espera a que termine la carga inicial: LoadingBlock también usa
    // role="status" y ganaría la consulta.
    await screen.findByText('Dashboard')

    expect(screen.getByRole('status')).toHaveTextContent(/Actualizando datos/i)
    expect(screen.getByRole('status')).toHaveTextContent(/últimos datos válidos/i)
    // Y los indicadores siguen visibles: nunca una pantalla vacía.
    expect(screen.getByText((7571).toLocaleString('es'))).toBeInTheDocument()
  })

  it('no muestra el aviso cuando los datos están al día', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
    renderDashboard()
    await screen.findByText('Dashboard')
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('distingue "comprobando" de "datos anteriores"', async () => {
    vi.mocked(dashboardApi.completo).mockResolvedValue(
      makeComplete({
        metadata: {
          generated_at: '2026-08-13T12:00:00Z', calc_ms: 4100, cached: true,
          xlsm_fingerprint: 'abc123abc123', zk_fingerprint: 'def456def456',
          stale: false, actualizando: true, persistido: true,
        },
      }),
    )
    renderDashboard()
    await screen.findByText('Dashboard')
    expect(screen.getByRole('status')).toHaveTextContent(/sigan al día/i)
  })
})
