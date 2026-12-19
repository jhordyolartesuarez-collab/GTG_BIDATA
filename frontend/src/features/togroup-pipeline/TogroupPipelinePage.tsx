import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import * as api from '../../api/togroupPipeline'
import { urlExportar } from '../../api/togroupPipeline'
import { ApiClientError } from '../../api/client'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { buildCreateFromZkUrl, buildPackingRevisionCompletaUrl } from '../../utils/productRoutes'
import {
  ESTADOS_ACTIVOS, ESTADOS_ITEM_COPILOT_ACTIVOS,
  CODIGO_PACKING_SIN_NEW, PackingSinNewBanner, textoEstadoItem, useNombreIa, type ModoPanel,
} from './togroupPipelineShared'
import { RutaConfigCard } from './RutaConfigCard'
import { PackingPrefijoNumero } from './PackingPrefijoNumero'
import { PlantillaPersonalizadaCard } from './PlantillaPersonalizadaCard'
import { FuentesPromptModal } from './FuentesPromptModal'
import { CopilotCard } from './CopilotCard'
import { ReprocesarModal } from './ReprocesarModal'
import { TogroupResultadosLista } from './TogroupResultadosLista'
import { FuentesReutilizablesCard } from './FuentesReutilizablesCard'
import { DescripcionesWspCard } from './DescripcionesWspCard'
import { RepuestosTotalCard } from './RepuestosTotalCard'
import { useVistaCompartida } from './useVistaCompartida'
import { useEnviarAGrilla } from './useEnviarAGrilla'
import { OtrasMarcasTab, type DestinoOtrasMarcas } from './OtrasMarcasTab'
import type {
  TogroupBatchItem,
  TogroupItemEstado,
  TogroupModoLote,
} from '../../types/api'

type Pestana = 'togroup' | 'otras'
const CLAVE_PESTANA = 'togroup:pestana'

/** Qué pestaña y qué modelo estaban abiertos: sobrevive a una recarga, no pasa a otro dispositivo. */
function leerPestana(): { pestana: Pestana; destino: DestinoOtrasMarcas | null } {
  try {
    const v = JSON.parse(sessionStorage.getItem(CLAVE_PESTANA) ?? 'null')
    if (v?.pestana === 'otras') return { pestana: 'otras', destino: v.destino ?? null }
    return { pestana: 'togroup', destino: v?.destino ?? null }
  } catch {
    return { pestana: 'togroup', destino: null }
  }
}

