import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { GlobalMigrationPage } from './GlobalMigrationPage'
import * as api from '../../api/globalMigration'
import type { GlobalMigrationRowsPage, GlobalMigrationStatus } from '../../types/api'

vi.mock('../../api/globalMigration')

const OP = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'

function estado(overrides: Partial<GlobalMigrationStatus> = {}): GlobalMigrationStatus {
  return {
    operation_id: OP,
    estado: 'PLAN_CREATED',
    modo: 'GLOBAL_CALCULATED_COLUMNS_MIGRATION',
    usuario: 'JOLARTE',
    inicio: '2026-08-24T18:00:00',
    fin: null,
    archivo_origen: 'Información de datos técnicos.xlsm',
    archivo_candidato: null,
    hash_origen_corto: '17720BECB3CC…',
    hash_zk_corto: '3AECCC5C5B8F…',
    hash_candidato_corto: null,
    produccion_modificada: false,
    commit_productivo_disponible: false,
    listo_para_validacion_manual: false,
    resumen: {
      total_productos: 7622,
      rango_migrado: 'CJ2:CL7623',
      columnas: { avance: 'CJ', vigente: 'CK', ftweb: 'CL', norden: 'CI' },
      filas_que_cambiaran: 7559,
      filas_ya_migradas: 63,
      filas_bloqueadas: 0,
      modelos_no_encontrados_en_zk: 0,
      modelos_ambiguos_en_zk: 0,
      inventario_formulas_antes: {
        formulas_por_columna: { CJ: 7498, CK: 7559, CL: 7498 },
        formulas_totales: 22555,
        grupos_compartidos: 262,
        grupos_sin_maestra: [],
      },
      naturaleza_diferencias: {
        avance: { MEJORA_REDACCION: 2785, MEJORA_REGLA_MAS_ESTRICTA: 15 },
        vigente: { DATO_DESACTUALIZADO_VS_FUENTE: 3 },
        ftweb: { CONSECUENCIA_DEL_NUEVO_AVANCE: 15 },
      },
      version_reglas: '2026-08-24.cjckcl.v1',
    },
    verificacion: {
      passed: null,
      fallos: [],
      advertencias: [],
      comparacion_celdas: {},
      comparacion_componentes: {},
    },
    eventos: [
      { timestamp: '2026-08-24T18:00:00', estado: 'AUDIT_STARTED', detalle: null },
      { timestamp: '2026-08-24T18:00:09', estado: 'AUDIT_COMPLETED', detalle: null },
      { timestamp: '2026-08-24T18:00:09', estado: 'PLAN_CREATED', detalle: null },
    ],
    bloqueos: [],
    reportes: ['audit_summary.json'],
    ...overrides,
  }
}

function pagina(overrides: Partial<GlobalMigrationRowsPage> = {}): GlobalMigrationRowsPage {
  return {
    operation_id: OP,
    filtro: 'cambiaran',
    total: 1,
    pagina: 1,
    por_pagina: 25,
    filas: [
      {
        fila: 1238,
        modelo: 'BS-SF115',
        sku: '24928',
        n_orden: '1237',
        l_negocio: 'MAQUINARIA',
        clasificacion: 'WILL_CHANGE',
        zk: 'VIGENTE',
        celdas: {
          CJ: {
            tipo: 'FORMULA_COMPARTIDA_SEGUIDORA',
            clase: 'FORMULA_DIFFERS_FROM_PROPOSED',
            naturaleza: 'MEJORA_REGLA_MAS_ESTRICTA',
            actual: '',
            propuesto: 'Campo6 contiene "30-300A", pero Valor6 está vacío.',
          },
          CK: {
            tipo: 'FORMULA_COMPLETA',
            clase: 'FORMULA_MATCHES_PROPOSED',
            naturaleza: 'SIN_DIFERENCIA',
            actual: 'VIGENTE',
            propuesto: 'VIGENTE',
          },
          CL: {
            tipo: 'FORMULA_COMPARTIDA_SEGUIDORA',
            clase: 'FORMULA_DIFFERS_FROM_PROPOSED',
            naturaleza: 'CONSECUENCIA_DEL_NUEVO_AVANCE',
            actual: 'SI',
            propuesto: 'NO',
          },
        },
        errores: [],
        advertencias: [],
      },
    ],
    ...overrides,
  }
}

function renderizar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <GlobalMigrationPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.listar).mockResolvedValue({
    operaciones: [],
    bloqueos: [],
    commit_productivo_disponible: false,
    version_reglas: '2026-08-24.cjckcl.v1',
    version_codigo: 'ABCDEF012345',
  })
  vi.mocked(api.filas).mockResolvedValue(pagina())
})

