import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { ActualizarDataPage } from './ActualizarDataPage'
import * as api from '../../api/actualizarData'
import type {
  AnalisisResponse,
  ProductoComparado,
  ProductosPage,
} from '../../api/actualizarData'

vi.mock('../../api/actualizarData', async (importOriginal) => {
  const real = await importOriginal<typeof api>()
  return {
    ...real,
    obtenerCampos: vi.fn(),
    analizar: vi.fn(),
    obtenerProductos: vi.fn(),
    obtenerSoloEnZk: vi.fn(),
    obtenerSeleccionables: vi.fn(),
    crearPreview: vi.fn(),
    obtenerModos: vi.fn(),
    obtenerCandidatas: vi.fn(),
    crearPlan: vi.fn(),
    revalidarPlan: vi.fn(),
  }
})

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({ user: { username: 'qa', role: 'ADMINISTRADOR' } }),
}))

const CAMPOS: api.CampoOrigen[] = [
  { campo: 'sku', hoja_zk: 'TOTAL_ZK', encabezado_zk: 'SKU' },
  { campo: 'descripcion', hoja_zk: 'TOTAL_ZK', encabezado_zk: 'NOMBRE' },
  { campo: 'codigo_familia', hoja_zk: 'SISTEMAS', encabezado_zk: 'Cod_Familia' },
  { campo: 'orden', hoja_zk: 'TOTAL_ZK', encabezado_zk: 'ORDEN' },
]

function makeAnalisis(overrides: Partial<AnalisisResponse> = {}): AnalisisResponse {
  return {
    analisis_id: 'analisis-1',
    generado_en: '2026-08-07T10:00:00',
    usuario: 'qa',
    entorno: 'development',
    version_algoritmo: 'ACTUALIZAR_DATA/1.0.0-textual-estricta',
    excel: {
      ruta_redactada: 'Información de datos técnicos.xlsm',
      existe: true,
      hash_sha256: '8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10',
      tamano_bytes: 6750582,
      fecha_modificacion: '2026-08-04T09:05:28',
    },
    zk: {
      ruta_redactada: 'ZK_ORDENAMIENTO.xlsx',
      existe: true,
      hash_sha256: '14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36',
      tamano_bytes: 2151119,
      fecha_modificacion: '2026-07-31T09:00:56',
    },
    resumen: {
      total_bd_productos: 7571,
      total_zk_total_zk: 18013,
      total_zk_sistemas: 8863,
      coincidentes_sin_cambios: 382,
      coincidentes_con_cambios: 7189,
      solo_en_bd_productos: 0,
      solo_en_zk: 10442,
      duplicados_bd: 0,
      duplicados_zk: 0,
      conflictos_normalizacion: 0,
      datos_zk_incompletos: 0,
      errores_de_fuente: 0,
      celdas_con_cambio: 14167,
      celdas_seleccionables: 14167,
      bloqueantes: 0,
      advertencias: 205,
      cambios_por_campo: { sku: 0, descripcion: 12, codigo_familia: 6387, orden: 3446 },
    },
    duracion_ms: 9756,
    solo_lectura: true,
    ...overrides,
  }
}

const PRODUCTO_CON_CAMBIO: ProductoComparado = {
  clave: 'L100 RD',
  modelo: 'L100 RD',
  modelo_original: 'L100 RD',
  sku: '20441',
  descripcion: 'PISTOLA DE GRAVEDAD 110CC 0.8MM HVLP',
  clasificacion: 'COINCIDENTE_CON_CAMBIOS',
  excel_row: 1796,
  fila_total_zk: 5000,
  fila_sistemas: 200,
  campos: [
    {
      campo: 'descripcion',
      encabezado: 'Descripción Corta',
      valor_antes: 'PISTOLA DE GRAVEDAD 110CC 0.8MM HVLP',
      valor_despues: 'PISTOLA DE GRAVEDAD 160CC 0.8MM HVLP',
      tipo_cambio: 'MODIFICADO',
      hoja_zk: 'TOTAL_ZK',
      encabezado_zk: 'NOMBRE',
      fila_zk: 5000,
      bloqueante: false,
      advertencia: null,
      seleccionable: true,
    },
    {
      campo: 'sku',
      encabezado: 'Sku',
      valor_antes: '20441',
      valor_despues: '20441',
      tipo_cambio: 'SIN_CAMBIO',
      hoja_zk: 'TOTAL_ZK',
      encabezado_zk: 'SKU',
      fila_zk: 5000,
      bloqueante: false,
      advertencia: null,
      seleccionable: false,
    },
  ],
  errores: [],
  advertencias: [],
  cambios_seleccionables: 1,
}

