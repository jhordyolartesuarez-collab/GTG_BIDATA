import { describe, it, expect, vi } from 'vitest'
import { describirPaso, pensarConIa } from './cerebro'
import * as mascotaApi from '../../api/mascota'
import * as almacenApi from '../../api/almacen'
import { apiRequest } from '../../api/client'

vi.mock('../../api/mascota', () => ({ pensar: vi.fn(), leerArchivo: vi.fn(), buscarEnCodigo: vi.fn() }))
vi.mock('../../api/almacen', () => ({ listarRepuestos: vi.fn() }))
vi.mock('../../api/client', async (original) => ({ ...(await original<typeof import('../../api/client')>()), apiRequest: vi.fn() }))

describe('modelo del turno (fase 7C)', () => {
  it('sigue el turno con el modelo que contestó el primer paso y avisa si fue el respaldo', async () => {
    vi.mocked(mascotaApi.pensar).mockReset()
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ functionCall: { name: 'leer_pantalla' } }] }, modelo: 'lite', nombre: 'Gemini Lite', respaldo: true })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ text: 'Listo.' }] }, modelo: 'lite', nombre: 'Gemini Lite', respaldo: false })
    const pasos: string[] = []
    await pensarConIa([], 'qué hay aquí', 'ADMINISTRADOR', () => {}, (p) => pasos.push(p))
    const llamadas = vi.mocked(mascotaApi.pensar).mock.calls.map(([b]) => b.modelo)
    expect(llamadas).toEqual([undefined, 'lite'])
    expect(pasos[0]).toBe('Pensé con Gemini Lite (el modelo principal no respondió: sin cuota o saturado)')
    expect(pasos[1]).toBe('Leí la pantalla')
    vi.mocked(mascotaApi.pensar).mockReset()
  })
})

describe('ofrecer_pantalla (fase 7B)', () => {
  it('deja el botón solo para pantallas del menú del rol, sin navegar', async () => {
    const pide = (args: Record<string, unknown>) => ({ role: 'model' as const, parts: [{ functionCall: { name: 'ofrecer_pantalla', args } }] })
    vi.mocked(mascotaApi.pensar).mockReset()
      .mockResolvedValueOnce({ content: pide({ ruta: '/almacen?q=bomba', etiqueta: 'Ver las 3 bombas' }) })
      .mockResolvedValueOnce({ content: pide({ ruta: '/administracion/usuarios' }) })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ text: 'Hay 3.' }] } })
    const actuar = vi.fn()
    const { respuesta } = await pensarConIa([], 'bombas', 'SOLICITANTE', actuar)
    expect(respuesta.botones).toEqual([{ etiqueta: 'Ver las 3 bombas', ruta: '/almacen?q=bomba' }])
    expect(actuar).not.toHaveBeenCalled()
    const tercero = vi.mocked(mascotaApi.pensar).mock.calls[2][0]
    expect(tercero.contents.at(-1)?.parts[0].functionResponse?.response.resultado).toMatch(/no está en el menú/)
    vi.mocked(mascotaApi.pensar).mockReset() // las pruebas de abajo cuentan sus propias llamadas
  })
})

describe('describirPaso (lo que se ve en vivo)', () => {
  it('dice lo que pasó de verdad, también cuando no se pudo', () => {
    expect(describirPaso('consultar_api', { ruta: '/api/products?page_size=1' }, '{"total_items":3}')).toBe('Consulté /api/products?page_size=1')
    expect(describirPaso('escribir_en_campo', { campo: 'peso' }, 'No encontré el campo «peso» en la pantalla.')).toBe('No encontré el campo «peso» en la pantalla.')
    expect(describirPaso('buscar_repuestos', { texto: 'bomba' }, '2 repuestos con «bomba», 1 con disponible:\nZJ1 — Bomba')).toBe('2 repuestos con «bomba», 1 con disponible:')
    expect(describirPaso('consultar_api', { ruta: '/api/x' }, 'Error: Sin permiso.')).toBe('Consulté /api/x: no se pudo (Sin permiso.)')
  })
})

