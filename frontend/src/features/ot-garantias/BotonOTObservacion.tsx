// Una observación de packing se vuelve una OT real en Garantías (2026-12-01; docs/OT_GARANTIAS.md).
// La persona solo llena Código, Cantidad y Problema; cliente, vendedor y evidencia los pone el servidor.
// La OT sale con SU usuario de Garantías. Nunca se reintenta sola: una OT incierta se revisa en Garantías.
// Diseño elegido por Jhordy (2026-12-01): «A · Formulario de Garantías» -- ventana centrada sobre la hoja
// (pantalla completa en el celular), datos fijos en gris, lo que se llena con borde azul, evidencia a la derecha.
// Estado en Garantías (2026-12-04): la hoja muestra la OT vigente con su estado; si Garantías la anuló, deja pedir otra.
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { ApiClientError } from '../../api/client'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { describeApiError } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'
import { alIrse } from '../../utils/movimiento'
import { PasosOT } from './PasosOT'
import { etiqueta, numeroOT } from './estadoOT'

type Ubicacion = { prefijo: string; numero: number; modelo: string }

// El servidor explica con sus palabras por qué no (400): eso se muestra tal cual.
const mensajeError = (err: unknown) =>
  err instanceof ApiClientError && err.status === 400 && err.message ? err.message : describeApiError(err)
const EDITABLE = 'input-field w-full border-2! border-[var(--color-info)]! text-[15px]'

export function BotonOTObservacion({ t, prefijo, numero }: { t: TarjetaCatalogo; prefijo: string; numero: number }) {
  const [abierta, setAbierta] = useState(false)
  const qc = useQueryClient()
  // Solo aparece si el servidor ya tiene la función y la clave puesta: el frontend se publica antes que el reinicio.
  const activo = useQuery({ queryKey: ['ot-packing-activo'], queryFn: api.miUsuario, staleTime: 5 * 60_000, retry: false }).data?.activo
  const conObservacion = t.observaciones.veredicto === 'OBSERVACION'
  // La misma lista del control de OT (una sola petición para todas las hojas del packing).
  const lista = useQuery({
    queryKey: api.CLAVE_PEDIDOS, queryFn: ({ signal }) => api.listarPedidos(false, signal),
    enabled: Boolean(activo) && conObservacion, staleTime: 60_000, retry: false,
  })
  if (!conObservacion || !activo) return null
  const packing = `${prefijo.replace(/^P/i, '')}-${numero}`
  const ultimo = lista.data?.pedidos.find((p) => p.packing === packing && p.modelo === t.modelo)
  const cerrar = () => { setAbierta(false); void qc.invalidateQueries({ queryKey: api.CLAVE_PEDIDOS }) }
  return (
    <>
      {ultimo && ultimo.estado !== 'FALLIDA' ? (
        <ResumenOT p={ultimo} onAbrir={() => setAbierta(true)} />
      ) : (
        <button type="button" className="btn-secondary visor-no-imprimir self-start text-sm" onClick={() => setAbierta(true)}>
          Crear OT en Garantías
        </button>
      )}
      {abierta && (
        <dialog
          ref={(el) => { if (!el) return; if (!el.open) el.showModal(); return () => alIrse(el) }} onClose={cerrar} aria-labelledby="ot-titulo"
          className="w-[calc(100%-2rem)] max-w-[980px] overflow-hidden rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-0 text-[var(--color-text)] shadow-2xl backdrop:bg-[rgba(42,40,35,0.45)] max-sm:m-0 max-sm:h-dvh max-sm:max-h-none max-sm:w-full max-sm:max-w-none max-sm:rounded-none max-sm:border-0"
        >
          <NuevaOT u={{ prefijo, numero, modelo: t.modelo }} revisor={t.observaciones.revisado_por} onCerrar={cerrar} />
        </dialog>
      )}
    </>
  )
}

