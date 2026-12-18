import { describe, it, expect, vi, afterEach } from 'vitest'
import { apiRequest, apiRequestFull, ApiClientError, NotAuthenticatedError, ForbiddenError, fetchConEspera } from './client'
import { onUnauthenticated } from './authEvents'

function mockFetchOnce(status: number, body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
    }),
  )
}

describe('apiRequest / apiRequestFull', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('devuelve data en una respuesta exitosa', async () => {
    mockFetchOnce(200, { success: true, data: { hola: 'mundo' }, errors: [], warnings: [], metadata: {}, request_id: 'r1' })
    const data = await apiRequest<{ hola: string }>('/api/algo')
    expect(data.hola).toBe('mundo')
  })

  it('lanza NotAuthenticatedError en 401 con codigo NO_AUTENTICADO', async () => {
    mockFetchOnce(401, {
      success: false, data: null, errors: [{ codigo: 'NO_AUTENTICADO', mensaje: 'Se requiere sesión' }],
      warnings: [], metadata: {}, request_id: 'r2',
    })
    await expect(apiRequest('/api/protegido')).rejects.toBeInstanceOf(NotAuthenticatedError)
  })

  it('un 401 de credenciales invalidas NO es NotAuthenticatedError (no debe disparar logout global)', async () => {
    mockFetchOnce(401, {
      success: false, data: null, errors: [{ codigo: 'CREDENCIALES_INVALIDAS', mensaje: 'Usuario o contraseña incorrectos.' }],
      warnings: [], metadata: {}, request_id: 'r3',
    })
    const err = (await apiRequest('/api/auth/login').catch((e: unknown) => e)) as ApiClientError
    expect(err).toBeInstanceOf(ApiClientError)
    expect(err).not.toBeInstanceOf(NotAuthenticatedError)
    expect(err.codigo).toBe('CREDENCIALES_INVALIDAS')
  })

  it('un 401 de sesion emite el evento global onUnauthenticated', async () => {
    mockFetchOnce(401, {
      success: false, data: null, errors: [{ codigo: 'SESION_EXPIRADA', mensaje: 'expiró' }],
      warnings: [], metadata: {}, request_id: 'r4',
    })
    const listener = vi.fn()
    const unsubscribe = onUnauthenticated(listener)
    await apiRequest('/api/protegido').catch(() => {})
    expect(listener).toHaveBeenCalledOnce()
    unsubscribe()
  })

  it('lanza ForbiddenError en 403', async () => {
    mockFetchOnce(403, {
      success: false, data: null, errors: [{ codigo: 'ACCESO_DENEGADO', mensaje: 'sin permiso' }],
      warnings: [], metadata: {}, request_id: 'r5',
    })
    await expect(apiRequest('/api/algo')).rejects.toBeInstanceOf(ForbiddenError)
  })

  it('preserva status/codigo/mensaje/requestId en 409/422/503', async () => {
    mockFetchOnce(422, {
      success: false, data: null, errors: [{ codigo: 'ENTRADA_INVALIDA', mensaje: 'dato malo' }],
      warnings: [], metadata: {}, request_id: 'r6',
    })
    const err = (await apiRequest('/api/algo').catch((e: unknown) => e)) as ApiClientError
    expect(err.status).toBe(422)
    expect(err.codigo).toBe('ENTRADA_INVALIDA')
    expect(err.requestId).toBe('r6')
  })

  it('un fallo de red (fetch rechaza) produce ApiClientError status 0', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const err = (await apiRequest('/api/algo').catch((e: unknown) => e)) as ApiClientError
    expect(err).toBeInstanceOf(ApiClientError)
    expect(err.status).toBe(0)
  })

  it('agrega parametros de query, omitiendo undefined/null/cadena vacia', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true, status: 200,
      json: async () => ({ success: true, data: null, errors: [], warnings: [], metadata: {}, request_id: 'r7' }),
    })
    vi.stubGlobal('fetch', fetchMock)
    await apiRequestFull('/api/productos', { query: { page: 1, marca: undefined, q: '', con_errores: true } })
    const calledUrl = new URL(fetchMock.mock.calls[0][0] as string)
    expect(calledUrl.searchParams.get('page')).toBe('1')
    expect(calledUrl.searchParams.has('marca')).toBe(false)
    expect(calledUrl.searchParams.has('q')).toBe(false)
    expect(calledUrl.searchParams.get('con_errores')).toBe('true')
  })
})

describe('fetchConEspera (informes en segundo plano, Netlify corta a los 26 s)', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('pide con la cabecera y pregunta hasta que el trabajo termina', async () => {
    vi.useFakeTimers()
    const espera = { status: 202, json: async () => ({ data: { consulta: '/api/fotos-fuentes/trabajos/t1' } }) }
    const listo = { status: 200 }
    const fetchMock = vi.fn().mockResolvedValueOnce(espera).mockResolvedValueOnce({ status: 202 }).mockResolvedValueOnce(listo)
    vi.stubGlobal('fetch', fetchMock)
    const promesa = fetchConEspera('http://x/api/informe', { credentials: 'include' })
    await vi.runAllTimersAsync()
    expect(await promesa).toBe(listo)
    expect(new Headers(fetchMock.mock.calls[0][1].headers).get('X-En-Segundo-Plano')).toBe('1')
    expect(fetchMock.mock.calls[2][0]).toMatch(/\/api\/fotos-fuentes\/trabajos\/t1$/)
  })
})

describe('subida vigilada (2026-12-18: la cola de fotos se trababa con cortes de señal)', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('una subida que deja de avanzar se corta con un error de red reintentable; la que avanza sigue', async () => {
    vi.useFakeTimers()
    const xhrs: { upload: { onprogress?: () => void }; abort: ReturnType<typeof vi.fn> }[] = []
    vi.stubGlobal('XMLHttpRequest', class {
      upload: { onprogress?: () => void } = {}
      abort = vi.fn()
      open() {}
      setRequestHeader() {}
      send() {}
      constructor() { xhrs.push(this) }
    })
    const promesa = apiRequest('/api/fotos', { method: 'POST', body: new Blob(['x']), sinAvanceMs: 30_000 })
    const resultado = promesa.catch((e: unknown) => e)
    await vi.advanceTimersByTimeAsync(20_000)
    xhrs[0].upload.onprogress?.() // avanzó: el plazo vuelve a empezar
    await vi.advanceTimersByTimeAsync(20_000)
    expect(xhrs[0].abort).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(10_000)
    const error = await resultado
    expect(xhrs[0].abort).toHaveBeenCalled()
    expect(error).toBeInstanceOf(ApiClientError)
    expect(error).toMatchObject({ status: 0, codigo: 'SUBIDA_SIN_AVANCE' })
  })
})
