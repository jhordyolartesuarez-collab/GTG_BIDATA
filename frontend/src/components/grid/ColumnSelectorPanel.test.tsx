import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ColumnSelectorPanel } from './ColumnSelectorPanel'
import type { GridColumnMeta } from '../../utils/gridColumnMapping'

const columns: GridColumnMeta[] = [
  { logical: 'modelo', header: 'Modelo', group: 'Identificación', calculated: false, requerido: true },
  { logical: 'marca', header: 'Marca', group: 'Clasificación', calculated: false, requerido: false },
]

describe('ColumnSelectorPanel -- sistema de movimiento (dropdown-enter + useFocusTrap compartido)', () => {
  it('lleva la clase de entrada de dropdown', () => {
    render(
      <ColumnSelectorPanel
        columns={columns}
        visible={{}}
        onToggle={vi.fn()}
        onReset={vi.fn()}
        onClose={vi.fn()}
      />,
    )
    expect(screen.getByRole('dialog', { name: 'Selector de columnas' })).toHaveClass('dropdown-enter')
  })

  it('Escape llama a onClose (mismo hook que el drawer móvil y la vista previa de ficha)', async () => {
    const onClose = vi.fn()
    render(
      <ColumnSelectorPanel
        columns={columns}
        visible={{}}
        onToggle={vi.fn()}
        onReset={vi.fn()}
        onClose={onClose}
      />,
    )
    await userEvent.setup().keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledOnce()
  })

  it('el foco inicial cae dentro del panel (primer control enfocable)', () => {
    render(
      <ColumnSelectorPanel
        columns={columns}
        visible={{}}
        onToggle={vi.fn()}
        onReset={vi.fn()}
        onClose={vi.fn()}
      />,
    )
    expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement)
  })
})
