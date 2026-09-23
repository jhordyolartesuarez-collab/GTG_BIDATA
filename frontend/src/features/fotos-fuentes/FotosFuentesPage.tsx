// Fotos del equipo como fuentes TOGroup (MAN/ESPEC/ALLI), fase 1 de
// docs/CAPTURA_FUENTES_EQUIPO.md. Dos modos (packing / independiente) y una
// bandeja estilo WhatsApp: se toman/eligen varias fotos, quedan ahí sin subir
// todavía, y se asignan por grupo antes de "Enviar".
import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { CATEGORIAS_ESPEC } from '../../api/fotosFuentes'
import type { CapturaParams, CategoriaEspec, ClasificacionEspec, EstadoCaptura, Modo, TipoFuente } from '../../api/fotosFuentes'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { CameraCapture } from '../../components/camera/CameraCapture'
import { ImagePreview } from '../../components/images/ImagePreview'
import { PackingPrefijoNumero } from '../togroup-pipeline/PackingPrefijoNumero'
import { CODIGO_PACKING_SIN_NEW, PackingSinNewBanner } from '../togroup-pipeline/togroupPipelineShared'
import { ApiClientError } from '../../api/client'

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
// comentario de `.btn-secondary` en index.css) -- los `<select>` de la
// bandeja eran chicos y de poco contraste para usar con el dedo.
const SELECT_CLASS = 'min-h-11 rounded-md border border-[var(--color-border)] bg-transparent px-3 text-base'

interface TrayItem {
  id: string
  file: File
  url: string
  grupo: TipoFuente | ''
  categoria: CategoriaEspec | ''
  /** Fase 2: versión con perspectiva corregida, si el escáner detectó un
   * cuadrilátero al disparar. Se sube aparte, después del original. */
  corregida?: File
}

const nuevoId = () => Math.random().toString(36).slice(2)

