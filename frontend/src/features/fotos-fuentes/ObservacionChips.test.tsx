import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { OBSERVACIONES_CHIPS } from '../../api/fotosFuentes'
import { ObservacionChips } from './ObservacionChips'

describe('ObservacionChips', () => {
  it('agrupa por área sin perder ningún chip y muestra el nombre sin el sufijo', () => {
    render(<ObservacionChips chips={['Producto roto (CCA)']} onAlternar={vi.fn()} />)
    expect(screen.getAllByRole('button')).toHaveLength(OBSERVACIONES_CHIPS.length)
    for (const chip of OBSERVACIONES_CHIPS) screen.getByRole('button', { name: chip })
    const roto = screen.getByRole('button', { name: 'Producto roto (CCA)' })
    expect(roto).toHaveTextContent(/^Producto roto$/)
    expect(roto).toHaveAttribute('aria-pressed', 'true')
  })
})
