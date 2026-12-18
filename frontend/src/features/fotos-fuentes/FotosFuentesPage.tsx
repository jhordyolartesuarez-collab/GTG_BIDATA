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
import { FichaCamara } from './FichaPacking'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { CATEGORIAS_ESPEC } from '../../api/fotosFuentes'
import type {
  CapturaParams, CategoriaEspec, ChipObservacion, ClasificacionEspec, EstadoCaptura, Modo, Observaciones, TipoFuente,
} from '../../api/fotosFuentes'
import { ErrorBanner, ImagenCargando, LoadingBlock } from '../../components/feedback/StateViews'
import { VideoMiniatura } from './VideoMiniatura'
import { grupoDeVideo, videosDe } from './gruposVideo'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { useAuth } from '../auth/AuthContext'
import { esSoloLectura } from '../auth/rutas'
import { CameraCapture } from '../../components/camera/CameraCapture'
import { precalentarWorkerEscaner } from '../../components/camera/scannerWorkerSingleton'
import { VisorImagen, type ItemVisor } from '../../components/images/VisorImagen'
import { PackingPrefijoNumero } from '../togroup-pipeline/PackingPrefijoNumero'
import { DatosImportacionPacking } from './DatosImportacionPacking'
import { CatalogoPackingGrid, FiltroSoloNuevosTabs } from './CatalogoPackingGrid'
import { ControlPackingTablero } from './ControlPackingTablero'
import { hojasDeUrl, type FiltroHojas } from './busquedaCatalogo'
import { HistorialLlegadas } from './HistorialLlegadas'
import { MenuDescargar } from './VisorPackingControles'
import { VistaPreviaInforme } from './VistaPreviaInforme'
import { tituloInforme } from './informeTextos'

/** Las pestañas de la página: los dos modos de captura más el historial de llegadas (solo lectura). */
type ModoPagina = Modo | 'historial'
import { useAvisarRevisando } from './usePackingEnVivo'
import { useVolver } from '../../utils/useVolver'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ObservacionChips } from './ObservacionChips'
import { GRUPOS_CAMARA } from './reglasFotos'
import { reducirFoto } from './reducirFoto'
import { grabacionSoportada } from '../../components/camera/useGrabadorVideo'
import { esRechazoDeLaFoto, esReintentable, siguienteEnCola } from './useSubidaEvidencia'
import { PantallaInterna } from '../../components/common/PantallaInterna'
import { dentroDePantalla } from '../../hooks/dentroDePantalla'
import { useArrastrarParaOrdenar } from '../../hooks/useArrastrarParaOrdenar'

