import { describe, it, expect } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ToastProvider, useToast } from './ToastProvider'

function Trigger() {
  const { show } = useToast()
  return (
    <button type="button" onClick={() => show('success', 'Guardado correctamente')}>
      Disparar
    </button>
  )
}

describe('ToastProvider -- sistema de movimiento (entrada/salida animada)', () => {
  it('la notificación entra con la clase de destello de su tipo y sale sin desaparecer de golpe', async () => {
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    )
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Disparar' }))

    const toast = await screen.findByRole('status')
    expect(toast).toHaveClass('success-feedback')
    expect(toast).toHaveTextContent('Guardado correctamente')

    await user.click(screen.getByRole('button', { name: 'Cerrar notificación' }))
    // Primero se marca "saliendo" (opacidad 0) sin quitarse del DOM todavía.
    expect(toast).toHaveClass('opacity-0')
    // Y solo después de la transición desaparece de verdad.
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
  })
})
