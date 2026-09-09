import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as reconciliationApi from '../../api/reconciliation'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import type {
  Classification,
  FileEvidence,
  PendingOperationCard,
  ReconciliationDiagnosis,
  ResolutionAction,
} from '../../types/api'

// Cada estado lleva ÍCONO + TEXTO, nunca solo color (sección 25/26 del
// encargo): un daltónico y una pantalla al sol deben distinguirlos igual.
const CLASIFICACION: Record<Classification, { icono: string; titulo: string; tono: string }> = {
  APPLIED_AND_VERIFIED: {
    icono: '✅',
    titulo: 'Los cambios están aplicados y verificados',
    tono: 'border-[var(--color-success)] bg-[var(--color-success-bg)] text-[var(--color-success)]',
  },
  NOT_APPLIED_SOURCE_INTACT: {
    icono: '↩️',
    titulo: 'Los cambios no fueron aplicados',
    tono: 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]',
  },
  ROLLBACK_VERIFIED: {
    icono: '🔄',
    titulo: 'La restauración fue verificada',
    tono: 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]',
  },
  APPLIED_WITH_POST_ERROR: {
    icono: '⚠️',
    titulo: 'Los cambios se aplicaron, pero el cierre falló',
    tono: 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]',
  },
  INDETERMINATE: {
    icono: '❓',
    titulo: 'No hay evidencia suficiente para resolver',
    tono: 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
  },
}

const ACCION_ETIQUETA: Record<ResolutionAction, string> = {
  CERRAR_COMO_NO_APLICADA: 'Cerrar como NO aplicada',
  CONCILIAR_COMO_APLICADA: 'Conciliar como APLICADA',
  CONFIRMAR_ROLLBACK: 'Confirmar restauración',
  MANTENER_BLOQUEADA: 'Mantener bloqueada',
}

const PASOS = ['Operación', 'Archivos', 'Comparación', 'Conclusión', 'Conciliación'] as const

function Si({ valor }: { valor: boolean | null | undefined }) {
  if (valor === null || valor === undefined) return <span title="No se pudo comprobar">➖ No verificable</span>
  return <span>{valor ? '✔️ Sí' : '✖️ No'}</span>
}

function Fecha({ valor }: { valor: string | null | undefined }) {
  if (!valor) return <>—</>
  const d = new Date(valor)
  return <>{Number.isNaN(d.getTime()) ? valor : d.toLocaleString('es-PE')}</>
}

function Tarjeta({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`card-surface ${className}`}>
      {children}
    </div>
  )
}

function Dato({ etiqueta, children }: { etiqueta: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-[var(--color-text-muted)]">{etiqueta}</dt>
      <dd className="break-words text-sm font-medium">{children}</dd>
    </div>
  )
}

function ArchivoFila({ etiqueta, archivo }: { etiqueta: string; archivo: FileEvidence | null }) {
  if (!archivo) {
    return (
      <div className="border-t border-[var(--color-border)] py-2 text-sm">
        <p className="font-medium">{etiqueta}</p>
        <p className="text-[var(--color-text-muted)]">➖ No se registró para esta operación.</p>
      </div>
    )
  }
  return (
    <div className="border-t border-[var(--color-border)] py-2 text-sm">
      <p className="font-medium">
        {archivo.disponible ? '✔️' : '✖️'} {etiqueta}
      </p>
      <p className="text-[var(--color-text-muted)]">
        {archivo.disponible ? 'Disponible' : 'No disponible'}
        {archivo.paquete_valido === true && ' · libro válido'}
        {archivo.paquete_valido === false && ' · PAQUETE INVÁLIDO'}
        {archivo.fecha_modificacion && (
          <>
            {' · '}
            <Fecha valor={archivo.fecha_modificacion} />
          </>
        )}
      </p>
      {archivo.nota && <p className="text-xs text-[var(--color-text-muted)]">{archivo.nota}</p>}
    </div>
  )
}

// --------------------------------------------------------------------------
// Centro: listado de operaciones pendientes
// --------------------------------------------------------------------------

