import { describe, it, expect, vi, afterEach } from 'vitest'
import { apiRequest, marcarGestoDeMascota } from './client'

describe('candado de la mascota (fase 6)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('justo después de un gesto suyo no sale ninguna escritura, salvo borradores y la propia mascota', async () => {
    const fetchFalso = vi.fn(async () => new Response(
      JSON.stringify({ success: true, data: {}, errors: [], warnings: [], metadata: {}, request_id: 'r' }), { status: 200 }))
    vi.stubGlobal('fetch', fetchFalso)
    marcarGestoDeMascota()
    await expect(apiRequest('/api/fotos-fuentes/control/1/estado', { method: 'POST', body: {} }))
      .rejects.toMatchObject({ codigo: 'MASCOTA_NO_GUARDA' })
    expect(fetchFalso).not.toHaveBeenCalled()
    await apiRequest('/api/products') // leer, sí
    await apiRequest('/api/drafts', { method: 'POST', body: {} }) // el borrador se guarda solo
    await apiRequest('/api/mascota/pensar', { method: 'POST', body: {} })
    expect(fetchFalso).toHaveBeenCalledTimes(3)
    marcarGestoDeMascota(0) // pasado el gesto, la escritura de la persona sale normal
    await apiRequest('/api/fotos-fuentes/control/1/estado', { method: 'POST', body: {} })
    expect(fetchFalso).toHaveBeenCalledTimes(4)
  })
})
