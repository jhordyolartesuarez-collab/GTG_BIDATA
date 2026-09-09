import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { DashboardPage } from './DashboardPage'
import * as dashboardApi from '../../api/dashboard'
import type { DashboardComplete, PendingFilterDef } from '../../types/api'

vi.mock('../../api/dashboard')

/** Catálogo mínimo con un representante de cada grupo, para poder comprobar
 * que solo "seccion" se pinta como fila del dashboard. */
const CATALOGO: PendingFilterDef[] = [
  { id: 'medidas', etiqueta: 'Pendientes de Medidas', tooltip: 'Valor.2 vacío.',
    severidad: 'advertencia', grupo: 'seccion', alias_de: null },
  { id: 'avance_pendiente', etiqueta: 'AVANCE desactualizado', tooltip: 'No coincide.',
    severidad: 'advertencia', grupo: 'seccion', alias_de: null },
  { id: 'sin_especificaciones', etiqueta: 'Sin especificaciones', tooltip: 'Ninguna pareja completa.',
    severidad: 'error', grupo: 'campo_valor', alias_de: null },
  { id: 'vigente', etiqueta: 'VIGENTE', tooltip: 'CK vale VIGENTE.',
    severidad: 'estado', grupo: 'estado', alias_de: null },
]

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
      pendientes: {
        aplicacion: 0, recomendaciones: 0, observaciones: 0, accesorios: 0,
        medidas: 2735, peso: 0, empaque: 0, avance_pendiente: 12,
        especificaciones: 10, campo_sin_valor: 25, valor_sin_campo: 1,
        sin_especificaciones: 10, hueco_intermedio: 0, con_advertencias: 3,
        ft_web_no: 50, vigente: 7368, descontinuado: 203,
        completo: 7560, incompleto: 11, con_errores: 11,
      },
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
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue(CATALOGO)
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
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue(CATALOGO)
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
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue(CATALOGO)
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


// ---------------------------------------------------------------------------
// Objetivo A (2026-08-25): pulsar un indicador abre el listado YA FILTRADO.
// Antes, las siete filas de "Pendientes por sección" enlazaban a `/productos`
// sin ningún parámetro: navegaban al catálogo completo.
// ---------------------------------------------------------------------------
describe('DashboardPage — los indicadores aplican el filtro de verdad', () => {
  beforeEach(() => {
    vi.mocked(dashboardApi.completo).mockReset()
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue(CATALOGO)
  })

  it('ninguna fila de pendientes enlaza al listado sin filtrar', async () => {
    renderDashboard()
    const fila = await screen.findByRole('link', { name: /Pendientes de Medidas/ })
    const href = fila.getAttribute('href')!
    expect(href).toContain('pendiente=medidas')
    expect(href).not.toBe('/productos')
  })

  it('la cifra mostrada es la del mismo filtro que abre el enlace', async () => {
    renderDashboard()
    const fila = await screen.findByRole('link', { name: /Pendientes de Medidas/ })
    // 2735 = pendientes.medidas del resumen; el enlace filtra por ese mismo id.
    expect(fila).toHaveTextContent((2735).toLocaleString('es'))
    expect(fila.getAttribute('href')).toContain('pendiente=medidas')
  })

  it('marca el origen para poder volver al dashboard', async () => {
    renderDashboard()
    const fila = await screen.findByRole('link', { name: /Pendientes de Medidas/ })
    expect(fila.getAttribute('href')).toContain('origen=dashboard')
  })

  it('las tarjetas de estado siguen llevando su filtro', async () => {
    renderDashboard()
    await screen.findByText('Dashboard')
    const descontinuado = screen.getByRole('link', { name: /DESCONTINUADO/ })
    expect(descontinuado.getAttribute('href')).toContain('vigente_actual=DESCONTINUADO')
  })

  it('los subtipos de Campo/Valor NO vuelven como fila del dashboard', async () => {
    // Guarda de la unificación del 2026-08-13: existen como filtro, pero
    // listarlos aquí junto a "Errores Campo/Valor" contaría dos veces.
    renderDashboard()
    await screen.findByRole('link', { name: /Pendientes de Medidas/ })
    expect(screen.queryByRole('link', { name: /Sin especificaciones/ })).not.toBeInTheDocument()
  })

  it('si el catálogo falla lo dice, no deja la sección vacía en silencio', async () => {
    vi.mocked(dashboardApi.catalogoFiltros).mockRejectedValue(new Error('sin catálogo'))
    renderDashboard()
    await screen.findByText('Pendientes por sección')
    expect(await screen.findByText(/sin catálogo/i)).toBeInTheDocument()
  })
})

describe('DashboardPage -- sistema de movimiento (docs/GTG_BIDATA_MOTION_SYSTEM.md)', () => {
  beforeEach(() => {
    vi.mocked(dashboardApi.completo).mockReset()
    vi.mocked(dashboardApi.completo).mockResolvedValue(makeComplete())
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue(CATALOGO)
  })

  it('las tarjetas de estado son card-surface + interactive-card, y su contenedor tiene la entrada escalonada acotada', async () => {
    renderDashboard()
    const total = await screen.findByRole('link', { name: /Total de productos/ })
    const tarjeta = total.firstElementChild as HTMLElement
    expect(tarjeta).toHaveClass('card-surface')
    expect(tarjeta).toHaveClass('interactive-card')
    // El contenedor de la fila de tarjetas de estado usa el stagger acotado
    // (regla "no escalonar más de 8 elementos"), nunca uno por fila de tabla.
    expect(total.closest('.stagger-in')).not.toBeNull()
  })

  it('el panel de desglose de errores Campo/Valor es una tarjeta de tono error con entrada propia', async () => {
    renderDashboard()
    const user = (await import('@testing-library/user-event')).default.setup()
    await user.click(await screen.findByRole('button', { name: 'Ver desglose de errores Campo/Valor' }))
    const panel = (await screen.findByText('Desglose de errores Campo/Valor')).closest('.card-surface')
    expect(panel).not.toBeNull()
    expect(panel).toHaveClass('card-surface--error')
    expect(panel).toHaveClass('section-enter')
  })
})