describe('pensarConIa (Gemini piensa, el navegador ejecuta con el rol)', () => {
  it('corre la herramienta que pide Gemini, le devuelve el resultado y junta los botones', async () => {
    const pedido = { role: 'model' as const, parts: [{ functionCall: { name: 'buscar_repuestos', args: { texto: 'Bomba' } }, thoughtSignature: 'firma' }] }
    vi.mocked(mascotaApi.pensar)
      .mockResolvedValueOnce({ content: pedido })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ text: 'Hay 1 bomba con stock.' }] } })
    vi.mocked(almacenApi.listarRepuestos).mockResolvedValue({
      repuestos: [{ codigo: 'ZJ1', descripcion: 'Bomba de agua', disponible: 2, unidad: 'UND', activo: true, estante: 'A', fila: '1' }],
    } as unknown as Awaited<ReturnType<typeof almacenApi.listarRepuestos>>)

    const { respuesta, conversa } = await pensarConIa([], '¿tenemos algo para el agua?', 'SOLICITANTE')

    expect(respuesta.texto).toBe('Hay 1 bomba con stock.')
    expect(respuesta.botones?.[0]).toEqual({ etiqueta: 'Ver en el almacén', ruta: '/almacen?q=bomba' })
    const segundo = vi.mocked(mascotaApi.pensar).mock.calls[1][0]
    expect(segundo.contents[1]).toBe(pedido) // la firma de pensamiento vuelve intacta
    expect(segundo.contents[2].parts[0].functionResponse?.response.resultado).toMatch(/ZJ1 — Bomba de agua/)
    expect(segundo.pantallas.map((p) => p.ruta)).toContain('/almacen')
    expect(conversa).toHaveLength(4)
  })

  it('una pantalla fuera del menú del rol no se abre aunque Gemini la pida', async () => {
    vi.mocked(mascotaApi.pensar).mockReset()
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ functionCall: { name: 'ir_a_pantalla', args: { ruta: '/historial' } } }] } })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ text: 'No puedo.' }] } })
    const { respuesta } = await pensarConIa([], 'quiero ver quién guardó', 'CONTROL_CALIDAD')
    expect(respuesta.acciones).toEqual([])
    expect(vi.mocked(mascotaApi.pensar).mock.calls[1][0].contents[2].parts[0].functionResponse?.response.resultado).toMatch(/no está en tu menú/)
  })

  it('lee cualquier consulta GET del catálogo, nunca flujos, archivos ni la conciliación', async () => {
    vi.mocked(apiRequest).mockResolvedValue({ solicitudes: [{ id: 7, estado: 'ENVIADA' }] })
    vi.mocked(mascotaApi.pensar).mockReset()
      .mockResolvedValueOnce({ content: { role: 'model', parts: [
        { functionCall: { name: 'consultar_api', args: { ruta: '/api/almacen/solicitudes?estado=ENVIADA' } } },
        { functionCall: { name: 'consultar_api', args: { ruta: '/api/casos/stream' } } },
        { functionCall: { name: 'consultar_api', args: { ruta: '/api/admin/reconciliation/pending' } } },
      ] } })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ text: 'Hay 1 solicitud por atender.' }] } })
    await pensarConIa([], 'muéstrame las solicitudes pendientes', 'ADMINISTRADOR')
    expect(vi.mocked(apiRequest)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(apiRequest).mock.calls[0][0]).toBe('/api/almacen/solicitudes?estado=ENVIADA')
    const dichos = vi.mocked(mascotaApi.pensar).mock.calls[1][0].contents[2].parts.map((p) => p.functionResponse?.response.resultado)
    expect(dichos[0]).toContain('"estado":"ENVIADA"')
    expect(dichos[1]).toMatch(/no es una lectura permitida/)
    expect(dichos[2]).toMatch(/no es una lectura permitida/)
  })

  it('navega en el momento para seguir trabajando en la pantalla nueva; señalar queda para el final', async () => {
    const actuar = vi.fn((acciones) => { for (const a of acciones) if (a.tipo === 'navegar') window.history.pushState({}, '', a.ruta) })
    vi.mocked(mascotaApi.pensar).mockReset()
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ functionCall: { name: 'ir_a_pantalla', args: { ruta: '/historial' } } }] } })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ functionCall: { name: 'senalar_en_pantalla', args: { texto: 'Filtrar' } } }] } })
      .mockResolvedValueOnce({ content: { role: 'model', parts: [{ text: 'Ahí está el filtro.' }] } })
    const { respuesta } = await pensarConIa([], 'llévame al historial y muéstrame el filtro', 'ADMINISTRADOR', actuar)
    expect(actuar).toHaveBeenCalledWith([{ tipo: 'navegar', ruta: '/historial' }])
    expect(vi.mocked(mascotaApi.pensar).mock.calls[1][0].ruta_actual).toBe('/historial')
    expect(respuesta.acciones).toEqual([{ tipo: 'senalar', texto: 'Filtrar', explicacion: 'Aquí está.' }])
  })
})
