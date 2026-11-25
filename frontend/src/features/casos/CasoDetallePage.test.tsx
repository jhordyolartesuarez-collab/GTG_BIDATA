import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { onlineManager, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ApiClientError } from '../../api/client'
import * as almacen from '../../api/almacen'
import * as api from '../../api/casos'
import * as fotos from '../../api/fotosFuentes'
import type { CasoDetalle } from '../../api/casos'
import { CasoDetallePage, CasoVentanaPage } from './CasoDetallePage'
import { EventSourceFalso } from './eventSourceFalso'

vi.mock('../../api/casos', async (original) => ({
  ...(await original<typeof import('../../api/casos')>()),
  obtenerCaso: vi.fn(),
  ejecutarAccion: vi.fn(),
  editarDatos: vi.fn(),
  comentar: vi.fn(),
  subirEvidencia: vi.fn(),
  marcarPresencia: vi.fn(),
  abrirEnVentanaPropia: vi.fn(),
}))
vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  consultarGarantias: vi.fn(),
}))
vi.mock('../../api/fotosFuentes', async (original) => ({
  ...(await original<typeof import('../../api/fotosFuentes')>()),
  verEstado: vi.fn(),
}))
const usuario = { username: 'EVENTURA', role: 'CONTROL_CALIDAD' }
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: usuario }) }))

const accion = (a: string, etiqueta: string, estado_nuevo: string, comentario_obligatorio = false) =>
  ({ accion: a, etiqueta, estado_nuevo, comentario_obligatorio })

function caso(extra: Partial<CasoDetalle> = {}): CasoDetalle {
  return {
    id: 7, packing_id: 'P2026-86', prefijo: 'P2026', numero: 86, modelo: 'TWLC1256', sku: '6001', codigo: null,
    descripcion: 'Taladro', cantidad: null, sede_actual: null, sede_destino: null, motivo: null,
    observacion: 'Caja rota', solucion_propuesta: null, solucion_aplicada: null, ot_numero: null, sin_ot: null,
    responsable: 'EVENTURA', prioridad: 'NORMAL', estado: 'REPORTADO', estado_texto: 'Reportado',
    creado_por: 'MLUIS', creado_at: '2026-10-06T10:00:00+00:00', actualizado_at: '2026-10-06T10:00:00+00:00',
    visto_bueno_por: null, visto_bueno_at: null, cerrado_por: null, cerrado_at: null, version: 3, te_toca: true,
    eventos: [{
      id: 11, caso_id: 7, tipo: 'CREADO', accion: 'crear', usuario: 'MLUIS', creado_at: '2026-10-06T10:00:00+00:00',
      estado_anterior: null, estado_nuevo: 'REPORTADO', comentario: null, cambios: null, menciones: [],
    }],
    evidencias: [],
    acciones: [
      accion('tomar_revision', 'Tomar en revisión', 'EN_REVISION'),
      accion('pedir_informacion', 'Pedir información', 'REQUIERE_INFORMACION', true),
      accion('solicitar_movimiento', 'Solicitar movimiento entre sedes', 'MOVIMIENTO_SOLICITADO'),
    ],
    campos_editables: ['codigo', 'cantidad', 'prioridad'],
    participantes: [
      { username: 'EVENTURA', role: 'CONTROL_CALIDAD', permisos: ['AUTORIDAD_CASOS'] },
      { username: 'JSERNA', role: 'CONTROL_CALIDAD', permisos: ['INFORMES_OT'] },
      { username: 'JOLARTE', role: 'ADMINISTRADOR', permisos: [] },
    ],
    mencionados: [], ultimo_evento_id: 11, observacion_origen: null,
    ...extra,
  }
}

