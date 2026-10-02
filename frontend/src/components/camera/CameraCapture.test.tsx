// La cámara de fotos-fuentes dispara en vertical y en horizontal (2026-09-25,
// se quitó el "horizontal estricto" de la Tanda C: en vertical el disparador
// queda habilitado y no hay aviso de girar el celular).
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { CameraCapture } from './CameraCapture'

function mockMatchMedia(matches: boolean) {
  const mock = vi.fn().mockImplementation((query: string) => ({
    matches,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  vi.stubGlobal('matchMedia', mock)
}

function mockGetUserMedia() {
  const fakeStream = { getTracks: () => [] } as unknown as MediaStream
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia: vi.fn().mockResolvedValue(fakeStream) },
  })
}

const props = {
  grupos: [{ valor: 'MAN', etiqueta: 'Manual' }],
  grupoInicial: 'MAN' as const,
  onCaptura: vi.fn(),
  onCorregida: vi.fn(),
  estadoPorId: {},
  onCerrar: vi.fn(),
  onNoSoportado: vi.fn(),
}

describe('CameraCapture -- orientación', () => {
  beforeEach(() => {
    mockGetUserMedia()
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('en vertical no muestra aviso y el disparador queda habilitado', async () => {
    mockMatchMedia(false)
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('en horizontal no muestra aviso y el disparador queda habilitado', async () => {
    mockMatchMedia(true)
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('sin matchMedia (jsdom por defecto) el disparador queda habilitado', async () => {
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('la cámara es SIEMPRE oscura (tokens de Luna + texto propio): sin esto el chip de grupo activo salía claro sobre claro', async () => {
    // Incidente 2026-09-25: dentro del visor (`.visor-marco`, texto claro heredado) o con
    // un tema claro, el chip "Producto" activo quedaba con contraste ~1:1 (medido en
    // Chromium: 1.03 en Sol, 11.6 con este arreglo). El color real no se puede medir en jsdom.
    render(<CameraCapture {...props} />)

    const camara = await screen.findByRole('dialog', { name: 'Cámara' })
    expect(camara).toHaveClass('visor-oscuro')
    expect(camara.className).toContain('text-[var(--color-text)]')
  })

  it('las sugerencias se muestran solo si se pasan, sin tapar el disparador', async () => {
    const { unmount } = render(<CameraCapture {...props} sugerencias={['Primer plano del daño']} />)
    expect(await screen.findByText('Primer plano del daño')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
    unmount()

    render(<CameraCapture {...props} />)
    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByText('Fotos sugeridas')).not.toBeInTheDocument()
  })

  it('la foto de referencia se ve junto a los grupos y se agranda al tocarla', async () => {
    const { unmount } = render(<CameraCapture {...props} referenciaUrl="/ref.jpg" />)
    await userEvent.click(await screen.findByRole('button', { name: 'Ver foto de referencia' }))
    expect(screen.getByRole('img', { name: 'Foto de referencia' })).toHaveAttribute('src', '/ref.jpg')
    unmount()

    render(<CameraCapture {...props} />)
    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByRole('button', { name: 'Ver foto de referencia' })).not.toBeInTheDocument()
  })
})
