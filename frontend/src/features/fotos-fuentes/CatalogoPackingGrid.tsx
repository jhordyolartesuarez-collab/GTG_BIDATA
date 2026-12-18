// Fase 7 (2026-09-23): grilla del catálogo de un packing, extraída de
// FotosFuentesPage.tsx para que la use TANTO la pantalla normal
// (SelectorPacking, dentro de AppShell) COMO la plantilla en ventana propia
// (FotosFuentesPlantillaPage, sin AppShell, más columnas) -- misma consulta,
// mismas tarjetas, sin duplicar la lógica de fetch/error/resumen.
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { ListaViva } from '../../components/common/ListaViva'
import { ErrorBanner, ImagenCargando, LoadingBlock } from '../../components/feedback/StateViews'
import { VisorImagen, type ItemVisor } from '../../components/images/VisorImagen'
import { ZonasPaso } from '../../components/images/ZonasPaso'
import { CODIGO_PACKING_SIN_NEW, PackingSinNewBanner } from '../togroup-pipeline/togroupPipelineShared'
import { ApiClientError } from '../../api/client'
import { coincideBusqueda, pasaHojas, tieneObservacion, TEXTO_HOJAS, type FiltroHojas } from './busquedaCatalogo'
import { usePackingEnVivo } from './usePackingEnVivo'
import { MiniaturaFicha } from './FichaPacking'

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

/** Pasarela de fotos de una mitad de la tarjeta (Referencia o Llegó): muestra una, con flechas
 * y deslizar con el dedo para ver todas SIN abrir la vista detallada; tocar la foto la agranda.
 * Con una sola foto (o ninguna) se ve igual que siempre. */
function Pasarela({ titulo, total, urlChica, onAbrir, altoImagen, cargaInmediata }: {
  titulo: string; total: number
  urlChica: (i: number) => string
  onAbrir: (i: number) => void
  altoImagen: string; cargaInmediata: boolean
}) {
  const [i, setI] = useState(0)
  const [toqueX, setToqueX] = useState<number | null>(null)
  const actual = total > 0 ? Math.min(i, total - 1) : 0
  const mover = (d: number) => setI((total + actual + d) % total)
  // Con varias fotos, la siguiente se pide de antemano para que pasar de foto sea instantáneo.
  useEffect(() => {
    if (total > 1) new Image().src = urlChica((actual + 1) % total)
  }, [actual, total, urlChica])
  return (
    <div className="relative">
      <button
        type="button" className="flex w-full flex-col gap-1" disabled={total === 0}
        onClick={() => onAbrir(actual)}
        onTouchStart={(e) => setToqueX(e.touches[0]?.clientX ?? null)}
        onTouchEnd={(e) => {
          const fin = e.changedTouches[0]?.clientX
          if (toqueX !== null && fin !== undefined && total > 1 && Math.abs(fin - toqueX) > 40) mover(fin < toqueX ? 1 : -1)
          setToqueX(null)
        }}
      >
        <span className="text-xs text-[var(--color-text-muted)]">
          {titulo}{total > 1 && <span className="ml-1 font-medium">{actual + 1}/{total}</span>}
        </span>
        {total > 0 ? (
          <ImagenCargando
            src={urlChica(actual)} alt="" loading={cargaInmediata ? 'eager' : 'lazy'} decoding="async"
            className={`${altoImagen} w-full rounded bg-[var(--color-neutral-bg)] object-contain`}
          />
        ) : (
          <div className={`flex ${altoImagen} w-full items-center justify-center rounded bg-[var(--color-neutral-bg)] text-xs text-[var(--color-text-muted)]`}>
            sin foto
          </div>
        )}
      </button>
      {/* Sobre la foto (debajo del título): los cuartos de los lados pasan, el centro la agranda. */}
      {total > 1 && <ZonasPaso onMover={mover} etiqueta={`${titulo}: foto`} className="top-5 bottom-0" />}
    </div>
  )
}

