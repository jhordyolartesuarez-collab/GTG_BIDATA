// Aprobación de dispositivos (fase 2026-08-13). Pensada para usarse DESDE EL
// CELULAR: una tarjeta por dispositivo (no una tabla ancha), botones grandes y
// bien separados, confirmación antes de revocar, y nada que dependa de hover.
import { useState } from 'react'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as devicesApi from '../../api/devices'
import type { Device } from '../../api/devices'
import { ErrorBanner, LoadingBlock, EmptyState } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { StatusBadge } from '../../components/common/StatusBadge'
import { ListaViva } from '../../components/common/ListaViva'

const ESTADO_TONO: Record<Device['estado'], 'success' | 'warning' | 'danger' | 'neutral'> = {
  APROBADO: 'success',
  PENDIENTE: 'warning',
  RECHAZADO: 'danger',
  REVOCADO: 'danger',
  VENCIDO: 'neutral',
}

function fecha(valor: string | null): string {
  if (!valor) return '—'
  const d = new Date(valor)
  return Number.isNaN(d.getTime()) ? valor : d.toLocaleString('es')
}

function DeviceCard({
  device,
  onAprobar,
  onRechazar,
  onRevocar,
  onRenombrar,
  onPromoverPrincipal,
  onQuitarCelular,
  ocupado,
}: {
  device: Device
  onAprobar: (id: string) => void
  onRechazar: (id: string) => void
  onRevocar: (id: string) => void
  onRenombrar: (id: string, nombre: string) => void
  onPromoverPrincipal: (id: string) => void
  onQuitarCelular: (id: string) => void
  ocupado: boolean
}) {
  const [editando, setEditando] = useState(false)
  const [nombre, setNombre] = useState(device.nombre ?? '')

  return (
    <li className="card-surface">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge label={device.estado} tone={ESTADO_TONO[device.estado]} />
        {device.es_principal && <StatusBadge label="Principal" tone="success" />}
        {device.es_este_dispositivo && <StatusBadge label="Este dispositivo" tone="neutral" />}
        {device.celular_de && <StatusBadge label={`📱 Celular de ${device.celular_de}`} tone="info" />}
      </div>

      {editando ? (
        <form
          className="mt-2 flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault()
            onRenombrar(device.device_id, nombre)
            setEditando(false)
          }}
        >
          <label className="flex-1">
            <span className="sr-only">Nombre del dispositivo</span>
            <input
              value={nombre}
              onChange={(e) => setNombre(e.target.value)}
              aria-label={`Nombre de ${device.nombre ?? 'este dispositivo'}`}
              className="input-field w-full text-base"
            />
          </label>
          <div className="flex gap-2">
            <button type="submit" className="btn-primary">
              Guardar
            </button>
            <button
              type="button"
              onClick={() => setEditando(false)}
              className="btn-secondary"
            >
              Cancelar
            </button>
          </div>
        </form>
      ) : (
        <p className="mt-2 text-base font-semibold">
          {device.nombre || 'Dispositivo sin nombre'}{' '}
          <button
            type="button"
            onClick={() => setEditando(true)}
            className="ml-1 text-sm font-normal text-[var(--color-info)] underline"
          >
            Renombrar
          </button>
        </p>
      )}

      <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1 text-sm text-[var(--color-text-muted)] sm:grid-cols-2">
        <div>
          <dt className="inline font-medium">Tipo: </dt>
          <dd className="inline">{device.tipo ?? '—'}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Navegador: </dt>
          <dd className="inline">{device.navegador ?? '—'}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Sistema: </dt>
          <dd className="inline">{device.sistema_operativo ?? '—'}</dd>
        </div>
        <div>
          <dt className="inline font-medium">IP registrada: </dt>
          <dd className="inline">{device.ip ?? '—'}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Solicitado: </dt>
          <dd className="inline">{fecha(device.solicitado_at)}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Aprobado: </dt>
          <dd className="inline">{fecha(device.resuelto_at)}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Vence: </dt>
          <dd className="inline">{device.es_principal ? 'No vence (principal)' : fecha(device.expira_at)}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Último acceso: </dt>
          <dd className="inline">{fecha(device.ultimo_acceso_at)}</dd>
        </div>
      </dl>

      {/* Botones grandes y separados: esta pantalla se usa con el pulgar. */}
      <div className="mt-3 flex flex-wrap gap-3">
        {device.estado === 'PENDIENTE' && (
          <>
            <button
              type="button"
              disabled={ocupado}
              onClick={() => onAprobar(device.device_id)}
              className="min-h-11 rounded-md bg-[var(--color-success)] px-5 text-sm font-medium text-white disabled:opacity-60"
            >
              Aprobar
            </button>
            <button
              type="button"
              disabled={ocupado}
              onClick={() => onRechazar(device.device_id)}
              className="min-h-11 rounded-md border border-[var(--color-danger)] px-5 text-sm font-medium text-[var(--color-danger)] disabled:opacity-60"
            >
              Rechazar
            </button>
          </>
        )}
        {device.estado === 'APROBADO' && !device.es_principal && (
          <button
            type="button"
            disabled={ocupado}
            onClick={() => onPromoverPrincipal(device.device_id)}
            className="btn-secondary"
          >
            Hacer principal
          </button>
        )}
        {device.estado === 'APROBADO' && (
          <button
            type="button"
            disabled={ocupado}
            onClick={() => onRevocar(device.device_id)}
            className="min-h-11 rounded-md border border-[var(--color-danger)] px-5 text-sm font-medium text-[var(--color-danger)] disabled:opacity-60"
          >
            Revocar acceso
          </button>
        )}
        {device.celular_de && (
          <button type="button" disabled={ocupado} onClick={() => onQuitarCelular(device.device_id)} className="btn-secondary">
            Quitar como celular de {device.celular_de}
          </button>
        )}
        {device.es_principal && (
          <p className="text-sm text-[var(--color-text-muted)]">
            Dispositivo principal: puede administrar otros dispositivos. Revocar el último principal
            exige el procedimiento local de recuperación.
          </p>
        )}
      </div>
    </li>
  )
}

