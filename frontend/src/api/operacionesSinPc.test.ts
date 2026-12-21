import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import casos from './operacionesSinPc.casos.json'
import { ApiClientError } from './client'
import type { PackingOperaciones, Registro } from './operaciones'
import { aplicarEnvio, juntar, limaDe, sinPc, type EnvioDescarga } from './operacionesSinPc'
import * as lectura from './supabaseLectura'

vi.mock('./supabaseLectura', () => ({ rest: vi.fn() }))

const packing = (id: string, extra: object = {}) => ({
  packing_id: id, importaciones: { proveedor: 'X', fecha_descarga: '2026-12-26', vencimiento: '2026-12-28' }, gnrl: null, registro: null,
  alertas: [], estado: 'PENDIENTE', fecha_calidad: null, fecha_descarga: null, fecha_programada: '2026-12-26', ...extra,
}) as unknown as PackingOperaciones
const copia = (...packings: PackingOperaciones[]) =>
  ({ anio: 2026, anios: [2026, 2025], hoy: '2026-12-25', caja_pesada_kg: 25, excel_de: '2026-12-20', packings, otros: [] })
const envio = (id: number, creado_at: string, payload: object): EnvioDescarga =>
  ({ id, creado_at, usuario: 'jcortez', payload: { packing_id: 'P2026-104', ...payload } })

// Los mismos casos que backend/tests/test_operaciones_sin_pc.py: lo que se ve sin PC es lo que después guarda la PC.
describe.each(casos)('$nombre', (caso) => {
  it('muestra lo mismo que guardará la PC', () => {
    const p = packing('P2026-104', { importaciones: caso.importaciones, fecha_calidad: caso.fecha_calidad,
      registro: caso.registro && { pausa_min: 0, ...caso.registro } })
    const envios = caso.envios.map((e) => envio(e.id, e.creado_at, e.payload))
    const registro = envios.reduce<Registro | null>(aplicarEnvio, p.registro)
    expect(registro).toMatchObject(caso.esperado)
    const t = juntar(copia(p), envios, `${caso.hoy}T10:00:00`)
    expect(t.packings[0]).toMatchObject({ ...caso.estado, registro })
  })
})

describe('juntar', () => {
  it('cuenta los días desde hoy, no desde que se apagó la PC', () => {
    const [p] = juntar(copia(packing('P2026-104', { margen_vencimiento: 3 })), [], '2026-12-29T01:00:00').packings
    expect([p.margen_vencimiento, p.sobre_estadia]).toEqual([-1, true])
  })

  it('no vuelve a contar lo que la PC ya aplicó y todavía no borró de internet', () => {
    const toques = [envio(1, '2026-12-26T07:00:00.5+00:00', { accion: 'pausar' }), envio(2, '2026-12-26T07:10:00.5+00:00', { accion: 'reanudar' })]
    const aplicado = { fecha_real: '2026-12-25', hora_inicio: '20:00', hora_fin: null, pausa_min: 10, pausa_desde: null,
      actualizado_at: '2026-12-26T02:10:00.500000' }
    const [p] = juntar(copia(packing('P2026-104', { registro: aplicado })), toques, '2026-12-26T03:00:00').packings
    expect(p.registro!.pausa_min).toBe(10)
  })

  it('agrega un packing nuevo en su año y lo quita si se vació', () => {
    const agregar = envio(1, '2026-12-26T07:00:00.5+00:00', { packing_id: 'P2027-1', campos: { fecha_programada: '2027-01-05' }, antes: {} })
    const quitar = envio(2, '2026-12-26T07:01:00.5+00:00', { packing_id: 'P2027-1', campos: { fecha_programada: null }, antes: {} })
    expect(juntar(copia(), [agregar], '2026-12-26T03:00:00').otros!.map((p) => p.packing_id)).toEqual(['P2027-1'])
    expect(juntar(copia(), [agregar, quitar], '2026-12-26T03:00:00').otros).toEqual([])
  })
})

describe('sinPc', () => {
  let cola: EnvioDescarga[]
  const enviados = () => vi.mocked(lectura.rest).mock.calls.filter((c) => c[2]).map((c) => (c[2] as { payload: object }).payload)
  beforeEach(() => {
    vi.useFakeTimers({ now: new Date('2026-12-26T07:00:00Z') })
    cola = []
    const registro = { fecha_programada: '2026-12-26', pausa_min: 0, personas: 3, actualizado_por: 'JEFE', actualizado_at: '2026-12-25T17:00:00' }
    vi.mocked(lectura.rest).mockReset().mockImplementation(async (tabla: string, q: Record<string, string>, cuerpo?: unknown) => {
      if (cuerpo) {
        const fila = envio(cola.length + 1, new Date().toISOString(), (cuerpo as { payload: object }).payload)
        cola = [...cola, fila]
        return [fila]
      }
      if (tabla === 'buzon') return cola
      return q.clave === 'eq.tablero' ? [{ datos: copia(packing('P2026-104', { registro })), actualizado_at: '2026-12-25T23:00:00Z' }] : []
    })
  })
  afterEach(() => vi.useRealTimers())

  it('manda solo lo que cambió, con lo que se veía, y sigue sobre lo recién enviado', async () => {
    const r = await sinPc.guardar('P2026-104', { fecha_programada: '2026-12-26', personas: 4, precinto: '' }, '2026-12-25T17:00:00')
    expect(enviados()).toEqual([{ packing_id: 'P2026-104', campos: { personas: 4 }, antes: { personas: 3 } }])
    vi.advanceTimersByTime(5000)
    await sinPc.reloj('P2026-104', 'iniciar')
    const d = await sinPc.detalle('P2026-104')
    expect(d).toMatchObject({ estado: 'EN_CURSO', contenido: [], registro: { personas: 4, hora_inicio: '02:00', actualizado_por: 'JCORTEZ' } })
    expect(d.registro!.actualizado_at).not.toBe(r.actualizado_at)
  })

  it('no pisa lo que otra persona de operaciones ya envió ni empieza dos veces', async () => {
    cola = [envio(1, '2026-12-26T06:59:00.5+00:00', { accion: 'iniciar' })]
    await expect(sinPc.guardar('P2026-104', { personas: 9 }, '2026-12-25T17:00:00')).rejects.toMatchObject({ status: 409 })
    await expect(sinPc.reloj('P2026-104', 'iniciar')).rejects.toThrow('ya empezó')
    expect(enviados()).toEqual([])
  })

  it('sin copia lo dice', async () => {
    vi.advanceTimersByTime(120_000) // la copia leída antes ya no vale
    vi.mocked(lectura.rest).mockResolvedValue([])
    await expect(sinPc.tablero()).rejects.toBeInstanceOf(ApiClientError)
  })
})

it('la hora es la de Lima aunque el celular esté en otra zona', () => {
  expect(limaDe('2026-12-22T04:50:10.5+00:00')).toBe('2026-12-21T23:50:10.500000')
})
