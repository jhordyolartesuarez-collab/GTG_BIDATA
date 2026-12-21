import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const HORA = 3600_000
let red: ReturnType<typeof vi.fn>
const responder = (status: number, cuerpo: object) => new Response(JSON.stringify(cuerpo), { status })
/** El módulo guarda la sesión: cada prueba carga uno nuevo, como una página recién abierta. */
const cargar = async () => { vi.resetModules(); return import('./supabaseLectura') }

beforeEach(() => {
  vi.stubEnv('VITE_SUPABASE_URL', 'https://x.supabase.co')
  vi.useFakeTimers({ now: new Date('2026-12-22T05:00:00Z') })
  sessionStorage.clear()
  red = vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).includes('grant_type=password')) return responder(200, { access_token: 'A1', refresh_token: 'R1', expires_in: 3600 })
    if (String(url).includes('grant_type=refresh_token')) return responder(200, { access_token: 'A2', refresh_token: 'R2', expires_in: 3600 })
    return responder(200, [{ con: (init!.headers as Record<string, string>).Authorization }])
  })
  vi.stubGlobal('fetch', red)
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.unstubAllEnvs() })

it('una descarga larga no pide otra vez la contraseña: la sesión se renueva una sola vez', async () => {
  const l = await cargar()
  await l.iniciarSesionLectura('jcortez', 'x')
  expect(await l.rest('buzon', {})).toEqual([{ con: 'Bearer A1' }])
  vi.advanceTimersByTime(HORA)
  expect(await Promise.all([l.rest('buzon', {}), l.rest('buzon', {})])).toEqual([[{ con: 'Bearer A2' }], [{ con: 'Bearer A2' }]])
  expect(red.mock.calls.filter(([u]) => String(u).includes('refresh_token'))).toHaveLength(1)
})

it('recargar la página conserva la sesión; si le quitaron el acceso, vuelve a pedirla', async () => {
  await (await cargar()).iniciarSesionLectura('jcortez', 'x')
  expect(await (await cargar()).retomarSesion()).toEqual({ usuario: 'jcortez', token: 'A1' })
  vi.advanceTimersByTime(HORA)
  red.mockImplementation(async () => responder(400, { error: 'invalid_grant' }))
  const l = await cargar()
  const perdida = vi.fn()
  l.alPerderSesion(perdida)
  expect(await l.retomarSesion()).toBeNull()
  expect(perdida).toHaveBeenCalled()
  expect(sessionStorage.length).toBe(0)
})

it('sin señal al renovar no cierra la sesión', async () => {
  const l = await cargar()
  await l.iniciarSesionLectura('jcortez', 'x')
  vi.advanceTimersByTime(HORA)
  red.mockRejectedValueOnce(new TypeError('Failed to fetch'))
  await expect(l.tokenVigente()).rejects.toMatchObject({ status: 0 })
  expect(await l.tokenVigente()).toBe('A2')
})
