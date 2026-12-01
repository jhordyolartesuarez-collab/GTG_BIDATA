import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AppShell } from './AppShell'
import { AuthProvider } from '../../features/auth/AuthContext'
import * as authApi from '../../api/auth'
import * as statusApi from '../../api/status'
import * as reconciliationApi from '../../api/reconciliation'
import * as notificationsApi from '../../api/notifications'
import * as draftsApi from '../../api/drafts'
import type { TechnicalStatus } from '../../types/api'

vi.mock('../../api/auth')
vi.mock('../../api/status')

function renderShell(path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <AppShell>
            <div>Contenido</div>
          </AppShell>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AppShell -- drawer móvil', () => {
  beforeEach(() => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'admin', role: 'ADMINISTRADOR' })
    vi.mocked(statusApi.technicalStatus).mockResolvedValue({
      commit_habilitado: false,
    } as TechnicalStatus)
  })

  it('el fondo y el botón × del drawer tienen nombres accesibles DISTINTOS (regresión: antes ambos eran "Cerrar menú", ambiguo para lectores de pantalla y para selectores de prueba en modo estricto)', async () => {
    renderShell()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Abrir menú de navegación' }))

    // Si ambos compartieran nombre accesible, esta consulta lanzaría por
    // encontrar más de un elemento (comportamiento "modo estricto" de
    // Testing Library/Playwright ante un selector ambiguo).
    const cerrar = screen.getByRole('button', { name: 'Cerrar menú' })
    const fondo = screen.getByRole('button', { name: 'Descartar panel de navegación' })
    expect(cerrar).not.toBe(fondo)
    expect(cerrar.getAttribute('aria-label')).not.toBe(fondo.getAttribute('aria-label'))
  })

  it('clickear el botón × cierra el drawer', async () => {
    renderShell()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Abrir menú de navegación' }))
    expect(screen.getByRole('dialog', { name: 'Menú de navegación' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cerrar menú' }))
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).not.toBeInTheDocument()
  })

  it('Escape cierra el drawer y devuelve el foco al botón que lo abrió (sistema de movimiento: useFocusTrap compartido)', async () => {
    renderShell()
    const user = userEvent.setup()
    const hamburger = await screen.findByRole('button', { name: 'Abrir menú de navegación' })
    await user.click(hamburger)
    expect(screen.getByRole('dialog', { name: 'Menú de navegación' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).not.toBeInTheDocument()
    expect(hamburger).toHaveFocus()
  })

  it('muestra el aviso de modo de prueba cuando commit_habilitado=false (Etapa 7, sección 5/13 del encargo)', async () => {
    renderShell()
    const avisos = await screen.findAllByText('MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO')
    // Una copia visible en escritorio (encabezado) y otra en la franja móvil -- ambas presentes en el DOM.
    expect(avisos.length).toBeGreaterThanOrEqual(1)
  })

  it('muestra el aviso de escritura real habilitada cuando commit_habilitado=true, en vez del de modo de prueba (corrección 2026-08-07: el aviso ya no es fijo)', async () => {
    vi.mocked(statusApi.technicalStatus).mockResolvedValue({
      commit_habilitado: true,
    } as TechnicalStatus)
    renderShell()
    const avisos = await screen.findAllByText('PRODUCCIÓN — ESCRITURA REAL HABILITADA')
    expect(avisos.length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText('MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO')).not.toBeInTheDocument()
  })

  it('mientras se confirma el estado del servidor, muestra el aviso de escritura real (no "modo de prueba") -- regresión encontrada en la prueba de navegador 2026-09-18', async () => {
    let resolver: (value: TechnicalStatus) => void = () => {}
    vi.mocked(statusApi.technicalStatus).mockReturnValue(
      new Promise((resolve) => {
        resolver = resolve
      }),
    )
    renderShell()
    // Antes de que la consulta resuelva, nunca debe afirmar "modo de prueba".
    expect(await screen.findAllByText('PRODUCCIÓN — ESCRITURA REAL HABILITADA')).not.toHaveLength(0)
    expect(screen.queryByText('MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO')).not.toBeInTheDocument()
    resolver({ commit_habilitado: false } as TechnicalStatus)
  })
})

describe('AppShell -- menú agrupado (T8: plan de conexión de pantallas)', () => {
  beforeEach(() => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'admin', role: 'ADMINISTRADOR' })
    vi.mocked(statusApi.technicalStatus).mockResolvedValue({
      commit_habilitado: false,
    } as TechnicalStatus)
  })

  it('Conciliación vive dentro del grupo "Avanzado", no en el nivel principal', async () => {
    renderShell()
    // `hidden: true` para encontrarlo aunque el <details> esté plegado --
    // el contenido de un <details> cerrado no entra en el árbol de
    // accesibilidad por defecto.
    const link = await screen.findByRole('link', { name: 'Conciliación', hidden: true })
    expect(link.closest('details')).not.toBeNull()
  })

  it('el grupo "Avanzado" arranca plegado en una ruta que no es de ese grupo', async () => {
    renderShell('/')
    const summary = await screen.findByText('Avanzado')
    const details = summary.closest('details')
    expect(details).not.toBeNull()
    expect(details).not.toHaveAttribute('open')
  })

  it('el grupo "Avanzado" arranca abierto estando en /administracion/conciliacion', async () => {
    renderShell('/administracion/conciliacion')
    const summary = await screen.findByText('Avanzado')
    expect(summary.closest('details')).toHaveAttribute('open')
  })

  // Conciliación puede vivir plegada en el menú sin quedar escondida de
  // verdad: el aviso real sigue en todas las pantallas via ReconciliationBanner.
  it('"Lista de productos" vive en el grupo "Productos" y "Ayuda" queda suelta al final (2026-11-02)', async () => {
    renderShell()
    const lista = await screen.findByRole('link', { name: 'Lista de productos', hidden: true })
    const ayuda = screen.getByRole('link', { name: 'Ayuda' })
    expect(lista.closest('details')?.querySelector('summary')).toHaveTextContent('Productos')
    expect(ayuda.closest('details')).toBeNull()
  })
})

