// Fase 7 (2026-09-23): grilla del catálogo de un packing, extraída de
// FotosFuentesPage.tsx para que la use TANTO la pantalla normal
// (SelectorPacking, dentro de AppShell) COMO la plantilla en ventana propia
// (FotosFuentesPlantillaPage, sin AppShell, más columnas) -- misma consulta,
// mismas tarjetas, sin duplicar la lógica de fetch/error/resumen.
import { useState, type CSSProperties } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { ImagePreview } from '../../components/images/ImagePreview'
import { CODIGO_PACKING_SIN_NEW, PackingSinNewBanner } from '../togroup-pipeline/togroupPipelineShared'
import { ApiClientError } from '../../api/client'
import { coincideBusqueda } from './busquedaCatalogo'

// Fase 5: color de borde por `estado`, reusa los 3 modificadores de
// `.card-surface` (mismos tokens que el resto de la app).
const CLASE_POR_ESTADO: Record<TarjetaCatalogo['estado'], string> = {
  rojo: 'card-surface--error',
  verde: 'card-surface--success',
  ambar: 'card-surface--warning',
}

// Fase 7: franja de texto arriba de la tarjeta con el estado en palabras --
// el color del borde nunca alcanza solo para accesibilidad. Mismo par de
// tokens texto/fondo que ya usan los chips de observaciones (contraste ya
// resuelto en los dos temas).
const FRANJA_POR_ESTADO: Record<TarjetaCatalogo['estado'], { texto: string; clase: string }> = {
  rojo: { texto: 'SIN FUENTES', clase: 'bg-[var(--color-danger-bg)] text-[var(--color-danger)]' },
  ambar: { texto: 'PARCIAL', clase: 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]' },
  verde: { texto: 'LISTO', clase: 'bg-[var(--color-success-bg)] text-[var(--color-success)]' },
}

/** Fase 5: mesa de revisión de calidad -- Referencia (SAFARI/AUTOPARTES por
 * SKU, Fase 7) al lado de Llegó (BIGDATA de ESTE packing, nueva), mismo
 * alto, sin recortar. Tocar una imagen abre la vista grande; tocar el resto
 * de la tarjeta abre CapturaPanel -- dos botones de imagen + un botón de
 * datos, nunca un botón anidado dentro de otro. */
export function TarjetaComparacion({ t, prefijo, numero, mostrarBadgeNew, onAbrir, onVerGrande, altoImagen = 'h-32', cargaInmediata = false }: {
  t: TarjetaCatalogo; prefijo: string; numero: string; mostrarBadgeNew: boolean
  onAbrir: (modelo: string) => void
  onVerGrande: (srcGrande: string, srcChica: string, srcOriginal?: string, nombre?: string) => void
  /** Clase de alto de las dos fotos -- la hoja del visor en ventana propia
   * (FotosFuentesPlantillaPage) las agranda; la grilla normal usa el valor
   * por defecto. */
  altoImagen?: string
  /** Visor en ventana propia: las miniaturas pesan 10-25 KB, así que se piden todas de entrada
   * en vez de esperar a que la hoja esté casi a la vista (con scroll+zoom se veía el hueco vacío). */
  cargaInmediata?: boolean
}) {
  const referenciaChica = api.fotoReferenciaUrl(t.modelo, false, t.referencia_v)
  const llegadaChica = api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, false, t.llegada_v)
  const franja = FRANJA_POR_ESTADO[t.estado]
  return (
    <div className={`card-surface tarjeta-fuente flex flex-col gap-2 p-2 ${CLASE_POR_ESTADO[t.estado]}`}>
      <p className={`tarjeta-fuente__franja ${franja.clase}`}>{franja.texto}</p>
      {/* Sin foto de referencia solo se muestra "Llegó", a todo el ancho. */}
      <div className={`grid gap-2 ${t.tiene_referencia ? 'grid-cols-2' : 'grid-cols-1'}`}>
        {t.tiene_referencia && (
          <button
            type="button" className="flex flex-col gap-1"
            onClick={() => onVerGrande(
              api.fotoReferenciaUrl(t.modelo, true, t.referencia_v), referenciaChica,
              api.fotoReferenciaUrl(t.modelo, false, t.referencia_v, true), `${t.modelo}_referencia`,
            )}
          >
            <span className="text-xs text-[var(--color-text-muted)]">Referencia</span>
            <img
              src={referenciaChica} alt=""
              loading={cargaInmediata ? 'eager' : 'lazy'} decoding="async"
              className={`${altoImagen} w-full rounded bg-[var(--color-neutral-bg)] object-contain`}
            />
          </button>
        )}
        <button
          type="button" className="flex flex-col gap-1" disabled={!t.tiene_llegada}
          onClick={() => onVerGrande(
            api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, true, t.llegada_v), llegadaChica,
            api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, false, t.llegada_v, true), `${t.modelo}_llego.jpg`,
          )}
        >
          <span className="text-xs text-[var(--color-text-muted)]">Llegó</span>
          {t.tiene_llegada ? (
            <img
              src={llegadaChica} alt=""
              loading={cargaInmediata ? 'eager' : 'lazy'} decoding="async"
              className={`${altoImagen} w-full rounded bg-[var(--color-neutral-bg)] object-contain`}
            />
          ) : (
            <div className={`flex ${altoImagen} w-full items-center justify-center rounded bg-[var(--color-neutral-bg)] text-xs text-[var(--color-text-muted)]`}>
              sin foto
            </div>
          )}
        </button>
      </div>
      <button type="button" className="flex flex-col gap-1 text-left" onClick={() => onAbrir(t.modelo)}>
        <p className="text-base font-semibold">
          {t.modelo}
          {mostrarBadgeNew && t.es_new && (
            <span className="ml-2 rounded-full bg-[var(--color-info-bg)] px-2 py-0.5 align-middle text-xs font-medium text-[var(--color-info)]">
              NEW
            </span>
          )}
        </p>
        {t.descripcion && <p className="line-clamp-1 text-sm text-[var(--color-text-muted)]">{t.descripcion}</p>}
        <div className="flex flex-wrap items-center gap-x-3 text-xs text-[var(--color-text-muted)]">
          {t.sku && <span>SKU {t.sku}</span>}
          <span>MAN {t.man} · ESPEC {t.espec} · ALLI {t.alli}</span>
          {t.excel_row === null && <span className="text-[var(--color-warning)]">Sin fila en ZK</span>}
        </div>
        {t.observaciones.chips.length > 0 && (
          <div className="flex flex-wrap gap-1 pt-1">
            {t.observaciones.chips.map((chip) => (
              <span
                key={chip}
                className="rounded-full bg-[var(--color-warning-bg)] px-2 py-0.5 text-xs font-medium text-[var(--color-warning)]"
              >
                {chip}
              </span>
            ))}
          </div>
        )}
      </button>
    </div>
  )
}

