import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ReconciliationCenterPage, ReconciliationWizardPage } from './ReconciliationPage'
import * as api from '../../api/reconciliation'
import type { Classification, ReconciliationDiagnosis } from '../../types/api'

vi.mock('../../api/reconciliation')

const OP = '650a52b352cf4d0f8bae1665b237ca25'

function diagnostico(overrides: Partial<ReconciliationDiagnosis> = {}): ReconciliationDiagnosis {
  return {
    operation_id: OP,
    operation_id_corto: '650a52b3',
    referencia_soporte: '650A52B3',
    batch_id: OP,
    preview_id: 'prev-1',
    usuario: 'JOLARTE',
    modo: 'EDIT',
    inicio: '2026-08-24T10:51:16',
    fin: '2026-08-24T10:51:54',
    estado_actual: 'UNCERTAIN_REQUIRES_RECONCILIATION',
    ultima_transicion: 'UNCERTAIN_REQUIRES_RECONCILIATION',
    transiciones: [{ estado: 'UNCERTAIN_REQUIRES_RECONCILIATION', timestamp: '2026-08-24T10:51:54' }],
    archivo_alias: 'Información de datos técnicos.xlsm',
    reemplazo_registrado: 'NO',
    rollback_registrado: 'NO',
    fuente: {
      alias: 'Información de datos técnicos.xlsm',
      disponible: true,
      hash_corto: '49A927A0C05E',
      tamano_bytes: 4273530,
      fecha_modificacion: '2026-08-24T11:00:04',
      paquete_valido: true,
      estado_disponibilidad: 'AVAILABLE',
      nota: null,
    },
    respaldo: null,
    temporal: null,
    evidencia_preservada: null,
    zk: null,
    celdas: [
      {
        modelo: 'TS526043',
        sku: '24208',
        fila: 4060,
        columna: 'BY',
        encabezado: 'Valor.1',
        valor_anterior: 'Regletas',
        valor_esperado: 'Regletas - Disco de 40 T',
        valor_encontrado: 'Regletas',
        resultado: 'NO_APLICADA',
      },
    ],
    celdas_esperadas: 1,
    celdas_aplicadas: 0,
    celdas_no_aplicadas: 1,
    celdas_divergentes: 0,
    clasificacion: 'NOT_APPLIED_SOURCE_INTACT',
    confidence_level: 'ALTA',
    evidencia: {
      source_matches_before: false,
      source_matches_expected_after: false,
      source_matches_backup: false,
      source_matches_temp: false,
      expected_cells_match: false,
      unexpected_cells_found: false,
      package_valid: true,
      backup_valid: true,
      temp_valid: true,
      source_accessible: true,
      source_locked: false,
      source_modified_by_third_party: true,
      evidence_complete: true,
    },
    explicacion: 'El archivo productivo no contiene ninguno de los cambios de esta operación.',
    riesgos: ['El archivo fue modificado por otra vía después del fallo.'],
    recommended_action: 'CERRAR_COMO_NO_APLICADA',
    blocking_reasons: [],
    evidence_summary: ['La celda prevista sigue con su valor anterior.'],
    ya_conciliada: false,
    diagnosticado_en: '2026-08-24T12:00:00',
    ...overrides,
  }
}

