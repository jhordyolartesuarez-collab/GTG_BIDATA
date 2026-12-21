import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AuthProvider } from '../../features/auth/AuthContext'
import { ApiClientError } from '../../api/client'
import * as authApi from '../../api/auth'
import * as lectura from '../../api/supabaseLectura'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ConfirmProvider } from '../feedback/ConfirmDialog'
import { ToastProvider } from '../feedback/ToastProvider'

vi.mock('../../api/auth')
vi.mock('../../api/supabaseLectura', async (original) => ({
  ...(await original<typeof import('../../api/supabaseLectura')>()),
  lecturaDisponible: true,
  iniciarSesionLectura: vi.fn(),
  buscarProductos: vi.fn(),
  enviarVeredicto: vi.fn(),
  misEnvios: vi.fn(),
  esOperaciones: vi.fn(async () => false),
  retomarSesion: vi.fn(async () => null),
  rest: vi.fn(),
}))

describe('ModoLectura (PC apagada)', () => {
  it('con el proxy en 502 entra, busca y muestra la ficha con los pares Campo/Valor', async () => {
    vi.mocked(authApi.status).mockRejectedValue(new ApiClientError(502, 'HTTP_502', 'Error 502'))
    vi.mocked(lectura.iniciarSesionLectura).mockResolvedValue('tok')
    vi.mocked(lectura.buscarProductos).mockResolvedValue([
      { modelo_norm: 'TW1', modelo: 'TW1', sku: '123', descripcion_corta: 'Taladro', campo1: 'Potencia', valor1: '800 W' },
    ])
    render(
      <AuthProvider>
        <div>app normal</div>
      </AuthProvider>,
    )
    expect(await screen.findByText(/Modo sin PC/)).toBeInTheDocument()
    expect(screen.queryByText('app normal')).not.toBeInTheDocument()

    await userEvent.type(screen.getByLabelText('Usuario'), 'jolarte')
    await userEvent.type(screen.getByLabelText('Contraseña'), 'secreta123')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    expect(lectura.iniciarSesionLectura).toHaveBeenCalledWith('jolarte', 'secreta123')

    await userEvent.type(await screen.findByLabelText(/Buscar por modelo/), 'tw')
    await userEvent.click(screen.getByRole('button', { name: 'Buscar' }))
    expect(lectura.buscarProductos).toHaveBeenCalledWith('tok', 'tw')
    await userEvent.click(await screen.findByRole('button', { name: /TW1/ }))
    expect(screen.getByText('Potencia')).toBeInTheDocument()
    expect(screen.getByText('800 W')).toBeInTheDocument()
  })

  it('deja una observación en el buzón y muestra su estado', async () => {
    vi.mocked(authApi.status).mockRejectedValue(new ApiClientError(0, 'NETWORK', 'sin red'))
    vi.mocked(lectura.iniciarSesionLectura).mockResolvedValue('tok')
    vi.mocked(lectura.enviarVeredicto).mockResolvedValue()
    vi.mocked(lectura.misEnvios)
      .mockResolvedValueOnce([])
      .mockResolvedValue([{
        id: 7, tipo: 'VEREDICTO', estado: 'RECHAZADO', motivo: 'Faltan fotos', creado_at: '2026-10-16T12:00:00Z',
        payload: { prefijo: '2026', numero: 93, modelo: 'AB-1', veredicto: 'OBSERVACION', chips: ['Caja Rota (CCA)'], texto: '' },
      }])
    render(<AuthProvider><div>app normal</div></AuthProvider>)
    await userEvent.type(await screen.findByLabelText('Usuario'), 'mluis')
    await userEvent.type(screen.getByLabelText('Contraseña'), 'secreta123')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    await userEvent.click(await screen.findByRole('tab', { name: 'Revisión de calidad' }))

    await userEvent.type(screen.getByLabelText('N.º packing'), '93')
    await userEvent.type(screen.getByLabelText('Modelo'), 'ab-1')
    await userEvent.click(screen.getByRole('radio', { name: /Observación/ }))
    expect(screen.getByRole('button', { name: 'Enviar revisión' })).toBeDisabled() // sin motivo no sale
    await userEvent.click(screen.getByRole('button', { name: 'Caja Rota (CCA)' }))
    await userEvent.click(screen.getByRole('button', { name: 'Enviar revisión' }))

    expect(lectura.enviarVeredicto).toHaveBeenCalledWith('tok', expect.objectContaining({
      numero: 93, modelo: 'AB-1', veredicto: 'OBSERVACION', chips: ['Caja Rota (CCA)'],
    }), expect.any(String))
    expect(await screen.findByText(/Rechazado: Faltan fotos/)).toBeInTheDocument()
  })

  it('con la PC apagada (530 de Cloudflare) operaciones entra a su agenda y empieza una descarga', async () => {
    vi.mocked(authApi.status).mockRejectedValue(new ApiClientError(530, 'HTTP_530', 'Error 530'))
    vi.mocked(lectura.iniciarSesionLectura).mockResolvedValue('tok')
    vi.mocked(lectura.esOperaciones).mockResolvedValue(true)
    const packing = {
      packing_id: 'P2026-131', importaciones: { proveedor: 'TOTAL', fecha_descarga: '2099-01-01', vencimiento: null }, gnrl: null, registro: null,
      alertas: [], estado: 'PENDIENTE', fecha_calidad: null, fecha_descarga: null, fecha_programada: '2099-01-01', productividad: null,
    }
    const buzon: object[] = []
    vi.mocked(lectura.rest).mockImplementation(async (tabla, q, cuerpo) => {
      if (cuerpo) buzon.push({ id: buzon.length + 1, creado_at: new Date().toISOString(), usuario: 'jcortez', payload: (cuerpo as { payload: object }).payload })
      if (tabla === 'buzon') return (cuerpo ? buzon.slice(-1) : [...buzon]) as never
      return (q.clave === 'eq.tablero' ? [{ actualizado_at: '2026-12-21T22:58:00Z', datos: { anio: 2026, anios: [2026], hoy: '2026-12-21',
        caja_pesada_kg: 25, excel_de: '2026-12-07', packings: [packing], otros: [] } }] : []) as never
    })
    render(
      <QueryClientProvider client={new QueryClient()}><ToastProvider><ConfirmProvider>
        <AuthProvider><div>app normal</div></AuthProvider>
      </ConfirmProvider></ToastProvider></QueryClientProvider>,
    )
    await userEvent.type(await screen.findByLabelText('Usuario'), 'jcortez')
    await userEvent.type(screen.getByLabelText('Contraseña'), 'secreta123')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    await userEvent.click(await screen.findByRole('link', { name: 'Registrar descarga' }, { timeout: 5000 }))
    await userEvent.click(await screen.findByRole('button', { name: /Empezar la descarga ahora/ }, { timeout: 5000 }))
    expect(await screen.findByRole('timer')).toBeInTheDocument()
    expect(buzon).toMatchObject([{ payload: { packing_id: 'P2026-131', accion: 'iniciar' } }])
    expect(await screen.findByText(/1 registro en internet/)).toBeInTheDocument()
  })

  it('el correo espejo coincide con el del backend', () => {
    expect(lectura.correoLectura(' JOlarte ')).toBe('jolarte@gtg-bidata.invalid')
  })
})
