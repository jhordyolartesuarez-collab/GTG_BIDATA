import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import * as api from '../../api/togroupPipeline'
import { fotoOriginalUrl, miniaturaUrl } from '../../api/fotosFuentes'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { VisorImagen, type ItemVisor } from '../../components/images/VisorImagen'
import { buildCreateFromZkUrl } from '../../utils/productRoutes'
import { AuditoriaForm } from './AuditoriaForm'
import {
  capturaDe, CLASE_FOTOS, CLAVE_GUARDAR, claveBorrador, escogidas, GRUPOS, guardarBorrador, leerBorrador, loQueFalta, PDF,
  textoEnIa, vacio, type Textos,
} from './otrasMarcas'
import { Miniatura, PackingAnterior, VistaPrevia } from './OtrasMarcasVentanas'
import { mapearTogroupItemAGrilla } from './togroupToGrid'
import { Celda, TONOS, useNombreIa } from './togroupPipelineShared'
import { useEnviarAGrilla } from './useEnviarAGrilla'
import type {
  CopilotStatus, OtrasMarcasCambios, OtrasMarcasDetalle, OtrasMarcasFoto, OtrasMarcasGrupo, OtrasMarcasModelo, OtrasMarcasPacking,
  OtrasMarcasTraer, TogroupBatchItem,
} from '../../types/api'

const itemVisor = (modelo: string, tipo: OtrasMarcasGrupo, f: OtrasMarcasFoto): ItemVisor => ({
  src: fotoOriginalUrl(capturaDe(f.packing_id), modelo, tipo, f.indice, f.v),
  srcInicial: miniaturaUrl(capturaDe(f.packing_id), modelo, tipo, f.indice, f.v, true),
})

