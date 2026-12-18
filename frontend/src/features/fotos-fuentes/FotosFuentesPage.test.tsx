// Fase 2.1 (2026-09-22): el usuario probó en su celular y ninguna foto llegó
// al backend -- ni por la cámara integrada (bloqueada por Permissions-Policy,
// fix aparte en el backend) ni por el fallback nativo. Esta prueba cubre la
// parte de la lógica que SÍ es testeable en jsdom: una vez que un archivo
// entra a la cola (por el input nativo o "Elegir de galería"), se sube SOLO
// al grupo activo. La apertura del selector de archivos nativo en sí (gesto
// de usuario, comportamiento de iOS/Chrome) no es algo que jsdom pueda
// reproducir -- no se finge acá.
//
// Fase 4 (2026-09-22): el servidor es la bandeja -- ya no hay "Subir" ni
// bloqueo de "fotos sin grupo" (el grupo se elige ANTES, con el chip
// activo). El estado vive en la URL (`useSearchParams`), así que estas
// pruebas necesitan un `MemoryRouter` (antes no).
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { FotosFuentesPage } from './FotosFuentesPage'
import { MANTENER_PRESIONADO_MS } from '../../hooks/useArrastrarParaOrdenar'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import * as api from '../../api/fotosFuentes'
import * as togroupApi from '../../api/togroupPipeline'
import type { CandadoEstado, EstadoCaptura, EstadoTrasAgregar } from '../../api/fotosFuentes'
import { ApiClientError } from '../../api/client'

vi.mock('../../api/fotosFuentes')
// `SelectorPacking` monta `PackingPrefijoNumero` -> `RutaConfigCard`, que
// consulta la ruta del Excel de packings compartida con TOGroup -- oculta
// para CONTROL_CALIDAD (Tanda 5), el rol real de esta pantalla.
vi.mock('../../api/togroupPipeline')
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'prueba', role: 'CONTROL_CALIDAD' } }) }))
// La cámara real (`getUserMedia`, un <video>/<canvas> de verdad) no es algo
// que jsdom pueda reproducir -- se reemplaza por dos botones que disparan
// `onCaptura`/`onCorregida` directamente, para poder probar la espera de la
// corregida en `CapturaPanel` (la lógica bajo prueba acá, no la cámara en sí).
vi.mock('../../components/camera/CameraCapture', () => ({
  CameraCapture: (props: {
    onCaptura: (f: { id: string; file: File; grupo: string; esperaCorregida: boolean }) => void
    onCorregida: (id: string, corregida: File) => void
    onVideo?: (v: { id: string; blob: Blob; segundos: number; sinAudio: boolean; grupo: string }) => void
    empezarEnVideo?: boolean
  }) => (
    <div data-testid="camara" data-en-video={String(Boolean(props.empezarEnVideo))}>
      <button
        type="button"
        onClick={() => props.onVideo?.({ id: 'video-camara', blob: new Blob([new Uint8Array([9, 9])], { type: 'video/mp4' }), segundos: 5, sinAudio: false, grupo: 'ALLI' })}
      >
        grabar y detener
      </button>
      <button
        type="button"
        onClick={() => props.onCaptura({
          id: 'foto-camara', file: new File([new Uint8Array([1])], 'cam.jpg', { type: 'image/jpeg' }),
          grupo: 'MAN', esperaCorregida: true,
        })}
      >
        disparar con escáner
      </button>
      <button
        type="button"
        onClick={() => props.onCorregida('foto-camara', new File([new Uint8Array([2])], 'cam-corregida.jpg', { type: 'image/jpeg' }))}
      >
        llega la corregida
      </button>
    </div>
  ),
}))

function estadoVacio(): EstadoCaptura {
  return {
    MAN: { fotos: 0, importado: false, versiones: [] },
    ESPEC: {
      fotos: 0, importado: false, versiones: [],
      clasificacion: { sin_placa: false, nota: '', fotos: {} }, categorias: [],
    },
    ALLI: { fotos: 0, importado: false, versiones: [] },
    observaciones: { chips: [], texto: '' },
    existe_en_bd: false,
  }
}

