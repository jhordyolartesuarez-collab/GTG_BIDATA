import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { VisorImagen, type ItemVisor } from './VisorImagen'

// jsdom no carga imágenes ni mide nada: se simulan el tamaño del área y el de la foto.
function medirArea(ancho = 400, alto = 800) {
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => ancho })
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => alto })
}

function cargarFoto(img: HTMLImageElement, w = 2000, h = 1500) {
  Object.defineProperty(img, 'naturalWidth', { configurable: true, value: w })
  Object.defineProperty(img, 'naturalHeight', { configurable: true, value: h })
  fireEvent.load(img)
}

const foto = (n: number, extra: Partial<ItemVisor> = {}): ItemVisor => ({ src: `/f/${n}.jpg`, ...extra })
const imagenVisible = () => screen.getByRole('dialog').querySelector('img') as HTMLImageElement

beforeEach(() => {
  medirArea()
  // Las imágenes precargadas (`new Image()`) terminan de cargar al instante.
  vi.stubGlobal('Image', class {
    onload: (() => void) | null = null
    set src(_: string) { queueMicrotask(() => this.onload?.()) }
  })
})

describe('VisorImagen', () => {
  it('muestra la foto, sus medidas reales y cierra con el botón', async () => {
    const onCerrar = vi.fn()
    render(<VisorImagen items={[foto(1)]} onCerrar={onCerrar} />)
    cargarFoto(imagenVisible())

    expect(screen.getByText('2000 × 1500 px')).toBeInTheDocument()
    expect(screen.getByText('20 %')).toBeInTheDocument() // ajustada al ancho de 400 px
    await userEvent.setup().click(screen.getByRole('button', { name: 'Cerrar vista previa' }))
    expect(onCerrar).toHaveBeenCalled()
  })

  it('"Tamaño original" pide el archivo sin reducir y lo deja a 1:1', async () => {
    render(<VisorImagen items={[foto(1, { src: '/grande.jpg', srcInicial: '/chica.jpg', srcOriginal: '/original.jpg' })]} onCerrar={() => {}} />)
    // Primero la miniatura que ya estaba en pantalla; cuando baja la grande, esa.
    expect(imagenVisible().getAttribute('src')).toBe('/chica.jpg')
    await vi.waitFor(() => expect(imagenVisible().getAttribute('src')).toBe('/grande.jpg'))
    cargarFoto(imagenVisible(), 1600, 1200)

    await userEvent.setup().click(screen.getByRole('button', { name: 'Tamaño original' }))
    await vi.waitFor(() => expect(imagenVisible().getAttribute('src')).toBe('/original.jpg'))
    cargarFoto(imagenVisible(), 2000, 1500)

    expect(await screen.findByText('100 % · tamaño original')).toBeInTheDocument()
  })

  it('sin srcOriginal, "Tamaño original" amplía la misma foto a 1:1', async () => {
    render(<VisorImagen items={[foto(1)]} onCerrar={() => {}} />)
    cargarFoto(imagenVisible())

    await userEvent.setup().click(screen.getByRole('button', { name: 'Tamaño original' }))

    expect(screen.getByText('100 % · tamaño original')).toBeInTheDocument()
    expect(imagenVisible().getAttribute('src')).toBe('/f/1.jpg')
  })

  it('"Ajustar" vuelve a ver la foto entera', async () => {
    const user = userEvent.setup()
    render(<VisorImagen items={[foto(1)]} onCerrar={() => {}} />)
    cargarFoto(imagenVisible())
    await user.click(screen.getByRole('button', { name: 'Tamaño original' }))

    await user.click(screen.getByRole('button', { name: 'Ajustar a la pantalla' }))

    expect(screen.getByText('20 %')).toBeInTheDocument()
  })

  it('el enlace de descarga apunta al archivo original con un nombre propio', () => {
    render(<VisorImagen items={[foto(1, { srcOriginal: '/original.jpg', nombre: 'AB-1_llego.jpg' })]} onCerrar={() => {}} />)

    const enlace = screen.getByRole('link', { name: 'Descargar foto' })
    expect(enlace.getAttribute('href')).toBe('/original.jpg')
    expect(enlace.getAttribute('download')).toBe('AB-1_llego.jpg')
  })

  it('con varias fotos se recorre con las flechas del teclado y se cuenta cuál es', async () => {
    const user = userEvent.setup()
    render(<VisorImagen items={[foto(1), foto(2), foto(3)]} inicio={1} onCerrar={() => {}} />)
    expect(screen.getByText('2 de 3')).toBeInTheDocument()
    expect(imagenVisible().getAttribute('src')).toBe('/f/2.jpg')

    await user.keyboard('{ArrowRight}')
    expect(screen.getByText('3 de 3')).toBeInTheDocument()
    expect(imagenVisible().getAttribute('src')).toBe('/f/3.jpg')

    await user.keyboard('{ArrowRight}') // ya es la última: se queda
    expect(screen.getByText('3 de 3')).toBeInTheDocument()
    await user.keyboard('{ArrowLeft}{ArrowLeft}')
    expect(imagenVisible().getAttribute('src')).toBe('/f/1.jpg')
  })

  it('las zonas de los lados pasan de foto sin que el área se quede con el puntero', async () => {
    // El área captura el puntero al bajar (para arrastrar): si la zona lo dejara subir, el clic
    // terminaría en el área y la zona nunca respondería (el bug de las flechas del visor).
    const capturar = vi.fn()
    Element.prototype.setPointerCapture = capturar
    const user = userEvent.setup()
    render(<VisorImagen items={[foto(1), foto(2), foto(3)]} onCerrar={() => {}} />)
    expect(screen.queryByRole('button', { name: 'Foto anterior' })).not.toBeInTheDocument() // está en la primera

    fireEvent.pointerDown(screen.getByRole('button', { name: 'Foto siguiente' }), { pointerId: 1 })
    expect(capturar).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Foto siguiente' }))
    expect(screen.getByText('2 de 3')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Foto anterior' }))
    expect(screen.getByText('1 de 3')).toBeInTheDocument()
  })

  it('con una sola foto no muestra contador ni flechas', () => {
    render(<VisorImagen items={[foto(1)]} onCerrar={() => {}} />)
    expect(screen.queryByText(/ de /)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Foto siguiente' })).not.toBeInTheDocument()
  })

  it('Escape cierra el visor', async () => {
    const onCerrar = vi.fn()
    render(<VisorImagen items={[foto(1)]} onCerrar={onCerrar} />)
    await userEvent.setup().keyboard('{Escape}')
    expect(onCerrar).toHaveBeenCalled()
  })

  it('la rueda del ratón acerca la foto', () => {
    render(<VisorImagen items={[foto(1)]} onCerrar={() => {}} />)
    cargarFoto(imagenVisible())

    fireEvent.wheel(screen.getByTestId('area-visor'), { deltaY: -400, clientX: 200, clientY: 400 })

    expect(screen.queryByText('20 %')).not.toBeInTheDocument()
  })
})
