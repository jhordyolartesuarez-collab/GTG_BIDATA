import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ApiClientError } from '../../api/client'
import { ChatMascota } from './ChatMascota'
import { pensarConIa } from './cerebro'
import { responder } from './comandos'

vi.mock('./cerebro', () => ({ pensarConIa: vi.fn() }))
vi.mock('./comandos', () => ({ responder: vi.fn() }))

function escribir(texto: string) {
  fireEvent.change(screen.getByLabelText('Mensaje para la mascota'), { target: { value: texto } })
  fireEvent.submit(screen.getByLabelText('Mensaje para la mascota').closest('form')!)
}

describe('Escríbeme: primero Gemini, las reglas de respaldo', () => {
  beforeEach(() => { vi.mocked(pensarConIa).mockReset(); vi.mocked(responder).mockReset(); sessionStorage.clear() })

  it('con Gemini encendido responde Gemini aunque las reglas «entenderían» la frase', async () => {
    vi.mocked(pensarConIa).mockResolvedValue({ respuesta: { texto: 'Son 37 sin empaque.' }, conversa: [], escritos: [] })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    escribir('muéstrame los productos sin empaque')
    expect(await screen.findByText('Son 37 sin empaque.')).toBeTruthy()
    expect(responder).not.toHaveBeenCalled()
  })

  it('pinta como tabla lo que Gemini manda en Markdown, con su botón para abrir la pantalla', async () => {
    const onAcciones = vi.fn()
    vi.mocked(pensarConIa).mockResolvedValue({
      respuesta: { texto: 'Son **dos**:\n| Modelo | Peso |\n|---|---|\n| ZJ1 | 2 |\n| ZJ2 | 3 |', botones: [{ etiqueta: 'Ver en Productos', ruta: '/productos?pendiente=sin_peso' }] },
      conversa: [], escritos: [],
    })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={onAcciones} />)
    escribir('productos sin peso')
    expect(await screen.findByRole('table')).toBeTruthy()
    expect(screen.getAllByRole('columnheader').map((c) => c.textContent)).toEqual(['Modelo', 'Peso'])
    expect(screen.getByRole('button', { name: 'Copiar para Excel (2 filas)' })).toBeTruthy()
    expect(screen.getByText('dos').tagName).toBe('STRONG')
    fireEvent.click(screen.getByRole('button', { name: 'Ver en Productos' }))
    expect(onAcciones).toHaveBeenCalledWith([{ tipo: 'navegar', ruta: '/productos?pendiente=sin_peso' }])
  })

  it('con Gemini apagado responden las reglas y no se le vuelve a preguntar', async () => {
    vi.mocked(pensarConIa).mockRejectedValue(new ApiClientError(503, 'MASCOTA_IA_APAGADA', 'apagada'))
    vi.mocked(responder).mockResolvedValue({ texto: 'Vamos a Lista de productos.' })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    escribir('lista de productos')
    expect(await screen.findByText('Vamos a Lista de productos.')).toBeTruthy()
    escribir('otra vez')
    await waitFor(() => expect(responder).toHaveBeenCalledTimes(2))
    expect(pensarConIa).toHaveBeenCalledTimes(1)
  })

  it('muestra lo que hizo paso a paso y deshace lo que escribió', async () => {
    const peso = document.body.appendChild(Object.assign(document.createElement('input'), { value: '2.5' }))
    vi.mocked(pensarConIa).mockImplementation(async (_c, _f, _r, _a, alPaso) => {
      alPaso?.('Leí la pantalla')
      alPaso?.('Escribí «2.5» en «Peso».')
      return { respuesta: { texto: 'Listo, revisa y guarda.' }, conversa: [], escritos: [{ el: peso, nombre: 'Peso', antes: '1', despues: '2.5' }] }
    })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    escribir('pon 2,5 de peso')
    expect(await screen.findByText('Lo que hice (2 pasos)')).toBeTruthy()
    expect(screen.getByText('Escribí «2.5» en «Peso».')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Deshacer lo que escribí' }))
    expect(peso.value).toBe('1')
    expect(screen.getByText('Dejé como estaba: «Peso».')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Deshacer lo que escribí' })).toBeNull()
    peso.remove()
  })
})

describe('dictar por voz (fase 7E)', () => {
  type Oyente = { onresult?: (e: unknown) => void; onerror?: (e: unknown) => void; onend?: () => void; start: () => void }
  let oyente: Oyente
  const frase = (texto: string, isFinal: boolean) => ({ results: [Object.assign([{ transcript: texto }], { isFinal })] })
  beforeEach(() => {
    vi.mocked(pensarConIa).mockReset(); sessionStorage.clear()
    vi.stubGlobal('webkitSpeechRecognition', class { constructor() { oyente = this as unknown as Oyente } start() {} stop() {} abort() {} })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('suma lo dictado a lo escrito y lo envía al terminar la frase', async () => {
    vi.mocked(pensarConIa).mockResolvedValue({ respuesta: { texto: 'Le falta el peso.' }, conversa: [], escritos: [] })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    fireEvent.change(screen.getByLabelText('Mensaje para la mascota'), { target: { value: 'oye' } })
    fireEvent.click(screen.getByRole('button', { name: 'Dictar por voz' }))
    act(() => oyente.onresult?.(frase('qué le falta', false)))
    expect((screen.getByLabelText('Mensaje para la mascota') as HTMLTextAreaElement).value).toBe('oye qué le falta')
    act(() => oyente.onresult?.(frase('qué le falta a ZJ1', true)))
    expect(await screen.findByText('Le falta el peso.')).toBeTruthy()
    expect(vi.mocked(pensarConIa).mock.calls[0][1]).toBe('oye qué le falta a ZJ1')
  })

  it('dice por qué no pudo escuchar', () => {
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Dictar por voz' }))
    act(() => { oyente.onerror?.({ error: 'not-allowed' }); oyente.onend?.() })
    expect(screen.getByRole('alert').textContent).toBe('El navegador no tiene permiso para usar el micrófono.')
    expect(screen.getByRole('button', { name: 'Dictar por voz' })).toBeTruthy()
  })
})