/** En la hoja: la OT del modelo con su estado en Garantías. Anulada: tachada, y se puede pedir otra. */
function ResumenOT({ p, onAbrir }: { p: api.PedidoOT; onAbrir: () => void }) {
  const { texto, tono } = etiqueta(p)
  const anulada = p.estado === 'ANULADA'
  return (
    <div className="section-enter visor-no-imprimir flex flex-col gap-2.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
      <div className="flex items-center gap-3">
        <div className="flex min-w-0 flex-col">
          <span className={`font-serif text-lg font-semibold ${anulada ? 'text-[var(--color-text-muted)] line-through' : 'text-[var(--color-info)]'}`}>
            {p.ot ? numeroOT(p.ot) : 'OT en camino'}
          </span>
          <span className="text-xs text-[var(--color-text-muted)]">
            {anulada ? 'Anulada en Garantías: se puede pedir otra.' : `Pedida por ${p.creado_por}`}
          </span>
        </div>
        <span className="ml-auto flex-none"><StatusBadge label={texto} tone={tono} /></span>
      </div>
      {!anulada && <PasosOT p={p} />}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={`${anulada ? 'btn-primary' : 'btn-secondary'} min-h-11 text-sm`} onClick={onAbrir}>
          {anulada ? 'Crear otra OT en Garantías' : 'Ver OT'}
        </button>
        <Link to="/ot-garantias" className="min-h-11 content-center px-1 text-sm underline-offset-2 hover:underline">Ver en el control de OT →</Link>
      </div>
    </div>
  )
}

function NuevaOT({ u, revisor, onCerrar }: { u: Ubicacion; revisor?: string | null; onCerrar: () => void }) {
  const clave = ['ot-packing', u.prefijo, u.numero, u.modelo]
  const prep = useQuery({ queryKey: clave, queryFn: () => api.preparar(u.prefijo, u.numero, u.modelo) })
  const [cambiarUsuario, setCambiarUsuario] = useState(false)
  const [pedidoId, setPedidoId] = useState<number | null>(null)
  const qc = useQueryClient()
  const recargar = () => { setPedidoId(null); setCambiarUsuario(false); void qc.invalidateQueries({ queryKey: clave }) }
  const packing = `${u.prefijo.replace(/^P/i, '')}-${u.numero}`

  let contenido: ReactNode
  if (prep.isPending) contenido = <Cuerpo><p>Preparando la OT…</p></Cuerpo>
  else if (prep.isError) contenido = <Cuerpo><p role="alert" className="text-[var(--color-danger)]">{mensajeError(prep.error)}</p></Cuerpo>
  else {
    const p = prep.data
    const vigente = pedidoId ?? (p.pedido && p.pedido.estado !== 'FALLIDA' && p.pedido.estado !== 'ANULADA' ? p.pedido.id : null)
    contenido = !p.mi_usuario.activo ? <Cuerpo><p role="alert">Crear OT en Garantías no está activado en este servidor.</p></Cuerpo>
      : vigente !== null ? <EstadoPedido id={vigente} onReintentar={recargar} onCerrar={onCerrar} />
        : cambiarUsuario || p.mi_usuario.estado !== 'CONECTADO'
          ? <FormUsuario mi={p.mi_usuario} onListo={recargar} onVolver={cambiarUsuario ? () => setCambiarUsuario(false) : undefined} />
          : <FormOT u={u} p={p} onCreado={setPedidoId} onCambiarUsuario={() => setCambiarUsuario(true)} onCerrar={onCerrar} />
  }

  return (
    <div className="flex max-h-[calc(100dvh-2rem)] flex-col max-sm:h-dvh max-sm:max-h-none">
      <header className="flex items-start justify-between gap-4 border-b border-[var(--color-border)] px-6 pb-4 pt-5 max-sm:px-4">
        <div className="flex min-w-0 flex-col gap-1">
          <h2 id="ot-titulo" className="font-serif text-2xl font-semibold max-sm:text-xl text-[var(--color-info)]">Nueva Orden de Trabajo</h2>
          <p className="text-sm text-[var(--color-text-muted)]">
            Packing {packing} · Modelo {u.modelo}{revisor ? ` · desde la observación de ${revisor}` : ''}
          </p>
        </div>
        <button type="button" aria-label="Cerrar" className="btn-secondary flex w-11 shrink-0 items-center justify-center px-0" onClick={onCerrar}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </header>
      {contenido}
    </div>
  )
}

