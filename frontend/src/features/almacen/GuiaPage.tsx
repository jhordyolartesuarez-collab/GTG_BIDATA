// Guía de repuestos (2026-12-01, docs/ALMACEN_REPUESTOS.md): la hoja que el almacén llenaba a mano,
// ahora desde el kardex. RUC/DNI, razón social y técnico los trae Garantías con TU usuario (el mismo
// de «OT en Garantías»): se entra una vez y queda guardado. La tabla es exactamente lo que sale en el
// Excel (mismas columnas y colores); quitar una fila solo la saca del Excel, nunca toca el kardex.
import { useMemo, useState } from 'react'
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import * as ot from '../../api/otPacking'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { FormUsuario } from '../ot-garantias/BotonOTObservacion'
import { hoy, usePersistente } from './comun'

const TROZO = 8 // referencias por pedido: el proxy de Netlify corta a ~26 s
const ORO = '#FFE699' // colores de la plantilla
const AMARILLO = '#FFFF00'
const COLUMNAS = ['N°', 'FECHA', 'CODIGO', 'DESCRIPCION', 'CANTIDAD', 'TK / OT / PROFORMA', 'RUC / DNI', 'RAZON SOCIAL',
  'SALIDA', 'MOTIVO', 'A SOLICITUD', 'TECNICO', 'NOTA']

