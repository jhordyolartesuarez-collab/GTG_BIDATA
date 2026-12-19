import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuditSelectionPanel } from './AuditSelectionPanel'
import { AuthProvider } from '../../features/auth/AuthContext'
import * as saveApi from '../../api/save'
import * as authApi from '../../api/auth'
import type { AuditPreviewResult } from '../../api/audit'
import type { AuditPreviewSummary, ProductAuditDetail } from '../../types/api'

vi.mock('../../api/save', async (original) => ({ ...(await original<typeof saveApi>()), REAL_SAVE_ENABLED: true, commit: vi.fn() }))
vi.mock('../../api/auth')

function producto(i: number, extra: Partial<ProductAuditDetail> = {}): ProductAuditDetail {
  return {
    indice_original: i, modelo: `M${i}`, sku: `S${i}`, clasificacion: 'EXISTENTE', excel_row: i + 1,
    n_orden_actual: null, n_orden_propuesto: null, errores: [], advertencias: [],
    cambios: [{ columna: 'descripcion', encabezado: 'Descripción', valor_anterior: 'a', valor_propuesto: 'b', tipo_cambio: 'MODIFICADO', calculado: false, editable: true }],
    avance_actual: null, avance_propuesto: null, vigente_actual: null, vigente_propuesto: null,
    ft_web_actual: null, ft_web_propuesto: null, puede_guardarse: true, ...extra,
  }
}
const BLOQUEADO = { puede_guardarse: false, clasificacion: 'CONFLICTIVO' as const, errores: ['Modelo y SKU no coinciden'] }
const CAMPO_VALOR = { puede_guardarse: false, bloqueado_solo_por_campo_valor: true, errores: ['Campo3 sin Valor3'] }

function auditoria(previewId: string, detalle: ProductAuditDetail[], resumen: Partial<AuditPreviewSummary> = {}): AuditPreviewResult {
  return {
    previewId, expiresAt: '',
    data: {
      modo: 'EDIT', detalle, manifest: {} as never,
      resumen: {
        total_recibidos: detalle.length, nuevos: 0, existentes: detalle.length, modificados: detalle.length, sin_cambios: 0,
        conflictivos: 0, duplicados: 0, invalidos: 0, bloqueantes: 0, advertencias: 0, celdas_modificadas: detalle.length,
        celdas_borradas: 0, celdas_nuevas: 0, puede_guardarse: detalle.every((d) => d.puede_guardarse), ...resumen,
      },
    },
  }
}

const auditar = vi.fn()
const onCommitted = vi.fn()

function montar(original: AuditPreviewResult, visible?: (d: ProductAuditDetail) => boolean) {
  const filas = original.data.detalle.map((d) => ({ modelo: d.modelo, sku: d.sku }))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <AuditSelectionPanel auditoria={original} obtenerFilas={() => filas} auditar={auditar} visible={visible} onCommitted={onCommitted} />
      </AuthProvider>
    </QueryClientProvider>,
  )
}

async function guardarDeVerdad(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('checkbox', { name: /He revisado la auditoría previa/ }))
  await user.type(screen.getByLabelText(/para habilitar el botón/), 'GUARDAR')
  await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))
}

describe('AuditSelectionPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'admin', role: 'ADMINISTRADOR' })
    vi.mocked(saveApi.commit).mockResolvedValue({
      status: 'COMPLETED', errors: [], warnings: [], transitions: [], replacement_performed: true,
    } as never)
  })

  it('con todo marcado guarda la auditoría original, sin auditar de nuevo', async () => {
    const user = userEvent.setup()
    montar(auditoria('original', [producto(1), producto(2)]))
    expect(screen.getByRole('checkbox', { name: 'Guardar M1' })).toBeChecked()
    await guardarDeVerdad(user)
    await waitFor(() => expect(onCommitted).toHaveBeenCalledWith([1, 2]))
    expect(saveApi.commit).toHaveBeenCalledWith('original', 'admin')
    expect(auditar).not.toHaveBeenCalled()
  })

  it('un bloqueado no frena a los demás: se audita y se guarda solo lo marcado', async () => {
    const user = userEvent.setup()
    auditar.mockResolvedValue(auditoria('parcial', [producto(1), producto(2)]))
    montar(auditoria('original', [producto(1), producto(2, BLOQUEADO), producto(3)]))

    const bloqueado = screen.getByRole('checkbox', { name: 'Guardar M2' })
    expect(bloqueado).not.toBeChecked()
    expect(bloqueado).toBeDisabled()
    expect(screen.getByText('Modelo y SKU no coinciden')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Guardar de verdad' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Continuar con 2 de 3' }))
    expect(auditar).toHaveBeenCalledWith([{ modelo: 'M1', sku: 'S1' }, { modelo: 'M3', sku: 'S3' }])

    await guardarDeVerdad(user)
    await waitFor(() => expect(onCommitted).toHaveBeenCalledWith([1, 3]))
    expect(saveApi.commit).toHaveBeenCalledWith('parcial', 'admin')
    // Ya guardado: la selección queda fija.
    expect(screen.getByRole('checkbox', { name: 'Guardar M1' })).toBeDisabled()
  })

  it('cambiar la selección descarta lo ya preparado: nunca se guarda una selección anterior', async () => {
    const user = userEvent.setup()
    auditar.mockResolvedValue(auditoria('parcial', [producto(1), producto(2)]))
    montar(auditoria('original', [producto(1), producto(2), producto(3)]))
    await user.click(screen.getByRole('checkbox', { name: 'Guardar M3' }))
    await user.click(screen.getByRole('button', { name: 'Continuar con 2 de 3' }))
    expect(await screen.findByRole('heading', { name: 'Lo que se va a guardar' })).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Guardar M2' }))
    expect(screen.queryByRole('heading', { name: 'Lo que se va a guardar' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Guardar de verdad' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continuar con 1 de 3' })).toBeEnabled()

    await user.click(screen.getByRole('button', { name: 'Desmarcar todos' }))
    expect(screen.getByRole('button', { name: 'Continuar con 0 de 3' })).toBeDisabled()
  })

  it('Campo/Valor incompleto viene sin marcar; al marcarlo sigue exigiendo REVISADO', async () => {
    const user = userEvent.setup()
    montar(auditoria('original', [producto(1), producto(2, CAMPO_VALOR)], { requiere_revision: true }))
    const casilla = screen.getByRole('checkbox', { name: 'Guardar M2' })
    expect(casilla).not.toBeChecked()
    await user.click(casilla)
    expect(await screen.findByLabelText(/Escribe REVISADO/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Guardar de verdad' })).toBeDisabled()
  })

  it('el filtro solo cambia lo que se ve: los ocultos siguen contados', () => {
    montar(
      auditoria('original', [producto(1), producto(2, { clasificacion: 'NUEVO' })]),
      (d) => d.clasificacion === 'NUEVO',
    )
    expect(screen.queryByRole('checkbox', { name: 'Guardar M1' })).not.toBeInTheDocument()
    expect(within(screen.getByRole('status')).getByText('2 de 2')).toBeInTheDocument()
    expect(screen.getByText('El filtro solo cambia lo que ves, no lo que se guarda.')).toBeInTheDocument()
  })

  it('un solo producto se ve igual que siempre, sin casillas', () => {
    montar(auditoria('original', [producto(1)]))
    expect(screen.queryByRole('checkbox', { name: 'Guardar M1' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Se guardarán/)).not.toBeInTheDocument()
  })
})
