import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ExportPanel } from './ExportPanel'
import * as exportsApi from '../../api/exports'
import { ApiClientError } from '../../api/client'

vi.mock('../../api/exports')

function pintar(props: Partial<React.ComponentProps<typeof ExportPanel>> = {}) {
  return render(
    <ExportPanel
      seleccionados={[]}
      totalEncontrado={10}
      filtros={{ marca: 'TILER' }}
      workspaceId="ws-1"
      {...props}
    />,
  )
}

function resultadoFalso(filas = 3) {
  return {
    blob: new Blob(['x']),
    fileName: 'GTG_BIDATA_EDICION_20260825_120000.xlsx',
    exportId: 'abc123',
    totalRows: filas,
  }
}

describe('ExportPanel', () => {
  beforeEach(() => {
    vi.mocked(exportsApi.exportarProductos).mockReset()
    vi.mocked(exportsApi.descargar).mockReset()
  })

  it('sin selección, "Exportar seleccionados" está deshabilitado', () => {
    pintar({ seleccionados: [] })
    expect(screen.getByRole('button', { name: /Exportar seleccionados/ })).toBeDisabled()
  })

  it('con selección se habilita y muestra cuántos', () => {
    pintar({ seleccionados: ['M-1', 'M-2'] })
    const boton = screen.getByRole('button', { name: /Exportar seleccionados \(2\)/ })
    expect(boton).toBeEnabled()
  })

  it('"todos los encontrados" usa el total del filtro, no la página visible', async () => {
    vi.mocked(exportsApi.exportarProductos).mockResolvedValue(resultadoFalso(340))
    pintar({ totalEncontrado: 340 })

    const boton = screen.getByRole('button', { name: /Exportar todos los encontrados \(340\)/ })
    await userEvent.click(boton)

    await waitFor(() =>
      expect(exportsApi.exportarProductos).toHaveBeenCalledWith(
        expect.objectContaining({
          selection_mode: 'TODOS_LOS_ENCONTRADOS',
          filtros: { marca: 'TILER' },
          identificadores: undefined,
        }),
      ),
    )
  })

  it('pasar del límite bloquea y explica, en vez de exportar un recorte', () => {
    pintar({ totalEncontrado: 10001 })
    expect(screen.getByRole('button', { name: /Exportar todos los encontrados/ })).toBeDisabled()
    // El 10001 aparece en el botón y en el aviso; se comprueba el del aviso.
    expect(screen.getByText(/No se exporta un subconjunto recortado/).closest('p'))
      .toHaveTextContent('10.001')
  })

  it('una selección de más del límite también se bloquea', () => {
    pintar({ seleccionados: Array.from({ length: 10001 }, (_, i) => `M-${i}`) })
    expect(screen.getByRole('button', { name: /Exportar seleccionados/ })).toBeDisabled()
  })

  it('envía los Modelos como referencias, nunca filas completas', async () => {
    vi.mocked(exportsApi.exportarProductos).mockResolvedValue(resultadoFalso(2))
    pintar({ seleccionados: ['M-1', 'M-2'] })

    await userEvent.click(screen.getByRole('button', { name: /Exportar seleccionados/ }))

    await waitFor(() =>
      expect(exportsApi.exportarProductos).toHaveBeenCalledWith({
        selection_mode: 'SELECCIONADOS',
        identificadores: ['M-1', 'M-2'],
        filtros: undefined,
        workspace_id: 'ws-1',
      }),
    )
  })

  it('descarga el archivo y confirma cuántos productos salieron', async () => {
    vi.mocked(exportsApi.exportarProductos).mockResolvedValue(resultadoFalso(7))
    pintar({ seleccionados: ['M-1'] })

    await userEvent.click(screen.getByRole('button', { name: /Exportar seleccionados/ }))

    await waitFor(() => expect(exportsApi.descargar).toHaveBeenCalledTimes(1))
    expect(await screen.findByRole('status')).toHaveTextContent(/7 producto\(s\)/)
  })

  it('un doble clic no genera dos exportaciones', async () => {
    let resolver: (v: exportsApi.ExportResult) => void = () => {}
    vi.mocked(exportsApi.exportarProductos).mockReturnValue(
      new Promise((r) => {
        resolver = r
      }),
    )
    pintar({ seleccionados: ['M-1'] })

    const boton = screen.getByRole('button', { name: /Exportar seleccionados/ })
    await userEvent.click(boton)
    await waitFor(() => expect(boton).toBeDisabled())

    resolver(resultadoFalso(1))
    await waitFor(() => expect(exportsApi.descargar).toHaveBeenCalledTimes(1))
    expect(exportsApi.exportarProductos).toHaveBeenCalledTimes(1)
  })

  it('si el servidor rechaza, se muestra su motivo y no se descarga nada', async () => {
    vi.mocked(exportsApi.exportarProductos).mockRejectedValue(
      new ApiClientError(400, 'DEMASIADOS_ELEMENTOS', 'El filtro actual encuentra 7622 productos'),
    )
    pintar({ seleccionados: ['M-1'] })

    await userEvent.click(screen.getByRole('button', { name: /Exportar seleccionados/ }))

    expect(await screen.findByText(/7622 productos/)).toBeInTheDocument()
    expect(exportsApi.descargar).not.toHaveBeenCalled()
  })

  it('avisa de que CI:CL son referencia y de que el archivo no cambia nada por sí solo', () => {
    pintar()
    expect(screen.getByText(/sus cambios se ignoran al reimportar/)).toBeInTheDocument()
    expect(screen.getByText(/Editarlo no cambia\s+nada por sí solo/)).toBeInTheDocument()
  })
})
