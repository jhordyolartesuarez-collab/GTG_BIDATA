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
import { CATEGORIAS_ESPEC } from '../../api/fotosFuentes'
import type {
  CapturaParams, CategoriaEspec, ChipObservacion, ClasificacionEspec, EstadoCaptura, Modo, Observaciones, TipoFuente,
} from '../../api/fotosFuentes'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { useAuth } from '../auth/AuthContext'
import { CameraCapture } from '../../components/camera/CameraCapture'
import { precalentarWorkerEscaner } from '../../components/camera/scannerWorkerSingleton'
import { VisorImagen, type ItemVisor } from '../../components/images/VisorImagen'
import { PackingPrefijoNumero } from '../togroup-pipeline/PackingPrefijoNumero'
import { CatalogoPackingGrid, FiltroSoloNuevosTabs } from './CatalogoPackingGrid'
import { useVolver } from '../../utils/useVolver'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ObservacionChips } from './ObservacionChips'
import { GRUPOS_CAMARA } from './reglasFotos'
import { grabacionSoportada } from '../../components/camera/useGrabadorVideo'

const GRUPOS: { tipo: TipoFuente; titulo: string; ayuda: string }[] = [
  { tipo: 'MAN', titulo: 'Manual', ayuda: 'Una foto por página, en orden. También se puede importar un PDF ya armado.' },
  { tipo: 'ESPEC', titulo: 'Especificaciones', ayuda: 'Placa, sticker, etiqueta de caja, tabla, grabado, accesorios, advertencias o medidas.' },
  { tipo: 'ALLI', titulo: 'Producto', ayuda: 'La primera foto debe ser el producto completo.' },
  { tipo: 'OBS', titulo: 'Evidencia', ayuda: 'Fotos que muestran la observación de calidad (caja, accesorio, diferencia). Van en su propia carpeta.' },
]

const SIN_FOTOS = { fotos: 0, importado: false, versiones: [] as (string | null)[] }

// Fase 2 (escáner en vivo): solo Manual/Especificaciones son páginas o
// placas que conviene enderezar -- Producto son fotos del objeto en sí,
// donde corregir perspectiva no tiene sentido.
const GRUPOS_ESCANEABLES: TipoFuente[] = ['MAN', 'ESPEC']

// Fase 3: mismo tamaño táctil que el resto de la app (`min-h-11`, ver el
// comentario de `.btn-secondary` en index.css) -- los `<select>` chicos y de
// poco contraste son difíciles de usar con el dedo.
const SELECT_CLASS = 'input-field min-h-11 text-base'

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