function renderPage(ruta?: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <MemoryRouter initialEntries={ruta ? [ruta] : undefined}>
      <QueryClientProvider client={client}>
        <ConfirmProvider>
          <FotosFuentesPage />
        </ConfirmProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

describe('FotosFuentesPage -- cola de subida inmediata (modo independiente)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('un archivo elegido por el input nativo sube SOLO al grupo activo, sin botón "Subir"; Terminar libera', async () => {
    const user = userEvent.setup()
    vi.mocked(api.verCandado).mockResolvedValue(
      { modelo: 'MOD-1', tomado: false } satisfies CandadoEstado,
    )
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-1', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    vi.mocked(api.agregarFoto).mockResolvedValue(
      { ...estadoVacio(), ALLI: { fotos: 1, importado: false, versiones: [null] }, indice_agregado: 0 } satisfies EstadoTrasAgregar,
    )
    vi.mocked(api.liberarCandado).mockResolvedValue({ liberado: true })

    const { container } = renderPage()

    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '23419')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))

    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-1' }))
    await screen.findByText('Control Packing UL -- MOD-1')

    // Grupo activo ANTES de agregar el archivo -- ya no hay un <select> por
    // foto para elegirlo después. `findBy`: CapturaPanel todavía está
    // cargando `verEstado` en el tick anterior.
    await user.click(await screen.findByRole('tab', { name: 'Producto' }))

    // El input de "Elegir de galería" (sin `capture`, a diferencia del
    // fallback de cámara que sí lo tiene) -- no hay forma accesible de
    // apuntarle porque está `hidden` a propósito (el botón real es el que
    // dispara el click).
    const inputGaleria = container.querySelector('input[type="file"][accept="image/*"]:not([capture])')
    if (!inputGaleria) throw new Error('No se encontró el input de galería')
    const archivo = new File([new Uint8Array([1, 2, 3])], 'foto.jpg', { type: 'image/jpeg' })
    await user.upload(inputGaleria as HTMLInputElement, archivo)

    // Se sube SOLO, sin ningún botón "Subir" de por medio.
    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledWith(
      { modo: 'independiente' }, 'MOD-1', 'ALLI', archivo, undefined, undefined, expect.any(String), // con su id: sin duplicar
    ))
    expect(api.liberarCandado).not.toHaveBeenCalled()
    await screen.findByText('Control Packing UL -- MOD-1')

    await user.click(screen.getByRole('button', { name: 'Terminar' }))
    await waitFor(() => expect(api.liberarCandado).toHaveBeenCalledWith('MOD-1'))
  })

  it('un archivo que falla al subir queda en error y se reintenta', async () => {
    const user = userEvent.setup()
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-2', tomado: false } satisfies CandadoEstado)
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-2', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    vi.mocked(api.agregarFoto)
      .mockRejectedValueOnce(new Error('falló la red'))
      .mockResolvedValueOnce(
        { ...estadoVacio(), MAN: { fotos: 1, importado: false, versiones: [null] }, indice_agregado: 0 } satisfies EstadoTrasAgregar,
      )

    const { container } = renderPage()

    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '99887')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))
    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-2' }))
    await screen.findByText('Control Packing UL -- MOD-2')
    await screen.findByRole('tab', { name: 'Manual' }) // espera a que CapturaPanel termine de cargar `verEstado`

    const inputGaleria = container.querySelector('input[type="file"][accept="image/*"]:not([capture])')
    if (!inputGaleria) throw new Error('No se encontró el input de galería')
    const archivo = new File([new Uint8Array([1, 2, 3])], 'foto.jpg', { type: 'image/jpeg' })
    await user.upload(inputGaleria as HTMLInputElement, archivo)

    await screen.findByText('La subida está detenida: reintentá o descartá la que falló para seguir.')
    expect(api.agregarFoto).toHaveBeenCalledTimes(1)

    await user.click(screen.getByRole('button', { name: 'Reintentar' }))

    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.queryByText(/La subida está detenida/)).not.toBeInTheDocument())
  })

  it('una foto que el servidor rechaza (no es imagen) queda a la vista con su motivo y NO frena a las demás (2026-12-01)', async () => {
    const user = userEvent.setup()
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-2', tomado: false } satisfies CandadoEstado)
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-2', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    vi.mocked(api.agregarFoto)
      .mockRejectedValueOnce(new ApiClientError(400, 'FOTO_FUENTE_INVALIDA', 'El archivo no es una imagen válida.'))
      .mockResolvedValueOnce(
        { ...estadoVacio(), ALLI: { fotos: 1, importado: false, versiones: [null] }, indice_agregado: 0 } satisfies EstadoTrasAgregar,
      )

    const { container } = renderPage()
    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '99887')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))
    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-2' }))
    await screen.findByRole('tab', { name: 'Manual' })

    const inputGaleria = container.querySelector('input[type="file"][accept="image/*"]:not([capture])')
    if (!inputGaleria) throw new Error('No se encontró el input de galería')
    const mala = new File([new Uint8Array([1])], 'mala.heic', { type: 'image/heic' })
    const buena = new File([new Uint8Array([1, 2, 3])], 'buena.jpg', { type: 'image/jpeg' })
    await user.upload(inputGaleria as HTMLInputElement, [mala, buena])

    // Sin tocar Reintentar: la segunda sube igual.
    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.agregarFoto).mock.calls[1][3]).toBe(buena)
    expect(await screen.findByText('El archivo no es una imagen válida.')).toBeInTheDocument()
    await screen.findByText('Estas no se subieron: mirá el motivo, y descartalas o volvé a tomarlas.')
    await user.click(screen.getByRole('button', { name: 'Descartar' }))
    await waitFor(() => expect(screen.queryByText('El archivo no es una imagen válida.')).not.toBeInTheDocument())
  })

  async function abrirCaptura(user: ReturnType<typeof userEvent.setup>, estado: EstadoCaptura = estadoVacio()) {
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-3', tomado: false } satisfies CandadoEstado)
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-3', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.verEstado).mockResolvedValue(estado)
    vi.mocked(api.videoUrl).mockReturnValue('/video/0')
    const pagina = renderPage()
    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '55555')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))
    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-3' }))
    return pagina
  }

  it('al abrir el producto se lee lo escrito en la hoja: el detalle de cada motivo y las cajas (2026-12-04)', async () => {
    const user = userEvent.setup()
    const real = await vi.importActual<typeof api>('../../api/fotosFuentes')
    vi.mocked(api.textoCajas).mockImplementation(real.textoCajas)
    await abrirCaptura(user, {
      ...estadoVacio(),
      observaciones: {
        chips: ['Calidad Producto (CCA)'], texto: '', veredicto: 'OBSERVACION',
        detalles: { 'Calidad Producto (CCA)': 'Pintura descascarada' }, cajas_revisadas: 3, cajas_con_observacion: 1,
      },
    })
    expect(await screen.findByText('Pintura descascarada')).toBeInTheDocument()
    expect(screen.getByText('En 1 de 3 cajas revisadas')).toBeInTheDocument()
  })

  it('un navegador que no puede grabar dentro del sistema ofrece elegir un video (sin la cámara nativa) y lo reintenta si falla', async () => {
    const user = userEvent.setup()
    vi.mocked(api.agregarVideo)
      .mockRejectedValueOnce(new Error('falló la red'))
      .mockResolvedValueOnce({ ...estadoVacio(), VIDEO: { videos: 1 } })

    const { container } = await abrirCaptura(user)
    await screen.findByRole('button', { name: '📁 Elegir video' })
    expect(screen.queryByRole('button', { name: '🎥 Grabar video' })).not.toBeInTheDocument()

    // Sin `capture`: nunca abre la cámara nativa del teléfono.
    const input = container.querySelector('input[type="file"][accept="video/*"]')
    if (!input) throw new Error('No se encontró el input de video')
    expect(input).not.toHaveAttribute('capture')
    const video = new File([new Uint8Array([1, 2, 3])], 'v.mp4', { type: 'video/mp4' })
    await user.upload(input as HTMLInputElement, video)

    await user.click(await screen.findByRole('button', { name: 'Reintentar' }))
    await waitFor(() => expect(api.agregarVideo).toHaveBeenCalledTimes(2))
    expect(api.agregarVideo).toHaveBeenLastCalledWith({ modo: 'independiente' }, 'MOD-3', video, undefined, 'VIDEO')
    await screen.findByText('1 video(s) de Producto')
  })

  it('"Grabar video" abre la cámara de la app directo en video y el video grabado sube solo (con reintento)', async () => {
    const user = userEvent.setup()
    vi.stubGlobal('MediaRecorder', class {})
    Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia: vi.fn() }, configurable: true })
    vi.mocked(api.agregarVideo)
      .mockRejectedValueOnce(new Error('falló la red'))
      .mockResolvedValueOnce({ ...estadoVacio(), VIDEO: { videos: 1 } })

    await abrirCaptura(user)
    // Aunque pueda grabar, también se puede adjuntar un video ya hecho (2026-12-01).
    expect(await screen.findByRole('button', { name: '📁 Elegir video' })).toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: '🎥 Grabar video' }))
    expect(screen.getByTestId('camara')).toHaveAttribute('data-en-video', 'true')

    await user.click(screen.getByRole('button', { name: 'grabar y detener' }))
    await user.click(await screen.findByRole('button', { name: 'Reintentar' }))
    await waitFor(() => expect(api.agregarVideo).toHaveBeenCalledTimes(2))
    const blob = vi.mocked(api.agregarVideo).mock.calls[1][2] as Blob
    expect(blob.size).toBe(2)
    await screen.findByText('1 video(s) de Producto')
    vi.unstubAllGlobals()
    Object.defineProperty(navigator, 'mediaDevices', { value: undefined, configurable: true })
  })

  it('un video se abre a pantalla completa y se pasa de Producto a Evidencia (2026-11-07)', async () => {
    const user = userEvent.setup()
    const conVideo = { ...estadoVacio(), VIDEO: { videos: 1, versiones: ['7'] }, VIDEO_OBS: { videos: 0, versiones: [] } }
    vi.mocked(api.moverVideo).mockResolvedValue({ ...estadoVacio(), VIDEO: { videos: 0, versiones: [] }, VIDEO_OBS: { videos: 1, versiones: ['7'] } })

    await abrirCaptura(user, conVideo)
    await screen.findByText('1 video(s) de Producto')
    expect(api.videoUrl).toHaveBeenCalledWith({ modo: 'independiente' }, 'MOD-3', 0, '7', 'VIDEO')

    await user.click(screen.getByRole('button', { name: 'Ver Video 1 de Producto en grande' }))
    const visor = screen.getByRole('dialog', { name: 'Video 1 de Producto' })
    expect(visor.querySelector('video')).toHaveAttribute('controls')
    await user.click(screen.getByRole('button', { name: 'Cerrar video' }))
    expect(screen.queryByRole('dialog', { name: 'Video 1 de Producto' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Pasar el video 1 a Evidencia' }))
    await waitFor(() => expect(api.moverVideo).toHaveBeenCalledWith({ modo: 'independiente' }, 'MOD-3', 0, 'VIDEO', 'OBS'))
    await screen.findByText('0 video(s) de Producto')
  })
})

describe('FotosFuentesPage -- la cola espera la corregida antes de subir (cámara)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    // `navigator.mediaDevices.getUserMedia` tiene que EXISTIR para que
    // "Tomar fotos" abra la cámara (mockeada arriba) en vez de caer al
    // input nativo -- basta con que la propiedad esté, nunca se llama de
    // verdad (la cámara real está reemplazada por el mock del módulo).
    Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia: vi.fn() }, configurable: true })
  })

  async function abrirCapturaYCamara(user: ReturnType<typeof userEvent.setup>) {
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-CAM', tomado: false } satisfies CandadoEstado)
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-CAM', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    renderPage()
    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '11223')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))
    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-CAM' }))
    await user.click(await screen.findByRole('button', { name: '📷 Tomar fotos' }))
  }

  it('si la corregida llega antes de subir, original y corregida salen juntos con el mismo índice', async () => {
    const user = userEvent.setup()
    vi.mocked(api.agregarFoto).mockResolvedValue(
      { ...estadoVacio(), MAN: { fotos: 1, importado: false, versiones: [null] }, indice_agregado: 0 } satisfies EstadoTrasAgregar,
    )
    vi.mocked(api.guardarCorregida).mockResolvedValue({ ...estadoVacio(), MAN: { fotos: 1, importado: false, versiones: [null] } })

    await abrirCapturaYCamara(user)
    // Corregida ANTES de que el disparo llegue a subirse (la cola arranca a
    // procesar recién en el siguiente tick) -- caso "llega a tiempo".
    await user.click(screen.getByRole('button', { name: 'disparar con escáner' }))
    await user.click(screen.getByRole('button', { name: 'llega la corregida' }))

    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(api.guardarCorregida).toHaveBeenCalledTimes(1))
    const [, , , indiceUsado] = vi.mocked(api.guardarCorregida).mock.calls[0]
    expect(indiceUsado).toBe(0) // el `indice_agregado` que devolvió ESE agregarFoto, no uno recalculado
  })

  it('si la corregida nunca llega, sube solo el original tras el tope y no reintenta', async () => {
    const user = userEvent.setup()
    vi.mocked(api.agregarFoto).mockResolvedValue(
      { ...estadoVacio(), MAN: { fotos: 1, importado: false, versiones: [null] }, indice_agregado: 0 } satisfies EstadoTrasAgregar,
    )

    await abrirCapturaYCamara(user)
    await user.click(screen.getByRole('button', { name: 'disparar con escáner' }))
    // Nunca se toca "llega la corregida" -- se deja vencer el tope (~3s) real.

    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledTimes(1), { timeout: 4000 })
    expect(api.guardarCorregida).not.toHaveBeenCalled()
  }, 6000)
})

