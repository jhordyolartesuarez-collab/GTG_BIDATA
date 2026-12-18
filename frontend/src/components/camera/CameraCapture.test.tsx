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

    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('en horizontal no muestra aviso y el disparador queda habilitado', async () => {
    mockMatchMedia(true)
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByText('Gira el celular a modo horizontal')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('muestra siempre el modelo que se está fotografiando', async () => {
    render(<CameraCapture {...props} modelo="TWLC1256-SP-55" />)

    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.getByText('TWLC1256-SP-55')).toBeInTheDocument()
  })

  it('sin matchMedia (jsdom por defecto) el disparador queda habilitado', async () => {
    render(<CameraCapture {...props} />)

    await screen.findByRole('button', { name: 'Listo' })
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

  it('la foto de referencia se ve junto a los grupos y se agranda al tocarla', async () => {
    const { unmount } = render(<CameraCapture {...props} referencias={['/ref.jpg']} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Ver foto de referencia' }))
    expect(screen.getByRole('img', { name: 'Foto de referencia' })).toHaveAttribute('src', '/ref.jpg')
    unmount()

    render(<CameraCapture {...props} />)
    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByRole('button', { name: 'Ver foto de referencia' })).not.toBeInTheDocument()
  })

  it('varias fotos de referencia se recorren deslizando (sin flechas) y la descripción se ve completa', async () => {
    const descripcion = 'Set de herramientas de 218 piezas con taladro 20V, maletín, 3 baterías y cargador'
    render(<CameraCapture {...props} referencias={['/r0.jpg', '/r1.jpg']} descripcion={descripcion} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Ver foto de referencia' }))

    expect(screen.getAllByRole('img', { name: 'Foto de referencia' })).toHaveLength(2)
    expect(screen.getByText(/Foto 1 de 2/)).toBeInTheDocument()
    expect(screen.getByText(descripcion)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /siguiente|anterior|avanzar|retroceder/i })).not.toBeInTheDocument()
  })

  it('sin foto de referencia pero con descripción, igual se puede abrir el panel', async () => {
    render(<CameraCapture {...props} descripcion="Taladro percutor 20V" />)
    await userEvent.click(await screen.findByRole('button', { name: 'Ver foto de referencia' }))
    expect(screen.getByText('Taladro percutor 20V')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Foto de referencia' })).not.toBeInTheDocument()
  })

  it('con ficha: botón «Ficha» arriba y pestañas Foto | Ficha técnica en el mismo panel', async () => {
    render(<CameraCapture {...props} referencias={['/ref.jpg']} ficha={<p>Voltaje 20 V</p>} />)
    await userEvent.click(await screen.findByRole('button', { name: /Ficha/ }))
    expect(screen.getByText('Voltaje 20 V')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Foto de referencia' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: 'Foto' }))
    expect(screen.getByRole('img', { name: 'Foto de referencia' })).toBeInTheDocument()
    expect(screen.queryByText('Voltaje 20 V')).not.toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('button', { name: 'Ocultar foto de referencia' }).at(-1)!)
    expect(screen.queryByRole('tab', { name: 'Foto' })).not.toBeInTheDocument()
  })

  it('mantener presionada una foto subida y soltarla en la papelera la borra', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    Object.defineProperty(HTMLVideoElement.prototype, 'videoWidth', { configurable: true, get: () => 1080 })
    Object.defineProperty(HTMLVideoElement.prototype, 'videoHeight', { configurable: true, get: () => 1920 })
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage: vi.fn(), clearRect: vi.fn() } as never)
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((cb) => cb(new Blob(['x'], { type: 'image/jpeg' })))
    URL.createObjectURL = vi.fn(() => 'blob:foto')
    const onBorrar = vi.fn()
    const onCaptura = vi.fn()
    render(<CameraCapture {...props} onCaptura={onCaptura} onBorrar={onBorrar} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Tomar foto' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Ver lo tomado: 1' })) // la tira se abre desde la miniatura
    const miniatura = await screen.findByRole('button', { name: 'Ver foto 1' })
    const id = onCaptura.mock.calls[0][0].id

    fireEvent.pointerDown(miniatura, { clientX: 10, clientY: 10, pointerId: 1 })
    await act(async () => { await vi.advanceTimersByTimeAsync(500) })
    const papelera = screen.getByText('Arrastra aquí para borrar')
    document.elementFromPoint = vi.fn(() => papelera)
    fireEvent.pointerMove(miniatura, { clientX: 10, clientY: -80, pointerId: 1 })
    expect(screen.getByText('Suelta para borrar')).toBeInTheDocument()
    fireEvent.pointerUp(miniatura, { pointerId: 1 })

    expect(onBorrar).toHaveBeenCalledWith(id)
    await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Ver foto 1' })).not.toBeInTheDocument())
    expect(screen.queryByText(/para borrar/)).not.toBeInTheDocument()
    vi.useRealTimers()
  })

  it('las fotos sin subir se ven siempre con la cámara abierta, y en rojo si la cola se detuvo', async () => {
    const { rerender } = render(<CameraCapture {...props} sinSubir={{ total: 3, conError: false }} />)
    expect(await screen.findByText(/3 sin subir/)).toBeInTheDocument()
    rerender(<CameraCapture {...props} sinSubir={{ total: 3, conError: true }} />)
    expect(screen.getByText(/⚠ 3 sin subir/)).toBeInTheDocument()
    rerender(<CameraCapture {...props} sinSubir={{ total: 0, conError: false }} />)
    expect(screen.queryByText(/sin subir/)).not.toBeInTheDocument()
  })
})

