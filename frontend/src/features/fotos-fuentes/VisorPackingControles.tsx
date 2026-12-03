// Piezas del visor de fotos-fuentes en ventana propia (FotosFuentesPlantillaPage),
// que imita el visor de PDF de Google Drive: panel de miniaturas, píldora
// flotante de página/zoom, menú ⋮ y diálogo de atajos. Solo presentación --
// el estado (página actual, zoom, modelo abierto) vive en la página.
// Todo lo que va dentro del marco oscuro lleva `.visor-oscuro` (tokens de
// Luna, ver index.css) para reusar `.btn-secondary`/`.input-field` tal cual.
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import * as api from '../../api/fotosFuentes'
import type { AreaInforme, Repuestos, TarjetaCatalogo, Veredicto } from '../../api/fotosFuentes'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { dentroDePantalla } from '../../hooks/dentroDePantalla'
import { ImagenCargando } from '../../components/feedback/StateViews'

const ICONOS = {
  atras: 'M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z',
  menu: 'M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z',
  masVertical:
    'M12 8c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm0 2c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0 6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z',
  documento:
    'M14 2H6c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z',
  ajustarAncho: 'M4 5v14h2V5H4zm14 0v14h2V5h-2zM9 11V8l-4 4 4 4v-3h6v3l4-4-4-4v3H9z',
  buscar:
    'M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z',
  imprimir:
    'M19 8H5c-1.66 0-3 1.34-3 3v6h4v4h12v-4h4v-6c0-1.66-1.34-3-3-3zm-3 11H8v-5h8v5zm3-7c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1zm-1-9H6v4h12V3z',
  descargar: 'M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z',
  ajustarPagina: 'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm0 2v14h14V5H5z',
} as const

export function Icono({ nombre }: { nombre: keyof typeof ICONOS }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true">
      <path d={ICONOS[nombre]} />
    </svg>
  )
}

const BORDE_ESTADO: Record<TarjetaCatalogo['estado'], string> = {
  rojo: 'border-[var(--color-danger)]',
  ambar: 'border-[var(--color-warning)]',
  verde: 'border-[var(--color-success)]',
}

/** Panel lateral izquierdo de miniaturas -- una por modelo, con el número de
 * página abajo (como Drive). Solo el número es texto visible: el nombre del
 * modelo va en `title`, así no compite con la tarjeta de la hoja. `superpuesto`
 * (celular/apaisado bajo): flota sobre el contenido en vez de quitarle ancho. */
export function PanelMiniaturas({ tarjetas, prefijo, numero, actual, superpuesto, resaltadas, veredictos, onElegir }: {
  tarjetas: TarjetaCatalogo[]; prefijo: string; numero: string; actual: number
  superpuesto: boolean; onElegir: (indice: number) => void
  /** Páginas que coinciden con la búsqueda abierta (se marcan en amarillo). */
  resaltadas?: ReadonlySet<number>
  /** QC-A: veredicto de cada página (alineado con `tarjetas`) -- se marca ✓ / ⚠. */
  veredictos?: (Veredicto | undefined)[]
}) {
  const navRef = useRef<HTMLElement>(null)
  useEffect(() => {
    navRef.current?.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: 'nearest' })
  }, [actual])
  return (
    <nav
      ref={navRef} aria-label="Miniaturas de las páginas"
      className={`visor-oscuro visor-no-imprimir flex w-36 shrink-0 flex-col gap-1 overflow-y-auto border-r border-[var(--color-border)] bg-[var(--color-bg)] p-2 text-[var(--color-text)] ${
        superpuesto ? 'absolute inset-y-0 left-0 z-20 shadow-xl' : ''
      }`}
    >
      {tarjetas.map((t, i) => {
        const src = t.tiene_llegada
          ? api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, false, t.llegada_v)
          : t.tiene_referencia ? api.fotoReferenciaUrl(t.modelo, false, t.referencia_v) : null
        const esActual = i === actual
        return (
          <button
            key={t.modelo} type="button" title={t.modelo}
            aria-label={`Ir a la página ${i + 1}`} aria-current={esActual ? 'page' : undefined}
            onClick={() => onElegir(i)}
            className={`flex flex-col items-center gap-1 rounded p-1.5 ${
              esActual ? 'bg-[var(--color-info-bg)] ring-2 ring-[var(--color-info)]' : 'hover:bg-[var(--color-neutral-bg)]'
            }`}
          >
            <span className={`flex aspect-[4/5] w-full items-center justify-center overflow-hidden border-l-4 bg-[var(--color-surface)] ${BORDE_ESTADO[t.estado]}`}>
              {src && <ImagenCargando src={src} alt="" loading="lazy" decoding="async" className="h-full w-full object-cover" />}
            </span>
            <span className={`text-xs tabular-nums ${resaltadas?.has(i) ? 'font-bold text-[var(--color-warning)]' : ''}`}>
              {i + 1}{resaltadas?.has(i) ? ' •' : ''}
              {veredictos?.[i] === 'CONFORME' && <span className="ml-1 text-[var(--color-success)]" aria-label="conforme">✓</span>}
              {veredictos?.[i] === 'OBSERVACION' && <span className="ml-1 text-[var(--color-warning)]" aria-label="con observación">⚠</span>}
            </span>
          </button>
        )
      })}
    </nav>
  )
}