function Cuerpo({ children, centrado = false }: { children: ReactNode; centrado?: boolean }) {
  return (
    <div className={`min-h-0 flex-1 overflow-y-auto px-6 py-5 max-sm:px-4 ${centrado ? 'flex flex-col items-center gap-3 py-12 text-center' : ''}`}>
      {children}
    </div>
  )
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2.5">
      <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--color-info)]">{titulo}</h3>
      {children}
    </section>
  )
}

function Fijo({ k, v, ancho = false }: { k: string; v: string | null; ancho?: boolean }) {
  return (
    <div className={`flex min-w-0 flex-col gap-1.5 text-[13px] font-medium text-[var(--color-text-muted)] ${ancho ? 'col-span-2' : ''}`}>
      {k}
      <div title={v ?? undefined} className="min-h-10 truncate rounded-md border border-[var(--color-border)] bg-[var(--color-neutral-bg)] px-3 py-2.5 text-sm font-normal text-[var(--color-text)]">
        {v || '—'}
      </div>
    </div>
  )
}

function Pie({ children }: { children: ReactNode }) {
  return (
    <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--color-border)] bg-[var(--color-bg)] px-6 py-3.5 max-sm:px-4">
      {children}
    </footer>
  )
}

function IconoVideo() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--color-info)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="6" width="13" height="12" rx="2" /><path d="M16 10l5-3v10l-5-3z" />
    </svg>
  )
}