/** Un modelo: nota, fotos, peso y medida; o la ficha que devolvió la IA. */
export function OtrasMarcasModeloPanel({ packing, info, estadoIa, onVolver }: {
  packing: OtrasMarcasPacking
  info: OtrasMarcasModelo
  estadoIa: CopilotStatus | undefined
  /** Solo en el celular, donde la lista y el detalle se ven por separado. */
  onVolver?: () => void
}) {
  const { modelo, estado } = info
  const ia = useNombreIa()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const clave = claveBorrador(packing.packing_id, modelo)
  const detalleKey = ['otras-marcas', 'detalle', packing.packing_id, modelo]
  const listaKey = ['otras-marcas', 'lista', packing.packing_id]

  // ponytail: gana el último guardado, también para un borrador recuperado; si dos personas
  // escriben a la vez la nota del mismo modelo hará falta una versión por fila.
  const [local, setLocal] = useState<Textos>(() => leerBorrador(clave))
  const [editar, setEditar] = useState(false)
  const [ventana, setVentana] = useState<'anterior' | 'previa' | null>(null)
  const [visor, setVisor] = useState<{ items: ItemVisor[]; inicio: number } | null>(null)

  const detalle = useQuery({
    queryKey: detalleKey,
    queryFn: ({ signal }) => api.otrasMarcasDetalle(packing, modelo, signal),
  })
  // Un guardado a la vez por modelo (`scope`): dos toques seguidos nunca llegan al revés.
  const guardar = useMutation({
    scope: { id: clave },
    mutationKey: CLAVE_GUARDAR,
    mutationFn: (c: OtrasMarcasCambios) => api.otrasMarcasGuardar(packing, modelo, c),
    onSuccess: (_r, { nota, peso, medida }) => {
      const textos = Object.fromEntries(Object.entries({ nota, peso, medida }).filter(([, v]) => v !== undefined)) as Textos
      qc.setQueryData<OtrasMarcasDetalle>(detalleKey, (d) => d && { ...d, ...textos })
      // Lo que se siguió escribiendo mientras se guardaba queda pendiente.
      setLocal((t) => Object.fromEntries(
        Object.entries(t).filter(([k, v]) => textos[k as keyof Textos] !== v)) as Textos)
      qc.invalidateQueries({ queryKey: listaKey })
    },
    onError: () => qc.invalidateQueries({ queryKey: detalleKey }),
  })
  const guardarTextos = guardar.mutate
  useEffect(() => {
    guardarBorrador(clave, local)
    if (vacio(local)) return
    const t = setTimeout(() => guardarTextos(local), 800)
    return () => clearTimeout(t)
  }, [clave, local, guardarTextos])

  const enviar = useMutation({
    mutationFn: async () => {
      await guardar.mutateAsync(local) // espera también a las fotos que se estén guardando
      return api.otrasMarcasEnviar(packing, [modelo])
    },
    onSuccess: async (r) => {
      // La lista primero: si no, se vería un instante la ficha anterior.
      await qc.invalidateQueries({ queryKey: listaKey })
      if (r.enviados > 0) {
        setVentana(null)
        setEditar(false)
      }
    },
    onError: () => qc.invalidateQueries({ queryKey: ['otras-marcas'] }),
  })
  const traer = useMutation({
    mutationFn: async (body: OtrasMarcasTraer) => {
      await guardar.mutateAsync(local)
      return api.otrasMarcasTraer(packing, modelo, body)
    },
    onSuccess: (d) => {
      qc.setQueryData(detalleKey, d)
      qc.invalidateQueries({ queryKey: listaKey })
      setVentana(null)
    },
  })

  const conResultado = (estado === 'LISTA' || estado === 'DECIDE') && info.batch_id !== null
  const lote = useQuery({
    queryKey: ['togroup-pipeline-batch', info.batch_id],
    queryFn: ({ signal }) => api.estado(info.batch_id!, signal),
    enabled: conResultado,
    refetchOnMount: 'always',
  })
  const refrescarLote = lote.refetch
  useEffect(() => {
    if (conResultado) void refrescarLote()
  }, [conResultado, estado, refrescarLote])
  const item = lote.data?.items.find((it) => it.codigo_ingresado === modelo.replaceAll('∕', '/'))
  const enviarAGrilla = useEnviarAGrilla()

  const d = detalle.data
  const viendoFicha = conResultado && !editar
  const cabecera = (
    <section className="card-surface space-y-3">
      {onVolver && <button type="button" className="btn-secondary" onClick={onVolver}>← Lista</button>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{modelo}</h2>
          <p className="text-sm text-[var(--color-text-muted)]">
            {[info.descripcion, info.marca].filter(Boolean).join(' · ')}
          </p>
        </div>
        {d && !viendoFicha && (d.anteriores.length > 0 ? (
          <button type="button" className="btn-secondary" onClick={() => { traer.reset(); setVentana('anterior') }}>
            Usar un packing anterior
          </button>
        ) : <span className="text-sm text-[var(--color-text-muted)]">Primera vez que llega</span>)}
      </div>
    </section>
  )

  if (viendoFicha) {
    return (
      <div className="space-y-4">
        {cabecera}
        {lote.isLoading && <LoadingBlock label="Cargando la ficha…" />}
        {lote.isError && <ErrorBanner error={lote.error} onRetry={() => lote.refetch()} />}
        {item?.estado === 'ESPERANDO_AUDITORIA' && (
          <section className="card-surface space-y-3 text-sm">
            <h3 className="font-semibold">Decide tú</h3>
            <p className="text-[var(--color-text-muted)]">
              {ia} encontró datos que no coinciden y espera tu respuesta para seguir con esta ficha.
              {estadoIa?.reservado_para_codigo && ' Mientras tanto no hace otras.'}
            </p>
            <table className="w-full"><tbody><AuditoriaForm batchId={info.batch_id!} item={item} /></tbody></table>
          </section>
        )}
        {item?.estado === 'LISTA_PARA_REANUDAR' && <LoadingBlock label="Respuesta enviada…" />}
        {item?.estado === 'LISTO' && (
          <>
            <Resultado item={item} />
            <section className="card-surface flex flex-wrap items-center justify-between gap-3">
              <button type="button" className="btn-secondary" onClick={() => setEditar(true)}>Cambiar nota o fotos</button>
              <button
                type="button" className="btn-primary" aria-busy={enviarAGrilla.isPending} disabled={enviarAGrilla.isPending}
                onClick={() => enviarAGrilla.mutate([item], {
                  // No está en la base: se da de alta, con todo lo de la IA ya puesto.
                  onSuccess: (r) => { if (r.sinCargar.length > 0) navigate(buildCreateFromZkUrl(r.sinCargar)) },
                })}
              >
                {info.motivo === 'NO_ESTA' ? 'Dar de alta' : 'Enviar a grilla'}
              </button>
            </section>
            {enviarAGrilla.isError && <ErrorBanner error={enviarAGrilla.error} />}
          </>
        )}
      </div>
    )
  }

  if (!d) {
    return (
      <div className="space-y-4">
        {cabecera}
        {detalle.isError
          ? <ErrorBanner error={detalle.error} onRetry={() => detalle.refetch()} />
          : <LoadingBlock label="Cargando fotos y nota…" />}
      </div>
    )
  }

  const textos = { nota: local.nota ?? d.nota, peso: local.peso ?? d.peso, medida: local.medida ?? d.medida }
  const escribir = (campo: keyof Textos) => (e: { target: { value: string } }) =>
    setLocal((t) => ({ ...t, [campo]: e.target.value }))
  const guardarYa = () => { if (!vacio(local)) guardarTextos(local) }
  const marcar = (tipo: OtrasMarcasGrupo, f: (foto: OtrasMarcasFoto) => boolean) => {
    const fotos = d.grupos[tipo].map((foto) => ({ ...foto, escogida: f(foto) }))
    void qc.cancelQueries({ queryKey: detalleKey })
    qc.setQueryData<OtrasMarcasDetalle>(detalleKey, { ...d, grupos: { ...d.grupos, [tipo]: fotos } })
    guardar.mutate({
      fotos: { [tipo]: fotos.filter((foto) => foto.escogida).map((foto) => ({ p: foto.packing_id, v: foto.v })) },
    })
  }
  const faltan = loQueFalta(textos.nota, d)
  const total = GRUPOS.reduce((n, g) => n + escogidas(d, g.tipo).length, 0)
  const prestados = [...new Set(GRUPOS.flatMap((g) => escogidas(d, g.tipo)).map((f) => f.packing_id))]
    .filter((p) => p !== d.packing_id)

  return (
    <div className="space-y-4">
      {cabecera}
      {prestados.length > 0 && (
        <p className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${TONOS.info}`}>
          Fotos traídas de {prestados.join(', ')}
        </p>
      )}
      {estado === 'ERROR' && (
        <p role="alert" className={`rounded-md border p-3 text-sm ${TONOS.danger}`}>
          {ia} no pudo hacer esta ficha{info.error ? `: ${info.error}` : '.'} Revisa los datos y vuelve a enviarla.
        </p>
      )}

      <section className="card-surface space-y-2">
        <label htmlFor="otras-nota" className="block font-semibold">Nota</label>
        <p className="text-sm text-[var(--color-text-muted)]">
          Pega todo lo que encuentres, en cualquier orden. La IA lo separa.
        </p>
        <textarea
          id="otras-nota" rows={7} maxLength={20000} className="input-field w-full" value={textos.nota}
          placeholder="220v, 800w, mandril 13mm, trae 1 llave…" onChange={escribir('nota')} onBlur={guardarYa}
        />
        <p className="text-sm text-[var(--color-text-muted)]" role="status">
          {guardar.isPending ? 'Guardando…' : guardar.isError ? (
            <span className="text-[var(--color-danger)]">
              No se guardó. {!vacio(local) && <button type="button" className="underline" onClick={guardarYa}>Reintentar</button>}
            </span>
          ) : guardar.isSuccess && vacio(local) ? 'Guardado ✓' : 'Se guarda solo'}
        </p>
      </section>

      {GRUPOS.map(({ tipo, nombre }) => {
        const fotos = d.grupos[tipo]
        const conFoto = fotos.filter((f) => f.v !== PDF)
        return (
          <section key={tipo} className="card-surface space-y-3" aria-label={nombre}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">
                {nombre}{' '}
                <span className="text-sm font-normal text-[var(--color-text-muted)]">
                  {escogidas(d, tipo).length} de {fotos.length}
                </span>
              </h3>
              {fotos.length > 0 && (
                <span className="flex gap-2">
                  <button type="button" className="btn-secondary" aria-label={`${nombre}: todas`} onClick={() => marcar(tipo, () => true)}>
                    Todas
                  </button>
                  <button type="button" className="btn-secondary" aria-label={`${nombre}: ninguna`} onClick={() => marcar(tipo, () => false)}>
                    Ninguna
                  </button>
                </span>
              )}
            </div>
            {fotos.length === 0 && (
              <p className="text-sm text-[var(--color-text-muted)]">
                CCA no tomó fotos de {nombre.toLowerCase()} en este packing.
              </p>
            )}
            <div className={CLASE_FOTOS}>
              {fotos.map((f, i) => (
                <div key={`${f.packing_id}:${f.v}`} className="relative">
                  <button
                    type="button" aria-pressed={f.escogida}
                    aria-label={`${nombre} ${i + 1}${f.packing_id === d.packing_id ? '' : ` de ${f.packing_id}`}`}
                    onClick={() => marcar(tipo, (x) => (x === f ? !x.escogida : x.escogida))}
                    className={`relative block aspect-square w-full overflow-hidden rounded-md border-2 bg-[var(--color-neutral-bg)] ${f.escogida
                      ? 'border-[var(--color-info)]' : 'border-[var(--color-border)] opacity-60'}`}
                  >
                    <Miniatura modelo={modelo} tipo={tipo} f={f} propio={d.packing_id} />
                    {f.escogida && (
                      <span
                        aria-hidden="true"
                        className="absolute right-1 top-1 grid h-6 w-6 place-items-center rounded-full bg-[var(--color-info)] text-sm font-bold text-[var(--color-surface)]"
                      >✓</span>
                    )}
                  </button>
                  {f.v !== PDF && (
                    <button
                      type="button" aria-label={`Ampliar ${nombre} ${i + 1}`}
                      className="absolute left-1 top-1 grid h-9 w-9 place-items-center rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] text-sm"
                      onClick={() => setVisor({ items: conFoto.map((x) => itemVisor(modelo, tipo, x)), inicio: conFoto.indexOf(f) })}
                    >🔍</button>
                  )}
                </div>
              ))}
            </div>
          </section>
        )
      })}

      <section className="card-surface space-y-2">
        <h3 className="font-semibold">Peso y medida</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="text-sm">
            Peso (kg)
            <input
              className="input-field w-full" maxLength={60} placeholder="Sin medir" value={textos.peso}
              onChange={escribir('peso')} onBlur={guardarYa}
            />
          </label>
          <label className="text-sm">
            Medida (cm)
            <input
              className="input-field w-full" maxLength={60} placeholder="Largo x ancho x alto" value={textos.medida}
              onChange={escribir('medida')} onBlur={guardarYa}
            />
          </label>
        </div>
        <p className="text-sm text-[var(--color-text-muted)]">
          {d.medido_por_cca.peso || d.medido_por_cca.medida
            ? 'Lo que midió CCA. Puedes corregirlo.' : 'CCA no lo midió. Escríbelo aquí o en la nota.'}
        </p>
      </section>

      <section className="card-surface sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3">
        <span className="text-sm">
          {faltan.length > 0 ? (
            <span className={`inline-block rounded-2xl border px-2 py-0.5 text-xs font-medium ${TONOS.warning}`}>Falta {faltan.join(' y ')}</span>
          ) : `${total} ${total === 1 ? 'foto escogida' : 'fotos escogidas'}`}
        </span>
        {estado === 'EN_IA' ? (
          <span role="status" className={`rounded-2xl border px-2 py-0.5 text-sm font-medium ${TONOS.info}`}>
            {textoEnIa(info, ia, estadoIa)}
          </span>
        ) : (
          <span className="flex flex-wrap gap-2">
            {conResultado && <button type="button" className="btn-secondary" onClick={() => setEditar(false)}>Volver a la ficha</button>}
            <button type="button" className="btn-primary" onClick={() => { enviar.reset(); setVentana('previa') }}>
              Ver vista previa
            </button>
          </span>
        )}
      </section>

      {ventana === 'previa' && (
        <VistaPrevia
          d={d} textos={textos} faltan={faltan} ia={ia} enviando={enviar.isPending} onCerrar={() => setVentana(null)}
          onEnviar={() => enviar.mutate()}
          error={enviar.error ?? (enviar.data?.enviados === 0 ? new Error(enviar.data.omitidos.map((o) => o.motivo).join(' ')) : null)}
        />
      )}
      {ventana === 'anterior' && (
        <PackingAnterior
          d={d} tengoNota={textos.nota.trim() !== ''} ocupado={traer.isPending} error={traer.error}
          onCerrar={() => setVentana(null)} onUsar={(body) => traer.mutate(body)}
        />
      )}
      {visor && <VisorImagen items={visor.items} inicio={visor.inicio} onCerrar={() => setVisor(null)} />}
    </div>
  )
}

/** Lo mismo que se cargará en la grilla, para revisarlo antes. */
function Resultado({ item }: { item: TogroupBatchItem }) {
  const c = mapearTogroupItemAGrilla(item)
  const pares = (campo: string, valor: string): [string, string | null][] =>
    Array.from({ length: 31 }, (_, i) => i + 1).filter((n) => c[`${campo}${n}`])
      .map((n) => [c[`${campo}${n}`], c[`${valor}${n}`]])
  const tablas: { titulo: string; filas: [string, string | null][] }[] = [
    { titulo: 'Campo y valor', filas: pares('campo', 'valor') },
    { titulo: 'Características', filas: pares('carac', 'valorpunto') },
    {
      titulo: 'Textos',
      filas: [['Aplicación', item.aplicacion], ['Recomendación', item.recomendacion], ['Observación', item.observacion]],
    },
  ]
  return (
    <>
      {tablas.map((t) => (
        <section key={t.titulo} className="card-surface space-y-2" aria-label={t.titulo}>
          <h3 className="font-semibold">{t.titulo}</h3>
          <table className="w-full text-sm">
            <tbody>
              {t.filas.map(([campo, valor], i) => (
                <tr key={i} className="border-b border-[var(--color-border)] align-top">
                  <th scope="row" className="py-1.5 pr-3 text-left font-medium text-[var(--color-text-muted)]">{campo}</th>
                  <td className="py-1.5"><Celda texto={valor} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </>
  )
}
