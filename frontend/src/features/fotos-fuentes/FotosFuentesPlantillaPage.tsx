// Fase 7 (2026-09-23): la plantilla de fotos-fuentes en su PROPIA ventana
// (`window.open` desde SelectorPacking) -- sin AppShell (ver
// `ProtectedRouteSinShell` en el router), todo el ancho para la grilla.
// Reusa CatalogoPackingGrid (misma grilla que FotosFuentesPage) y
// CapturaPanel (misma captura) -- nada duplicado, solo el envoltorio de
// página + una barra compacta pegajosa en vez del header/menú normal.
import { useSearchParams } from 'react-router-dom'
import { CapturaPanel } from './FotosFuentesPage'
import { CatalogoPackingGrid, FiltroSoloNuevosTabs, useResumenCatalogo } from './CatalogoPackingGrid'
import type { CapturaParams } from '../../api/fotosFuentes'

// Fase 7: más columnas que en la pantalla normal -- esta ventana existe
// justamente para tener más espacio.
const GRID_ANCHA = 'grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5'

export function FotosFuentesPlantillaPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const prefijo = searchParams.get('prefijo') ?? ''
  const numero = searchParams.get('numero') ?? ''
  const modelo = searchParams.get('modelo')
  const todos = searchParams.get('todos') === '1'

  const elegirTodos = (valor: boolean) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.set('todos', '1'); else params.delete('todos')
    setSearchParams(params, { replace: true })
  }
  const abrirModelo = (nuevoModelo: string) => {
    const params = new URLSearchParams(searchParams)
    params.set('modelo', nuevoModelo)
    setSearchParams(params)
  }
  const volverAGrilla = () => {
    const params = new URLSearchParams(searchParams)
    params.delete('modelo')
    setSearchParams(params, { replace: true })
  }

  const resumen = useResumenCatalogo(prefijo, numero, todos)

  if (!prefijo || !numero) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <p className="text-sm text-[var(--color-text-muted)]">Falta el packing (prefijo/número) en la URL.</p>
      </div>
    )
  }

  const params: CapturaParams = { modo: 'packing', prefijo, numero: Number(numero) }

  return (
    <div className="min-h-screen">
      <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-2">
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm font-medium">Packing {prefijo}-{numero}</p>
          {!modelo && <FiltroSoloNuevosTabs todos={todos} onChange={elegirTodos} />}
          {!modelo && resumen.total > 0 && (
            <p className="text-sm text-[var(--color-text-muted)]">
              {resumen.listos} listos · {resumen.parciales} parciales · {resumen.sinFuentes} sin fuentes
            </p>
          )}
        </div>
        <button type="button" className="btn-secondary" onClick={() => window.close()}>Cerrar</button>
      </div>
      <div className="p-4">
        {modelo ? (
          <div className="mx-auto flex max-w-xl flex-col gap-3">
            <h1 className="text-xl font-semibold">Fotos de fuentes -- {modelo}</h1>
            <CapturaPanel params={params} modelo={modelo} onCerrar={volverAGrilla} />
          </div>
        ) : (
          <CatalogoPackingGrid
            prefijo={prefijo} numero={numero} todos={todos}
            onAbrir={abrirModelo} onVerTodos={elegirTodos}
            gridClassName={GRID_ANCHA} mostrarResumen={false}
          />
        )}
      </div>
    </div>
  )
}
