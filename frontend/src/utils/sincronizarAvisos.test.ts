import { beforeEach, describe, expect, it, vi } from 'vitest'

const unsubscribe = vi.fn()
const registrarChat = vi.fn()
const suscribir = vi.fn()
const actual = vi.fn()

vi.mock('../api/fotosFuentes', () => ({ obtenerClavePush: async () => ({ public_key: 'k' }), registrarPushChat: (s: unknown) => registrarChat(s) }))
vi.mock('../api/almacen', () => ({ obtenerClavePush: vi.fn(), registrarPush: vi.fn() }))
vi.mock('../api/notifications', () => ({ obtenerClavePublicaVapid: vi.fn(), guardarSuscripcionPush: vi.fn() }))
vi.mock('./pushSuscripcion', async (original) => ({
  ...(await original<typeof import('./pushSuscripcion')>()),
  PUSH_SOPORTADO: true, suscripcionActual: () => actual(), suscribirPush: (k: string) => suscribir(k),
}))
import { sincronizarAvisos } from './sincronizarAvisos'

const SUB = { toJSON: () => ({ endpoint: 'cel' }), unsubscribe }

describe('sincronizarAvisos', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.stubGlobal('Notification', { permission: 'granted' })
  })

  it('el celular pasa a nombre de quien entró', async () => {
    actual.mockResolvedValue(SUB)
    await sincronizarAvisos({ username: 'JSERNA', role: 'CONTROL_CALIDAD' })
    expect(registrarChat).toHaveBeenCalledWith({ endpoint: 'cel' })
  })

  it('MARKETING no recibe avisos: se apaga el del usuario anterior', async () => {
    actual.mockResolvedValue(SUB)
    await sincronizarAvisos({ username: 'MKT', role: 'MARKETING' })
    expect(unsubscribe).toHaveBeenCalled()
    expect(registrarChat).not.toHaveBeenCalled()
  })

  it('quien los tenía y cerró sesión los recupera al volver; otra persona no', async () => {
    actual.mockResolvedValue(null)
    suscribir.mockResolvedValue({ endpoint: 'nuevo' })
    localStorage.setItem('gtg.avisos.JSERNA', '1')
    await sincronizarAvisos({ username: 'MLUIS', role: 'CONTROL_CALIDAD' })
    expect(suscribir).not.toHaveBeenCalled()
    await sincronizarAvisos({ username: 'JSERNA', role: 'CONTROL_CALIDAD' })
    expect(registrarChat).toHaveBeenCalledWith({ endpoint: 'nuevo' })
  })

  it('nunca pide el permiso por su cuenta', async () => {
    actual.mockResolvedValue(null)
    vi.stubGlobal('Notification', { permission: 'default' })
    localStorage.setItem('gtg.avisos.JSERNA', '1')
    await sincronizarAvisos({ username: 'JSERNA', role: 'CONTROL_CALIDAD' })
    expect(suscribir).not.toHaveBeenCalled()
  })
})