describe('AppShell -- menú filtrado por rol (Tanda A: CONTROL_CALIDAD)', () => {
  it('CONTROL_CALIDAD ve solo Buscar, Control Packing UL y Ayuda -- nada de Dashboard, Avanzado ni el resto', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'calidad', role: 'CONTROL_CALIDAD' })
    vi.mocked(statusApi.technicalStatus).mockResolvedValue({
      commit_habilitado: false,
    } as TechnicalStatus)
    renderShell()

    // Buscar es lo único de "Productos" que ve: suelto. Control Packing también (sin Casos desde 2026-12-01, es lo
    // único de "Control de calidad"). Repuestos, plegado.
    expect(await screen.findByRole('link', { name: 'Buscar productos' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Buscar productos' }).closest('details')).toBeNull()
    expect(screen.getByRole('link', { name: 'Control Packing UL' }).closest('details')).toBeNull()
    expect(screen.getByText('Repuestos')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ayuda' })).toBeInTheDocument()

    expect(screen.queryByRole('link', { name: 'Dashboard' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Lista de productos' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Dispositivos', hidden: true })).not.toBeInTheDocument()
    // Sin nada de rol ADMINISTRADOR dentro de "Avanzado", el propio grupo no debe renderizarse.
    expect(screen.queryByText('Avanzado')).not.toBeInTheDocument()
  })

  it('CONTROL_CALIDAD no ve el banner de producción/prueba (pastilla "Solo lectura") y no dispara las llamadas admin-only (status, drafts, reconciliación) -- bug productivo Tanda 1 (2026-09-24); las notificaciones SÍ (Fase 4: cada persona recibe las suyas)', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'calidad', role: 'CONTROL_CALIDAD' })
    // Limpia el conteo de llamadas de pruebas ANTERIORES en este mismo archivo
    // (con rol ADMINISTRADOR sí llaman a status/drafts) -- sin esto la
    // aserción "no llamada" fallaría por arrastre, no por un bug real.
    vi.mocked(statusApi.technicalStatus).mockClear()
    vi.mocked(draftsApi.listarBorradores).mockClear()
    const reconciliacionSpy = vi.spyOn(reconciliationApi, 'pendientes')
    const notificacionesSpy = vi.spyOn(notificationsApi, 'listarNotificaciones')

    renderShell()
    await screen.findByRole('link', { name: 'Buscar productos' })

    expect(screen.queryByText('PRODUCCIÓN — ESCRITURA REAL HABILITADA')).not.toBeInTheDocument()
    expect(screen.queryByText('MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO')).not.toBeInTheDocument()
    expect(screen.getAllByText('SOLO LECTURA').length).toBeGreaterThanOrEqual(1)
    expect(statusApi.technicalStatus).not.toHaveBeenCalled()
    expect(draftsApi.listarBorradores).not.toHaveBeenCalled()
    // Fase 4 (2026-10-06): `/api/notifications` ya no es admin-only -- devuelve
    // a cada persona sus menciones y los casos que esperan su decisión.
    await waitFor(() => expect(notificacionesSpy).toHaveBeenCalled())
    expect(reconciliacionSpy).not.toHaveBeenCalled()

    reconciliacionSpy.mockRestore()
    notificacionesSpy.mockRestore()
  })
})