/** Vista del sistema (pedido de Jhordy, 2026-12-18): la franja dice si ya se revisó, como el sello de la ventana
 * propia -- pendiente hasta que se guarda sin observaciones o con observación. Antes decía «LISTO» con 3 fotos y
 * no se veía qué faltaba revisar. Las fotos siguen en la fila MAN · ESPEC · ALLI · VID. */
const FRANJA_POR_REVISION = {
  CONFORME: { texto: '✓ SIN OBSERVACIONES', clase: 'bg-[var(--color-success-bg)] text-[var(--color-success)]', borde: 'card-surface--success' },
  OBSERVACION: { texto: '⚠ CON OBSERVACIÓN', clase: 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]', borde: 'card-surface--warning' },
  PENDIENTE: { texto: 'PENDIENTE DE REVISIÓN', clase: 'bg-[var(--color-neutral-bg)] text-[var(--color-text-muted)]', borde: '' },
}

/** «Diferencia de Diseño (ID)» → «ID»: el área que tiene que resolverlo. */
const areaDeChip = (chip: string) => /\(([^)]+)\)$/.exec(chip)?.[1] ?? chip

/** Evidencia de la observación a la vista en la tarjeta: cuántas fotos y videos, de qué área, lo que escribió
 * quien revisó (el detalle de cada motivo y la nota, como en la hoja) y las fotos mismas (tocar una abre el visor
 * con todas), sin entrar al modelo. */
function EvidenciaObservacion({ t, prefijo, numero, onVerGrande }: {
  t: TarjetaCatalogo; prefijo: string; numero: string
  onVerGrande: (items: ItemVisor[], inicio: number) => void
}) {
  const evidencia = t.evidencia
  const params = { modo: 'packing', prefijo, numero: Number(numero) } as const
  const items: ItemVisor[] = (evidencia?.versiones ?? []).map((v, i) => ({
    src: api.fotoOriginalUrl(params, t.modelo, 'OBS', i, v), srcInicial: api.miniaturaUrl(params, t.modelo, 'OBS', i, v),
    nombre: `${t.modelo}_evidencia_${i + 1}.jpg`,
  }))
  const o = t.observaciones
  const areas = [...new Set(o.chips.map(areaDeChip))]
  const conDetalle = o.chips.filter((c) => o.detalles?.[c])
  const sinFotos = evidencia !== undefined && items.length === 0
  return (
    <div className={`flex flex-col gap-1 rounded border p-1.5 text-xs ${sinFotos
      ? 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
      : 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]'}`}
    >
      <p className="font-semibold">
        {/* Un backend sin reiniciar no manda la evidencia: entonces solo se marca la observación. */}
        {evidencia ? `⚠ EVIDENCIA ${items.length} 📷${evidencia.videos ? ` · ${evidencia.videos} 🎥` : ''}` : '⚠ OBSERVACIÓN'}
        {areas.length > 0 && ` · ${areas.join(' · ')}`}
      </p>
      {(conDetalle.length > 0 || o.texto) && (
        <div className="break-words text-[var(--color-text)]">
          {conDetalle.map((c) => <p key={c}><span className="font-medium">{c}:</span> {o.detalles?.[c]}</p>)}
          {o.texto && <p className="whitespace-pre-wrap">{o.texto}</p>}
        </div>
      )}
      {items.length > 0 && (
        <div className="flex gap-1">
          {items.slice(0, 4).map((item, i) => (
            <button
              key={item.src} type="button" aria-label={`Evidencia ${i + 1} de ${items.length}`} onClick={() => onVerGrande(items, i)}
              className="relative h-14 w-14 shrink-0 overflow-hidden rounded bg-[var(--color-neutral-bg)]"
            >
              <ImagenCargando src={item.srcInicial!} alt="" loading="lazy" decoding="async" className="h-full w-full object-cover" />
              {i === 3 && items.length > 4 && (
                <span className="absolute inset-0 flex items-center justify-center bg-black/55 text-sm font-semibold text-white">
                  +{items.length - 4}
                </span>
              )}
            </button>
          ))}
        </div>
      )}
      {sinFotos && <p>Sin fotos de evidencia{evidencia.videos ? ' (solo video)' : ''}</p>}
    </div>
  )
}

