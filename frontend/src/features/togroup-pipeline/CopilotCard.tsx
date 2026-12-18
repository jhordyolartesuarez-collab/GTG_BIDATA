import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { advertenciaWorkers, TarjetaPlegable, useNombreIa } from './togroupPipelineShared'

export function CopilotCard() {
  const queryClient = useQueryClient()
  const confirm = useConfirm()
  const ia = useNombreIa()
  const estadoQuery = useQuery({
    queryKey: ['copilot-status'],
    queryFn: ({ signal }) => api.copilotEstado(signal),
    refetchInterval: 5000,
    refetchIntervalInBackground: true,
  })
  const invalidar = () => {
    queryClient.invalidateQueries({ queryKey: ['copilot-status'] })
    queryClient.invalidateQueries({ queryKey: ['copilot-status-workers'] })
  }
  const abrir = useMutation({ mutationFn: () => api.copilotAbrirPerfil(), onSuccess: invalidar })
  const cerrar = useMutation({ mutationFn: () => api.copilotCerrarPerfil(), onSuccess: invalidar })
  const estado = estadoQuery.data
  // Gemini va por API: sin navegador ni perfil que abrir.
  const porApi = estado?.cerebro === 'gemini'

  const [nWorkers, setNWorkers] = useState(1)
  const workersQuery = useQuery({
    queryKey: ['copilot-status-workers'],
    queryFn: ({ signal }) => api.copilotEstadoWorkers(signal),
    refetchInterval: 5000,
    refetchIntervalInBackground: true,
    enabled: Boolean(estado?.coordinador_corriendo),
  })
  const iniciarCoordinador = useMutation({
    mutationFn: () => api.copilotCoordinadorIniciar(nWorkers), onSuccess: invalidar,
  })
  const detenerCoordinador = useMutation({
    mutationFn: () => api.copilotCoordinadorDetener(), onSuccess: invalidar,
  })
  const vaciarCola = useMutation({ mutationFn: () => api.copilotVaciarCola(), onSuccess: invalidar })
  const abrirWorker = useMutation({
    mutationFn: (workerId: number) => api.copilotAbrirPerfil(workerId), onSuccess: invalidar,
  })
  const advertencia = advertenciaWorkers(nWorkers, porApi)
  // Ningún envío se puede "pausar" a mitad de camino (punto de no retorno,
  // ver copilot_bridge_service.py) -- lo único seguro es dejar de tomar
  // items nuevos (coordinator/stop) y esperar a que el que ya está en curso
  // termine solo antes de reiniciar el backend. Sin esto, reiniciar deja el
  // item en ERROR_REQUIERE_REVISION (recuperar_copilot_interrumpidos).
  const algunaEjecucionActiva = Boolean(
    estado?.ejecucion_activa || workersQuery.data?.workers.some((w) => w.ejecucion_activa),
  )

  return (
    <TarjetaPlegable
      titulo={ia}
      aviso={estadoQuery.isError ? '⚠️ No se pudo consultar su estado'
        : estado && (!estado.configurado ? '⚠️ Sin configurar'
          : estado.ejecucion_activa ? `🔄 Procesando ${estado.modelo_activo ?? ''}`
          : algunaEjecucionActiva ? '🔄 Envío en curso'
          : `✅ Sin envíos en curso · ${estado.cola_esperando_copilot} en cola${estado.ultimo_error ? ' · ⚠️ último envío con error' : ''}`)}
    >
      {estadoQuery.isLoading && <LoadingBlock label={`Consultando estado de ${ia}…`} />}
      {estadoQuery.isError && <ErrorBanner error={estadoQuery.error} />}
      {estado && (
        <p
          className={
            algunaEjecucionActiva
              ? 'rounded-md border border-[var(--color-warning)] bg-[var(--color-warning-bg)] px-2 py-1 text-xs text-[var(--color-warning)]'
              : 'rounded-md border border-[var(--color-success)] bg-[var(--color-success-bg)] px-2 py-1 text-xs text-[var(--color-success)]'
          }
        >
          {algunaEjecucionActiva
            ? '🔄 Hay un envío en curso -- esperá a que termine antes de reiniciar el backend (reiniciar ahora lo deja en revisión manual).'
            : '✅ Sin envíos en curso -- es seguro reiniciar el backend.'}
        </p>
      )}
      {estado && (
        <ul className="space-y-1 text-[var(--color-text-muted)]">
          <li>
            {estado.configurado ? '✅' : '⚠️'} {porApi ? 'Clave de API' : 'Perfil'}{' '}
            {estado.configurado ? 'configurada' : 'sin configurar en el .env del servidor'}
          </li>
          {!porApi && (
            <li>{estado.navegador_abierto ? '✅' : '⬜'} Navegador {estado.navegador_abierto ? 'abierto' : 'cerrado'}</li>
          )}
          {!porApi && estado.navegador_abierto && (
            <li>
              {estado.sesion_aparentemente_iniciada ? '✅' : '⚠️'} Sesión{' '}
              {estado.sesion_aparentemente_iniciada === null
                ? 'desconocida (hay una ejecución en curso)'
                : estado.sesion_aparentemente_iniciada ? 'iniciada' : 'no iniciada'}
            </li>
          )}
          <li>
            {estado.ejecucion_activa ? '🔄' : '⬜'}{' '}
            {estado.ejecucion_activa
              ? `Procesando ${estado.modelo_activo ?? ''}: ${estado.paso ?? estado.estado_item_activo}` +
                (estado.paso_segundos != null ? ` · desde hace ${estado.paso_segundos} s` : '')
              : 'Sin ejecución activa'}
          </li>
          {estado.ultimo_error && (
            <li className="text-[var(--color-danger)]">Último error: {estado.ultimo_error}</li>
          )}
          <li>
            {estado.coordinador_habilitado ? '🔄' : '⏸️'}{' '}
            Coordinador de cola {estado.coordinador_habilitado ? 'habilitado' : 'apagado (fase 2B.1)'}
            {estado.coordinador_habilitado && ` · ${estado.coordinador_corriendo ? 'corriendo' : 'detenido'}`}
          </li>
          <li>
            En cola: {estado.cola_lista_para_reanudar} auditoría(s) respondida(s) · {estado.cola_esperando_copilot} esperando {ia}
            {estado.cola_prompt_version_autorizada &&
              ` · solo plantilla ${estado.cola_prompt_version_autorizada}`}
          </li>
          <li>
            {estado.candado_interproceso_ocupado ? '🔒' : '🔓'}{' '}
            Candado interproceso {estado.candado_interproceso_ocupado
              ? `ocupado (${estado.candado_interproceso_proposito ?? 'motivo desconocido'})`
              : 'libre'}
          </li>
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {!porApi && (
          <button
            type="button"
            className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
            disabled={!estado?.configurado || estado?.navegador_abierto || abrir.isPending}
            onClick={() => abrir.mutate()}
          >
            {abrir.isPending ? 'Abriendo…' : 'Abrir perfil para iniciar sesión'}
          </button>
        )}
        {!porApi && estado?.navegador_abierto && (
          <button
            type="button"
            className="rounded-md border border-[var(--color-danger)] px-3 py-1.5 text-xs text-[var(--color-danger)] disabled:opacity-50"
            disabled={estado.ejecucion_activa || cerrar.isPending}
            onClick={() => cerrar.mutate()}
          >
            {cerrar.isPending ? 'Cerrando…' : 'Cerrar navegador'}
          </button>
        )}
        <button
          type="button"
          className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
          disabled={estadoQuery.isFetching}
          onClick={() => estadoQuery.refetch()}
        >
          {estadoQuery.isFetching ? 'Actualizando…' : 'Actualizar estado'}
        </button>
        {estadoQuery.dataUpdatedAt > 0 && (
          <span className="text-xs text-[var(--color-text-muted)]">
            Última actualización: {new Date(estadoQuery.dataUpdatedAt).toLocaleTimeString('es')}
          </span>
        )}
      </div>
      {abrir.isError && <ErrorBanner error={abrir.error} />}
      {cerrar.isError && <ErrorBanner error={cerrar.error} />}

      <div className="border-t border-[var(--color-border)] pt-2 space-y-2">
        <h3 className="font-medium text-xs uppercase tracking-wide text-[var(--color-text-muted)]">
          Workers (paralelización)
        </h3>
        <p className="text-xs text-[var(--color-text-muted)]">
          {porApi
            ? 'Con Gemini cada worker es un envío en paralelo con la MISMA clave: comparten el límite por minuto y por día.'
            : `Cada worker es un perfil de Chrome DISTINTO logueado con la MISMA cuenta de ${ia}.`}{' '}
          Nunca arranca solo, exige este paso explícito.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs" htmlFor="copilot-n-workers">Cantidad de workers</label>
          <select
            id="copilot-n-workers"
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1 text-xs"
            value={nWorkers}
            disabled={estado?.coordinador_corriendo}
            onChange={(e) => setNWorkers(Number(e.target.value))}
          >
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
          {!estado?.coordinador_corriendo ? (
            <button
              type="button"
              className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-50"
              disabled={iniciarCoordinador.isPending}
              onClick={async () => {
                const mensaje = `¿Iniciar el coordinador con ${nWorkers} worker(s)?` +
                  (advertencia ? `\n\n${advertencia}` : '')
                if (await confirm(mensaje, { tono: 'danger' })) iniciarCoordinador.mutate()
              }}
            >
              {iniciarCoordinador.isPending ? 'Iniciando…' : `Iniciar ${nWorkers} worker(s)`}
            </button>
          ) : (
            <button
              type="button"
              className="rounded-md border border-[var(--color-danger)] px-3 py-1.5 text-xs text-[var(--color-danger)] disabled:opacity-50"
              disabled={detenerCoordinador.isPending}
              onClick={() => detenerCoordinador.mutate()}
              title="Deja de tomar items nuevos de la cola -- el envío que ya está en curso sigue hasta terminar solo."
            >
              {detenerCoordinador.isPending ? 'Pausando…' : `Pausar cola (${estado.coordinador_n_workers} activo(s))`}
            </button>
          )}
          {Boolean(estado?.cola_esperando_copilot) && (
            <button
              type="button"
              className="rounded-md border border-[var(--color-danger)] px-3 py-1.5 text-xs text-[var(--color-danger)] disabled:opacity-50"
              disabled={vaciarCola.isPending}
              onClick={async () => {
                const mensaje = `¿Sacar de la cola los ${estado?.cola_esperando_copilot} modelo(s) que esperan ${ia}?

` +
                  'Siguen preparados y se pueden volver a encolar. No afecta al que ya se está enviando ni a las auditorías.'
                if (await confirm(mensaje, { tono: 'danger' })) vaciarCola.mutate()
              }}
            >
              {vaciarCola.isPending ? 'Vaciando…' : 'Vaciar cola'}
            </button>
          )}
        </div>
        {advertencia && !estado?.coordinador_corriendo && (
          <p className="text-xs text-[var(--color-warning)]">{advertencia}</p>
        )}
        {iniciarCoordinador.isError && <ErrorBanner error={iniciarCoordinador.error} />}
        {detenerCoordinador.isError && <ErrorBanner error={detenerCoordinador.error} />}
        {vaciarCola.isError && <ErrorBanner error={vaciarCola.error} />}
        {vaciarCola.isSuccess && (
          <p className="text-xs text-[var(--color-text-muted)]">Se sacaron {vaciarCola.data.desencolados} modelo(s) de la cola.</p>
        )}
        {estado?.coordinador_corriendo && workersQuery.data && (
          <ul className="grid gap-1 sm:grid-cols-2">
            {workersQuery.data.workers.map((w) => (
              <li key={w.worker_id} className="rounded-md border border-[var(--color-border)] p-1.5 text-xs">
                <span className="font-medium">Worker {w.worker_id}</span>
                {' -- '}
                {!porApi && (w.navegador_abierto ? '✅ perfil abierto · ' : '⬜ perfil cerrado · ')}
                {w.ejecucion_activa ? `🔄 ${w.modelo_activo ?? ''} ${w.paso ?? w.estado_item_activo ?? 'activo'}` : 'inactivo'}
                {!porApi && !w.navegador_abierto && (
                  <button
                    type="button"
                    className="ml-2 underline disabled:opacity-50"
                    disabled={abrirWorker.isPending}
                    onClick={() => abrirWorker.mutate(w.worker_id)}
                  >
                    abrir perfil
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </TarjetaPlegable>
  )
}
