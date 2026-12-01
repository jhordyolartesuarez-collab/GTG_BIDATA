// Barra de herramientas de la vista previa -- pertenece a la capa de
// BD_MEJORADA, nunca al documento reproducido (sección 25 del encargo).
//
// Debajo de 640px (mismo corte que ya usa TechnicalSheetPreview.tsx para
// `sm:inset-4`, vía `esMobil = usePantallaAngosta(640)` calculado ahí y
// pasado como prop) se reemplaza por una barra compacta de una sola fila
// fija (sin wrap, sin overflow-x): los controles de uso frecuente quedan
// siempre visibles y el resto se esconde detrás de un menú "⋯", en vez de
// envolver en 2-3 filas como en escritorio/tablet (decisión de Jhordy tras
// comparar 3 mockups -- mismo tratamiento en portrait y landscape, sin
// side-by-side ni scroll horizontal del toolbar). El bloque de escritorio
// queda exactamente igual que antes.
//
// `esMobil` decide en JS cuál de los dos bloques se MONTA (no un simple
// mostrar/ocultar por CSS): con las dos barras montadas a la vez, cualquier
// control con el mismo nombre accesible en ambas (p. ej. "Editar en ficha")
// resulta ambiguo para una consulta de test por rol+nombre, y jsdom no
// resuelve `@media` de forma confiable para filtrar la oculta por CSS.
import { useLayoutEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { dentroDePantalla } from '../../hooks/dentroDePantalla'

export type VistaSeleccionada = 'ACTUAL' | 'PROPUESTA'
/** REVISION conserva encabezado, selector y panel de avisos; FICHA_LIMPIA
 * los oculta para devolver esa altura al documento. Nunca oculta las marcas
 * de error que viven DENTRO del HTML de la ficha. */
export type ModoPreview = 'REVISION' | 'FICHA_LIMPIA'

export function PreviewToolbar({
  esMobil,
  vista,
  onVistaChange,
  tieneCambios,
  modo,
  onModoChange,
  zoom,
  onZoomIn,
  onZoomOut,
  onZoomTo100,
  onFitToWidth,
  onFitToPage,
  canZoomIn,
  canZoomOut,
  fullscreen,
  onToggleFullscreen,
  onOpenInNewTab,
  motivoNuevaPestanaDeshabilitada,
  onClose,
  edicionDisponible,
  modoEdicion,
  onToggleModoEdicion,
  cambiosPendientes,
  onUndo,
  onRedo,
  canUndo,
  canRedo,
}: {
  /** Decide qué bloque se MONTA -- ver el comentario de cabecera del
   * archivo sobre por qué no es un simple mostrar/ocultar por CSS. */
  esMobil: boolean
  vista: VistaSeleccionada
  onVistaChange: (v: VistaSeleccionada) => void
  tieneCambios: boolean
  modo: ModoPreview
  onModoChange: (m: ModoPreview) => void
  zoom: number
  onZoomIn: () => void
  onZoomOut: () => void
  onZoomTo100: () => void
  onFitToWidth: () => void
  onFitToPage: () => void
  canZoomIn: boolean
  canZoomOut: boolean
  fullscreen: boolean
  onToggleFullscreen: () => void
  onOpenInNewTab?: () => void
  /** Si viene, el botón de nueva pestaña se muestra deshabilitado con este
   * texto como explicación -- nunca se oculta en silencio. */
  motivoNuevaPestanaDeshabilitada?: string
  onClose: () => void
  /** "Editar en ficha" (sección 3 del encargo). Ausente/false = el producto
   * actual no soporta edición desde la ficha (auditoría, historial, ficha
   * pública) -- el botón ni se muestra. */
  edicionDisponible?: boolean
  modoEdicion?: boolean
  onToggleModoEdicion?: () => void
  cambiosPendientes?: number
  onUndo?: () => void
  onRedo?: () => void
  canUndo?: boolean
  canRedo?: boolean
}) {
  const [menuAbierto, setMenuAbierto] = useState(false)

  if (esMobil) {
    return (
    <div className="flex flex-nowrap items-center gap-1 overflow-hidden border-b border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-sm">
      <div
        role="radiogroup"
        aria-label="Vista actual o propuesta"
        className="flex shrink-0 overflow-hidden rounded-md border border-[var(--color-border)] text-xs"
      >
        <button
          type="button"
          role="radio"
          aria-checked={vista === 'ACTUAL'}
          onClick={() => onVistaChange('ACTUAL')}
          className={`px-2 py-1 ${vista === 'ACTUAL' ? 'bg-[var(--color-info)] text-white' : 'bg-transparent'}`}
        >
          Actual
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={vista === 'PROPUESTA'}
          onClick={() => onVistaChange('PROPUESTA')}
          disabled={!tieneCambios && vista !== 'PROPUESTA'}
          className={`px-2 py-1 disabled:opacity-50 ${vista === 'PROPUESTA' ? 'bg-[var(--color-info)] text-white' : 'bg-transparent'}`}
        >
          Propuesta
        </button>
      </div>

      <div className="flex shrink-0 items-center gap-0.5" role="group" aria-label="Controles de zoom">
        <button type="button" aria-label="Alejar" disabled={!canZoomOut} onClick={onZoomOut} className="rounded-md border border-[var(--color-border)] px-1.5 py-1 disabled:opacity-50">
          −
        </button>
        <span className="min-w-[2.75rem] text-center text-xs tabular-nums">{Math.round(zoom * 100)}%</span>
        <button type="button" aria-label="Acercar" disabled={!canZoomIn} onClick={onZoomIn} className="rounded-md border border-[var(--color-border)] px-1.5 py-1 disabled:opacity-50">
          +
        </button>
        <button type="button" aria-label="Zoom al 100%" onClick={onZoomTo100} className="rounded-md border border-[var(--color-border)] px-1.5 py-1 text-xs">
          100%
        </button>
      </div>

      {edicionDisponible && onToggleModoEdicion && (
        <div className="flex shrink-0 items-center gap-0.5">
          <button
            type="button"
            aria-pressed={!!modoEdicion}
            aria-label={modoEdicion ? 'Editando en ficha' : 'Editar en ficha'}
            onClick={onToggleModoEdicion}
            className={`rounded-md border border-[var(--color-border)] px-1.5 py-1 ${modoEdicion ? 'bg-[var(--color-info)] text-white' : ''}`}
          >
            ✎
          </button>
          {modoEdicion && (
            <>
              <button type="button" aria-label="Deshacer" disabled={!canUndo} onClick={onUndo} className="rounded-md border border-[var(--color-border)] px-1.5 py-1 disabled:opacity-50">
                ↶
              </button>
              <button type="button" aria-label="Rehacer" disabled={!canRedo} onClick={onRedo} className="rounded-md border border-[var(--color-border)] px-1.5 py-1 disabled:opacity-50">
                ↷
              </button>
              {!!cambiosPendientes && (
                <span
                  title={`${cambiosPendientes} cambio(s) pendiente(s)`}
                  aria-label={`${cambiosPendientes} cambio(s) pendiente(s)`}
                  className="rounded-full bg-[var(--color-info-bg)] px-1.5 text-xs tabular-nums text-[var(--color-info)]"
                >
                  {cambiosPendientes}
                </span>
              )}
            </>
          )}
        </div>
      )}

      <div className="relative ml-auto shrink-0">
        <button
          type="button"
          aria-label="Más opciones"
          aria-haspopup="menu"
          aria-expanded={menuAbierto}
          onClick={() => setMenuAbierto((v) => !v)}
          className="rounded-md border border-[var(--color-border)] px-2 py-1"
        >
          ⋯
        </button>
        {menuAbierto && (
          <MobileOverflowMenu
            onClose={() => setMenuAbierto(false)}
            modo={modo}
            onModoChange={onModoChange}
            onFitToWidth={onFitToWidth}
            onFitToPage={onFitToPage}
            onOpenInNewTab={onOpenInNewTab}
            motivoNuevaPestanaDeshabilitada={motivoNuevaPestanaDeshabilitada}
            fullscreen={fullscreen}
            onToggleFullscreen={onToggleFullscreen}
          />
        )}
      </div>

      <button
        type="button"
        aria-label="Cerrar vista previa"
        onClick={onClose}
        className="shrink-0 rounded-md border border-[var(--color-border)] px-2 py-1 text-base leading-none"
      >
        ×
      </button>
    </div>
    )
  }

  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm">
      <div
        role="radiogroup"
        aria-label="Vista actual o propuesta"
        className="flex overflow-hidden rounded-md border border-[var(--color-border)]"
      >
        <button
          type="button"
          role="radio"
          aria-checked={vista === 'ACTUAL'}
          onClick={() => onVistaChange('ACTUAL')}
          className={`px-3 py-1.5 ${vista === 'ACTUAL' ? 'bg-[var(--color-info)] text-white' : 'bg-transparent'}`}
        >
          Actual
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={vista === 'PROPUESTA'}
          onClick={() => onVistaChange('PROPUESTA')}
          disabled={!tieneCambios && vista !== 'PROPUESTA'}
          className={`px-3 py-1.5 disabled:opacity-50 ${vista === 'PROPUESTA' ? 'bg-[var(--color-info)] text-white' : 'bg-transparent'}`}
        >
          Propuesta
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Controles de zoom">
        <button type="button" aria-label="Alejar" disabled={!canZoomOut} onClick={onZoomOut} className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50">
          −
        </button>
        <span className="min-w-[3.5rem] text-center tabular-nums">{Math.round(zoom * 100)}%</span>
        <button type="button" aria-label="Acercar" disabled={!canZoomIn} onClick={onZoomIn} className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50">
          +
        </button>
        <button type="button" aria-label="Ajustar al ancho" onClick={onFitToWidth} className="rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs">
          Ajustar al ancho
        </button>
        <button type="button" aria-label="Ajustar a página" onClick={onFitToPage} className="rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs">
          Ajustar a página
        </button>
        <button type="button" aria-label="Zoom al 100%" onClick={onZoomTo100} className="rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs">
          100%
        </button>
      </div>

      <div
        role="radiogroup"
        aria-label="Modo de visualización"
        className="flex overflow-hidden rounded-md border border-[var(--color-border)]"
      >
        <button
          type="button"
          role="radio"
          aria-checked={modo === 'REVISION'}
          onClick={() => onModoChange('REVISION')}
          className={`px-3 py-1.5 text-xs ${modo === 'REVISION' ? 'bg-[var(--color-info)] text-white' : 'bg-transparent'}`}
        >
          Revisión
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={modo === 'FICHA_LIMPIA'}
          onClick={() => onModoChange('FICHA_LIMPIA')}
          className={`px-3 py-1.5 text-xs ${modo === 'FICHA_LIMPIA' ? 'bg-[var(--color-info)] text-white' : 'bg-transparent'}`}
        >
          Ficha limpia
        </button>
      </div>

      {edicionDisponible && onToggleModoEdicion && (
        <div className="flex flex-wrap items-center gap-1">
          <button
            type="button"
            aria-pressed={!!modoEdicion}
            onClick={onToggleModoEdicion}
            className={`rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs ${modoEdicion ? 'bg-[var(--color-info)] text-white' : ''}`}
          >
            {modoEdicion ? 'Editando en ficha' : 'Editar en ficha'}
          </button>
          {modoEdicion && (
            <>
              <button type="button" aria-label="Deshacer" disabled={!canUndo} onClick={onUndo} className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50">
                ↶
              </button>
              <button type="button" aria-label="Rehacer" disabled={!canRedo} onClick={onRedo} className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50">
                ↷
              </button>
              {!!cambiosPendientes && (
                <span className="text-xs text-[var(--color-text-muted)]">{cambiosPendientes} cambio(s) pendiente(s)</span>
              )}
            </>
          )}
        </div>
      )}

      {onOpenInNewTab && (
        <button
          type="button"
          onClick={onOpenInNewTab}
          disabled={!!motivoNuevaPestanaDeshabilitada}
          title={motivoNuevaPestanaDeshabilitada}
          aria-label="Abrir la ficha en una pestaña nueva"
          className="rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs disabled:opacity-50"
        >
          Nueva pestaña
        </button>
      )}

      <button
        type="button"
        aria-label={fullscreen ? 'Salir de pantalla completa' : 'Pantalla completa'}
        onClick={onToggleFullscreen}
        className="ml-auto rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs"
      >
        {fullscreen ? 'Salir de pantalla completa' : 'Pantalla completa'}
      </button>
      <button
        type="button"
        aria-label="Cerrar vista previa"
        onClick={onClose}
        className="rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs"
      >
        Cerrar
      </button>
    </div>
  )
}

