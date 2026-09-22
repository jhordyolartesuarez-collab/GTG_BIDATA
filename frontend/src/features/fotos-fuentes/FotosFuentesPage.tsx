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

const GRUPOS: { tipo: TipoFuente; titulo: string; ayuda: string }[] = [
  { tipo: 'MAN', titulo: 'Manual', ayuda: 'Una foto por página, en orden. También se puede importar un PDF ya armado.' },
  { tipo: 'ESPEC', titulo: 'Especificaciones', ayuda: 'Placa, sticker, etiqueta de caja, tabla, grabado, accesorios, advertencias o medidas.' },
  { tipo: 'ALLI', titulo: 'Producto', ayuda: 'La primera foto debe ser el producto completo.' },
]

// Fase 2 (escáner en vivo): solo Manual/Especificaciones son páginas o
// placas que conviene enderezar -- Producto son fotos del objeto en sí,
// donde corregir perspectiva no tiene sentido.
const GRUPOS_ESCANEABLES: TipoFuente[] = ['MAN', 'ESPEC']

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
  const modelos = useMutation({
    mutationFn: () => api.listarModelosPacking(prefijo.trim(), Number(numero)),
  })
  return (
    <section className="card-surface flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-sm">
          Prefijo (ej. 2026)
          <input
            className="mt-1 block w-28 rounded-md border border-[var(--color-border)] bg-transparent p-1.5"
            value={prefijo} onChange={(e) => setPrefijo(e.target.value)}
          />
        </label>
        <label className="text-sm">
          Número (ej. 1)
          <input
            type="number"
            className="mt-1 block w-20 rounded-md border border-[var(--color-border)] bg-transparent p-1.5"
            value={numero} onChange={(e) => setNumero(e.target.value)}
          />
        </label>
        <button
          type="button" className="btn-secondary"
          disabled={!prefijo.trim() || !numero.trim() || modelos.isPending}
          onClick={() => modelos.mutate()}
        >
          {modelos.isPending ? 'Buscando…' : 'Buscar modelos NEW'}
        </button>
      </div>
      {modelos.error && <ErrorBanner error={modelos.error} />}
      {modelos.data && (
        modelos.data.modelos.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">Sin modelos NEW en este packing.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {modelos.data.modelos.map((m) => (
              <button
                key={m} type="button" className="btn-secondary"
                onClick={() => onAbrir(m, prefijo.trim(), Number(numero))}
              >
                {m}
              </button>
            ))}
          </div>
        )
      )}
    </section>
  )
}

