import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ImportPanel } from './ImportPanel'
import * as importsApi from '../../api/imports'
import type { CeldaComparada, FilaComparada, ImportAnalysis } from '../../types/api'

vi.mock('../../api/imports')

function celda(parcial: Partial<CeldaComparada> = {}): CeldaComparada {
  return {
    columna: 'descripcion',
    encabezado: 'Descripción Corta',
    exportado_original: 'ORIGINAL',
    productivo_actual: 'ORIGINAL',
    importado: 'LO QUE ESCRIBIO EL USUARIO',
    propuesto_final: 'LO QUE ESCRIBIO EL USUARIO',
    clasificacion: 'USER_CHANGED_SOURCE_UNCHANGED',
    decision: 'ACEPTAR_IMPORTADO',
    origen: 'IMPORTADO',
    requiere_decision: false,
    bloqueante: false,
    calculada: false,
    valor_confiable: null,
    ...parcial,
  }
}

function fila(parcial: Partial<FilaComparada> = {}): FilaComparada {
  return {
    posicion: 2,
    indice: 1,
    modelo: 'MOD-1',
    sku: 'SKU-1',
    modelo_exportado: 'MOD-1',
    sku_exportado: 'SKU-1',
    excel_row: 100,
    excel_row_exportada: 100,
    clasificacion: 'EXISTENTE',
    celdas: [celda()],
    celdas_sin_cambio: 85,
    errores: [],
    advertencias: [],
    bloqueante: false,
    requiere_resolucion: null,
    fila_propuesta: { modelo: 'MOD-1', sku: 'SKU-1', descripcion: 'ORIGINAL', marca: 'TILER' },
    ...parcial,
  }
}

function analisis(parcial: Partial<ImportAnalysis> = {}): ImportAnalysis {
  return {
    manifiesto: {
      contexto: 'EXPORTACION_VERIFICADA',
      estado_firma: 'VALIDA',
      export_id: 'abc',
      export_encontrado: true,
      export_estado: 'CREATED',
      exportado_por: 'JOLARTE',
      exportado_en: '2026-08-26T10:00:00+00:00',
      total_rows_declarado: 1,
      rules_version: '2026-08-25',
      schema_version: '1',
      metadata_discrepante: false,
      detalles_discrepancia: [],
      encabezados_coinciden: true,
      fuente_obsoleta: false,
      zk_cambiado: false,
      operaciones_desde_la_exportacion: [],
      procedencia_reconstruida: true,
    },
    resumen: {
      filas_leidas: 1,
      filas_vacias: 0,
      productos_existentes: 1,
      productos_nuevos: 0,
      filas_bloqueantes: 0,
      celdas_comparadas: 86,
      celdas_sin_cambio: 85,
      celdas_a_aplicar: 1,
      celdas_borrado_propuesto: 0,
      celdas_conflicto: 0,
      celdas_pendientes: 0,
      celdas_calculadas_ignoradas: 0,
      encabezados_desconocidos: [],
      encabezados_faltantes: [],
      puede_continuar: true,
    },
    filas: [fila()],
    advertencias: [],
    ...parcial,
  }
}

function responder(resultado: ImportAnalysis) {
  vi.mocked(importsApi.analizarImportacion).mockReturnValue({
    promesa: Promise.resolve(resultado),
    cancelar: vi.fn(),
  })
}

async function subirArchivo(usuario: ReturnType<typeof userEvent.setup>) {
  const archivo = new File(['x'], 'GTG_BIDATA_EDICION.xlsx', {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  })
  await usuario.upload(screen.getByLabelText('Archivo .xlsx editado'), archivo)
}