export function TogroupPipelinePage() {
  useDocumentTitle('Fichas técnicas TOGroup')
  const confirm = useConfirm()
  const ia = useNombreIa()
  const [modo, setModo] = useState<TogroupModoLote>('modelos')
  const [codigosTexto, setCodigosTexto] = useState('')
  const [packingPrefijo, setPackingPrefijo] = useState('')
  const [packingNumero, setPackingNumero] = useState('')
  const [incluirRepuestos, setIncluirRepuestos] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  // Derivado de `searchParams`, nunca duplicado en su propio useState: un
  // click en una notificación (`navigate(enlace)` desde `NotificationBell`)
  // cambia la URL sin desmontar esta página -- un batchId propio en useState
  // se queda con el valor viejo para siempre, así que el click "no llevaba a
  // nada" cuando la pestaña ya estaba abierta en otro lote (incidente
  // 2026-09-14).
  const batchId = searchParams.get('batch')
  //: Fase 2026-09-15: click en la notificación de un item puntual (auditoría
  //: pendiente) -- ver TogroupResultadosLista, hace scroll y resalta esa
  //: fila/tarjeta en vez de dejar al usuario buscarla a mano en el lote.
  const itemDestacado = searchParams.get('item')
  const [panelAbierto, setPanelAbierto] = useState<{ codigo: string; modo: ModoPanel } | null>(null)
  const [panelReprocesar, setPanelReprocesar] = useState<string | null>(null)
  const [seleccionados, setSeleccionados] = useState<Set<string>>(new Set())
  const queryClient = useQueryClient()
  // `?otras=P2026-128` (Control Packing UL): abre ese packing en «Otras marcas»; `?packing=`, en la de siempre.
  const [abierto, setAbierto] = useState(() => {
    const otras = searchParams.get('otras')
    if (otras) return { pestana: 'otras' as Pestana, destino: { packing_id: otras, modelo: null } }
    return searchParams.get('packing') ? { ...leerPestana(), pestana: 'togroup' as Pestana } : leerPestana()
  })
  const enOtras = abierto.pestana === 'otras'
  useEffect(() => {
    try {
      sessionStorage.setItem(CLAVE_PESTANA, JSON.stringify(abierto))
    } catch {
      // Navegación privada: solo se pierde al recargar.
    }
  }, [abierto])

  const { cargada: vistaCargada } = useVistaCompartida(
    {
      batch: batchId, modo, codigos: codigosTexto, packing_prefijo: packingPrefijo,
      packing_numero: packingNumero, incluir_repuestos: incluirRepuestos, seleccionados: [...seleccionados],
    },
    (v) => {
      setModo(v.modo)
      setCodigosTexto(v.codigos)
      setPackingPrefijo(v.packing_prefijo)
      setPackingNumero(v.packing_numero)
      setIncluirRepuestos(v.incluir_repuestos)
      setSeleccionados(new Set(v.seleccionados))
      if (v.batch !== batchId) setSearchParams(v.batch ? { batch: v.batch } : {}, { replace: true })
    },
  )

  // `?packing=P2026-122` (lo usa la mascota: «sube las fichas del packing 122»): deja el packing escrito
  // DESPUÉS de cargar la vista compartida (si no, la pisaría); «Iniciar lote» lo pulsa siempre la persona.
  const packingPedido = useRef(searchParams.get('packing'))
  useEffect(() => {
    const m = vistaCargada ? /^(P\d{4})-(\d{1,4})$/.exec(packingPedido.current ?? '') : null
    if (!m) return
    packingPedido.current = null
    setModo('packing')
    setPackingPrefijo(m[1])
    setPackingNumero(m[2])
  }, [vistaCargada])

  // Un aviso (?batch=…&item=…) de un lote de otras marcas abre su pestaña, en ese modelo. Se pregunta
  // una vez por aviso: la vista compartida puede reescribir la URL antes de que llegue la respuesta.
  const montada = useRef(false)
  useEffect(() => {
    montada.current = true
    return () => { montada.current = false }
  }, [])
  useEffect(() => {
    if (!batchId || !itemDestacado) return
    queryClient.fetchQuery({
      queryKey: ['togroup-pipeline-batch', batchId],
      queryFn: ({ signal }) => api.estado(batchId, signal),
    }).then((l) => {
      if (l.modo !== 'otras_marcas' || !montada.current) return
      setAbierto({
        pestana: 'otras',
        destino: {
          packing_id: `P${(l.packing_prefix ?? '').replace(/^P/i, '')}-${l.packing_numero}`,
          modelo: itemDestacado.replaceAll('/', '∕'), // la carpeta del modelo usa «∕»
        },
      })
      setSearchParams((prev) => (prev.get('batch') === batchId ? new URLSearchParams() : prev), { replace: true })
    }, () => {
      // La consulta normal del lote ya muestra el error.
    })
  }, [batchId, itemDestacado, queryClient, setSearchParams])

  const codigosPegados = () => codigosTexto.split(/\r?\n/).map((c) => c.trim()).filter(Boolean)

  const crear = useMutation({
    mutationFn: (forzarScraping?: boolean) => {
      if (modo === 'packing') {
        const numero = Number(packingNumero)
        return api.crearLotePacking(packingPrefijo.trim(), numero, forzarScraping === true, incluirRepuestos)
      }
      return api.crearLoteModelos(codigosPegados(), incluirRepuestos)
    },
    onSuccess: (res) => {
      setSearchParams({ batch: res.batch_id }, { replace: true })
    },
  })

  // Packing o lista ya scrapeados: arma el lote con las fuentes y la plantilla de la
  // cola ya cargadas, sin tocar TOGroup (lo que sigue es "Encolar a Copilot").
  const armarDesdePacking = useMutation({
    mutationFn: () => modo === 'packing'
      ? api.armarLoteDesdePacking(packingPrefijo.trim(), Number(packingNumero), incluirRepuestos)
      : api.armarLoteDesdeModelos(codigosPegados(), incluirRepuestos),
    onSuccess: (res) => {
      setSearchParams({ batch: res.batch_id }, { replace: true })
    },
  })

  // Pestaña abierta en frío (sin ?batch=, típicamente desde la notificación
  // de Copilot en otro dispositivo) -- adopta sola el último lote creado.
  // Se desactiva apenas batchId queda seteado, no compite con un lote nuevo.
  // Espera a la vista compartida: si otro dispositivo ya mira un lote, gana ese.
  const ultimoLoteQuery = useQuery({
    queryKey: ['togroup-pipeline-ultimo'],
    queryFn: ({ signal }) => api.ultimoLote(signal),
    enabled: batchId === null && vistaCargada,
  })
  useEffect(() => {
    if (batchId === null && ultimoLoteQuery.data) {
      setSearchParams({ batch: ultimoLoteQuery.data.batch_id }, { replace: true })
    }
  }, [batchId, ultimoLoteQuery.data, setSearchParams])

  const consulta = useQuery({
    queryKey: ['togroup-pipeline-batch', batchId],
    queryFn: ({ signal }) => api.estado(batchId as string, signal),
    enabled: batchId !== null,
    refetchInterval: (query) => {
      const data = query.state.data
      if (!data) return 3000
      const loteActivo = ESTADOS_ACTIVOS.includes(data.estado)
      // Encolados incluidos: entre un modelo y el siguiente ninguno está "activo" y la
      // pantalla dejaba de refrescarse aunque la cola siguiera avanzando (2026-11-24).
      const copilotActivo = data.items.some(
        (it) => ESTADOS_ITEM_COPILOT_ACTIVOS.includes(it.estado) || it.estado === 'ESPERANDO_AUDITORIA' ||
          (it.estado === 'ESPERANDO_COPILOT' && it.copilot_queue_enabled),
      )
      return loteActivo || copilotActivo ? 3000 : false
    },
    // El lote puede tardar minutos (scraping real). El usuario tiene que poder
    // cambiar de pestaña y seguir trabajando en otra cosa (requisito explícito)
    // sin que el polling se pause -- el default de react-query lo pausa apenas
    // la pestaña pierde el foco (hallazgo real de la validación 2026-09-02: un
    // lote que ya había terminado seguía mostrando "Pendiente" en pantalla).
    refetchIntervalInBackground: true,
  })

  // Sincronización entre dispositivos (fase 2026-09-17): SSE por encima del
  // polling de arriba, no en su reemplazo -- si el stream no conecta (red
  // restrictiva, reinicio del backend) el polling de `consulta` sigue
  // funcionando igual que siempre. EventSource reconecta solo ante un corte;
  // no hace falta lógica de reintento acá.
  useEffect(() => {
    if (batchId === null) return
    const stream = new EventSource(api.streamUrl(batchId))
    stream.onmessage = (ev) => {
      try {
        const sobre = JSON.parse(ev.data) as { data?: unknown }
        if (sobre.data) queryClient.setQueryData(['togroup-pipeline-batch', batchId], sobre.data)
      } catch {
        // Mensaje mal formado: se ignora, el próximo tick del backend corrige solo.
      }
    }
    return () => stream.close()
  }, [batchId, queryClient])

  const cancelar = useMutation({
    mutationFn: () => api.cancelarLote(batchId as string),
    onSuccess: (res) => queryClient.setQueryData(['togroup-pipeline-batch', batchId], res),
  })

  // Misma queryKey que CopilotCard -- TanStack Query deduplica la petición,
  // esto no dispara un segundo polling real. Se usa acá solo para
  // deshabilitar "Enviar a Copilot" mientras cualquier item esté activo.
  const copilotEstadoQuery = useQuery({
    queryKey: ['copilot-status'],
    queryFn: ({ signal }) => api.copilotEstado(signal),
    refetchInterval: 5000,
    refetchIntervalInBackground: true,
  })
  const copilotOcupado = copilotEstadoQuery.data?.ejecucion_activa ?? false
  //: Fase 2B.2: única plantilla que el backend acepta para enviar. Se lee del
  //: estado del bridge, nunca se codifica acá -- la fuente es
  //: `togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA`.
  const versionAutorizada = copilotEstadoQuery.data?.cola_prompt_version_autorizada ?? null

  const enviarACopilot = useMutation({
    mutationFn: (codigoIngresado: string) => api.copilotIniciarEnvio(batchId as string, codigoIngresado),
    onSuccess: (res) => queryClient.setQueryData(['togroup-pipeline-batch', batchId], res),
  })

  const reintentarManual = useMutation({
    mutationFn: (codigoIngresado: string) => api.copilotReintentarManual(batchId as string, codigoIngresado),
    onSuccess: (res) => queryClient.setQueryData(['togroup-pipeline-batch', batchId], res),
  })

  const prepararConVersion = useMutation({
    mutationFn: (codigoIngresado: string) =>
      api.prepararItemConVersion(batchId as string, codigoIngresado, versionAutorizada as string),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] }),
  })

  // Tarea 2026-09-15: preparar en masivo todos los pendientes con la
  // plantilla que ya autoriza la cola -- mismo criterio por item que
  // `puedePreparar` (ver TogroupResultadosLista), nunca envía nada a
  // Copilot, así que no hay problema de concurrencia en hacerlo en lote.
  const prepararLoteConVersion = useMutation({
    // Un solo request: uno por item chocaba con el rate limit (20/min) y
    // los sobrantes quedaban sin preparar (lote de 27 -> 7 fallidos, 2026-09-26).
    mutationFn: (items: TogroupBatchItem[]) =>
      api.prepararLoteConVersion(
        batchId as string, items.map((it) => it.codigo_ingresado), versionAutorizada as string,
      ),
    onSuccess: () => {
      if (batchId) queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })

  const encolarLote = useMutation({
    mutationFn: (codigos: string[]) => api.copilotEncolar(batchId as string, codigos),
    onSuccess: () => {
      setSeleccionados(new Set())
      if (batchId) queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })

  const enviarAGrilla = useEnviarAGrilla()

  const estadoLote = consulta.data
  //: Mismo criterio que habilita "Enviar a Copilot" por item (`puedeEnviar`
  //: más abajo, en el render de la fila) -- acá se recalcula aparte solo
  //: para poder ofrecer "seleccionar todos los elegibles" antes de mapear
  //: la tabla.
  const elegiblesParaEncolar = (estadoLote?.items ?? [])
    .filter(
      (it) =>
        it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado &&
        versionAutorizada != null && it.prompt_version === versionAutorizada,
    )
    .map((it) => it.codigo_ingresado)
  const itemsListo = (estadoLote?.items ?? []).filter((it) => it.estado === 'LISTO')
  //: Mismo criterio que `puedePreparar` por fila (TogroupResultadosLista) --
  //: recalculado acá aparte solo para poder ofrecer el botón "preparar todos".
  const itemsParaPreparar = (estadoLote?.items ?? []).filter((it) => {
    const versionOk = versionAutorizada != null && it.prompt_version === versionAutorizada
    return (
      it.estado === 'ESPERANDO_COPILOT' && versionAutorizada != null && !versionOk &&
      it.copilot_intentos === 0 && !it.copilot_envio_registrado
    )
  })
  const loteActivo = estadoLote ? ESTADOS_ACTIVOS.includes(estadoLote.estado) : false
  const cuenta = (f: (it: TogroupBatchItem) => boolean) => estadoLote?.items.filter(f).length ?? 0
  const avance = {
    listos: cuenta((it) => it.estado === 'LISTO'),
    enCurso: cuenta((it) => ESTADOS_ITEM_COPILOT_ACTIVOS.includes(it.estado)),
    enCola: cuenta((it) => it.estado === 'ESPERANDO_COPILOT' && it.copilot_queue_enabled),
    sinEncolar: cuenta((it) => it.estado === 'ESPERANDO_COPILOT' && !it.copilot_queue_enabled),
    revisar: cuenta((it) => ['ERROR', 'ERROR_REQUIERE_REVISION', 'ESPERANDO_AUDITORIA'].includes(it.estado)),
  }
  const envio = copilotEstadoQuery.data
  const puedeIniciar =
    modo === 'packing' ? packingPrefijo.trim() !== '' && packingNumero.trim() !== '' : codigosTexto.trim() !== ''

  const crearEsPackingSinNew =
    crear.isError && crear.error instanceof ApiClientError && crear.error.codigo === CODIGO_PACKING_SIN_NEW

  return (
    <div className="page-enter space-y-4 p-4">
      <div className="page-shell space-y-3">
      <header>
        <h1 className="page-title">Fichas técnicas TOGroup</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Por lista (un Modelo o SKU por línea) o por packing (los NEW y los que aún no tienen ficha).
        </p>
      </header>

      <CopilotCard />

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Marcas">
        {([['togroup', 'TOTAL y JADEVER'], ['otras', 'Otras marcas']] as const).map(([id, texto]) => (
          <button
            key={id} type="button" role="tab" aria-selected={abierto.pestana === id}
            className={`btn-secondary ${abierto.pestana === id ? 'bg-[var(--color-info-bg)]' : ''}`}
            onClick={() => setAbierto((a) => ({ ...a, pestana: id }))}
          >
            {texto}
          </button>
        ))}
      </div>

      {enOtras && (
        <OtrasMarcasTab destino={abierto.destino} onDestino={(destino) => setAbierto({ pestana: 'otras', destino })} />
      )}

      {!enOtras && (<>
      {/* Herramientas y ajustes: cerradas, una línea cada una; de a dos por fila si hay ancho. */}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-2 lg:grid-cols-2">
      <DescripcionesWspCard />

      <RepuestosTotalCard />

      <PlantillaPersonalizadaCard batchId={batchId} items={estadoLote?.items ?? []} />

      <PlantillaPersonalizadaCard batchId={batchId} items={estadoLote?.items ?? []} repuestos />

      <RutaConfigCard
        titulo="Excel de medida/peso"
        loadingLabel="Consultando la ruta configurada…"
        tipo="archivo"
        inputId="togroup-specs-lineas-ruta"
        inputLabel="Ruta nueva (archivo .xlsx, local o UNC)"
        queryKey={['togroup-specs-lineas-source']}
        queryFn={api.specsLineasSource}
        mutationFn={api.guardarSpecsLineasSource}
      />

      <RutaConfigCard
        titulo="Carpeta del pipeline (BASURA_UI)"
        loadingLabel="Consultando la ruta configurada…"
        tipo="carpeta"
        inputId="togroup-pipeline-dir-ruta"
        inputLabel="Ruta nueva (carpeta, local o UNC)"
        queryKey={['togroup-pipeline-dir-source']}
        queryFn={api.pipelineDirSource}
        mutationFn={api.guardarPipelineDirSource}
      />

      <FuentesReutilizablesCard
        onScrapearDeNuevo={(modelo) => {
          setModo('modelos')
          setCodigosTexto(modelo)
        }}
        onReutilizado={(nuevoBatchId) => setSearchParams({ batch: nuevoBatchId }, { replace: true })}
      />
      </div>

      <section className="card-surface space-y-3">
        <div className="flex gap-4 text-sm" role="radiogroup" aria-label="Modo de ingreso">
          <label className="flex items-center gap-1.5">
            <input
              type="radio"
              name="modo-lote"
              checked={modo === 'modelos'}
              onChange={() => setModo('modelos')}
              disabled={crear.isPending || loteActivo}
            />
            Lista de modelos
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="radio"
              name="modo-lote"
              checked={modo === 'packing'}
              onChange={() => setModo('packing')}
              disabled={crear.isPending || loteActivo}
            />
            Packing
          </label>
        </div>

        {modo === 'modelos' ? (
          <>
            <label className="block text-sm font-medium" htmlFor="togroup-codigos">
              Modelos o SKU (uno por línea)
            </label>
            <textarea
              id="togroup-codigos"
              className="h-40 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-sm"
              value={codigosTexto}
              onChange={(e) => setCodigosTexto(e.target.value)}
              disabled={crear.isPending || loteActivo}
            />
          </>
        ) : (
          <PackingPrefijoNumero
            prefijo={packingPrefijo} numero={packingNumero}
            onPrefijoChange={setPackingPrefijo} onNumeroChange={setPackingNumero}
            disabled={crear.isPending || loteActivo}
          />
        )}

        <label className="flex items-start gap-1.5 text-sm">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={incluirRepuestos}
            onChange={(e) => setIncluirRepuestos(e.target.checked)}
            disabled={crear.isPending || loteActivo}
          />
          <span>
            Mandar repuestos (-SP-) a {ia}
            <span className="block text-xs text-[var(--color-text-muted)]">
              {incluirRepuestos
                ? 'Van con la foto de AMS y la ficha de Repuestos TOTAL (usa el Chrome del recolector).'
                : 'Apagado: los -SP- se separan del lote y solo se baja su foto de AMS; su ficha sale de Repuestos TOTAL.'}
            </span>
          </span>
        </label>

        <div className="flex flex-wrap items-end gap-4">
          <button
            type="button"
            className="btn-primary"
            aria-busy={crear.isPending}
            disabled={crear.isPending || !puedeIniciar || loteActivo}
            title={modo === 'packing'
              ? 'Si todos los modelos del packing ya se scrapearon, arma el lote con esas fuentes (sin volver a scrapear).'
              : undefined}
            onClick={() => crear.mutate(undefined)}
          >
            {crear.isPending ? 'Iniciando…' : 'Iniciar lote'}
          </button>
          {modo === 'packing' && (
            <button
              type="button"
              className="btn-secondary"
              disabled={crear.isPending || !puedeIniciar || loteActivo}
              title="Vuelve a scrapear TOGroup aunque el packing ya tenga fuentes guardadas."
              onClick={() => crear.mutate(true)}
            >
              Scrapear de nuevo
            </button>
          )}
          <button
            type="button"
            className="btn-secondary"
            aria-busy={armarDesdePacking.isPending}
            disabled={armarDesdePacking.isPending || !puedeIniciar}
            title={`Para ${modo === 'packing' ? 'un packing' : 'modelos'} que ya scrapeaste: arma un lote con fuentes y plantilla ya cargadas, sin volver a scrapear.`}
            onClick={() => armarDesdePacking.mutate()}
          >
            {armarDesdePacking.isPending ? 'Armando…' : 'Armar desde scrapeados'}
          </button>
          {loteActivo && (
            <button
              type="button"
              className={`rounded-md border border-[var(--color-danger)] px-4 py-2 text-sm font-semibold text-[var(--color-danger)] disabled:opacity-50 ${cancelar.isPending ? 'button-loading' : ''}`}
              disabled={cancelar.isPending}
              onClick={() => cancelar.mutate()}
            >
              {cancelar.isPending ? 'Cancelando…' : 'Cancelar lote'}
            </button>
          )}
        </div>
        {crearEsPackingSinNew && <PackingSinNewBanner />}
        {crear.isError && !crearEsPackingSinNew && <ErrorBanner error={crear.error} />}
        {cancelar.isError && <ErrorBanner error={cancelar.error} />}
        {armarDesdePacking.isError && <ErrorBanner error={armarDesdePacking.error} />}
        {armarDesdePacking.isSuccess && (
          <div className="space-y-1 text-xs" role="status">
            <p>
              {armarDesdePacking.data.listos} de {armarDesdePacking.data.total} modelo(s) listos para encolar a Copilot.
            </p>
            {armarDesdePacking.data.omitidos.length > 0 && (
              <p className="text-[var(--color-danger)]">
                Sin scraping previo (hay que scrapearlos): {armarDesdePacking.data.omitidos
                  .map((o) => o.codigo_ingresado).join(', ')}
              </p>
            )}
            {armarDesdePacking.data.con_problemas.length > 0 && (
              <p className="text-[var(--color-danger)]">
                No se pudieron preparar: {armarDesdePacking.data.con_problemas
                  .map((o) => `${o.codigo_ingresado} (${o.motivo})`).join(' · ')}
              </p>
            )}
          </div>
        )}
      </section>

      {batchId && consulta.isLoading && <LoadingBlock label="Cargando estado del lote…" />}
      {batchId && consulta.isError && <ErrorBanner error={consulta.error} onRetry={() => consulta.refetch()} />}
      </>)}
      </div>

      {!enOtras && estadoLote && (
        <>
        <div className="page-shell space-y-4">
          <div className="card-surface">
            <p className="font-semibold">
              Estado del lote: {estadoLote.estado.replace('_COPILOT', ` ${ia.toUpperCase()}`)}
              {estadoLote.modo === 'packing' && estadoLote.packing_prefix && (
                <span className="ml-2 text-sm font-normal text-[var(--color-text-muted)]">
                  (packing {estadoLote.packing_prefix}-{estadoLote.packing_numero})
                </span>
              )}
            </p>
            {estadoLote.paso_actual && (
              <p className="mt-1 text-sm text-[var(--color-text-muted)]">{estadoLote.paso_actual}</p>
            )}
            <p className="mt-1 text-sm text-[var(--color-text-muted)]">
              {avance.listos} de {estadoLote.items.length} listos · {avance.enCurso} en curso · {avance.enCola} en
              cola · {avance.sinEncolar} sin encolar · {avance.revisar} para revisar
            </p>
            {envio?.ejecucion_activa && envio.batch_id_activo === estadoLote.batch_id && (
              <p className="mt-1 text-sm text-[var(--color-info)]" role="status">
                🔄 {envio.modelo_activo}: {envio.paso ?? textoEstadoItem(envio.estado_item_activo as TogroupItemEstado, ia)}
                {envio.paso_segundos != null && ` · desde hace ${envio.paso_segundos} s`}
              </p>
            )}
            {estadoLote.error && (
              <p className="mt-1 text-sm text-[var(--color-danger)]">{estadoLote.error}</p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <button
                type="button"
                className="btn-primary"
                aria-busy={encolarLote.isPending}
                disabled={seleccionados.size === 0 || encolarLote.isPending}
                title="Habilita los items seleccionados para el coordinador de cola. No los envía acá mismo -- el coordinador (si está activado) los toma de a uno."
                onClick={async () => {
                  const codigos = [...seleccionados]
                  if (
                    await confirm(
                      `¿Encolar ${codigos.length} item(s) para ${ia}? Quedan habilitados para que el ` +
                        'coordinador de cola los envíe de a uno; no se envían en este momento.',
                      { tono: 'danger' },
                    )
                  ) {
                    encolarLote.mutate(codigos)
                  }
                }}
              >
                {encolarLote.isPending
                  ? 'Encolando…'
                  : `Encolar ${seleccionados.size} seleccionado(s) a ${ia}`}
              </button>
              {itemsListo.length > 0 && (
                <button
                  type="button"
                  className={`rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm disabled:opacity-50 ${enviarAGrilla.isPending ? 'button-loading' : ''}`}
                  disabled={enviarAGrilla.isPending}
                  title="Precarga en /productos-grilla los campos que Copilot ya completó para cada item Listo. No guarda nada: el guardado real lo hacés desde la grilla."
                  onClick={() => enviarAGrilla.mutate(itemsListo)}
                >
                  {enviarAGrilla.isPending
                    ? 'Enviando…'
                    : `Enviar los ${itemsListo.length} Listo a grilla`}
                </button>
              )}
              {itemsParaPreparar.length > 0 && (
                <button
                  type="button"
                  className={`rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm disabled:opacity-50 ${prepararLoteConVersion.isPending ? 'button-loading' : ''}`}
                  disabled={prepararLoteConVersion.isPending}
                  title={`Recalcula las fuentes y fija la plantilla ${versionAutorizada} para cada item pendiente. No envía nada a Copilot.`}
                  onClick={() => prepararLoteConVersion.mutate(itemsParaPreparar)}
                >
                  {prepararLoteConVersion.isPending
                    ? 'Preparando…'
                    : `Preparar los ${itemsParaPreparar.length} pendientes con plantilla ${versionAutorizada}`}
                </button>
              )}
            </div>
            <a
              className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm"
              href={urlExportar(estadoLote.batch_id)}
            >
              Exportar a Excel
            </a>
          </div>
          {encolarLote.isError && <ErrorBanner error={encolarLote.error} />}
          {encolarLote.isSuccess && encolarLote.data && (
            <p className="text-xs text-[var(--color-success)]">
              {encolarLote.data.resultados.filter((r) => r.encolado).length} de{' '}
              {encolarLote.data.resultados.length} item(s) encolados ✓
              {encolarLote.data.resultados.some((r) => !r.encolado) && (
                <span className="ml-1 text-[var(--color-danger)]">
                  ({encolarLote.data.resultados.filter((r) => !r.encolado)
                    .map((r) => `${r.codigo_ingresado}: ${r.motivo}`).join(' · ')})
                </span>
              )}
            </p>
          )}
          {enviarAGrilla.isError && <ErrorBanner error={enviarAGrilla.error} />}
          {prepararLoteConVersion.isError && <ErrorBanner error={prepararLoteConVersion.error} />}
          {prepararLoteConVersion.isSuccess && prepararLoteConVersion.data && (
            <p className="text-xs text-[var(--color-success)]">
              {prepararLoteConVersion.data.total - prepararLoteConVersion.data.fallidos} de{' '}
              {prepararLoteConVersion.data.total} item(s) preparados ✓
              {prepararLoteConVersion.data.fallidos > 0 && ` (${prepararLoteConVersion.data.fallidos} fallaron)`}
            </p>
          )}
          {enviarAGrilla.isSuccess && enviarAGrilla.data.sinCargar.length > 0 && (
            <div role="alert" className="card-surface space-y-2 border-[var(--color-warning)] text-sm">
              <p className="text-[var(--color-warning)]">
                {enviarAGrilla.data.sinCargar.length} de {enviarAGrilla.data.total} modelo(s) no se
                pudieron precargar (todavía no existen en BD_PRODUCTOS). Dalos de alta desde ZK y volvé a
                intentar
                {enviarAGrilla.data.sinCargar.length < enviarAGrilla.data.total &&
                  ', o entrá a la grilla igual con los que sí se precargaron'}
                .
              </p>
              <div className="flex flex-wrap gap-2">
                {enviarAGrilla.data.sinCargar.length < enviarAGrilla.data.total ? (
                  // Mezcla real: algunos ya existen (piden edición) y otros son
                  // nuevos (piden alta) -- dos guardados reales distintos sobre
                  // el mismo Excel, pero UNA sola pantalla para revisar los N
                  // juntos (pedido explícito de Jhordy 2026-09-28: "tiene que
                  // ser los 27"). Ver PackingRevisionCompletaPage.
                  <Link
                    to={buildPackingRevisionCompletaUrl(enviarAGrilla.data.sinCargar)}
                    className="inline-flex min-h-11 items-center rounded-md border border-[var(--color-info)] px-3 py-1.5 text-xs font-medium text-[var(--color-info)]"
                  >
                    Revisar los {enviarAGrilla.data.total} juntos (altas + edición)
                  </Link>
                ) : (
                  <Link
                    to={buildCreateFromZkUrl(enviarAGrilla.data.sinCargar)}
                    className="inline-flex min-h-11 items-center rounded-md border border-[var(--color-info)] px-3 py-1.5 text-xs font-medium text-[var(--color-info)]"
                  >
                    Dar de alta los {enviarAGrilla.data.sinCargar.length} faltantes (con lo de Copilot)
                  </Link>
                )}
              </div>
            </div>
          )}
        </div>

        <section className="space-y-3">
          <TogroupResultadosLista
            batchId={estadoLote.batch_id}
            items={estadoLote.items}
            itemDestacado={itemDestacado}
            versionAutorizada={versionAutorizada}
            copilotOcupado={copilotOcupado}
            seleccionados={seleccionados}
            onToggleSeleccionado={(codigo, marcado) =>
              setSeleccionados((prev) => {
                const next = new Set(prev)
                if (marcado) next.add(codigo)
                else next.delete(codigo)
                return next
              })
            }
            elegiblesParaEncolar={elegiblesParaEncolar}
            onSeleccionarTodos={(marcado) => setSeleccionados(marcado ? new Set(elegiblesParaEncolar) : new Set())}
            onVerFuentes={(codigo) => setPanelAbierto({ codigo, modo: 'fuentes' })}
            onVerPrompt={(codigo) => setPanelAbierto({ codigo, modo: 'prompt' })}
            enviarACopilot={enviarACopilot}
            onEnviarACopilot={(codigo) => enviarACopilot.mutate(codigo)}
            prepararConVersion={prepararConVersion}
            onPrepararConVersion={(codigo) => prepararConVersion.mutate(codigo)}
            onReprocesar={(codigo) => setPanelReprocesar(codigo)}
            enviarAGrilla={enviarAGrilla}
            onEnviarAGrilla={(item) => enviarAGrilla.mutate([item])}
            reintentarManual={reintentarManual}
            onReintentarManual={(codigo) => reintentarManual.mutate(codigo)}
          />
          {enviarACopilot.isError && <ErrorBanner error={enviarACopilot.error} />}
          {reintentarManual.isError && <ErrorBanner error={reintentarManual.error} />}
        </section>
        </>
      )}

      {panelAbierto && estadoLote && (
        <FuentesPromptModal
          batchId={estadoLote.batch_id}
          codigoIngresado={panelAbierto.codigo}
          modoInicial={panelAbierto.modo}
          onClose={() => setPanelAbierto(null)}
        />
      )}

      {panelReprocesar && estadoLote && (
        <ReprocesarModal
          batchId={estadoLote.batch_id}
          codigoIngresado={panelReprocesar}
          onClose={() => setPanelReprocesar(null)}
        />
      )}
    </div>
  )
}
