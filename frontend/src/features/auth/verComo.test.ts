import { afterEach, expect, it, vi } from 'vitest'
import * as authApi from '../../api/auth'
import { hayVerComo, quitarVerComo, verComo } from './verComo'

afterEach(() => { quitarVerComo(); vi.restoreAllMocks() })

it('si el servidor todavía no aplica la vista, no queda puesta y lo dice', async () => {
  const me = vi.spyOn(authApi, 'me').mockImplementation(async () => {
    expect(document.cookie).toContain('gtg_ver_como=OPERACIONES') // el servidor la recibe en esa misma petición
    return { username: 'JOLARTE', role: 'ADMINISTRADOR' }
  })
  await expect(verComo('OPERACIONES')).rejects.toThrow('Falta reiniciar el servidor')
  expect(me).toHaveBeenCalledOnce()
  expect(hayVerComo()).toBe(false)
})