// Producto primero: es lo que más se fotografía. Las reglas de cada tipo (lo que se ve bajo las pestañas
// y en la cámara) están en reglasFotos.ts; `ayuda` es solo el respaldo.
const GRUPOS: { tipo: TipoFuente; titulo: string; /** Para las pestañas del celular. */ corto: string; ayuda: string }[] = [
  { tipo: 'ALLI', titulo: 'Producto', corto: 'Producto', ayuda: 'La primera foto debe ser el producto completo.' },
  { tipo: 'MAN', titulo: 'Manual', corto: 'Manual', ayuda: 'Una foto por página, en orden. También se puede importar un PDF ya armado.' },
  { tipo: 'ESPEC', titulo: 'Especificaciones', corto: 'Espec.', ayuda: 'Placa, sticker, etiqueta de caja, tabla, grabado, accesorios, advertencias o medidas.' },
  { tipo: 'OBS', titulo: 'Evidencia', corto: 'Evidencia', ayuda: 'Fotos que muestran la observación de calidad (caja, accesorio, diferencia). Van en su propia carpeta.' },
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
  /** Sin él (rol de solo lectura) las tarjetas no abren la captura. */
  onAbrir?: (modelo: string) => void
}) {
  // Prefijo del año en curso ya puesto (se puede editar para packings de otro año).
  const [prefijo, setPrefijo] = useState(prefijoConfirmado || `P${new Date().getFullYear()}`)
  const [numero, setNumero] = useState(numeroConfirmado)
  const confirmado = prefijoConfirmado !== '' && numeroConfirmado !== ''

  // Fase 6: filtro "Solo nuevos" (por defecto) / "Todos" -- persistido en la
  // URL, mismo patrón REPLACE que el resto del estado de esta pantalla
  // (`useSearchParams` propio: es un filtro de ESTA vista, no algo que
  // `FotosFuentesPage` necesite conocer más arriba).
  const [searchParams, setSearchParams] = useSearchParams()
  // "Todos" es el valor de siempre; solo `?nuevos=1` filtra a los modelos NEW.
  const todos = searchParams.get('nuevos') !== '1'
  // Repuestos (2026-10-19): fuera de la revisión y de los informes salvo `?repuestos=1`; `?repuestos=solo`: solo ellos.
  // Hojas y repuestos con los mismos parámetros que la ventana propia: al abrirla sigue el mismo filtro.
  const repuestos: api.Repuestos = searchParams.get('repuestos') === 'solo' ? 'solo' : searchParams.get('repuestos') === '1'
  const hojas = hojasDeUrl(searchParams)
  const elegirRepuestos = (valor: api.Repuestos) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.set('repuestos', valor === 'solo' ? 'solo' : '1'); else params.delete('repuestos')
    setSearchParams(params, { replace: true })
  }
  const elegirHojas = (valor: FiltroHojas) => {
    const params = new URLSearchParams(searchParams)
    params.delete('pendientes')
    params.delete('observaciones')
    if (valor !== 'todas') params.set(valor, '1')
    setSearchParams(params, { replace: true })
  }
  const elegirTodos = (valor: boolean) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.delete('nuevos'); else params.set('nuevos', '1')
    setSearchParams(params, { replace: true })
  }
  // Los mismos tres informes que la ventana propia, con su vista previa (pedido de Jhordy, 2026-12-18).
  const [menuInformes, setMenuInformes] = useState(false)
  const [informe, setInforme] = useState<api.AreaInforme[] | null>(null)

  if (!confirmado) {
    return (
      <PantallaInterna key="tablero" ruta="/packing" className="flex flex-col gap-3">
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
        <ControlPackingTablero onAbrir={onConfirmar} />
      </PantallaInterna>
    )
  }

  return (
    <PantallaInterna key="packing" ruta={`/packing/${prefijoConfirmado}-${numeroConfirmado}`} className="flex flex-col gap-3">
      {/* Una sola fila: qué packing es, el filtro y la acción. "Abrir en ventana propia" se ofrece
       * también en el celular: ahí es la hoja por modelo con el chat del packing y los avisos. */}
      <div className="card-surface flex flex-wrap items-center gap-2 p-2">
        <p className="mr-auto text-sm font-medium">Packing {prefijoConfirmado}-{numeroConfirmado}</p>
        <FiltroSoloNuevosTabs todos={todos} onChange={elegirTodos} />
        {/* Fase 7: la plantilla es la MISMA grilla, en su propia ventana
         * (más espacio) -- se abre con el packing y el filtro actual.
         * 2026-10-13: pestaña nueva del navegador (antes ventana emergente), para
         * seguir usando el sistema en la otra. */}
        <button
          type="button" className="btn-secondary inline-flex items-center"
          onClick={() => window.open(
            `/fotos-fuentes/plantilla?prefijo=${encodeURIComponent(prefijoConfirmado)}&numero=${encodeURIComponent(numeroConfirmado)}${todos ? '' : '&nuevos=1'}${repuestos ? `&repuestos=${repuestos === 'solo' ? 'solo' : '1'}` : ''}${hojas === 'todas' ? '' : `&${hojas}=1`}`,
            '_blank',
          )}
        >
          Abrir en ventana propia
        </button>
        {/^\d+$/.test(numeroConfirmado) && <MenuDescargar abierto={menuInformes} onCambiar={setMenuInformes} onInforme={setInforme} />}
        <button type="button" className="btn-secondary" aria-label="Cambiar packing" onClick={onCambiar}>Cambiar</button>
      </div>
      {informe && (
        <VistaPreviaInforme
          prefijo={prefijoConfirmado} numero={Number(numeroConfirmado)} areas={informe} repuestos={repuestos}
          titulo={tituloInforme(informe)} onCerrar={() => setInforme(null)}
        />
      )}
      {/^\d+$/.test(numeroConfirmado) && <DatosImportacionPacking prefijo={prefijoConfirmado} numero={Number(numeroConfirmado)} />}
      <CatalogoPackingGrid
        prefijo={prefijoConfirmado} numero={numeroConfirmado} todos={todos}
        onAbrir={onAbrir} onVerTodos={elegirTodos} repuestos={repuestos} onRepuestos={elegirRepuestos}
        hojas={hojas} onHojas={elegirHojas}
      />
    </PantallaInterna>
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
    meta: { visto: true },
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
    meta: { visto: true },
    mutationFn: () => api.guardarObservaciones(params, modelo, chips, textoRef.current!.value),
    onSuccess: onGuardado,
  })
  const alternar = (chip: ChipObservacion) => {
    setChips((prev) => (prev.includes(chip) ? prev.filter((c) => c !== chip) : [...prev, chip]))
  }
  // Lo que escribió quien revisó en la hoja (una línea por motivo): se lee aquí; se edita en la hoja.
  const conDetalle = chips.filter((c) => observaciones.detalles?.[c])
  const cajas = api.textoCajas(observaciones)
  return (
    <div className="flex flex-col gap-2">
      {(conDetalle.length > 0 || cajas) && (
        <div className="break-words rounded border border-[var(--color-warning)] bg-[var(--color-warning-bg)] p-2 text-sm text-[var(--color-text)]">
          {conDetalle.map((c) => <p key={c}><span className="font-medium">{c}:</span> {observaciones.detalles?.[c]}</p>)}
          {cajas && <p className="text-xs">En {cajas}</p>}
        </div>
      )}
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

/** Las fotos de UN tipo (la pestaña activa) como miniaturas en cuadrícula: tocar una la abre a
 * tamaño original con flechas entre todas; mantenerla presionada y arrastrarla la cambia de lugar;
 * el "⋯" trae lo que se hace de vez en cuando (pasar a otro tipo, categoría, quitar). */
/** Exportar fotos a PDF (2026-11-26): las de esta pestaña o las de todas, 1, 4 o 9 por hoja. */
function ExportarPdf({ params, modelo, tipo }: { params: CapturaParams; modelo: string; tipo: TipoFuente }) {
  const [abierto, setAbierto] = useState(false)
  const [todas, setTodas] = useState(false)
  const [porHoja, setPorHoja] = useState<api.FotosPorHoja>(1)
  const exportar = useMutation({
    mutationFn: () => api.exportarPdf(params, modelo, todas ? GRUPOS.map((g) => g.tipo) : [tipo], porHoja),
  })
  if (!abierto) {
    return (
      <button type="button" className="self-start text-xs underline" onClick={() => setAbierto(true)}>
        📄 Exportar a PDF
      </button>
    )
  }
  const titulo = GRUPOS.find((g) => g.tipo === tipo)?.titulo ?? tipo
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2 text-sm">
      <select
        aria-label="Qué fotos van en el PDF" className="input-field w-auto" value={todas ? 'todas' : 'esta'}
        onChange={(e) => setTodas(e.target.value === 'todas')}
      >
        <option value="esta">Solo {titulo}</option>
        <option value="todas">Todas las pestañas</option>
      </select>
      <select
        aria-label="Fotos por hoja" className="input-field w-auto" value={porHoja}
        onChange={(e) => setPorHoja(Number(e.target.value) as api.FotosPorHoja)}
      >
        <option value={1}>1 foto por hoja (grande)</option>
        <option value={4}>4 fotos por hoja</option>
        <option value={9}>9 fotos por hoja</option>
      </select>
      <button type="button" className="btn-primary" disabled={exportar.isPending} onClick={() => exportar.mutate()}>
        {exportar.isPending ? 'Armando el PDF…' : 'Descargar PDF'}
      </button>
      <button type="button" className="text-xs underline" onClick={() => setAbierto(false)}>Cerrar</button>
      {exportar.error && <div className="basis-full"><ErrorBanner error={exportar.error} /></div>}
    </div>
  )
}

