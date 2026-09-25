// La cámara de fotos-fuentes dispara en vertical y en horizontal (2026-09-25,
// se quitó el "horizontal estricto" de la Tanda C: en vertical el disparador
// queda habilitado y no hay aviso de girar el celular).
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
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
})
