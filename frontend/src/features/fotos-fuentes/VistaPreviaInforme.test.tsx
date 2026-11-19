import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { VistaPreviaInforme } from './VistaPreviaInforme'
import { claveTextos } from './informeTextos'
import { vistaFalsa } from './vistaPreviaFalsa'

vi.mock('../../api/fotosFuentes', async (original) => ({
  ...(await original<typeof import('../../api/fotosFuentes')>()),
  vistaPreviaInforme: vi.fn(),
  descargarInformeMarketing: vi.fn(),
}))

function abrir(areas: api.AreaInforme[] = [], onCerrar = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <VistaPreviaInforme prefijo="P2026" numero={1} areas={areas} titulo="Informe completo" onCerrar={onCerrar} />
    </QueryClientProvider>,
  )
  return onCerrar
}

const ultimaLlamada = () => vi.mocked(api.vistaPreviaInforme).mock.calls.at(-1)!

describe('VistaPreviaInforme', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(api.vistaPreviaInforme).mockImplementation(async (_p, _n, areas, textos) => vistaFalsa(areas, {
      titulo: textos.titulo, subtitulo: textos.subtitulo, ...(textos.modelos?.['MOD-A'] ?? {}),
    }))
    vi.mocked(api.descargarInformeMarketing).mockResolvedValue(undefined)
  })

  it('muestra cada hoja como saldrá en el PDF, sin descargar nada todavía', async () => {
    abrir()
    const hoja1 = await screen.findByRole('img', { name: 'Hoja 1 de 2: MOD-A' })
    expect(within(hoja1).getByText('PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING')).toBeInTheDocument()
    expect(within(hoja1).getByText('Nota: Caja golpeada - (CCA)')).toBeInTheDocument()
    expect(within(hoja1).getByText('INFORME PARCIAL')).toBeInTheDocument()
    expect(hoja1.querySelector('image')?.getAttribute('href')).toContain('/ALLI/0/miniatura?prefijo=P2026&numero=1&v=111&grande=true')
    expect(screen.getByText(/el PDF sale marcado como INFORME PARCIAL/)).toBeInTheDocument()
    expect(api.vistaPreviaInforme).toHaveBeenCalledWith('P2026', 1, [], {}, expect.anything(), false)
    expect(api.descargarInformeMarketing).not.toHaveBeenCalled()
  })

  it('editar título, encabezado, etiqueta y notas actualiza la hoja y el PDF se descarga con esos cambios', async () => {
    const user = userEvent.setup()
    abrir(['CCA', 'BIDATA'])
    await screen.findByRole('img', { name: 'Hoja 1 de 2: MOD-A' })

    const titulo = screen.getByRole('textbox', { name: /^Título/ })
    await user.clear(titulo)
    await user.type(titulo, 'Informe de calidad marzo')
    const encabezado = screen.getAllByRole('textbox', { name: /^Encabezado/ })[0]
    await user.clear(encabezado)
    await user.type(encabezado, 'Taladro MOD-A')
    await user.clear(screen.getAllByRole('textbox', { name: /^Etiqueta/ })[0])
    const notas = screen.getAllByRole('textbox', { name: /^Notas/ })[0]
    await user.clear(notas)
    await user.type(notas, 'Nota: caja cambiada{Enter}Revisado por QA')

    const hoja1 = screen.getByRole('img', { name: 'Hoja 1 de 2: MOD-A' })
    await waitFor(() => expect(within(hoja1).getByText('Informe de calidad marzo')).toBeInTheDocument(), { timeout: 3000 })
    expect(within(hoja1).getByText('Taladro MOD-A')).toBeInTheDocument()
    expect(within(hoja1).queryByText('PRODUCTO NUEVO')).not.toBeInTheDocument()
    expect(within(hoja1).getByText('Revisado por QA')).toBeInTheDocument()
    // Solo viaja lo cambiado (MOD-B no va).
    expect(ultimaLlamada()[3]).toEqual({
      titulo: 'Informe de calidad marzo',
      modelos: { 'MOD-A': { encabezado: 'Taladro MOD-A', etiqueta: '', notas: ['Nota: caja cambiada', 'Revisado por QA'] } },
    })

    await user.click(screen.getByRole('button', { name: '⬇ Descargar este PDF' }))
    await waitFor(() => expect(api.descargarInformeMarketing).toHaveBeenCalledWith('P2026', 1, ['CCA', 'BIDATA'], ultimaLlamada()[3], 'original', false))
    expect(await screen.findByRole('button', { name: 'Descargado ✓ · Descargar otra vez' })).toBeInTheDocument()
  })

  it('sin cambios descarga el PDF de siempre', async () => {
    const user = userEvent.setup()
    abrir()
    await user.click(await screen.findByRole('button', { name: '⬇ Descargar este PDF' }))
    await waitFor(() => expect(api.descargarInformeMarketing).toHaveBeenCalledWith('P2026', 1, [], undefined, 'original', false))
    expect(vi.mocked(api.descargarInformeMarketing).mock.calls[0][3]).toBeUndefined()
  })

  it('tocar un texto de la hoja lleva a su campo; "↺ original" y "Restaurar textos originales" lo deshacen', async () => {
    const user = userEvent.setup()
    abrir()
    const hoja1 = await screen.findByRole('img', { name: 'Hoja 1 de 2: MOD-A' })
    await user.click(within(hoja1).getByText('Nota: Caja golpeada - (CCA)'))
    const notas = screen.getAllByRole('textbox', { name: /^Notas/ })[0]
    expect(notas).toHaveFocus()

    await user.type(notas, ' extra')
    expect(screen.getByRole('button', { name: 'Volver al texto original: Notas (una por línea) de MOD-A' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Volver al texto original: Notas (una por línea) de MOD-A' }))
    expect(notas).toHaveValue('Nota: Caja golpeada - (CCA)')

    const titulo = screen.getByRole('textbox', { name: /^Título/ })
    await user.type(titulo, '!')
    await user.click(screen.getByRole('button', { name: 'Restaurar textos originales' }))
    expect(titulo).toHaveValue('PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING')
    expect(screen.queryByRole('button', { name: 'Restaurar textos originales' })).not.toBeInTheDocument()
  })

  it('lo editado se recuerda en este dispositivo al volver a abrir el mismo informe', async () => {
    const user = userEvent.setup()
    abrir(['ID'])
    const subtitulo = await screen.findByRole('textbox', { name: /^Subtítulo/ })
    await user.clear(subtitulo)
    await user.type(subtitulo, 'Contenedor 86')
    await waitFor(() => expect(JSON.parse(localStorage.getItem(claveTextos('P2026', 1, ['ID']))!)).toEqual({ subtitulo: 'Contenedor 86' }))
    expect(localStorage.getItem(claveTextos('P2026', 1, []))).toBeNull() // cada informe por separado
  })

  it('no deja descargar hasta que la hoja muestra lo último que se escribió', async () => {
    const user = userEvent.setup()
    abrir()
    const titulo = await screen.findByRole('textbox', { name: /^Título/ })
    await user.type(titulo, ' X')
    expect(screen.getByRole('button', { name: 'Actualizando la vista previa…' })).toBeDisabled()
    expect(await screen.findByRole('button', { name: '⬇ Descargar este PDF' }, { timeout: 3000 })).toBeEnabled()
  })

  it('descarta lo guardado en el equipo si no tiene la forma esperada', async () => {
    localStorage.setItem(claveTextos('P2026', 1, []), JSON.stringify({ titulo: 5, modelos: { 'MOD-A': { notas: 'no es lista', encabezado: 'Hola' } } }))
    abrir()
    await screen.findByRole('img', { name: 'Hoja 2 de 2: MOD-B' })
    expect(screen.getAllByRole('textbox', { name: /^Encabezado/ })).toHaveLength(2)
    expect(screen.getAllByRole('textbox', { name: /^Encabezado/ })[0]).toHaveValue('Hola')
    expect(screen.getAllByRole('textbox', { name: /^Notas/ })[0]).toHaveValue('Nota: Caja golpeada - (CCA)')
    expect(screen.getByRole('textbox', { name: /^Título/ })).toHaveValue('PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING')
  })

  it('avisa si las notas no entran en la hoja y muestra el error del servidor', async () => {
    vi.mocked(api.vistaPreviaInforme).mockResolvedValueOnce(vistaFalsa([], {}, {
      paginas: vistaFalsa().paginas.map((p) => ({ ...p, notas_recortadas: p.indice === 1 })),
    }))
    abrir()
    expect(await screen.findByText(/Las notas no entran completas en esta hoja/)).toBeInTheDocument()
  })

  it('si el informe no se puede armar lo explica y no deja descargar', async () => {
    vi.mocked(api.vistaPreviaInforme).mockRejectedValue(new Error('Ningún modelo de este packing tiene observaciones de ID.'))
    abrir(['ID'])
    expect(await screen.findByRole('alert')).toHaveTextContent('Ningún modelo de este packing tiene observaciones de ID.')
    expect(screen.getByRole('button', { name: '⬇ Descargar este PDF' })).toBeDisabled()
  })

  it('✕ quita una foto y "Quitar del informe" saca el modelo; ambos se pueden volver a poner', async () => {
    const user = userEvent.setup()
    abrir(['ID'])
    const hoja1 = await screen.findByRole('img', { name: 'Hoja 1 de 2: MOD-A' })

    await user.click(screen.getByRole('button', { name: 'Quitar del informe la foto 1 de MOD-A' }))
    expect(hoja1.querySelector('image')).toBeNull() // se oculta al instante, antes de la hoja rearmada
    await waitFor(() => expect(ultimaLlamada()[3]).toEqual({ modelos: { 'MOD-A': { fotos_quitadas: ['ALLI:0:111'] } } }))
    expect(screen.getByText(/1 foto\(s\) quitada\(s\)/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Quitar MOD-B del informe' }))
    await waitFor(() => expect(ultimaLlamada()[3].modelos?.['MOD-B']).toEqual({ quitado: true }))
    await user.click(screen.getByRole('button', { name: 'Volver a poner MOD-B en el informe' }))
    await user.click(screen.getByRole('button', { name: 'Volver a poner las fotos quitadas de MOD-A' }))
    // De vuelta al original: sin nada quitado ni editado (esa hoja ya estaba en caché).
    expect(screen.queryByRole('button', { name: 'Restaurar textos originales' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Fuera de este PDF/)).not.toBeInTheDocument()
    expect(hoja1.querySelector('image')).not.toBeNull()
  })

  it('Escape o Cerrar la cierran', async () => {
    const user = userEvent.setup()
    const onCerrar = abrir()
    await screen.findByRole('img', { name: 'Hoja 1 de 2: MOD-A' })
    await user.click(screen.getByRole('button', { name: 'Cerrar' }))
    expect(onCerrar).toHaveBeenCalledTimes(1)
    await user.keyboard('{Escape}')
    expect(onCerrar).toHaveBeenCalledTimes(2)
  })
})