function FormOT({ u, p, onCreado, onCambiarUsuario, onCerrar }: {
  u: Ubicacion; p: api.PreparacionOT; onCreado: (id: number) => void; onCambiarUsuario: () => void; onCerrar: () => void
}) {
  const [codigo, setCodigo] = useState(p.codigo ?? '')
  const [cantidad, setCantidad] = useState('')
  const [problema, setProblema] = useState(p.problema)
  const [avisar, setAvisar] = useState<string[]>([])
  const [elegida, setElegida] = useState<'SF' | 'IE' | null>(null)
  // Importaciones manda; si no lo dice, la que elige la persona.
  const cliente = p.empresa ? { ruc: p.ruc, razon_social: p.razon_social } : elegida ? p.empresas?.[elegida] : null
  const confirm = useConfirm()
  const qc = useQueryClient()
  const crear = useMutation({
    mutationFn: () => api.crearOT({
      ...u, codigo: codigo.trim(), cantidad: Number(cantidad), problema, mencionados: avisar, empresa: elegida ?? undefined,
    }),
    onSuccess: ({ pedido }) => { onCreado(pedido.id); void qc.invalidateQueries({ queryKey: api.CLAVE_PEDIDOS }) },
  })

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    const ok = await confirm(
      `¿Crear la OT en Garantías? Se crea UNA OT real a tu nombre (${p.mi_usuario.usuario_garantias}) para ${cliente?.razon_social}: `
      + `código ${codigo.trim()}, cantidad ${cantidad}, collage de ${p.fotos} fotos y ${p.videos} videos.`
      + (avisar.length ? ` Les llegará un aviso a ${avisar.join(', ')}.` : ''),
      { textoConfirmar: 'Sí, crear OT', textoCancelar: 'Revisar' },
    )
    if (ok) crear.mutate()
  }

  return (
    <form className="flex min-h-0 flex-1 flex-col" onSubmit={(e) => void enviar(e)}>
      <div className="grid min-h-0 flex-1 gap-7 overflow-y-auto px-6 py-5 md:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] max-sm:px-4">
        <div className="flex min-w-0 flex-col gap-5">
          {p.pedido?.estado === 'ANULADA' && (
            <p className="rounded-md bg-[var(--color-info-bg)] px-3 py-2.5 text-sm">
              La {numeroOT(p.pedido.ot)} quedó anulada en Garantías: esta será una OT nueva.
            </p>
          )}
          {p.pedido?.estado === 'FALLIDA' && (
            <p role="alert" className="rounded-md bg-[var(--color-warning-bg)] px-3 py-2.5 text-sm">
              La vez anterior no se creó ninguna OT: {p.pedido.detalle.error}
            </p>
          )}
          {!p.empresa && p.empresas && (
            <fieldset className="flex flex-col gap-2 rounded-md bg-[var(--color-warning-bg)] px-3 py-2.5">
              <legend className="float-left mb-1 text-sm font-medium">Importaciones no dice si este packing es de SF o de IE. ¿A cuál va la OT?</legend>
              <div className="flex flex-wrap gap-2">
                {(['SF', 'IE'] as const).map((e) => (
                  <button
                    key={e} type="button" aria-pressed={elegida === e} onClick={() => setElegida(e)}
                    className={`btn-secondary min-h-11 ${elegida === e ? 'bg-[var(--color-info-bg)]' : ''}`}
                  >
                    {e} · {p.empresas![e].razon_social}
                  </button>
                ))}
              </div>
            </fieldset>
          )}
          {!p.empresa && !p.empresas && (
            <p role="alert" className="rounded-md bg-[var(--color-danger-bg)] px-3 py-2.5 text-sm text-[var(--color-danger)]">
              Importaciones no dice si este packing es de SF o de IE: no se puede crear la OT hasta que lo diga.
            </p>
          )}
          <Seccion titulo="Cliente">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <Fijo k="Fecha" v={new Date().toLocaleDateString('es-PE')} />
              <Fijo k="Estado" v="Abierto" />
              <Fijo k="Vendedor" v="Yban Cordova" />
              <Fijo k="RUC" v={cliente?.ruc ?? null} />
              <Fijo k="Razón social" v={cliente?.razon_social ?? null} ancho />
            </div>
          </Seccion>
          <Seccion titulo="Producto">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <label className="flex min-w-0 flex-col gap-1.5 text-[13px] font-medium text-[var(--color-text-muted)]">Código
                <input className={EDITABLE} required pattern="[0-9A-Za-z\-]{1,30}" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
              </label>
              <label className="flex min-w-0 flex-col gap-1.5 text-[13px] font-medium text-[var(--color-text-muted)]">Cantidad
                <input className={EDITABLE} required type="number" min={1} max={99999} inputMode="numeric" placeholder="0"
                  value={cantidad} onChange={(e) => setCantidad(e.target.value)} />
              </label>
              <Fijo k="Descripción" v={p.descripcion} ancho />
            </div>
          </Seccion>
          <label className="flex flex-col gap-1.5 text-[13px] font-medium text-[var(--color-text-muted)]">Problema
            <span className="text-xs font-normal">Garantías lo guarda como «Packing {p.packing}: …»</span>
            <textarea className={`${EDITABLE} min-h-28 leading-relaxed`} required maxLength={1450}
              value={problema} onChange={(e) => setProblema(e.target.value)} />
          </label>
          {p.mencionables && p.mencionables.length > 0 && (
            <Mencionar personas={p.mencionables} elegidas={avisar} onCambiar={setAvisar} />
          )}
        </div>
        <Seccion titulo="Evidencia">
          <figure className="flex flex-col gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5">
            {p.fotos > 0 ? (
              <img src={api.urlCollage(u.prefijo, u.numero, u.modelo)} alt={`Collage de las ${p.fotos} fotos de evidencia`}
                className="w-full rounded" />
            ) : <p className="py-6 text-center text-sm text-[var(--color-text-muted)]">La observación no tiene fotos.</p>}
            <figcaption className="text-[13px] text-[var(--color-text-muted)]">Imagen Antes 1 · collage de {p.fotos} fotos</figcaption>
          </figure>
          {p.videos > 0 ? (
            <ul className="flex flex-col gap-1.5">
              {Array.from({ length: p.videos }, (_, i) => (
                <li key={i} className="flex items-center gap-2.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5 text-sm">
                  <IconoVideo />Video {i + 1}
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-[var(--color-text-muted)]">Sin videos.</p>}
          {p.videos > 10 && <p role="alert" className="text-sm text-[var(--color-danger)]">Garantías acepta hasta 10 videos por OT.</p>}
        </Seccion>
      </div>
      {crear.isError && <p role="alert" className="px-6 pb-2 text-sm text-[var(--color-danger)] max-sm:px-4">{mensajeError(crear.error)}</p>}
      <Pie>
        <p className="text-sm text-[var(--color-text-muted)]">
          Se crea a tu nombre en Garantías: <b className="text-[var(--color-text)]">{p.mi_usuario.usuario_garantias}</b> ·{' '}
          <button type="button" className="underline" onClick={onCambiarUsuario}>cambiar</button>
        </p>
        <div className="flex gap-2.5 max-sm:w-full">
          <button type="button" className="btn-secondary max-sm:flex-1" onClick={onCerrar}>Cancelar</button>
          <button type="submit" className="btn-primary max-sm:flex-[2]" disabled={crear.isPending || !cliente}>
            {crear.isPending ? 'Enviando…' : 'Crear OT'}
          </button>
        </div>
      </Pie>
    </form>
  )
}

/** Como el @ de WhatsApp: a quien se marca le llega un aviso (campana y celular) cuando la OT queda creada. */
function Mencionar({ personas, elegidas, onCambiar }: { personas: string[]; elegidas: string[]; onCambiar: (p: string[]) => void }) {
  const alternar = (n: string) => onCambiar(elegidas.includes(n) ? elegidas.filter((e) => e !== n) : [...elegidas, n])
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="text-[13px] font-medium text-[var(--color-text-muted)]">Mencionar a</legend>
      <span className="text-xs text-[var(--color-text-muted)]">Les llega un aviso cuando la OT quede creada, para no perderla de vista.</span>
      <div className="mt-1 flex flex-wrap gap-1.5">
        {personas.map((n) => {
          const marcada = elegidas.includes(n)
          return (
            <button key={n} type="button" aria-pressed={marcada} disabled={!marcada && elegidas.length >= 10}
              className={`${marcada ? 'btn-primary' : 'btn-secondary'} px-3 py-1 text-sm`} onClick={() => alternar(n)}>
              @{n}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

function EstadoPedido({ id, onReintentar, onCerrar }: { id: number; onReintentar: () => void; onCerrar: () => void }) {
  const q = useQuery({
    queryKey: ['ot-packing-pedido', id], queryFn: () => api.pedido(id),
    refetchInterval: (query) => (query.state.data?.estado === 'ENVIANDO' ? 3000 : false),
  })
  if (q.isPending) return <Cuerpo centrado><p>Consultando la OT…</p></Cuerpo>
  if (q.isError) return <Cuerpo centrado><p role="alert" className="text-[var(--color-danger)]">{mensajeError(q.error)}</p></Cuerpo>
  const p = q.data
  const avisos = p.detalle.avisos ?? []
  const volver = <button type="button" className="btn-secondary" onClick={onCerrar}>Volver a la hoja</button>
  switch (p.estado) {
    case 'ENVIANDO':
      return (
        <Cuerpo centrado>
          <p role="status" className="max-w-md">Creando la OT en Garantías con el usuario <b>{p.usuario_garantias}</b>… Con videos puede tardar unos minutos; puedes cerrar esta ventana.</p>
          {volver}
        </Cuerpo>
      )
    case 'CREADA':
      return (
        <Cuerpo centrado>
          <span className="flex size-14 items-center justify-center rounded-full bg-[var(--color-success-bg)]">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="var(--color-success)" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg>
          </span>
          <p role="status" className="font-serif text-4xl font-semibold text-[var(--color-info)]">{numeroOT(p.ot)}</p>
          <p className="text-[15px]">
            Creada en Garantías a nombre de <b>{p.usuario_garantias}</b>.{' '}
            {p.detalle.collage_subido ? 'Collage' : 'Sin collage'} y {p.detalle.videos_enviados ?? 0} videos subidos.
          </p>
          {p.mencionados && p.mencionados.length > 0 && (
            <p className="text-sm text-[var(--color-text-muted)]">Avisamos a {p.mencionados.map((n) => `@${n}`).join(', ')}.</p>
          )}
          {p.estado_garantias && (
            <div className="w-full max-w-sm text-left"><PasosOT p={p} /></div>
          )}
          {avisos.map((a) => <p key={a} role="alert" className="max-w-md text-sm text-[var(--color-danger)]">{a}</p>)}
          {volver}
        </Cuerpo>
      )
    case 'FALLIDA':
      return (
        <Cuerpo centrado>
          <p role="alert" className="max-w-md">No se creó ninguna OT: {p.detalle.error}</p>
          <button type="button" className="btn-primary" onClick={onReintentar}>Corregir y volver a intentar</button>
        </Cuerpo>
      )
    case 'ANULADA':
      return (
        <Cuerpo centrado>
          <p role="status" className="max-w-md">La {numeroOT(p.ot)} quedó anulada en Garantías. Se puede pedir otra para este modelo.</p>
          <button type="button" className="btn-primary" onClick={onReintentar}>Crear otra OT</button>
        </Cuerpo>
      )
    case 'INCIERTA':
      return (
        <Cuerpo centrado>
          <p role="alert" className="max-w-md rounded-md bg-[var(--color-warning-bg)] px-4 py-3">
            {p.detalle.error ?? 'No se sabe si Garantías creó la OT.'} GTG no pedirá otra OT para este modelo.
          </p>
          {volver}
        </Cuerpo>
      )
  }
}

export function FormUsuario({ mi, onListo, onVolver, ayuda = 'La OT queda a tu nombre en Garantías. Se prueba entrando una vez y la contraseña se guarda cifrada.' }: {
  mi: api.MiUsuarioGarantias; onListo: () => void; onVolver?: () => void; ayuda?: string
}) {
  const [usuario, setUsuario] = useState(mi.usuario_garantias ?? '')
  const [clave, setClave] = useState('')
  const guardar = useMutation({ mutationFn: () => api.guardarMiUsuario(usuario.trim(), clave), onSuccess: onListo })
  const quitar = useMutation({ mutationFn: api.quitarMiUsuario, onSuccess: onListo })

  return (
    <Cuerpo>
      <form className="mx-auto flex max-w-md flex-col gap-4" onSubmit={(e) => { e.preventDefault(); guardar.mutate() }}>
        <Seccion titulo="Tu usuario de Garantías">
          <p className="text-sm">
            {mi.estado === 'RECHAZADA'
              ? 'Garantías ya no acepta la contraseña guardada: escríbela de nuevo.'
              : ayuda}
          </p>
        </Seccion>
        <label className="flex flex-col gap-1.5 text-[13px] font-medium text-[var(--color-text-muted)]">Usuario
          <input className={EDITABLE} required autoComplete="off" value={usuario} onChange={(e) => setUsuario(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1.5 text-[13px] font-medium text-[var(--color-text-muted)]">Contraseña
          <input className={EDITABLE} required type="password" autoComplete="off" value={clave} onChange={(e) => setClave(e.target.value)} />
        </label>
        {(guardar.isError || quitar.isError) && (
          <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeError(guardar.error ?? quitar.error)}</p>
        )}
        <div className="flex flex-wrap gap-2.5">
          <button type="submit" className="btn-primary" disabled={guardar.isPending}>{guardar.isPending ? 'Probando…' : 'Probar y guardar'}</button>
          {onVolver && <button type="button" className="btn-secondary" onClick={onVolver}>Volver</button>}
          {mi.configurado && (
            <button type="button" className="btn-secondary" disabled={quitar.isPending} onClick={() => quitar.mutate()}>Quitar mi usuario</button>
          )}
        </div>
      </form>
    </Cuerpo>
  )
}
