// Fase 7 (2026-09-23): la plantilla de fotos-fuentes en su PROPIA ventana
// (`window.open` desde SelectorPacking) -- sin AppShell (ver
// `ProtectedRouteSinShell` en el router), todo el ancho para la grilla.
// Reusa CatalogoPackingGrid (misma grilla que FotosFuentesPage) y
// CapturaPanel (misma captura) -- nada duplicado, solo el envoltorio de
// página + una barra compacta pegajosa en vez del header/menú normal.
//
// Tanda D (2026-09-24, pedido de Jhordy: "que se parezca bastante a los del
// PDF, tener todas esas mecánicas"): zoom +/- + "ajustar al ancho" sobre la
// grilla (reusa useZoom/usePinchZoom de components/technical-sheet/, MISMO
// sistema que la ficha técnica -- no uno nuevo), indicador "N de M" + saltar
// a un modelo, flechas ←/→ y Esc con un modelo abierto. `useInitialMobileFit`
// no aplica acá: con `grid-template-columns: repeat(auto-fill, ...)` la
// grilla siempre se reacomoda sola al ancho disponible en CUALQUIER zoom, a
// diferencia de la hoja de tamaño fijo de la ficha técnica (esa sí necesita
// forzar un fitToWidth inicial porque a 100% no entra en un celular).
import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CapturaPanel } from './FotosFuentesPage'
import { CatalogoPackingGrid, FiltroSoloNuevosTabs, useResumenCatalogo } from './CatalogoPackingGrid'
import { useZoom } from '../../components/technical-sheet/useZoom'
import { usePinchZoom } from '../../components/technical-sheet/usePinchZoom'
import type { CapturaParams } from '../../api/fotosFuentes'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'

// Ancho mínimo de una tarjeta a zoom 100% -- con `auto-fill`, el navegador
// calcula solo cuántas entran (nunca se cuentan columnas a mano). Con el
// rango 0.25x-2x de useZoom, eso da de ~65px (muchas, chicas) a ~520px
// (pocas, grandes).
const TARJETA_ANCHO_BASE_PX = 260

// Campos que si tienen el foco, las flechas/Escape son del CAMPO (escribir,
// mover el cursor), nunca de la navegación entre modelos.
function elFocoEstaEnUnCampo(): boolean {
  const activo = document.activeElement
  return activo instanceof HTMLInputElement || activo instanceof HTMLTextAreaElement || activo instanceof HTMLSelectElement
}

// Revisión 2026-09-24 (bug encontrado por bd-mejorada-f4): CameraCapture es
// un modal (`aria-modal="true"`) -- `useFocusTrap` ahí corta Escape, pero NO
// las flechas. Sin esta guardia, ←/→ físicas (teclado, control Bluetooth,
// disparador de selfie-stick) cambiaban de modelo con la cámara abierta,
// desmontando CapturaPanel y arriesgando tomas/subidas en curso. Cubre la
// cámara y cualquier otro diálogo modal que se agregue después.
function hayUnModalAbierto(): boolean {
  return document.querySelector('[aria-modal="true"]') !== null
}

export function FotosFuentesPlantillaPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const prefijo = searchParams.get('prefijo') ?? ''
  const numero = searchParams.get('numero') ?? ''
  const modelo = searchParams.get('modelo')
  const todos = searchParams.get('todos') === '1'
  useDocumentTitle(
    modelo ? `Fotos de fuentes -- ${modelo}` : prefijo && numero ? `Fotos de fuentes -- ${prefijo}-${numero}` : 'Fotos de fuentes',
  )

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
  const indice = modelo ? resumen.modelos.indexOf(modelo) : -1
  const anterior = indice > 0 ? resumen.modelos[indice - 1] : null
  const siguiente = indice >= 0 && indice < resumen.modelos.length - 1 ? resumen.modelos[indice + 1] : null

  // Mismo sistema de zoom que la ficha técnica (useZoom.ts) -- el ancho del
  // contenedor no se usa acá (`fitToWidth`/`fitToPage`, pensados para la
  // hoja de tamaño fijo, no aplican a una grilla de tarjetas), así que se
  // llama con 0: solo interesan `zoom`/`zoomIn`/`zoomOut`/`zoomTo100`/
  // `setZoomClamped`, que sí son genéricos.
  const { zoom, zoomIn, zoomOut, zoomTo100, setZoomClamped, canZoomIn, canZoomOut } = useZoom(0)
  const areaRef = useRef<HTMLDivElement>(null)
  usePinchZoom(areaRef, zoom, setZoomClamped)

  // Ctrl+rueda: React marca `onWheel` como pasivo (rendimiento de scroll), así
  // que `preventDefault()` ahí no evita el zoom NATIVO de la página -- se
  // necesita un listener crudo con `passive: false`, mismo motivo que
  // `usePinchZoom` usa `addEventListener` en vez de props de React para
  // `touchmove`.
  useEffect(() => {
    const el = areaRef.current
    if (!el) return
    function onWheel(e: WheelEvent) {
      if (!e.ctrlKey) return
      e.preventDefault()
      if (e.deltaY < 0) zoomIn(); else zoomOut()
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [zoomIn, zoomOut])

  // ←/→ para anterior/siguiente, Esc para volver a la grilla -- solo con un
  // modelo abierto, nunca si el foco está escribiendo en un campo, y nunca
  // con un modal abierto encima (la cámara, ver `hayUnModalAbierto`).
  useEffect(() => {
    if (!modelo) return
    function onKeyDown(e: KeyboardEvent) {
      if (elFocoEstaEnUnCampo() || hayUnModalAbierto()) return
      if (e.key === 'Escape') { volverAGrilla(); return }
      if (e.key === 'ArrowLeft' && anterior) { abrirModelo(anterior); return }
      if (e.key === 'ArrowRight' && siguiente) abrirModelo(siguiente)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelo, anterior, siguiente])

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
          {!modelo && resumen.total > 0 && (
            <div className="flex items-center gap-0.5" role="group" aria-label="Controles de zoom">
              <button type="button" aria-label="Alejar" disabled={!canZoomOut} onClick={zoomOut} className="btn-secondary">
                −
              </button>
              <span className="min-w-[3rem] text-center text-xs tabular-nums">{Math.round(zoom * 100)}%</span>
              <button type="button" aria-label="Acercar" disabled={!canZoomIn} onClick={zoomIn} className="btn-secondary">
                +
              </button>
              <button type="button" aria-label="Ajustar al ancho" onClick={zoomTo100} className="btn-secondary">
                Ajustar al ancho
              </button>
            </div>
          )}
          {modelo && resumen.modelos.length > 0 && (
            <div className="flex items-center gap-2 text-sm">
              <span className="text-[var(--color-text-muted)] tabular-nums">
                {indice >= 0 ? `${indice + 1} de ${resumen.modelos.length}` : `— de ${resumen.modelos.length}`}
              </span>
              <button type="button" aria-label="Modelo anterior" disabled={!anterior} onClick={() => anterior && abrirModelo(anterior)} className="btn-secondary">
                ←
              </button>
              <button type="button" aria-label="Modelo siguiente" disabled={!siguiente} onClick={() => siguiente && abrirModelo(siguiente)} className="btn-secondary">
                →
              </button>
              <label className="flex items-center gap-1">
                <span className="sr-only">Saltar a un modelo</span>
                <select
                  aria-label="Saltar a un modelo"
                  value={modelo}
                  onChange={(e) => abrirModelo(e.target.value)}
                  className="input-field text-sm"
                >
                  {resumen.modelos.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </label>
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          {modelo && (
            <button type="button" className="btn-secondary" onClick={volverAGrilla}>Volver a la grilla</button>
          )}
          <button type="button" className="btn-secondary" onClick={() => window.close()}>Cerrar</button>
        </div>
      </div>
      <div ref={areaRef} className="p-4">
        {modelo ? (
          <div className="mx-auto flex max-w-xl flex-col gap-3">
            <h1 className="page-title">Fotos de fuentes -- {modelo}</h1>
            <CapturaPanel params={params} modelo={modelo} onCerrar={volverAGrilla} />
          </div>
        ) : (
          <CatalogoPackingGrid
            prefijo={prefijo} numero={numero} todos={todos}
            onAbrir={abrirModelo} onVerTodos={elegirTodos}
            gridClassName="grid gap-3"
            gridStyle={{ gridTemplateColumns: `repeat(auto-fill, minmax(${Math.round(TARJETA_ANCHO_BASE_PX * zoom)}px, 1fr))` }}
            mostrarResumen={false}
          />
        )}
      </div>
    </div>
  )
}