function TarjetaPendiente({ card }: { card: PendingOperationCard }) {
  return (
    <Tarjeta className={card.es_bloqueante ? 'border-2 border-[var(--color-danger)]' : ''}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-mono text-sm font-semibold">{card.operation_id_corto}…</p>
          <p className="text-xs text-[var(--color-text-muted)]">
            <Fecha valor={card.fecha} /> · {card.usuario ?? '—'} · {card.modo ?? '—'}
          </p>
        </div>
        {card.es_bloqueante && (
          <span className="rounded-full bg-[var(--color-danger-bg)] px-2 py-0.5 text-xs font-medium text-[var(--color-danger)]">
            🔒 Bloquea los guardados
          </span>
        )}
        {card.ya_conciliada && (
          <span className="rounded-full bg-[var(--color-success-bg)] px-2 py-0.5 text-xs font-medium text-[var(--color-success)]">
            ✅ Conciliada
          </span>
        )}
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Dato etiqueta="Archivo">{card.archivo_alias}</Dato>
        <Dato etiqueta="Última transición">{card.ultima_transicion ?? '—'}</Dato>
        <Dato etiqueta="Celdas previstas">{card.celdas_previstas}</Dato>
        <Dato etiqueta="Reemplazo registrado">{card.reemplazo_registrado}</Dato>
        <Dato etiqueta="Rollback registrado">{card.rollback_registrado}</Dato>
        <Dato etiqueta="Respaldo / Temporal">
          {card.respaldo_disponible ? '✔️' : '✖️'} / {card.temporal_disponible ? '✔️' : '✖️'}
        </Dato>
      </dl>

      {!card.ya_conciliada && (
        <Link
          to={`/administracion/conciliacion/${encodeURIComponent(card.operation_id)}`}
          className="mt-3 inline-flex min-h-[44px] items-center rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white"
        >
          Revisar y resolver operación
        </Link>
      )}
    </Tarjeta>
  )
}

export function ReconciliationCenterPage() {
  const query = useQuery({
    queryKey: ['reconciliation', 'pending'],
    queryFn: ({ signal }) => reconciliationApi.pendientes(signal),
  })

  if (query.isLoading) return <LoadingBlock label="Cargando operaciones pendientes…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  if (!query.data) return null

  const { pendientes, conciliadas_recientes, bloqueo_activo, archivo_alias } = query.data
  const sinConciliar = pendientes.filter((p) => !p.ya_conciliada)

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-semibold">Centro de conciliación</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Operaciones de guardado que quedaron sin confirmar sobre <strong>{archivo_alias}</strong>.
        </p>
      </header>

      {bloqueo_activo ? (
        <div
          role="status"
          className="rounded-md border border-[var(--color-danger)] bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]"
        >
          🔒 Hay una operación pendiente de revisión. Los nuevos guardados están temporalmente
          bloqueados hasta resolverla. La lectura, la búsqueda y el historial siguen disponibles.
        </div>
      ) : (
        <div
          role="status"
          className="rounded-md border border-[var(--color-success)] bg-[var(--color-success-bg)] p-3 text-sm text-[var(--color-success)]"
        >
          ✅ No hay ningún bloqueo activo: los guardados están habilitados.
        </div>
      )}

      <section aria-labelledby="pendientes-titulo" className="space-y-3">
        <h2 id="pendientes-titulo" className="font-semibold">
          Pendientes ({sinConciliar.length})
        </h2>
        {sinConciliar.length === 0 ? (
          <Tarjeta>
            <p className="text-sm text-[var(--color-text-muted)]">
              No hay operaciones pendientes de conciliación.
            </p>
          </Tarjeta>
        ) : (
          sinConciliar.map((c) => <TarjetaPendiente key={c.operation_id} card={c} />)
        )}
      </section>

      {conciliadas_recientes.length > 0 && (
        <section aria-labelledby="recientes-titulo" className="space-y-3">
          <h2 id="recientes-titulo" className="font-semibold">
            Conciliadas recientemente
          </h2>
          {conciliadas_recientes.map((c) => (
            <TarjetaPendiente key={`r-${c.operation_id}`} card={c} />
          ))}
        </section>
      )}
    </div>
  )
}

// --------------------------------------------------------------------------
// Asistente de cinco pasos
// --------------------------------------------------------------------------