/** Como la plantilla: el TK va solo con su número; OT y PR con su prefijo. */
const refTexto = (r: string | null) => (r?.startsWith('TK') ? r.slice(2) : r ?? '')
const fechaCorta = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`

export function GuiaPage() {
  useDocumentTitle('Guía de repuestos')
  const qc = useQueryClient()
  const [desde, setDesde] = usePersistente('almacen.guia.desde', hoy().slice(0, 8) + '01')
  const [hasta, setHasta] = usePersistente('almacen.guia.hasta', hoy())
  const [tecnicoDefecto, setTecnicoDefecto] = usePersistente('almacen.guia.tecnico', '')
  const [conSinSku, setConSinSku] = usePersistente('almacen.guia.sin-sku', false)
  const [quitadas, setQuitadas] = useState<Set<number>>(new Set())
  const [cambiarUsuario, setCambiarUsuario] = useState(false)

  const cat = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })
  const esAlmacen = Boolean(cat.data?.es_almacen)
  const guia = useQuery({
    queryKey: ['almacen', 'guia', desde, hasta],
    queryFn: ({ signal }) => api.listarGuia(desde, hasta, signal),
    enabled: esAlmacen && Boolean(desde && hasta),
  })
  const mi = useQuery({ queryKey: ['ot-packing-mi-usuario'], queryFn: ot.miUsuario, retry: false })
  const conectado = Boolean(mi.data?.activo && mi.data.estado === 'CONECTADO') && !cambiarUsuario

  const todas = useMemo(() => guia.data?.filas ?? [], [guia.data])
  const sinSku = todas.filter((f) => !f.sku).length
  const filas = useMemo(() => todas.filter((f) => conSinSku || f.sku), [todas, conSinSku])
  const trozos = useMemo(() => {
    const refs = [...new Set(filas.map((f) => f.referencia).filter((r): r is string => Boolean(r)))].sort()
    return Array.from({ length: Math.ceil(refs.length / TROZO) }, (_, i) => refs.slice(i * TROZO, (i + 1) * TROZO))
  }, [filas])
  const clientes = useQueries({
    queries: trozos.map((t) => ({
      queryKey: ['almacen', 'guia-garantias', ...t],
      queryFn: () => api.clientesGarantias(t),
      enabled: conectado,
      staleTime: 10 * 60_000,
      retry: false,
    })),
  })
  const datos: Record<string, api.ClienteGarantias | null> = Object.assign({}, ...clientes.map((c) => c.data?.datos ?? {}))
  const leyendo = conectado ? clientes.filter((c) => c.isFetching).length : 0
  const errorGarantias = clientes.find((c) => c.error)?.error

  const completas = filas.map((f) => {
    const c = f.referencia ? datos[f.referencia] : undefined
    return { ...f, documento: c?.documento ?? '', razon_social: c?.razon_social ?? '',
      tecnico: c?.tecnico || tecnicoDefecto.trim(), noExiste: c === null, pendiente: Boolean(f.referencia) && c === undefined && leyendo > 0 }
  })
  const marcadas = completas.filter((f) => !quitadas.has(f.id))

  const excel = useMutation({
    mutationFn: () => api.descargarGuia(marcadas.map((f) => ({
      fecha: f.fecha, codigo: f.codigo, descripcion: f.descripcion ?? '', cantidad: f.cantidad, referencia: f.referencia,
      documento: f.documento, razon_social: f.razon_social, salida: f.salida, motivo: f.motivo,
      solicitante: f.solicitante ?? '', tecnico: f.tecnico, nota: f.nota,
    }))),
  })
  const alternar = (id: number) => setQuitadas((prev) => {
    const nuevo = new Set(prev)
    if (!nuevo.delete(id)) nuevo.add(id)
    return nuevo
  })
  const usuarioListo = () => {
    setCambiarUsuario(false)
    void qc.invalidateQueries({ queryKey: ['ot-packing-mi-usuario'] })
    void qc.invalidateQueries({ queryKey: ['almacen', 'guia-garantias'] })
  }

  if (cat.isLoading) return <div className="page-shell"><LoadingBlock /></div>
  if (!esAlmacen) {
    return (
      <div className="page-shell">
        <h1 className="page-title">Guía de repuestos</h1>
        <EmptyState title="Es del encargado del almacén" description="La guía la exporta quien registra el kardex (permiso del almacén)." />
      </div>
    )
  }

  return (
    <div className="page-shell flex flex-col gap-4">
      <div>
        <h1 className="page-title">Guía de repuestos</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Las salidas del kardex en la plantilla de la guía. Lo que ves en la tabla es lo que sale en el Excel.
        </p>
      </div>

      <section className="card-surface flex flex-wrap items-end gap-3 p-3">
        <label className="flex flex-col gap-1 text-xs">Desde
          <input type="date" className="input-field" value={desde} max={hasta} onChange={(e) => setDesde(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs">Hasta
          <input type="date" className="input-field" value={hasta} min={desde} max={hoy()} onChange={(e) => setHasta(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs">Técnico si Garantías no lo tiene
          <input className="input-field" placeholder="Ej. JACINTO" value={tecnicoDefecto} onChange={(e) => setTecnicoDefecto(e.target.value.toUpperCase())} />
        </label>
        <label className="flex items-center gap-2 self-center text-sm">
          <input type="checkbox" checked={conSinSku} onChange={(e) => setConSinSku(e.target.checked)} />
          Incluir repuestos sin SKU{sinSku ? ` (${sinSku})` : ''}
        </label>
        <button type="button" className="btn-primary ml-auto" disabled={!marcadas.length || excel.isPending || leyendo > 0}
          onClick={() => excel.mutate()}>
          {excel.isPending ? 'Preparando Excel…' : leyendo ? 'Leyendo Garantías…' : `Descargar Excel (${marcadas.length})`}
        </button>
      </section>
      {excel.isError && <ErrorBanner error={excel.error} />}

      {mi.data && !mi.data.activo ? (
        <p role="status" className="card-surface p-3 text-sm">
          Garantías no está activado en este servidor: RUC/DNI, razón social y técnico quedan vacíos.
        </p>
      ) : mi.data && !conectado ? (
        <div className="card-surface">
          <FormUsuario mi={mi.data} onListo={usuarioListo} onVolver={cambiarUsuario ? () => setCambiarUsuario(false) : undefined}
            ayuda="Con tu usuario de Garantías se traen RUC/DNI, razón social y técnico de cada TK, OT o proforma. Se prueba entrando una vez y la contraseña se guarda cifrada (es el mismo de «OT en Garantías»)." />
        </div>
      ) : mi.data ? (
        <p className="text-xs text-[var(--color-text-muted)]">
          {leyendo ? `Leyendo Garantías (${clientes.length - leyendo} de ${clientes.length})… ` : 'Datos del cliente leídos de Garantías '}
          con tu usuario <b>{mi.data.usuario_garantias}</b> ·{' '}
          <button type="button" className="underline" onClick={() => setCambiarUsuario(true)}>cambiar</button>
        </p>
      ) : null}
      {errorGarantias && <ErrorBanner error={errorGarantias} onRetry={() => void qc.invalidateQueries({ queryKey: ['almacen', 'guia-garantias'] })} />}

      {guia.isLoading ? <LoadingBlock /> : guia.isError ? <ErrorBanner error={guia.error} onRetry={() => void guia.refetch()} /> : !filas.length ? (
        <EmptyState title="Sin salidas en esas fechas"
          description={sinSku ? `Hay ${sinSku} salidas de repuestos sin SKU: marca «Incluir repuestos sin SKU» para verlas.` : 'Solo salen las salidas registradas en el kardex (las anuladas no).'} />
      ) : (
        <>
          <p className="text-xs text-[var(--color-text-muted)]">
            {filas.length} salidas · {marcadas.length} en el Excel{!conSinSku && sinSku ? ` · ${sinSku} sin SKU ocultas` : ''}. Desmarca las que no van; no se borra nada del kardex.
          </p>
          <div className="table-shell overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr>
                  <th className="p-2"><span className="sr-only">Incluir</span></th>
                  {COLUMNAS.map((c) => (
                    <th key={c} className="whitespace-nowrap border border-black/40 p-2 text-center font-bold text-black"
                      style={{ background: c === 'NOTA' ? undefined : c.startsWith('TK') ? AMARILLO : ORO }}>
                      {c === 'NOTA' ? '' : c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {completas.map((f) => {
                  const fuera = quitadas.has(f.id)
                  const n = fuera ? '—' : marcadas.indexOf(f) + 1
                  const cliente = f.pendiente ? '…' : f.noExiste ? 'No existe en Garantías' : null
                  return (
                    <tr key={f.id} className={`border-t border-[var(--color-border)] text-center ${fuera ? 'opacity-40 line-through' : ''}`}>
                      <td className="p-2">
                        <input type="checkbox" aria-label={`Incluir ${f.codigo} del ${f.fecha}`} checked={!fuera} onChange={() => alternar(f.id)} />
                      </td>
                      <td className="p-2">{n}</td>
                      <td className="whitespace-nowrap p-2">{fechaCorta(f.fecha)}</td>
                      <td className="p-2">{f.codigo}</td>
                      <td className="min-w-48 p-2 text-left">{f.descripcion}</td>
                      <td className="p-2">{f.cantidad}</td>
                      <td className="p-2 font-bold text-black" style={{ background: AMARILLO }}>{refTexto(f.referencia)}</td>
                      <td className="p-2">{cliente ?? f.documento}</td>
                      <td className="min-w-40 p-2">{cliente ? '' : f.razon_social}</td>
                      <td className="whitespace-nowrap p-2">{f.salida}</td>
                      <td className="whitespace-nowrap p-2">{f.motivo}</td>
                      <td className="p-2">{f.solicitante}</td>
                      <td className="p-2">{f.pendiente ? '…' : f.tecnico}</td>
                      <td className="min-w-40 p-2 text-left text-[var(--color-text-muted)]">{f.nota}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
