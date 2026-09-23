// Fase 2.1 (2026-09-22): el usuario probó en su celular y ninguna foto llegó
// al backend -- ni por la cámara integrada (bloqueada por Permissions-Policy,
// fix aparte en el backend) ni por el fallback nativo. Esta prueba cubre la
// parte de la lógica que SÍ es testeable en jsdom: una vez que un archivo
// entra a la bandeja (por el input nativo o "Elegir de galería"), asignarle
// un grupo y tocar "Subir" tiene que terminar en un POST real. La apertura
// del selector de archivos nativo en sí (gesto de usuario, comportamiento de
// iOS/Chrome) no es algo que jsdom pueda reproducir -- no se finge acá.
//
// Fase 3 (2026-09-22): "Subir" ya no cierra la pantalla ni libera nada --
// "Terminar" (aparte, solo independiente) es quien libera. Se prueba cada
// paso por separado.
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { FotosFuentesPage } from './FotosFuentesPage'
import * as api from '../../api/fotosFuentes'
import * as togroupApi from '../../api/togroupPipeline'
import type { CandadoEstado, EstadoCaptura, EstadoTrasAgregar } from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')
// `SelectorPacking` monta `PackingPrefijoNumero` -> `RutaConfigCard`, que
// consulta la ruta del Excel de packings compartida con TOGroup.
vi.mock('../../api/togroupPipeline')

function estadoVacio(): EstadoCaptura {
  return {
    MAN: { fotos: 0, importado: false },
    ESPEC: { fotos: 0, importado: false, clasificacion: { sin_placa: false, nota: '', fotos: {} } },
    ALLI: { fotos: 0, importado: false },
    existe_en_bd: false,
  }
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <FotosFuentesPage />
    </QueryClientProvider>,
  )
}

describe('FotosFuentesPage -- bandeja hasta Subir/Terminar (modo independiente)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('un archivo elegido por el input nativo llega a agregarFoto al asignar grupo y Subir; Terminar libera', async () => {
    const user = userEvent.setup()
    vi.mocked(api.verCandado).mockResolvedValue(
      { modelo: 'MOD-1', tomado: false } satisfies CandadoEstado,
    )
    vi.mocked(api.tomarCandado).mockResolvedValue(
      { modelo: 'MOD-1', tomado: true, mio: true, device_id: 'este', tomado_at: '2026-09-22T10:00:00' } satisfies CandadoEstado,
    )
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    vi.mocked(api.agregarFoto).mockResolvedValue(
      { ...estadoVacio(), ALLI: { fotos: 1, importado: false }, indice_agregado: 0 } satisfies EstadoTrasAgregar,
    )
    vi.mocked(api.liberarCandado).mockResolvedValue({ liberado: true })

    const { container } = renderPage()

    await user.click(screen.getByRole('tab', { name: 'Independiente' }))
    await user.type(screen.getByPlaceholderText('Modelo o SKU'), '23419')
    await user.click(screen.getByRole('button', { name: 'Identificar' }))

    await user.click(await screen.findByRole('button', { name: 'Continuar captura de MOD-1' }))
    await screen.findByText('Fotos de fuentes -- MOD-1')

    // El input de "Elegir de galería" (sin `capture`, a diferencia del
    // fallback de cámara que sí lo tiene) -- no hay forma accesible de
    // apuntarle porque está `hidden` a propósito (el botón real es el que
    // dispara el click).
    const inputGaleria = container.querySelector('input[type="file"][accept="image/*"]:not([capture])')
    if (!inputGaleria) throw new Error('No se encontró el input de galería')
    const archivo = new File([new Uint8Array([1, 2, 3])], 'foto.jpg', { type: 'image/jpeg' })
    await user.upload(inputGaleria as HTMLInputElement, archivo)

    // Asignar el grupo "Producto" a la foto recién agregada a la bandeja.
    const selectGrupo = await screen.findByDisplayValue('Sin asignar')
    await user.selectOptions(selectGrupo, 'ALLI')

    await user.click(screen.getByRole('button', { name: 'Subir' }))

    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledWith(
      { modo: 'independiente' }, 'MOD-1', 'ALLI', archivo, undefined,
    ))
    // "Subir" nunca libera ni cierra -- la pantalla sigue en la misma captura.
    expect(api.liberarCandado).not.toHaveBeenCalled()
    await screen.findByText('Fotos de fuentes -- MOD-1')

    await user.click(screen.getByRole('button', { name: 'Terminar' }))
    await waitFor(() => expect(api.liberarCandado).toHaveBeenCalledWith('MOD-1'))
  })
})

describe('FotosFuentesPage -- catálogo de packing (Fase 3 Tanda B)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(togroupApi.packingSource).mockResolvedValue({
      ruta: null, existe: false, advertencia: null, actualizado_at: null, actualizado_por: null,
    })
  })

  it('la grilla muestra las tarjetas y tocar una abre su captura', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        { modelo: 'MOD-A', sku: 'SKU-A', descripcion: 'Descripción A', excel_row: 5, tiene_foto: true },
        { modelo: 'MOD-B', sku: null, descripcion: null, excel_row: null, tiene_foto: false },
      ],
    })
    vi.mocked(api.verCandado).mockResolvedValue({ modelo: 'MOD-A', tomado: false })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())

    renderPage()

    await user.click(screen.getByRole('tab', { name: 'Por packing' }))
    await user.type(screen.getByLabelText('Prefijo (ej. P2026)'), 'P2026')
    await user.type(screen.getByLabelText('Número (ej. 55)'), '1')
    await user.click(screen.getByRole('button', { name: 'Buscar modelos NEW' }))

    await screen.findByText('MOD-A')
    screen.getByText('MOD-B')

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))

    await screen.findByText('Fotos de fuentes -- MOD-A')
  })
})