function PasoOperacion({ d }: { d: ReconciliationDiagnosis }) {
  const eventoBloqueo = d.transiciones[d.transiciones.length - 1]
  return (
    <Tarjeta>
      <h2 className="font-semibold">1. Operación</h2>
      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Dato etiqueta="Identificador">{d.operation_id_corto}…</Dato>
        <Dato etiqueta="Fecha">
          <Fecha valor={d.inicio} />
        </Dato>
        <Dato etiqueta="Usuario">{d.usuario ?? '—'}</Dato>
        <Dato etiqueta="Modo">{d.modo ?? '—'}</Dato>
        <Dato etiqueta="Estado registrado">{d.estado_actual}</Dato>
        <Dato etiqueta="Referencia de soporte">{d.referencia_soporte}</Dato>
      </dl>
      <p className="mt-3 text-sm">
        <span className="text-[var(--color-text-muted)]">Evento que provocó el bloqueo: </span>
        <strong>{eventoBloqueo?.estado ?? '—'}</strong>{' '}
        {eventoBloqueo && (
          <span className="text-[var(--color-text-muted)]">
            (<Fecha valor={eventoBloqueo.timestamp} />)
          </span>
        )}
      </p>
    </Tarjeta>
  )
}

function PasoArchivos({ d }: { d: ReconciliationDiagnosis }) {
  return (
    <Tarjeta>
      <h2 className="font-semibold">2. Archivos</h2>
      <dl className="mt-3 grid grid-cols-2 gap-3">
        <Dato etiqueta="Fuente accesible">
          <Si valor={d.evidencia.source_accessible} />
        </Dato>
        <Dato etiqueta="Fuente abierta o bloqueada">
          <Si valor={d.evidencia.source_locked} />
        </Dato>
        <Dato etiqueta="Integridad del paquete">
          <Si valor={d.evidencia.package_valid} />
        </Dato>
        <Dato etiqueta="Respaldo válido">
          <Si valor={d.evidencia.backup_valid} />
        </Dato>
        <Dato etiqueta="Temporal válido">
          <Si valor={d.evidencia.temp_valid} />
        </Dato>
        <Dato etiqueta="Ordenamiento (ZK)">{d.zk?.nota ?? '—'}</Dato>
      </dl>
      <div className="mt-3">
        <ArchivoFila etiqueta="Archivo productivo" archivo={d.fuente} />
        <ArchivoFila etiqueta="Respaldo previo" archivo={d.respaldo} />
        <ArchivoFila etiqueta="Archivo temporal (resultado esperado)" archivo={d.temporal} />
        <ArchivoFila etiqueta="Evidencia posterior al fallo" archivo={d.evidencia_preservada} />
      </div>
    </Tarjeta>
  )
}

function PasoComparacion({ d }: { d: ReconciliationDiagnosis }) {
  return (
    <Tarjeta>
      <h2 className="font-semibold">3. Comparación</h2>
      <dl className="mt-3 grid grid-cols-2 gap-3">
        <Dato etiqueta="Coincide con el estado previo">
          <Si valor={d.evidencia.source_matches_before} />
        </Dato>
        <Dato etiqueta="Coincide con el resultado esperado">
          <Si valor={d.evidencia.source_matches_expected_after} />
        </Dato>
        <Dato etiqueta="Coincide con el respaldo">
          <Si valor={d.evidencia.source_matches_backup} />
        </Dato>
        <Dato etiqueta="Cambios inesperados">
          <Si valor={d.evidencia.unexpected_cells_found} />
        </Dato>
      </dl>

      <p className="mt-4 text-sm font-medium">
        Celdas previstas: {d.celdas_esperadas} · aplicadas: {d.celdas_aplicadas} · sin aplicar:{' '}
        {d.celdas_no_aplicadas} · divergentes: {d.celdas_divergentes}
      </p>

      {/* En móvil una tarjeta por celda; nunca una tabla ancha (sección 25). */}
      <ul className="mt-2 space-y-2">
        {d.celdas.map((c, i) => (
          <li key={i} className="rounded-md border border-[var(--color-border)] p-3 text-sm">
            <p className="font-medium">
              {c.resultado === 'APLICADA' && '✅ Aplicada'}
              {c.resultado === 'NO_APLICADA' && '↩️ Sin aplicar'}
              {c.resultado === 'DIVERGENTE' && '⚠️ Divergente'}
              {c.resultado === 'NO_VERIFICABLE' && '➖ No verificable'}
              <span className="ml-2 text-[var(--color-text-muted)]">
                {c.modelo ?? '—'} / {c.sku ?? '—'} · {c.encabezado ?? c.columna}
              </span>
            </p>
            <dl className="mt-1 space-y-0.5 text-xs">
              <div>
                <dt className="inline text-[var(--color-text-muted)]">Antes: </dt>
                <dd className="inline">{c.valor_anterior || '(vacío)'}</dd>
              </div>
              <div>
                <dt className="inline text-[var(--color-text-muted)]">Esperado: </dt>
                <dd className="inline">{c.valor_esperado || '(vacío)'}</dd>
              </div>
              <div>
                <dt className="inline text-[var(--color-text-muted)]">En el archivo hoy: </dt>
                <dd className="inline font-medium">{c.valor_encontrado || '(vacío)'}</dd>
              </div>
            </dl>
          </li>
        ))}
      </ul>

      <details className="mt-4">
        <summary className="min-h-[44px] cursor-pointer py-2 text-sm text-[var(--color-text-muted)]">
          Ver información técnica
        </summary>
        <dl className="mt-2 space-y-1 font-mono text-xs">
          <div>Archivo hoy: {d.fuente.hash_corto ?? '—'}…</div>
          <div>Respaldo (estado previo): {d.respaldo?.hash_corto ?? '—'}…</div>
          <div>Resultado esperado: {d.temporal?.hash_corto ?? '—'}…</div>
          <div>Evidencia tras el fallo: {d.evidencia_preservada?.hash_corto ?? '—'}…</div>
          <div>Ordenamiento: {d.zk?.hash_corto ?? '—'}…</div>
        </dl>
      </details>
    </Tarjeta>
  )
}