// --- 2026-10-05: reglas por tipo de foto, guía de hoja, video propio y cámara del celular ---------

import { act, fireEvent } from '@testing-library/react'

// El worker real necesita OpenCV: se reemplaza por uno falso que deja mandar "contornos" a mano.
const fake = vi.hoisted(() => {
  const escuchas = new Set<(e: { data: unknown }) => void>()
  return {
    escuchas,
    worker: {
      postMessage: vi.fn(),
      addEventListener: (_: string, cb: (e: { data: unknown }) => void) => escuchas.add(cb),
      removeEventListener: (_: string, cb: (e: { data: unknown }) => void) => escuchas.delete(cb),
    },
  }
})
vi.mock('./scannerWorkerSingleton', () => ({
  obtenerWorkerEscaner: () => fake.worker,
  obtenerEstadoWorkerEscaner: () => 'listo',
  suscribirseEstadoWorkerEscaner: () => () => undefined,
  precalentarWorkerEscaner: () => undefined,
}))

const emitirContorno = (puntos: { x: number; y: number }[] | null, nitidez: number | null = 3000) =>
  act(() => { fake.escuchas.forEach((cb) => cb({ data: { tipo: 'contorno', puntos, nitidez } })) })

// El cuadro de detección por defecto es 320 x 427: una hoja entera, llenándolo, con margen.
const HOJA_BIEN = [{ x: 20, y: 25 }, { x: 300, y: 25 }, { x: 300, y: 400 }, { x: 20, y: 400 }]

const MANUAL = { valor: 'MAN', etiqueta: 'Manual', enMenu: true, exigeHoja: true, regla: 'Solo hojas legibles, una por una.', consejos: ['Las 4 esquinas a la vista'] }
const PRODUCTO = { valor: 'ALLI', etiqueta: 'Producto', enMenu: true, video: true, regla: 'Producto en buen estado, sin observaciones.' }

