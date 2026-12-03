import { describe, it, expect, vi, afterEach } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { recolectarHallazgos } from './hallazgos'
import { Mascota } from './Mascota'
import { crearMotor } from './motor'
import { useAuth } from '../../features/auth/AuthContext'

vi.mock('../../features/auth/AuthContext', () => ({ useAuth: vi.fn() }))

describe('recolectarHallazgos', () => {
  afterEach(() => { document.body.innerHTML = '' })

  it('junta solo lo que la pantalla ya marca, ordenado por gravedad, y salta lo oculto y lo propio', () => {
    document.body.innerHTML = `
      <button data-mascota-aviso="Tienes 2 avisos sin leer" data-mascota-gravedad="baja">campana</button>
      <main id="contenido">
        <label for="cant">Cantidad</label><input id="cant" aria-invalid="true">
        <p role="alert">No se pudo guardar: el modelo ya existe.</p>
        <div hidden><p role="alert">Error viejo escondido</p></div>
        <div class="mascota-capa"><p role="alert">globo de la mascota</p></div>
      </main>
      <p role="alert">Fuera del contenido: no cuenta</p>`
    const hallazgos = recolectarHallazgos()
    expect(hallazgos.map((h) => [h.gravedad, h.texto])).toEqual([
      ['alta', 'No se pudo guardar: el modelo ya existe.'],
      ['media', 'Revisa «Cantidad».'],
      ['baja', ''],
    ])
    expect(hallazgos[2].titulo).toBe('Tienes 2 avisos sin leer')
    expect(hallazgos[1].enfocable).toBe(true)
  })

  it('solo lleva a rutas internas de la app (fase 2)', () => {
    document.body.innerHTML = `
      <div data-mascota-aviso="interno" data-mascota-ir="/productos/editar?modelo=A&pendiente=peso"></div>
      <div data-mascota-aviso="externo" data-mascota-ir="https://otro.sitio"></div>
      <div data-mascota-aviso="protocolo relativo" data-mascota-ir="//otro.sitio"></div>`
    expect(recolectarHallazgos().map((h) => h.ir)).toEqual(['/productos/editar?modelo=A&pendiente=peso', undefined, undefined])
  })
})

describe('menú al tocar a Bit', () => {
  afterEach(() => { vi.restoreAllMocks(); document.body.innerHTML = '' })

  it('ofrece Revisar, Escríbeme y Ocultar, sin Dormir ni Cambiar de personaje', async () => {
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(1)
    Element.prototype.setPointerCapture = vi.fn()
    document.elementFromPoint = () => null
    document.body.innerHTML = `<div class="mascota-capa"><div id="m"><svg><ellipse id="s"/><g id="r"/></svg></div><div id="g" hidden></div><div id="i" hidden></div></div>`
    const el = <T extends Element>(id: string) => document.getElementById(id) as unknown as T
    const abrirChat = vi.fn()
    const motor = crearMotor(
      { mascota: el('m'), raiz: el('r'), sombra: el('s'), globo: el('g'), insignia: el('i') },
      { reducirMovimiento: () => false, guardando: () => false, recolectar: () => [], alOcultar: vi.fn(), navegar: vi.fn(), abrirChat },
    )
    fireEvent.pointerDown(el('m'))
    fireEvent.pointerUp(el('m'))
    expect(screen.getAllByRole('button').map((b) => [b.textContent, b.title])).toEqual([
      ['Revisar', 'Revisar esta pantalla'], ['Escríbeme', 'Escríbeme'], ['Ocultar', 'Ocultar'],
    ])
    fireEvent.click(screen.getByRole('button', { name: 'Escríbeme' }))
    await vi.waitFor(() => expect(abrirChat).toHaveBeenCalled())
    motor.destruir()
  })
})

describe('Mascota', () => {
  const conUsuario = (permisos: string[]) =>
    vi.mocked(useAuth).mockReturnValue({
      user: { username: 'JOLARTE', role: 'ADMINISTRADOR', permisos },
      loading: false, login: vi.fn(), logout: vi.fn(),
    })
  const pintar = () => render(<MemoryRouter><Mascota /></MemoryRouter>)

  it('sin el permiso MASCOTA no monta nada', () => {
    conUsuario([])
    const { container } = pintar()
    expect(container).toBeEmptyDOMElement()
  })

  it('con el permiso aparece en una capa que no recibe toques', () => {
    conUsuario(['MASCOTA'])
    pintar()
    const mascota = screen.getByRole('img', { name: /Mascota/ })
    expect(mascota.closest('.mascota-capa')).not.toBeNull()
  })

  it('siempre es Bit, aunque antes hubiera elegido otro personaje', () => {
    localStorage.setItem('gtg_mascota_personaje_JOLARTE', 'pulpo')
    conUsuario(['MASCOTA'])
    const { container } = pintar()
    expect(container.querySelector('.p-antena')).not.toBeNull()
    expect(container.querySelector('.p-tentaculo')).toBeNull()
  })

  it('la tecla «|» abre y cierra el chat, pero no mientras se escribe en un campo', () => {
    conUsuario(['MASCOTA'])
    pintar()
    fireEvent.keyDown(window, { key: '|' })
    const entrada = screen.getByRole('textbox')
    fireEvent.keyDown(entrada, { key: '|' })
    expect(screen.getByRole('textbox')).toBeInTheDocument()
    fireEvent.keyDown(document.body, { key: '|' })
    expect(screen.queryByRole('textbox')).toBeNull()
  })
})