/** Píldora flotante abajo al centro: "Página [N] / M", zoom −/+ y ajustar.
 * Oculta = `opacity-0` + sin puntero (no desmontada), y `focus-within` la
 * mantiene visible mientras haya algo enfocado dentro (teclado). */
export function PildoraVisor({
  pagina, total, onIrA, zoom, canZoomIn, canZoomOut, onZoomIn, onZoomOut,
  ajusteSiguiente, onAjustar, visible, onRetener, onSoltar,
}: {
  pagina: number; total: number; onIrA: (indice: number) => void
  zoom: number; canZoomIn: boolean; canZoomOut: boolean; onZoomIn: () => void; onZoomOut: () => void
  ajusteSiguiente: 'ancho' | 'pagina'; onAjustar: () => void
  visible: boolean; onRetener: () => void; onSoltar: () => void
}) {
  // Borrador de lo que se está escribiendo -- null = mostrar la página real.
  const [borrador, setBorrador] = useState<string | null>(null)
  const confirmar = () => {
    const n = Number.parseInt(borrador ?? '', 10)
    if (!Number.isNaN(n)) onIrA(n - 1)
    setBorrador(null)
  }
  return (
    <div
      role="group" aria-label="Página y zoom"
      onMouseEnter={onRetener} onMouseLeave={onSoltar}
      className={`flotante visor-oscuro visor-no-imprimir absolute bottom-4 left-1/2 z-10 flex -translate-x-1/2 items-center gap-1 rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-text)] shadow-lg transition-opacity focus-within:pointer-events-auto focus-within:opacity-100 ${
        visible ? 'opacity-100' : 'pointer-events-none opacity-0'
      }`}
    >
      <label className="flex items-center gap-1 whitespace-nowrap pl-2">
        <span className="hidden sm:inline">Página</span>
        <input
          aria-label="Ir a la página" inputMode="numeric"
          value={borrador ?? String(pagina + 1)}
          onFocus={(e) => e.currentTarget.select()}
          onChange={(e) => setBorrador(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); confirmar(); e.currentTarget.blur() } }}
          onBlur={confirmar}
          className="input-field w-12 px-1 py-1 text-center tabular-nums"
        />
        <span className="tabular-nums">/ {total}</span>
      </label>
      <span className="mx-1 h-6 w-px bg-[var(--color-border)]" aria-hidden="true" />
      <button type="button" aria-label="Alejar" disabled={!canZoomOut} onClick={onZoomOut} className="btn-secondary">−</button>
      <span className="min-w-[3rem] text-center text-xs tabular-nums">{Math.round(zoom * 100)}%</span>
      <button type="button" aria-label="Acercar" disabled={!canZoomIn} onClick={onZoomIn} className="btn-secondary">+</button>
      <button
        type="button" onClick={onAjustar} className="btn-secondary"
        aria-label={ajusteSiguiente === 'ancho' ? 'Ajustar al ancho' : 'Ajustar a la página'}
      >
        <Icono nombre={ajusteSiguiente === 'ancho' ? 'ajustarAncho' : 'ajustarPagina'} />
      </button>
    </div>
  )
}