function renderDetalle(ruta = '/fotos-fuentes/casos/7') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[ruta]}>
        <Routes>
          <Route path="/fotos-fuentes/casos/:id" element={<CasoDetallePage />} />
          <Route path="/fotos-fuentes/casos/:id/ventana" element={<CasoVentanaPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('CasoDetallePage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    onlineManager.setOnline(true) // el estado de red de TanStack Query es global
    EventSourceFalso.instalar()
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso())
    vi.mocked(api.marcarPresencia).mockResolvedValue({ ok: true })
    vi.mocked(fotos.verEstado).mockResolvedValue({
      MAN: { fotos: 0, importado: false, versiones: [] },
      ESPEC: { fotos: 0, importado: false, versiones: [], clasificacion: { sin_placa: false, nota: '', fotos: {} }, categorias: [] },
      ALLI: { fotos: 1, importado: false, versiones: ['1'] },
      OBS: { fotos: 2, importado: false, versiones: ['5', '6'] },
      observaciones: { chips: [], texto: '' },
    })
  })

  it('muestra estado, datos, fotos de la observación y solo las decisiones que el servidor habilita', async () => {
    renderDetalle()
    expect(await screen.findByRole('heading', { name: 'Caso #7 · TWLC1256' })).toBeInTheDocument()
    expect(screen.getByText('Te toca')).toBeInTheDocument()
    const decisiones = screen.getByRole('region', { name: 'Decisiones del caso' })
    expect(within(decisiones).getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Tomar en revisión', 'Pedir información', 'Solicitar movimiento entre sedes',
    ])
    expect(await screen.findAllByRole('img', { name: /Evidencia \d de la observación/ })).toHaveLength(2)
    expect(api.obtenerCaso).toHaveBeenCalledWith(7, expect.anything())
    // Una sola conexión en vivo, del caso, desde el último evento cargado.
    expect(EventSourceFalso.abiertas).toHaveLength(1)
    expect(EventSourceFalso.ultima().url).toContain('caso=7&desde=11')
  })

  it('una decisión con motivo obligatorio no se envía sin comentario, y manda versión + id del envío', async () => {
    const user = userEvent.setup()
    vi.mocked(api.ejecutarAccion).mockResolvedValue(caso({ estado: 'REQUIERE_INFORMACION' }))
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Pedir información' }))
    const confirmar = screen.getByRole('button', { name: 'Confirmar: Pedir información' })
    expect(confirmar).toBeDisabled()
    await user.type(screen.getByLabelText('Comentario o motivo (obligatorio)'), 'Falta foto de la caja @JSERNA')
    await user.click(confirmar)
    await waitFor(() => expect(api.ejecutarAccion).toHaveBeenCalledWith(7, 'pedir_informacion', {
      version: 3, comentario: 'Falta foto de la caja @JSERNA', datos: undefined, cliente_id: expect.any(String),
    }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Pedir información' })).not.toBeInTheDocument())
  })

  it('solicitar movimiento ATE CENTRAL -> CANGALLO manda código, cantidad, sedes y motivo', async () => {
    const user = userEvent.setup()
    vi.mocked(api.ejecutarAccion).mockResolvedValue(caso({ estado: 'MOVIMIENTO_SOLICITADO' }))
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Solicitar movimiento entre sedes' }))
    const panel = screen.getByRole('form', { name: 'Solicitar movimiento entre sedes' })
    expect(within(panel).getByLabelText('Código o SKU')).toHaveValue('6001') // sale del SKU del caso
    await user.type(within(panel).getByLabelText('Cantidad'), '4')
    await user.selectOptions(within(panel).getByLabelText('Sede actual'), 'ATE CENTRAL')
    expect(within(panel).getByLabelText('Sede de destino')).toHaveValue('')
    await user.selectOptions(within(panel).getByLabelText('Sede de destino'), 'CANGALLO')
    await user.type(within(panel).getByLabelText('Motivo del movimiento'), 'Stock en Cangallo')
    await user.click(within(panel).getByRole('button', { name: 'Confirmar: Solicitar movimiento entre sedes' }))
    await waitFor(() => expect(api.ejecutarAccion).toHaveBeenCalledWith(7, 'solicitar_movimiento', expect.objectContaining({
      version: 3,
      datos: { codigo: '6001', cantidad: '4', sede_actual: 'ATE CENTRAL', sede_destino: 'CANGALLO', motivo: 'Stock en Cangallo' },
    })))
  })

  it('enviar el informe sin OT manda sin_ot y anula el número', async () => {
    const user = userEvent.setup()
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({
      estado: 'INFORME_PENDIENTE', solucion_aplicada: 'Se cambió la caja',
      acciones: [accion('enviar_informe', 'Enviar informe al visto bueno', 'PENDIENTE_VISTO_BUENO')],
    }))
    vi.mocked(api.ejecutarAccion).mockResolvedValue(caso({ estado: 'PENDIENTE_VISTO_BUENO' }))
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Enviar informe al visto bueno' }))
    await user.click(screen.getByLabelText('Este caso no lleva OT'))
    expect(screen.getByLabelText('N° de Orden de Trabajo')).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Confirmar: Enviar informe al visto bueno' }))
    await waitFor(() => expect(api.ejecutarAccion).toHaveBeenCalledWith(7, 'enviar_informe', expect.objectContaining({
      datos: { solucion_aplicada: 'Se cambió la caja', ot_numero: null, sin_ot: true },
    })))
  })

  it('la OT del caso se ve como está en Garantías, al escribirla y ya guardada', async () => {
    const user = userEvent.setup()
    vi.mocked(almacen.consultarGarantias).mockImplementation(async (_tipo, numero) => ({
      disponible: true,
      referencia: {
        tipo: 'OT', numero: `OT${numero.padStart(10, '0')}`, estado: 'TERMINADO', tecnico: 'JPEREZ', sku: '6001',
        producto: 'TALADRO', marca: 'SAFARI', cantidad: '1', problema: 'Caja rota', solucion: 'Cambio de caja', fecha: '',
      },
    }))
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({
      estado: 'INFORME_PENDIENTE', acciones: [accion('enviar_informe', 'Enviar informe al visto bueno', 'PENDIENTE_VISTO_BUENO')],
    }))
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Enviar informe al visto bueno' }))
    await user.type(screen.getByLabelText('N° de Orden de Trabajo'), '3064')
    expect(await screen.findByRole('region', { name: 'OT0000003064 en Garantías' })).toHaveTextContent('Cambio de caja')
    expect(almacen.consultarGarantias).toHaveBeenCalledWith('OT', '3064', expect.anything())
  })

  it('si otra persona cambió el caso (409), avisa, recarga y deja el panel abierto para confirmar sobre lo último', async () => {
    const user = userEvent.setup()
    vi.mocked(api.ejecutarAccion)
      .mockRejectedValueOnce(new ApiClientError(409, 'CASO_CAMBIO_ENTRE_TANTO', 'cambió'))
      .mockResolvedValueOnce(caso({ estado: 'EN_REVISION' }))
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Tomar en revisión' }))
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({ version: 4 }))
    await user.click(screen.getByRole('button', { name: 'Confirmar: Tomar en revisión' }))
    expect(await screen.findByText(/Otra persona cambió el caso mientras lo veías/)).toBeInTheDocument()
    await waitFor(() => expect(api.obtenerCaso).toHaveBeenCalledTimes(2))
    await user.click(screen.getByRole('button', { name: 'Confirmar: Tomar en revisión' }))
    await waitFor(() => expect(api.ejecutarAccion).toHaveBeenLastCalledWith(7, 'tomar_revision', expect.objectContaining({ version: 4 })))
    const [primera, segunda] = vi.mocked(api.ejecutarAccion).mock.calls
    expect(primera[2].cliente_id).not.toBe(segunda[2].cliente_id)
  })

  it('el error de permiso del servidor se muestra con sus palabras', async () => {
    const user = userEvent.setup()
    vi.mocked(api.ejecutarAccion).mockRejectedValue(
      new ApiClientError(403, 'ACCESO_DENEGADO', 'Esta decisión requiere la autoridad final de los casos de Fotos de fuentes.'))
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Tomar en revisión' }))
    await user.click(screen.getByRole('button', { name: 'Confirmar: Tomar en revisión' }))
    expect(await screen.findByText('Esta decisión requiere la autoridad final de los casos de Fotos de fuentes.')).toBeInTheDocument()
  })

  it('editar datos manda solo lo que cambió, con la versión vista al empezar', async () => {
    const user = userEvent.setup()
    vi.mocked(api.editarDatos).mockResolvedValue(caso())
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Editar datos' }))
    await user.type(screen.getByRole('spinbutton', { name: 'Cantidad observada' }), '12')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Prioridad' }), 'URGENTE')
    // Un campo que el servidor no habilita no se puede editar.
    expect(screen.queryByRole('textbox', { name: 'Observación detallada' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Guardar datos' }))
    await waitFor(() => expect(api.editarDatos).toHaveBeenCalledWith(7, 3, { cantidad: '12', prioridad: 'URGENTE' }, expect.any(String)))
  })

  it('edición simultánea: tras el 409 muestra lo que la otra persona puso en el MISMO campo y el reintento solo manda lo propio', async () => {
    const user = userEvent.setup()
    vi.mocked(api.editarDatos)
      .mockRejectedValueOnce(new ApiClientError(409, 'CASO_CAMBIO_ENTRE_TANTO', 'cambió'))
      .mockResolvedValueOnce(caso())
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Editar datos' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Prioridad' }), 'ALTA')
    // Mientras tanto otra persona guardó: prioridad URGENTE y código nuevo.
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({ version: 4, prioridad: 'URGENTE', codigo: 'C-77' }))
    await user.click(screen.getByRole('button', { name: 'Guardar datos' }))
    expect(await screen.findByText(/Otra persona cambió el caso mientras lo veías/)).toBeInTheDocument()
    expect(await screen.findByText('Prioridad: ahora es «URGENTE»; tú pusiste «ALTA»')).toBeInTheDocument()
    // El campo que NO tocó muestra lo nuevo del servidor y no viaja.
    expect(screen.getByRole('textbox', { name: 'Código' })).toHaveValue('C-77')
    await user.click(screen.getByRole('button', { name: 'Guardar datos' }))
    await waitFor(() => expect(api.editarDatos).toHaveBeenCalledTimes(2))
    const [primera, segunda] = vi.mocked(api.editarDatos).mock.calls
    expect(primera.slice(1, 3)).toEqual([3, { prioridad: 'ALTA' }])
    expect(segunda.slice(1, 3)).toEqual([4, { prioridad: 'ALTA' }])
  })

  it('si otra persona cambió OTRO campo, el reintento no lo toca y no hay nada que pisar', async () => {
    const user = userEvent.setup()
    vi.mocked(api.editarDatos)
      .mockRejectedValueOnce(new ApiClientError(409, 'CASO_CAMBIO_ENTRE_TANTO', 'cambió'))
      .mockResolvedValueOnce(caso())
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: 'Editar datos' }))
    await user.type(screen.getByRole('spinbutton', { name: 'Cantidad observada' }), '5')
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({ version: 4, prioridad: 'URGENTE' }))
    await user.click(screen.getByRole('button', { name: 'Guardar datos' }))
    expect(await screen.findByText('Otra persona cambió este caso mientras editabas. Lo que tú cambiaste no toca lo suyo.')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Prioridad' })).toHaveValue('URGENTE')
    await user.click(screen.getByRole('button', { name: 'Guardar datos' }))
    await waitFor(() => expect(api.editarDatos).toHaveBeenLastCalledWith(7, 4, { cantidad: '5' }, expect.any(String)))
  })

  it('comentario con @mención: sugiere participantes, Enter elige y Enter envía; un reintento usa el mismo id', async () => {
    const user = userEvent.setup()
    vi.mocked(api.comentar)
      .mockRejectedValueOnce(new ApiClientError(0, 'SIN_CONEXION', 'sin red'))
      .mockResolvedValueOnce({ ...caso().eventos[0], id: 12, tipo: 'COMENTARIO', comentario: 'Hola @JSERNA' })
    renderDetalle()
    const caja = await screen.findByLabelText('Comentario')
    await user.type(caja, 'Hola @JS')
    const lista = screen.getByRole('listbox', { name: 'Mencionar a' })
    expect(within(lista).getAllByRole('option').map((o) => o.textContent)).toEqual(['@JSERNA informes y OT'])
    await user.keyboard('{Enter}')
    expect(caja).toHaveValue('Hola @JSERNA ')
    await user.keyboard('{Enter}')
    expect(await screen.findByText(/No se envió/)).toBeInTheDocument()
    expect(caja).toHaveValue('Hola @JSERNA ')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => expect(caja).toHaveValue(''))
    const [a, b] = vi.mocked(api.comentar).mock.calls
    expect(a[1]).toBe('Hola @JSERNA')
    expect(a[2]).toBe(b[2])
  })

  it('lo que hace otra persona llega por el stream y recarga el detalle; muestra quién escribe (sin uno mismo)', async () => {
    renderDetalle()
    await screen.findByRole('heading', { name: 'Caso #7 · TWLC1256' })
    const es = EventSourceFalso.ultima()
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({
      eventos: [...caso().eventos, { ...caso().eventos[0], id: 12, tipo: 'COMENTARIO', accion: null, usuario: 'JSERNA', comentario: 'Ya la cambié' }],
      ultimo_evento_id: 12,
    }))
    act(() => {
      es.abrir()
      es.emitir('presencia', { usuarios: ['EVENTURA', 'JSERNA'] })
      es.emitir('caso', { ...caso().eventos[0], id: 12 })
    })
    expect(screen.getByText('JSERNA está escribiendo…')).toBeInTheDocument()
    expect(await screen.findByText('Ya la cambié')).toBeInTheDocument()
    expect(EventSourceFalso.abiertas).toHaveLength(1) // recargar no abre otra conexión
  })

  it('avisa cuando se pierde la conexión en tiempo real', async () => {
    renderDetalle()
    await screen.findByRole('heading', { name: 'Caso #7 · TWLC1256' })
    act(() => { window.dispatchEvent(new Event('offline')) })
    expect(await screen.findByRole('alert')).toHaveTextContent('Sin conexión a internet')
  })

  it('si se abre sin red, lo dice (no un error genérico) y carga solo al volver la red', async () => {
    onlineManager.setOnline(false)
    renderDetalle()
    expect(await screen.findByText(/el caso se cargará al volver la red/)).toBeInTheDocument()
    act(() => onlineManager.setOnline(true))
    expect(await screen.findByRole('heading', { name: 'Caso #7 · TWLC1256' })).toBeInTheDocument()
  })

  it('"Abrir en ventana propia" abre la ruta /ventana; la ventana propia no tiene menú ni ese botón', async () => {
    const user = userEvent.setup()
    renderDetalle()
    await user.click(await screen.findByRole('button', { name: '↗ Abrir en ventana propia' }))
    expect(api.abrirEnVentanaPropia).toHaveBeenCalledWith('/fotos-fuentes/casos/7/ventana')
  })

  it('en ventana propia muestra el mismo caso, sin enlace de volver ni botón de ventana', async () => {
    renderDetalle('/fotos-fuentes/casos/7/ventana')
    expect(await screen.findByRole('heading', { name: 'Caso #7 · TWLC1256' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '↗ Abrir en ventana propia' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '← Casos' })).not.toBeInTheDocument()
  })

  it('un caso cerrado no recibe comentarios ni fotos', async () => {
    vi.mocked(api.obtenerCaso).mockResolvedValue(caso({ estado: 'CERRADO', acciones: [], campos_editables: [], cerrado_por: 'EVENTURA', cerrado_at: '2026-10-06T12:00:00+00:00' }))
    renderDetalle()
    expect(await screen.findByText('El caso está cerrado: ya no recibe comentarios.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '📷 Agregar foto' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Editar datos' })).not.toBeInTheDocument()
  })
})