function SelectorPacking({ onAbrir }: { onAbrir: (modelo: string, prefijo: string, numero: number) => void }) {
  const [prefijo, setPrefijo] = useState('')
  const [numero, setNumero] = useState('')
  // Fase 3, Tanda B: la grilla de tarjetas (catálogo, orden de ZK) reemplaza
  // la lista de botones (orden del packing) -- misma acción "Buscar", un
  // solo pedido más rico en vez de la lista simple de antes.
  const catalogo = useMutation({
    mutationFn: () => api.catalogoPacking(prefijo.trim(), Number(numero)),
  })
  const sinNew = catalogo.error instanceof ApiClientError && catalogo.error.codigo === CODIGO_PACKING_SIN_NEW
  return (
    <section className="card-surface flex flex-col gap-3">
      <PackingPrefijoNumero
        prefijo={prefijo} numero={numero}
        onPrefijoChange={setPrefijo} onNumeroChange={setNumero}
        disabled={catalogo.isPending}
      />
      <button
        type="button" className="btn-secondary self-start"
        disabled={!prefijo.trim() || !numero.trim() || catalogo.isPending}
        onClick={() => catalogo.mutate()}
      >
        {catalogo.isPending ? 'Buscando…' : 'Buscar modelos NEW'}
      </button>
      {sinNew ? <PackingSinNewBanner /> : catalogo.error && <ErrorBanner error={catalogo.error} />}
      {catalogo.data && (
        catalogo.data.tarjetas.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">Sin modelos NEW en este packing.</p>
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {catalogo.data.tarjetas.map((t) => (
              <button
                key={t.modelo} type="button"
                className="card-surface interactive-card flex flex-col gap-1 p-2 text-left"
                onClick={() => onAbrir(t.modelo, prefijo.trim(), Number(numero))}
              >
                {t.tiene_foto ? (
                  <img src={api.fotoCatalogoUrl(t.modelo)} alt="" className="aspect-square w-full rounded object-cover" />
                ) : (
                  <div className="flex aspect-square w-full items-center justify-center rounded bg-[var(--color-neutral-bg)] text-xs text-[var(--color-text-muted)]">
                    sin foto
                  </div>
                )}
                <p className="text-sm font-semibold">{t.modelo}</p>
                {t.descripcion && <p className="line-clamp-2 text-xs text-[var(--color-text-muted)]">{t.descripcion}</p>}
                {t.sku && <p className="text-xs text-[var(--color-text-muted)]">SKU {t.sku}</p>}
                {t.excel_row === null && <p className="text-xs text-[var(--color-warning)]">Sin fila en ZK</p>}
              </button>
            ))}
          </div>
        )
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

function GrupoResumen({ params, modelo, tipo, titulo, ayuda, cantidad, importado, onCambio, onVerGrande }: {
  params: CapturaParams; modelo: string; tipo: TipoFuente; titulo: string; ayuda: string
  cantidad: number; importado: boolean; onCambio: (e: EstadoCaptura) => void; onVerGrande: (url: string) => void
}) {
  const eliminar = useMutation({
    mutationFn: () => api.eliminarFoto(params, modelo, tipo, cantidad - 1),
    onSuccess: onCambio,
  })
  const mover = useMutation({
    mutationFn: ({ indice, hacia }: { indice: number; hacia: 'arriba' | 'abajo' }) =>
      api.moverFoto(params, modelo, tipo, indice, hacia),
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
        <div className="flex gap-2 overflow-x-auto">
          {Array.from({ length: cantidad }, (_, i) => {
            const url = api.miniaturaUrl(params, modelo, tipo, i)
            return (
              <div key={i} className="flex shrink-0 flex-col items-center gap-1">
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
              </div>
            )
          })}
        </div>
      )}
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
      {mover.error && <ErrorBanner error={mover.error} />}
    </div>
  )
}

function CapturaPanel({ params, modelo, onCerrar }: { params: CapturaParams; modelo: string; onCerrar: () => void }) {
  const qc = useQueryClient()
  const queryKey = ['fotos-fuentes-estado', params.modo, modelo, params.prefijo, params.numero]
  const estadoQuery = useQuery({ queryKey, queryFn: () => api.verEstado(params, modelo) })
  const cambiar = (nuevo: EstadoCaptura) => qc.setQueryData(queryKey, nuevo)

  const [tray, setTray] = useState<TrayItem[]>([])
  const camaraNativaRef = useRef<HTMLInputElement>(null)
  const galeriaRef = useRef<HTMLInputElement>(null)
  const pdfRef = useRef<HTMLInputElement>(null)
  const [camaraAbierta, setCamaraAbierta] = useState(false)
  const [camaraNoSoportada, setCamaraNoSoportada] = useState(false)
  const [vistaPrevia, setVistaPrevia] = useState<string | null>(null)

  const agregarATray = (files: FileList | null) => {
    if (!files) return
    setTray((prev) => [
      ...prev,
      ...Array.from(files).map((file) => ({ id: nuevoId(), file, url: URL.createObjectURL(file), grupo: '' as const, categoria: '' as const })),
    ])
  }
  const quitarDeTray = (id: string) => {
    setTray((prev) => {
      const item = prev.find((t) => t.id === id)
      if (item) URL.revokeObjectURL(item.url)
      return prev.filter((t) => t.id !== id)
    })
  }
  // Reordenar en la bandeja es solo el array local -- todavía no se subió
  // nada, así que no hay ninguna llamada al servidor.
  const moverEnTray = (id: string, hacia: 'arriba' | 'abajo') => {
    setTray((prev) => {
      const i = prev.findIndex((t) => t.id === id)
      const j = hacia === 'arriba' ? i - 1 : i + 1
      if (i < 0 || j < 0 || j >= prev.length) return prev
      const copia = [...prev]
      ;[copia[i], copia[j]] = [copia[j], copia[i]]
      return copia
    })
  }
  // "Subir" nunca descarta fotos en silencio: mientras quede alguna sin
  // grupo, queda deshabilitado hasta que se asigne o se quite de la bandeja.
  const sinAsignar = tray.filter((t) => t.grupo === '').length

  const importar = useMutation({
    mutationFn: (f: File) => api.importarManualPdf(params, modelo, f),
    onSuccess: cambiar,
  })

  // Fase 3: "Subir" y "Terminar" ya no son un solo paso -- el usuario pidió
  // explícitamente poder seguir agregando después de subir, sin que la
  // pantalla se cierre y "parezca que se perdió todo". `subirBandeja` es la
  // parte compartida; "Terminar" (solo independiente) la corre una última
  // vez por si quedó algo pendiente y recién ahí libera y cierra.
  const subirBandeja = async () => {
    // Secuencial: cada foto reconstruye el PDF, en paralelo se pisarían.
    for (const item of tray.filter((t) => t.grupo !== '')) {
      const nuevo = await api.agregarFoto(
        params, modelo, item.grupo as TipoFuente, item.file,
        item.grupo === 'ESPEC' && item.categoria ? item.categoria : undefined,
      )
      cambiar(nuevo)
      quitarDeTray(item.id)
      if (item.corregida) {
        // `indice_agregado`, no `nuevo[tipo].fotos - 1`: en modo packing
        // otro dispositivo puede subir una foto al mismo grupo entre
        // medio, y ese conteo recalculado apuntaría a la foto ajena.
        const conCorreccion = await api.guardarCorregida(
          params, modelo, item.grupo as TipoFuente, nuevo.indice_agregado, item.corregida,
        )
        cambiar(conCorreccion)
      }
    }
  }

  const subir = useMutation({ mutationFn: subirBandeja })
  const terminar = useMutation({
    mutationFn: async () => {
      await subirBandeja()
      await api.liberarCandado(modelo)
    },
    onSuccess: onCerrar,
  })

  if (estadoQuery.isLoading) return <LoadingBlock label="Cargando la captura…" />
  if (estadoQuery.error) return <ErrorBanner error={estadoQuery.error} onRetry={() => estadoQuery.refetch()} />
  const estado = estadoQuery.data
  if (!estado) return null

  return (
    <div className="flex flex-col gap-3">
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
            cantidad={estado[g.tipo].fotos} importado={estado[g.tipo].importado} onCambio={cambiar}
            onVerGrande={setVistaPrevia}
          />
        ))}
      </section>

      <section className="card-surface flex flex-col gap-2">
        <p className="text-sm font-medium">Especificaciones -- sin fuente física</p>
        <NotaEspecForm params={params} modelo={modelo} clasificacion={estado.ESPEC.clasificacion} onGuardado={cambiar} />
      </section>

      <section className="card-surface flex flex-col gap-3">
        <p className="text-sm font-medium">Bandeja</p>
        {/* Fallback si `getUserMedia` no está disponible o el permiso se
         * niega -- la cámara integrada (CameraCapture) avisa por `onNoSoportado`. */}
        <input
          ref={camaraNativaRef} type="file" accept="image/*" capture="environment" multiple hidden
          onChange={(e) => { agregarATray(e.target.files); e.target.value = '' }}
        />
        <input
          ref={galeriaRef} type="file" accept="image/*" multiple hidden
          onChange={(e) => { agregarATray(e.target.files); e.target.value = '' }}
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
              // realmente abra el selector -- confirmado que el fallback
              // async solo (el de CameraCapture->onNoSoportado) no subía
              // nada en la prueba real del 2026-09-22.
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

        {tray.length > 0 && (
          <div className="flex flex-col gap-2">
            {tray.map((item, i) => (
              <div key={item.id} className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2">
                <button type="button" onClick={() => setVistaPrevia(item.url)} aria-label="Ver foto en grande">
                  <img src={item.url} alt="" className="h-14 w-14 rounded object-cover" />
                </button>
                <div className="flex flex-col gap-1">
                  <button
                    type="button" className="btn-secondary px-1.5 py-0.5 text-xs" aria-label="Mover antes"
                    disabled={i === 0}
                    onClick={() => moverEnTray(item.id, 'arriba')}
                  >
                    ↑
                  </button>
                  <button
                    type="button" className="btn-secondary px-1.5 py-0.5 text-xs" aria-label="Mover después"
                    disabled={i === tray.length - 1}
                    onClick={() => moverEnTray(item.id, 'abajo')}
                  >
                    ↓
                  </button>
                </div>
                <select
                  value={item.grupo}
                  onChange={(e) => {
                    const grupo = e.target.value as TipoFuente | ''
                    setTray((prev) => prev.map((t) => (t.id === item.id ? { ...t, grupo } : t)))
                  }}
                  className={SELECT_CLASS}
                >
                  <option value="">Sin asignar</option>
                  <option value="MAN">Manual</option>
                  <option value="ESPEC">Especificaciones</option>
                  <option value="ALLI">Producto</option>
                </select>
                {item.grupo === 'ESPEC' && (
                  <select
                    value={item.categoria}
                    onChange={(e) => {
                      const categoria = e.target.value as CategoriaEspec | ''
                      setTray((prev) => prev.map((t) => (t.id === item.id ? { ...t, categoria } : t)))
                    }}
                    className={SELECT_CLASS}
                  >
                    <option value="">Sin categoría</option>
                    {CATEGORIAS_ESPEC.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                )}
                <button type="button" className="btn-secondary" onClick={() => quitarDeTray(item.id)}>Quitar</button>
              </div>
            ))}
          </div>
        )}
      </section>

      {vistaPrevia && <ImagePreview src={vistaPrevia} onCerrar={() => setVistaPrevia(null)} />}

      {camaraAbierta && (
        <CameraCapture<TipoFuente>
          grupos={GRUPOS.map((g) => ({ valor: g.tipo, etiqueta: g.titulo }))}
          grupoInicial="MAN"
          escaneable={GRUPOS_ESCANEABLES}
          onCerrar={() => setCamaraAbierta(false)}
          onNoSoportado={() => {
            setCamaraAbierta(false)
            setCamaraNoSoportada(true)
            camaraNativaRef.current?.click()
          }}
          onListo={(capturadas) => {
            setTray((prev) => [
              ...prev,
              ...capturadas.map((c) => ({
                id: nuevoId(), file: c.file, url: URL.createObjectURL(c.file), grupo: c.grupo, categoria: '' as const,
                corregida: c.corregida,
              })),
            ])
            setCamaraAbierta(false)
          }}
        />
      )}

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button" className="btn-secondary"
          onClick={() => {
            if (tray.length === 0 || window.confirm('¿Salir? Las fotos sin subir de la bandeja se pierden.')) {
              tray.forEach((t) => URL.revokeObjectURL(t.url))
              onCerrar()
            }
          }}
        >
          Volver
        </button>
        <button
          type="button"
          className={`rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${subir.isPending ? 'button-loading' : ''}`}
          disabled={subir.isPending || tray.length === 0 || sinAsignar > 0}
          onClick={() => subir.mutate()}
        >
          {subir.isPending ? 'Subiendo…' : 'Subir'}
        </button>
        {/* Fase 3: "Subir" ya no cierra la pantalla -- se sigue viendo/
         * agregando a la MISMA captura. "Terminar" (solo independiente,
         * packing no tiene candado que liberar) es el paso explícito que
         * sube lo que quede pendiente, libera y recién ahí cierra. */}
        {params.modo === 'independiente' && (
          <button
            type="button" className="btn-secondary"
            disabled={terminar.isPending || sinAsignar > 0}
            onClick={() => terminar.mutate()}
          >
            {terminar.isPending ? 'Terminando…' : 'Terminar'}
          </button>
        )}
        {sinAsignar > 0 && (
          <span className="text-sm text-[var(--color-danger)]">
            {sinAsignar} foto(s) sin grupo -- asignalas o quitalas antes de subir.
          </span>
        )}
      </div>
      {subir.error && <ErrorBanner error={subir.error} />}
      {terminar.error && <ErrorBanner error={terminar.error} />}
    </div>
  )
}