function SelectorIndependiente({ onAbrir }: { onAbrir: (modelo: string) => void }) {
  const [texto, setTexto] = useState('')
  const [modelo, setModelo] = useState('')
  const candado = useQuery({
    queryKey: ['fotos-fuentes-candado', modelo],
    queryFn: () => api.verCandado(modelo),
    enabled: modelo !== '',
  })
  const tomar = useMutation({
    mutationFn: () => api.tomarCandado(modelo),
    onSuccess: () => onAbrir(modelo),
  })
  const liberarForzado = useMutation({
    mutationFn: () => api.liberarCandado(modelo, true),
    onSuccess: () => candado.refetch(),
  })

  return (
    <section className="card-surface flex flex-col gap-3">
      <form
        className="flex gap-2"
        onSubmit={(e) => { e.preventDefault(); setModelo(texto.trim().toUpperCase()) }}
      >
        <input
          value={texto} onChange={(e) => setTexto(e.target.value)}
          placeholder="Modelo o SKU" autoCapitalize="characters"
          className="min-h-11 flex-1 rounded-md border border-[var(--color-border)] bg-transparent px-3 text-base"
        />
        <button type="submit" className="btn-secondary">Identificar</button>
      </form>
      {modelo !== '' && candado.isLoading && <LoadingBlock label="Consultando el candado…" />}
      {modelo !== '' && candado.data && (
        candado.data.tomado && !candado.data.mio ? (
          <div className="card-surface card-surface--warning">
            <p className="text-sm">
              {modelo} está tomado por otro dispositivo desde {candado.data.tomado_at}.
            </p>
            <button
              type="button" className="btn-secondary mt-2" disabled={liberarForzado.isPending}
              onClick={() => {
                if (window.confirm(`¿Liberar el candado de ${modelo}, tomado por otro dispositivo?`)) liberarForzado.mutate()
              }}
            >
              {liberarForzado.isPending ? 'Liberando…' : 'Liberar como administrador'}
            </button>
          </div>
        ) : candado.data.mio ? (
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm">Ya tenés el candado de {modelo}.</p>
            <button type="button" className="btn-secondary" onClick={() => onAbrir(modelo)}>Continuar</button>
          </div>
        ) : (
          <button
            type="button" className="btn-secondary" disabled={tomar.isPending}
            onClick={() => tomar.mutate()}
          >
            {tomar.isPending ? 'Tomando…' : `Tomar candado de ${modelo}`}
          </button>
        )
      )}
      {tomar.error && <ErrorBanner error={tomar.error} />}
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

function GrupoResumen({ params, modelo, tipo, titulo, ayuda, cantidad, importado, onCambio }: {
  params: CapturaParams; modelo: string; tipo: TipoFuente; titulo: string; ayuda: string
  cantidad: number; importado: boolean; onCambio: (e: EstadoCaptura) => void
}) {
  const eliminar = useMutation({
    mutationFn: () => api.eliminarFoto(params, modelo, tipo, cantidad - 1),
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
       * tiene fotos "originales" que miniaturizar, solo el PDF en sí. */}
      {!importado && cantidad > 0 && (
        <div className="flex gap-2 overflow-x-auto">
          {Array.from({ length: cantidad }, (_, i) => (
            <img
              key={i} src={api.miniaturaUrl(params, modelo, tipo, i)} alt=""
              className="h-12 w-12 shrink-0 rounded object-cover"
            />
          ))}
        </div>
      )}
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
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
  // "Enviar" nunca descarta fotos en silencio: mientras quede alguna sin
  // grupo, queda deshabilitado hasta que se asigne o se quite de la bandeja.
  const sinAsignar = tray.filter((t) => t.grupo === '').length

  const importar = useMutation({
    mutationFn: (f: File) => api.importarManualPdf(params, modelo, f),
    onSuccess: cambiar,
  })

  const finalizar = useMutation({
    mutationFn: async () => {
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
      if (params.modo === 'independiente') await api.liberarCandado(modelo)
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
          <button type="button" className="btn-secondary" onClick={() => setCamaraAbierta(true)}>📷 Tomar fotos</button>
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
            {tray.map((item) => (
              <div key={item.id} className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2">
                <img src={item.url} alt="" className="h-14 w-14 rounded object-cover" />
                <select
                  value={item.grupo}
                  onChange={(e) => {
                    const grupo = e.target.value as TipoFuente | ''
                    setTray((prev) => prev.map((t) => (t.id === item.id ? { ...t, grupo } : t)))
                  }}
                  className="rounded-md border border-[var(--color-border)] bg-transparent p-1 text-sm"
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
                    className="rounded-md border border-[var(--color-border)] bg-transparent p-1 text-sm"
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

      <div className="flex flex-wrap gap-2">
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
          className={`rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${finalizar.isPending ? 'button-loading' : ''}`}
          disabled={finalizar.isPending || sinAsignar > 0}
          onClick={() => finalizar.mutate()}
        >
          {finalizar.isPending ? 'Enviando…' : 'Enviar'}
        </button>
        {sinAsignar > 0 && (
          <span className="self-center text-sm text-[var(--color-danger)]">
            {sinAsignar} foto(s) sin grupo -- asignalas o quitalas antes de enviar.
          </span>
        )}
      </div>
      {finalizar.error && <ErrorBanner error={finalizar.error} />}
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