/** Controles menos frecuentes de la barra móvil, detrás de "⋯" -- montado
 * solo mientras está abierto (así `useFocusTrap` activa/limpia su listener
 * de Escape/Tab en cada apertura, no solo en el primer mount de
 * `PreviewToolbar`). No tapa la ficha: es un overlay flotante, no le quita
 * alto permanente al documento. */
function MobileOverflowMenu({
  onClose,
  modo,
  onModoChange,
  onFitToWidth,
  onFitToPage,
  onOpenInNewTab,
  motivoNuevaPestanaDeshabilitada,
  fullscreen,
  onToggleFullscreen,
}: {
  onClose: () => void
  modo: ModoPreview
  onModoChange: (m: ModoPreview) => void
  onFitToWidth: () => void
  onFitToPage: () => void
  onOpenInNewTab?: () => void
  motivoNuevaPestanaDeshabilitada?: string
  fullscreen: boolean
  onToggleFullscreen: () => void
}) {
  const menuRef = useRef<HTMLDivElement>(null)
  useFocusTrap(menuRef, onClose)
  useLayoutEffect(() => dentroDePantalla(menuRef.current), [])

  function elegir(accion: () => void) {
    accion()
    onClose()
  }

  return (
    <div
      role="menu"
      aria-label="Más opciones de la vista previa"
      ref={menuRef}
      className="dropdown-enter absolute right-0 top-full z-30 mt-1 w-56 overflow-hidden rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] py-1 text-sm shadow-xl"
    >
      <button type="button" role="menuitem" onClick={() => elegir(onFitToWidth)} className="block w-full px-3 py-2 text-left hover:bg-[var(--color-neutral-bg)]">
        Ajustar al ancho
      </button>
      <button type="button" role="menuitem" onClick={() => elegir(onFitToPage)} className="block w-full px-3 py-2 text-left hover:bg-[var(--color-neutral-bg)]">
        Ajustar a página
      </button>
      <div className="my-1 border-t border-[var(--color-border)]" />
      <button
        type="button"
        role="menuitemradio"
        aria-checked={modo === 'REVISION'}
        onClick={() => elegir(() => onModoChange('REVISION'))}
        className="block w-full px-3 py-2 text-left hover:bg-[var(--color-neutral-bg)]"
      >
        {modo === 'REVISION' ? '✓ ' : ''}Revisión
      </button>
      <button
        type="button"
        role="menuitemradio"
        aria-checked={modo === 'FICHA_LIMPIA'}
        onClick={() => elegir(() => onModoChange('FICHA_LIMPIA'))}
        className="block w-full px-3 py-2 text-left hover:bg-[var(--color-neutral-bg)]"
      >
        {modo === 'FICHA_LIMPIA' ? '✓ ' : ''}Ficha limpia
      </button>
      {onOpenInNewTab && (
        <>
          <div className="my-1 border-t border-[var(--color-border)]" />
          <button
            type="button"
            role="menuitem"
            disabled={!!motivoNuevaPestanaDeshabilitada}
            title={motivoNuevaPestanaDeshabilitada}
            onClick={() => elegir(onOpenInNewTab)}
            className="block w-full px-3 py-2 text-left hover:bg-[var(--color-neutral-bg)] disabled:opacity-50"
          >
            Nueva pestaña
          </button>
        </>
      )}
      <div className="my-1 border-t border-[var(--color-border)]" />
      <button type="button" role="menuitem" onClick={() => elegir(onToggleFullscreen)} className="block w-full px-3 py-2 text-left hover:bg-[var(--color-neutral-bg)]">
        {fullscreen ? 'Salir de pantalla completa' : 'Pantalla completa'}
      </button>
    </div>
  )
}