function SelectorPacking({ prefijoConfirmado, numeroConfirmado, onConfirmar, onCambiar, onAbrir }: {
  prefijoConfirmado: string; numeroConfirmado: string
  onConfirmar: (prefijo: string, numero: string) => void
  onCambiar: () => void
  onAbrir: (modelo: string) => void
}) {
  const [prefijo, setPrefijo] = useState(prefijoConfirmado)
  const [numero, setNumero] = useState(numeroConfirmado)
  const confirmado = prefijoConfirmado !== '' && numeroConfirmado !== ''

  // Fase 6: filtro "Solo nuevos" (por defecto) / "Todos" -- persistido en la
  // URL, mismo patrón REPLACE que el resto del estado de esta pantalla
  // (`useSearchParams` propio: es un filtro de ESTA vista, no algo que
  // `FotosFuentesPage` necesite conocer más arriba).
  const [searchParams, setSearchParams] = useSearchParams()
  // "Todos" es el valor de siempre; solo `?nuevos=1` filtra a los modelos NEW.
  const todos = searchParams.get('nuevos') !== '1'
  const elegirTodos = (valor: boolean) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.delete('nuevos'); else params.set('nuevos', '1')
    setSearchParams(params, { replace: true })
  }

  if (!confirmado) {
    return (
      <section className="card-surface flex flex-col gap-3">
        <PackingPrefijoNumero prefijo={prefijo} numero={numero} onPrefijoChange={setPrefijo} onNumeroChange={setNumero} disabled={false} />
        <button
          type="button" className="btn-secondary self-start"
          disabled={!prefijo.trim() || !numero.trim()}
          onClick={() => onConfirmar(prefijo.trim(), numero.trim())}
        >
          Buscar modelos
        </button>
      </section>
    )
  }

  return (
    <section className="flex flex-col gap-3">
      <div className="card-surface flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">Packing {prefijoConfirmado}-{numeroConfirmado}</p>
          <div className="flex flex-wrap gap-2">
            {/* Fase 7: la plantilla es la MISMA grilla, en su propia ventana
             * (más espacio) -- se abre con el packing y el filtro actual.
             * 2026-10-02: ventana del navegador aparte (no pestaña), a pantalla
             * completa, para seguir usando el sistema en la otra. En el celular
             * el navegador la abre igual como pestaña. */}
            <button
              type="button" className="btn-secondary"
              onClick={() => window.open(
                `/fotos-fuentes/plantilla?prefijo=${encodeURIComponent(prefijoConfirmado)}&numero=${encodeURIComponent(numeroConfirmado)}${todos ? '' : '&nuevos=1'}`,
                '_blank',
                `popup,left=0,top=0,width=${window.screen.availWidth},height=${window.screen.availHeight}`,
              )}
            >
              Abrir en ventana propia
            </button>
            <button type="button" className="btn-secondary" onClick={onCambiar}>Cambiar packing</button>
          </div>
        </div>
        <FiltroSoloNuevosTabs todos={todos} onChange={elegirTodos} />
      </div>
      <CatalogoPackingGrid
        prefijo={prefijoConfirmado} numero={numeroConfirmado} todos={todos}
        onAbrir={onAbrir} onVerTodos={elegirTodos}
      />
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
  const confirm = useConfirm()
  const { user } = useAuth()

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
            className="input-field min-h-11 flex-1 text-base"
            autoFocus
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
              {/* Solo ADMINISTRADOR puede liberar el candado de OTRO dispositivo
                  (el backend lo rechaza igual, ver fotos_fuentes.py:liberar_candado)
                  -- ocultarlo para CONTROL_CALIDAD evita un intento que solo
                  terminaría en un error sin ningún mensaje visible. */}
              {user?.role === 'ADMINISTRADOR' && (
                <button
                  type="button" className="btn-secondary mt-2" disabled={liberarForzado.isPending}
                  onClick={async () => {
                    if (
                      await confirm(
                        `¿Liberar la captura de ${candado.data!.modelo}, que está tomando otro dispositivo?`,
                        { tono: 'danger' },
                      )
                    ) {
                      liberarForzado.mutate()
                    }
                  }}
                >
                  {liberarForzado.isPending ? 'Liberando…' : 'Liberar como administrador'}
                </button>
              )}
              {liberarForzado.error && <ErrorBanner error={liberarForzado.error} />}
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
      <ObservacionChips chips={chips} onAlternar={alternar} />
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
  estado: EstadoCaptura; onCambio: (e: EstadoCaptura) => void
  /** Abre el visor con las fotos de este grupo, empezando en la `inicio`. */
  onVerGrande: (items: ItemVisor[], inicio: number) => void
}) {
  const grupo = estado[tipo] ?? SIN_FOTOS
  const cantidad = grupo.fotos
  const importado = grupo.importado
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

  // Lo que ve el visor: el archivo guardado (no la miniatura de 240 px), con la miniatura
  // ya cacheada mientras baja y flechas para recorrer todas las fotos del grupo.
  const itemsDelGrupo: ItemVisor[] = Array.from({ length: cantidad }, (_, i) => ({
    src: api.fotoOriginalUrl(params, modelo, tipo, i, grupo.versiones[i]),
    srcInicial: api.miniaturaUrl(params, modelo, tipo, i, grupo.versiones[i]),
    nombre: `${modelo}_${tipo}_${String(i + 1).padStart(3, '0')}.jpg`,
  }))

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
            const url = api.miniaturaUrl(params, modelo, tipo, i, grupo.versiones[i])
            return (
              <div key={i} className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2">
                <button type="button" onClick={() => onVerGrande(itemsDelGrupo, i)} aria-label="Ver foto en grande">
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
                    <option key={g.tipo} value={g.tipo} disabled={g.tipo !== tipo && Boolean(estado[g.tipo]?.importado)}>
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

/** Videos del modelo: se graban DENTRO del sistema, con la cámara de la app (nunca con la cámara
 * nativa del teléfono, que saca al usuario de la aplicación). Los graba `CameraCapture`, que los
 * entrega a la cola de subida de `CapturaPanel`; acá solo se ven y se borran. Solo si el
 * navegador no puede grabar (muy viejo) se ofrece elegir un video ya hecho. */
function VideosResumen({ params, modelo, estado, onCambio, onGrabar, subiendo }: {
  params: CapturaParams; modelo: string; estado: EstadoCaptura; onCambio: (e: EstadoCaptura) => void
  onGrabar: () => void
  /** Hay un video subiendo ahora (de la cola de CapturaPanel). */
  subiendo: boolean
}) {
  const confirm = useConfirm()
  const inputRef = useRef<HTMLInputElement>(null)
  const cantidad = estado.VIDEO?.videos ?? 0
  const subir = useMutation({ mutationFn: (f: File) => api.agregarVideo(params, modelo, f), onSuccess: onCambio })
  const eliminar = useMutation({ mutationFn: (i: number) => api.eliminarVideo(params, modelo, i), onSuccess: onCambio })
  const soportada = grabacionSoportada() && Boolean(navigator.mediaDevices?.getUserMedia)
  useEffect(() => {
    if (!subir.isPending) return
    const avisar = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [subir.isPending])

  return (
    <section className="card-surface flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-medium">Videos</p>
          <p className="text-xs text-[var(--color-text-muted)]">Del producto en buen estado: cómo funciona, un ruido, una pieza suelta. Se graban aquí mismo.</p>
        </div>
        <span className="text-sm">{cantidad} video(s)</span>
      </div>
      {soportada ? (
        <button type="button" className="btn-secondary self-start" disabled={subiendo} onClick={onGrabar}>
          {subiendo ? 'Subiendo video…' : '🎥 Grabar video'}
        </button>
      ) : (
        <>
          <p className="text-sm text-[var(--color-text-muted)]">Este navegador no puede grabar dentro del sistema: elige un video ya grabado.</p>
          <input
            ref={inputRef} type="file" accept="video/*" hidden
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) subir.mutate(f) }}
          />
          <button type="button" className="btn-secondary self-start" disabled={subir.isPending} onClick={() => inputRef.current?.click()}>
            {subir.isPending ? 'Subiendo video…' : '📁 Elegir video'}
          </button>
        </>
      )}
      {subir.error && subir.variables && (
        <ErrorBanner error={subir.error} onRetry={() => subir.mutate(subir.variables!)} />
      )}
      {Array.from({ length: cantidad }, (_, i) => (
        <div key={i} className="flex flex-col gap-1 rounded-md border border-[var(--color-border)] p-2">
          <video src={api.videoUrl(params, modelo, i)} controls playsInline preload="metadata" className="max-h-64 w-full rounded bg-black" />
          <button
            type="button" className="btn-secondary self-start" disabled={eliminar.isPending}
            onClick={async () => {
              if (await confirm('¿Borrar este video?', { tono: 'danger', textoConfirmar: 'Borrar' })) eliminar.mutate(i)
            }}
          >
            Borrar video
          </button>
        </div>
      ))}
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
    </section>
  )
}

