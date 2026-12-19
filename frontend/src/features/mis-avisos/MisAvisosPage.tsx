// «Mis avisos» (2026-12-02): qué le llega al celular a cada persona, qué chats silenció y su foto.
// Solo decide los avisos del celular: la campana y los chats guardan todo igual (docs/NOTIFICATIONS.md).
import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as api from '../../api/misAvisos'
import type { MisAvisos, Preferencias } from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'
import { useAuth } from '../auth/AuthContext'
import { conversaEnPackings, veAlmacen } from '../../components/chat/tema'
import { ROLES_CHATS } from '../auth/rutas'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { Avatar } from '../../components/common/Avatar'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { PUSH_SOPORTADO, suscribirPush, suscripcionActual } from '../../utils/pushSuscripcion'
import { apiDeAvisos } from '../../utils/sincronizarAvisos'
import { hastaCuando } from '../../utils/silencio'
import { reducirFoto } from '../fotos-fuentes/reducirFoto'
import { ListaViva } from '../../components/common/ListaViva'

const CLAVE = ['mis-avisos', 'todo']

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="card-surface space-y-3" aria-label={titulo}>
      <h2 className="text-base font-semibold">{titulo}</h2>
      {children}
    </section>
  )
}

function Casilla({ texto, detalle, marcado, disabled, onChange }: {
  texto: string; detalle: string; marcado: boolean; disabled: boolean; onChange: (v: boolean) => void
}) {
  return (
    <label className="flex min-h-11 items-start gap-3">
      <input type="checkbox" className="mt-1 h-5 w-5 shrink-0" checked={marcado} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="block font-medium">{texto}</span>
        <span className="block text-sm text-[var(--color-text-muted)]">{detalle}</span>
      </span>
    </label>
  )
}

function EsteCelular({ role }: { role: string | undefined }) {
  const qc = useQueryClient()
  const activos = useQuery({ queryKey: ['mis-avisos', 'este-celular'], queryFn: async () => Boolean(await suscripcionActual()), enabled: PUSH_SOPORTADO })
  const activar = useMutation({
    mutationFn: async () => {
      const a = apiDeAvisos(role === 'ADMINISTRADOR', role === 'SOLICITANTE' || role === 'GARANTIAS')
      const { public_key } = await a.clave()
      await a.registrar(await suscribirPush(public_key))
    },
    onSuccess: () => qc.setQueryData(['mis-avisos', 'este-celular'], true),
  })
  const probar = useMutation({ mutationFn: api.probar })
  return (
    <Seccion titulo="Este celular">
      {!PUSH_SOPORTADO ? (
        <p className="text-sm">Este navegador no puede mostrar avisos. En Android, abre GTG.BIDATA con Chrome.</p>
      ) : activos.data === false ? (
        <button type="button" className="btn-primary" disabled={activar.isPending} onClick={() => activar.mutate()}>🔔 Activar avisos aquí</button>
      ) : activos.data && (
        <>
          <p className="text-sm">🔔 Los avisos están activados aquí. El sonido y la vibración se cambian en los ajustes de notificaciones de tu celular.</p>
          <button type="button" className="btn-secondary" disabled={probar.isPending} onClick={() => probar.mutate()}>Enviarme un aviso de prueba</button>
        </>
      )}
      {activar.error && (activar.error instanceof ApiClientError
        ? <ErrorBanner error={activar.error} />
        : <p role="alert" className="text-sm text-[var(--color-danger)]">No se pudieron activar. Revisa que el navegador tenga permitido mostrar notificaciones.</p>)}
      {probar.error && <ErrorBanner error={probar.error} />}
      {probar.data && <p role="status" className="text-sm">{probar.data.dispositivos > 0 ? 'Enviado. Debe aparecer en unos segundos.' : 'El servidor todavía no tiene registrado este celular. Cierra sesión, vuelve a entrar y prueba otra vez.'}</p>}
    </Seccion>
  )
}

function Foto({ usuario, foto }: { usuario: string; foto: string | null }) {
  const qc = useQueryClient()
  const refrescar = () => qc.invalidateQueries({ queryKey: ['mis-avisos'] })
  const subir = useMutation({ mutationFn: async (f: File) => api.subirFoto(await reducirFoto(f)), onSuccess: refrescar })
  const quitar = useMutation({ mutationFn: api.quitarFoto, onSuccess: refrescar })
  const ocupado = subir.isPending || quitar.isPending
  return (
    <Seccion titulo="Mi foto">
      <div className="flex flex-wrap items-center gap-3">
        <Avatar usuario={usuario} className="h-16 w-16 text-lg" />
        <label className={`btn-secondary inline-flex cursor-pointer items-center focus-within:ring-2 ${ocupado ? 'button-loading' : ''}`}>
          {foto ? 'Cambiar foto' : 'Poner foto'}
          <input
            type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={ocupado}
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) subir.mutate(f)
            }}
          />
        </label>
        {foto && <button type="button" className="btn-secondary" disabled={ocupado} onClick={() => quitar.mutate()}>Quitar foto</button>}
      </div>
      <p className="text-sm text-[var(--color-text-muted)]">El equipo la ve en los chats y en los avisos de tus mensajes.</p>
      {subir.error && <ErrorBanner error={subir.error} />}
      {quitar.error && <ErrorBanner error={quitar.error} />}
    </Seccion>
  )
}

