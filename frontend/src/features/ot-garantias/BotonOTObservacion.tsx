// Una observación de packing se vuelve una OT real en Garantías (2026-12-01; docs/OT_GARANTIAS.md).
// La persona solo llena Código, Cantidad y Problema; cliente, vendedor y evidencia los pone el servidor.
// La OT sale con SU usuario de Garantías. Nunca se reintenta sola: una OT incierta se revisa en Garantías.
import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { ApiClientError } from '../../api/client'
import { describeApiError } from '../../components/feedback/StateViews'

type Ubicacion = { prefijo: string; numero: number; modelo: string }

const numeroOT = (ot: string | null) => `OT${Number(ot)}`
// El servidor explica con sus palabras por qué no (400): eso se muestra tal cual.
const mensajeError = (err: unknown) =>
  err instanceof ApiClientError && err.status === 400 && err.message ? err.message : describeApiError(err)

export function BotonOTObservacion({ t, prefijo, numero }: { t: TarjetaCatalogo; prefijo: string; numero: number }) {
  const [abierta, setAbierta] = useState(false)
  // Solo aparece si el servidor ya tiene la función y la clave puesta: el frontend se publica antes que el reinicio.
  const activo = useQuery({ queryKey: ['ot-packing-activo'], queryFn: api.miUsuario, staleTime: 5 * 60_000, retry: false }).data?.activo
  if (t.observaciones.veredicto !== 'OBSERVACION' || !activo) return null
  return (
    <>
      <button type="button" className="btn-secondary visor-no-imprimir self-start text-sm" onClick={() => setAbierta(true)}>
        🧾 OT en Garantías
      </button>
      {abierta && (
        <dialog
          ref={(el) => { if (el && !el.open) el.showModal() }} onClose={() => setAbierta(false)}
          aria-label="Nueva Orden de Trabajo"
          className="m-0 h-full max-h-none w-full max-w-none bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text)]"
        >
          <button type="button" className="btn-secondary mb-3" onClick={() => setAbierta(false)}>← Volver a la hoja</button>
          <NuevaOT u={{ prefijo, numero, modelo: t.modelo }} />
        </dialog>
      )}
    </>
  )
}

function NuevaOT({ u }: { u: Ubicacion }) {
  const clave = ['ot-packing', u.prefijo, u.numero, u.modelo]
  const prep = useQuery({ queryKey: clave, queryFn: () => api.preparar(u.prefijo, u.numero, u.modelo) })
  const [cambiarUsuario, setCambiarUsuario] = useState(false)
  const [pedidoId, setPedidoId] = useState<number | null>(null)
  const qc = useQueryClient()
  const recargar = () => { setPedidoId(null); setCambiarUsuario(false); void qc.invalidateQueries({ queryKey: clave }) }

  if (prep.isPending) return <p>Preparando la OT…</p>
  if (prep.isError) return <p role="alert" className="text-[var(--color-danger)]">{mensajeError(prep.error)}</p>
  const p = prep.data
  const vigente = pedidoId ?? (p.pedido && p.pedido.estado !== 'FALLIDA' ? p.pedido.id : null)

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h2 className="page-title">Nueva Orden de Trabajo</h2>
      {!p.mi_usuario.activo ? (
        <p role="alert">Crear OT en Garantías no está activado en este servidor.</p>
      ) : vigente !== null ? (
        <EstadoPedido id={vigente} onReintentar={recargar} />
      ) : cambiarUsuario || p.mi_usuario.estado !== 'CONECTADO' ? (
        <FormUsuario mi={p.mi_usuario} onListo={recargar} />
      ) : (
        <FormOT u={u} p={p} onCreado={setPedidoId} onCambiarUsuario={() => setCambiarUsuario(true)} />
      )}
    </div>
  )
}

function Dato({ k, v }: { k: string; v: string | null }) {
  return (
    <div>
      <dt className="text-xs text-[var(--color-text-muted)]">{k}</dt>
      <dd className="font-medium">{v || '—'}</dd>
    </div>
  )
}