function renderWizard() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/administracion/conciliacion/${OP}`]}>
        <Routes>
          <Route path="/administracion/conciliacion/:operationId" element={<ReconciliationWizardPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function renderCentro() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ReconciliationCenterPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(api.pendientes).mockReset()
  vi.mocked(api.diagnosticar).mockReset()
  vi.mocked(api.reautenticar).mockReset()
  vi.mocked(api.resolver).mockReset()
})

describe('Centro de conciliación', () => {
  it('avisa del bloqueo y lista la operación bloqueante', async () => {
    vi.mocked(api.pendientes).mockResolvedValue({
      pendientes: [
        {
          operation_id: OP,
          operation_id_corto: '650a52b3',
          fecha: '2026-08-24T10:51:16',
          usuario: 'JOLARTE',
          modo: 'EDIT',
          estado: 'UNCERTAIN_REQUIRES_RECONCILIATION',
          ultima_transicion: 'UNCERTAIN_REQUIRES_RECONCILIATION',
          archivo_alias: 'Información de datos técnicos.xlsm',
          reemplazo_registrado: 'INDETERMINADO',
          rollback_registrado: 'NO',
          respaldo_disponible: true,
          temporal_disponible: true,
          celdas_previstas: 1,
          es_bloqueante: true,
          ya_conciliada: false,
        },
      ],
      conciliadas_recientes: [],
      bloqueo_activo: true,
      operacion_bloqueante: OP,
      archivo_alias: 'Información de datos técnicos.xlsm',
      mantenimiento_activo: false,
      mantenimiento_mensaje: null,
    })
    renderCentro()
    expect(await screen.findByText(/Bloquea los guardados/)).toBeInTheDocument()
    expect(screen.getByText(/nuevos guardados están temporalmente/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Revisar y resolver operación/ })).toHaveAttribute(
      'href',
      `/administracion/conciliacion/${OP}`,
    )
  })

  it('confirma cuando no hay bloqueo', async () => {
    vi.mocked(api.pendientes).mockResolvedValue({
      pendientes: [],
      conciliadas_recientes: [],
      bloqueo_activo: false,
      operacion_bloqueante: null,
      archivo_alias: 'libro.xlsm',
      mantenimiento_activo: false,
      mantenimiento_mensaje: null,
    })
    renderCentro()
    expect(await screen.findByText(/No hay ningún bloqueo activo/)).toBeInTheDocument()
  })
})

describe('Asistente de conciliación', () => {
  it('muestra el diagnóstico y recorre los cinco pasos', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(diagnostico())
    const user = userEvent.setup()
    renderWizard()

    expect(await screen.findByText(/Paso 1 de 5/)).toBeInTheDocument()
    expect(screen.getByText('JOLARTE')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^2\. Archivos$/ }))
    expect(screen.getByRole('heading', { name: '2. Archivos' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^3\. Comparación$/ }))
    expect(screen.getByText(/Regletas - Disco de 40 T/)).toBeInTheDocument()
    expect(screen.getByText(/↩️ Sin aplicar/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^4\. Conclusión$/ }))
    // Aparece dos veces a propósito: en el resumen fijo (visible en los cinco
    // pasos) y en la conclusión.
    expect(screen.getAllByText(/Los cambios no fueron aplicados/)).toHaveLength(2)
    expect(screen.getByText(/no contiene ninguno de los cambios/)).toBeInTheDocument()
  })

  it.each<[Classification, RegExp]>([
    ['NOT_APPLIED_SOURCE_INTACT', /Los cambios no fueron aplicados/],
    ['APPLIED_AND_VERIFIED', /aplicados y verificados/],
    ['ROLLBACK_VERIFIED', /restauración fue verificada/],
    ['APPLIED_WITH_POST_ERROR', /el cierre falló/],
    ['INDETERMINATE', /No hay evidencia suficiente/],
  ])('muestra el título correcto para %s', async (clasificacion, titulo) => {
    vi.mocked(api.diagnosticar).mockResolvedValue(diagnostico({ clasificacion }))
    renderWizard()
    expect(await screen.findAllByText(titulo)).not.toHaveLength(0)
  })

  it('nunca ofrece forzar, ignorar ni marcar completada', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(diagnostico())
    renderWizard()
    await screen.findByText(/Paso 1 de 5/)
    for (const prohibido of [/forzar/i, /ignorar/i, /marcar completada/i, /restaurar/i]) {
      expect(screen.queryByRole('button', { name: prohibido })).not.toBeInTheDocument()
    }
  })

  it('un diagnóstico indeterminado no ofrece ninguna acción', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(
      diagnostico({
        clasificacion: 'INDETERMINATE',
        recommended_action: 'MANTENER_BLOQUEADA',
        blocking_reasons: ['Hay celdas divergentes.'],
      }),
    )
    const user = userEvent.setup()
    renderWizard()
    await screen.findByText(/Paso 1 de 5/)
    await user.click(screen.getByRole('button', { name: /^5\. Conciliación$/ }))

    expect(screen.getByText(/no puede resolverse desde aquí/)).toBeInTheDocument()
    expect(screen.queryByLabelText(/contraseña actual/i)).not.toBeInTheDocument()
    expect(screen.getByText(/650A52B3/)).toBeInTheDocument()
  })

  it('no muestra rutas UNC ni errores de Windows', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(diagnostico())
    const { container } = renderWizard()
    await screen.findByText(/Paso 1 de 5/)
    expect(container.textContent).not.toMatch(/\\\\192\.168/)
    expect(container.textContent).not.toMatch(/WinError/)
    expect(container.textContent).not.toMatch(/Traceback/)
  })

  it('exige contraseña, la palabra CONCILIAR y un motivo antes de resolver', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(diagnostico())
    vi.mocked(api.reautenticar).mockResolvedValue({
      token: 'tok-1',
      expira_en_segundos: 300,
      operation_id: OP,
    })
    vi.mocked(api.resolver).mockResolvedValue({
      reconciliation_id: 'rec-1',
      operation_id: OP,
      clasificacion_final: 'NOT_APPLIED_SOURCE_INTACT',
      accion: 'CERRAR_COMO_NO_APLICADA',
      bloqueo_liberado: true,
      preview_invalidado: true,
      requiere_nueva_auditoria: true,
      mensaje: 'Operación cerrada.',
    })
    const user = userEvent.setup()
    renderWizard()
    await screen.findByText(/Paso 1 de 5/)
    await user.click(screen.getByRole('button', { name: /^5\. Conciliación$/ }))

    // Sin reautenticar no hay ni formulario de motivo ni botón final.
    expect(screen.queryByLabelText(/Motivo/)).not.toBeInTheDocument()

    await user.type(screen.getByLabelText(/contraseña actual/i), 'secreta')
    await user.click(screen.getByRole('button', { name: 'Continuar' }))
    await screen.findByText(/Identidad confirmada/)

    const boton = screen.getByRole('button', { name: /Cerrar como NO aplicada/ })
    expect(boton).toBeDisabled()

    await user.type(screen.getByLabelText(/Motivo/), 'Verificado desde el celular')
    expect(boton).toBeDisabled() // falta la palabra exacta

    await user.type(screen.getByLabelText(/Escribe/), 'CONCILIAR')
    expect(boton).toBeEnabled()

    await user.click(boton)
    await waitFor(() => expect(api.resolver).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.resolver).mock.calls[0][1]).toMatchObject({
      token: 'tok-1',
      confirmacion: 'CONCILIAR',
      accion: 'CERRAR_COMO_NO_APLICADA',
      clasificacion_vista: 'NOT_APPLIED_SOURCE_INTACT',
    })
    expect(await screen.findByText(/Operación resuelta/)).toBeInTheDocument()
    expect(screen.getByText(/generar una auditoría nueva/)).toBeInTheDocument()
  })

  it('avisa cuando la contraseña es incorrecta', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(diagnostico())
    vi.mocked(api.reautenticar).mockRejectedValue(new Error('mal'))
    const user = userEvent.setup()
    renderWizard()
    await screen.findByText(/Paso 1 de 5/)
    await user.click(screen.getByRole('button', { name: /^5\. Conciliación$/ }))
    await user.type(screen.getByLabelText(/contraseña actual/i), 'mala')
    await user.click(screen.getByRole('button', { name: 'Continuar' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/contraseña no es correcta/)
  })

  it('una operación ya conciliada no vuelve a resolverse', async () => {
    vi.mocked(api.diagnosticar).mockResolvedValue(
      diagnostico({ ya_conciliada: true, blocking_reasons: ['Esta operación ya fue conciliada anteriormente.'] }),
    )
    const user = userEvent.setup()
    renderWizard()
    await screen.findByText(/Paso 1 de 5/)
    await user.click(screen.getByRole('button', { name: /^5\. Conciliación$/ }))
    expect(screen.getAllByText(/ya fue conciliada anteriormente/).length).toBeGreaterThan(0)
  })

  it('anuncia el diagnóstico en curso a los lectores de pantalla', () => {
    vi.mocked(api.diagnosticar).mockReturnValue(new Promise(() => {}))
    renderWizard()
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0)
  })
})