/** Fase 6: segmentado "Solo nuevos"/"Todos" -- mismo patrón de chip
 * (`btn-secondary` + fondo activo) que el resto de esta pantalla. Extraído
 * en Fase 7 para que la plantilla lo pueda ubicar en su barra pegajosa,
 * separado de la grilla (que sí sigue viviendo en `CatalogoPackingGrid`). */
export function FiltroSoloNuevosTabs({ todos, onChange }: { todos: boolean; onChange: (todos: boolean) => void }) {
  return (
    <div className="flex gap-2" role="tablist" aria-label="Filtro de modelos">
      <button
        type="button" role="tab" aria-selected={!todos}
        className={`btn-secondary ${!todos ? 'bg-[var(--color-info-bg)]' : ''}`}
        onClick={() => onChange(false)}
      >
        Solo nuevos
      </button>
      <button
        type="button" role="tab" aria-selected={todos}
        className={`btn-secondary ${todos ? 'bg-[var(--color-info-bg)]' : ''}`}
        onClick={() => onChange(true)}
      >
        Todos
      </button>
    </div>
  )
}

const GRID_CLASE_POR_DEFECTO = 'grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3'

/** Error de carga del catálogo + "Ver Todos" -- compartido por la grilla y
 * el visor en ventana propia (misma decisión sobre PACKING_SIN_NEW). */
export function CatalogoErrorBlock({ error, sinNew, todos, onRetry, onVerTodos }: {
  error: unknown; sinNew: boolean; todos: boolean; onRetry: () => void; onVerTodos: (todos: boolean) => void
}) {
  return (
    <div className="flex flex-col gap-2">
      {sinNew ? <PackingSinNewBanner /> : <ErrorBanner error={error} onRetry={onRetry} />}
      {/* Cambiar a "Todos" nunca empeora estas 3 fallas (número
       * inexistente/prefijo no coincide siguen fallando igual) y
       * resuelve la 4ª (sin ningún item NEW hoy, o sin columna NEW) --
       * más simple que distinguir el motivo exacto acá. */}
      {!todos && (
        <button type="button" className="btn-secondary self-start" onClick={() => onVerTodos(true)}>
          Ver Todos
        </button>
      )}
    </div>
  )
}

/** Datos + grilla del catálogo de un packing (sin la barra de filtro, ver
 * `FiltroSoloNuevosTabs` -- así la plantilla la puede poner en su barra
 * pegajosa mientras esto scrollea debajo). `gridClassName`: la plantilla usa
 * más columnas (más ancho disponible en ventana propia). */