export function MisAvisosPage() {
  useDocumentTitle('Mis avisos')
  const { user } = useAuth()
  const qc = useQueryClient()
  const query = useQuery({ queryKey: CLAVE, queryFn: ({ signal }) => api.obtener(signal) })
  const [guardado, setGuardado] = useState(false)
  const guardar = useMutation({
    mutationFn: api.guardar,
    onMutate: () => setGuardado(false),
    onSuccess: (r) => {
      qc.setQueryData<MisAvisos>(CLAVE, (d) => d && { ...d, preferencias: r.preferencias })
      setGuardado(true)
    },
  })
  const quitarSilencio = useMutation({
    mutationFn: (chat: string) => api.silenciar(chat, null),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['mis-avisos'] }),
  })

  if (query.isLoading) return <LoadingBlock label="Cargando tus avisos…" />
  if (query.isError) {
    // La pantalla se publica al fusionar; las rutas llegan recién al reiniciar el servidor.
    return query.error instanceof ApiClientError && query.error.status === 404
      ? <div className="page-shell"><EmptyState title="Falta reiniciar el servidor" description="Esta pantalla estará lista cuando el servidor se reinicie con la versión nueva." /></div>
      : <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  }

  const { preferencias: p, silenciados, foto } = query.data!
  const esAdmin = user?.role === 'ADMINISTRADOR'
  const chatea = ROLES_CHATS.includes(user?.role ?? '') // OPERACIONES: avisos sí, chats no
  const cambiar = (c: Partial<Preferencias>) => guardar.mutate(c)
  return (
    <div className="page-shell space-y-4">
      <h1 className="page-title">Mis avisos</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Elige qué te llega al celular. Lo que apagues aquí igual queda en la campana y en los chats.
      </p>

      <EsteCelular role={user?.role} />

      <Seccion titulo="Qué quiero recibir">
        {conversaEnPackings(user?.role) && (
          <label className="block">
            <span className="block font-medium">Chats de los packings</span>
            <select className="input-field mt-1" value={p.packing} disabled={guardar.isPending}
              onChange={(e) => cambiar({ packing: e.target.value as Preferencias['packing'] })}>
              <option value="TODOS">Todos los mensajes</option>
              <option value="PARTICIPO">Solo los chats donde ya escribí</option>
              <option value="NINGUNO">Ninguno</option>
            </select>
          </label>
        )}
        {veAlmacen(user?.role) && (
          <Casilla texto="Solicitudes de repuestos" detalle="Mensajes y cambios de tus solicitudes del almacén."
            marcado={p.almacen} disabled={guardar.isPending} onChange={(almacen) => cambiar({ almacen })} />
        )}
        {esAdmin && (
          <Casilla texto="Administración" detalle="Fichas, copias y otros avisos del sistema. Un guardado incierto siempre avisa."
            marcado={p.administracion} disabled={guardar.isPending} onChange={(administracion) => cambiar({ administracion })} />
        )}
        <Casilla texto="Esconder el texto" detalle="El aviso dice «Mensaje nuevo», sin mostrar quién escribió ni qué."
          marcado={p.ocultar_texto} disabled={guardar.isPending} onChange={(ocultar_texto) => cambiar({ ocultar_texto })} />
        {guardar.error && <ErrorBanner error={guardar.error} />}
        {guardado && <p role="status" className="text-sm">Guardado.</p>}
      </Seccion>

      {chatea && <Seccion titulo="Chats silenciados">
        {silenciados.length === 0
          ? <p className="text-sm text-[var(--color-text-muted)]">Ninguno. Para silenciar uno, abre el chat y toca 🔔.</p>
          : (
            <ListaViva className="space-y-2">
              {silenciados.map((s) => (
                <li key={s.chat} className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <Link to={s.enlace} className="font-medium underline">{s.nombre}</Link>
                    <span className="block text-sm text-[var(--color-text-muted)]">🔕 {hastaCuando(s.hasta)}</span>
                  </span>
                  <button type="button" className="btn-secondary" disabled={quitarSilencio.isPending}
                    aria-label={`Volver a recibir avisos de ${s.nombre}`} onClick={() => quitarSilencio.mutate(s.chat)}>Volver a avisar</button>
                </li>
              ))}
            </ListaViva>
          )}
        {quitarSilencio.error && <ErrorBanner error={quitarSilencio.error} />}
      </Seccion>}

      {chatea && <Foto usuario={user?.username ?? ''} foto={foto} />}
    </div>
  )
}
