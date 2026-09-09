import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { DetalleProductoPlan, type ProductoDelPlan } from './DetalleProductoPlan'
import type { CeldaCandidata } from '../../api/actualizarData'

function celda(campo: string, actual: string | null, propuesto: string | null): CeldaCandidata {
  return {
    clave: 'K', modelo: 'MOD', sku: '1', excel_row: 5, campo,
    valor_actual: actual, valor_propuesto: propuesto,
    clasificacion: 'ACTUALIZAR_DESDE_ZK', politica_vacio: 'NUNCA_BORRAR',
    incluida: true, motivo_exclusion: null,
  }
}

const PRODUCTOS: ProductoDelPlan[] = [
  { clave: 'A', modelo: 'MOD-A', sku: '1', celdas: [celda('descripcion', 'vieja', 'nueva')] },
  { clave: 'B', modelo: 'MOD-B', sku: null, celdas: [celda('marca', '', ' ')] },
  { clave: 'C', modelo: 'MOD-C', sku: '3', celdas: [celda('familia', 'F1', null)] },
]

function renderDetalle(indice: number, extra: Partial<Parameters<typeof DetalleProductoPlan>[0]> = {}) {
  const onIndice = vi.fn()
  const onAlternarExclusion = vi.fn()
  const onCerrar = vi.fn()
  render(
    <DetalleProductoPlan
      productos={PRODUCTOS}
      indice={indice}
      onIndice={onIndice}
      excluido={false}
      onAlternarExclusion={onAlternarExclusion}
      onCerrar={onCerrar}
      {...extra}
    />,
  )
  return { onIndice, onAlternarExclusion, onCerrar }
}

describe('DetalleProductoPlan', () => {
  it('muestra el producto y su posicion en la lista', () => {
    renderDetalle(1)
    expect(screen.getByText('MOD-B')).toBeInTheDocument()
    expect(screen.getByTestId('detalle-posicion')).toHaveTextContent('2 de 3')
  })

  it('anterior queda deshabilitado en el primero y siguiente en el ultimo', () => {
    const { unmount } = render(
      <DetalleProductoPlan
        productos={PRODUCTOS} indice={0} onIndice={vi.fn()} excluido={false}
        onAlternarExclusion={vi.fn()} onCerrar={vi.fn()}
      />,
    )
    expect(screen.getByTestId('detalle-anterior')).toBeDisabled()
    expect(screen.getByTestId('detalle-siguiente')).toBeEnabled()
    unmount()

    render(
      <DetalleProductoPlan
        productos={PRODUCTOS} indice={2} onIndice={vi.fn()} excluido={false}
        onAlternarExclusion={vi.fn()} onCerrar={vi.fn()}
      />,
    )
    expect(screen.getByTestId('detalle-siguiente')).toBeDisabled()
  })

  it('navega adelante y atras', async () => {
    const { onIndice } = renderDetalle(1)
    await userEvent.click(screen.getByTestId('detalle-siguiente'))
    expect(onIndice).toHaveBeenCalledWith(2)
    await userEvent.click(screen.getByTestId('detalle-anterior'))
    expect(onIndice).toHaveBeenCalledWith(0)
  })

  it('rotula los valores invisibles en vez de dejarlos en blanco', () => {
    renderDetalle(1)
    expect(screen.getByText('(vacío)')).toBeInTheDocument()
    expect(screen.getByText('(espacio)')).toBeInTheDocument()
  })

  it('un valor ausente en ZK se rotula, no se muestra como vacio', () => {
    renderDetalle(2)
    expect(screen.getByText('(sin dato en ZK)')).toBeInTheDocument()
  })

  it('permite incluir o excluir el producto desde el detalle', async () => {
    const { onAlternarExclusion } = renderDetalle(0)
    await userEvent.click(screen.getByLabelText('Incluir este producto en el plan'))
    expect(onAlternarExclusion).toHaveBeenCalled()
  })

  it('marca el producto excluido', () => {
    renderDetalle(0, { excluido: true })
    expect(screen.getByText('Excluido')).toBeInTheDocument()
    expect(screen.getByLabelText('Incluir este producto en el plan')).not.toBeChecked()
  })
})
