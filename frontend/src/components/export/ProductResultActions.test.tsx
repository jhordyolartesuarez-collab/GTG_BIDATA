import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ProductResultActions } from './ProductResultActions'
import type { ProductFilters } from '../../utils/productFilters'

const FILTROS: ProductFilters = {}

describe('ProductResultActions', () => {
  it('sin onEditarEnGrilla, el botón de grilla no se muestra (listados que no lo soportan)', () => {
    render(
      <ProductResultActions
        seleccionados={[]}
        totalEncontrado={0}
        filtros={FILTROS}
        workspaceId="ws-1"
      />,
    )
    expect(screen.queryByRole('button', { name: /Editar resultados en grilla/i })).not.toBeInTheDocument()
  })

  it('con onEditarEnGrilla, muestra el conteo y lo invoca al pulsar', async () => {
    const onEditarEnGrilla = vi.fn()
    render(
      <ProductResultActions
        seleccionados={[]}
        totalEncontrado={0}
        filtros={FILTROS}
        workspaceId="ws-1"
        totalParaGrilla={12}
        onEditarEnGrilla={onEditarEnGrilla}
      />,
    )
    const boton = screen.getByRole('button', { name: 'Editar resultados en grilla (12)' })
    expect(boton).toBeEnabled()
    await userEvent.setup().click(boton)
    expect(onEditarEnGrilla).toHaveBeenCalledTimes(1)
  })

  it('por encima de 500 el botón se deshabilita y explica el motivo, nunca abre un recorte silencioso', () => {
    render(
      <ProductResultActions
        seleccionados={[]}
        totalEncontrado={0}
        filtros={FILTROS}
        workspaceId="ws-1"
        totalParaGrilla={501}
        onEditarEnGrilla={vi.fn()}
      />,
    )
    const boton = screen.getByRole('button', { name: /Editar resultados en grilla/i })
    expect(boton).toBeDisabled()
    expect(screen.getByText(/límite para editar en grilla es 500/)).toBeInTheDocument()
  })

  it('sin productos para la grilla, el botón se deshabilita', () => {
    render(
      <ProductResultActions
        seleccionados={[]}
        totalEncontrado={0}
        filtros={FILTROS}
        workspaceId="ws-1"
        totalParaGrilla={0}
        onEditarEnGrilla={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: /Editar resultados en grilla/i })).toBeDisabled()
  })
})