describe('CameraCapture -- Manual: solo hojas, con guía', () => {
  beforeEach(() => {
    vi.stubGlobal('Worker', class {}) // jsdom no tiene Web Workers; el worker real está reemplazado arriba
    mockGetUserMedia()
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
    fake.escuchas.clear()
    fake.worker.postMessage.mockClear()
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  const manual = (extra = {}) => ({ ...props, grupos: [MANUAL], grupoInicial: 'MAN' as const, onCaptura: vi.fn(), ...extra })

  it('el disparador espera a que la guía vea la hoja entera y lo dice', async () => {
    render(<CameraCapture {...manual()} />)
    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeDisabled()
    expect(screen.getByRole('status')).toHaveTextContent('Busca la hoja')

    emitirContorno([{ x: 0, y: 25 }, { x: 300, y: 25 }, { x: 300, y: 400 }, { x: 0, y: 400 }]) // cortada
    expect(screen.getByRole('status')).toHaveTextContent('Se corta la hoja')
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeDisabled()

    emitirContorno([{ x: 90, y: 120 }, { x: 230, y: 120 }, { x: 230, y: 280 }, { x: 90, y: 280 }]) // chica
    expect(screen.getByRole('status')).toHaveTextContent('Acerca el celular')

    emitirContorno(HOJA_BIEN)
    emitirContorno(HOJA_BIEN, 3000)
    expect(screen.getByRole('status')).toHaveTextContent('Hoja lista')
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })

  it('una hoja borrosa no se deja fotografiar', async () => {
    render(<CameraCapture {...manual()} />)
    await screen.findByRole('button', { name: 'Listo' })

    emitirContorno(HOJA_BIEN, 40)
    expect(screen.getByRole('status')).toHaveTextContent('Enfoca')
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeDisabled()
  })

  it('la regla del tipo se ve sobre la imagen y el detalle se abre con ⓘ', async () => {
    render(<CameraCapture {...manual()} />)
    await screen.findByRole('button', { name: 'Listo' })

    expect(screen.getByText(/Solo hojas legibles, una por una\./)).toBeInTheDocument()
    expect(screen.queryByText('Las 4 esquinas a la vista')).not.toBeInTheDocument()
    await userEvent.click(screen.getByText(/Solo hojas legibles/))
    expect(screen.getByText('Las 4 esquinas a la vista')).toBeInTheDocument()
  })

  it('sin lograr una hoja lista en un rato, ofrece fotografiar sin guía (nunca deja sin salida)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    render(<CameraCapture {...manual()} />)
    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByRole('button', { name: /sin guía/ })).not.toBeInTheDocument()

    await act(async () => { await vi.advanceTimersByTimeAsync(8100) })
    const salida = screen.getByRole('button', { name: /No detecta mi hoja/ })
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(salida)

    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
    expect(screen.getByText(/Sin guía: asegúrate de que la hoja se lea completa/)).toBeInTheDocument()
  })

  it('con "Auto" dispara solo tras unas mediciones seguidas con la hoja lista, y una sola vez por hoja', async () => {
    Object.defineProperty(HTMLVideoElement.prototype, 'videoWidth', { configurable: true, get: () => 1080 })
    Object.defineProperty(HTMLVideoElement.prototype, 'videoHeight', { configurable: true, get: () => 1920 })
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      drawImage: vi.fn(), getImageData: vi.fn(), clearRect: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), closePath: vi.fn(), stroke: vi.fn(),
    } as never)
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((cb) => cb(new Blob(['x'], { type: 'image/jpeg' })))
    const onCaptura = vi.fn()
    render(<CameraCapture {...manual({ onCaptura })} />)
    await screen.findByRole('button', { name: 'Listo' })

    for (let i = 0; i < 4; i++) emitirContorno(HOJA_BIEN)
    expect(onCaptura).not.toHaveBeenCalled() // todavía no: la hoja tiene que quedarse quieta un momento
    emitirContorno(HOJA_BIEN)
    await vi.waitFor(() => expect(onCaptura).toHaveBeenCalledTimes(1))
    expect(onCaptura.mock.calls[0][0]).toMatchObject({ grupo: 'MAN', esperaCorregida: true })

    for (let i = 0; i < 10; i++) emitirContorno(HOJA_BIEN) // sigue la misma hoja: no repite
    expect(onCaptura).toHaveBeenCalledTimes(1)
  })

  it('con "Auto" apagado nunca dispara solo', async () => {
    const onCaptura = vi.fn()
    render(<CameraCapture {...manual({ onCaptura })} />)
    await screen.findByRole('button', { name: 'Listo' })
    await userEvent.click(screen.getByRole('button', { name: 'Auto ON' }))

    for (let i = 0; i < 12; i++) emitirContorno(HOJA_BIEN)
    expect(onCaptura).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Tomar foto' })).toBeEnabled()
  })
})