type EstadoCola = 'pendiente' | 'subiendo' | 'error'

interface ColaItem {
  id: string
  file: Blob
  url: string
  grupo: TipoFuente
  /** Un video grabado en la cámara de la app: sube a `VIDEO/`. */
  video?: boolean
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

/** Exportado -- Fase 7: la plantilla en ventana propia (`FotosFuentesPlantillaPage`)
 * lo reusa tal cual para abrir la captura de un modelo dentro de la misma ventana. */
export function CapturaPanel({ params, modelo, onCerrar }: { params: CapturaParams; modelo: string; onCerrar: () => void }) {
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
  // Se abrió desde "Grabar video": la cámara arranca directo en la grabadora.
  const [camaraEnVideo, setCamaraEnVideo] = useState(false)
  const [camaraNoSoportada, setCamaraNoSoportada] = useState(false)
  const [vistaPrevia, setVistaPrevia] = useState<{ items: ItemVisor[]; inicio: number } | null>(null)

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
  const encolarVideo = (id: string, video: Blob) => {
    setCola((prev) => [...prev, { id, file: video, url: URL.createObjectURL(video), grupo: 'ALLI', video: true, esperaCorregida: false, estado: 'pendiente' }])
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
        if (item.video) {
          cambiar(await api.agregarVideo(params, modelo, item.file))
        } else {
          const corregida = item.esperaCorregida && !item.corregida
            ? await esperarCorregida(item.id)
            : item.corregida
          const nuevo = await api.agregarFoto(params, modelo, item.grupo, item.file)
          cambiar(nuevo)
          if (corregida) {
            const conCorreccion = await api.guardarCorregida(params, modelo, item.grupo, nuevo.indice_agregado, corregida)
            cambiar(conCorreccion)
          }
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
            estado={estado} onCambio={cambiar} onVerGrande={(items, inicio) => setVistaPrevia({ items, inicio })}
          />
        ))}
      </section>

