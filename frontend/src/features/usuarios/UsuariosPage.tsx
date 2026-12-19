// Pantalla «Usuarios» (2026-12-02), solo administradores: rol, acceso y permisos de cada persona.
// Las reglas están en el servidor (`usuarios_service`): aquí solo se pinta `bloqueo` y se pide la contraseña
// de quien hace el cambio. Nunca muestra ni fija la contraseña de otra persona.
import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/usuarios'
import type { EventoUsuario, ListaUsuarios, Usuario } from '../../api/usuarios'
import { ApiClientError } from '../../api/client'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { EmptyState, ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { StatusBadge } from '../../components/common/StatusBadge'
import { ListaViva } from '../../components/common/ListaViva'
import { alIrse } from '../../utils/movimiento'
import { verComo } from '../auth/verComo'

/** Cambio que espera la contraseña de quien lo hace. */
type Pendiente = { username: string; rolActual: string } & ({ rol: string } | { activo: boolean })

const legible = (id: string) => id.replaceAll('_', ' ')

function fecha(valor: string | null): string {
  if (!valor) return 'Nunca'
  const d = new Date(valor)
  return Number.isNaN(d.getTime()) ? valor : d.toLocaleString('es')
}

// El servidor explica el motivo (contraseña incorrecta, cuenta bloqueada, regla que no deja): se muestra tal cual.
const mensajeError = (err: unknown) =>
  err instanceof ApiClientError && [400, 401, 403].includes(err.status) && err.message ? err.message : describeApiError(err)

function textoEvento(e: EventoUsuario): string {
  switch (e.evento) {
    case 'ROL': return `cambió el rol de ${e.usuario}: ${legible(e.detalle ?? '').replace('->', '→')}`
    case 'ACTIVADO': return `activó a ${e.usuario}`
    case 'DESACTIVADO': return `desactivó a ${e.usuario}`
    case 'PERMISO_OTORGADO': return `le dio a ${e.usuario} el permiso ${legible(e.detalle ?? '')}`
    case 'PERMISO_REVOCADO': return `le quitó a ${e.usuario} el permiso ${legible(e.detalle ?? '')}`
  }
}

function TarjetaUsuario({ u, lista, ocupado, onRol, onActivo, onPermiso, onVerComo }: {
  u: Usuario
  lista: ListaUsuarios
  ocupado: boolean
  onRol: (rol: string) => void
  onActivo: () => void
  onPermiso: (permiso: string, otorgado: boolean) => void
  onVerComo: () => void
}) {
  // null = sin tocar: sigue al rol real aunque la lista se recargue tras un cambio.
  const [elegido, setElegido] = useState<string | null>(null)
  const rol = elegido ?? u.role
  return (
    <li className="card-surface" aria-label={u.username}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold">{u.username}</h3>
        <StatusBadge label={legible(u.role)} tone={u.role === 'ADMINISTRADOR' ? 'info' : 'neutral'} />
        <StatusBadge label={u.activo ? 'Activo' : 'Desactivado'} tone={u.activo ? 'success' : 'danger'} />
        {u.en_linea !== undefined && <StatusBadge label={u.en_linea ? '● En línea' : '○ Offline'} tone={u.en_linea ? 'success' : 'neutral'} />}
        {u.role !== 'ADMINISTRADOR' && (
          <button type="button" className="btn-secondary ml-auto" disabled={ocupado} onClick={onVerComo}
            title="Abre el sistema con los permisos de este rol, sin guardar nada">
            👁 Ver como {legible(u.role)}
          </button>
        )}
      </div>
      <p className="mt-2 text-sm text-[var(--color-text-muted)]">
        Último ingreso: {fecha(u.ultimo_ingreso)}{!u.en_linea && u.visto && ` · Visto: ${fecha(u.visto)}`}
      </p>
      <p className="text-sm text-[var(--color-text-muted)]">
        Permisos: {u.permisos.length ? u.permisos.map(legible).join(', ') : 'ninguno'}
      </p>

      <details className="mt-3">
        <summary className="min-h-11 cursor-pointer py-2 text-sm font-medium text-[var(--color-info)]">
          Rol, acceso y permisos
        </summary>
        <div className="mt-2 space-y-4">
          {u.bloqueo ? (
            <p className="text-sm text-[var(--color-text-muted)]">{u.bloqueo}</p>
          ) : (
            <div className="flex flex-wrap items-end gap-3">
              <label className="min-w-48 flex-1 text-sm font-medium">
                Rol de {u.username}
                <select value={rol} onChange={(e) => setElegido(e.target.value)} className="input-field mt-1 w-full text-base">
                  {lista.roles.map((r) => <option key={r.id} value={r.id}>{legible(r.id)}</option>)}
                </select>
              </label>
              <button type="button" className="btn-primary" disabled={ocupado || rol === u.role} onClick={() => onRol(rol)}>
                Cambiar rol
              </button>
              <button type="button" className={u.activo ? 'btn-danger' : 'btn-secondary'} disabled={ocupado} onClick={onActivo}>
                {u.activo ? 'Desactivar' : 'Activar'}
              </button>
              <p className="w-full text-sm text-[var(--color-text-muted)]">
                {legible(rol)}: {lista.roles.find((r) => r.id === rol)?.descripcion}
              </p>
            </div>
          )}
          <ul className="space-y-3">
            {lista.permisos.map((p) => {
              const tiene = u.permisos.includes(p.id)
              return (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
                  <div className="min-w-0 flex-1 basis-64">
                    <p className="text-sm font-medium">{legible(p.id)}: {tiene ? 'sí' : 'no'}</p>
                    <p className="text-xs text-[var(--color-text-muted)]">{p.descripcion}</p>
                  </div>
                  <button type="button" className="btn-secondary" disabled={ocupado} onClick={() => onPermiso(p.id, !tiene)}
                    aria-label={`${tiene ? 'Quitar' : 'Dar'} permiso ${legible(p.id)} a ${u.username}`}>
                    {tiene ? 'Quitar permiso' : 'Dar permiso'}
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      </details>
    </li>
  )
}

function PedirContrasena({ pendiente, ocupado, error, onConfirmar, onCerrar }: {
  pendiente: Pendiente
  ocupado: boolean
  error: unknown
  onConfirmar: (password: string) => void
  onCerrar: () => void
}) {
  const [password, setPassword] = useState('')
  const que = 'rol' in pendiente
    ? `Cambiar el rol de ${pendiente.username}: ${legible(pendiente.rolActual)} → ${legible(pendiente.rol)}. Vale al instante.`
    : pendiente.activo
      ? `Activar a ${pendiente.username} con el rol ${legible(pendiente.rolActual)}. Podrá volver a entrar.`
      : `Desactivar a ${pendiente.username}. Se cierra su sesión al instante y no podrá entrar.`
  return (
    <dialog ref={(el) => { if (!el) return; if (!el.open) el.showModal(); return () => alIrse(el) }} onClose={onCerrar} aria-labelledby="usuarios-clave"
      className="card-surface w-[calc(100%-2rem)] max-w-sm backdrop:bg-black/40">
      <form className="space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); onConfirmar(password) }}>
        <h2 id="usuarios-clave" className="font-semibold">Confirma con tu contraseña</h2>
        <p className="text-sm">{que}</p>
        <label className="block text-sm font-medium">
          Tu contraseña
          <input type="password" autoComplete="current-password" autoFocus required value={password}
            onChange={(e) => setPassword(e.target.value)} className="input-field mt-1 w-full text-base" />
        </label>
        {error != null && <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeError(error)}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onCerrar}>Cancelar</button>
          <button type="submit" className="btn-primary" disabled={ocupado || !password}>Confirmar</button>
        </div>
      </form>
    </dialog>
  )
}

export function UsuariosPage() {
  useDocumentTitle('Usuarios')
  const queryClient = useQueryClient()
  const confirm = useConfirm()
  const [pendiente, setPendiente] = useState<Pendiente | null>(null)
  const [aviso, setAviso] = useState<{ texto: string; alerta?: boolean } | null>(null)

  const query = useQuery({
    queryKey: ['usuarios'], queryFn: ({ signal }) => api.listarUsuarios(signal), refetchInterval: 30_000, // quién está en línea
  })
  const refrescar = () => void queryClient.invalidateQueries({ queryKey: ['usuarios'] })
  const listo = (texto: string) => (r: api.Cambio) => {
    setPendiente(null)
    setAviso(r.aviso ? { texto: r.aviso, alerta: true } : { texto })
    refrescar()
  }

  const conClave = useMutation({
    meta: { visto: true },
    mutationFn: ({ p, password }: { p: Pendiente; password: string }) =>
      'rol' in p ? api.cambiarRol(p.username, p.rol, password) : api.cambiarActivo(p.username, p.activo, password),
    onSuccess: (r, { p }) =>
      listo('rol' in p ? `${p.username} ahora es ${legible(p.rol)}.` : `${p.username} quedó ${p.activo ? 'activo' : 'desactivado'}.`)(r),
    onError: refrescar, // pudo cambiarlo otro administrador: que se vea
  })
  const mirar = useMutation({ mutationFn: verComo })
  const permiso = useMutation({
    mutationFn: ({ u, id, otorgado }: { u: string; id: string; otorgado: boolean }) => api.cambiarPermiso(u, id, otorgado),
    onSuccess: (r, { u, id, otorgado }) => listo(`${u} ${otorgado ? 'ahora tiene' : 'ya no tiene'} el permiso ${legible(id)}.`)(r),
    onError: refrescar,
  })

  if (query.isLoading) return <LoadingBlock label="Cargando usuarios…" />
  if (query.isError) {
    // La pantalla se publica al fusionar; las rutas llegan recién al reiniciar el servidor.
    return query.error instanceof ApiClientError && query.error.status === 404
      ? <div className="page-shell"><EmptyState title="Falta reiniciar el servidor" description="Esta pantalla estará lista cuando el servidor se reinicie con la versión nueva." /></div>
      : <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  }

  const lista = query.data!
  const pedir = (p: Pendiente) => { setAviso(null); conClave.reset(); setPendiente(p) }
  const cambiarPermiso = async (u: Usuario, id: string, otorgado: boolean) => {
    const pregunta = otorgado ? `¿Darle a ${u.username} el permiso ${legible(id)}?` : `¿Quitarle a ${u.username} el permiso ${legible(id)}?`
    if (!(await confirm(pregunta, { tono: otorgado ? 'neutral' : 'danger' }))) return
    setAviso(null)
    permiso.mutate({ u: u.username, id, otorgado })
  }

  return (
    <div className="page-shell space-y-4">
      <h1 className="page-title">Usuarios</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        El rol decide qué pantallas ve cada persona; los permisos agregan algo dentro de ellas. Cada cambio vale al
        instante y queda en el registro. Crear usuarios y cambiar contraseñas se hace en la PC servidora.
      </p>

      {aviso && (
        <p role={aviso.alerta ? 'alert' : 'status'} className={`rounded-md px-3 py-2 text-sm ${aviso.alerta
          ? 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]'
          : 'bg-[var(--color-success-bg)] text-[var(--color-success)]'}`}>
          {aviso.texto}
        </p>
      )}
      {permiso.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeError(permiso.error)}</p>}
      {mirar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeError(mirar.error)}</p>}

      {lista.usuarios.some((u) => u.en_linea) && (
        <p className="text-sm"><strong>En línea ahora:</strong> {lista.usuarios.filter((u) => u.en_linea).map((u) => u.username).join(', ')}</p>
      )}

      <ListaViva className="space-y-3">
        {lista.usuarios.map((u) => (
          // `role` en la clave: tras cambiar el rol, la lista vuelve a mostrar el rol real.
          <TarjetaUsuario key={`${u.username}:${u.role}`} u={u} lista={lista} ocupado={conClave.isPending || permiso.isPending || mirar.isPending}
            onRol={(rol) => pedir({ username: u.username, rolActual: u.role, rol })}
            onActivo={() => pedir({ username: u.username, rolActual: u.role, activo: !u.activo })}
            onPermiso={(id, otorgado) => void cambiarPermiso(u, id, otorgado)} onVerComo={() => mirar.mutate(u.role)} />
        ))}
      </ListaViva>

      <section aria-labelledby="usuarios-registro">
        <h2 id="usuarios-registro" className="font-semibold">Últimos cambios</h2>
        {lista.eventos.length === 0 ? (
          <div className="mt-2"><EmptyState title="Todavía no hay cambios." /></div>
        ) : (
          <ul className="mt-2 space-y-1 text-sm">
            {lista.eventos.map((e, i) => (
              <li key={`${e.creado_at}-${i}`}>
                <span className="text-[var(--color-text-muted)]">{fecha(e.creado_at)} · </span>
                <strong>{e.actor}</strong> {textoEvento(e)}
              </li>
            ))}
          </ul>
        )}
      </section>

      {pendiente && (
        <PedirContrasena pendiente={pendiente} ocupado={conClave.isPending} error={conClave.error}
          onConfirmar={(password) => conClave.mutate({ p: pendiente, password })} onCerrar={() => setPendiente(null)} />
      )}
    </div>
  )
}
