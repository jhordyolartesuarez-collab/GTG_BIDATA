import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/globalMigration'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import type {
  GlobalMigrationFilter,
  GlobalMigrationRow,
  GlobalMigrationStatus,
} from '../../types/api'

// Cada estado lleva ÍCONO + TEXTO, nunca solo color: un daltónico y una
// pantalla al sol deben poder distinguirlos igual (misma regla que el Centro
// de conciliación).
const ESTADO: Record<string, { icono: string; titulo: string; tono: string }> = {
  AUDIT_STARTED: { icono: '⏳', titulo: 'Auditoría en curso', tono: 'info' },
  AUDIT_COMPLETED: { icono: '📋', titulo: 'Auditoría completada', tono: 'info' },
  PLAN_CREATED: { icono: '📋', titulo: 'Plan listo, sin bloqueantes', tono: 'info' },
  BLOCKED: { icono: '⛔', titulo: 'Bloqueada por datos', tono: 'danger' },
  TEMP_CREATED: { icono: '📄', titulo: 'Copia generada', tono: 'info' },
  VALUES_WRITTEN: { icono: '✍️', titulo: 'Valores escritos', tono: 'info' },
  TEMP_VERIFIED: { icono: '🔎', titulo: 'Copia verificada', tono: 'success' },
  READY_FOR_MANUAL_VALIDATION: {
    icono: '✅',
    titulo: 'Copia lista para validación manual',
    tono: 'success',
  },
  SOURCE_CHANGED: { icono: '🔄', titulo: 'El archivo de origen cambió', tono: 'warning' },
  ZK_CHANGED: { icono: '🔄', titulo: 'ZK cambió', tono: 'warning' },
  RECONCILIATION_REQUIRED: { icono: '🛟', titulo: 'Requiere conciliación', tono: 'danger' },
  FAILED: { icono: '❌', titulo: 'La operación falló', tono: 'danger' },
}

const TONOS: Record<string, string> = {
  success: 'border-[var(--color-success)] bg-[var(--color-success-bg)] text-[var(--color-success)]',
  info: 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]',
  warning: 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]',
  danger: 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
}

const FILTROS: { valor: GlobalMigrationFilter; etiqueta: string }[] = [
  { valor: 'todos', etiqueta: 'Todos' },
  { valor: 'cambiaran', etiqueta: 'Cambiarán' },
  { valor: 'coinciden', etiqueta: 'Coinciden' },
  { valor: 'ya_migrados', etiqueta: 'Ya migrados' },
  { valor: 'bloqueados', etiqueta: 'Bloqueados' },
  { valor: 'no_encontrados_zk', etiqueta: 'No están en ZK' },
  { valor: 'errores_campo_valor', etiqueta: 'Errores Campo/Valor' },
  { valor: 'advertencias', etiqueta: 'Con advertencias' },
]

const NATURALEZA: Record<string, string> = {
  SIN_DIFERENCIA: 'sin diferencia',
  MEJORA_REDACCION: 'misma sustancia, redacción normalizada',
  MEJORA_REGLA_MAS_ESTRICTA: 'la regla mejorada detecta un pendiente que la fórmula no veía',
  MEJORA_REGLA_MAS_LAXA: 'la regla mejorada ya no considera esto un pendiente',
  DATO_DESACTUALIZADO_VS_FUENTE: 'el valor guardado quedó atrás respecto de la fuente',
  CONSECUENCIA_DEL_NUEVO_AVANCE: 'cambia porque cambió el AVANCE',
  INDETERMINADA: 'no se pudo determinar',
}

const CLASE_FILA: Record<string, string> = {
  ALREADY_MIGRATED: '✔️ Ya migrada',
  WARNING_ONLY: '⚠️ Ya migrada, con advertencias',
  WILL_CHANGE: '✏️ Cambiará',
  BLOCKED_BY_ZK: '⛔ Bloqueada por ZK',
  BLOCKED_BY_DATA_ERROR: '⛔ Bloqueada por datos',
  INDETERMINATE: '❓ Indeterminada',
}

