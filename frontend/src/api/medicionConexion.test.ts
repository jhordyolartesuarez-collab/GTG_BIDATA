import { afterEach, describe, expect, it, vi } from 'vitest'
import { leerServerTiming, medirConexion, resumenTexto } from './medicionConexion'

function respuesta(serverTiming: string | null, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(serverTiming ? { 'Server-Timing': serverTiming } : {}),
    arrayBuffer: async () => new ArrayBuffer(16),
  }
}

describe('medicionConexion', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lee la duración del servidor de la cabecera Server-Timing', () => {
    expect(leerServerTiming('app;dur=12.5')).toBe(12.5)
    expect(leerServerTiming('otra;dur=3, app;dur=7')).toBe(7)
    expect(leerServerTiming(null)).toBeNull()
    expect(leerServerTiming('sin-duracion')).toBeNull()
  })

  it('separa servidor y red, y avisa el progreso hasta el 100%', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respuesta('app;dur=4.0'))
    vi.stubGlobal('fetch', fetchMock)
    const progreso: number[] = []
    const r = await medirConexion(3, (hechas) => progreso.push(hechas))
    expect(fetchMock).toHaveBeenCalledTimes(3) // sin <script> de /assets en jsdom: no hay prueba de descarga
    expect(fetchMock.mock.calls[0][0]).toContain('/api/auth/me?medicion=')
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: 'include', cache: 'no-store' })
    expect(r.muestras).toBe(3)
    expect(r.servidorMediana).toBe(4)
    expect(r.redMediana).not.toBeNull()
    expect(r.redMediana! + r.servidorMediana!).toBeCloseTo(Math.max(r.esperaMediana, r.servidorMediana!), 0)
    expect(progreso.at(-1)).toBe(4)
  })

  it('sin Server-Timing no inventa la parte de red', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respuesta(null)))
    const r = await medirConexion(2)
    expect(r.servidorMediana).toBeNull()
    expect(r.redMediana).toBeNull()
  })

  it('un error del servidor corta la medición con un mensaje claro', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respuesta(null, 401)))
    await expect(medirConexion(2)).rejects.toThrow('401')
  })

  it('el resumen para copiar trae usuario, espera y reparto', () => {
    const texto = resumenTexto({
      muestras: 10, esperaMediana: 120, esperaP95: 300, servidorMediana: 8, redMediana: 112,
      conexionNueva: null, descarga: { kb: 400, ms: 900, kbPorSegundo: 444 }, fecha: '2026-10-06T12:00:00Z',
    }, 'MLUIS')
    expect(texto).toContain('MLUIS')
    expect(texto).toContain('mediana 120 ms')
    expect(texto).toContain('servidor 8 ms + red 112 ms')
    expect(texto).toContain('400 KB')
  })
})
