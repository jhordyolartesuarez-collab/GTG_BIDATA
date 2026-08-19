import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AuditPreviewPanel } from './AuditPreviewPanel'
import type { AuditPreviewResponse } from '../../types/api'

function makePreview(overrides: Partial<AuditPreviewResponse> = {}): AuditPreviewResponse {
  return {
    modo: 'EDIT',
    resumen: {
      total_recibidos: 1, nuevos: 0, existentes: 1, modificados: 1, sin_cambios: 0, conflictivos: 0,
      duplicados: 0, invalidos: 0, bloqueantes: 0, advertencias: 0, celdas_modificadas: 1, celdas_borradas: 0,
      celdas_nuevas: 0, puede_guardarse: true,
    },
    detalle: [
      {
        indice_original: 1, modelo: '241208', sku: '10006', clasificacion: 'EXISTENTE', excel_row: 2,
        n_orden_actual: '1', n_orden_propuesto: '1',
        cambios: [
          { columna: 'descripcion', encabezado: 'Descripción Corta', valor_anterior: 'ANTES', valor_propuesto: 'DESPUES', tipo_cambio: 'MODIFICADO', calculado: false, editable: true },
          { columna: 'sku', encabezado: 'Sku', valor_anterior: '10006', valor_propuesto: '10006', tipo_cambio: 'SIN_CAMBIO', calculado: false, editable: true },
        ],
        errores: [], advertencias: [],
        avance_actual: null, avance_propuesto: 'Falta empaque.',
        vigente_actual: 'VIGENTE', vigente_propuesto: 'VIGENTE',
        ft_web_actual: 'SI', ft_web_propuesto: 'SI',
        puede_guardarse: true,
      },
    ],
    manifest: {
      operation_id: 'op1', batch_id: 'b1', timestamp: 't', user: 'admin', mode: 'EDIT',
      products_received: 1, products_new: 0, products_updated: 1, products_invalid: 0,
      cells_changed: 1, cells_deleted: 0, validation_result: 'OK', status: 'PREVIEW', error: null,
    },
    ...overrides,
  }
}

describe('AuditPreviewPanel', () => {
  it('muestra el resumen con las cifras del preview', () => {
    render(<AuditPreviewPanel preview={makePreview()} />)
    expect(screen.getByText('Auditoría previa (EDIT)')).toBeInTheDocument()
    expect(screen.getByText('Puede guardarse')).toBeInTheDocument()
  })

  it('al expandir un producto, solo muestra los cambios reales (oculta SIN_CAMBIO de la tabla de celdas)', async () => {
    render(<AuditPreviewPanel preview={makePreview()} />)
    await userEvent.setup().click(screen.getByRole('button', { name: /241208/ }))
    expect(screen.getByText('Descripción Corta')).toBeInTheDocument()
    expect(screen.getByText('ANTES')).toBeInTheDocument()
    expect(screen.getByText('DESPUES')).toBeInTheDocument()
    // "Sku" tuvo SIN_CAMBIO -- no debe aparecer como fila de cambio
    expect(screen.queryByText('Sku')).not.toBeInTheDocument()
  })

  it('marca BLOQUEADO cuando puede_guardarse es false a nivel de producto', async () => {
    const preview = makePreview({
      resumen: { ...makePreview().resumen, puede_guardarse: false, bloqueantes: 1 },
      detalle: [{ ...makePreview().detalle[0], puede_guardarse: false, clasificacion: 'CONFLICTIVO', errores: ['Conflicto de identificación'] }],
    })
    render(<AuditPreviewPanel preview={preview} />)
    expect(screen.getAllByText('BLOQUEADO').length).toBeGreaterThan(0)
    await userEvent.setup().click(screen.getByRole('button', { name: /241208/ }))
    expect(screen.getByText('Conflicto de identificación')).toBeInTheDocument()
  })
})