const CLASE_ITEM_MENU = 'flex min-h-11 items-center gap-2 rounded px-3 py-2 text-left text-sm hover:bg-[var(--color-neutral-bg)] disabled:opacity-40'

/** Popover base de los menús de la barra (⋮ y descargar). Controlado
 * (`abierto`) porque la página necesita saber cuál está abierto para que
 * Escape lo cierre a él antes que al modelo. */
function MenuFlotante({ abierto, onCambiar, etiqueta, icono, children }: {
  abierto: boolean; onCambiar: (abierto: boolean) => void
  etiqueta: string; icono: keyof typeof ICONOS; children: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!abierto) return
    const fuera = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onCambiar(false)
    }
    document.addEventListener('mousedown', fuera)
    return () => document.removeEventListener('mousedown', fuera)
  }, [abierto, onCambiar])
  return (
    <div ref={ref} className="relative">
      <button
        type="button" className="btn-secondary" aria-label={etiqueta}
        aria-haspopup="menu" aria-expanded={abierto} onClick={() => onCambiar(!abierto)}
      >
        <Icono nombre={icono} />
      </button>
      {abierto && (
        <div
          ref={dentroDePantalla}
          role="menu" aria-label={etiqueta}
          className="absolute right-0 top-full z-30 mt-1 flex w-60 flex-col rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1 shadow-xl"
        >
          {children}
        </div>
      )}
    </div>
  )
}

const MARCA = <span className="w-4" aria-hidden="true" />

/** Filtro de hojas del visor: el valor es también el parámetro de la URL (`?pendientes=1`, `?observaciones=1`). */
export type FiltroHojas = 'todas' | 'pendientes' | 'observaciones'
const TEXTO_HOJAS: Record<FiltroHojas, string> = {
  todas: 'Todas las hojas', pendientes: 'Solo pendientes', observaciones: 'Solo observaciones',
}

/** Menú ⋮: filtro Solo nuevos/Todos, pantalla completa (solo si el navegador
 * la soporta), resumen de calidad, Excel de medidas, imprimir (solo en
 * celular: en pantallas anchas el botón vive en la barra) y atajos. Los
 * informes van en el menú de descarga. */