export function CatalogoPackingGrid({
  prefijo, numero, todos, onAbrir, onVerTodos, gridClassName = GRID_CLASE_POR_DEFECTO, gridStyle, mostrarResumen = true,
}: {
  prefijo: string; numero: string; todos: boolean
  onAbrir: (modelo: string) => void
  /** Botón "Ver Todos" en el banner de error cuando `!todos` -- ver comentario abajo. */
  onVerTodos: (todos: boolean) => void
  gridClassName?: string
  /** Tanda D: la plantilla arma `grid-template-columns` a mano (columnas por
   * zoom, ver FotosFuentesPlantillaPage.tsx) -- `gridClassName` ahí solo
   * aporta `display:grid` + `gap`, sin los cortes fijos de Tailwind. */
  gridStyle?: CSSProperties
  /** La plantilla (Fase 7) muestra el resumen en su barra pegajosa en vez de
   * acá (mismo `useResumenCatalogo`, misma queryKey -- sin pedido doble). */
  mostrarResumen?: boolean
}) {
  const [vistaPrevia, setVistaPrevia] = useState<{ grande: string; chica: string; original?: string; nombre?: string } | null>(null)
  const [busqueda, setBusqueda] = useState('')
  const catalogo = useQuery({
    queryKey: ['fotos-fuentes-catalogo-packing', prefijo, numero, todos],
    queryFn: () => api.catalogoPacking(prefijo, Number(numero), todos),
  })
  const sinNew = catalogo.error instanceof ApiClientError && catalogo.error.codigo === CODIGO_PACKING_SIN_NEW

  const tarjetas = catalogo.data?.tarjetas ?? []
  // El resumen (listos/parciales/sin fuentes) siempre describe el packing
  // completo, no el filtro de búsqueda -- por eso se calcula sobre
  // `tarjetas`, nunca sobre `tarjetasFiltradas`.
  const listos = tarjetas.filter((t) => t.estado === 'verde').length
  const parciales = tarjetas.filter((t) => t.estado === 'ambar').length
  const sinFuentes = tarjetas.filter((t) => t.estado === 'rojo').length
  const tarjetasFiltradas = tarjetas.filter((t) => coincideBusqueda(t, busqueda))

  return (
    <div className="flex flex-col gap-3">
      {catalogo.isLoading && <LoadingBlock label="Buscando modelos…" />}
      {catalogo.data && tarjetas.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <input
            type="search"
            value={busqueda}
            onChange={(e) => setBusqueda(e.target.value)}
            placeholder="Buscar por SKU, modelo o descripción…"
            aria-label="Buscar en el catálogo"
            className="input-field w-full text-base sm:max-w-xs"
          />
          {mostrarResumen && (
            <p className="text-sm text-[var(--color-text-muted)]">
              {listos} listos · {parciales} parciales · {sinFuentes} sin fuentes
            </p>
          )}
        </div>
      )}
      {catalogo.error && (
        <CatalogoErrorBlock error={catalogo.error} sinNew={sinNew} todos={todos} onRetry={() => catalogo.refetch()} onVerTodos={onVerTodos} />
      )}
      {catalogo.data && (
        tarjetas.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">
            {todos ? 'Sin modelos en este packing.' : 'Sin modelos NEW en este packing.'}
          </p>
        ) : tarjetasFiltradas.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">Sin resultados para "{busqueda}".</p>
        ) : (
          <div className={gridClassName} style={gridStyle}>
            {tarjetasFiltradas.map((t) => (
              <TarjetaComparacion
                key={t.modelo} t={t} prefijo={prefijo} numero={numero} mostrarBadgeNew={todos}
                onAbrir={onAbrir}
                onVerGrande={(grande, chica, original, nombre) => setVistaPrevia({ grande, chica, original, nombre })}
              />
            ))}
          </div>
        )
      )}
      {vistaPrevia && (
        <ImagePreview
          src={vistaPrevia.grande} srcInicial={vistaPrevia.chica} srcOriginal={vistaPrevia.original} nombre={vistaPrevia.nombre}
          onCerrar={() => setVistaPrevia(null)}
        />
      )}
    </div>
  )
}

/** Resumen liviano (listos/parciales/sin fuentes) para la barra pegajosa de
 * la plantilla -- misma queryKey que `CatalogoPackingGrid` de abajo, así que
 * React Query deduplica: nunca dos pedidos de red por el mismo catálogo.
 * `modelos` (Tanda D): orden real del catálogo, para el indicador "N de M" y
 * las flechas anterior/siguiente con un modelo abierto -- SIN el filtro de
 * búsqueda de la grilla (ese vive dentro de `CatalogoPackingGrid`, no acá):
 * las flechas navegan el packing completo (NEW o todos, según `todos`),
 * nunca un subconjunto que puede cambiar mientras se escribe. */
export function useResumenCatalogo(prefijo: string, numero: string, todos: boolean) {
  const catalogo = useQuery({
    queryKey: ['fotos-fuentes-catalogo-packing', prefijo, numero, todos],
    queryFn: () => api.catalogoPacking(prefijo, Number(numero), todos),
  })
  const tarjetas = catalogo.data?.tarjetas ?? []
  return {
    listos: tarjetas.filter((t) => t.estado === 'verde').length,
    parciales: tarjetas.filter((t) => t.estado === 'ambar').length,
    sinFuentes: tarjetas.filter((t) => t.estado === 'rojo').length,
    total: tarjetas.length,
    modelos: tarjetas.map((t) => t.modelo),
    /** Visor en ventana propia: pinta una hoja por tarjeta y maneja su
     * propio estado de carga/error con `CatalogoErrorBlock`. */
    tarjetas,
    catalogo,
    sinNew: catalogo.error instanceof ApiClientError && catalogo.error.codigo === CODIGO_PACKING_SIN_NEW,
  }
}