function PasoConclusion({ d }: { d: ReconciliationDiagnosis }) {
  const meta = CLASIFICACION[d.clasificacion]
  return (
    <div className="space-y-3">
      <div className={`rounded-lg border-2 p-4 ${meta.tono}`}>
        <p className="text-lg font-semibold">
          <span aria-hidden="true">{meta.icono}</span> {meta.titulo}
        </p>
        <p className="mt-2 text-sm">{d.explicacion}</p>
        <p className="mt-2 text-xs">
          Nivel de evidencia: <strong>{d.confidence_level}</strong> · Evidencia completa:{' '}
          {d.evidencia.evidence_complete ? 'sí' : 'no'}
        </p>
      </div>

      <Tarjeta>
        <h2 className="font-semibold">Evidencia</h2>
        <ul className="mt-2 space-y-1 text-sm">
          {d.evidence_summary.map((l, i) => (
            <li key={i}>• {l}</li>
          ))}
        </ul>
      </Tarjeta>

      {d.riesgos.length > 0 && (
        <div className="rounded-md border border-[var(--color-warning)] bg-[var(--color-warning-bg)] p-3 text-sm text-[var(--color-warning)]">
          <p className="font-semibold">⚠️ Ten en cuenta</p>
          <ul className="mt-1 space-y-1">
            {d.riesgos.map((r, i) => (
              <li key={i}>• {r}</li>
            ))}
          </ul>
        </div>
      )}

      <Tarjeta>
        <h2 className="font-semibold">Acción recomendada</h2>
        <p className="mt-1 text-sm">{ACCION_ETIQUETA[d.recommended_action]}</p>
        {d.blocking_reasons.length > 0 && (
          <ul className="mt-2 space-y-1 text-sm text-[var(--color-danger)]">
            {d.blocking_reasons.map((b, i) => (
              <li key={i}>🚫 {b}</li>
            ))}
          </ul>
        )}
      </Tarjeta>
    </div>
  )
}