export function MenuMas({
  abierto, onCambiar, todos, onTodos, hojas, onHojas, onAtajos, pantallaCompleta, onImprimir,
  onExcelMedidas, onResumenCalidad, repuestos,
}: {
  /** Excel de pesos y medidas del packing (uno por packing). */
  onExcelMedidas?: () => void
  /** Resumen de control de calidad (portada, observaciones, conformes, pendientes). */
  onResumenCalidad?: () => void
  abierto: boolean; onCambiar: (abierto: boolean) => void
  todos: boolean; onTodos: (todos: boolean) => void
  /** Repuestos del packing: ocultos salvo que se incluyan (sin repuestos no aparece). */
  repuestos?: { activo: Repuestos; cantidad: number; onCambiar: (activo: Repuestos) => void }
  /** QC-A: qué hojas se ven (todas, sin veredicto o con observación). */
  hojas: FiltroHojas; onHojas: (hojas: FiltroHojas) => void
  onAtajos: () => void
  pantallaCompleta?: { activa: boolean; onAlternar: () => void }
  onImprimir?: () => void
}) {
  const elegir = (accion: () => void) => () => { onCambiar(false); accion() }
  return (
    <MenuFlotante abierto={abierto} onCambiar={onCambiar} etiqueta="Más opciones" icono="masVertical">
      <button type="button" role="menuitemradio" aria-checked={!todos} className={CLASE_ITEM_MENU} onClick={elegir(() => onTodos(false))}>
        <span className="w-4" aria-hidden="true">{!todos ? '✓' : ''}</span>Solo nuevos
      </button>
      <button type="button" role="menuitemradio" aria-checked={todos} className={CLASE_ITEM_MENU} onClick={elegir(() => onTodos(true))}>
        <span className="w-4" aria-hidden="true">{todos ? '✓' : ''}</span>Todos
      </button>
      {repuestos && repuestos.cantidad > 0 && (
        <button
          type="button" role="menuitemcheckbox" aria-checked={repuestos.activo === true} className={CLASE_ITEM_MENU}
          onClick={elegir(() => repuestos.onCambiar(repuestos.activo !== true))}
        >
          <span className="w-4" aria-hidden="true">{repuestos.activo === true ? '✓' : ''}</span>Incluir repuestos ({repuestos.cantidad})
        </button>
      )}
      {repuestos && repuestos.cantidad > 0 && (
        <button
          type="button" role="menuitemcheckbox" aria-checked={repuestos.activo === 'solo'} className={CLASE_ITEM_MENU}
          onClick={elegir(() => repuestos.onCambiar(repuestos.activo === 'solo' ? false : 'solo'))}
        >
          <span className="w-4" aria-hidden="true">{repuestos.activo === 'solo' ? '✓' : ''}</span>Solo repuestos ({repuestos.cantidad})
        </button>
      )}
      <div className="my-1 border-t border-[var(--color-border)]" role="separator" />
      {(Object.keys(TEXTO_HOJAS) as FiltroHojas[]).map((valor) => (
        <button
          key={valor} type="button" role="menuitemradio" aria-checked={hojas === valor} className={CLASE_ITEM_MENU}
          onClick={elegir(() => onHojas(valor))}
        >
          <span className="w-4" aria-hidden="true">{hojas === valor ? '✓' : ''}</span>{TEXTO_HOJAS[valor]}
        </button>
      ))}
      <div className="my-1 border-t border-[var(--color-border)]" role="separator" />
      {pantallaCompleta && (
        <button type="button" role="menuitem" className={CLASE_ITEM_MENU} onClick={elegir(pantallaCompleta.onAlternar)}>
          {MARCA}{pantallaCompleta.activa ? 'Salir de pantalla completa' : 'Pantalla completa'}
        </button>
      )}
      {onResumenCalidad && (
        <button type="button" role="menuitem" className={CLASE_ITEM_MENU} onClick={elegir(onResumenCalidad)}>
          {MARCA}Resumen de calidad (PDF)
        </button>
      )}
      {onExcelMedidas && (
        <button type="button" role="menuitem" className={CLASE_ITEM_MENU} onClick={elegir(onExcelMedidas)}>
          {MARCA}Excel de pesos y medidas
        </button>
      )}
      {onImprimir && (
        <button type="button" role="menuitem" className={`${CLASE_ITEM_MENU} sm:hidden`} onClick={elegir(onImprimir)}>
          {MARCA}Imprimir
        </button>
      )}
      <button type="button" role="menuitem" className={CLASE_ITEM_MENU} onClick={elegir(onAtajos)}>
        {MARCA}Atajos de teclado
      </button>
    </MenuFlotante>
  )
}

// ID es el área de marketing.
const INFORMES: Array<[string, AreaInforme[]]> = [
  ['Informe completo', []], ['Informe ID (marketing)', ['ID']], ['Informe CCA y BIDATA', ['CCA', 'BIDATA']],
]

/** Menú de descarga: los tres informes del packing (las fotos van sin recomprimir). */
export function MenuDescargar({ abierto, onCambiar, onInforme }: {
  abierto: boolean; onCambiar: (abierto: boolean) => void; onInforme: (areas: AreaInforme[]) => void
}) {
  return (
    <MenuFlotante abierto={abierto} onCambiar={onCambiar} etiqueta="Descargar PDF" icono="descargar">
      {INFORMES.map(([texto, areas]) => (
        <button key={texto} type="button" role="menuitem" className={CLASE_ITEM_MENU} onClick={() => { onCambiar(false); onInforme(areas) }}>
          {MARCA}{texto}
        </button>
      ))}
    </MenuFlotante>
  )
}

