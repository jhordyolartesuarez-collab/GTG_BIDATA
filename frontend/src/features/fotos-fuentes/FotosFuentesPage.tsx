// Fotos del equipo como fuentes TOGroup (MAN/ESPEC/ALLI), fase 1 de
// docs/CAPTURA_FUENTES_EQUIPO.md.
//
// Fase 4 (2026-09-22): el packing es un ESPACIO DE TRABAJO, no un buscador
// -- estado en la URL (mismo patrón que `batch` en TogroupPipelinePage:
// derivado de `useSearchParams`, nunca duplicado en un useState propio) para
// que "Volver" del navegador y recargar la página dejen todo igual, más el
// último packing confirmado en localStorage para reabrirlo desde el menú.
// El servidor es la bandeja (como WhatsApp): cada foto se sube EN EL
// MOMENTO al grupo activo -- ya no hay "Subir" ni bloqueo de "fotos sin
// grupo".
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { CATEGORIAS_ESPEC, OBSERVACIONES_CHIPS } from '../../api/fotosFuentes'
import type {
  CapturaParams, CategoriaEspec, ChipObservacion, ClasificacionEspec, EstadoCaptura, Modo, Observaciones,
  TarjetaCatalogo, TipoFuente,
} from '../../api/fotosFuentes'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { CameraCapture } from '../../components/camera/CameraCapture'
import { precalentarWorkerEscaner } from '../../components/camera/scannerWorkerSingleton'
import { ImagePreview } from '../../components/images/ImagePreview'
import { PackingPrefijoNumero } from '../togroup-pipeline/PackingPrefijoNumero'
import { CODIGO_PACKING_SIN_NEW, PackingSinNewBanner } from '../togroup-pipeline/togroupPipelineShared'
import { ApiClientError } from '../../api/client'
import { useVolver } from '../../utils/useVolver'

const GRUPOS: { tipo: TipoFuente; titulo: string; ayuda: string }[] = [
  { tipo: 'MAN', titulo: 'Manual', ayuda: 'Una foto por página, en orden. También se puede importar un PDF ya armado.' },
  { tipo: 'ESPEC', titulo: 'Especificaciones', ayuda: 'Placa, sticker, etiqueta de caja, tabla, grabado, accesorios, advertencias o medidas.' },
  { tipo: 'ALLI', titulo: 'Producto', ayuda: 'La primera foto debe ser el producto completo.' },
]

// Fase 2 (escáner en vivo): solo Manual/Especificaciones son páginas o
// placas que conviene enderezar -- Producto son fotos del objeto en sí,
// donde corregir perspectiva no tiene sentido.
const GRUPOS_ESCANEABLES: TipoFuente[] = ['MAN', 'ESPEC']

// Fase 3: mismo tamaño táctil que el resto de la app (`min-h-11`, ver el
// comentario de `.btn-secondary` en index.css) -- los `<select>` chicos y de
// poco contraste son difíciles de usar con el dedo.
const SELECT_CLASS = 'min-h-11 rounded-md border border-[var(--color-border)] bg-transparent px-3 text-base'

const nuevoId = () => Math.random().toString(36).slice(2)

// --- Último packing confirmado (localStorage, try/catch siempre) ----------

const CLAVE_ULTIMO_PACKING = 'fotos-fuentes:ultimo-packing'

function leerUltimoPacking(): { prefijo: string; numero: string } | null {
  try {
    const datos = JSON.parse(localStorage.getItem(CLAVE_ULTIMO_PACKING) || 'null')
    if (typeof datos?.prefijo === 'string' && typeof datos?.numero === 'string') return datos
    return null
  } catch {
    return null
  }
}

function guardarUltimoPacking(prefijo: string, numero: string) {
  try {
    localStorage.setItem(CLAVE_ULTIMO_PACKING, JSON.stringify({ prefijo, numero }))
  } catch {
    // Privado, cuota llena, etc. -- nunca rompe la página por esto.
  }
}

function borrarUltimoPacking() {
  try {
    localStorage.removeItem(CLAVE_ULTIMO_PACKING)
  } catch {
    // ídem arriba.
  }
}

// Fase 5: color de borde por `estado` -- reusa los 3 modificadores de
// `.card-surface` que ya existen en index.css (mismos tokens que el resto de
// la app, nunca hex a mano).
const CLASE_POR_ESTADO: Record<TarjetaCatalogo['estado'], string> = {
  rojo: 'card-surface--error',
  verde: 'card-surface--success',
  ambar: 'card-surface--warning',
}

/** Fase 5: mesa de revisión de calidad -- Referencia (portal, antigua) al
 * lado de Llegó (BIGDATA de ESTE packing, nueva), mismo alto, sin recortar.
 * Tocar una imagen abre la vista grande; tocar el resto de la tarjeta abre
 * CapturaPanel -- dos botones de imagen + un botón de datos, nunca un botón
 * anidado dentro de otro. */