function FotosDelGrupo({ params, modelo, tipo, estado, onCambio, onVerGrande }: {
  params: CapturaParams; modelo: string; tipo: TipoFuente
  estado: EstadoCaptura; onCambio: (e: EstadoCaptura) => void
  /** Abre el visor con las fotos de este grupo, empezando en la `inicio`. */
  onVerGrande: (items: ItemVisor[], inicio: number) => void
}) {
  const confirm = useConfirm()
  const grupo = estado[tipo] ?? SIN_FOTOS
  const cantidad = grupo.fotos
  const importado = grupo.importado
  const [menu, setMenu] = useState<number | null>(null)
  const eliminar = useMutation({
    mutationFn: (indice: number) => api.eliminarFoto(params, modelo, tipo, indice),
    onSuccess: onCambio,
  })
  // Elegir varias y quitarlas juntas (2026-12-12). Se guarda la VERSIÓN de cada foto, no su lugar: si otro
  // celular sube, quita u ordena mientras tanto, nunca se borra una que no se eligió.
  const [elegidas, setElegidas] = useState<ReadonlySet<string> | null>(null) // null = sin elegir
  const alternarElegida = (version: string | null) => setElegidas((prev) => {
    const nuevas = new Set(prev)
    if (version && !nuevas.delete(version)) nuevas.add(version)
    return nuevas
  })
  const eliminarVarias = useMutation({
    mutationFn: async (versiones: string[]) => {
      let ultimo = await api.verEstado(params, modelo)
      try {
        for (const version of versiones) {
          const indice = (ultimo[tipo] ?? SIN_FOTOS).versiones.indexOf(version)
          if (indice >= 0) ultimo = await api.eliminarFoto(params, modelo, tipo, indice)
        }
      } finally {
        onCambio(ultimo) // si una falla, se ve lo que sí se quitó
      }
    },
    onSuccess: () => setElegidas(null),
  })
  // Arrastrar una foto (2026-12-01) reemplaza "Mover antes/después". El servidor solo intercambia
  // vecinas: N lugares son N pasos, de a uno y en orden. Lo que se ve es el orden provisional hasta
  // el último paso; si uno falla, queda a la vista lo que el servidor sí hizo.
  const reordenar = useMutation({
    mutationFn: async ({ desde, hasta }: { desde: number; hasta: number }) => {
      let ultimo: EstadoCaptura | undefined
      try {
        for (let i = desde; i !== hasta; i += hasta < i ? -1 : 1) {
          ultimo = await api.moverFoto(params, modelo, tipo, i, hasta < i ? 'arriba' : 'abajo')
        }
      } finally {
        if (ultimo) onCambio(ultimo)
        arrastre.reiniciar()
      }
    },
  })
  const arrastre = useArrastrarParaOrdenar(cantidad, (desde, hasta) => reordenar.mutate({ desde, hasta }), !reordenar.isPending && !elegidas)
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
  const cerrarYHacer = (accion: () => void) => { setMenu(null); accion() }

  return (
    <div className="flex flex-col gap-2">
      {importado ? (
        <p className="text-sm">PDF importado (las páginas no se ven como fotos).</p>
      ) : cantidad === 0 ? (
        <p className="rounded-md border border-dashed border-[var(--color-border)] p-3 text-center text-sm text-[var(--color-text-muted)]">
          Todavía no hay fotos aquí. Usa 📷 para tomar la primera.
        </p>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-[var(--color-text-muted)]" role="status">
              {elegidas ? `${elegidas.size} de ${cantidad} elegida(s)` : `${cantidad} foto(s)`}
            </span>
            {elegidas ? (
              <span className="flex items-center gap-2 whitespace-nowrap">
                <button
                  type="button" className="btn-secondary text-xs" disabled={eliminarVarias.isPending}
                  onClick={() => setElegidas(new Set(elegidas.size === cantidad ? [] : grupo.versiones.filter((v): v is string => v !== null)))}
                >
                  {elegidas.size === cantidad ? 'Ninguna' : 'Todas'}
                </button>
                <button
                  type="button" className="btn-danger text-xs" disabled={elegidas.size === 0 || eliminarVarias.isPending}
                  onClick={async () => {
                    const n = elegidas.size
                    if (await confirm(`¿Quitar ${n} foto${n === 1 ? '' : 's'}? No se pueden recuperar.`, { tono: 'danger', textoConfirmar: 'Quitar' })) {
                      eliminarVarias.mutate([...elegidas])
                    }
                  }}
                >
                  {eliminarVarias.isPending ? 'Quitando…' : `🗑 Quitar${elegidas.size ? ` ${elegidas.size}` : ''}`}
                </button>
                <button type="button" className="btn-secondary text-xs" disabled={eliminarVarias.isPending} onClick={() => setElegidas(null)}>Listo</button>
              </span>
            ) : (
              <span className="flex items-center gap-3">
                <button type="button" className="text-xs underline" onClick={() => { setMenu(null); setElegidas(new Set()) }}>Elegir varias</button>
                <button
                  type="button" className="text-xs underline disabled:opacity-40" disabled={eliminar.isPending}
                  onClick={() => eliminar.mutate(cantidad - 1)}
                >
                  Deshacer última
                </button>
              </span>
            )}
          </div>
          {!elegidas && <ExportarPdf params={params} modelo={modelo} tipo={tipo} />}
          {cantidad > 1 && !elegidas && (
            <p className="text-xs text-[var(--color-text-muted)]">Mantén presionada una foto y arrástrala para cambiarla de lugar.</p>
          )}
          <ul className="grid grid-cols-3 gap-2 sm:grid-cols-5">
            {arrastre.orden.map((i, pos) => {
              const elegida = Boolean(elegidas?.has(grupo.versiones[i] ?? ''))
              return (
              <li
                key={i} {...arrastre.props(i)}
                className={`relative ${arrastre.arrastrando === i ? 'z-10 scale-105 rounded-md ring-2 ring-[var(--color-accent-gold)]' : ''} ${reordenar.isPending ? 'opacity-70' : ''}`}
              >
                <button
                  type="button" onClick={() => (elegidas ? alternarElegida(grupo.versiones[i]) : onVerGrande(itemsDelGrupo, i))}
                  aria-label={elegidas ? `Elegir la foto ${i + 1}` : `Ver foto ${i + 1} en grande`} aria-pressed={elegidas ? elegida : undefined}
                  disabled={eliminarVarias.isPending}
                  className={`block aspect-square w-full overflow-hidden rounded-md border border-[var(--color-border)] ${elegida ? 'ring-4 ring-[var(--color-info)]' : ''}`}
                >
                  <ImagenCargando src={itemsDelGrupo[i].srcInicial} alt="" className="h-full w-full object-cover" />
                </button>
                {/* En Producto la primera es la del producto completo: se marca para que se vea. */}
                <span className="pointer-events-none absolute bottom-1 left-1 whitespace-nowrap rounded bg-black/65 px-1 text-xs text-white">
                  {tipo === 'ALLI' && pos === 0 ? '★ completo' : pos + 1}
                </span>
                {elegidas ? (
                  <span
                    aria-hidden="true"
                    className={`pointer-events-none absolute right-1 top-1 flex h-7 w-7 items-center justify-center rounded-full border-2 border-white text-white ${elegida ? 'bg-[var(--color-info)]' : 'bg-black/45'}`}
                  >
                    {elegida ? '✓' : ''}
                  </span>
                ) : (
                  <button
                    type="button" aria-label={`Opciones de la foto ${i + 1}`} aria-haspopup="menu" aria-expanded={menu === i} data-no-arrastrar
                    className="absolute right-1 top-1 flex h-8 w-8 items-center justify-center rounded-full bg-black/65 text-white"
                    onClick={() => setMenu(menu === i ? null : i)}
                  >
                    ⋯
                  </button>
                )}
                {menu === i && (
                  <>
                    {/* Tocar fuera cierra el menú. */}
                    <button type="button" aria-label="Cerrar opciones" tabIndex={-1} data-no-arrastrar className="fixed inset-0 z-10 cursor-default" onClick={() => setMenu(null)} />
                    <div
                      ref={dentroDePantalla} data-no-arrastrar
                      role="menu" aria-label={`Opciones de la foto ${i + 1}`} style={{ transformOrigin: 'top right' }}
                      className="dropdown-enter absolute right-0 top-9 z-20 flex w-56 flex-col rounded-md border border-[var(--color-border)] p-1 text-sm"
                    >
                      {GRUPOS.filter((g) => g.tipo !== tipo).map((g) => (
                        <button
                          key={g.tipo} type="button" role="menuitem" disabled={Boolean(estado[g.tipo]?.importado)}
                          className="min-h-10 rounded px-3 text-left hover:bg-[var(--color-neutral-bg)] disabled:opacity-40"
                          onClick={() => cerrarYHacer(() => moverAGrupo.mutate({ indice: i, destino: g.tipo }))}
                        >
                          Pasar a {g.titulo}
                        </button>
                      ))}
                      {tipo === 'ESPEC' && (
                        <label className="flex flex-col gap-1 px-3 py-1 text-xs">
                          Categoría
                          <select
                            value={estado.ESPEC.categorias[i] ?? ''} disabled={categoria.isPending} aria-label="Categoría"
                            onChange={(e) => cerrarYHacer(() => categoria.mutate({ indice: i, valor: e.target.value as CategoriaEspec | '' }))}
                            className={SELECT_CLASS}
                          >
                            <option value="">Sin categoría</option>
                            {CATEGORIAS_ESPEC.map((c) => <option key={c} value={c}>{c}</option>)}
                          </select>
                        </label>
                      )}
                      <button
                        type="button" role="menuitem" className="min-h-10 rounded px-3 text-left text-[var(--color-danger)] hover:bg-[var(--color-neutral-bg)]"
                        onClick={async () => {
                          setMenu(null)
                          if (await confirm(`¿Quitar la foto ${i + 1}?`, { tono: 'danger', textoConfirmar: 'Quitar' })) eliminar.mutate(i)
                        }}
                      >
                        Quitar esta foto
                      </button>
                    </div>
                  </>
                )}
              </li>
              )
            })}
          </ul>
        </>
      )}
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
      {eliminarVarias.error && <ErrorBanner error={eliminarVarias.error} />}
      {reordenar.error && <ErrorBanner error={reordenar.error} />}
      {moverAGrupo.error && <ErrorBanner error={moverAGrupo.error} />}
      {categoria.error && <ErrorBanner error={categoria.error} />}
    </div>
  )
}