export function FotosFuentesPage() {
  const [modo, setModo] = useState<Modo>('packing')
  const [seleccion, setSeleccion] = useState<{ params: CapturaParams; modelo: string } | null>(null)

  if (seleccion) {
    return (
      <div className="mx-auto flex max-w-xl flex-col gap-3">
        <h1 className="text-xl font-semibold">Fotos de fuentes -- {seleccion.modelo}</h1>
        <CapturaPanel params={seleccion.params} modelo={seleccion.modelo} onCerrar={() => setSeleccion(null)} />
      </div>
    )
  }

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-3">
      <h1 className="text-xl font-semibold">Fotos de fuentes</h1>
      <div className="flex gap-2" role="tablist">
        <button
          type="button" role="tab" aria-selected={modo === 'packing'}
          className={`btn-secondary ${modo === 'packing' ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => setModo('packing')}
        >
          Por packing
        </button>
        <button
          type="button" role="tab" aria-selected={modo === 'independiente'}
          className={`btn-secondary ${modo === 'independiente' ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => setModo('independiente')}
        >
          Independiente
        </button>
      </div>
      {modo === 'packing' ? (
        <SelectorPacking onAbrir={(modelo, prefijo, numero) => setSeleccion({ params: { modo: 'packing', prefijo, numero }, modelo })} />
      ) : (
        <SelectorIndependiente onAbrir={(modelo) => setSeleccion({ params: { modo: 'independiente' }, modelo })} />
      )}
    </div>
  )
}