describe('CameraCapture -- video dentro del sistema', () => {
  class GrabadoraFalsa {
    static ultima: GrabadoraFalsa | null = null
    static isTypeSupported = () => true
    state = 'inactive'
    mimeType = 'video/mp4'
    ondataavailable: ((e: { data: Blob }) => void) | null = null
    onstop: (() => void) | null = null
    flujo: unknown
    opciones: unknown
    constructor(flujo: unknown, opciones: unknown) {
      this.flujo = flujo
      this.opciones = opciones
      GrabadoraFalsa.ultima = this
    }
    start() { this.state = 'recording'; this.ondataavailable?.({ data: new Blob(['video'], { type: 'video/mp4' }) }) }
    stop() { this.state = 'inactive'; this.onstop?.() }
  }

  beforeEach(() => {
    const pistaVideo = { stop: vi.fn() }
    const flujo = { getTracks: () => [pistaVideo], getVideoTracks: () => [pistaVideo], getAudioTracks: () => [] }
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn().mockResolvedValue(flujo), enumerateDevices: vi.fn().mockResolvedValue([]) },
    })
    vi.stubGlobal('MediaRecorder', GrabadoraFalsa)
    vi.stubGlobal('MediaStream', class {
      pistas: unknown[]
      constructor(pistas: unknown[]) { this.pistas = pistas }
    })
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
    URL.createObjectURL = vi.fn(() => 'blob:video')
    URL.revokeObjectURL = vi.fn()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  const conVideo = (extra = {}) => ({ ...props, grupos: [PRODUCTO], grupoInicial: 'ALLI' as const, onVideo: vi.fn(), ...extra })

  it('Producto ofrece foto o video; el video se graba aquí y se entrega al detener', async () => {
    const onVideo = vi.fn()
    render(<CameraCapture {...conVideo({ onVideo })} />)
    await screen.findByRole('button', { name: 'Listo' })
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: 'Video' }))
    await user.click(screen.getByRole('button', { name: 'Grabar video' }))
    expect(await screen.findByRole('timer', { name: 'Grabando' })).toBeInTheDocument()
    expect(GrabadoraFalsa.ultima?.opciones).toMatchObject({ mimeType: expect.stringContaining('video/mp4') })

    await user.click(screen.getByRole('button', { name: 'Detener grabación' }))
    await vi.waitFor(() => expect(onVideo).toHaveBeenCalledTimes(1))
    const video = onVideo.mock.calls[0][0]
    expect(video).toMatchObject({ grupo: 'ALLI', sinAudio: true }) // sin micrófono en la prueba
    expect(video.blob.size).toBeGreaterThan(0)
    await user.click(screen.getByRole('button', { name: 'Ver lo tomado: 1' }))
    expect(screen.getByRole('button', { name: /Ver video/ })).toBeInTheDocument() // queda en la tira
  })

  it('un grupo sin video (Manual) no ofrece grabar', async () => {
    render(<CameraCapture {...conVideo({ grupos: [{ valor: 'MAN', etiqueta: 'Manual' }], grupoInicial: 'MAN' })} />)
    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByRole('radio', { name: /Video/ })).not.toBeInTheDocument()
  })

  it('sin onVideo no se ofrece grabar (el padre decide)', async () => {
    render(<CameraCapture {...conVideo({ onVideo: undefined })} />)
    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByRole('radio', { name: /Video/ })).not.toBeInTheDocument()
  })

  it('cerrar la cámara en plena grabación no pierde el video', async () => {
    const onVideo = vi.fn()
    render(<CameraCapture {...conVideo({ onVideo })} />)
    await screen.findByRole('button', { name: 'Listo' })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Video' }))
    await user.click(screen.getByRole('button', { name: 'Grabar video' }))
    await screen.findByRole('timer', { name: 'Grabando' })

    await user.click(screen.getByRole('button', { name: 'Listo' }))

    await vi.waitFor(() => expect(onVideo).toHaveBeenCalledTimes(1))
  })
})

describe('CameraCapture -- la cámara del celular, sin salir de la app', () => {
  function celular(capacidades: Record<string, unknown>, camaras = 1) {
    const aplicar = vi.fn().mockResolvedValue(undefined)
    const pista = { stop: vi.fn(), getCapabilities: () => capacidades, getSettings: () => ({ deviceId: 'cam0', zoom: 1 }), applyConstraints: aplicar, label: 'trasera' }
    const flujo = { getTracks: () => [pista], getVideoTracks: () => [pista], getAudioTracks: () => [] }
    const getUserMedia = vi.fn().mockResolvedValue(flujo)
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia,
        enumerateDevices: vi.fn().mockResolvedValue(Array.from({ length: camaras }, (_, i) => ({ kind: 'videoinput', deviceId: `cam${i}` }))),
      },
    })
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
    return { aplicar, getUserMedia }
  }
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('muestra zoom, linterna y cambio de lente solo si el celular los ofrece', async () => {
    celular({})
    const { unmount } = render(<CameraCapture {...props} />)
    await screen.findByRole('button', { name: 'Listo' })
    expect(screen.queryByRole('group', { name: 'Zoom' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /linterna/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cambiar de cámara' })).not.toBeInTheDocument()
    unmount()

    const { aplicar } = celular({ zoom: { min: 1, max: 5, step: 0.1 }, torch: true }, 2)
    render(<CameraCapture {...props} />)
    expect(await screen.findByRole('group', { name: 'Zoom' })).toBeInTheDocument()
    // Como en la cámara del celular: solo los pasos que el celular ofrece (1 a 5: sin .6 ni 10).
    expect(screen.queryByRole('button', { name: 'Zoom .6×' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Zoom 10×' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cambiar de cámara' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Zoom 5×' }))
    await vi.waitFor(() => expect(aplicar).toHaveBeenCalledWith({ advanced: [{ zoom: 5 }] }))

    await userEvent.click(screen.getByRole('button', { name: 'Encender linterna' }))
    await vi.waitFor(() => expect(aplicar).toHaveBeenCalledWith({ advanced: [{ torch: true }] }))
    expect(await screen.findByRole('button', { name: 'Apagar linterna' })).toBeInTheDocument()
  })

  it('cambiar de cámara abre el siguiente lente por su identificador', async () => {
    const { getUserMedia } = celular({}, 2)
    render(<CameraCapture {...props} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Cambiar de cámara' }))

    await vi.waitFor(() => expect(getUserMedia).toHaveBeenLastCalledWith(
      expect.objectContaining({ video: expect.objectContaining({ deviceId: { exact: 'cam1' } }) }),
    ))
  })
})
