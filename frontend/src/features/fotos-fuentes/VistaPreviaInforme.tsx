// Vista previa de un informe del packing antes de descargarlo (2026-10-07):
// completo, ID (marketing) o CCA y BIDATA. Cada hoja se dibuja con la MISMA
// maqueta que usa el servidor para el PDF (posición de cada texto y cada foto),
// así lo que se ve es lo que sale. Se pueden cambiar el título y el subtítulo
// de la portada y, por modelo, el encabezado, la etiqueta y las notas; el PDF se
// descarga con esos cambios. Lo editado solo va en el PDF: nunca cambia las
// observaciones guardadas. El pie y la marca INFORME PARCIAL no se editan.
// También se puede sacar un modelo entero o una foto suelta (2026-11-19): el
// servidor rearma la hoja con lo que queda; nada se borra del disco.
import { useEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { AreaInforme, CalidadInforme, HojaInforme, ModeloInforme, TextoHoja, TextosInforme, VistaPreviaInforme as Vista } from '../../api/fotosFuentes'
import { describeApiError, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import {
  campoEditado, claveTextos, conCampo, conFotosQuitadas, conPortada, conQuitado, fotosQuitadas, guardarTextos, hayCambios,
  leerTextosGuardados, modelosQuitados, notasDelTexto, paraEnviar, valorModelo, type CampoModelo,
} from './informeTextos'
import { SelectorPesoInforme } from './SelectorPesoInforme'

const FUENTE = 'Calibri, Carlito, "Segoe UI", Arial, sans-serif'
const ANCLA: Record<TextoHoja['anchor'], 'start' | 'middle' | 'end'> = { ls: 'start', ms: 'middle', rs: 'end', mm: 'middle' }
const SIGUEN_AL_ENCABEZADO = new Set<TextoHoja['clave']>(['etiqueta', 'hoja'])
const SEPARACION = 15 // la misma separación que el PDF (7 pt a 150 ppp)

/** El valor un rato después de dejar de cambiar (no se pide una maqueta por tecla). */
function useDemorado<T>(valor: T, ms: number): T {
  const [demorado, setDemorado] = useState(valor)
  useEffect(() => {
    const t = window.setTimeout(() => setDemorado(valor), ms)
    return () => window.clearTimeout(t)
  }, [valor, ms])
  return demorado
}

/** Las fotos de una hoja se piden varias hojas antes de llegar a ella (el servidor ya las tiene listas). */
function useCerca(ref: RefObject<Element | null>): boolean {
  const [cerca, setCerca] = useState(typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    const el = ref.current
    if (cerca || !el || typeof IntersectionObserver === 'undefined') return
    const obs = new IntersectionObserver((entradas) => {
      if (entradas.some((e) => e.isIntersecting)) setCerca(true)
    }, { rootMargin: '5000px 0px' })
    obs.observe(el)
    return () => obs.disconnect()
  }, [ref, cerca])
  return cerca
}

const idCampo = (modelo: string | null, campo: string) => `informe-${modelo ?? 'portada'}-${campo}`

function enfocar(id: string) {
  const el = document.getElementById(id)
  el?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
  el?.focus({ preventScroll: true })
}

function Hoja({ hoja, vista, prefijo, numero, quitadas, onQuitarFoto }: {
  hoja: HojaInforme; vista: Vista; prefijo: string; numero: number
  /** Claves de fotos ya quitadas: se ocultan al instante, antes de que llegue la hoja rearmada. */
  quitadas: string[]; onQuitarFoto: (clave: string) => void
}) {
  const ref = useRef<SVGSVGElement>(null)
  const cerca = useCerca(ref)
  const params = { modo: 'packing' as const, prefijo, numero }
  const editable = (t: TextoHoja) => ['titulo', 'subtitulo', 'encabezado', 'etiqueta', 'nota'].includes(t.clave)
  const campoDe = (t: TextoHoja) => (t.clave === 'titulo' || t.clave === 'subtitulo'
    ? idCampo(null, t.clave)
    : idCampo(hoja.modelo, t.clave === 'nota' ? 'notas' : t.clave))
  const fotos = hoja.fotos.filter((f) => !quitadas.includes(f.clave))
  return (
    <div className="relative">
      <svg
        ref={ref} viewBox={`0 0 ${vista.ancho} ${vista.alto}`} role="img"
        aria-label={`Hoja ${hoja.indice} de ${vista.paginas.length}: ${hoja.modelo}`}
        className="block h-auto w-full rounded-sm bg-white shadow-[0_2px_10px_rgba(0,0,0,0.45)]"
      >
        <rect width={vista.ancho} height={vista.alto} fill="#ffffff" />
        {fotos.map((f) => (cerca
          ? (
            <image
              key={`${f.tipo}-${f.indice}`} href={api.miniaturaUrl(params, hoja.modelo, f.tipo, f.indice, f.v, true)}
              x={f.x} y={f.y} width={f.w} height={f.h} preserveAspectRatio="xMidYMid slice"
            />
          )
          : <rect key={`${f.tipo}-${f.indice}`} x={f.x} y={f.y} width={f.w} height={f.h} fill="#e5e5e5" />))}
        {hoja.textos.filter((t) => !SIGUEN_AL_ENCABEZADO.has(t.clave)).map((t, i) => (
          <text
            key={i} x={t.x} y={t.y} fontSize={t.tam} fill={t.color} fontWeight="bold" fontFamily={FUENTE}
            textAnchor={ANCLA[t.anchor]} dominantBaseline={t.anchor === 'mm' ? 'central' : 'alphabetic'}
            className={editable(t) ? 'cursor-text' : undefined}
            onClick={editable(t) ? () => enfocar(campoDe(t)) : undefined}
          >
            {t.texto}
            {/* La etiqueta y "(hoja 2 de 3)" van a continuación del encabezado en la MISMA línea: así
             * el espacio entre ellos no depende de que el navegador tenga la misma fuente que el servidor. */}
            {t.clave === 'encabezado' && hoja.textos.filter((x) => SIGUEN_AL_ENCABEZADO.has(x.clave)).map((x, j) => (
              <tspan
                key={j} dx={t.texto ? SEPARACION : 0} fill={x.color}
                className={editable(x) ? 'cursor-text' : undefined}
                onClick={editable(x) ? (e) => { e.stopPropagation(); enfocar(campoDe(x)) } : undefined}
              >
                {x.texto}
              </tspan>
            ))}
          </text>
        ))}
      </svg>
      {/* Botones HTML encima de la hoja (no dentro del SVG, que es una imagen para el lector de pantalla). */}
      {fotos.map((f, i) => (
        <button
          key={f.clave} type="button" onClick={() => onQuitarFoto(f.clave)}
          aria-label={`Quitar del informe la foto ${i + 1} de ${hoja.modelo}`} title="Quitar esta foto del informe"
          className="absolute flex h-7 w-7 -translate-x-full items-center justify-center rounded-full bg-black/65 text-sm leading-none text-white hover:bg-[var(--color-danger)]"
          style={{ left: `calc(${((f.x + f.w) / vista.ancho) * 100}% - 4px)`, top: `calc(${(f.y / vista.alto) * 100}% + 4px)` }}
        >
          ✕
        </button>
      ))}
    </div>
  )
}

function Restaurar({ visible, onClick, que }: { visible: boolean; onClick: () => void; que: string }) {
  if (!visible) return null
  return (
    <button type="button" className="text-xs underline" onClick={onClick} aria-label={`Volver al texto original: ${que}`}>
      ↺ original
    </button>
  )
}

function CamposPortada({ vista, textos, onCambio }: { vista: Vista; textos: TextosInforme; onCambio: (t: TextosInforme) => void }) {
  return (
    <>
      {(['titulo', 'subtitulo'] as const).map((campo) => {
        const nombre = campo === 'titulo' ? 'Título' : 'Subtítulo'
        const original = campo === 'titulo' ? vista.portada.titulo_original : vista.portada.subtitulo_original
        return (
          <div key={campo} className="flex flex-col gap-1 text-xs">
            <span className="flex items-center justify-between gap-2">
              <label htmlFor={idCampo(null, campo)}>{nombre}</label>
              <Restaurar visible={textos[campo] !== undefined} que={nombre} onClick={() => onCambio(conPortada(textos, vista, campo, original))} />
            </span>
            <input
              id={idCampo(null, campo)} className="input-field text-base" maxLength={150}
              value={textos[campo] ?? original} onChange={(e) => onCambio(conPortada(textos, vista, campo, e.target.value))}
            />
          </div>
        )
      })}
    </>
  )
}

function CamposModelo({ m, textos, onCambio }: { m: ModeloInforme; textos: TextosInforme; onCambio: (t: TextosInforme) => void }) {
  const restaurar = (campo: CampoModelo) => onCambio(conCampo(textos, m, campo,
    campo === 'notas' ? m.notas_originales : campo === 'encabezado' ? m.encabezado_original : m.etiqueta_original))
  // El "↺ original" va FUERA del <label>: dentro, cambiaría el nombre accesible del campo.
  const etiqueta = (campo: CampoModelo, nombre: string) => (
    <span className="flex items-center justify-between gap-2">
      <label htmlFor={idCampo(m.modelo, campo)}>{nombre}</label>
      <Restaurar visible={campoEditado(textos, m.modelo, campo)} que={`${nombre} de ${m.modelo}`} onClick={() => restaurar(campo)} />
    </span>
  )
  return (
    <>
      <div className="flex flex-col gap-1 text-xs">
        {etiqueta('encabezado', 'Encabezado')}
        <input
          id={idCampo(m.modelo, 'encabezado')} className="input-field text-base" maxLength={150}
          value={valorModelo(textos, m, 'encabezado')} onChange={(e) => onCambio(conCampo(textos, m, 'encabezado', e.target.value))}
        />
      </div>
      <div className="flex flex-col gap-1 text-xs">
        {etiqueta('etiqueta', 'Etiqueta (vacía = sin etiqueta)')}
        <input
          id={idCampo(m.modelo, 'etiqueta')} className="input-field text-base" maxLength={60}
          value={valorModelo(textos, m, 'etiqueta')} onChange={(e) => onCambio(conCampo(textos, m, 'etiqueta', e.target.value))}
        />
      </div>
      <div className="flex flex-col gap-1 text-xs">
        {etiqueta('notas', 'Notas (una por línea)')}
        <textarea
          id={idCampo(m.modelo, 'notas')} className="input-field text-base" rows={3} maxLength={6000}
          value={valorModelo(textos, m, 'notas')} onChange={(e) => onCambio(conCampo(textos, m, 'notas', notasDelTexto(e.target.value)))}
        />
      </div>
    </>
  )
}

export function VistaPreviaInforme({ prefijo, numero, areas, titulo, onCerrar, repuestos = false }: {
  prefijo: string; numero: number; areas: AreaInforme[]; titulo: string; onCerrar: () => void
  /** Incluir los repuestos del packing (por defecto fuera). */
  repuestos?: api.Repuestos
}) {
  const clave = claveTextos(prefijo, numero, areas)
  const [textos, setTextos] = useState<TextosInforme>(() => leerTextosGuardados(clave))
  const enviados = useDemorado(textos, 500)
  const panel = useRef<HTMLDivElement>(null)
  useFocusTrap(panel, onCerrar)
  useEffect(() => { guardarTextos(clave, textos) }, [clave, textos])

  const query = useQuery({
    queryKey: ['informe-vista-previa', prefijo, numero, areas.join(','), repuestos, JSON.stringify(paraEnviar(enviados))],
    queryFn: ({ signal }) => api.vistaPreviaInforme(prefijo, numero, areas, paraEnviar(enviados), signal, repuestos),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
  const vista = query.data
  const cambios = hayCambios(textos)

  // Peso del archivo (Thunderbird no deja adjuntar más de ~121 MB): solo se ofrecen
  // versiones más livianas que la original. Si falla, se descarga la original de siempre.
  const [calidad, setCalidad] = useState<CalidadInforme>('original')
  const pesos = useQuery({
    queryKey: ['informe-opciones', prefijo, numero, areas.join(','), repuestos],
    queryFn: ({ signal }) => api.opcionesPesoInforme(prefijo, numero, 'marketing', { areas, repuestos }, signal),
    staleTime: 60_000,
    retry: false,
  })
  const opcionesPeso = pesos.data ?? []
  const calidadElegida = opcionesPeso.some((o) => o.calidad === calidad) ? calidad : 'original'

  const descargar = useMutation({
    mutationFn: () => {
      if (calidadElegida !== 'original') {
        return api.descargarInformeMarketing(prefijo, numero, areas, cambios ? paraEnviar(textos) : undefined, calidadElegida, repuestos)
      }
      return cambios
        ? api.descargarInformeMarketing(prefijo, numero, areas, paraEnviar(textos), 'original', repuestos)
        : api.descargarInformeMarketing(prefijo, numero, areas, undefined, 'original', repuestos)
    },
  })

  const modelos = new Map((vista?.modelos ?? []).map((m) => [m.modelo, m]))
  const quitados = modelosQuitados(textos)
  const quitarFoto = (modelo: string) => (clave: string) =>
    setTextos((t) => conFotosQuitadas(t, modelo, [...fotosQuitadas(t, modelo), clave]))
  // El PDF lleva exactamente lo que muestra la hoja: no se descarga mientras la
  // vista previa todavía no refleja lo último que se escribió.
  const alDia = JSON.stringify(paraEnviar(textos)) === JSON.stringify(paraEnviar(enviados)) && !query.isFetching
  const actualizando = Boolean(vista) && !alDia

  return createPortal(
    <div ref={panel} role="dialog" aria-modal="true" aria-label={`Vista previa: ${titulo}`}
      className="modal-enter fixed inset-0 z-50 flex flex-col bg-[#3c3c3c] text-[var(--color-text)]">
      <header className="flex flex-wrap items-center gap-2 border-b border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2">
        <div className="min-w-0 flex-1 basis-56">
          <h2 className="truncate text-base font-semibold">Vista previa · {titulo}</h2>
          <p className="text-xs text-[var(--color-text-muted)]">
            {prefijo}-{numero}{vista ? ` · ${vista.paginas.length} hoja${vista.paginas.length === 1 ? '' : 's'}` : ''}
            <span className="hidden sm:inline"> · Toca un texto de la hoja para cambiarlo; ✕ quita una foto. Los cambios solo van en este PDF.</span>
            {actualizando ? ' · Actualizando…' : ''}
          </p>
        </div>
        {cambios && (
          <button type="button" className="btn-secondary text-sm" onClick={() => setTextos({})}
            aria-label="Restaurar textos originales">
            ↺ <span className="hidden sm:inline">Restaurar textos originales</span><span className="sm:hidden">Originales</span>
          </button>
        )}
        <SelectorPesoInforme opciones={opcionesPeso} valor={calidadElegida} onCambio={setCalidad} deshabilitado={descargar.isPending} />
        <button type="button" className="btn-primary text-sm" disabled={!vista || !alDia || descargar.isPending || query.isError}
          onClick={() => descargar.mutate()}>
          {descargar.isPending ? 'Armando el PDF…' : !alDia && vista ? 'Actualizando la vista previa…'
            : descargar.isSuccess ? 'Descargado ✓ · Descargar otra vez' : '⬇ Descargar este PDF'}
        </button>
        <button type="button" className="btn-secondary text-sm" onClick={onCerrar}>Cerrar</button>
      </header>

      {(descargar.isError || (query.isError && vista)) && (
        <p role="alert" className="bg-[var(--color-danger-bg)] px-3 py-2 text-sm text-[var(--color-danger)]">
          {descargar.isError
            ? `No se pudo descargar: ${describeApiError(descargar.error)}`
            : `No se pudo actualizar la vista previa: ${describeApiError(query.error)}`}
        </p>
      )}
      {quitados.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 bg-[var(--color-bg)] px-3 py-1 text-xs">
          <span>Fuera de este PDF:</span>
          {quitados.map((modelo) => (
            <button key={modelo} type="button" className="rounded-full border border-[var(--color-border)] px-2 py-0.5"
              onClick={() => setTextos((t) => conQuitado(t, modelo, false))} aria-label={`Volver a poner ${modelo} en el informe`}>
              {modelo} ↺
            </button>
          ))}
        </div>
      )}
      {vista?.parcial && (
        <p className="bg-[var(--color-warning-bg)] px-3 py-1 text-xs text-[var(--color-warning)]">
          Quedan modelos sin revisar: el PDF sale marcado como INFORME PARCIAL.
        </p>
      )}

      <div className="flex-1 overflow-y-auto px-3 py-4">
        {!vista && query.isPending && <div className="mx-auto max-w-md rounded bg-[var(--color-bg)] p-4"><LoadingBlock label="Armando la vista previa…" /></div>}
        {!vista && query.isError && <div className="mx-auto max-w-xl"><ErrorBanner error={query.error} onRetry={() => void query.refetch()} /></div>}
        {vista && (
          <ol className="mx-auto flex max-w-6xl flex-col gap-6">
            {vista.paginas.map((hoja) => {
              const m = modelos.get(hoja.modelo)
              const conCampos = hoja.indice === 1 || (hoja.parte === 1 && m)
              return (
                <li key={`${hoja.modelo}-${hoja.parte}`} className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(16rem,1fr)]" aria-label={`Hoja ${hoja.indice}`}>
                  <div className="flex flex-col gap-1">
                    <Hoja hoja={hoja} vista={vista} prefijo={prefijo} numero={numero}
                      quitadas={fotosQuitadas(textos, hoja.modelo)} onQuitarFoto={quitarFoto(hoja.modelo)} />
                    {hoja.notas_recortadas && (
                      <p className="rounded bg-[var(--color-warning-bg)] px-2 py-1 text-xs text-[var(--color-warning)]">
                        Las notas no entran completas en esta hoja: se cortan en la línea 5. Acórtalas para que salgan enteras.
                      </p>
                    )}
                  </div>
                  {conCampos ? (
                    <div className="flex flex-col gap-2 self-start rounded-md bg-[var(--color-surface)] p-3">
                      {hoja.indice === 1 && <CamposPortada vista={vista} textos={textos} onCambio={setTextos} />}
                      {hoja.parte === 1 && m && (
                        <>
                          <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                            <p className="text-xs font-semibold">{m.modelo}{m.sku ? ` · SKU ${m.sku}` : ''}</p>
                            <button type="button" className="btn-secondary text-xs"
                              onClick={() => setTextos((t) => conQuitado(t, m.modelo, true))} aria-label={`Quitar ${m.modelo} del informe`}>
                              Quitar del informe
                            </button>
                          </div>
                          {fotosQuitadas(textos, m.modelo).length > 0 && (
                            <p className="flex flex-wrap items-center gap-2 text-xs">
                              {fotosQuitadas(textos, m.modelo).length} foto(s) quitada(s)
                              <button type="button" className="underline" onClick={() => setTextos((t) => conFotosQuitadas(t, m.modelo, []))}
                                aria-label={`Volver a poner las fotos quitadas de ${m.modelo}`}>
                                ↺ volver a ponerlas
                              </button>
                            </p>
                          )}
                          <CamposModelo m={m} textos={textos} onCambio={setTextos} />
                        </>
                      )}
                    </div>
                  ) : (
                    <p className="self-start text-xs text-[#d4d4d4]">Hoja de continuación de {hoja.modelo}: lleva los mismos textos.</p>
                  )}
                </li>
              )
            })}
          </ol>
        )}
      </div>
    </div>,
    document.body,
  )
}
