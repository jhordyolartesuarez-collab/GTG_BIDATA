import { Fragment, useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import * as api from '../../api/togroupPipeline'
import { urlExportar } from '../../api/togroupPipeline'
import * as productsApi from '../../api/products'
import { ApiClientError } from '../../api/client'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { saveLocalChanges, setSearchResults } from '../search/searchWorkspace'
import { buildCreateFromZkUrl } from '../../utils/productRoutes'
import { mapearTogroupItemAGrilla } from './togroupToGrid'
import {
  Celda, ESTADO_ITEM, TONOS, ESTADOS_ACTIVOS, ESTADOS_ITEM_COPILOT_ACTIVOS,
  CODIGO_PACKING_SIN_NEW, PackingSinNewBanner, type ModoPanel,
} from './togroupPipelineShared'
import { PackingRutaCard } from './PackingRutaCard'
import { PlantillaPersonalizadaCard } from './PlantillaPersonalizadaCard'
import { FuentesPromptModal } from './FuentesPromptModal'
import { CopilotCard } from './CopilotCard'
import { AuditoriaForm } from './AuditoriaForm'
import { ReprocesarModal } from './ReprocesarModal'
import { FuentesReutilizablesCard } from './FuentesReutilizablesCard'
import type {
  TogroupBatchItem,
  TogroupModoLote,
} from '../../types/api'

export function TogroupPipelinePage() {
  const [modo, setModo] = useState<TogroupModoLote>('modelos')
  const [codigosTexto, setCodigosTexto] = useState('')
  const [packingPrefijo, setPackingPrefijo] = useState('')
  const [packingNumero, setPackingNumero] = useState('')
  const [searchParams, setSearchParams] = useSearchParams()
  // Derivado de `searchParams`, nunca duplicado en su propio useState: un
  // click en una notificación (`navigate(enlace)` desde `NotificationBell`)
  // cambia la URL sin desmontar esta página -- un batchId propio en useState
  // se queda con el valor viejo para siempre, así que el click "no llevaba a
  // nada" cuando la pestaña ya estaba abierta en otro lote (incidente
  // 2026-09-14).
  const batchId = searchParams.get('batch')
  const [panelAbierto, setPanelAbierto] = useState<{ codigo: string; modo: ModoPanel } | null>(null)
  const [panelReprocesar, setPanelReprocesar] = useState<string | null>(null)
  const [seleccionados, setSeleccionados] = useState<Set<string>>(new Set())
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const crear = useMutation({
    mutationFn: () => {
      if (modo === 'packing') {
        const numero = Number(packingNumero)
        return api.crearLotePacking(packingPrefijo.trim(), numero)
      }
      const codigos = codigosTexto
        .split(/\r?\n/)
        .map((c) => c.trim())
        .filter(Boolean)
      return api.crearLoteModelos(codigos)
    },
    onSuccess: (res) => {
      setSearchParams({ batch: res.batch_id }, { replace: true })
    },
  })

  // Pestaña abierta en frío (sin ?batch=, típicamente desde la notificación
  // de Copilot en otro dispositivo) -- adopta sola el último lote creado.
  // Se desactiva apenas batchId queda seteado, no compite con un lote nuevo.
  const ultimoLoteQuery = useQuery({
    queryKey: ['togroup-pipeline-ultimo'],
    queryFn: ({ signal }) => api.ultimoLote(signal),
    enabled: batchId === null,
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
      const copilotActivo = data.items.some(
        (it) => ESTADOS_ITEM_COPILOT_ACTIVOS.includes(it.estado) || it.estado === 'ESPERANDO_AUDITORIA',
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

  const prepararConVersion = useMutation({
    mutationFn: (codigoIngresado: string) =>
      api.prepararItemConVersion(batchId as string, codigoIngresado, versionAutorizada as string),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] }),
  })

  const encolarLote = useMutation({
    mutationFn: (codigos: string[]) => api.copilotEncolar(batchId as string, codigos),
    onSuccess: () => {
      setSeleccionados(new Set())
      if (batchId) queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })

  // Fase 2026-09-09: "Enviar a grilla" -- precarga en /productos-grilla los
  // campos que Copilot ya completó, vía el MISMO mecanismo real que "Editar
  // resultados en grilla" de ProductsListPage (busquedaMasiva + workspace).
  // Nunca guarda nada: solo precarga `cambiosLocales`, el guardado real lo
  // sigue haciendo el usuario desde la grilla (safe_save_service).
  const enviarAGrilla = useMutation({
    mutationFn: async (items: TogroupBatchItem[]) => {
      const modelos = items.map((it) => it.modelo_resuelto ?? it.codigo_ingresado)
      const resultado = await productsApi.busquedaMasiva({ textoPegado: modelos.join('\n'), tipo: 'modelo' })
      const porModelo = new Map(items.map((it) => [it.modelo_resuelto ?? it.codigo_ingresado, it]))
      const sinCargar: string[] = []
      for (const r of resultado.resultados) {
        const item = porModelo.get(r.entrada_original)
        const encontrado = r.estado === 'ENCONTRADO_POR_MODELO' || r.estado === 'ENCONTRADO_POR_SKU'
        if (encontrado && r.producto && item) {
          saveLocalChanges(String(r.producto.modelo), mapearTogroupItemAGrilla(item))
        } else {
          // No está en BD_PRODUCTOS todavía, pero si ZK lo resuelve sin
          // ambigüedad, precargamos igual bajo el Modelo de ZK (T6) -- es la
          // clave que va a tener la fila cuando CreateFromZkPage la cree, así
          // que "Alta desde ZK" ya llega con lo de Copilot puesto. Sigue
          // yendo a `sinCargar`: falta el paso de creación, esto no lo salta.
          if (item && r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA' && r.zk.datos?.modelo) {
            saveLocalChanges(r.zk.datos.modelo, mapearTogroupItemAGrilla(item))
          }
          sinCargar.push(r.entrada_original)
        }
      }
      setSearchResults(resultado.resultados.map((r) => r.entrada_original).join('\n'), 'modelo', resultado)
      return { total: items.length, sinCargar }
    },
    onSuccess: (res) => {
      // Fase 2026-09-10: si TODOS los modelos se precargaron, directo a la
      // grilla (cero fricción extra). Si falta alguno, nos quedamos en esta
      // página y lo mostramos inline con un link por modelo a "Alta desde
      // ZK" (ver banner más abajo) en vez del window.alert genérico de
      // antes -- el usuario sigue pudiendo ir a la grilla con los que sí
      // cargaron desde ese mismo banner.
      if (res.sinCargar.length === 0) navigate('/productos-grilla?origen=workspace')
    },
  })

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
  const loteActivo = estadoLote ? ESTADOS_ACTIVOS.includes(estadoLote.estado) : false
  const puedeIniciar =
    modo === 'packing' ? packingPrefijo.trim() !== '' && packingNumero.trim() !== '' : codigosTexto.trim() !== ''

  const crearEsPackingSinNew =
    crear.isError && crear.error instanceof ApiClientError && crear.error.codigo === CODIGO_PACKING_SIN_NEW

  return (
    <div className="page-enter mx-auto max-w-6xl space-y-6 p-4">
      <header>
        <h1 className="text-xl font-semibold">Fichas técnicas TOGroup</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Lista de modelos: pegá un Modelo o SKU por línea (un SKU se resuelve automáticamente
          contra ZK_ORDENAMIENTO.xlsx). Packing: filtra los modelos NEW de un packing directamente
          desde DESCARGA CONTENEDORES.xlsx, igual que el extractor original. El scraping de TOGroup
          corre en esta PC; un solo item puede estar en Copilot a la vez en toda la app.
        </p>
      </header>

      <CopilotCard />

      <PlantillaPersonalizadaCard batchId={batchId} items={estadoLote?.items ?? []} />

      <FuentesReutilizablesCard
        onScrapearDeNuevo={(modelo) => {
          setModo('modelos')
          setCodigosTexto(modelo)
        }}
        onReutilizado={(nuevoBatchId) => setSearchParams({ batch: nuevoBatchId }, { replace: true })}
      />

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
          <div className="flex flex-wrap gap-4">
            <label className="text-sm">
              Prefijo (ej. P2026)
              <input
                type="text"
                className="mt-1 block w-32 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5"
                value={packingPrefijo}
                onChange={(e) => setPackingPrefijo(e.target.value)}
                disabled={crear.isPending || loteActivo}
              />
            </label>
            <label className="text-sm">
              Número (ej. 55)
              <input
                type="number"
                className="mt-1 block w-24 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5"
                value={packingNumero}
                onChange={(e) => setPackingNumero(e.target.value)}
                disabled={crear.isPending || loteActivo}
              />
            </label>
          </div>
        )}
        {modo === 'packing' && <PackingRutaCard />}

        <div className="flex flex-wrap items-end gap-4">
          <button
            type="button"
            className={`rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${crear.isPending ? 'button-loading' : ''}`}
            disabled={crear.isPending || !puedeIniciar || loteActivo}
            onClick={() => crear.mutate()}
          >
            {crear.isPending ? 'Iniciando…' : 'Iniciar lote'}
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
      </section>

      {batchId && consulta.isLoading && <LoadingBlock label="Cargando estado del lote…" />}
      {batchId && consulta.isError && <ErrorBanner error={consulta.error} onRetry={() => consulta.refetch()} />}

      {estadoLote && (
        <section className="space-y-4">
          <div className="card-surface">
            <p className="font-semibold">
              Estado del lote: {estadoLote.estado}
              {estadoLote.modo === 'packing' && estadoLote.packing_prefix && (
                <span className="ml-2 text-sm font-normal text-[var(--color-text-muted)]">
                  (packing {estadoLote.packing_prefix}-{estadoLote.packing_numero})
                </span>
              )}
            </p>
            {estadoLote.paso_actual && (
              <p className="mt-1 text-sm text-[var(--color-text-muted)]">{estadoLote.paso_actual}</p>
            )}
            {estadoLote.error && (
              <p className="mt-1 text-sm text-[var(--color-danger)]">{estadoLote.error}</p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <button
                type="button"
                className={`rounded-md bg-[var(--color-info)] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${encolarLote.isPending ? 'button-loading' : ''}`}
                disabled={seleccionados.size === 0 || encolarLote.isPending}
                title="Habilita los items seleccionados para el coordinador de cola. No los envía acá mismo -- el coordinador (si está activado) los toma de a uno."
                onClick={() => {
                  const codigos = [...seleccionados]
                  if (
                    window.confirm(
                      `¿Encolar ${codigos.length} item(s) para Copilot? Quedan habilitados para que el ` +
                        'coordinador de cola los envíe de a uno; no se envían en este momento.',
                    )
                  ) {
                    encolarLote.mutate(codigos)
                  }
                }}
              >
                {encolarLote.isPending
                  ? 'Encolando…'
                  : `Encolar ${seleccionados.size} seleccionado(s) a Copilot`}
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
          {enviarAGrilla.isSuccess && enviarAGrilla.data.sinCargar.length > 0 && (
            <div role="alert" className="card-surface space-y-2 border-[var(--color-warning)] text-sm">
              <p className="text-[var(--color-warning)]">
                {enviarAGrilla.data.sinCargar.length} de {enviarAGrilla.data.total} modelo(s) no se
                pudieron precargar (todavía no existen en BD_PRODUCTOS). Dalos de alta desde ZK y volvé a
                intentar, o entrá a la grilla igual con los que sí se precargaron.
              </p>
              <div className="flex flex-wrap gap-2">
                <Link
                  to={buildCreateFromZkUrl(enviarAGrilla.data.sinCargar)}
                  className="inline-flex min-h-11 items-center rounded-md border border-[var(--color-info)] px-3 py-1.5 text-xs font-medium text-[var(--color-info)]"
                >
                  Dar de alta los {enviarAGrilla.data.sinCargar.length} faltantes (con lo de Copilot)
                </Link>
                <button
                  type="button"
                  className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs"
                  onClick={() => navigate('/productos-grilla?origen=workspace')}
                >
                  Ir a la grilla con los que sí se precargaron
                </button>
              </div>
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full min-w-[1000px] text-sm">
              <thead>
                <tr className="text-left text-[var(--color-text-muted)]">
                  <th className="p-2">
                    <input
                      type="checkbox"
                      aria-label="Seleccionar todos los elegibles"
                      checked={elegiblesParaEncolar.length > 0 && seleccionados.size === elegiblesParaEncolar.length}
                      disabled={elegiblesParaEncolar.length === 0}
                      onChange={(e) => setSeleccionados(e.target.checked ? new Set(elegiblesParaEncolar) : new Set())}
                    />
                  </th>
                  <th className="p-2">Código ingresado</th>
                  <th className="p-2">SKU</th>
                  <th className="p-2">Modelo</th>
                  <th className="p-2">Descripción</th>
                  <th className="p-2">Estado scraping</th>
                  <th className="p-2">Estado Copilot</th>
                  <th className="p-2">Fuentes</th>
                  <th className="p-2">Especificaciones</th>
                  <th className="p-2">Aplicación</th>
                  <th className="p-2">Recomendación</th>
                  <th className="p-2">Observación</th>
                  <th className="p-2">Accesorios</th>
                  <th className="p-2">Empaque</th>
                  <th className="p-2">Medida</th>
                  <th className="p-2">Peso</th>
                  <th className="p-2">Auditoría pendiente</th>
                  <th className="p-2">Error</th>
                  <th className="p-2">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {estadoLote.items.map((it: TogroupBatchItem) => {
                  const info = ESTADO_ITEM[it.estado]
                  // El backend exige `prompt_preparado` para servir fuentes/prompt
                  // (obtener_fuentes/obtener_prompt) -- sin este chequeo el botón
                  // quedaba clickeable antes de "Preparar" y siempre fallaba con
                  // TOGROUP_FUENTES_NO_DISPONIBLES (items con fuentes reutilizadas
                  // en particular, que nunca pasan por "preparar" automáticamente).
                  const puedeVerFuentes = it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado
                  //: El envío exige la plantilla autorizada (fase 2B.2): el
                  //: backend rechaza cualquier otra, así que la interfaz no
                  //: ofrece un botón que va a fallar.
                  const versionOk = versionAutorizada != null && it.prompt_version === versionAutorizada
                  const puedeEnviar =
                    it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado && versionOk
                  const puedePreparar =
                    it.estado === 'ESPERANDO_COPILOT' &&
                    versionAutorizada != null &&
                    !versionOk &&
                    it.copilot_intentos === 0 &&
                    !it.copilot_envio_registrado
                  const preparandoEsteItem =
                    prepararConVersion.isPending && prepararConVersion.variables === it.codigo_ingresado
                  const enviandoEsteItem = enviarACopilot.isPending && enviarACopilot.variables === it.codigo_ingresado
                  const tieneError = it.estado === 'ERROR' || it.estado === 'ERROR_REQUIERE_REVISION'
                  const puedeReprocesar = it.estado === 'ERROR' && Boolean(it.respuesta_cruda_copilot)
                  const puedeEnviarAGrilla = it.estado === 'LISTO'
                  const enviandoEsteAGrilla =
                    enviarAGrilla.isPending && enviarAGrilla.variables?.length === 1 &&
                    enviarAGrilla.variables[0].codigo_ingresado === it.codigo_ingresado
                  return (
                    <Fragment key={it.codigo_ingresado}>
                      <tr className="border-t border-[var(--color-border)]">
                        <td className="p-2">
                          {puedeEnviar && (
                            <input
                              type="checkbox"
                              aria-label={`Seleccionar ${it.codigo_ingresado} para encolar`}
                              checked={seleccionados.has(it.codigo_ingresado)}
                              onChange={(e) =>
                                setSeleccionados((prev) => {
                                  const next = new Set(prev)
                                  if (e.target.checked) next.add(it.codigo_ingresado)
                                  else next.delete(it.codigo_ingresado)
                                  return next
                                })
                              }
                            />
                          )}
                        </td>
                        <td className="p-2 font-mono">{it.codigo_ingresado}</td>
                        <td className="p-2 font-mono"><Celda texto={it.sku_ingresado} /></td>
                        <td className="p-2 font-mono">{it.modelo_resuelto ?? '—'}</td>
                        <td className="p-2"><Celda texto={it.descripcion} /></td>
                        <td className="p-2">
                          <span className="text-xs" title={it.observacion_resolucion ?? undefined}>
                            {it.estado_scraping}
                          </span>
                        </td>
                        <td className="p-2">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${TONOS[info.tono]}`}
                            title={it.observacion_resolucion ?? undefined}
                          >
                            {info.icono} {it.estado_copilot}
                          </span>
                        </td>
                        <td className="p-2">
                          {puedeVerFuentes ? (
                            <div className="flex gap-1">
                              <button
                                type="button"
                                className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                                onClick={() => setPanelAbierto({ codigo: it.codigo_ingresado, modo: 'fuentes' })}
                              >
                                Ver fuentes
                              </button>
                              <button
                                type="button"
                                className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                                onClick={() => setPanelAbierto({ codigo: it.codigo_ingresado, modo: 'prompt' })}
                              >
                                Ver prompt
                              </button>
                            </div>
                          ) : (
                            <em className="text-xs text-[var(--color-text-muted)]">—</em>
                          )}
                        </td>
                        <td className="p-2"><Celda texto={it.especificaciones} /></td>
                        <td className="p-2"><Celda texto={it.aplicacion} /></td>
                        <td className="p-2"><Celda texto={it.recomendacion} /></td>
                        <td className="p-2"><Celda texto={it.observacion} /></td>
                        <td className="p-2"><Celda texto={it.accesorios} /></td>
                        <td className="p-2"><Celda texto={it.empaque} /></td>
                        <td className="p-2"><Celda texto={it.medida} /></td>
                        <td className="p-2"><Celda texto={it.peso} /></td>
                        <td className="p-2">
                          {it.estado === 'ESPERANDO_AUDITORIA' || it.pregunta_auditoria ? (
                            <span className="text-xs" title={it.pregunta_auditoria ?? undefined}>Sí</span>
                          ) : (
                            <em className="text-xs text-[var(--color-text-muted)]">No</em>
                          )}
                        </td>
                        <td className="p-2">
                          {tieneError && it.respuesta_cruda_copilot && (
                            <details className="text-xs">
                              <summary className="cursor-pointer text-[var(--color-danger)]">
                                {it.copilot_error ?? 'Ver error'}
                              </summary>
                              <pre className="mt-1 max-h-32 max-w-xs overflow-auto whitespace-pre-wrap rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2">
                                {it.respuesta_cruda_copilot}
                              </pre>
                            </details>
                          )}
                          {tieneError && !it.respuesta_cruda_copilot && it.copilot_error && (
                            <span className="text-xs text-[var(--color-danger)]">{it.copilot_error}</span>
                          )}
                          {!tieneError && <em className="text-xs text-[var(--color-text-muted)]">—</em>}
                        </td>
                        <td className="p-2">
                          {puedeEnviar && (
                            <button
                              type="button"
                              className={`rounded-md bg-[var(--color-info)] px-2 py-1 text-xs font-semibold text-white disabled:opacity-50 ${enviandoEsteItem ? 'button-loading' : ''}`}
                              disabled={copilotOcupado || enviarACopilot.isPending}
                              title={`Prompt versión ${it.prompt_version ?? '?'}`}
                              onClick={() => {
                                if (
                                  window.confirm(
                                    `¿Enviar el prompt preparado de "${it.codigo_ingresado}" (${it.modelo_resuelto}) a Copilot? ` +
                                      'Esto abre un chat nuevo y envía el mensaje de verdad.',
                                  )
                                ) {
                                  enviarACopilot.mutate(it.codigo_ingresado)
                                }
                              }}
                            >
                              {enviandoEsteItem ? 'Enviando…' : 'Enviar a Copilot'}
                            </button>
                          )}
                          {puedePreparar && (
                            <button
                              type="button"
                              className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs ${preparandoEsteItem ? 'button-loading' : ''}`}
                              disabled={prepararConVersion.isPending}
                              title={`Recalcula las fuentes y fija la plantilla ${versionAutorizada}. No envía nada a Copilot.`}
                              onClick={() => prepararConVersion.mutate(it.codigo_ingresado)}
                            >
                              {preparandoEsteItem
                                ? 'Preparando…'
                                : `Preparar con plantilla ${versionAutorizada}`}
                            </button>
                          )}
                          {puedeReprocesar && (
                            <button
                              type="button"
                              className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
                              onClick={() => setPanelReprocesar(it.codigo_ingresado)}
                            >
                              Reprocesar respuesta guardada
                            </button>
                          )}
                          {puedeEnviarAGrilla && (
                            <button
                              type="button"
                              className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs disabled:opacity-50 ${enviandoEsteAGrilla ? 'button-loading' : ''}`}
                              disabled={enviarAGrilla.isPending}
                              title="Precarga en /productos-grilla los campos que Copilot completó. No guarda nada."
                              onClick={() => enviarAGrilla.mutate([it])}
                            >
                              {enviandoEsteAGrilla ? 'Enviando…' : 'Enviar a grilla'}
                            </button>
                          )}
                          {it.copilot_envio_registrado && it.estado !== 'LISTO' && (
                            <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                              Ya tuvo un envío: no se reenvía automáticamente.
                            </p>
                          )}
                          {!puedeEnviar && !puedePreparar && !puedeReprocesar && !puedeEnviarAGrilla && (
                            <em className="text-xs text-[var(--color-text-muted)]">—</em>
                          )}
                        </td>
                      </tr>
                      {it.estado === 'ESPERANDO_AUDITORIA' && (
                        <AuditoriaForm batchId={estadoLote.batch_id} item={it} />
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
          {enviarACopilot.isError && <ErrorBanner error={enviarACopilot.error} />}
        </section>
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