const PRODUCTO_INCOMPLETO: ProductoComparado = {
  clave: 'ADJZ2050IDM',
  modelo: 'ADJZ2050iDM',
  modelo_original: 'ADJZ2050iDM',
  sku: '30000',
  descripcion: 'GENERADOR',
  clasificacion: 'DATOS_ZK_INCOMPLETOS',
  excel_row: 3742,
  fila_total_zk: 13824,
  fila_sistemas: null,
  campos: [
    {
      campo: 'codigo_familia',
      encabezado: 'CODIGO FAMILIA',
      valor_antes: '582',
      valor_despues: null,
      tipo_cambio: 'SIN_CAMBIO',
      hoja_zk: 'SISTEMAS',
      encabezado_zk: 'Cod_Familia',
      fila_zk: null,
      bloqueante: false,
      advertencia:
        'El código no existe en la hoja SISTEMAS de ZK; se conserva el valor actual y no se propone ningún cambio.',
      seleccionable: false,
    },
  ],
  errores: [],
  advertencias: ['El código no está en ZK!SISTEMAS'],
  cambios_seleccionables: 0,
}

function makePage(items: ProductoComparado[], overrides: Partial<ProductosPage> = {}): ProductosPage {
  return { analisis_id: 'analisis-1', total: items.length, offset: 0, limit: 100, items, ...overrides }
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ActualizarDataPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function analizar(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Analizar cambios' }))
  return screen.findByRole('heading', { name: 'Resumen' })
}

describe('ActualizarDataPage', () => {
  beforeEach(() => {
    vi.mocked(api.obtenerCampos).mockResolvedValue(CAMPOS)
    vi.mocked(api.analizar).mockResolvedValue(makeAnalisis())
    vi.mocked(api.obtenerProductos).mockResolvedValue(makePage([PRODUCTO_CON_CAMBIO]))
    vi.mocked(api.obtenerSoloEnZk).mockResolvedValue({
      analisis_id: 'analisis-1', total: 1, offset: 0, limit: 100,
      items: [{ clave: 'SOLOZK', sku: '9', descripcion: 'PIEZA SOLO EN ZK' }],
    })
    vi.mocked(api.obtenerSeleccionables).mockResolvedValue([
      { clave: 'L100 RD', campos: ['descripcion'] },
    ])
    vi.mocked(api.obtenerModos).mockResolvedValue([
      { modo: 'SOLO_CAMBIOS_SUSTANTIVOS', productos: 0, celdas: 0, campos: [], advertencia: null },
      { modo: 'SOLO_NORMALIZACIONES', productos: 0, celdas: 0, campos: [], advertencia: null },
      { modo: 'CAMBIOS_Y_NORMALIZACIONES', productos: 0, celdas: 0, campos: [], advertencia: null },
    ])
    vi.mocked(api.obtenerCandidatas).mockResolvedValue({
      analisis_id: 'a1', modo: 'SOLO_CAMBIOS_SUSTANTIVOS', total: 0, offset: 0, limit: 100, items: [],
    })
  })

  it('advierte que analizar no modifica archivos, antes de analizar', () => {
    renderPage()
    expect(screen.getByText(/Analizar no modifica ningún archivo/)).toBeInTheDocument()
  })

  it('no analiza ni consulta productos hasta pulsar el botón', () => {
    renderPage()
    expect(api.analizar).not.toHaveBeenCalled()
    expect(api.obtenerProductos).not.toHaveBeenCalled()
  })

  /** El separador de miles depende del ICU disponible en el entorno; se
   * compara sobre el texto normalizado en vez de fijar un formato concreto. */
  function conCifra(valor: number) {
    return (_: string, el: Element | null) =>
      el?.textContent?.replace(/[^\d]/g, '') === String(valor)
  }

  it('muestra el resumen con las cifras del análisis', async () => {
    renderPage()
    await analizar(userEvent.setup())
    expect(screen.getAllByText(conCifra(7571)).length).toBeGreaterThan(0)
    expect(screen.getAllByText(conCifra(18013)).length).toBeGreaterThan(0)
    expect(screen.getAllByText(conCifra(14167)).length).toBeGreaterThan(0)
    expect(screen.getByText('Códigos en SISTEMAS')).toBeInTheDocument()
  })

  it('muestra las huellas y rutas redactadas de ambas fuentes', async () => {
    renderPage()
    await analizar(userEvent.setup())
    // La ruta del XLSM aparece dos veces a propósito: en la ficha de fuentes y
    // como "Archivo destino" de la auditoría final.
    expect(screen.getAllByText('Información de datos técnicos.xlsm')).toHaveLength(2)
    expect(screen.getByText('ZK_ORDENAMIENTO.xlsx')).toBeInTheDocument()
    expect(screen.getByText('8EF09F3F00730AD0…')).toBeInTheDocument()
    // nunca se expone una ruta absoluta
    expect(screen.queryByText(/C:\\Users/)).not.toBeInTheDocument()
  })

  it('muestra la comparación antes/después con el origen en ZK', async () => {
    renderPage()
    await analizar(userEvent.setup())
    const fila = (await screen.findAllByTestId('fila-cambio'))[0]
    // El valor anterior aparece en la columna "Descripción" y en "Antes".
    expect(within(fila).getAllByText('PISTOLA DE GRAVEDAD 110CC 0.8MM HVLP').length).toBeGreaterThan(0)
    expect(within(fila).getByText('PISTOLA DE GRAVEDAD 160CC 0.8MM HVLP')).toBeInTheDocument()
    expect(within(fila).getByText('TOTAL_ZK:5000')).toBeInTheDocument()
    expect(within(fila).getByText('1796')).toBeInTheDocument()
  })

  it('oculta los campos sin cambio en la comparación', async () => {
    renderPage()
    await analizar(userEvent.setup())
    await screen.findAllByTestId('fila-cambio')
    expect(screen.queryByText('Sku')).not.toBeInTheDocument()
  })

  it('permite seleccionar una celda y refleja el conteo', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    const casilla = await screen.findByLabelText('Seleccionar Descripción Corta de L100 RD')
    expect(casilla).not.toBeChecked()
    await user.click(casilla)
    expect(casilla).toBeChecked()
    expect(
      screen.getByRole('button', { name: 'Generar auditoría previa (1 celdas)' }),
    ).toBeEnabled()
  })

  it('no ofrece casilla para un campo no seleccionable', async () => {
    vi.mocked(api.obtenerProductos).mockResolvedValue(makePage([PRODUCTO_INCOMPLETO]))
    renderPage()
    await analizar(userEvent.setup())
    await screen.findAllByTestId('fila-cambio')
    expect(screen.queryByLabelText(/Seleccionar CODIGO FAMILIA/)).not.toBeInTheDocument()
  })

  it('muestra la advertencia de un producto con datos de ZK incompletos', async () => {
    vi.mocked(api.obtenerProductos).mockResolvedValue(makePage([PRODUCTO_INCOMPLETO]))
    renderPage()
    await analizar(userEvent.setup())
    expect(
      await screen.findAllByText(/se conserva el valor actual/),
    ).not.toHaveLength(0)
  })

  it('rotula "(sin dato en ZK)" cuando el valor propuesto es nulo', async () => {
    vi.mocked(api.obtenerProductos).mockResolvedValue(makePage([PRODUCTO_INCOMPLETO]))
    renderPage()
    await analizar(userEvent.setup())
    expect(await screen.findAllByText('(sin dato en ZK)')).not.toHaveLength(0)
  })

  it('rotula "(espacio)" cuando el valor propuesto es un espacio literal', async () => {
    const conEspacio: ProductoComparado = {
      ...PRODUCTO_CON_CAMBIO,
      campos: [
        {
          ...PRODUCTO_CON_CAMBIO.campos[0],
          campo: 'orden',
          encabezado: 'ORDEN',
          valor_antes: '99',
          valor_despues: ' ',
        },
      ],
    }
    vi.mocked(api.obtenerProductos).mockResolvedValue(makePage([conEspacio]))
    renderPage()
    await analizar(userEvent.setup())
    expect(await screen.findAllByText('(espacio)')).not.toHaveLength(0)
  })

  it('"Seleccionar todos los válidos" pide la lista al backend', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.click(screen.getByRole('button', { name: 'Seleccionar todos los válidos' }))
    expect(api.obtenerSeleccionables).toHaveBeenCalledWith('analisis-1', { seccion: 'cambios', buscar: undefined, campo: undefined })
    expect(
      await screen.findByRole('button', { name: 'Generar auditoría previa (1 celdas)' }),
    ).toBeEnabled()
  })

  it('"Deseleccionar todo" vacía la selección', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.click(await screen.findByLabelText('Seleccionar Descripción Corta de L100 RD'))
    await user.click(screen.getByRole('button', { name: 'Deseleccionar todo' }))
    expect(screen.getByRole('button', { name: /Generar auditoría previa/ })).toBeDisabled()
  })

  it('el botón de auditoría está deshabilitado sin selección', async () => {
    renderPage()
    await analizar(userEvent.setup())
    expect(screen.getByRole('button', { name: 'Generar auditoría previa (0 celdas)' })).toBeDisabled()
  })

  it('cambiar de sección vuelve a consultar con esa sección', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.click(screen.getByRole('button', { name: 'Solo en BD_PRODUCTOS' }))
    expect(api.obtenerProductos).toHaveBeenLastCalledWith(
      'analisis-1',
      expect.objectContaining({ seccion: 'solo-bd', offset: 0 }),
    )
  })

  it('el chip activo es removible: un segundo click lo quita y deja de filtrar', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    const chip = screen.getByRole('button', { name: /Cambios propuestos/ })
    expect(chip).toHaveAttribute('aria-pressed', 'true')
    await user.click(chip)
    expect(chip).toHaveAttribute('aria-pressed', 'false')
    expect(api.obtenerProductos).toHaveBeenLastCalledWith(
      'analisis-1',
      expect.objectContaining({ seccion: undefined }),
    )
  })

  it('«Solo en ZK» consulta el endpoint de solo lectura, no /productos', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.click(screen.getByRole('button', { name: 'Solo en ZK' }))
    expect(await screen.findByText('SOLOZK')).toBeInTheDocument()
    expect(screen.getByText(/SKU 9/)).toBeInTheDocument()
    expect(api.obtenerSoloEnZk).toHaveBeenCalledWith('analisis-1', expect.objectContaining({ offset: 0 }))
    expect(screen.getByRole('link', { name: 'Crear desde ZK' })).toHaveAttribute(
      'href',
      expect.stringContaining('modelo=SOLOZK'),
    )
  })

  it('filtrar por campo se envía al backend', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.selectOptions(screen.getByLabelText('Filtrar por campo con cambio'), 'orden')
    expect(api.obtenerProductos).toHaveBeenLastCalledWith(
      'analisis-1',
      expect.objectContaining({ campo: 'orden' }),
    )
  })

  it('buscar se envía al backend', async () => {
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.type(screen.getByLabelText('Buscar Modelo, SKU o descripción'), 'L100')
    expect(api.obtenerProductos).toHaveBeenLastCalledWith(
      'analisis-1',
      expect.objectContaining({ buscar: 'L100' }),
    )
  })

  it('ofrece un enlace de exportación con la sección activa', async () => {
    renderPage()
    await analizar(userEvent.setup())
    const enlace = screen.getByRole('link', { name: 'Exportar auditoría (CSV)' })
    expect(enlace).toHaveAttribute('href', expect.stringContaining('/exportar'))
    expect(enlace).toHaveAttribute('href', expect.stringContaining('seccion=cambios'))
  })

  it('genera el preview con la selección exacta y muestra la auditoría', async () => {
    vi.mocked(api.crearPreview).mockResolvedValue({
      expiresAt: '2026-08-07T10:30:00',
      data: {
        preview_id: 'prev-1',
        analisis_id: 'analisis-1',
        productos_seleccionados: 1,
        celdas_seleccionadas: 1,
        campos_involucrados: ['descripcion'],
        auditoria: {
          modo: 'EDIT',
          resumen: {
            total_recibidos: 1, nuevos: 0, existentes: 1, modificados: 1, sin_cambios: 0,
            conflictivos: 0, duplicados: 0, invalidos: 0, bloqueantes: 0, advertencias: 0,
            celdas_modificadas: 1, celdas_borradas: 0, celdas_nuevas: 0, puede_guardarse: true,
          },
          detalle: [],
          manifest: {} as never,
        } as never,
      },
    })
    renderPage()
    const user = userEvent.setup()
    await analizar(user)
    await user.click(await screen.findByLabelText('Seleccionar Descripción Corta de L100 RD'))
    await user.click(screen.getByRole('button', { name: 'Generar auditoría previa (1 celdas)' }))

    expect(api.crearPreview).toHaveBeenCalledWith('analisis-1', 'qa', [
      { clave: 'L100 RD', campos: ['descripcion'] },
    ])
    expect(await screen.findByRole('heading', { name: /Auditoría previa/ })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Dry-run (prueba de guardado)' })).toBeInTheDocument()
  })

  it('muestra el error del backend si el análisis falla', async () => {
    vi.mocked(api.analizar).mockRejectedValue(new Error('boom'))
    renderPage()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Analizar cambios' }))
    expect(await screen.findByRole('button', { name: 'Reintentar' })).toBeInTheDocument()
  })

  it('la vista de tarjetas para móvil se renderiza en paralelo a la tabla', async () => {
    renderPage()
    await analizar(userEvent.setup())
    // Ambas existen en el DOM; CSS (`md:hidden` / `hidden md:block`) decide cuál
    // se ve. Así no hace falta un listener de tamaño en JS.
    expect(await screen.findByTestId('comparacion-tarjetas')).toBeInTheDocument()
  })
})