/** Videos del modelo: se graban DENTRO del sistema, con la cámara de la app (nunca con la cámara
 * nativa del teléfono, que saca al usuario de la aplicación). Los graba `CameraCapture`, que los
 * entrega a la cola de subida de `CapturaPanel`; acá se ven (a pantalla completa con un toque), se
 * borran y se pasan entre Producto y Evidencia. "Elegir video" (galería, sin `capture`) está siempre,
 * para adjuntar uno ya grabado. */
function VideosResumen({ params, modelo, estado, grupo, onCambio, onGrabar, subiendo }: {
  params: CapturaParams; modelo: string; estado: EstadoCaptura; grupo: api.GrupoVideo
  onCambio: (e: EstadoCaptura) => void
  onGrabar: () => void
  /** Hay un video de este grupo subiendo ahora (de la cola de CapturaPanel). */
  subiendo: boolean
}) {
  const confirm = useConfirm()
  const inputRef = useRef<HTMLInputElement>(null)
  const videos = videosDe(estado, grupo)
  const cantidad = videos?.videos ?? 0
  const titulo = grupo === 'OBS' ? 'Evidencia' : 'Producto'
  const otro: api.GrupoVideo = grupo === 'OBS' ? 'VIDEO' : 'OBS'
  // Mover solo si el servidor ya sabe de videos de evidencia (uno sin reiniciar no manda VIDEO_OBS).
  const puedeMover = estado.VIDEO_OBS !== undefined
  const subir = useMutation({ mutationFn: (f: File) => api.agregarVideo(params, modelo, f, undefined, grupo), onSuccess: onCambio })
  const eliminar = useMutation({ mutationFn: (i: number) => api.eliminarVideo(params, modelo, i, grupo), onSuccess: onCambio })
  const mover = useMutation({ mutationFn: (i: number) => api.moverVideo(params, modelo, i, grupo, otro), onSuccess: onCambio })
  const soportada = grabacionSoportada() && Boolean(navigator.mediaDevices?.getUserMedia)
  useEffect(() => {
    if (!subir.isPending) return
    const avisar = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [subir.isPending])
  return (
    <div className="flex flex-col gap-2 border-t border-[var(--color-border)] pt-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span
          className="text-sm"
          title={grupo === 'OBS'
            ? 'Lo que muestra la observación: un ruido, una pieza suelta, algo que no funciona.'
            : 'Del producto en buen estado: cómo funciona, un ruido, una pieza suelta. Se graban aquí mismo.'}
        >
          {cantidad} video(s) de {titulo}
        </span>
        <div className="flex flex-wrap gap-2">
          {soportada && (
            <button type="button" className="btn-secondary" disabled={subiendo} onClick={onGrabar}>
              {subiendo ? 'Subiendo video…' : `🎥 Grabar video${grupo === 'OBS' ? ' de evidencia' : ''}`}
            </button>
          )}
          {/* Sin `capture`: abre la galería/archivos, nunca la cámara nativa. */}
          <input
            ref={inputRef} type="file" accept="video/*" hidden
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) subir.mutate(f) }}
          />
          <button type="button" className="btn-secondary" disabled={subir.isPending} onClick={() => inputRef.current?.click()}>
            {subir.isPending ? 'Subiendo video…' : '📁 Elegir video'}
          </button>
        </div>
      </div>
      {!soportada && (
        <p className="text-xs text-[var(--color-text-muted)]">Este navegador no puede grabar dentro del sistema: elige un video ya grabado.</p>
      )}
      {(subiendo || subir.isPending) && (
        <div className="flex items-center gap-2 text-xs text-[var(--color-text-muted)]" role="status">
          <span className="skeleton-loading h-3 w-3 shrink-0 rounded-full" aria-hidden="true" />
          Subiendo video… los videos tardan más que las fotos; puedes seguir trabajando.
        </div>
      )}
      {subir.error && subir.variables && (
        <ErrorBanner error={subir.error} onRetry={() => subir.mutate(subir.variables!)} />
      )}
      <div className="grid grid-cols-2 gap-2">
        {Array.from({ length: cantidad }, (_, i) => (
          <VideoMiniatura
            key={`${grupo}-${i}-${videos?.versiones?.[i] ?? ''}`}
            src={api.videoUrl(params, modelo, i, videos?.versiones?.[i], grupo)} etiqueta={`Video ${i + 1} de ${titulo}`}
          >
            <div className="absolute right-1 top-1 flex gap-1">
              {puedeMover && (
                <button
                  type="button" aria-label={`Pasar el video ${i + 1} a ${grupo === 'OBS' ? 'Producto' : 'Evidencia'}`}
                  disabled={mover.isPending}
                  className="flex h-8 items-center justify-center rounded-full bg-black/65 px-2 text-xs text-white"
                  onClick={() => mover.mutate(i)}
                >
                  → {grupo === 'OBS' ? 'Producto' : 'Evidencia'}
                </button>
              )}
              <button
                type="button" aria-label={`Borrar el video ${i + 1}`} disabled={eliminar.isPending}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-black/65 text-white"
                onClick={async () => {
                  if (await confirm('¿Borrar este video?', { tono: 'danger', textoConfirmar: 'Borrar' })) eliminar.mutate(i)
                }}
              >
                🗑
              </button>
            </div>
          </VideoMiniatura>
        ))}
      </div>
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
      {mover.error && <ErrorBanner error={mover.error} />}
    </div>
  )
}