      <VideosResumen
        params={params} modelo={modelo} estado={estado} onCambio={cambiar}
        subiendo={cola.some((it) => it.video)}
        onGrabar={() => { setCamaraEnVideo(true); setGrupoActivo('ALLI'); setCamaraAbierta(true) }}
      />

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
              setCamaraEnVideo(false)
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
                {it.video
                  ? <span className="flex h-12 w-12 items-center justify-center rounded bg-[var(--color-neutral-bg)]" aria-hidden="true">🎥</span>
                  : <img src={it.url} alt="" className="h-12 w-12 rounded object-cover" />}
                <span className="text-sm">{it.video ? 'Video' : GRUPOS.find((g) => g.tipo === it.grupo)?.titulo}</span>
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

      {vistaPrevia && <VisorImagen items={vistaPrevia.items} inicio={vistaPrevia.inicio} onCerrar={() => setVistaPrevia(null)} />}

      {camaraAbierta && (
        <CameraCapture<TipoFuente>
          grupos={GRUPOS_CAMARA}
          grupoInicial={grupoActivo}
          escaneable={GRUPOS_ESCANEABLES}
          empezarEnVideo={camaraEnVideo}
          onVideo={({ id, blob }) => encolarVideo(id, blob)}
          onCerrar={() => setCamaraAbierta(false)}
          onNoSoportado={() => {
            setCamaraAbierta(false)
            setCamaraNoSoportada(true)
            camaraNativaRef.current?.click()
          }}
          onCaptura={({ id, file, grupo, esperaCorregida }) => encolar(id, file, grupo, esperaCorregida)}
          onCorregida={adjuntarCorregida}
          estadoPorId={Object.fromEntries(cola.map((it) => [it.id, it.estado]))}
          referenciaUrl={api.fotoReferenciaUrl(modelo, true)}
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
  useDocumentTitle(modeloUrl ? `Fotos de fuentes -- ${modeloUrl}` : 'Fotos de fuentes')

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
        <h1 className="page-title">Fotos de fuentes -- {modeloUrl}</h1>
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
      <h1 className="page-title">Fotos de fuentes</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Sube fotos del producto para el catálogo, por packing o por Modelo/SKU directo.
      </p>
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