function Tarjeta({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return (
    <div
      className={`card-surface ${className}`}
    >
      {children}
    </div>
  )
}

function Contador({ etiqueta, valor, detalle }: { etiqueta: string; valor: React.ReactNode; detalle?: string }) {
  return (
    <Tarjeta className="min-w-0">
      <p className="text-xs text-[var(--color-text-muted)]">{etiqueta}</p>
      <p className="text-2xl font-semibold tabular-nums">{valor}</p>
      {detalle && <p className="mt-1 text-xs text-[var(--color-text-muted)]">{detalle}</p>}
    </Tarjeta>
  )
}

function Fecha({ valor }: { valor: string | null | undefined }) {
  if (!valor) return <>—</>
  const d = new Date(valor)
  return <>{Number.isNaN(d.getTime()) ? valor : d.toLocaleString('es-PE')}</>
}

/** Un valor de celda para mostrar. El vacío es un resultado legítimo y
 * frecuente de AVANCE, así que se dice explícitamente en vez de dejar el hueco
 * en blanco (que se lee como "no se calculó"). */
function Valor({ texto }: { texto: string | null }) {
  const limpio = (texto ?? '').trim()
  if (!limpio) return <em className="text-[var(--color-text-muted)]">(vacío — sin pendientes)</em>
  return <span className="break-words">{limpio}</span>
}

function BannerEstado({ estado }: { estado: GlobalMigrationStatus }) {
  const info = ESTADO[estado.estado] ?? { icono: 'ℹ️', titulo: estado.estado, tono: 'info' }
  return (
    <div className={`rounded-lg border-2 p-4 ${TONOS[info.tono]}`} role="status">
      <p className="text-lg font-semibold">
        {info.icono} {info.titulo}
      </p>
      <p className="mt-1 text-sm text-[var(--color-text)]">
        {estado.produccion_modificada
          ? '⚠️ Esta operación registró un reemplazo en producción.'
          : '🔒 Producción no ha sido modificada.'}
      </p>
      {estado.listo_para_validacion_manual && estado.archivo_candidato && (
        <p className="mt-1 text-sm text-[var(--color-text)]">
          📄 Copia lista para validación manual: <strong>{estado.archivo_candidato}</strong>
        </p>
      )}
    </div>
  )
}

function Resumen({ estado }: { estado: GlobalMigrationStatus }) {
  const r = estado.resumen
  const inv = r.inventario_formulas_antes ?? {}
  return (
    <section aria-label="Resumen de la auditoría" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      <Contador etiqueta="Productos auditados" valor={r.total_productos ?? '—'} detalle={r.rango_migrado} />
      <Contador etiqueta="Cambiarán" valor={r.filas_que_cambiaran ?? '—'} />
      <Contador etiqueta="Ya coinciden" valor={r.filas_ya_migradas ?? '—'} />
      <Contador
        etiqueta="Bloqueadas"
        valor={r.filas_bloqueadas ?? '—'}
        detalle={r.filas_bloqueadas ? 'Revisa el filtro «Bloqueados»' : 'Ninguna'}
      />
      <Contador
        etiqueta="Fórmulas a eliminar"
        valor={inv.formulas_totales ?? '—'}
        detalle={Object.entries(inv.formulas_por_columna ?? {})
          .map(([c, n]) => `${c}: ${n}`)
          .join(' · ')}
      />
      <Contador etiqueta="Grupos compartidos" valor={inv.grupos_compartidos ?? '—'} />
      <Contador etiqueta="No están en ZK" valor={r.modelos_no_encontrados_en_zk ?? '—'} />
      <Contador etiqueta="Ambiguos en ZK" valor={r.modelos_ambiguos_en_zk ?? '—'} />
    </section>
  )
}

function Diferencias({ estado }: { estado: GlobalMigrationStatus }) {
  const naturaleza = estado.resumen.naturaleza_diferencias ?? {}
  const columnas = estado.resumen.columnas ?? {}
  const filas = Object.entries(naturaleza).flatMap(([logico, mapa]) =>
    Object.entries(mapa).map(([clave, cantidad]) => ({
      columna: columnas[logico] ?? logico.toUpperCase(),
      clave,
      cantidad,
    })),
  )
  if (!filas.length) return null
  return (
    <Tarjeta>
      <h3 className="text-sm font-semibold">Por qué cambia cada celda</h3>
      <p className="mt-1 text-xs text-[var(--color-text-muted)]">
        Una diferencia no es un error: la mayoría son la regla mejorada que ya aplica GTG.BIDATA.
      </p>
      <ul className="mt-3 space-y-2">
        {filas.map((f) => (
          <li key={`${f.columna}-${f.clave}`} className="flex flex-wrap items-baseline gap-2 text-sm">
            <span className="rounded bg-[var(--color-neutral-bg)] px-2 py-0.5 font-mono text-xs">
              {f.columna}
            </span>
            <span className="font-semibold tabular-nums">{f.cantidad}</span>
            <span className="text-[var(--color-text-muted)]">{NATURALEZA[f.clave] ?? f.clave}</span>
          </li>
        ))}
      </ul>
    </Tarjeta>
  )
}

function Verificacion({ estado }: { estado: GlobalMigrationStatus }) {
  const v = estado.verificacion
  if (v.passed === null || v.passed === undefined) return null
  const celdas = v.comparacion_celdas ?? {}
  const comp = v.comparacion_componentes ?? {}
  return (
    <Tarjeta className={v.passed ? '' : 'border-2 border-[var(--color-danger)]'}>
      <h3 className="text-sm font-semibold">
        {v.passed ? '✅ Verificación automática superada' : '❌ La verificación automática falló'}
      </h3>
      <dl className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Celdas cambiadas en el rango</dt>
          <dd className="text-sm font-medium tabular-nums">
            {celdas.celdas_distintas_en_rango_migrado ?? '—'} en {celdas.filas_afectadas ?? '—'} filas
          </dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Celdas cambiadas FUERA del rango</dt>
          <dd className="text-sm font-medium tabular-nums">
            {celdas.total_celdas_distintas_fuera_del_rango === 0
              ? '0 — ninguna'
              : celdas.total_celdas_distintas_fuera_del_rango ?? '—'}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Componentes idénticos</dt>
          <dd className="text-sm font-medium tabular-nums">{comp.identicas ?? '—'}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Componentes modificados</dt>
          <dd className="break-words text-sm font-medium">
            {(comp.modificadas ?? []).join(', ') || '—'}
          </dd>
        </div>
      </dl>
      {v.fallos.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-[var(--color-danger)]">
          {v.fallos.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      {v.advertencias.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-[var(--color-warning)]">
          {v.advertencias.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}
    </Tarjeta>
  )
}

/** Tarjeta por producto. Deliberadamente NO es una tabla de 90 columnas: en un
 * teléfono de 390 px sería ilegible y en escritorio tampoco aporta -- lo que
 * importa son las tres columnas calculadas, antes y después. */
function FilaProducto({ fila, columnas }: { fila: GlobalMigrationRow; columnas: string[] }) {
  const [abierta, setAbierta] = useState(false)
  return (
    <Tarjeta className={fila.clasificacion.startsWith('BLOCKED') ? 'border-2 border-[var(--color-danger)]' : ''}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="break-words font-semibold">{fila.modelo ?? '(sin Modelo)'}</p>
          <p className="text-xs text-[var(--color-text-muted)]">
            SKU {fila.sku ?? '—'} · fila {fila.fila} · Nº ORDEN {fila.n_orden ?? '—'} ·{' '}
            {fila.l_negocio ?? 'sin línea'}
          </p>
        </div>
        <span className="whitespace-nowrap text-sm">{CLASE_FILA[fila.clasificacion] ?? fila.clasificacion}</span>
      </div>

      <button
        type="button"
        onClick={() => setAbierta((v) => !v)}
        aria-expanded={abierta}
        className="mt-3 min-h-11 w-full rounded border border-[var(--color-border)] px-3 text-sm font-medium"
      >
        {abierta ? 'Ocultar detalle' : 'Ver detalle'}
      </button>

      {abierta && (
        <dl className="mt-3 space-y-3">
          {columnas.map((col) => {
            const celda = fila.celdas[col]
            if (!celda) return null
            return (
              <div key={col} className="border-t border-[var(--color-border)] pt-2">
                <dt className="flex flex-wrap items-baseline gap-2 text-xs text-[var(--color-text-muted)]">
                  <span className="rounded bg-[var(--color-neutral-bg)] px-1.5 py-0.5 font-mono">{col}</span>
                  <span>{celda.tipo.replaceAll('_', ' ').toLowerCase()}</span>
                  {celda.naturaleza !== 'SIN_DIFERENCIA' && (
                    <span>· {NATURALEZA[celda.naturaleza] ?? celda.naturaleza}</span>
                  )}
                </dt>
                <dd className="mt-1 grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
                  <p>
                    <span className="text-xs text-[var(--color-text-muted)]">Actual: </span>
                    <Valor texto={celda.actual} />
                  </p>
                  <p>
                    <span className="text-xs text-[var(--color-text-muted)]">Propuesto: </span>
                    {celda.propuesto === null ? (
                      <em className="text-[var(--color-danger)]">no determinable</em>
                    ) : (
                      <Valor texto={celda.propuesto} />
                    )}
                  </p>
                </dd>
              </div>
            )
          })}
          {fila.errores.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-sm text-[var(--color-danger)]">
              {fila.errores.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
        </dl>
      )}
    </Tarjeta>
  )
}

function ListaFilas({ estado }: { estado: GlobalMigrationStatus }) {
  const [filtro, setFiltro] = useState<GlobalMigrationFilter>('cambiaran')
  const [pagina, setPagina] = useState(1)
  const [busqueda, setBusqueda] = useState('')
  const columnas = useMemo(() => {
    const c = estado.resumen.columnas ?? {}
    return [c.avance, c.vigente, c.ftweb].filter(Boolean) as string[]
  }, [estado.resumen.columnas])

  const consulta = useQuery({
    queryKey: ['global-migration-rows', estado.operation_id, filtro, pagina, busqueda],
    queryFn: ({ signal }) =>
      api.filas(estado.operation_id, { filtro, pagina, por_pagina: 25, busqueda: busqueda || undefined }, signal),
  })

  const total = consulta.data?.total ?? 0
  const paginas = Math.max(1, Math.ceil(total / 25))

  return (
    <section aria-label="Productos auditados" className="space-y-3">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Filtros">
        {FILTROS.map((f) => (
          <button
            key={f.valor}
            type="button"
            aria-pressed={filtro === f.valor}
            onClick={() => {
              setFiltro(f.valor)
              setPagina(1)
            }}
            className={`min-h-11 rounded border px-3 text-sm ${
              filtro === f.valor
                ? 'border-[var(--color-info)] bg-[var(--color-info)] text-white'
                : 'border-[var(--color-border)]'
            }`}
          >
            {f.etiqueta}
          </button>
        ))}
      </div>

      <label className="block">
        <span className="text-xs text-[var(--color-text-muted)]">Buscar por Modelo, SKU o fila</span>
        <input
          type="search"
          value={busqueda}
          onChange={(e) => {
            setBusqueda(e.target.value)
            setPagina(1)
          }}
          className="mt-1 min-h-11 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3"
          placeholder="Ej.: 8500B EA"
        />
      </label>

      <p className="text-sm text-[var(--color-text-muted)]" aria-live="polite">
        {total} producto{total === 1 ? '' : 's'} · página {pagina} de {paginas}
      </p>

      {consulta.isPending && <LoadingBlock label="Cargando productos…" />}
      {consulta.isError && <ErrorBanner error={consulta.error} onRetry={() => consulta.refetch()} />}
      {consulta.data?.filas.map((fila) => (
        <FilaProducto key={fila.fila} fila={fila} columnas={columnas} />
      ))}

      {paginas > 1 && (
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            disabled={pagina <= 1}
            onClick={() => setPagina((p) => Math.max(1, p - 1))}
            className="min-h-11 rounded border border-[var(--color-border)] px-4 disabled:opacity-40"
          >
            ← Anterior
          </button>
          <button
            type="button"
            disabled={pagina >= paginas}
            onClick={() => setPagina((p) => Math.min(paginas, p + 1))}
            className="min-h-11 rounded border border-[var(--color-border)] px-4 disabled:opacity-40"
          >
            Siguiente →
          </button>
        </div>
      )}
    </section>
  )
}

function Eventos({ estado }: { estado: GlobalMigrationStatus }) {
  return (
    <Tarjeta>
      <h3 className="text-sm font-semibold">Progreso</h3>
      <ol className="mt-2 space-y-1 text-sm">
        {estado.eventos.map((e, i) => (
          <li key={`${e.timestamp}-${i}`} className="flex flex-wrap gap-2">
            <span className="text-xs text-[var(--color-text-muted)]">
              <Fecha valor={e.timestamp} />
            </span>
            <span className="font-medium">{ESTADO[e.estado]?.titulo ?? e.estado}</span>
          </li>
        ))}
      </ol>
    </Tarjeta>
  )
}

function InstruccionesValidacion({ estado }: { estado: GlobalMigrationStatus }) {
  if (!estado.listo_para_validacion_manual) return null
  return (
    <Tarjeta className="border-2 border-[var(--color-success)]">
      <h3 className="text-sm font-semibold">📄 Cómo validar la copia en Microsoft Excel</h3>
      <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm">
        <li>Cierra el archivo productivo si lo tienes abierto.</li>
        <li>
          Abre únicamente la copia candidata: <strong>{estado.archivo_candidato}</strong>
        </li>
        <li>Confirma que Excel NO muestra ningún aviso de reparación al abrirla.</li>
        <li>Revisa filas representativas y sus columnas AVANCE, VIGENTE y FT. WEB.</li>
        <li>
          Haz clic en una celda de esas tres columnas y confirma que la barra de fórmulas
          <strong> no empieza con «=»</strong>.
        </li>
        <li>Confirma que la tabla, los datos y las macros siguen presentes.</li>
        <li>Cierra sin guardar y sin sobrescribir el archivo productivo.</li>
      </ol>
      <p className="mt-3 text-sm">
        Cuando termines, avisa el resultado. La migración productiva requiere una autorización
        explícita aparte: <strong>esta pantalla no puede ejecutarla</strong>.
      </p>
    </Tarjeta>
  )
}

export function GlobalMigrationPage() {
  useDocumentTitle('Migración de columnas calculadas')
  const queryClient = useQueryClient()
  const [operationId, setOperationId] = useState<string | null>(null)

  const listado = useQuery({
    queryKey: ['global-migration-list'],
    queryFn: ({ signal }) => api.listar(signal),
  })

  const detalle = useQuery({
    queryKey: ['global-migration-state', operationId],
    queryFn: ({ signal }) => api.estado(operationId as string, signal),
    enabled: operationId !== null,
  })

  const auditoria = useMutation({
    mutationFn: () => api.auditar('Migración global CJ/CK/CL'),
    onSuccess: (data) => {
      setOperationId(data.operation_id)
      queryClient.setQueryData(['global-migration-state', data.operation_id], data)
      void queryClient.invalidateQueries({ queryKey: ['global-migration-list'] })
    },
  })

  const candidata = useMutation({
    mutationFn: () => api.generarCandidata(operationId as string),
    onSuccess: (data) => {
      queryClient.setQueryData(['global-migration-state', data.operation_id], data)
      void queryClient.invalidateQueries({ queryKey: ['global-migration-list'] })
    },
  })

  const estado = detalle.data
  const bloqueos = estado?.bloqueos ?? listado.data?.bloqueos ?? []
  const puedeGenerar =
    estado !== undefined &&
    (estado.estado === 'PLAN_CREATED' || estado.estado === 'AUDIT_COMPLETED') &&
    bloqueos.length === 0

  return (
    <div className="page-shell space-y-4 p-4">
      <header className="space-y-1">
        <h1 className="page-title">Migración de columnas calculadas</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Convierte AVANCE, VIGENTE y FT. WEB de fórmula heredada a valor calculado por GTG.BIDATA.
          Esta pantalla <strong>nunca modifica el archivo productivo</strong>: genera una copia para
          que la revises en Excel.
        </p>
      </header>

      {bloqueos.length > 0 && (
        <div className={`rounded-lg border-2 p-4 ${TONOS.danger}`} role="alert">
          <p className="font-semibold">⛔ Hay bloqueos activos</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-[var(--color-text)]">
            {bloqueos.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-[var(--color-text)]">
            Puedes auditar igualmente: la auditoría es de solo lectura.
          </p>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={() => auditoria.mutate()}
          disabled={auditoria.isPending || candidata.isPending}
          aria-busy={auditoria.isPending}
          className="btn-primary"
        >
          {auditoria.isPending ? 'Auditando… (puede tardar)' : '📋 Ejecutar auditoría'}
        </button>
        <button
          type="button"
          onClick={() => candidata.mutate()}
          disabled={!puedeGenerar || candidata.isPending || auditoria.isPending}
          className="min-h-11 rounded border-2 border-[var(--color-info)] px-4 font-medium disabled:opacity-40"
        >
          {candidata.isPending ? 'Generando copia… (puede tardar un minuto)' : '📄 Generar copia para validar'}
        </button>
      </div>

      {auditoria.isError && <ErrorBanner error={auditoria.error} />}
      {candidata.isError && <ErrorBanner error={candidata.error} />}
      {(auditoria.isPending || candidata.isPending) && (
        <LoadingBlock
          label={
            auditoria.isPending
              ? 'Leyendo el libro y calculando las tres columnas para cada producto…'
              : 'Escribiendo la copia y verificándola celda por celda…'
          }
        />
      )}

      {!operationId && listado.data && listado.data.operaciones.length > 0 && (
        <Tarjeta>
          <h2 className="text-sm font-semibold">Operaciones anteriores</h2>
          <ul className="mt-2 space-y-2">
            {listado.data.operaciones.map((o) => (
              <li key={o.operation_id}>
                <button
                  type="button"
                  onClick={() => setOperationId(o.operation_id)}
                  className="min-h-11 w-full rounded border border-[var(--color-border)] p-2 text-left text-sm"
                >
                  <span className="font-mono">{o.operation_id.slice(0, 8)}…</span>{' '}
                  {ESTADO[o.estado]?.icono ?? 'ℹ️'} {ESTADO[o.estado]?.titulo ?? o.estado} ·{' '}
                  {o.productos} productos · <Fecha valor={o.inicio} />
                </button>
              </li>
            ))}
          </ul>
        </Tarjeta>
      )}

      {detalle.isError && <ErrorBanner error={detalle.error} onRetry={() => detalle.refetch()} />}

      {estado && (
        <div className="space-y-4">
          <BannerEstado estado={estado} />
          <Tarjeta>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              <div>
                <dt className="text-xs text-[var(--color-text-muted)]">Archivo</dt>
                <dd className="break-words font-medium">{estado.archivo_origen}</dd>
              </div>
              <div>
                <dt className="text-xs text-[var(--color-text-muted)]">Huella del origen</dt>
                <dd className="font-mono text-xs">{estado.hash_origen_corto ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-xs text-[var(--color-text-muted)]">Huella de ZK</dt>
                <dd className="font-mono text-xs">{estado.hash_zk_corto ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-xs text-[var(--color-text-muted)]">Reglas</dt>
                <dd className="font-mono text-xs">{estado.resumen.version_reglas ?? '—'}</dd>
              </div>
            </dl>
          </Tarjeta>
          <Resumen estado={estado} />
          <Diferencias estado={estado} />
          <Verificacion estado={estado} />
          <InstruccionesValidacion estado={estado} />
          <Eventos estado={estado} />
          <ListaFilas estado={estado} />
        </div>
      )}
    </div>
  )
}