describe('GlobalMigrationPage', () => {
  it('deja claro desde el inicio que producción no se toca', async () => {
    renderizar()
    expect(await screen.findByText(/nunca modifica el archivo productivo/i)).toBeInTheDocument()
  })

  it('el botón de generar copia está deshabilitado antes de auditar', async () => {
    renderizar()
    const boton = await screen.findByRole('button', { name: /generar copia para validar/i })
    expect(boton).toBeDisabled()
  })

  it('tras auditar muestra el resumen y la naturaleza de las diferencias', async () => {
    vi.mocked(api.auditar).mockResolvedValue(estado())
    renderizar()
    await userEvent.click(await screen.findByRole('button', { name: /ejecutar auditoría/i }))

    expect(await screen.findByRole("status")).toHaveTextContent(/plan listo, sin bloqueantes/i)
    expect(screen.getByText('7622')).toBeInTheDocument()
    expect(screen.getByText('22555')).toBeInTheDocument()
    expect(screen.getByText(/producción no ha sido modificada/i)).toBeInTheDocument()
    expect(
      screen.getByText(/la regla mejorada detecta un pendiente que la fórmula no veía/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/el valor guardado quedó atrás respecto de la fuente/i)).toBeInTheDocument()
  })

  it('muestra el detalle actual y propuesto de CJ, CK y CL de un producto', async () => {
    vi.mocked(api.auditar).mockResolvedValue(estado())
    renderizar()
    await userEvent.click(await screen.findByRole('button', { name: /ejecutar auditoría/i }))

    const tarjeta = (await screen.findByText('BS-SF115')).closest('div')?.parentElement
      ?.parentElement as HTMLElement
    await userEvent.click(within(tarjeta).getByRole('button', { name: /ver detalle/i }))

    expect(await screen.findByText(/Campo6 contiene "30-300A"/)).toBeInTheDocument()
    expect(screen.getByText('NO')).toBeInTheDocument()
    // Un AVANCE vacío se dice explícitamente, no se deja en blanco.
    expect(screen.getAllByText(/\(vacío — sin pendientes\)/).length).toBeGreaterThan(0)
  })

  it('un bloqueo activo se anuncia pero no impide auditar', async () => {
    vi.mocked(api.listar).mockResolvedValue({
      operaciones: [],
      bloqueos: ['Hay una conciliación administrativa pendiente (operación 35a3153c…).'],
      commit_productivo_disponible: false,
      version_reglas: '2026-08-24.cjckcl.v1',
      version_codigo: 'ABCDEF012345',
    })
    renderizar()
    expect(await screen.findByRole('alert')).toHaveTextContent(/conciliación administrativa pendiente/i)
    expect(await screen.findByRole('button', { name: /ejecutar auditoría/i })).toBeEnabled()
    expect(screen.getByRole('button', { name: /generar copia para validar/i })).toBeDisabled()
  })

  it('con la copia lista muestra las instrucciones de validación en Excel', async () => {
    vi.mocked(api.auditar).mockResolvedValue(estado())
    vi.mocked(api.generarCandidata).mockResolvedValue(
      estado({
        estado: 'READY_FOR_MANUAL_VALIDATION',
        listo_para_validacion_manual: true,
        archivo_candidato: 'GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_193000.xlsm',
        hash_candidato_corto: 'CE92488527EA…',
        verificacion: {
          passed: true,
          fallos: [],
          advertencias: [],
          comparacion_celdas: {
            celdas_distintas_en_rango_migrado: 22861,
            filas_afectadas: 7621,
            total_celdas_distintas_fuera_del_rango: 0,
          },
          comparacion_componentes: { identicas: 20, modificadas: ['xl/worksheets/sheet1.xml'] },
        },
      }),
    )
    renderizar()
    await userEvent.click(await screen.findByRole('button', { name: /ejecutar auditoría/i }))
    await userEvent.click(await screen.findByRole('button', { name: /generar copia para validar/i }))

    expect(await screen.findByRole("status")).toHaveTextContent(/copia lista para validación manual/i)
    expect(screen.getByText(/no empieza con «=»/i)).toBeInTheDocument()
    expect(screen.getByText(/0 — ninguna/)).toBeInTheDocument()
    expect(screen.getByText(/verificación automática superada/i)).toBeInTheDocument()
  })

  it('nunca ofrece un botón que migre producción', async () => {
    vi.mocked(api.auditar).mockResolvedValue(
      estado({ estado: 'READY_FOR_MANUAL_VALIDATION', listo_para_validacion_manual: true }),
    )
    renderizar()
    await userEvent.click(await screen.findByRole('button', { name: /ejecutar auditoría/i }))
    await screen.findByRole("status")

    for (const prohibido of [/migrar producción/i, /reemplazar/i, /aplicar en producción/i, /confirmar migración/i]) {
      expect(screen.queryByRole('button', { name: prohibido })).toBeNull()
    }
  })

  it('no muestra rutas del servidor ni hashes completos', async () => {
    vi.mocked(api.auditar).mockResolvedValue(estado())
    const { container } = renderizar()
    await userEvent.click(await screen.findByRole('button', { name: /ejecutar auditoría/i }))
    await screen.findByRole("status")

    const texto = container.textContent ?? ''
    expect(texto).not.toMatch(/\\\\192\.168/)
    expect(texto).not.toMatch(/[A-F0-9]{64}/)
    expect(texto).toContain('Información de datos técnicos.xlsm')
  })

  it('los filtros piden al servidor el subconjunto correspondiente', async () => {
    vi.mocked(api.auditar).mockResolvedValue(estado())
    renderizar()
    await userEvent.click(await screen.findByRole('button', { name: /ejecutar auditoría/i }))
    await screen.findByRole('button', { name: 'Bloqueados' })

    await userEvent.click(screen.getByRole('button', { name: 'Bloqueados' }))
    await waitFor(() =>
      expect(vi.mocked(api.filas)).toHaveBeenCalledWith(
        OP,
        expect.objectContaining({ filtro: 'bloqueados', pagina: 1 }),
        expect.anything(),
      ),
    )
  })
})