type EstadoCola = 'pendiente' | 'subiendo' | 'error'

interface ColaItem {
  id: string
  file: Blob
  url: string
  grupo: TipoFuente
  /** Un video grabado en la cámara de la app: sube a los videos de `grupo` (OBS = Evidencia). */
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
  // Con el modelo abierto en un packing, los demás ven que ya lo está trabajando alguien.
  useAvisarRevisando(params.prefijo, params.numero, modelo, params.modo === 'packing')

  const [grupoActivo, setGrupoActivo] = useState<TipoFuente>('ALLI')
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
  const encolarVideo = (id: string, video: Blob, grupo: TipoFuente) => {
    setCola((prev) => [...prev, { id, file: video, url: URL.createObjectURL(video), grupo, video: true, esperaCorregida: false, estado: 'pendiente' }])
  }
  // De a una y en orden (el orden importa para el PDF), cada una reducida antes de entrar a la cola.
  const encolarArchivos = async (files: FileList | null) => {
    if (!files) return
    const grupo = grupoActivo
    for (const file of Array.from(files)) encolar(nuevoId(), await reducirFoto(file), grupo)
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
  // adelante queda en 'error', se PAUSA ahí (el orden importa para el PDF)
  // hasta que el usuario reintente o descarte. Salvo que el servidor haya
  // rechazado ESA foto (2026-12-01, `siguienteEnCola`): queda apartada con su
  // motivo y las demás siguen.
  useEffect(() => {
    if (procesandoRef.current) return
    const item = siguienteEnCola(cola)
    if (!item || item.estado !== 'pendiente') return
    procesandoRef.current = true
    setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, estado: 'subiendo' } : it)))
    ;(async () => {
      try {
        // Original y corregida salen JUNTOS, uno detrás del otro, con el
        // índice recién devuelto -- nunca un mapa id->índice aparte que se
        // desalinee si mientras tanto se reordena/borra/mueve de grupo.
        if (item.video) {
          cambiar(await api.agregarVideo(params, modelo, item.file, item.id, grupoDeVideo(item.grupo)))
        } else {
          const corregida = item.esperaCorregida && !item.corregida
            ? await esperarCorregida(item.id)
            : item.corregida
          // Con su id: reintentar una que sí llegó (se perdió la respuesta) no la duplica.
          const nuevo = await api.agregarFoto(params, modelo, item.grupo, item.file, undefined, undefined, item.id)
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

  // 2026-12-18: al volver la señal, lo que se detuvo por un corte (no un rechazo del servidor) se reintenta solo.
  useEffect(() => {
    const alVolver = () => setCola((prev) => prev.map((it) => (
      it.estado === 'error' && esReintentable(it.error) ? { ...it, estado: 'pendiente', error: undefined } : it
    )))
    window.addEventListener('online', alVolver)
    return () => window.removeEventListener('online', alVolver)
  }, [])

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
  // Un corte (no un rechazo de la foto) frena la cola: decirlo, en vez de un "Subiendo N…" que no avanza.
  const detenida = cola.some((it) => it.estado === 'error' && !esRechazoDeLaFoto(it.error))

  const conteoDe = (tipo: TipoFuente) => {
    const g = estado[tipo] ?? SIN_FOTOS
    const videos = tipo === 'ALLI' || tipo === 'OBS' ? videosDe(estado, grupoDeVideo(tipo))?.videos ?? 0 : 0
    return g.importado ? 'PDF' : `${g.fotos}${videos > 0 ? ` +${videos}🎥` : ''}`
  }
  const reglaActiva = GRUPOS_CAMARA.find((g) => g.valor === grupoActivo)?.regla ?? GRUPOS.find((g) => g.tipo === grupoActivo)?.ayuda

  return (
    <div className="flex flex-col gap-3">
      {estado.existe_en_bd && (
        <div className="card-surface card-surface--warning">
          <p className="text-sm">
            Este modelo ya existe en la base productiva. Igual se puede capturar fuentes -- esto nunca escribe el Excel.
          </p>
        </div>
      )}

      {/* Las observaciones de calidad, plegadas en una sola línea (se abren solas si ya hay motivos marcados). */}
      <details className="card-surface p-3" {...(estado.observaciones.chips.length > 0 ? { open: true } : {})}>
        <summary className="cursor-pointer text-sm font-medium">
          Observaciones de calidad al recibir
          {estado.observaciones.chips.length > 0 && (
            <span className="ml-2 rounded-full bg-[var(--color-warning-bg)] px-2 py-0.5 text-xs text-[var(--color-warning)]">
              {estado.observaciones.chips.length}
            </span>
          )}
        </summary>
        <div className="mt-2">
          <ObservacionesForm params={params} modelo={modelo} observaciones={estado.observaciones} onGuardado={cambiar} />
        </div>
      </details>

      <section className="card-surface flex flex-col gap-3 p-3">
        {/* La pestaña activa decide a qué tipo va cada foto que entra (cámara o galería) y qué se ve abajo. */}
        <div className="grid grid-cols-4 gap-1" role="tablist" aria-label="Tipo de foto">
          {GRUPOS.map((g) => (
            <button
              key={g.tipo} type="button" role="tab" aria-selected={grupoActivo === g.tipo} aria-label={g.titulo}
              style={{ paddingInline: '0.25rem' }} // inline: `.btn-secondary` no está en una capa y pisa el px-* de Tailwind
              className={`btn-secondary flex min-w-0 flex-col items-center justify-center py-1 leading-tight ${grupoActivo === g.tipo ? 'bg-[var(--color-info-bg)]' : ''}`}
              onClick={() => setGrupoActivo(g.tipo)}
            >
              <span aria-hidden="true" className="max-w-full truncate text-xs sm:text-sm"><span className="sm:hidden">{g.corto}</span><span className="hidden sm:inline">{g.titulo}</span></span>
              <span aria-hidden="true" className="text-xs text-[var(--color-text-muted)]">{conteoDe(g.tipo)}</span>
            </button>
          ))}
        </div>
        <p className="text-xs text-[var(--color-text-muted)]">{reglaActiva}</p>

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
            type="button" className="btn-primary"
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
          {grupoActivo === 'MAN' && (
            <button type="button" className="btn-secondary" disabled={importar.isPending} onClick={() => pdfRef.current?.click()}>
              {importar.isPending ? 'Importando…' : 'Importar PDF de manual'}
            </button>
          )}
        </div>
        {camaraNoSoportada && (
          <p className="text-sm text-[var(--color-text-muted)]">
            No se pudo abrir la cámara integrada -- se usó la cámara del sistema.
          </p>
        )}
        {importar.error && <ErrorBanner error={importar.error} />}

        {cola.length > 0 && (
          <div className="flex flex-col gap-2">
            <p className={`text-sm ${detenida ? 'text-[var(--color-danger)]' : 'text-[var(--color-text-muted)]'}`} role="status">
              {detenida
                ? 'La subida está detenida: reintentá o descartá la que falló para seguir.'
                : subiendoN > 0
                  ? `Subiendo ${subiendoN}…`
                  : 'Estas no se subieron: mirá el motivo, y descartalas o volvé a tomarlas.'}
            </p>
            {cola.map((it) => (
              <div key={it.id} className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--color-border)] p-2">
                {it.video
                  ? <span className="flex h-10 w-10 items-center justify-center rounded bg-[var(--color-neutral-bg)]" aria-hidden="true">🎥</span>
                  : <img src={it.url} alt="" className="h-10 w-10 rounded object-cover" />}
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

        <FotosDelGrupo
          key={grupoActivo} params={params} modelo={modelo} tipo={grupoActivo} estado={estado} onCambio={cambiar}
          onVerGrande={(items, inicio) => setVistaPrevia({ items, inicio })}
        />

        {(grupoActivo === 'ALLI' || grupoActivo === 'OBS') && (
          <VideosResumen
            params={params} modelo={modelo} estado={estado} onCambio={cambiar} grupo={grupoDeVideo(grupoActivo)}
            subiendo={cola.some((it) => it.video && grupoDeVideo(it.grupo) === grupoDeVideo(grupoActivo))}
            onGrabar={() => { setCamaraEnVideo(true); setCamaraAbierta(true) }}
          />
        )}

        {/* Especificaciones es opcional: sin placa ni etiqueta se marca aquí, con una nota corta para Copilot. */}
        {grupoActivo === 'ESPEC' && (
          <details className="border-t border-[var(--color-border)] pt-2" {...(estado.ESPEC.clasificacion.sin_placa || estado.ESPEC.clasificacion.nota ? { open: true } : {})}>
            <summary className="cursor-pointer text-sm font-medium">Sin placa ni etiqueta visible</summary>
            <div className="mt-2">
              <NotaEspecForm params={params} modelo={modelo} clasificacion={estado.ESPEC.clasificacion} onGuardado={cambiar} />
            </div>
          </details>
        )}
      </section>

      {vistaPrevia && <VisorImagen items={vistaPrevia.items} inicio={vistaPrevia.inicio} onCerrar={() => setVistaPrevia(null)} />}

      {camaraAbierta && (
        <CameraCapture<TipoFuente>
          grupos={GRUPOS_CAMARA}
          grupoInicial={grupoActivo}
          escaneable={GRUPOS_ESCANEABLES}
          empezarEnVideo={camaraEnVideo}
          onVideo={({ id, blob, grupo }) => encolarVideo(id, blob, grupo)}
          onCerrar={() => setCamaraAbierta(false)}
          onNoSoportado={() => {
            setCamaraAbierta(false)
            setCamaraNoSoportada(true)
            camaraNativaRef.current?.click()
          }}
          onCaptura={({ id, file, grupo, esperaCorregida }) => encolar(id, file, grupo, esperaCorregida)}
          onCorregida={adjuntarCorregida}
          estadoPorId={Object.fromEntries(cola.map((it) => [it.id, it.estado]))}
          referencias={[api.fotoReferenciaUrl(modelo, true)]}
          modelo={modelo}
          ficha={<FichaCamara modelo={modelo} esNew={!estado.existe_en_bd} />}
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
  const modo = (searchParams.get('modo') as ModoPagina) || 'packing'
  const historialQ = searchParams.get('q') ?? ''
  const prefijoUrl = searchParams.get('prefijo') ?? ''
  const numeroUrl = searchParams.get('numero') ?? ''
  const modeloUrl = searchParams.get('modelo')
  useDocumentTitle(modeloUrl ? `Control Packing UL -- ${modeloUrl}` : 'Control Packing UL')
  // MARKETING: solo mira los packings (sin captura, independiente ni casos).
  const soloLectura = esSoloLectura(useAuth().user?.role)

  // Sin ningún parámetro (entrada desde el menú): si hay un packing
  // confirmado antes, reabrirlo directamente -- una sola vez, nunca en loop.
  const redirigido = useRef(false)
  useEffect(() => {
    if (redirigido.current || searchParams.size > 0) return
    redirigido.current = true
    const guardado = leerUltimoPacking()
    if (guardado) setSearchParams({ modo: 'packing', prefijo: guardado.prefijo, numero: guardado.numero }, { replace: true })
  }, [searchParams, setSearchParams])

  const elegirModo = (nuevo: ModoPagina) => setSearchParams({ modo: nuevo }, { replace: true })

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
  // Desde el historial: la captura de ESE packing (atrás vuelve a los resultados).
  const abrirLlegada = (prefijo: string, numero: number, modelo: string) =>
    setSearchParams({ modo: 'packing', prefijo, numero: String(numero), ...(soloLectura ? {} : { modelo }) })

  const abrirModelo = (nuevoModelo: string) => {
    const params: Record<string, string> = { modo, modelo: nuevoModelo }
    if (modo === 'packing') { params.prefijo = prefijoUrl; params.numero = numeroUrl }
    setSearchParams(params)
  }

  const fallbackVolver = modo === 'packing' && prefijoUrl && numeroUrl
    ? `/fotos-fuentes?modo=packing&prefijo=${encodeURIComponent(prefijoUrl)}&numero=${encodeURIComponent(numeroUrl)}`
    : '/fotos-fuentes?modo=independiente'
  const volver = useVolver(fallbackVolver)

  // La misma que usa `SelectorPacking`: con ella se sabe si se entra o se vuelve.
  const rutaLista = modo !== 'packing' ? `/${modo}` : prefijoUrl && numeroUrl ? `/packing/${prefijoUrl}-${numeroUrl}` : '/packing'
  if (modeloUrl && !soloLectura) {
    const params: CapturaParams = modo === 'packing'
      ? { modo: 'packing', prefijo: prefijoUrl, numero: Number(numeroUrl) }
      : { modo: 'independiente' }
    return (
      <PantallaInterna key="captura" ruta={`${rutaLista}/captura`} className="mx-auto flex max-w-xl flex-col gap-3">
        <h1 className="page-title">Control Packing UL -- {modeloUrl}</h1>
        <CapturaPanel params={params} modelo={modeloUrl} onCerrar={volver} />
      </PantallaInterna>
    )
  }

  // Fase 5: con un packing confirmado, la grilla de comparación de calidad
  // usa todo el ancho disponible (tarjetas grandes, 2 imágenes lado a lado)
  // -- CapturaPanel (arriba) se queda en max-w-xl, y el selector/formulario
  // de packing sin confirmar todavía tampoco necesita el ancho extra.
  // Sin packing confirmado, el ancho es para el control de packings (Control Packing UL).
  const grillaAncha = modo === 'packing' || modo === 'historial'

  return (
    <PantallaInterna key="lista" ruta={rutaLista} className={`mx-auto flex flex-col gap-3 ${grillaAncha ? 'max-w-6xl' : 'max-w-xl'}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="page-title">Control Packing UL</h1>
      </div>
      {modo === 'independiente' && (
        <p className="text-sm text-[var(--color-text-muted)]">
          Sube fotos del producto para el catálogo, por packing o por Modelo/SKU directo.
        </p>
      )}
      <div className="flex gap-2" role="tablist">
        <button
          type="button" role="tab" aria-selected={modo === 'packing'}
          className={`btn-secondary ${modo === 'packing' ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => elegirModo('packing')}
        >
          Por packing
        </button>
        {!soloLectura && (
          <button
            type="button" role="tab" aria-selected={modo === 'independiente'}
            className={`btn-secondary ${modo === 'independiente' ? 'bg-[var(--color-info-bg)]' : ''}`}
            onClick={() => elegirModo('independiente')}
          >
            Independiente
          </button>
        )}
        <button
          type="button" role="tab" aria-selected={modo === 'historial'}
          className={`btn-secondary ${modo === 'historial' ? 'bg-[var(--color-info-bg)]' : ''}`}
          onClick={() => elegirModo('historial')}
        >
          Historial
        </button>
      </div>
      {modo === 'historial' ? (
        <PantallaInterna key="historial" ruta="/historial">
          <HistorialLlegadas
            q={historialQ} onAbrir={abrirLlegada}
            onBuscar={(q) => setSearchParams({ modo: 'historial', q }, { replace: true })}
          />
        </PantallaInterna>
      ) : modo === 'packing' ? (
        <SelectorPacking
          prefijoConfirmado={prefijoUrl} numeroConfirmado={numeroUrl}
          onConfirmar={confirmarPacking} onCambiar={cambiarPacking} onAbrir={soloLectura ? undefined : abrirModelo}
        />
      ) : (
        <PantallaInterna key="independiente" ruta="/independiente"><SelectorIndependiente onAbrir={abrirModelo} /></PantallaInterna>
      )}
    </PantallaInterna>
  )
}