export function DevicesPage() {
  useDocumentTitle('Dispositivos')
  const queryClient = useQueryClient()
  const confirm = useConfirm()
  const [aviso, setAviso] = useState<string | null>(null)

  const query = useQuery({
    queryKey: ['devices'],
    queryFn: ({ signal }) => devicesApi.listarDispositivos(signal),
    // Sondeo discreto: si el administrador deja la pantalla abierta esperando
    // una solicitud, aparece sola sin recargar. 15 s es suficiente para un
    // flujo humano y no castiga la conexión móvil.
    refetchInterval: 15_000,
  })

  const refrescar = () => queryClient.invalidateQueries({ queryKey: ['devices'] })

  const accion = useMutation({
    meta: { visto: true },
    mutationFn: ({ tipo, id, nombre }: { tipo: string; id: string; nombre?: string }) => {
      if (tipo === 'aprobar') return devicesApi.aprobarDispositivo(id)
      if (tipo === 'rechazar') return devicesApi.rechazarDispositivo(id)
      if (tipo === 'revocar') return devicesApi.revocarDispositivo(id)
      if (tipo === 'promover-principal') return devicesApi.promoverPrincipal(id)
      if (tipo === 'quitar-celular') return devicesApi.quitarCelular(id)
      return devicesApi.renombrarDispositivo(id, nombre ?? '')
    },
    onSuccess: (_d, vars) => {
      setAviso(
        vars.tipo === 'aprobar'
          ? 'Dispositivo aprobado. Ya puede iniciar sesión durante 7 días.'
          : vars.tipo === 'rechazar'
            ? 'Solicitud rechazada.'
            : vars.tipo === 'revocar'
              ? 'Acceso revocado. El dispositivo pierde el acceso de inmediato.'
              : vars.tipo === 'promover-principal'
                ? 'Dispositivo promovido a principal: ya puede administrar dispositivos.'
                : vars.tipo === 'quitar-celular'
                  ? 'Listo: esa persona ya no confirma sus ingresos en ese celular y puede marcar otro.'
                  : 'Nombre actualizado.',
      )
      void refrescar()
    },
    onError: () => void refrescar(),   // una solicitud ya resuelta por otro lado se refleja al instante
  })

  if (query.isLoading) return <LoadingBlock label="Cargando dispositivos…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />

  const datos = query.data!
  const pendientes = datos.dispositivos.filter((d) => d.estado === 'PENDIENTE')
  const resto = datos.dispositivos.filter((d) => d.estado !== 'PENDIENTE')

  const manejar = (tipo: string) => async (id: string, nombre?: string) => {
    if (
      tipo === 'revocar' &&
      !(await confirm(
        '¿Revocar el acceso de este dispositivo? Perderá la sesión de inmediato y tendrá que volver a iniciar sesión.',
        { tono: 'danger' },
      ))
    ) {
      return
    }
    if (
      tipo === 'quitar-celular' &&
      !(await confirm('Esa persona volverá a entrar solo con su contraseña hasta que marque otro celular. Si lo perdió, revoca también su acceso.', {
        textoConfirmar: 'Quitar celular', tono: 'danger',
      }))
    ) {
      return
    }
    setAviso(null)
    accion.mutate({ tipo, id, nombre })
  }

  return (
    <div className="page-shell space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="page-title">Dispositivos</h1>
        {/* Indicador visible de solicitudes pendientes. */}
        {pendientes.length > 0 && (
          <StatusBadge label={`${pendientes.length} solicitud(es) pendiente(s)`} tone="warning" />
        )}
      </div>

      <p className="text-sm text-[var(--color-text-muted)]">
        Con la contraseña correcta, cada dispositivo queda autorizado al iniciar sesión, sin esperar
        aprobación. Aquí se ve quién entra desde dónde; revocar uno le cierra la sesión de inmediato. Quien marcó
        su celular («Es mi celular», en Cuenta y tema) confirma ahí cada ingreso con su usuario desde otro dispositivo.
      </p>

      {aviso && (
        <p role="status" className="rounded-md bg-[var(--color-success-bg)] px-3 py-2 text-sm text-[var(--color-success)]">
          {aviso}
        </p>
      )}
      {accion.isError && <ErrorBanner error={accion.error} />}

      <section aria-labelledby="titulo-pendientes">
        <h2 id="titulo-pendientes" className="font-semibold">
          Solicitudes pendientes
        </h2>
        {pendientes.length === 0 ? (
          <div className="mt-2">
            <EmptyState title="No hay solicitudes pendientes." />
          </div>
        ) : (
          <ListaViva className="mt-2 space-y-3">
            {pendientes.map((d) => (
              <DeviceCard
                key={d.device_id}
                device={d}
                ocupado={accion.isPending}
                onAprobar={manejar('aprobar')}
                onRechazar={manejar('rechazar')}
                onRevocar={manejar('revocar')}
                onRenombrar={(id, nombre) => manejar('renombrar')(id, nombre)}
                onPromoverPrincipal={manejar('promover-principal')}
                onQuitarCelular={manejar('quitar-celular')}
              />
            ))}
          </ListaViva>
        )}
      </section>

      <section aria-labelledby="titulo-conocidos">
        <h2 id="titulo-conocidos" className="font-semibold">
          Dispositivos conocidos
        </h2>
        {resto.length === 0 ? (
          <div className="mt-2">
            <EmptyState title="Todavía no hay ningún dispositivo autorizado." />
          </div>
        ) : (
          <ListaViva className="mt-2 space-y-3">
            {resto.map((d) => (
              <DeviceCard
                key={d.device_id}
                device={d}
                ocupado={accion.isPending}
                onAprobar={manejar('aprobar')}
                onRechazar={manejar('rechazar')}
                onRevocar={manejar('revocar')}
                onRenombrar={(id, nombre) => manejar('renombrar')(id, nombre)}
                onPromoverPrincipal={manejar('promover-principal')}
                onQuitarCelular={manejar('quitar-celular')}
              />
            ))}
          </ListaViva>
        )}
      </section>
    </div>
  )
}
