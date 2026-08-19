import { describe, it, expect, vi } from 'vitest'
import { render, screen, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { InstallPwaButton } from './InstallPwaButton'

describe('InstallPwaButton', () => {
  it('no muestra nada si el navegador no disparo beforeinstallprompt', () => {
    render(<InstallPwaButton />)
    expect(screen.queryByRole('button', { name: /instalar/i })).not.toBeInTheDocument()
  })

  it('muestra el boton tras beforeinstallprompt y lo invoca al hacer click', async () => {
    render(<InstallPwaButton />)
    const promptFn = vi.fn().mockResolvedValue(undefined)
    act(() => {
      const event = new Event('beforeinstallprompt') as Event & {
        prompt: () => Promise<void>
        userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
      }
      event.prompt = promptFn
      event.userChoice = Promise.resolve({ outcome: 'accepted' })
      window.dispatchEvent(event)
    })
    const button = await screen.findByRole('button', { name: /instalar/i })
    await userEvent.click(button)
    expect(promptFn).toHaveBeenCalledOnce()
  })
})
