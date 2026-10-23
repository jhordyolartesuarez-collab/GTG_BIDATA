import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient, type UseMutationResult } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import * as notificationsApi from '../../api/notifications'
import * as fotosFuentesApi from '../../api/fotosFuentes'
import * as almacenApi from '../../api/almacen'
import type { Notification, NotificationList } from '../../api/notifications'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { StatusBadge } from '../common/StatusBadge'
import { ApiClientError } from '../../api/client'
import { describeApiError } from '../feedback/StateViews'
import { PUSH_SOPORTADO, suscribirPush } from '../../utils/pushSuscripcion'

function fecha(valor: string): string {
  const d = new Date(valor)
  return Number.isNaN(d.getTime()) ? valor : d.toLocaleString('es')
}


/** Campana de notificaciones (fase 2026-09-04): sondeo in-app (mismo
 * intervalo discreto que `DevicesPage`) + activación opcional de push real
 * para cuando el navegador está cerrado. Un solo tap activa el permiso --
 * nunca se pide `Notification.requestPermission()` sin que el usuario lo
 * pida explícitamente.
 *
 * Fase 4 (2026-10-06): también para CONTROL_CALIDAD -- `/api/notifications`
 * devuelve a cada persona lo suyo (menciones y casos que esperan su
 * decisión); las de administración siguen siendo solo de ADMINISTRADOR. El
 * push de calidad se activa por la suscripción de Fotos de fuentes (la de
 * administración exige ese rol). */
export function NotificationBell({ enabled = true, esAdministrador = true, esSolicitante = false }: {
  enabled?: boolean
  esAdministrador?: boolean
  /** Rol SOLICITANTE (almacén de repuestos): se suscribe por la ruta del almacén. */
  esSolicitante?: boolean
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [abierto, setAbierto] = useState(false)
  const [pushActivo, setPushActivo] = useState<boolean | null>(null)

  const query = useQuery({
    queryKey: ['notifications'],
    queryFn: ({ signal }) => notificationsApi.listarNotificaciones(signal),
    refetchInterval: 15_000,
    enabled,
  })

  useEffect(() => {
    if (!PUSH_SOPORTADO) return
    navigator.serviceWorker.ready
      .then((reg) => reg.pushManager.getSubscription())
      .then((sub) => setPushActivo(!!sub))
      .catch(() => setPushActivo(false))
  }, [])

  const marcarLeida = useMutation({
    mutationFn: notificationsApi.marcarLeida,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const descartar = useMutation({
    mutationFn: notificationsApi.descartarNotificacion,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const activarPush = useMutation({
    mutationFn: async () => {
      if (esSolicitante) {
        const { public_key } = await almacenApi.obtenerClavePush()
        await almacenApi.registrarPush(await suscribirPush(public_key))
        return
      }
      if (!esAdministrador) {
        const { public_key } = await fotosFuentesApi.obtenerClavePush()
        await fotosFuentesApi.registrarPushChat(await suscribirPush(public_key))
        return
      }
      const { public_key } = await notificationsApi.obtenerClavePublicaVapid()
      await notificationsApi.guardarSuscripcionPush(await suscribirPush(public_key))
    },
    onSuccess: () => setPushActivo(true),
  })

  if (!enabled || query.isLoading || query.isError || !query.data) return null

  const datos = query.data

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setAbierto((v) => !v)}
        aria-label="Notificaciones"
        aria-expanded={abierto}
        data-mascota-aviso={datos.no_leidas > 0 ? `Tienes ${datos.no_leidas} ${datos.no_leidas === 1 ? 'aviso' : 'avisos'} sin leer` : undefined}
        data-mascota-gravedad="baja"
        data-mascota-detalle="Están en la campana de arriba."
        className="relative rounded-md p-2 text-lg hover:bg-[var(--color-neutral-bg)]"
      >
        🔔
        {datos.no_leidas > 0 && (
          <span className="absolute -right-0.5 -top-0.5">
            <StatusBadge label={String(datos.no_leidas)} tone="warning" />
          </span>
        )}
      </button>

      {abierto && (
        <NotificationPanel
          datos={datos}
          pushActivo={pushActivo}
          activarPush={activarPush}
          onClose={() => setAbierto(false)}
          onAbrirNotificacion={(id, enlace) => {
            marcarLeida.mutate(id)
            setAbierto(false)
            if (enlace) navigate(enlace)
          }}
          onDescartar={(id) => descartar.mutate(id)}
        />
      )}
    </div>
  )
}

function NotificationPanel({
  datos,
  pushActivo,
  activarPush,
  onClose,
  onAbrirNotificacion,
  onDescartar,
}: {
  datos: NotificationList
  pushActivo: boolean | null
  activarPush: UseMutationResult<void, Error, void>
  onClose: () => void
  onAbrirNotificacion: (id: string, enlace: string | null) => void
  onDescartar: (id: string) => void
}) {
  const panelRef = useRef<HTMLDivElement>(null)
  useFocusTrap(panelRef, onClose)

  return (
    <div
      role="dialog"
      aria-label="Notificaciones"
      ref={panelRef}
      className="dropdown-enter fixed inset-x-2 top-[calc(3.5rem+env(safe-area-inset-top,0px)+0.25rem)] z-30 max-h-[28rem] overflow-y-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 shadow-xl sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-1 sm:w-80"
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold">Notificaciones</h3>
        <button type="button" onClick={onClose} aria-label="Cerrar notificaciones" className="text-lg">
          ×
        </button>
      </div>

      {PUSH_SOPORTADO && pushActivo === false && (
        <button
          type="button"
          onClick={() => activarPush.mutate()}
          disabled={activarPush.isPending}
          className={`mt-2 w-full rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs font-medium hover:bg-[var(--color-neutral-bg)] ${activarPush.isPending ? 'button-loading' : ''}`}
        >
          {activarPush.isPending ? 'Activando…' : 'Activar notificaciones en este dispositivo'}
        </button>
      )}
      {activarPush.isError && (
        <p className="mt-1 text-xs text-[var(--color-danger)]">
          {activarPush.error instanceof ApiClientError
            ? describeApiError(activarPush.error)
            : 'No se pudieron activar los avisos en este dispositivo. Revisa que el navegador tenga permitido mostrar notificaciones.'}
        </p>
      )}

      {datos.notificaciones.length === 0 ? (
        <p className="mt-3 text-sm text-[var(--color-text-muted)]">Sin notificaciones.</p>
      ) : (
        <ul className="mt-2 space-y-1">
          {datos.notificaciones.map((n: Notification) => (
            <li key={n.id} className="flex items-start gap-1">
              <button
                type="button"
                onClick={() => onAbrirNotificacion(n.id, n.enlace)}
                className={`min-w-0 flex-1 rounded-md p-2 text-left text-sm hover:bg-[var(--color-neutral-bg)] ${
                  n.leido_at ? 'text-[var(--color-text-muted)]' : 'font-medium'
                }`}
              >
                <span className="block">{n.mensaje}</span>
                <span className="block text-xs text-[var(--color-text-muted)]">{fecha(n.creado_at)}</span>
              </button>
              <button
                type="button"
                onClick={() => onDescartar(n.id)}
                aria-label={`Descartar notificación: ${n.mensaje}`}
                className="rounded-md p-2 text-sm text-[var(--color-text-muted)] hover:bg-[var(--color-neutral-bg)]"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
