import { describe, it, expect, vi, afterEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { useInstallPrompt } from './useInstallPrompt'

function fireBeforeInstallPrompt() {
  const event = new Event('beforeinstallprompt') as Event & {
    prompt: () => Promise<void>
    userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
  }
  event.prompt = vi.fn().mockResolvedValue(undefined)
  event.userChoice = Promise.resolve({ outcome: 'accepted' })
  window.dispatchEvent(event)
  return event
}

describe('useInstallPrompt', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    // @ts-expect-error -- jsdom no define matchMedia por defecto; se limpia
    // la asignación directa del último caso para no afectar otras pruebas.
    delete window.matchMedia
  })

  it('no se puede instalar antes de recibir beforeinstallprompt', () => {
    const { result } = renderHook(() => useInstallPrompt())
    expect(result.current.canInstall).toBe(false)
  })

  it('se puede instalar despues de beforeinstallprompt', () => {
    const { result } = renderHook(() => useInstallPrompt())
    act(() => {
      fireBeforeInstallPrompt()
    })
    expect(result.current.canInstall).toBe(true)
  })

  it('promptInstall invoca prompt() del evento diferido y limpia el estado', async () => {
    const { result } = renderHook(() => useInstallPrompt())
    let event!: ReturnType<typeof fireBeforeInstallPrompt>
    act(() => {
      event = fireBeforeInstallPrompt()
    })
    await act(async () => {
      await result.current.promptInstall()
    })
    expect(event.prompt).toHaveBeenCalledOnce()
    expect(result.current.canInstall).toBe(false)
  })

  it('appinstalled marca isStandalone y oculta el boton', () => {
    const { result } = renderHook(() => useInstallPrompt())
    act(() => {
      fireBeforeInstallPrompt()
    })
    expect(result.current.canInstall).toBe(true)
    act(() => {
      window.dispatchEvent(new Event('appinstalled'))
    })
    expect(result.current.canInstall).toBe(false)
    expect(result.current.isStandalone).toBe(true)
  })

  it('no puede instalar si matchMedia ya reporta modo standalone', () => {
    // jsdom no implementa matchMedia por defecto -- se asigna directamente
    // (no vi.spyOn, que exige que la propiedad ya exista como función).
    window.matchMedia = vi.fn().mockReturnValue({ matches: true } as MediaQueryList)
    const { result } = renderHook(() => useInstallPrompt())
    act(() => {
      fireBeforeInstallPrompt()
    })
    expect(result.current.isStandalone).toBe(true)
    expect(result.current.canInstall).toBe(false)
  })
})