function TarjetaComparacion({ t, prefijo, numero, mostrarBadgeNew, onAbrir, onVerGrande }: {
  t: TarjetaCatalogo; prefijo: string; numero: string; mostrarBadgeNew: boolean
  onAbrir: (modelo: string) => void
  onVerGrande: (srcGrande: string, srcChica: string) => void
}) {
  const referenciaChica = api.fotoReferenciaUrl(t.modelo, false, t.referencia_v)
  const llegadaChica = api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, false, t.llegada_v)
  return (
    <div className={`card-surface flex flex-col gap-2 p-2 ${CLASE_POR_ESTADO[t.estado]}`}>
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button" className="flex flex-col gap-1" disabled={!t.tiene_referencia}
          onClick={() => onVerGrande(api.fotoReferenciaUrl(t.modelo, true, t.referencia_v), referenciaChica)}
        >
          <span className="text-xs text-[var(--color-text-muted)]">Referencia</span>
          {t.tiene_referencia ? (
            <img
              src={referenciaChica} alt=""
              loading="lazy" decoding="async"
              className="h-32 w-full rounded bg-[var(--color-neutral-bg)] object-contain"
            />
          ) : (
            <div className="flex h-32 w-full items-center justify-center rounded bg-[var(--color-neutral-bg)] text-xs text-[var(--color-text-muted)]">
              sin foto
            </div>
          )}
        </button>
        <button
          type="button" className="flex flex-col gap-1" disabled={!t.tiene_llegada}
          onClick={() => onVerGrande(api.fotoLlegadaUrl(prefijo, Number(numero), t.modelo, true, t.llegada_v), llegadaChica)}
        >
          <span className="text-xs text-[var(--color-text-muted)]">Llegó</span>
          {t.tiene_llegada ? (
            <img
              src={llegadaChica} alt=""
              loading="lazy" decoding="async"
              className="h-32 w-full rounded bg-[var(--color-neutral-bg)] object-contain"
            />
          ) : (
            <div className="flex h-32 w-full items-center justify-center rounded bg-[var(--color-neutral-bg)] text-xs text-[var(--color-text-muted)]">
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
        {t.descripcion && <p className="line-clamp-2 text-sm text-[var(--color-text-muted)]">{t.descripcion}</p>}
        {t.sku && <p className="text-xs text-[var(--color-text-muted)]">SKU {t.sku}</p>}
        {t.excel_row === null && <p className="text-xs text-[var(--color-warning)]">Sin fila en ZK</p>}
        <p className="text-xs text-[var(--color-text-muted)]">MAN {t.man} · ESPEC {t.espec} · ALLI {t.alli}</p>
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

function SelectorPacking({ prefijoConfirmado, numeroConfirmado, onConfirmar, onCambiar, onAbrir }: {
  prefijoConfirmado: string; numeroConfirmado: string
  onConfirmar: (prefijo: string, numero: string) => void
  onCambiar: () => void
  onAbrir: (modelo: string) => void
}) {
  const [prefijo, setPrefijo] = useState(prefijoConfirmado)
  const [numero, setNumero] = useState(numeroConfirmado)
  // Fase 6: guarda las dos URL (grande + la chica ya en caché) para el
  // upgrade progresivo de `ImagePreview`.
  const [vistaPrevia, setVistaPrevia] = useState<{ grande: string; chica: string } | null>(null)
  const confirmado = prefijoConfirmado !== '' && numeroConfirmado !== ''

  // Fase 6: filtro "Solo nuevos" (por defecto) / "Todos" -- persistido en la
  // URL, mismo patrón REPLACE que el resto del estado de esta pantalla
  // (`useSearchParams` propio: es un filtro de ESTA vista, no algo que
  // `FotosFuentesPage` necesite conocer más arriba).
  const [searchParams, setSearchParams] = useSearchParams()
  const todos = searchParams.get('todos') === '1'
  const elegirTodos = (valor: boolean) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.set('todos', '1'); else params.delete('todos')
    setSearchParams(params, { replace: true })
  }

  // Fase 4: `useQuery` (no `useMutation`) enganchado a lo que YA está
  // confirmado en la URL -- así recargar la página vuelve a traer la misma
  // grilla sola, sin que el usuario tenga que tocar "Buscar" de nuevo.
  const catalogo = useQuery({
    queryKey: ['fotos-fuentes-catalogo-packing', prefijoConfirmado, numeroConfirmado, todos],
    queryFn: () => api.catalogoPacking(prefijoConfirmado, Number(numeroConfirmado), todos),
    enabled: confirmado,
  })
  const sinNew = catalogo.error instanceof ApiClientError && catalogo.error.codigo === CODIGO_PACKING_SIN_NEW

  if (!confirmado) {
    return (
      <section className="card-surface flex flex-col gap-3">
        <PackingPrefijoNumero prefijo={prefijo} numero={numero} onPrefijoChange={setPrefijo} onNumeroChange={setNumero} disabled={false} />
        <button
          type="button" className="btn-secondary self-start"
          disabled={!prefijo.trim() || !numero.trim()}
          onClick={() => onConfirmar(prefijo.trim(), numero.trim())}
        >
          Buscar modelos NEW
        </button>
      </section>
    )
  }

  const tarjetas = catalogo.data?.tarjetas ?? []
  const listos = tarjetas.filter((t) => t.estado === 'verde').length
  const parciales = tarjetas.filter((t) => t.estado === 'ambar').length
  const sinFuentes = tarjetas.filter((t) => t.estado === 'rojo').length

  return (
    <section className="flex flex-col gap-3">
      <div className="card-surface flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">Packing {prefijoConfirmado}-{numeroConfirmado}</p>
          <button type="button" className="btn-secondary" onClick={onCambiar}>Cambiar packing</button>
        </div>
        {/* Fase 6: segmentado "Solo nuevos"/"Todos" -- mismo patrón de chip
         * (`btn-secondary` + fondo activo) que el selector de modo/grupo de
         * esta misma página, no un componente nuevo (no hay ninguno
         * compartido de este tipo en el repo). */}
        <div className="flex gap-2" role="tablist" aria-label="Filtro de modelos">
          <button
            type="button" role="tab" aria-selected={!todos}
            className={`btn-secondary ${!todos ? 'bg-[var(--color-info-bg)]' : ''}`}
            onClick={() => elegirTodos(false)}
          >
            Solo nuevos
          </button>
          <button
            type="button" role="tab" aria-selected={todos}
            className={`btn-secondary ${todos ? 'bg-[var(--color-info-bg)]' : ''}`}
            onClick={() => elegirTodos(true)}
          >
            Todos
          </button>
        </div>
        {catalogo.isLoading && <LoadingBlock label="Buscando modelos…" />}
        {catalogo.error && (
          <div className="flex flex-col gap-2">
            {sinNew ? <PackingSinNewBanner /> : <ErrorBanner error={catalogo.error} onRetry={() => catalogo.refetch()} />}
            {/* Cambiar a "Todos" nunca empeora estas 3 fallas (número
             * inexistente/prefijo no coincide siguen fallando igual) y
             * resuelve la 4ª (sin ningún item NEW hoy, o sin columna NEW) --
             * más simple que distinguir el motivo exacto acá. */}
            {!todos && (
              <button type="button" className="btn-secondary self-start" onClick={() => elegirTodos(true)}>
                Ver Todos
              </button>
            )}
          </div>
        )}
        {catalogo.data && tarjetas.length > 0 && (
          <p className="text-sm text-[var(--color-text-muted)]">
            {listos} listos · {parciales} parciales · {sinFuentes} sin fuentes
          </p>
        )}
      </div>
      {catalogo.data && (
        tarjetas.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">
            {todos ? 'Sin modelos en este packing.' : 'Sin modelos NEW en este packing.'}
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {tarjetas.map((t) => (
              <TarjetaComparacion
                key={t.modelo} t={t} prefijo={prefijoConfirmado} numero={numeroConfirmado} mostrarBadgeNew={todos}
                onAbrir={onAbrir}
                onVerGrande={(grande, chica) => setVistaPrevia({ grande, chica })}
              />
            ))}
          </div>
        )
      )}
      {vistaPrevia && (
        <ImagePreview src={vistaPrevia.grande} srcInicial={vistaPrevia.chica} onCerrar={() => setVistaPrevia(null)} />
      )}
    </section>
  )
}

function SelectorIndependiente({ onAbrir }: { onAbrir: (modelo: string) => void }) {
  // `codigo` es lo que dispara la consulta: puede ser un Modelo o un SKU tal
  // cual lo tipeó el usuario (o un modelo YA resuelto, si vino del modo
  // masivo) -- `verCandado` resuelve contra ZK del lado del servidor antes
  // de mirar cualquier candado (fase 2.1: antes tomaba el código crudo tal
  // cual, así que un SKU creaba una carpeta con el SKU en vez del modelo).
  const [masivo, setMasivo] = useState(false)
  const [texto, setTexto] = useState('')
  const [codigo, setCodigo] = useState('')
  const [codigosTexto, setCodigosTexto] = useState('')

  const candado = useQuery({
    queryKey: ['fotos-fuentes-candado', codigo],
    queryFn: () => api.verCandado(codigo),
    enabled: codigo !== '',
  })
  // El usuario nunca ve la palabra "candado" -- son dos acciones sobre la
  // MISMA captura: "Continuar" (por defecto, fase 3) sigue donde quedó la
  // última vez; "Empezar captura nueva" fuerza una carpeta distinta aunque
  // ya haya una.
  const continuar = useMutation({
    mutationFn: () => api.tomarCandado(codigo),
    onSuccess: (res) => onAbrir(res.modelo),
  })
  const empezarNueva = useMutation({
    mutationFn: () => api.tomarCandado(codigo, true),
    onSuccess: (res) => onAbrir(res.modelo),
  })
  const liberarForzado = useMutation({
    mutationFn: () => api.liberarCandado(candado.data?.modelo ?? codigo, true),
    onSuccess: () => candado.refetch(),
  })
  const resolverMasivo = useMutation({
    mutationFn: () => api.resolverCodigosIndependiente(
      codigosTexto.split(/\r?\n/).map((c) => c.trim()).filter(Boolean),
    ),
  })

  return (
    <section className="card-surface flex flex-col gap-3">
      <div className="flex gap-2">
        <button
          type="button" className={`btn-secondary ${!masivo ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => setMasivo(false)}
        >
          Uno por uno
        </button>
        <button
          type="button" className={`btn-secondary ${masivo ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => setMasivo(true)}
        >
          Pegar varios
        </button>
      </div>

      {!masivo ? (
        <form
          className="flex gap-2"
          onSubmit={(e) => { e.preventDefault(); setCodigo(texto.trim().toUpperCase()) }}
        >
          <input
            value={texto} onChange={(e) => setTexto(e.target.value)}
            placeholder="Modelo o SKU" autoCapitalize="characters"
            className="min-h-11 flex-1 rounded-md border border-[var(--color-border)] bg-transparent px-3 text-base"
          />
          <button type="submit" className="btn-secondary">Identificar</button>
        </form>
      ) : (
        <>
          <textarea
            className="h-32 w-full rounded-md border border-[var(--color-border)] bg-transparent p-2 font-mono text-sm"
            value={codigosTexto} onChange={(e) => setCodigosTexto(e.target.value)}
            placeholder="Un modelo o SKU por línea"
          />
          <button
            type="button" className="btn-secondary self-start" disabled={resolverMasivo.isPending}
            onClick={() => resolverMasivo.mutate()}
          >
            {resolverMasivo.isPending ? 'Resolviendo…' : 'Resolver'}
          </button>
          {resolverMasivo.error && <ErrorBanner error={resolverMasivo.error} />}
          {resolverMasivo.data && (
            <ul className="flex flex-col gap-1">
              {resolverMasivo.data.resultados.map((r) => (
                <li key={r.codigo} className="text-sm">
                  {r.modelo ? (
                    <button type="button" className="btn-secondary" onClick={() => setCodigo(r.modelo!)}>
                      {r.codigo} → {r.modelo}
                    </button>
                  ) : (
                    <span className="text-[var(--color-danger)]">{r.codigo}: {r.error}</span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      {codigo !== '' && candado.isLoading && <LoadingBlock label="Buscando el modelo…" />}
      {codigo !== '' && candado.error && <ErrorBanner error={candado.error} />}
      {codigo !== '' && candado.data && (
        <div className="flex flex-col gap-1">
          {candado.data.modelo !== codigo && (
            <p className="text-xs text-[var(--color-text-muted)]">Resuelto a {candado.data.modelo}.</p>
          )}
          {candado.data.tomado && !candado.data.mio ? (
            <div className="card-surface card-surface--warning">
              <p className="text-sm">
                Lo está capturando otro dispositivo desde {candado.data.tomado_at?.slice(11, 16)}.
              </p>
              <button
                type="button" className="btn-secondary mt-2" disabled={liberarForzado.isPending}
                onClick={() => {
                  if (window.confirm(`¿Liberar la captura de ${candado.data!.modelo}, que está tomando otro dispositivo?`)) liberarForzado.mutate()
                }}
              >
                {liberarForzado.isPending ? 'Liberando…' : 'Liberar como administrador'}
              </button>
            </div>
          ) : candado.data.mio ? (
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm">Ya tenés abierta la captura de {candado.data.modelo}.</p>
              <button type="button" className="btn-secondary" onClick={() => onAbrir(candado.data!.modelo)}>Continuar</button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button" className="btn-secondary" disabled={continuar.isPending || empezarNueva.isPending}
                onClick={() => continuar.mutate()}
              >
                {continuar.isPending ? 'Abriendo…' : `Continuar captura de ${candado.data.modelo}`}
              </button>
              <button
                type="button" className="text-sm text-[var(--color-text-muted)] underline"
                disabled={continuar.isPending || empezarNueva.isPending}
                onClick={() => empezarNueva.mutate()}
              >
                Empezar captura nueva
              </button>
            </div>
          )}
        </div>
      )}
      {continuar.error && <ErrorBanner error={continuar.error} />}
      {empezarNueva.error && <ErrorBanner error={empezarNueva.error} />}
    </section>
  )
}

function NotaEspecForm({ params, modelo, clasificacion, onGuardado }: {
  params: CapturaParams; modelo: string; clasificacion: ClasificacionEspec; onGuardado: (e: EstadoCaptura) => void
}) {
  const sinPlacaRef = useRef<HTMLInputElement>(null)
  const notaRef = useRef<HTMLTextAreaElement>(null)
  const guardar = useMutation({
    mutationFn: () => api.guardarNotaEspec(params, modelo, sinPlacaRef.current!.checked, notaRef.current!.value),
    onSuccess: onGuardado,
  })
  return (
    <div className="flex flex-col gap-2">
      <label className="flex items-center gap-2 text-sm">
        <input ref={sinPlacaRef} type="checkbox" defaultChecked={clasificacion.sin_placa} />
        Sin placa/etiqueta visible
      </label>
      <textarea
        ref={notaRef} defaultValue={clasificacion.nota} maxLength={280}
        placeholder="Nota corta para Copilot (opcional) -- ej. medidas tomadas con cinta métrica"
        className="min-h-16 rounded-md border border-[var(--color-border)] bg-transparent p-2 text-sm"
      />
      <button
        type="button" className="btn-secondary self-start" disabled={guardar.isPending}
        onClick={() => guardar.mutate()}
      >
        {guardar.isPending ? 'Guardando…' : 'Guardar nota'}
      </button>
      {guardar.error && <ErrorBanner error={guardar.error} />}
    </div>
  )
}

/** Fase 5: chips fijos + nota corta de la mesa de revisión de calidad --
 * mismo mecanismo en packing e independiente, arriba de todo en CapturaPanel
 * (pedido explícito). Nunca cambian el color de la tarjeta del catálogo. */
function ObservacionesForm({ params, modelo, observaciones, onGuardado }: {
  params: CapturaParams; modelo: string; observaciones: Observaciones; onGuardado: (e: EstadoCaptura) => void
}) {
  const [chips, setChips] = useState<ChipObservacion[]>(observaciones.chips)
  const textoRef = useRef<HTMLTextAreaElement>(null)
  const guardar = useMutation({
    mutationFn: () => api.guardarObservaciones(params, modelo, chips, textoRef.current!.value),
    onSuccess: onGuardado,
  })
  const alternar = (chip: ChipObservacion) => {
    setChips((prev) => (prev.includes(chip) ? prev.filter((c) => c !== chip) : [...prev, chip]))
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Observaciones de calidad">
        {OBSERVACIONES_CHIPS.map((chip) => {
          const activo = chips.includes(chip)
          return (
            <button
              key={chip} type="button" aria-pressed={activo} onClick={() => alternar(chip)}
              className={`rounded-full border px-3 py-1 text-sm ${
                activo
                  ? 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] font-medium text-[var(--color-warning)]'
                  : 'border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]'
              }`}
            >
              {chip}
            </button>
          )
        })}
      </div>
      <textarea
        ref={textoRef} defaultValue={observaciones.texto} maxLength={500}
        placeholder="Detalle corto de lo observado al comparar con la referencia (opcional)"
        className="min-h-16 rounded-md border border-[var(--color-border)] bg-transparent p-2 text-sm"
      />
      <button type="button" className="btn-secondary self-start" disabled={guardar.isPending} onClick={() => guardar.mutate()}>
        {guardar.isPending ? 'Guardando…' : 'Guardar observaciones'}
      </button>
      {guardar.error && <ErrorBanner error={guardar.error} />}
    </div>
  )
}

function GrupoResumen({ params, modelo, tipo, titulo, ayuda, estado, onCambio, onVerGrande }: {
  params: CapturaParams; modelo: string; tipo: TipoFuente; titulo: string; ayuda: string
  estado: EstadoCaptura; onCambio: (e: EstadoCaptura) => void; onVerGrande: (url: string) => void
}) {
  const cantidad = estado[tipo].fotos
  const importado = estado[tipo].importado
  const eliminar = useMutation({
    mutationFn: () => api.eliminarFoto(params, modelo, tipo, cantidad - 1),
    onSuccess: onCambio,
  })
  const mover = useMutation({
    mutationFn: ({ indice, hacia }: { indice: number; hacia: 'arriba' | 'abajo' }) =>
      api.moverFoto(params, modelo, tipo, indice, hacia),
    onSuccess: onCambio,
  })
  // Fase 4: reclasificar una foto ya subida a otro grupo.
  const moverAGrupo = useMutation({
    mutationFn: ({ indice, destino }: { indice: number; destino: TipoFuente }) =>
      api.moverAGrupo(params, modelo, tipo, indice, destino),
    onSuccess: onCambio,
  })
  // Fase 4: la categoría ESPEC se pone/cambia DESPUÉS de subir, ya no al momento de la toma.
  const categoria = useMutation({
    mutationFn: ({ indice, valor }: { indice: number; valor: CategoriaEspec | '' }) =>
      api.establecerCategoriaEspec(params, modelo, indice, valor),
    onSuccess: onCambio,
  })

  return (
    <div className="flex flex-col gap-2 border-t border-[var(--color-border)] pt-2 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-medium">{titulo}</p>
          <p className="text-xs text-[var(--color-text-muted)]">{ayuda}</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-sm">{importado ? 'PDF importado' : `${cantidad} foto(s)`}</span>
          {cantidad > 0 && !importado && (
            <button
              type="button" className="btn-secondary" disabled={eliminar.isPending}
              onClick={() => eliminar.mutate()}
            >
              Deshacer última
            </button>
          )}
        </div>
      </div>
      {/* Miniaturas de lo ya subido, como en un chat -- un PDF importado no
       * tiene fotos "originales" que miniaturizar, solo el PDF en sí. El
       * orden acá es el orden del PDF -- la primera de Producto es la que
       * el resto de la app trata como "producto completo". */}
      {!importado && cantidad > 0 && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: cantidad }, (_, i) => {
            const url = api.miniaturaUrl(params, modelo, tipo, i, estado[tipo].versiones[i])
            return (
              <div key={i} className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2">
                <button type="button" onClick={() => onVerGrande(url)} aria-label="Ver foto en grande">
                  <img src={url} alt="" className="h-12 w-12 rounded object-cover" />
                </button>
                <div className="flex gap-1">
                  <button
                    type="button" className="btn-secondary px-1.5 py-0.5 text-xs" aria-label="Mover antes"
                    disabled={i === 0 || mover.isPending}
                    onClick={() => mover.mutate({ indice: i, hacia: 'arriba' })}
                  >
                    ↑
                  </button>
                  <button
                    type="button" className="btn-secondary px-1.5 py-0.5 text-xs" aria-label="Mover después"
                    disabled={i === cantidad - 1 || mover.isPending}
                    onClick={() => mover.mutate({ indice: i, hacia: 'abajo' })}
                  >
                    ↓
                  </button>
                </div>
                <select
                  value={tipo} disabled={moverAGrupo.isPending} aria-label="Cambiar de grupo"
                  onChange={(e) => {
                    const destino = e.target.value as TipoFuente
                    if (destino !== tipo) moverAGrupo.mutate({ indice: i, destino })
                  }}
                  className={SELECT_CLASS}
                >
                  {GRUPOS.map((g) => (
                    <option key={g.tipo} value={g.tipo} disabled={g.tipo !== tipo && estado[g.tipo].importado}>
                      {g.titulo}
                    </option>
                  ))}
                </select>
                {tipo === 'ESPEC' && (
                  <select
                    value={estado.ESPEC.categorias[i] ?? ''} disabled={categoria.isPending} aria-label="Categoría"
                    onChange={(e) => categoria.mutate({ indice: i, valor: e.target.value as CategoriaEspec | '' })}
                    className={SELECT_CLASS}
                  >
                    <option value="">Sin categoría</option>
                    {CATEGORIAS_ESPEC.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                )}
              </div>
            )
          })}
        </div>
      )}
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
      {mover.error && <ErrorBanner error={mover.error} />}
      {moverAGrupo.error && <ErrorBanner error={moverAGrupo.error} />}
      {categoria.error && <ErrorBanner error={categoria.error} />}
    </div>
  )
}

type EstadoCola = 'pendiente' | 'subiendo' | 'error'

interface ColaItem {
  id: string
  file: File
  url: string
  grupo: TipoFuente
  corregida?: File
  /** La cámara detectó un cuadrilátero vigente al disparar -- una
   * `corregida` para este `id` viene en camino (async), así que subirlo
   * ESPERA un poco antes de mandar el original. La galería nunca la pone. */
  esperaCorregida: boolean
  estado: EstadoCola
  error?: unknown
}

//: Tope de espera por la corregida de UN item antes de subir el original
//: solo -- el cálculo de perspectiva tarda milisegundos, así que casi
//: siempre ya llegó; si no, se sube sin corrección y no se reintenta.
const TOPE_ESPERA_CORREGIDA_MS = 3000

function CapturaPanel({ params, modelo, onCerrar }: { params: CapturaParams; modelo: string; onCerrar: () => void }) {
  const qc = useQueryClient()
  const queryKey = ['fotos-fuentes-estado', params.modo, modelo, params.prefijo, params.numero]
  const estadoQuery = useQuery({ queryKey, queryFn: () => api.verEstado(params, modelo) })
  const cambiar = (nuevo: EstadoCaptura) => qc.setQueryData(queryKey, nuevo)

  const [grupoActivo, setGrupoActivo] = useState<TipoFuente>('MAN')
  // Fase 4: el servidor es la bandeja -- esta cola es solo el tramo entre
  // "el archivo ya existe en el cliente" y "el servidor confirmó que lo
  // recibió", nunca un lugar donde una foto se queda esperando "Subir".
  const [cola, setCola] = useState<ColaItem[]>([])
  const procesandoRef = useRef(false)
  // Espejo de `cola` para que la espera de la corregida (más abajo) pueda
  // leer el estado más reciente sin volver a disparar el efecto principal
  // en cada actualización -- `adjuntarCorregida` solo escribe en `cola`.
  const colaRef = useRef<ColaItem[]>([])
  useEffect(() => { colaRef.current = cola }, [cola])

  const camaraNativaRef = useRef<HTMLInputElement>(null)
  const galeriaRef = useRef<HTMLInputElement>(null)
  const pdfRef = useRef<HTMLInputElement>(null)
  const [camaraAbierta, setCamaraAbierta] = useState(false)
  const [camaraNoSoportada, setCamaraNoSoportada] = useState(false)
  const [vistaPrevia, setVistaPrevia] = useState<string | null>(null)

  // Fase 6: precalienta el Worker del escáner (singleton, 3.4s de carga de
  // OpenCV.js medidos) al entrar a la captura de este modelo -- antes de que
  // el usuario toque "Tomar fotos", para que la primera apertura de cámara
  // ya lo encuentre listo o casi.
  useEffect(() => {
    precalentarWorkerEscaner()
  }, [])

  const encolar = (id: string, file: File, grupo: TipoFuente, esperaCorregida = false) => {
    setCola((prev) => [...prev, { id, file, url: URL.createObjectURL(file), grupo, esperaCorregida, estado: 'pendiente' }])
  }
  const encolarArchivos = (files: FileList | null) => {
    if (!files) return
    Array.from(files).forEach((file) => encolar(nuevoId(), file, grupoActivo))
  }
  const adjuntarCorregida = (id: string, corregida: File) => {
    setCola((prev) => prev.map((it) => (it.id === id ? { ...it, corregida } : it)))
  }
  // Sondea `colaRef` hasta que la corregida de `id` aparezca o se cumpla el
  // tope -- nunca reintenta ni bloquea el resto de la cola, solo a ESTE item.
  const esperarCorregida = async (id: string): Promise<File | undefined> => {
    const limite = Date.now() + TOPE_ESPERA_CORREGIDA_MS
    while (Date.now() < limite) {
      const actual = colaRef.current.find((it) => it.id === id)?.corregida
      if (actual) return actual
      await new Promise((resolve) => setTimeout(resolve, 100))
    }
    return colaRef.current.find((it) => it.id === id)?.corregida
  }
  const reintentar = (id: string) => {
    setCola((prev) => prev.map((it) => (it.id === id ? { ...it, estado: 'pendiente', error: undefined } : it)))
  }
  // Saca el item de la cola y revoca su URL -- única salida que no viene de
  // una subida exitosa (esa la maneja el procesador, más abajo).
  const descartar = (id: string) => {
    setCola((prev) => {
      const item = prev.find((it) => it.id === id)
      if (item) URL.revokeObjectURL(item.url)
      return prev.filter((it) => it.id !== id)
    })
  }

  // Procesa la cola de a UNO, en el orden en que se agregaron -- si el de
  // adelante queda en 'error', se PAUSA ahí (nunca salta al siguiente: el
  // orden importa para el PDF) hasta que el usuario reintente o descarte.
  useEffect(() => {
    if (procesandoRef.current) return
    const item = cola[0]
    if (!item || item.estado !== 'pendiente') return
    procesandoRef.current = true
    setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, estado: 'subiendo' } : it)))
    ;(async () => {
      try {
        // Original y corregida salen JUNTOS, uno detrás del otro, con el
        // índice recién devuelto -- nunca un mapa id->índice aparte que se
        // desalinee si mientras tanto se reordena/borra/mueve de grupo.
        const corregida = item.esperaCorregida && !item.corregida
          ? await esperarCorregida(item.id)
          : item.corregida
        const nuevo = await api.agregarFoto(params, modelo, item.grupo, item.file)
        cambiar(nuevo)
        if (corregida) {
          const conCorreccion = await api.guardarCorregida(params, modelo, item.grupo, nuevo.indice_agregado, corregida)
          cambiar(conCorreccion)
        }
        setCola((prev) => {
          const actual = prev.find((it) => it.id === item.id)
          if (actual) URL.revokeObjectURL(actual.url)
          return prev.filter((it) => it.id !== item.id)
        })
      } catch (error) {
        setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, estado: 'error', error } : it)))
      } finally {
        procesandoRef.current = false
      }
    })()
    // `cambiar` se recrea cada render (cierra sobre `queryKey`) -- incluirla
    // dispararía el efecto en cada render, no solo cuando cambia la cola.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cola, params, modelo])

  // Aviso al cerrar la pestaña/recargar SOLO mientras algo de la cola no
  // terminó de subir -- un item en 'error' también cuenta (esa foto no
  // llegó al servidor todavía).
  useEffect(() => {
    if (cola.length === 0) return
    const avisar = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [cola.length])

  const importar = useMutation({
    mutationFn: (f: File) => api.importarManualPdf(params, modelo, f),
    onSuccess: cambiar,
  })

  // "Terminar" (solo independiente) ya no re-sube nada -- la cola siempre
  // está subiendo sola. Deshabilitado mientras quede algo pendiente, para
  // no liberar el candado con fotos todavía en camino.
  const terminar = useMutation({
    mutationFn: () => api.liberarCandado(modelo),
    onSuccess: onCerrar,
  })

  if (estadoQuery.isLoading) return <LoadingBlock label="Cargando la captura…" />
  if (estadoQuery.error) return <ErrorBanner error={estadoQuery.error} onRetry={() => estadoQuery.refetch()} />
  const estado = estadoQuery.data
  if (!estado) return null

  const subiendoN = cola.filter((it) => it.estado !== 'error').length

  return (
    <div className="flex flex-col gap-3">
      <section className="card-surface flex flex-col gap-2">
        <p className="text-sm font-medium">Observaciones de calidad al recibir</p>
        <ObservacionesForm params={params} modelo={modelo} observaciones={estado.observaciones} onGuardado={cambiar} />
      </section>

      {estado.existe_en_bd && (
        <div className="card-surface card-surface--warning">
          <p className="text-sm">
            Este modelo ya existe en la base productiva. Igual se puede capturar fuentes -- esto nunca escribe el Excel.
          </p>
        </div>
      )}

      <section className="card-surface flex flex-col gap-1">
        {GRUPOS.map((g) => (
          <GrupoResumen
            key={g.tipo} params={params} modelo={modelo} tipo={g.tipo} titulo={g.titulo} ayuda={g.ayuda}
            estado={estado} onCambio={cambiar} onVerGrande={setVistaPrevia}
          />
        ))}
      </section>

      <section className="card-surface flex flex-col gap-2">
        <p className="text-sm font-medium">Especificaciones -- sin fuente física</p>
        <NotaEspecForm params={params} modelo={modelo} clasificacion={estado.ESPEC.clasificacion} onGuardado={cambiar} />
      </section>

      <section className="card-surface flex flex-col gap-3">
        <p className="text-sm font-medium">Agregar fotos</p>
        {/* El grupo activo decide a dónde va cada foto que entra (cámara o
         * galería) -- ya no se elige por foto en una bandeja aparte. */}
        <div className="flex flex-wrap gap-2" role="tablist" aria-label="Grupo activo">
          {GRUPOS.map((g) => (
            <button
              key={g.tipo} type="button" role="tab" aria-selected={grupoActivo === g.tipo}
              className={`btn-secondary ${grupoActivo === g.tipo ? 'bg-[var(--color-info-bg)]' : ''}`}
              onClick={() => setGrupoActivo(g.tipo)}
            >
              {g.titulo}
            </button>
          ))}
        </div>

        {/* Fallback si `getUserMedia` no está disponible o el permiso se
         * niega -- la cámara integrada (CameraCapture) avisa por `onNoSoportado`. */}
        <input
          ref={camaraNativaRef} type="file" accept="image/*" capture="environment" multiple hidden
          onChange={(e) => { encolarArchivos(e.target.files); e.target.value = '' }}
        />
        <input
          ref={galeriaRef} type="file" accept="image/*" multiple hidden
          onChange={(e) => { encolarArchivos(e.target.files); e.target.value = '' }}
        />
        <input
          ref={pdfRef} type="file" accept="application/pdf" hidden
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) importar.mutate(f) }}
        />
        <div className="flex flex-wrap gap-2">
          <button
            type="button" className="btn-secondary"
            onClick={() => {
              // Chequeo SÍNCRONO, dentro del mismo gesto de este click: si
              // `getUserMedia` ni siquiera existe, el `.click()` nativo tiene
              // que salir de ACÁ (no de un catch async más adelante) para
              // que el navegador lo trate como originado por el usuario y
              // realmente abra el selector.
              if (!navigator.mediaDevices?.getUserMedia) {
                setCamaraNoSoportada(true)
                camaraNativaRef.current?.click()
                return
              }
              setCamaraAbierta(true)
            }}
          >
            📷 Tomar fotos
          </button>
          <button type="button" className="btn-secondary" onClick={() => galeriaRef.current?.click()}>🖼️ Elegir de galería</button>
          <button type="button" className="btn-secondary" disabled={importar.isPending} onClick={() => pdfRef.current?.click()}>
            {importar.isPending ? 'Importando…' : 'Importar PDF de manual'}
          </button>
        </div>
        {camaraNoSoportada && (
          <p className="text-sm text-[var(--color-text-muted)]">
            No se pudo abrir la cámara integrada -- se usó la cámara del sistema.
          </p>
        )}
        {importar.error && <ErrorBanner error={importar.error} />}

        {cola.length > 0 && (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-[var(--color-text-muted)]" role="status">
              {subiendoN > 0 ? `Subiendo ${subiendoN}…` : 'Hay fotos con error -- reintentá o descartá para seguir.'}
            </p>
            {cola.map((it) => (
              <div key={it.id} className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2">
                <img src={it.url} alt="" className="h-12 w-12 rounded object-cover" />
                <span className="text-sm">{GRUPOS.find((g) => g.tipo === it.grupo)?.titulo}</span>
                {it.estado === 'error' ? (
                  <>
                    <ErrorBanner error={it.error} onRetry={() => reintentar(it.id)} />
                    <button type="button" className="btn-secondary" onClick={() => descartar(it.id)}>Descartar</button>
                  </>
                ) : (
                  <span className="text-sm text-[var(--color-text-muted)]">
                    {it.estado === 'subiendo' ? 'Subiendo…' : 'En cola…'}
                  </span>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {vistaPrevia && <ImagePreview src={vistaPrevia} onCerrar={() => setVistaPrevia(null)} />}

      {camaraAbierta && (
        <CameraCapture<TipoFuente>
          grupos={GRUPOS.map((g) => ({ valor: g.tipo, etiqueta: g.titulo }))}
          grupoInicial={grupoActivo}
          escaneable={GRUPOS_ESCANEABLES}
          onCerrar={() => setCamaraAbierta(false)}
          onNoSoportado={() => {
            setCamaraAbierta(false)
            setCamaraNoSoportada(true)
            camaraNativaRef.current?.click()
          }}
          onCaptura={({ id, file, grupo, esperaCorregida }) => encolar(id, file, grupo, esperaCorregida)}
          onCorregida={adjuntarCorregida}
          estadoPorId={Object.fromEntries(cola.map((it) => [it.id, it.estado]))}
        />
      )}

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn-secondary" onClick={onCerrar}>Volver</button>
        {/* "Terminar" (solo independiente, packing no tiene candado que
         * liberar) libera el candado y cierra -- deshabilitado mientras
         * quede algo en la cola. */}
        {params.modo === 'independiente' && (
          <button
            type="button" className="btn-secondary"
            disabled={terminar.isPending || cola.length > 0}
            onClick={() => terminar.mutate()}
          >
            {terminar.isPending ? 'Terminando…' : 'Terminar'}
          </button>
        )}
      </div>
      {terminar.error && <ErrorBanner error={terminar.error} />}
    </div>
  )
}

export function FotosFuentesPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const modo = (searchParams.get('modo') as Modo) || 'packing'
  const prefijoUrl = searchParams.get('prefijo') ?? ''
  const numeroUrl = searchParams.get('numero') ?? ''
  const modeloUrl = searchParams.get('modelo')

  // Sin ningún parámetro (entrada desde el menú): si hay un packing
  // confirmado antes, reabrirlo directamente -- una sola vez, nunca en loop.
  const redirigido = useRef(false)
  useEffect(() => {
    if (redirigido.current || searchParams.size > 0) return
    redirigido.current = true
    const guardado = leerUltimoPacking()
    if (guardado) setSearchParams({ modo: 'packing', prefijo: guardado.prefijo, numero: guardado.numero }, { replace: true })
  }, [searchParams, setSearchParams])

  const elegirModo = (nuevo: Modo) => setSearchParams({ modo: nuevo }, { replace: true })

  const confirmarPacking = (prefijo: string, numero: string) => {
    guardarUltimoPacking(prefijo, numero)
    setSearchParams({ modo: 'packing', prefijo, numero }, { replace: true })
  }

  const cambiarPacking = () => {
    borrarUltimoPacking()
    setSearchParams({ modo: 'packing' }, { replace: true })
  }

  // Abrir un modelo SÍ crea una entrada de historial (a diferencia de todo
  // lo demás acá, que reemplaza) -- así "Volver"/atrás del navegador saca
  // al usuario del modelo y lo deja en la grilla o el selector, nunca fuera
  // de la página entera.
  const abrirModelo = (nuevoModelo: string) => {
    const params: Record<string, string> = { modo, modelo: nuevoModelo }
    if (modo === 'packing') { params.prefijo = prefijoUrl; params.numero = numeroUrl }
    setSearchParams(params)
  }

  const fallbackVolver = modo === 'packing' && prefijoUrl && numeroUrl
    ? `/fotos-fuentes?modo=packing&prefijo=${encodeURIComponent(prefijoUrl)}&numero=${encodeURIComponent(numeroUrl)}`
    : '/fotos-fuentes?modo=independiente'
  const volver = useVolver(fallbackVolver)

  if (modeloUrl) {
    const params: CapturaParams = modo === 'packing'
      ? { modo: 'packing', prefijo: prefijoUrl, numero: Number(numeroUrl) }
      : { modo: 'independiente' }
    return (
      <div className="mx-auto flex max-w-xl flex-col gap-3">
        <h1 className="text-xl font-semibold">Fotos de fuentes -- {modeloUrl}</h1>
        <CapturaPanel params={params} modelo={modeloUrl} onCerrar={volver} />
      </div>
    )
  }

  // Fase 5: con un packing confirmado, la grilla de comparación de calidad
  // usa todo el ancho disponible (tarjetas grandes, 2 imágenes lado a lado)
  // -- CapturaPanel (arriba) se queda en max-w-xl, y el selector/formulario
  // de packing sin confirmar todavía tampoco necesita el ancho extra.
  const grillaAncha = modo === 'packing' && prefijoUrl !== '' && numeroUrl !== ''

  return (
    <div className={`mx-auto flex flex-col gap-3 ${grillaAncha ? 'max-w-6xl' : 'max-w-xl'}`}>
      <h1 className="text-xl font-semibold">Fotos de fuentes</h1>
      <div className="flex gap-2" role="tablist">
        <button
          type="button" role="tab" aria-selected={modo === 'packing'}
          className={`btn-secondary ${modo === 'packing' ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => elegirModo('packing')}
        >
          Por packing
        </button>
        <button
          type="button" role="tab" aria-selected={modo === 'independiente'}
          className={`btn-secondary ${modo === 'independiente' ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => elegirModo('independiente')}
        >
          Independiente
        </button>
      </div>
      {modo === 'packing' ? (
        <SelectorPacking
          prefijoConfirmado={prefijoUrl} numeroConfirmado={numeroUrl}
          onConfirmar={confirmarPacking} onCambiar={cambiarPacking} onAbrir={abrirModelo}
        />
      ) : (
        <SelectorIndependiente onAbrir={abrirModelo} />
      )}
    </div>
  )
}