describe('FotosFuentesPage -- catálogo de packing (Fase 4)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(togroupApi.packingSource).mockResolvedValue({
      ruta: null, existe: false, advertencia: null, actualizado_at: null, actualizado_por: null,
    })
  })

  it('la grilla muestra las tarjetas con sus contadores y tocar una abre su captura', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        {
          modelo: 'MOD-A', sku: 'SKU-A', descripcion: 'Descripción A', excel_row: 5,
          tiene_referencia: true, tiene_llegada: true, referencia_v: '111', llegada_v: '222', estado: 'verde',
          observaciones: { chips: ['Accesorio faltante (CCA)'], texto: '' }, es_new: true, man: 1, espec: 0, alli: 2, fotos_packing: 3,
        },
        {
          modelo: 'MOD-B', sku: null, descripcion: null, excel_row: null,
          tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'rojo',
          observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0, fotos_packing: 3,
        },
      ],
    })
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-A', tomado: false })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())

    renderPage()

    await user.click(screen.getByRole('tab', { name: 'Por packing' }))
    // Viene con el año en curso; se puede cambiar.
    expect(screen.getByLabelText('Prefijo (ej. P2026)')).toHaveValue(`P${new Date().getFullYear()}`)
    await user.clear(screen.getByLabelText('Prefijo (ej. P2026)'))
    await user.type(screen.getByLabelText('Prefijo (ej. P2026)'), 'P2026')
    await user.type(screen.getByLabelText('Número (ej. 55)'), '1')
    await user.click(screen.getByRole('button', { name: 'Buscar modelos' }))

    await screen.findByText('MOD-A')
    screen.getByText('MOD-B')
    screen.getByText('MAN 1 · ESPEC 0 · ALLI 2 · VID 0')
    // Chip de observación visible en la tarjeta.
    screen.getByText('Accesorio faltante (CCA)')

    // Tocar la imagen NO abre la captura (abre la vista grande); tocar el
    // resto de la tarjeta (modelo/descripción/SKU/contadores) sí.
    await user.click(screen.getByRole('button', { name: /MOD-A/ }))

    await screen.findByText('Control Packing UL -- MOD-A')
    expect(api.catalogoPacking).toHaveBeenCalledWith('P2026', 1, true)
  })

  it('con el packing ya confirmado en la URL, la grilla carga sola sin tocar "Buscar" (recargar deja todo igual)', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        {
          modelo: 'MOD-C', sku: null, descripcion: null, excel_row: 1,
          tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'rojo',
          observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0, fotos_packing: 3,
        },
      ],
    })

    renderPage('/fotos-fuentes?modo=packing&prefijo=P2026&numero=1')

    await screen.findByText('MOD-C')
    expect(api.catalogoPacking).toHaveBeenCalledWith('P2026', 1, true)
    // El formulario de prefijo/número ya no aparece -- el espacio ya está confirmado.
    expect(screen.queryByLabelText('Prefijo (ej. P2026)')).not.toBeInTheDocument()
    screen.getByText('Packing P2026-1')
  })

  it('"Abrir en ventana propia" se ofrece también en el celular (sin clases que lo oculten) y abre la hoja del packing', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [] })
    const abrir = vi.spyOn(window, 'open').mockReturnValue(null)

    renderPage('/fotos-fuentes?modo=packing&prefijo=P2026&numero=1')

    const boton = await screen.findByRole('button', { name: 'Abrir en ventana propia' })
    // jsdom no evalúa Tailwind: se comprueba que ninguna clase lo esconda en pantallas angostas.
    expect(boton.className).not.toMatch(/(^|\s)(hidden|max-sm:hidden)(\s|$)/)
    await user.click(boton)

    expect(abrir).toHaveBeenCalledTimes(1)
    expect(abrir.mock.calls[0][0]).toBe('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')
    abrir.mockRestore()
  })
})