/** Buscar en el packing (Ctrl+F propio): resalta y salta entre las hojas que
 * coinciden -- la coincidencia es la de la grilla normal (SKU, modelo o
 * descripción, sin mayúsculas ni tildes). */
export function BuscadorVisor({ termino, onTermino, cantidad, cursor, onAvanzar, onCerrar, inputRef }: {
  termino: string; onTermino: (termino: string) => void
  cantidad: number; cursor: number; onAvanzar: (paso: 1 | -1) => void; onCerrar: () => void
  inputRef: RefObject<HTMLInputElement | null>
}) {
  useEffect(() => { inputRef.current?.focus() }, [inputRef])
  return (
    <div
      role="search"
      className="flotante visor-oscuro visor-no-imprimir absolute right-2 top-2 z-20 flex max-w-[calc(100%-1rem)] items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1 text-sm text-[var(--color-text)] shadow-lg"
    >
      <input
        ref={inputRef} type="text" inputMode="search" aria-label="Buscar en el packing"
        placeholder="SKU, modelo o descripción" value={termino}
        onChange={(e) => onTermino(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') { e.preventDefault(); onCerrar() }
          else if (e.key === 'Enter') { e.preventDefault(); onAvanzar(e.shiftKey ? -1 : 1) }
          else if (e.key === 'ArrowDown') { e.preventDefault(); onAvanzar(1) }
          else if (e.key === 'ArrowUp') { e.preventDefault(); onAvanzar(-1) }
        }}
        className="input-field w-28 min-w-0 sm:w-64"
      />
      <span role="status" className="min-w-[4.25rem] text-center text-xs tabular-nums text-[var(--color-text-muted)]">
        {termino.trim() ? (cantidad === 0 ? 'Sin resultados' : `${cursor + 1} de ${cantidad}`) : ''}
      </span>
      <button type="button" className="btn-secondary" aria-label="Coincidencia anterior" disabled={cantidad === 0} onClick={() => onAvanzar(-1)}>↑</button>
      <button type="button" className="btn-secondary" aria-label="Coincidencia siguiente" disabled={cantidad === 0} onClick={() => onAvanzar(1)}>↓</button>
      <button type="button" className="btn-secondary" aria-label="Cerrar búsqueda" onClick={onCerrar}>✕</button>
    </div>
  )
}

const ATAJOS: Array<[string, string]> = [
  ['← / PgUp', 'Página (o modelo) anterior'],
  ['→ / PgDn', 'Página (o modelo) siguiente'],
  ['Inicio / Fin', 'Primera / última'],
  ['Enter', 'Abrir el modelo de la página actual'],
  ['Esc', 'Volver a las páginas'],
  ['Ctrl + rueda', 'Acercar / alejar'],
  ['Ctrl + + / Ctrl + −', 'Acercar / alejar'],
  ['Ctrl + 0', 'Zoom 100 %'],
  ['Ctrl + F', 'Buscar (Enter / ↓ siguiente, Shift + Enter / ↑ anterior)'],
]

export function AtajosDialog({ onCerrar }: { onCerrar: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref, onCerrar)
  return (
    <div
      ref={ref} role="dialog" aria-modal="true" aria-label="Atajos de teclado"
      className="visor-oscuro fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      onClick={onCerrar}
    >
      <div className="card-surface modal-enter flex w-full max-w-sm flex-col gap-3 text-[var(--color-text)]" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-base font-semibold">Atajos de teclado</h2>
        <dl className="flex flex-col gap-2 text-sm">
          {ATAJOS.map(([tecla, accion]) => (
            <div key={tecla} className="flex items-baseline justify-between gap-3">
              <dt className="font-mono text-xs">{tecla}</dt>
              <dd className="text-right text-[var(--color-text-muted)]">{accion}</dd>
            </div>
          ))}
        </dl>
        <button type="button" className="btn-secondary self-end" onClick={onCerrar}>Cerrar</button>
      </div>
    </div>
  )
}
