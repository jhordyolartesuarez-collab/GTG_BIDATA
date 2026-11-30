import { expect, it, vi } from 'vitest'
import { instalarRecargaPorVersion } from './recargaPorVersion'

it('tras un despliegue recarga una vez para traer la versión nueva, nunca en bucle', () => {
  sessionStorage.clear()
  const recargar = vi.fn()
  instalarRecargaPorVersion(recargar)
  const falla = () => {
    const e = new Event('vite:preloadError', { cancelable: true })
    window.dispatchEvent(e)
    return e.defaultPrevented
  }
  expect(falla()).toBe(true)
  expect(recargar).toHaveBeenCalledTimes(1)
  expect(falla()).toBe(false) // dentro del minuto: se ve el error
  expect(recargar).toHaveBeenCalledTimes(1)
})