function FormOT({ u, p, onCreado, onCambiarUsuario }: {
  u: Ubicacion; p: api.PreparacionOT; onCreado: (id: number) => void; onCambiarUsuario: () => void
}) {
  const [codigo, setCodigo] = useState(p.codigo ?? '')
  const [cantidad, setCantidad] = useState('')
  const [problema, setProblema] = useState(p.problema)
  const confirm = useConfirm()
  const crear = useMutation({
    mutationFn: () => api.crearOT({ ...u, codigo: codigo.trim(), cantidad: Number(cantidad), problema }),
    onSuccess: ({ pedido }) => onCreado(pedido.id),
  })

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    const ok = await confirm(
      `Se creará UNA OT real en Garantías a tu nombre (${p.mi_usuario.usuario_garantias}) para ${p.razon_social}, `
      + `código ${codigo.trim()}, cantidad ${cantidad}, con ${p.fotos} fotos en un collage y ${p.videos} videos. ¿Crear la OT?`,
      { textoConfirmar: 'Crear OT', textoCancelar: 'Revisar' },
    )
    if (ok) crear.mutate()
  }

  return (
    <form className="space-y-4" onSubmit={(e) => void enviar(e)}>
      {p.pedido?.estado === 'FALLIDA' && (
        <p role="alert" className="card-surface p-3 text-sm">
          La vez anterior no se creó ninguna OT: {p.pedido.detalle.error}
        </p>
      )}
      <dl className="card-surface grid grid-cols-2 gap-3 p-3 sm:grid-cols-3">
        <Dato k="Packing" v={p.packing} />
        <Dato k="Modelo" v={p.modelo} />
        <Dato k="Cliente" v={p.razon_social && `${p.razon_social} · RUC ${p.ruc}`} />
        <Dato k="Vendedor" v="Yban Cordova" />
        <Dato k="Estado" v="Abierto" />
        <Dato k="Descripción (ZK)" v={p.descripcion} />
      </dl>
      {!p.empresa && (
        <p role="alert" className="text-sm text-[var(--color-danger)]">
          Importaciones no dice si este packing es de SF o de IE: no se puede crear la OT hasta que lo diga.
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-[1fr_8rem]">
        <label className="block text-sm">Código (SKU de Garantías)
          <input className="input-field mt-1" required pattern="[0-9A-Za-z\-]{1,30}" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
        </label>
        <label className="block text-sm">Cantidad
          <input className="input-field mt-1" required type="number" min={1} max={99999} inputMode="numeric"
            value={cantidad} onChange={(e) => setCantidad(e.target.value)} />
        </label>
      </div>
      <label className="block text-sm">Problema <span className="text-[var(--color-text-muted)]">(Garantías lo recibe como «Packing {p.packing}: …»)</span>
        <textarea className="input-field mt-1 min-h-32" required maxLength={1450} value={problema} onChange={(e) => setProblema(e.target.value)} />
      </label>
      <div className="card-surface space-y-2 p-3 text-sm">
        <p>Imagen Antes 1: collage de {p.fotos} fotos · Videos: {p.videos}</p>
        {p.fotos > 0 && (
          <img src={api.urlCollage(u.prefijo, u.numero, u.modelo)} alt={`Collage de las ${p.fotos} fotos de evidencia`}
            className="max-h-96 w-auto rounded border border-[var(--color-border)]" />
        )}
      </div>
      {crear.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeError(crear.error)}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn-primary" disabled={crear.isPending || !p.empresa}>
          {crear.isPending ? 'Enviando…' : 'Crear OT en Garantías'}
        </button>
        <span className="text-sm">
          Con tu usuario de Garantías <b>{p.mi_usuario.usuario_garantias}</b> ·{' '}
          <button type="button" className="underline" onClick={onCambiarUsuario}>cambiar</button>
        </span>
      </div>
    </form>
  )
}

function EstadoPedido({ id, onReintentar }: { id: number; onReintentar: () => void }) {
  const q = useQuery({
    queryKey: ['ot-packing-pedido', id], queryFn: () => api.pedido(id),
    refetchInterval: (query) => (query.state.data?.estado === 'ENVIANDO' ? 3000 : false),
  })
  if (q.isPending) return <p>Consultando la OT…</p>
  if (q.isError) return <p role="alert" className="text-[var(--color-danger)]">{mensajeError(q.error)}</p>
  const p = q.data
  const avisos = p.detalle.avisos ?? []
  switch (p.estado) {
    case 'ENVIANDO':
      return <p role="status">Creando la OT en Garantías con el usuario {p.usuario_garantias}… Con videos puede tardar unos minutos; puedes cerrar esta ventana.</p>
    case 'CREADA':
      return (
        <div role="status" className="card-surface space-y-2 p-4">
          <p className="text-lg font-semibold">{numeroOT(p.ot)} creada en Garantías</p>
          <p className="text-sm">Por {p.creado_por} con el usuario {p.usuario_garantias}. Videos enviados: {p.detalle.videos_enviados ?? 0}.</p>
          {avisos.map((a) => <p key={a} role="alert" className="text-sm text-[var(--color-danger)]">{a}</p>)}
        </div>
      )
    case 'FALLIDA':
      return (
        <div role="alert" className="card-surface space-y-2 p-4">
          <p>No se creó ninguna OT: {p.detalle.error}</p>
          <button type="button" className="btn-secondary" onClick={onReintentar}>Corregir y volver a intentar</button>
        </div>
      )
    case 'INCIERTA':
      return (
        <p role="alert" className="card-surface p-4">
          {p.detalle.error ?? 'No se sabe si Garantías creó la OT.'} GTG no pedirá otra OT para este modelo.
        </p>
      )
  }
}

function FormUsuario({ mi, onListo }: { mi: api.MiUsuarioGarantias; onListo: () => void }) {
  const [usuario, setUsuario] = useState(mi.usuario_garantias ?? '')
  const [clave, setClave] = useState('')
  const guardar = useMutation({ mutationFn: () => api.guardarMiUsuario(usuario.trim(), clave), onSuccess: onListo })
  const quitar = useMutation({ mutationFn: api.quitarMiUsuario, onSuccess: onListo })

  return (
    <form className="card-surface max-w-md space-y-3 p-4" onSubmit={(e) => { e.preventDefault(); guardar.mutate() }}>
      <h3 className="font-semibold">Tu usuario de Garantías</h3>
      <p className="text-sm">
        {mi.estado === 'RECHAZADA'
          ? 'Garantías ya no acepta la contraseña guardada: escríbela de nuevo.'
          : 'La OT queda a tu nombre en Garantías. Se prueba entrando una vez y la contraseña se guarda cifrada.'}
      </p>
      <label className="block text-sm">Usuario
        <input className="input-field mt-1" required autoComplete="off" value={usuario} onChange={(e) => setUsuario(e.target.value)} />
      </label>
      <label className="block text-sm">Contraseña
        <input className="input-field mt-1" required type="password" autoComplete="off" value={clave} onChange={(e) => setClave(e.target.value)} />
      </label>
      {(guardar.isError || quitar.isError) && (
        <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeError(guardar.error ?? quitar.error)}</p>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary" disabled={guardar.isPending}>{guardar.isPending ? 'Probando…' : 'Probar y guardar'}</button>
        {mi.configurado && (
          <button type="button" className="btn-secondary" disabled={quitar.isPending} onClick={() => quitar.mutate()}>Quitar mi usuario</button>
        )}
      </div>
    </form>
  )
}