function PasoConciliacion({
  d,
  onResuelto,
}: {
  d: ReconciliationDiagnosis
  onResuelto: () => void
}) {
  const [password, setPassword] = useState('')
  const [token, setToken] = useState<string | null>(null)
  const [confirmacion, setConfirmacion] = useState('')
  const [motivo, setMotivo] = useState('')
  const motivoRef = useRef<HTMLTextAreaElement>(null)

  const reauth = useMutation({
    mutationFn: () => reconciliationApi.reautenticar(d.operation_id, password),
    onSuccess: (r) => {
      setToken(r.token)
      setPassword('')
      motivoRef.current?.focus()
    },
  })

  const resolver = useMutation({
    mutationFn: () =>
      reconciliationApi.resolver(d.operation_id, {
        token: token ?? '',
        confirmacion,
        motivo,
        accion: d.recommended_action,
        clasificacion_vista: d.clasificacion,
      }),
    onSuccess: onResuelto,
  })

  const bloqueada =
    d.recommended_action === 'MANTENER_BLOQUEADA' || d.blocking_reasons.length > 0 || d.ya_conciliada

  if (bloqueada) {
    return (
      <div className="rounded-lg border-2 border-[var(--color-danger)] bg-[var(--color-danger-bg)] p-4 text-[var(--color-danger)]">
        <p className="font-semibold">
          <span aria-hidden="true">🚫</span> Esta operación no puede resolverse desde aquí
        </p>
        <p className="mt-2 text-sm">
          {d.ya_conciliada
            ? 'Esta operación ya fue conciliada anteriormente.'
            : 'No existe evidencia suficiente para resolver esta operación con seguridad. Permanece bloqueada hasta una revisión técnica.'}
        </p>
        {d.blocking_reasons.length > 0 && (
          <ul className="mt-2 space-y-1 text-sm">
            {d.blocking_reasons.map((b, i) => (
              <li key={i}>• {b}</li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs">
          Referencia para soporte: <strong>{d.referencia_soporte}</strong>
        </p>
      </div>
    )
  }

  const listo = token !== null && confirmacion.trim().toUpperCase() === 'CONCILIAR' && motivo.trim().length >= 10

  return (
    <Tarjeta className="border-2 border-[var(--color-danger)]">
      <h2 className="font-semibold">5. Conciliación</h2>
      <p className="mt-1 text-sm text-[var(--color-text-muted)]">
        Vas a registrar: <strong>{ACCION_ETIQUETA[d.recommended_action]}</strong> para la operación{' '}
        <strong>{d.operation_id_corto}…</strong>. Esto <strong>no modifica ningún archivo Excel</strong>: solo
        cierra la operación, libera el bloqueo e invalida la auditoría anterior.
      </p>

      {!token ? (
        <form
          className="mt-4 space-y-2"
          onSubmit={(e) => {
            e.preventDefault()
            reauth.mutate()
          }}
        >
          <label htmlFor="reauth-password" className="block text-sm font-medium">
            Confirma tu contraseña actual
          </label>
          <input
            id="reauth-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-describedby={reauth.isError ? 'reauth-error' : undefined}
            className="min-h-[44px] w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm"
          />
          {reauth.isError && (
            <p id="reauth-error" role="alert" className="text-sm text-[var(--color-danger)]">
              La contraseña no es correcta.
            </p>
          )}
          <button
            type="submit"
            disabled={!password || reauth.isPending}
            className="min-h-[44px] w-full rounded-md bg-[var(--color-info)] px-4 py-2 font-medium text-white disabled:opacity-40"
          >
            {reauth.isPending ? 'Verificando…' : 'Continuar'}
          </button>
        </form>
      ) : (
        <div className="mt-4 space-y-3">
          <p role="status" className="text-sm text-[var(--color-success)]">
            ✔️ Identidad confirmada. Tienes unos minutos para completar la conciliación.
          </p>

          <div>
            <label htmlFor="motivo" className="block text-sm font-medium">
              Motivo (obligatorio, mínimo 10 caracteres)
            </label>
            <textarea
              id="motivo"
              ref={motivoRef}
              rows={3}
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
              className="mt-1 min-h-[88px] w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label htmlFor="confirmar-conciliar" className="block text-sm font-medium">
              Escribe <strong>CONCILIAR</strong> para habilitar el botón
            </label>
            <input
              id="confirmar-conciliar"
              type="text"
              autoComplete="off"
              value={confirmacion}
              onChange={(e) => setConfirmacion(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm"
            />
          </div>

          {resolver.isError && <ErrorBanner error={resolver.error} />}

          <button
            type="button"
            onClick={() => resolver.mutate()}
            disabled={!listo || resolver.isPending}
            className="min-h-[48px] w-full rounded-md bg-[var(--color-danger)] px-4 py-3 font-medium text-white disabled:opacity-40"
          >
            {resolver.isPending ? 'Registrando…' : ACCION_ETIQUETA[d.recommended_action]}
          </button>
        </div>
      )}
    </Tarjeta>
  )
}

export function ReconciliationWizardPage() {
  const { operationId } = useParams<{ operationId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [paso, setPaso] = useState(0)
  const [resuelto, setResuelto] = useState(false)
  const encabezadoRef = useRef<HTMLHeadingElement>(null)

  const query = useQuery({
    queryKey: ['reconciliation', 'diagnosis', operationId],
    queryFn: ({ signal }) => reconciliationApi.diagnosticar(operationId ?? '', signal),
    // El diagnóstico lee el libro real por la red: no se reintenta solo ni se
    // refresca al volver a la pestaña.
    refetchOnWindowFocus: false,
    retry: false,
  })

  // Devuelve el foco al encabezado al cambiar de paso: sin esto, en teclado y
  // lector de pantalla el foco se queda en el botón "Siguiente" mientras el
  // contenido cambia por completo debajo.
  useEffect(() => {
    encabezadoRef.current?.focus()
  }, [paso])

  const d = query.data
  const meta = useMemo(() => (d ? CLASIFICACION[d.clasificacion] : null), [d])

  if (query.isLoading) {
    return (
      <div role="status" aria-live="polite">
        <LoadingBlock label="Analizando la operación y comparando el archivo real. Puede tardar unos segundos…" />
      </div>
    )
  }
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  if (!d || !meta) return null

  if (resuelto) {
    return (
      <div className="space-y-4">
        <div
          role="status"
          className="rounded-lg border-2 border-[var(--color-success)] bg-[var(--color-success-bg)] p-4 text-[var(--color-success)]"
        >
          <p className="text-lg font-semibold">✅ Operación resuelta</p>
          <p className="mt-2 text-sm">
            El bloqueo quedó liberado. La auditoría anterior ya no puede reutilizarse: para guardar
            de nuevo debes generar una auditoría nueva sobre el contenido actual del archivo.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate('/administracion/conciliacion')}
          className="min-h-[48px] w-full rounded-md bg-[var(--color-info)] px-4 py-3 font-medium text-white sm:w-auto"
        >
          Volver al Centro de conciliación
        </button>
      </div>
    )
  }

  return (
    // pb-24 deja sitio a la barra fija de acciones del móvil.
    <div className="space-y-4 pb-24">
      <Link to="/administracion/conciliacion" className="text-sm text-[var(--color-info)] underline">
        ← Volver al Centro de conciliación
      </Link>

      <h1 ref={encabezadoRef} tabIndex={-1} className="text-xl font-semibold outline-none">
        Paso {paso + 1} de 5 · {PASOS[paso]}
      </h1>

      {/* Resumen SIEMPRE visible: el administrador debe poder decidir sin
          recorrer los cinco pasos si ya sabe lo que busca. */}
      <div className={`rounded-md border p-3 text-sm ${meta.tono}`}>
        <span aria-hidden="true">{meta.icono}</span> {meta.titulo} · evidencia {d.confidence_level}
      </div>

      <ol className="flex flex-wrap gap-1" aria-label="Progreso del asistente">
        {PASOS.map((p, i) => (
          <li key={p}>
            <button
              type="button"
              onClick={() => setPaso(i)}
              aria-current={i === paso ? 'step' : undefined}
              className={`min-h-[40px] rounded-md px-3 py-1.5 text-xs font-medium ${
                i === paso
                  ? 'bg-[var(--color-info)] text-white'
                  : 'border border-[var(--color-border)] text-[var(--color-text-muted)]'
              }`}
            >
              {i + 1}. {p}
            </button>
          </li>
        ))}
      </ol>

      {paso === 0 && <PasoOperacion d={d} />}
      {paso === 1 && <PasoArchivos d={d} />}
      {paso === 2 && <PasoComparacion d={d} />}
      {paso === 3 && <PasoConclusion d={d} />}
      {paso === 4 && (
        <PasoConciliacion
          d={d}
          onResuelto={() => {
            setResuelto(true)
            void queryClient.invalidateQueries({ queryKey: ['reconciliation'] })
            void queryClient.invalidateQueries({ queryKey: ['history'] })
            void queryClient.invalidateQueries({ queryKey: ['status'] })
          }}
        />
      )}

      <div className="fixed inset-x-0 bottom-0 z-10 flex gap-2 border-t border-[var(--color-border)] bg-[var(--color-surface)] p-3">
        <button
          type="button"
          onClick={() => setPaso((p) => Math.max(0, p - 1))}
          disabled={paso === 0}
          className="min-h-[48px] flex-1 rounded-md border border-[var(--color-border)] px-4 py-3 text-sm font-medium disabled:opacity-40"
        >
          Anterior
        </button>
        <button
          type="button"
          onClick={() => setPaso((p) => Math.min(PASOS.length - 1, p + 1))}
          disabled={paso === PASOS.length - 1}
          className="min-h-[48px] flex-1 rounded-md bg-[var(--color-info)] px-4 py-3 text-sm font-medium text-white disabled:opacity-40"
        >
          Siguiente
        </button>
      </div>
    </div>
  )
}
