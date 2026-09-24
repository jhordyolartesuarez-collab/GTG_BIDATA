// Tanda C (2026-09-24, reporte de Jhordy: "el modo horizontal sigue sin ser
// estricto, aunque tenga el modo vertical activado llega a rotar sin
// problemas"): en vertical, el disparador queda deshabilitado y aparece el
// aviso "Gira el celular" -- ver CameraCapture.tsx, punto (b). El bloqueo
// real de orientación (a, `screen.orientation.lock`) y la garantía final
// sobre el dato (c, rotar si el frame salió vertical) no son observables sin
// jsdom real de canvas/pantalla completa -- se cubren por lectura de código,
// no acá.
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

describe('CameraCapture -- Tanda C: horizontal estricto', () => {
  beforeEach(() => {
    mockGetUserMedia()
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('en vertical muestra el aviso "Gira el celular" y deshabilita el disparador', async () => {
    mockMatchMedia(false)
    render(<CameraCapture {...props} />)

    expect(await screen.findByText('Gira el celular a modo horizontal')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeDisabled()
  })

  it('en horizontal no muestra el aviso y el disparador queda habilitado', async () => {
    mockMatchMedia(true)
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('sin matchMedia (jsdom por defecto) nunca bloquea el disparador -- comportamiento previo intacto', async () => {
    // A propósito NO se llama a mockMatchMedia: prueba el fallback real.
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Cerrar cámara' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })
})