describe('ImportPanel', () => {
  beforeEach(() => {
    vi.mocked(importsApi.analizarImportacion).mockReset()
  })

  it('sube el archivo y muestra el resumen', async () => {
    const usuario = userEvent.setup()
    responder(analisis())
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByText('Archivo verificado')).toBeInTheDocument()
    expect(screen.getByText(/Exportado por JOLARTE/)).toBeInTheDocument()
    expect(importsApi.analizarImportacion).toHaveBeenCalledOnce()
  })

  it('muestra los tres valores A, B y C de cada celda', async () => {
    const usuario = userEvent.setup()
    responder(analisis())
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByText('A · exportado')).toBeInTheDocument()
    expect(screen.getByText('B · en el sistema')).toBeInTheDocument()
    expect(screen.getByText('C · en tu archivo')).toBeInTheDocument()
    // Dos veces: como valor C y como valor que quedará.
    expect(screen.getAllByText('LO QUE ESCRIBIO EL USUARIO')).toHaveLength(2)
    // La clasificación y la decisión se muestran, no se deducen aquí.
    expect(screen.getByText('Lo cambiaste tú')).toBeInTheDocument()
    expect(screen.getByText('Se aplica lo del archivo')).toBeInTheDocument()
  })

  it('un conflicto sin decidir impide llevar el lote a la auditoría', async () => {
    const usuario = userEvent.setup()
    const conflicto = celda({
      clasificacion: 'USER_CHANGED_SOURCE_CHANGED_DIFFERENT',
      decision: 'PENDIENTE',
      origen: 'SIN_RESOLVER',
      propuesto_final: null,
      productivo_actual: 'LO QUE CAMBIO EL SISTEMA',
      bloqueante: true,
      requiere_decision: true,
    })
    responder(analisis({ filas: [fila({ celdas: [conflicto], bloqueante: true })] }))
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByRole('button', { name: /Llevar a la auditoría previa/ })).toBeDisabled()
    expect(screen.getByText(/Quedan 1 conflicto\(s\) sin decidir/)).toBeInTheDocument()
  })

  it('al decidir el conflicto se desbloquea y se entrega el valor elegido', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    const conflicto = celda({
      clasificacion: 'USER_CHANGED_SOURCE_CHANGED_DIFFERENT',
      decision: 'PENDIENTE',
      origen: 'SIN_RESOLVER',
      propuesto_final: null,
      productivo_actual: 'LO QUE CAMBIO EL SISTEMA',
      bloqueante: true,
      requiere_decision: true,
    })
    responder(analisis({ filas: [fila({ celdas: [conflicto], bloqueante: true })] }))
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    await usuario.click(await screen.findByRole('button', { name: 'Usar el del archivo' }))
    const aplicar = screen.getByRole('button', { name: /Llevar a la auditoría previa/ })
    expect(aplicar).toBeEnabled()
    await usuario.click(aplicar)

    expect(alResolver).toHaveBeenCalledWith([
      expect.objectContaining({ descripcion: 'LO QUE ESCRIBIO EL USUARIO', modelo: 'MOD-1' }),
    ])
  })

  it('conservar el productivo y restaurar el exportado producen valores distintos', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    responder(
      analisis({
        filas: [
          fila({
            celdas: [celda({ exportado_original: 'EXPORTADO', productivo_actual: 'PRODUCTIVO' })],
          }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    await usuario.click(await screen.findByRole('button', { name: 'Conservar el del sistema' }))
    await usuario.click(screen.getByRole('button', { name: /Llevar a la auditoría previa/ }))
    expect(alResolver).toHaveBeenLastCalledWith([expect.objectContaining({ descripcion: 'PRODUCTIVO' })])

    await usuario.click(screen.getByRole('button', { name: 'Volver al exportado' }))
    await usuario.click(screen.getByRole('button', { name: /Llevar a la auditoría previa/ }))
    expect(alResolver).toHaveBeenLastCalledWith([expect.objectContaining({ descripcion: 'EXPORTADO' })])
  })

  it('un borrado se confirma explícitamente y viaja como vacío', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    responder(
      analisis({
        filas: [
          fila({
            celdas: [
              celda({
                importado: null,
                propuesto_final: null,
                clasificacion: 'USER_CLEARED_SOURCE_UNCHANGED',
                decision: 'CONFIRMAR_BORRADO',
              }),
            ],
          }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    expect(await screen.findByText('Lo vaciaste (borrado)')).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: 'Confirmar el borrado' }))
    await usuario.click(screen.getByRole('button', { name: /Llevar a la auditoría previa/ }))
    expect(alResolver).toHaveBeenCalledWith([expect.objectContaining({ descripcion: null })])
  })

  it('permite escribir una corrección a mano', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    responder(analisis())
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    await usuario.click(await screen.findByRole('button', { name: 'Escribir otro valor' }))
    const campo = screen.getByLabelText('Corregir Descripción Corta')
    await usuario.clear(campo)
    await usuario.type(campo, 'TEXTO CORREGIDO')
    await usuario.click(screen.getByRole('button', { name: 'Guardar corrección' }))
    await usuario.click(screen.getByRole('button', { name: /Llevar a la auditoría previa/ }))

    expect(alResolver).toHaveBeenCalledWith([expect.objectContaining({ descripcion: 'TEXTO CORREGIDO' })])
  })

  it('deshace la última decisión', async () => {
    const usuario = userEvent.setup()
    responder(analisis())
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByRole('button', { name: 'Deshacer (0)' })).toBeDisabled()
    await usuario.click(screen.getByRole('button', { name: 'Conservar el del sistema' }))
    expect(screen.getByText('Se conserva lo del sistema')).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: 'Deshacer (1)' }))
    expect(screen.getByText('Se aplica lo del archivo')).toBeInTheDocument()
  })

  it('el filtro de conflictos deja fuera lo que no lo es', async () => {
    const usuario = userEvent.setup()
    responder(
      analisis({
        filas: [
          fila({ posicion: 2, celdas: [celda()] }),
          fila({
            posicion: 3,
            modelo: 'MOD-2',
            celdas: [celda({ columna: 'marca', encabezado: 'Marca', bloqueante: true, decision: 'PENDIENTE' })],
            bloqueante: true,
          }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByText(/MOD-1/)).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: 'Conflictos' }))
    expect(screen.queryByText(/MOD-1 \//)).not.toBeInTheDocument()
    expect(screen.getByText(/MOD-2 \//)).toBeInTheDocument()
  })

  it('una columna calculada muestra el importado y el confiable, y no viaja en la fila', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    responder(
      analisis({
        filas: [
          fila({
            celdas: [
              celda({
                columna: 'avance',
                encabezado: 'AVANCE',
                calculada: true,
                importado: 'COMPLETO',
                valor_confiable: 'INCOMPLETO',
                propuesto_final: 'INCOMPLETO',
                exportado_original: null,
                productivo_actual: 'INCOMPLETO',
                clasificacion: 'CALCULADAS_IGNORADAS',
                decision: 'CONSERVAR_PRODUCTIVO',
                origen: 'PRODUCTIVO',
              }),
            ],
          }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    expect(await screen.findByText('Traía el archivo')).toBeInTheDocument()
    expect(screen.getByText('Valor confiable')).toBeInTheDocument()
    expect(screen.getByText(/Lo que traiga el archivo se ignora siempre/)).toBeInTheDocument()

    await usuario.click(screen.getByRole('button', { name: /Llevar a la auditoría previa/ }))
    expect(alResolver).toHaveBeenCalledWith([expect.not.objectContaining({ avance: expect.anything() })])
  })

  it('una identidad cambiada exige resolverla y permite dejar la fila fuera', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    responder(
      analisis({
        filas: [
          fila({
            modelo: 'MOD-CAMBIADO',
            clasificacion: 'IDENTITY_CHANGED',
            bloqueante: true,
            requiere_resolucion: 'IDENTIDAD',
            errores: ['La identidad de un producto no se reasigna sola.'],
            celdas: [],
          }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    expect(await screen.findByRole('button', { name: /Llevar a la auditoría previa/ })).toBeDisabled()
    expect(screen.getByText(/identidad sin resolver/)).toBeInTheDocument()

    await usuario.click(screen.getByRole('button', { name: 'Dejar esta fila fuera' }))
    await usuario.click(screen.getByRole('button', { name: /Llevar a la auditoría previa/ }))
    expect(alResolver).toHaveBeenCalledWith([])
  })

  it('un cambio de hash global se informa y NO bloquea', async () => {
    const usuario = userEvent.setup()
    const base = analisis()
    responder({
      ...base,
      manifiesto: {
        ...base.manifiesto,
        fuente_obsoleta: true,
        operaciones_desde_la_exportacion: [
          {
            operation_id: 'op-1',
            usuario: 'otra-persona',
            modo: 'EDIT',
            fin: '2026-08-26T11:00:00',
            celdas_modificadas: 2,
            celdas_borradas: 0,
          },
        ],
      },
    })
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByText(/El libro cambió desde que se exportó/)).toBeInTheDocument()
    expect(screen.getByText(/No bloquea nada/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Llevar a la auditoría previa/ })).toBeEnabled()
  })

  it('navega entre las celdas del filtro con anterior y siguiente', async () => {
    const usuario = userEvent.setup()
    responder(
      analisis({
        filas: [
          fila({ posicion: 2, celdas: [celda(), celda({ columna: 'marca', encabezado: 'Marca' })] }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    expect(await screen.findByText('1 de 2')).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: /Siguiente/ }))
    expect(screen.getByText('2 de 2')).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: /Anterior/ }))
    expect(screen.getByText('1 de 2')).toBeInTheDocument()
  })

  it('muestra el error del servidor sin inventarse nada', async () => {
    const usuario = userEvent.setup()
    const { ApiClientError } = await import('../../api/client')
    // El rechazo se crea DENTRO de la llamada: un `Promise.reject` construido
    // al preparar el mock queda sin manejar hasta que el componente lo espera.
    vi.mocked(importsApi.analizarImportacion).mockImplementation(() => ({
      promesa: Promise.reject(
        new ApiClientError(400, 'ARCHIVO_CON_MACROS', 'El archivo contiene macros. Guardalo como .xlsx.'),
      ),
      cancelar: vi.fn(),
    }))
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    await waitFor(() => expect(screen.getByText(/contiene macros/)).toBeInTheDocument())
  })

  it('una fila que solo se arregla en el archivo bloquea, no se cae en silencio', async () => {
    const usuario = userEvent.setup()
    const alResolver = vi.fn()
    responder(
      analisis({
        filas: [
          fila({
            posicion: 2,
            clasificacion: 'DUPLICADO_EN_CARGA',
            bloqueante: true,
            errores: ['Esta combinación Modelo+SKU ya apareció antes en el mismo archivo (fila 2).'],
            celdas: [],
            fila_propuesta: {},
          }),
        ],
      }),
    )
    render(<ImportPanel onFilasResueltas={alResolver} />)
    await subirArchivo(usuario)

    expect(await screen.findByRole('button', { name: /Llevar a la auditoría previa/ })).toBeDisabled()
    expect(screen.getByText(/corregir en el archivo y volver a subirlo/)).toBeInTheDocument()
    expect(alResolver).not.toHaveBeenCalled()
  })

  it('las celdas sin cambio se cuentan y no se listan', async () => {
    const usuario = userEvent.setup()
    responder(analisis())
    render(<ImportPanel onFilasResueltas={vi.fn()} />)
    await subirArchivo(usuario)

    const tarjeta = (await screen.findByText(/MOD-1 \//)).closest('article')!
    expect(within(tarjeta).getByText(/85 celda\(s\) sin cambio/)).toBeInTheDocument()
    expect(within(tarjeta).queryByText('Sin cambio')).not.toBeInTheDocument()
  })
})