/** Fase 5: mesa de revisión de calidad -- Referencia (SAFARI/AUTOPARTES por
 * SKU, Fase 7) al lado de Llegó (BIGDATA de ESTE packing, nueva), mismo
 * alto, sin recortar. Tocar una imagen abre la vista grande con TODAS las fotos
 * del modelo (Referencia y Llegó, se pasa con flechas o deslizando); tocar el resto
 * de la tarjeta abre CapturaPanel -- dos botones de imagen + un botón de
 * datos, nunca un botón anidado dentro de otro. */
export function TarjetaComparacion({ t, prefijo, numero, mostrarBadgeNew, onAbrir, onVerGrande, altoImagen = 'h-32', cargaInmediata = false, revisando = [], mostrarVeredicto = true }: {
  t: TarjetaCatalogo; prefijo: string; numero: string; mostrarBadgeNew: boolean
  /** Sin `onAbrir` (rol de solo lectura) la tarjeta no abre la captura. */
  onAbrir?: (modelo: string) => void
  onVerGrande: (items: ItemVisor[], inicio: number) => void
  /** Clase de alto de las dos fotos -- la hoja del visor en ventana propia
   * (FotosFuentesPlantillaPage) las agranda; la grilla normal usa el valor
   * por defecto. */
  altoImagen?: string
  /** Visor en ventana propia: las miniaturas pesan 10-25 KB, así que se piden todas de entrada
   * en vez de esperar a que la hoja esté casi a la vista (con scroll+zoom se veía el hueco vacío). */
  cargaInmediata?: boolean
  /** Otros usuarios con este modelo abierto ahora (tiempo real). */
  revisando?: string[]
  /** La hoja del visor ya pinta su propio sello de veredicto: ahí se apaga. */
  mostrarVeredicto?: boolean
}) {
  const veredicto = t.observaciones.veredicto
  const revision = FRANJA_POR_REVISION[veredicto ?? 'PENDIENTE']
  // La hoja de la ventana propia pinta su propio sello: ahí la franja sigue contando las fotos.
  const franja = mostrarVeredicto
    ? { texto: `${revision.texto}${!veredicto && t.estado === 'rojo' ? ' · SIN FUENTES' : ''}`, clase: revision.clase }
    : FRANJA_POR_ESTADO[t.estado]
  const borde = mostrarVeredicto ? revision.borde : CLASE_POR_ESTADO[t.estado]
  // Un backend sin reiniciar no manda las listas: entonces hay a lo sumo la foto de siempre.
  const totalReferencia = t.referencia_vs?.length ?? (t.tiene_referencia ? 1 : 0)
  const totalLlegada = t.llegada_vs?.length ?? (t.tiene_llegada ? 1 : 0)
  const versionReferencia = (i: number) => t.referencia_vs?.[i] ?? (i === 0 ? t.referencia_v : null)
  const versionLlegada = (i: number) => t.llegada_vs?.[i] ?? (i === 0 ? t.llegada_v : null)
  const referenciaChica = (i: number) => api.fotoReferenciaUrl(t.modelo, false, versionReferencia(i), false, i)
  const llegadaChica = (i: number) => api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, false, versionLlegada(i), false, i)
  // Todas las fotos del modelo en una sola lista para el visor: primero Referencia, luego Llegó.
  const items: ItemVisor[] = [
    ...Array.from({ length: totalReferencia }, (_, i) => ({
      src: api.fotoReferenciaUrl(t.modelo, true, versionReferencia(i), false, i), srcInicial: referenciaChica(i),
      srcOriginal: api.fotoReferenciaUrl(t.modelo, false, versionReferencia(i), true, i),
      nombre: `${t.modelo}_referencia${i > 0 ? `_${i + 1}` : ''}`,
    })),
    ...Array.from({ length: totalLlegada }, (_, i) => ({
      src: api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, true, versionLlegada(i), false, i), srcInicial: llegadaChica(i),
      srcOriginal: api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, false, versionLlegada(i), true, i),
      nombre: `${t.modelo}_llego${i > 0 ? `_${i + 1}` : ''}.jpg`,
    })),
  ]
  return (
    <div className={`card-surface tarjeta-fuente flex flex-col gap-2 p-2 ${borde}`}>
      <p className={`tarjeta-fuente__franja ${franja.clase}`}>{franja.texto}</p>
      {/* Sin foto de referencia: "Llegó" y la ficha, nada más. */}
      <div className={`grid gap-2 ${totalReferencia > 0 ? 'grid-cols-3' : 'grid-cols-2'}`}>
        {totalReferencia > 0 && (
          <Pasarela
            titulo="Referencia" total={totalReferencia} urlChica={referenciaChica}
            altoImagen={altoImagen} cargaInmediata={cargaInmediata}
            onAbrir={(i) => onVerGrande(items, i)}
          />
        )}
        <Pasarela
          titulo="Llegó" total={totalLlegada} urlChica={llegadaChica}
          altoImagen={altoImagen} cargaInmediata={cargaInmediata}
          onAbrir={(i) => onVerGrande(items, totalReferencia + i)}
        />
        <MiniaturaFicha modelo={t.modelo} esNew={t.es_new} altoImagen={altoImagen} />
      </div>
      {revisando.length > 0 && (
        <p className="rounded bg-[var(--color-info-bg)] px-2 py-1 text-xs font-medium text-[var(--color-info)]" role="status">
          👁 Revisando ahora: {revisando.join(', ')}
        </p>
      )}
      {mostrarVeredicto && veredicto && t.observaciones.revisado_por && (
        <p className="text-xs text-[var(--color-text-muted)]">Revisó {t.observaciones.revisado_por}</p>
      )}
      <Abrible onAbrir={onAbrir && (() => onAbrir(t.modelo))}>
        <p className="text-base font-semibold">
          {t.modelo}
          {mostrarBadgeNew && t.es_new && (
            <span className="ml-2 rounded-full bg-[var(--color-info-bg)] px-2 py-0.5 align-middle text-xs font-medium text-[var(--color-info)]">
              NEW
            </span>
          )}
          {(t.medidas?.cajas?.length ?? 0) > 1 && (
            <span className="ml-2 whitespace-nowrap rounded-full bg-[var(--color-warning-bg)] px-2 py-0.5 align-middle text-xs font-medium text-[var(--color-warning)]">
              📦 {t.medidas!.cajas!.length} cajas
            </span>
          )}
        </p>
        {t.descripcion && <p className="break-words text-sm text-[var(--color-text-muted)]">{t.descripcion}</p>}
        <div className="flex flex-wrap items-center gap-x-3 text-xs text-[var(--color-text-muted)]">
          {t.sku && <span>SKU {t.sku}</span>}
          <span>MAN {t.man} · ESPEC {t.espec} · ALLI {t.alli} · VID {t.video ?? 0}</span>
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
      </Abrible>
      {(veredicto === 'OBSERVACION' || t.observaciones.chips.length > 0) && (
        <EvidenciaObservacion t={t} prefijo={prefijo} numero={numero} onVerGrande={onVerGrande} />
      )}
    </div>
  )
}

