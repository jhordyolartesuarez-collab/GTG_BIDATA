// Pantalla «Usuarios»: lo que pinta, que pida la contraseña y que nunca la deje a la vista de la mascota.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { UsuariosPage } from './UsuariosPage'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import { ApiClientError } from '../../api/client'
import * as api from '../../api/usuarios'
import type { ListaUsuarios, Usuario } from '../../api/usuarios'

vi.mock('../../api/usuarios')

const usuario = (extra: Partial<Usuario> = {}): Usuario => ({
  username: 'BETO', role: 'CONTROL_CALIDAD', activo: true, ultimo_ingreso: null, creado_at: '2026-11-01T08:00:00',
  permisos: [], bloqueo: null, ...extra,
})
const lista = (usuarios: Usuario[]): ListaUsuarios => ({
  usuarios,
  roles: [{ id: 'ADMINISTRADOR', descripcion: 'Todo.' }, { id: 'CONTROL_CALIDAD', descripcion: 'Calidad.' }, { id: 'MARKETING', descripcion: 'Solo mira.' }],
  permisos: [{ id: 'ALMACEN_REPUESTOS', descripcion: 'Encargado del almacén.' }],
  eventos: [{ usuario: 'CALI', evento: 'ROL', detalle: 'MARKETING -> GARANTIAS', actor: 'JOLARTE', creado_at: '2026-12-01T10:00:00' }],
})

function pintar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ConfirmProvider><UsuariosPage /></ConfirmProvider></QueryClientProvider>)
}
const tarjeta = (nombre: string) => screen.findByRole('listitem', { name: nombre })

describe('UsuariosPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.listarUsuarios).mockResolvedValue(lista([
      usuario({ username: 'ANA', role: 'ADMINISTRADOR', bloqueo: 'Es tu usuario: lo cambia otro.' }), usuario(),
    ]))
  })

  it('muestra cada persona, el registro y por qué no se puede tocar a alguien', async () => {
    pintar()
    const ana = within(await tarjeta('ANA'))
    expect(ana.getByText('Es tu usuario: lo cambia otro.')).toBeInTheDocument()
    expect(ana.queryByRole('button', { name: 'Cambiar rol', hidden: true })).toBeNull()
    expect(ana.queryByRole('button', { name: 'Desactivar', hidden: true })).toBeNull()
    expect(within(await tarjeta('BETO')).getByText('Último ingreso: Nunca')).toBeInTheDocument()
    expect(screen.getByText(/cambió el rol de CALI: MARKETING → GARANTIAS/)).toBeInTheDocument()
  })

  it('cambiar el rol pide la contraseña y solo entonces llama al servidor', async () => {
    vi.mocked(api.cambiarRol).mockResolvedValue({ usuario: usuario({ role: 'MARKETING' }) })
    pintar()
    const beto = within(await tarjeta('BETO'))
    const boton = beto.getByRole('button', { name: 'Cambiar rol', hidden: true })
    expect(boton).toBeDisabled() // mismo rol: nada que cambiar
    await userEvent.selectOptions(beto.getByLabelText('Rol de BETO'), 'MARKETING')
    await userEvent.click(boton)
    expect(api.cambiarRol).not.toHaveBeenCalled()
    const clave = screen.getByLabelText('Tu contraseña')
    expect(clave).toHaveAttribute('type', 'password')
    await userEvent.type(clave, 'mi-clave')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))
    expect(api.cambiarRol).toHaveBeenCalledWith('BETO', 'MARKETING', 'mi-clave')
    expect(await screen.findByText('BETO ahora es MARKETING.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Tu contraseña')).toBeNull()
  })

  it('contraseña incorrecta: lo dice tal cual, sin mandar al login, y deja reintentar', async () => {
    vi.mocked(api.cambiarActivo).mockRejectedValue(new ApiClientError(401, 'CREDENCIALES_INVALIDAS', 'La contraseña no es correcta.'))
    pintar()
    await userEvent.click(within(await tarjeta('BETO')).getByRole('button', { name: 'Desactivar', hidden: true }))
    await userEvent.type(screen.getByLabelText('Tu contraseña'), 'mala')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))
    expect(await screen.findByText('La contraseña no es correcta.')).toBeInTheDocument()
    expect(api.cambiarActivo).toHaveBeenCalledWith('BETO', false, 'mala')
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeEnabled()
  })

  it('si quedó desactivado pero falló Supabase, el aviso se ve como alerta', async () => {
    vi.mocked(api.cambiarActivo).mockResolvedValue({ usuario: usuario({ activo: false }), aviso: 'No se pudo quitar su lectura.' })
    pintar()
    await userEvent.click(within(await tarjeta('BETO')).getByRole('button', { name: 'Desactivar', hidden: true }))
    await userEvent.type(screen.getByLabelText('Tu contraseña'), 'x{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo quitar su lectura.')
  })

  it('dar un permiso pide confirmación; cancelar no hace nada', async () => {
    vi.mocked(api.cambiarPermiso).mockResolvedValue({ usuario: usuario({ permisos: ['ALMACEN_REPUESTOS'] }) })
    pintar()
    const dar = within(await tarjeta('BETO')).getByRole('button', { name: 'Dar permiso ALMACEN REPUESTOS a BETO', hidden: true })
    await userEvent.click(dar)
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(api.cambiarPermiso).not.toHaveBeenCalled()
    await userEvent.click(dar)
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(api.cambiarPermiso).toHaveBeenCalledWith('BETO', 'ALMACEN_REPUESTOS', true))
  })

  it('con el servidor sin reiniciar (404) explica qué falta', async () => {
    vi.mocked(api.listarUsuarios).mockRejectedValue(new ApiClientError(404, 'HTTP_404', 'Not Found'))
    pintar()
    expect(await screen.findByText('Falta reiniciar el servidor')).toBeInTheDocument()
  })
})
