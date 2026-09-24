import { useState } from 'react'
import { describe, it, expect } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ConfirmProvider, useConfirm } from './ConfirmDialog'

function Trigger() {
  const confirm = useConfirm()
  const [resultado, setResultado] = useState('sin responder')
  return (
    <>
      <p>Resultado: {resultado}</p>
      <button
        type="button"
        onClick={async () => {
          const ok = await confirm('¿Seguro?', { tono: 'danger', textoConfirmar: 'Sí, continuar' })
          setResultado(ok ? 'confirmado' : 'cancelado')
        }}
      >
        Disparar
      </button>
    </>
  )
}

function renderTrigger() {
  return render(
    <ConfirmProvider>
      <Trigger />
    </ConfirmProvider>,
  )
}

describe('ConfirmDialog / useConfirm', () => {
  it('acepta: resuelve true y el botón de confirmar usa el tono pedido', async () => {
    renderTrigger()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Disparar' }))

    expect(await screen.findByText('¿Seguro?')).toBeInTheDocument()
    const confirmar = screen.getByRole('button', { name: 'Sí, continuar' })
    expect(confirmar).toHaveClass('btn-danger')

    await user.click(confirmar)
    await waitFor(() => expect(screen.getByText('Resultado: confirmado')).toBeInTheDocument())
    expect(screen.queryByText('¿Seguro?')).not.toBeInTheDocument()
  })

  it('cancela: resuelve false', async () => {
    renderTrigger()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Disparar' }))

    await screen.findByText('¿Seguro?')
    await user.click(screen.getByRole('button', { name: 'Cancelar' }))

    await waitFor(() => expect(screen.getByText('Resultado: cancelado')).toBeInTheDocument())
    expect(screen.queryByText('¿Seguro?')).not.toBeInTheDocument()
  })

  it('Escape cierra y resuelve false, igual que Cancelar', async () => {
    renderTrigger()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Disparar' }))

    await screen.findByText('¿Seguro?')
    await user.keyboard('{Escape}')

    await waitFor(() => expect(screen.getByText('Resultado: cancelado')).toBeInTheDocument())
    expect(screen.queryByText('¿Seguro?')).not.toBeInTheDocument()
  })

  it('useConfirm fuera de <ConfirmProvider> lanza un error explícito', () => {
    function Suelto() {
      useConfirm()
      return null
    }
    expect(() => render(<Suelto />)).toThrow('useConfirm debe usarse dentro de <ConfirmProvider>')
  })
})