/** Mismo contenido con o sin botón: sin `onAbrir` es solo para mirar. */
function Abrible({ onAbrir, children }: { onAbrir?: () => void; children: ReactNode }) {
  return onAbrir
    ? <button type="button" className="flex flex-col gap-1 text-left" onClick={onAbrir}>{children}</button>
    : <div className="flex flex-col gap-1">{children}</div>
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

/** Repuestos (2026-10-19): los revisa importaciones, no calidad -- fuera del visor salvo "Incluir repuestos". */
function quitarRepuestos(tarjetas: TarjetaCatalogo[], repuestos: api.Repuestos) {
  if (repuestos === 'solo') return tarjetas.filter((t) => t.es_repuesto)
  return repuestos ? tarjetas : tarjetas.filter((t) => !t.es_repuesto)
}

const ACTIVO = 'bg-[var(--color-info-bg)]'

/** Los mismos filtros que el menú ⋮ de la ventana propia (pedido de Jhordy, 2026-12-18): qué hojas y los repuestos. */
function FiltrosHojas({ hojas, onHojas, pendientes, conObservacion, repuestos, cantidadRepuestos, onRepuestos }: {
  hojas: FiltroHojas; onHojas: (hojas: FiltroHojas) => void; pendientes: number; conObservacion: number
  repuestos: api.Repuestos; cantidadRepuestos: number; onRepuestos?: (repuestos: api.Repuestos) => void
}) {
  const cuantas = { todas: null, pendientes, observaciones: conObservacion }
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Filtros del packing">
      {(Object.keys(TEXTO_HOJAS) as FiltroHojas[]).map((valor) => (
        <button
          key={valor} type="button" aria-pressed={hojas === valor} onClick={() => onHojas(valor)}
          className={`btn-secondary ${hojas !== valor ? '' : valor === 'observaciones' ? 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]' : ACTIVO}`}
        >
          {valor === 'observaciones' && '⚠ '}{TEXTO_HOJAS[valor]}{cuantas[valor] !== null && ` (${cuantas[valor]})`}
        </button>
      ))}
      {/* Solo si el packing tiene repuestos. */}
      {onRepuestos && cantidadRepuestos > 0 && (['incluir', 'solo'] as const).map((cual) => {
        const valor = cual === 'solo' ? 'solo' : true
        return (
          <button
            key={cual} type="button" aria-pressed={repuestos === valor} className={`btn-secondary ${repuestos === valor ? ACTIVO : ''}`}
            onClick={() => onRepuestos(repuestos === valor ? false : valor)}
          >
            {cual === 'solo' ? 'Solo repuestos' : 'Incluir repuestos'} ({cantidadRepuestos})
          </button>
        )
      })}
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
  repuestos = false, onRepuestos, hojas = 'todas', onHojas,
}: {
  prefijo: string; numero: string; todos: boolean
  repuestos?: api.Repuestos; onRepuestos?: (repuestos: api.Repuestos) => void
  /** Qué hojas se ven; sin `onHojas` no se ofrece cambiarlo. */
  hojas?: FiltroHojas; onHojas?: (hojas: FiltroHojas) => void
  onAbrir?: (modelo: string) => void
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
  const [vistaPrevia, setVistaPrevia] = useState<{ items: ItemVisor[]; inicio: number } | null>(null)
  const [busqueda, setBusqueda] = useState('')
  const catalogo = useQuery({
    queryKey: ['fotos-fuentes-catalogo-packing', prefijo, numero, todos],
    queryFn: () => api.catalogoPacking(prefijo, Number(numero), todos),
  })
  const sinNew = catalogo.error instanceof ApiClientError && catalogo.error.codigo === CODIGO_PACKING_SIN_NEW
  // Lo que hacen los demás se ve solo: refresca el catálogo si cambió y marca quién revisa qué.
  const revisando = usePackingEnVivo(prefijo, numero)

  const todasLasTarjetas = catalogo.data?.tarjetas ?? []
  const cantidadRepuestos = todasLasTarjetas.filter((t) => t.es_repuesto).length
  const tarjetas = quitarRepuestos(todasLasTarjetas, repuestos)
  // El resumen (listos/parciales/sin fuentes) siempre describe el packing
  // completo, no el filtro de búsqueda -- por eso se calcula sobre
  // `tarjetas`, nunca sobre `tarjetasFiltradas`.
  const listos = tarjetas.filter((t) => t.estado === 'verde').length
  const parciales = tarjetas.filter((t) => t.estado === 'ambar').length
  const sinFuentes = tarjetas.filter((t) => t.estado === 'rojo').length
  const conObservacion = tarjetas.filter(tieneObservacion).length
  const pendientes = tarjetas.filter((t) => !t.observaciones.veredicto).length
  const tarjetasFiltradas = tarjetas.filter((t) => pasaHojas(t, hojas) && coincideBusqueda(t, busqueda))

  return (
    <div className="flex flex-col gap-3">
      {catalogo.isLoading && <LoadingBlock label="Buscando modelos…" />}
      {catalogo.data && todasLasTarjetas.length > 0 && (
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
            // Como la ventana propia: lo que importa es cuántos faltan revisar; el desglose de fotos, en pantallas anchas.
            <p className="text-sm text-[var(--color-text-muted)]">
              <span className="font-medium text-[var(--color-text)]">{tarjetas.length - pendientes} de {tarjetas.length} revisados</span>
              <span className="hidden sm:inline">{' · '}{listos} listos · {parciales} parciales · {sinFuentes} sin fuentes</span>
            </p>
          )}
          {onHojas && (
            <FiltrosHojas
              hojas={hojas} onHojas={onHojas} pendientes={pendientes} conObservacion={conObservacion}
              repuestos={repuestos} cantidadRepuestos={cantidadRepuestos} onRepuestos={onRepuestos}
            />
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
          <p className="text-sm text-[var(--color-text-muted)]">
            {busqueda ? `Sin resultados para "${busqueda}".`
              : hojas === 'pendientes' ? 'No quedan hojas pendientes: todas están revisadas.' : 'Ninguna hoja tiene observación.'}
          </p>
        ) : (
          <ListaViva como="div" className={gridClassName} style={gridStyle}>
            {tarjetasFiltradas.map((t) => (
              <TarjetaComparacion
                key={t.modelo} t={t} prefijo={prefijo} numero={numero} mostrarBadgeNew={todos}
                revisando={revisando[t.modelo]} onAbrir={onAbrir}
                onVerGrande={(items, inicio) => setVistaPrevia({ items, inicio })}
              />
            ))}
          </ListaViva>
        )
      )}
      {vistaPrevia && <VisorImagen items={vistaPrevia.items} inicio={vistaPrevia.inicio} onCerrar={() => setVistaPrevia(null)} />}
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
export function useResumenCatalogo(prefijo: string, numero: string, todos: boolean, repuestos: api.Repuestos = false) {
  const catalogo = useQuery({
    queryKey: ['fotos-fuentes-catalogo-packing', prefijo, numero, todos],
    queryFn: () => api.catalogoPacking(prefijo, Number(numero), todos),
  })
  const revisando = usePackingEnVivo(prefijo, numero)
  const todasLasTarjetas = catalogo.data?.tarjetas ?? []
  const tarjetas = quitarRepuestos(todasLasTarjetas, repuestos)
  return {
    /** Tiempo real: {modelo: [otros usuarios que lo tienen abierto]}. */
    revisando,
    listos: tarjetas.filter((t) => t.estado === 'verde').length,
    parciales: tarjetas.filter((t) => t.estado === 'ambar').length,
    sinFuentes: tarjetas.filter((t) => t.estado === 'rojo').length,
    total: tarjetas.length,
    /** Repuestos del packing (se vean o no). */
    cantidadRepuestos: todasLasTarjetas.filter((t) => t.es_repuesto).length,
    modelos: tarjetas.map((t) => t.modelo),
    /** Visor en ventana propia: pinta una hoja por tarjeta y maneja su
     * propio estado de carga/error con `CatalogoErrorBlock`. */
    tarjetas,
    catalogo,
    sinNew: catalogo.error instanceof ApiClientError && catalogo.error.codigo === CODIGO_PACKING_SIN_NEW,
  }
}