describe('FotosFuentesPage -- captura del modelo compacta (pestañas por tipo)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-9', tomado: false } satisfies CandadoEstado)
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-9', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.miniaturaUrl).mockImplementation((_p, _m, tipo, i) => `/mini/${tipo}/${i}`)
    vi.mocked(api.fotoOriginalUrl).mockImplementation((_p, _m, tipo, i) => `/original/${tipo}/${i}`)
  })

  function estadoConFotos(): EstadoCaptura {
    const e = estadoVacio()
    return {
      ...e,
      MAN: { fotos: 1, importado: false, versiones: ['1'] },
      ALLI: { fotos: 2, importado: false, versiones: ['1', '2'] },
      ESPEC: { ...e.ESPEC, fotos: 1, versiones: ['1'], categorias: [null] },
    }
  }

  async function abrirCaptura(user: ReturnType<typeof userEvent.setup>, estado: EstadoCaptura = estadoConFotos()) {
    vi.mocked(api.verEstado).mockResolvedValue(estado)
    renderPage()
    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '99999')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))
    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-9' }))
    await screen.findByRole('tab', { name: 'Producto' })
  }

  it('abre en Producto (lo que más se fotografía), con su regla a la vista y una pestaña por tipo con su cantidad', async () => {
    const user = userEvent.setup()
    await abrirCaptura(user)

    expect(screen.getByRole('tab', { name: 'Producto' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('1 Modelo en la caja · 2 Caja como llegó · 3 Producto como viene · 4 Modelo, accesorios y etiquetas')).toBeInTheDocument()
    expect(screen.getByText('2 foto(s)')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^Ver foto \d en grande$/ })).toHaveLength(2)

    await user.click(screen.getByRole('tab', { name: 'Manual' }))
    expect(screen.getByText('Solo hojas legibles, una por una y en orden.')).toBeInTheDocument()
    expect(screen.getByText('1 foto(s)')).toBeInTheDocument()
    // "Importar PDF de manual" solo tiene sentido en Manual.
    expect(screen.getByRole('button', { name: 'Importar PDF de manual' })).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: 'Producto' }))
    expect(screen.queryByRole('button', { name: 'Importar PDF de manual' })).not.toBeInTheDocument()
  })

  it('Especificaciones es opcional: la pestaña lo dice y trae "sin placa ni etiqueta" plegado', async () => {
    const user = userEvent.setup()
    await abrirCaptura(user)

    await user.click(screen.getByRole('tab', { name: 'Especificaciones' }))

    expect(screen.getByText('Opcional. Recomendado: fotos de las etiquetas del producto.')).toBeInTheDocument()
    expect(screen.getByText('Sin placa ni etiqueta visible')).toBeInTheDocument()
  })

  it('las acciones raras de cada foto van en su menú ⋯: pasar a otro tipo', async () => {
    const user = userEvent.setup()
    vi.mocked(api.moverAGrupo).mockResolvedValue(estadoConFotos())
    await abrirCaptura(user)

    await user.click(screen.getByRole('button', { name: 'Opciones de la foto 2' }))
    const menu = screen.getByRole('menu', { name: 'Opciones de la foto 2' })
    // El orden se cambia arrastrando (2026-12-01): el menú ya no trae Mover antes/después.
    expect(within(menu).queryByRole('menuitem', { name: /Mover/ })).not.toBeInTheDocument()
    await user.click(within(menu).getByRole('menuitem', { name: 'Pasar a Manual' }))

    await waitFor(() => expect(api.moverAGrupo).toHaveBeenCalledWith({ modo: 'independiente' }, 'MOD-9', 'ALLI', 1, 'MAN'))
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('mantener presionada una foto y arrastrarla sobre otra la cambia de lugar en el servidor (2026-12-01)', async () => {
    const user = userEvent.setup()
    vi.mocked(api.moverFoto).mockResolvedValue(estadoConFotos())
    await abrirCaptura(user)

    const primera = screen.getByRole('button', { name: 'Ver foto 1 en grande' }).closest('li')!
    const segunda = screen.getByRole('button', { name: 'Ver foto 2 en grande' }).closest('li')!
    const original = document.elementFromPoint
    document.elementFromPoint = vi.fn(() => segunda)
    try {
      fireEvent.pointerDown(primera)
      await new Promise((r) => setTimeout(r, MANTENER_PRESIONADO_MS + 50))
      fireEvent.pointerMove(primera)
      fireEvent.pointerUp(primera)
    } finally {
      document.elementFromPoint = original
    }
    await waitFor(() => expect(api.moverFoto).toHaveBeenCalledWith({ modo: 'independiente' }, 'MOD-9', 'ALLI', 0, 'abajo'))
    expect(api.moverFoto).toHaveBeenCalledTimes(1)
  })

  it('un toque corto (sin mantener) no arrastra: abre la foto como siempre', async () => {
    const user = userEvent.setup()
    await abrirCaptura(user)
    await user.click(screen.getByRole('button', { name: 'Ver foto 2 en grande' }))
    expect(api.moverFoto).not.toHaveBeenCalled()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('"Quitar esta foto" pide confirmar y quita ESA foto (no solo la última)', async () => {
    const user = userEvent.setup()
    vi.mocked(api.eliminarFoto).mockResolvedValue(estadoConFotos())
    await abrirCaptura(user)

    await user.click(screen.getByRole('button', { name: 'Opciones de la foto 1' }))
    await user.click(screen.getByRole('menuitem', { name: 'Quitar esta foto' }))
    expect(api.eliminarFoto).not.toHaveBeenCalled() // antes hay que confirmar
    await user.click(await screen.findByRole('button', { name: 'Quitar' }))

    await waitFor(() => expect(api.eliminarFoto).toHaveBeenCalledWith({ modo: 'independiente' }, 'MOD-9', 'ALLI', 0))
  })

  it('"Elegir varias": quita juntas las elegidas, por su versión aunque hayan cambiado de lugar', async () => {
    const user = userEvent.setup()
    const con = (versiones: string[]) => ({ ...estadoVacio(), ALLI: { fotos: versiones.length, importado: false, versiones } })
    vi.mocked(api.eliminarFoto).mockResolvedValueOnce(con(['n', 'b', 'c'])).mockResolvedValueOnce(con(['n', 'b']))
    await abrirCaptura(user, con(['a', 'b', 'c']))

    await user.click(screen.getByRole('button', { name: 'Elegir varias' }))
    await user.click(screen.getByRole('button', { name: 'Elegir la foto 1' }))
    await user.click(screen.getByRole('button', { name: 'Elegir la foto 2' }))
    await user.click(screen.getByRole('button', { name: 'Elegir la foto 2' })) // se arrepiente
    await user.click(screen.getByRole('button', { name: 'Elegir la foto 3' }))
    expect(screen.getByText('2 de 3 elegida(s)')).toBeInTheDocument()
    // Mientras tanto otro celular puso una foto primero: 'a' ya no es la 0.
    vi.mocked(api.verEstado).mockResolvedValue(con(['n', 'a', 'b', 'c']))
    await user.click(screen.getByRole('button', { name: '🗑 Quitar 2' }))
    expect(api.eliminarFoto).not.toHaveBeenCalled() // antes hay que confirmar
    await user.click(await screen.findByRole('button', { name: 'Quitar' }))

    await waitFor(() => expect(vi.mocked(api.eliminarFoto).mock.calls.map((c) => c[3])).toEqual([1, 2]))
    expect(await screen.findByRole('button', { name: 'Elegir varias' })).toBeInTheDocument()
  })

  it('"Deshacer última" quita la última foto del tipo activo', async () => {
    const user = userEvent.setup()
    vi.mocked(api.eliminarFoto).mockResolvedValue(estadoConFotos())
    await abrirCaptura(user)

    await user.click(screen.getByRole('button', { name: 'Deshacer última' }))

    await waitFor(() => expect(api.eliminarFoto).toHaveBeenCalledWith({ modo: 'independiente' }, 'MOD-9', 'ALLI', 1))
  })

  it('tocar una miniatura abre el visor a tamaño original, con flechas entre las fotos del tipo', async () => {
    const user = userEvent.setup()
    // Las imágenes precargadas (`new Image()`) terminan de cargar al instante.
    vi.stubGlobal('Image', class {
      onload: (() => void) | null = null
      set src(_: string) { queueMicrotask(() => this.onload?.()) }
    })
    await abrirCaptura(user)

    await user.click(screen.getByRole('button', { name: 'Ver foto 2 en grande' }))

    const visor = await screen.findByRole('dialog', { name: 'Vista previa de la foto' })
    expect(within(visor).getByText('2 de 2')).toBeInTheDocument()
    // Primero la miniatura que ya estaba en pantalla; en cuanto baja, el archivo guardado (no una reducción).
    await waitFor(() => expect(visor.querySelector('img')?.getAttribute('src')).toBe('/original/ALLI/1'))
    vi.unstubAllGlobals()
    expect(within(visor).getByRole('link', { name: 'Descargar foto' })).toHaveAttribute('download', 'MOD-9_ALLI_002.jpg')
  })
})
