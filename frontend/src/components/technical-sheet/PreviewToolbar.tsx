// Barra de herramientas de la vista previa -- pertenece a la capa de
// BD_MEJORADA, nunca al documento reproducido (sección 25 del encargo).
export type VistaSeleccionada = 'ACTUAL' | 'PROPUESTA'
/** REVISION conserva encabezado, selector y panel de avisos; FICHA_LIMPIA
 * los oculta para devolver esa altura al documento. Nunca oculta las marcas
 * de error que viven DENTRO del HTML de la ficha. */
export type ModoPreview = 'REVISION' | 'FICHA_LIMPIA'

export function PreviewToolbar({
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

      <div className="flex items-center gap-1" role="group" aria-label="Controles de zoom">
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
        <div className="flex items-center gap-1">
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
